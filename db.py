
import os, json, logging
from pathlib import Path
from datetime import datetime, timezone, timedelta

log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).parent
SEEN_JOBS_FILE = BASE_DIR / 'seen_jobs.json'
APPLIED_JOBS_FILE = BASE_DIR / 'applied_jobs.json'
SAVED_JOBS_FILE = BASE_DIR / 'saved_jobs.json'
LOG_DIR = BASE_DIR / 'log'
CYCLE_STATS_FILE = LOG_DIR / 'cycle_stats.json'
USER_PROFILES_FILE = BASE_DIR / 'user_profiles.json'
USER_SETTINGS_FILE = BASE_DIR / 'user_settings.json'
ORDERS_FILE = BASE_DIR / 'orders.json'

DEFAULT_USER_ID = os.environ.get('DEFAULT_USER_ID', 'default_user')
# An empty URI intentionally selects local JSON persistence. Production must
# explicitly require MongoDB so a database outage cannot silently lose durability.
MONGODB_URI = os.environ.get('MONGODB_URI', '')

_client = None
_db = None
_connected = False


def mongodb_required() -> bool:
    """Return whether startup must fail rather than use local JSON persistence."""
    required = os.environ.get('MONGODB_REQUIRED', '').strip().lower()
    if required in {'1', 'true', 'yes', 'on'}:
        return True
    return os.environ.get('FLASK_ENV', '').strip().lower() == 'production'


def init_db(uri: str = None) -> bool:
    global _client, _db, _connected
    target_uri = uri if uri is not None else os.environ.get('MONGODB_URI', MONGODB_URI)
    if not target_uri or target_uri.strip() == '':
        _client = None
        _db = None
        _connected = False
        if mongodb_required():
            raise RuntimeError('mongodb_required_but_uri_missing')
        log.info('[DB] MongoDB URI not configured. Using local JSON persistence.')
        return False
    try:
        import pymongo
        client = pymongo.MongoClient(target_uri, serverSelectionTimeoutMS=5000)
        client.admin.command('ping')
        database = client.get_database(default='a_jent')
        _client = client
        _db = database
        _connected = True
        log.info(f'[DB] Connected to MongoDB ({_db.name})')
        _setup_indexes()
        return True
    except Exception as e:
        _client = None
        _db = None
        _connected = False
        if mongodb_required():
            raise RuntimeError('mongodb_required_but_unavailable') from e
        log.warning('[DB] MongoDB unavailable. Using local JSON persistence: %s', e)
        return False

def _raise_if_mongodb_required(operation: str, error: Exception):
    """Fail closed when MongoDB is the configured authoritative store."""
    if mongodb_required():
        raise RuntimeError(f'mongodb_operation_failed:{operation}') from error


def is_mongodb_connected() -> bool:
    connected = _connected and _db is not None
    if mongodb_required() and not connected:
        raise RuntimeError('mongodb_required_but_not_connected')
    return connected

def _setup_indexes():
    if not _connected or _db is None:
        return
    try:
        _db.jobs.create_index('id', unique=True)
        _db.seen_jobs.create_index([('user_id', 1), ('job_id', 1)], unique=True)
        _db.applied_jobs.create_index([('user_id', 1), ('job_id', 1)], unique=True)
        _db.saved_jobs.create_index([('user_id', 1), ('job_id', 1)], unique=True)
        _db.cycle_stats.create_index('timestamp')
        _db.user_profiles.create_index('user_id', unique=True)
        _db.user_settings.create_index('user_id', unique=True)
        _db.orders.create_index('order_id', unique=True)
        _db.users.create_index('user_id', unique=True, sparse=True)
    except Exception as e:
        _raise_if_mongodb_required('create_indexes', e)
        log.warning(f'[DB] Error creating index: {e}')

init_db()

def load_seen(user_id: str = None) -> dict:
    uid = user_id or DEFAULT_USER_ID
    if is_mongodb_connected():
        try:
            seen_dict = {}
            for doc in _db.seen_jobs.find({'user_id': uid}):
                jid = doc.get('job_id')
                if jid:
                    seen_dict[jid] = {
                        'score': doc.get('score', 0),
                        'found_at': doc.get('found_at', ''),
                        'title': doc.get('title', ''),
                        'company': doc.get('company', ''),
                        'url': doc.get('url', ''),
                        'source': doc.get('source', ''),
                        'location': doc.get('location', ''),
                        'description': doc.get('description', ''),
                        'matching': doc.get('matching', {}),
                        'match_status': doc.get('match_status'),
                        'match_threshold': doc.get('match_threshold'),
                        'match_email_sent': doc.get('match_email_sent', False),
                    }
            return seen_dict
        except Exception as e:
            _raise_if_mongodb_required('load_seen', e)
            log.warning(f'[DB] MongoDB load_seen failed: {e}')
    if SEEN_JOBS_FILE.exists():
        try:
            with open(SEEN_JOBS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                if "users" in data and isinstance(data["users"], dict):
                    user_data = data["users"].get(uid, {})
                    return user_data if isinstance(user_data, dict) else {}
                # Legacy flat dictionary
                if uid == DEFAULT_USER_ID:
                    return data
                return data.get(uid, {}) if isinstance(data.get(uid), dict) else {}
            if isinstance(data, list):
                return {jid: {'score': 0, 'found_at': ''} for jid in data} if uid == DEFAULT_USER_ID else {}
            return {}
        except Exception:
            return {}
    return {}

def save_seen(seen_dict: dict, user_id: str = None):
    uid = user_id or DEFAULT_USER_ID
    if is_mongodb_connected():
        try:
            import pymongo
            ops = []
            for jid, info in seen_dict.items():
                if isinstance(info, dict):
                    doc = {
                        'user_id': uid,
                        'job_id': jid,
                        'score': info.get('score', 0),
                        'found_at': info.get('found_at', ''),
                        'title': info.get('title', ''),
                        'company': info.get('company', ''),
                        'url': info.get('url', ''),
                        'source': info.get('source', ''),
                        'location': info.get('location', ''),
                        'description': info.get('description', ''),
                        'matching': info.get('matching', {}),
                        'match_status': info.get('match_status'),
                        'match_threshold': info.get('match_threshold'),
                        'match_email_sent': info.get('match_email_sent', False),
                        'updated_at': datetime.now(timezone.utc).isoformat(),
                    }
                else:
                    doc = {
                        'user_id': uid,
                        'job_id': jid,
                        'score': 0,
                        'found_at': '',
                        'updated_at': datetime.now(timezone.utc).isoformat(),
                    }
                ops.append(pymongo.UpdateOne({'user_id': uid, 'job_id': jid}, {'$set': doc}, upsert=True))
            if ops:
                _db.seen_jobs.bulk_write(ops)
        except Exception as e:
            _raise_if_mongodb_required('save_seen', e)
            log.warning(f'[DB] MongoDB save_seen error: {e}')
    try:
        existing = {}
        if SEEN_JOBS_FILE.exists():
            try:
                with open(SEEN_JOBS_FILE, 'r', encoding='utf-8') as f:
                    existing = json.load(f)
            except Exception:
                existing = {}
        if not isinstance(existing, dict) or "users" not in existing:
            legacy_data = existing if isinstance(existing, dict) else {}
            existing = {"users": {DEFAULT_USER_ID: legacy_data}}
        if not isinstance(existing.get("users"), dict):
            existing["users"] = {}
        existing["users"][uid] = seen_dict
        with open(SEEN_JOBS_FILE, 'w', encoding='utf-8') as f:
            json.dump(existing, f, indent=2, ensure_ascii=False)
    except Exception as e:
        log.warning(f'[DB] Save seen_jobs.json error: {e}')

def load_applied(user_id: str = None) -> dict:
    uid = user_id or DEFAULT_USER_ID
    if is_mongodb_connected():
        try:
            applied = {}
            for doc in _db.applied_jobs.find({'user_id': uid}):
                jid = doc.get('job_id')
                if jid:
                    applied[jid] = {
                        'title': doc.get('title', ''),
                        'company': doc.get('company', ''),
                        'url': doc.get('url', ''),
                        'source': doc.get('source', ''),
                        'score': doc.get('score', 0),
                        'applied_at': doc.get('applied_at', ''),
                        'status': doc.get('status', 'submitted'),
                        'note': doc.get('note', ''),
                        'progress_stage': doc.get('progress_stage', ''),
                        'platform': doc.get('platform', ''),
                        'started_at': doc.get('started_at', ''),
                        'completed_at': doc.get('completed_at', ''),
                        'error': doc.get('error', ''),
                    }
            return applied
        except Exception as e:
            _raise_if_mongodb_required('load_applied', e)
            log.warning(f'[DB] MongoDB load_applied failed: {e}')
    if APPLIED_JOBS_FILE.exists():
        try:
            with open(APPLIED_JOBS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                if "users" in data and isinstance(data["users"], dict):
                    user_data = data["users"].get(uid, {})
                    return user_data if isinstance(user_data, dict) else {}
                if uid == DEFAULT_USER_ID:
                    return data
                return data.get(uid, {}) if isinstance(data.get(uid), dict) else {}
            return {}
        except Exception:
            return {}
    return {}

def save_applied(data: dict, user_id: str = None):
    uid = user_id or DEFAULT_USER_ID
    if is_mongodb_connected():
        try:
            import pymongo
            ops = []
            for jid, info in data.items():
                doc = {
                    'user_id': uid,
                    'job_id': jid,
                    'title': info.get('title', ''),
                    'company': info.get('company', ''),
                    'url': info.get('url', ''),
                    'source': info.get('source', ''),
                    'score': info.get('score', 0),
                    'applied_at': info.get('applied_at', datetime.now(timezone.utc).isoformat()),
                    'status': info.get('status', 'submitted'),
                    'note': info.get('note', ''),
                    'progress_stage': info.get('progress_stage', ''),
                    'platform': info.get('platform', ''),
                    'started_at': info.get('started_at', ''),
                    'completed_at': info.get('completed_at', ''),
                    'error': info.get('error', ''),
                }
                ops.append(pymongo.UpdateOne({'user_id': uid, 'job_id': jid}, {'$set': doc}, upsert=True))
            if ops:
                _db.applied_jobs.bulk_write(ops)
        except Exception as e:
            _raise_if_mongodb_required('save_applied', e)
            log.warning(f'[DB] MongoDB save_applied error: {e}')
    try:
        existing = {}
        if APPLIED_JOBS_FILE.exists():
            try:
                with open(APPLIED_JOBS_FILE, 'r', encoding='utf-8') as f:
                    existing = json.load(f)
            except Exception:
                existing = {}
        if not isinstance(existing, dict) or "users" not in existing:
            legacy_data = existing if isinstance(existing, dict) else {}
            existing = {"users": {DEFAULT_USER_ID: legacy_data}}
        if not isinstance(existing.get("users"), dict):
            existing["users"] = {}
        existing["users"][uid] = data
        with open(APPLIED_JOBS_FILE, 'w', encoding='utf-8') as f:
            json.dump(existing, f, indent=2, ensure_ascii=False)
    except Exception as e:
        log.warning(f'[DB] Save applied_jobs.json error: {e}')

def update_application_progress(job: dict, stage: str, user_id: str = None, platform: str = ''):
    """Update in-progress application stage for dashboard live tracking."""
    applied = load_applied(user_id)
    jid = job['id']
    now = datetime.now(timezone.utc).isoformat()
    if jid not in applied:
        applied[jid] = {
            'title': job.get('title', ''),
            'company': job.get('company', ''),
            'url': job.get('url', ''),
            'source': job.get('source', ''),
            'score': round(job.get('score', 0), 4),
            'applied_at': now,
            'status': 'in_progress',
            'note': '',
            'progress_stage': stage,
            'platform': platform,
            'started_at': now,
            'completed_at': '',
            'error': '',
        }
    else:
        applied[jid]['progress_stage'] = stage
        applied[jid]['status'] = 'in_progress'
        if platform:
            applied[jid]['platform'] = platform
    save_applied(applied, user_id)


def record_application(job: dict, status: str = 'submitted', note: str = '',
                       user_id: str = None, platform: str = ''):
    applied = load_applied(user_id)
    jid = job['id']
    now = datetime.now(timezone.utc).isoformat()
    existing = applied.get(jid, {})
    applied[jid] = {
        'title': job.get('title', ''),
        'company': job.get('company', ''),
        'url': job.get('url', ''),
        'source': job.get('source', ''),
        'score': round(job.get('score', 0), 4),
        'applied_at': existing.get('applied_at', now),
        'status': status,
        'note': note,
        'progress_stage': 'done' if status == 'submitted' else stage_label(status),
        'platform': platform or existing.get('platform', ''),
        'started_at': existing.get('started_at', now),
        'completed_at': now,
        'error': note if status == 'failed' else '',
    }
    save_applied(applied, user_id)


def update_application_status(
    user_id: str,
    job_id: str,
    status: str,
    note: str = None,
    applied_at: str = None,
    job_data: dict = None,
) -> dict:
    """Update or create application record with supported lifecycle status."""
    uid = user_id or DEFAULT_USER_ID
    jid = str(job_id or "").strip()
    if not jid:
        raise ValueError("job_id is required.")

    valid_statuses = [
        "interested", "ready_to_apply", "applied", "interview",
        "offer", "rejected", "withdrawn", "submitted", "in_progress", "failed", "skipped"
    ]
    status_clean = (status or "applied").lower().strip()
    if status_clean not in valid_statuses:
        status_clean = "applied"

    applied = load_applied(uid)
    now = datetime.now(timezone.utc).isoformat()
    existing = applied.get(jid, {})
    j_info = job_data or {}

    applied[jid] = {
        'id': jid,
        'job_id': jid,
        'title': j_info.get('title') or existing.get('title', ''),
        'company': j_info.get('company') or existing.get('company', ''),
        'url': j_info.get('url') or existing.get('url', ''),
        'source': j_info.get('source') or existing.get('source', ''),
        'score': j_info.get('score') if j_info.get('score') is not None else existing.get('score', 0),
        'applied_at': applied_at or existing.get('applied_at') or now,
        'status': status_clean,
        'note': note if note is not None else existing.get('note', ''),
        'application_note': note if note is not None else existing.get('note', ''),
        'progress_stage': 'done' if status_clean in ('submitted', 'applied') else stage_label(status_clean),
        'platform': j_info.get('platform') or existing.get('platform', ''),
        'started_at': existing.get('started_at', now),
        'completed_at': now,
        'error': note if status_clean == 'failed' else existing.get('error', ''),
    }
    save_applied(applied, uid)
    return applied[jid]


def stage_label(status: str) -> str:
    return {'skipped': 'skipped', 'failed': 'error'}.get(status, status)


def load_saved(user_id: str = None) -> dict:
    """Load saved / shortlisted jobs for a specific user with full data isolation."""
    uid = user_id or DEFAULT_USER_ID
    if is_mongodb_connected():
        try:
            saved = {}
            for doc in _db.saved_jobs.find({'user_id': uid}):
                jid = doc.get('job_id')
                if jid:
                    saved[jid] = {
                        'id': jid,
                        'job_id': jid,
                        'title': doc.get('title', ''),
                        'company': doc.get('company', ''),
                        'url': doc.get('url', ''),
                        'source': doc.get('source', ''),
                        'location': doc.get('location', ''),
                        'score': doc.get('score', 0),
                        'description': doc.get('description', ''),
                        'matching': doc.get('matching', {}),
                        'saved_at': doc.get('saved_at', ''),
                        'role_family': doc.get('role_family', ''),
                    }
            return saved
        except Exception as e:
            _raise_if_mongodb_required('load_saved', e)
            log.warning(f'[DB] MongoDB load_saved failed: {e}')
    if SAVED_JOBS_FILE.exists():
        try:
            with open(SAVED_JOBS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                if "users" in data and isinstance(data["users"], dict):
                    user_data = data["users"].get(uid, {})
                    return user_data if isinstance(user_data, dict) else {}
                if uid == DEFAULT_USER_ID:
                    return data
                return data.get(uid, {}) if isinstance(data.get(uid), dict) else {}
            return {}
        except Exception:
            return {}
    return {}


def save_saved(data: dict, user_id: str = None):
    """Save user's saved jobs dictionary to MongoDB or local JSON fallback with user isolation."""
    uid = user_id or DEFAULT_USER_ID
    if is_mongodb_connected():
        try:
            import pymongo
            ops = []
            previous_ids = set(_db.saved_jobs.distinct('job_id', {'user_id': uid}))
            for jid, info in data.items():
                doc = {
                    'user_id': uid,
                    'job_id': jid,
                    'id': jid,
                    'title': info.get('title', ''),
                    'company': info.get('company', ''),
                    'url': info.get('url', ''),
                    'source': info.get('source', ''),
                    'location': info.get('location', ''),
                    'score': info.get('score', 0),
                    'description': info.get('description', ''),
                    'matching': info.get('matching', {}),
                    'saved_at': info.get('saved_at', datetime.now(timezone.utc).isoformat()),
                    'role_family': info.get('role_family', ''),
                }
                ops.append(pymongo.UpdateOne(
                    {'user_id': uid, 'job_id': jid},
                    {'$set': doc},
                    upsert=True,
                ))
            if ops:
                _db.saved_jobs.bulk_write(ops)
            removed_ids = previous_ids - set(data)
            if removed_ids:
                _db.saved_jobs.delete_many({
                    'user_id': uid,
                    'job_id': {'$in': list(removed_ids)},
                })
        except Exception as e:
            _raise_if_mongodb_required('save_saved', e)
            log.warning(f'[DB] MongoDB save_saved error: {e}')
    try:
        existing = {}
        if SAVED_JOBS_FILE.exists():
            try:
                with open(SAVED_JOBS_FILE, 'r', encoding='utf-8') as f:
                    existing = json.load(f)
            except Exception:
                existing = {}
        if not isinstance(existing, dict) or "users" not in existing:
            legacy_data = existing if isinstance(existing, dict) else {}
            existing = {"users": {DEFAULT_USER_ID: legacy_data}}
        if not isinstance(existing.get("users"), dict):
            existing["users"] = {}
        existing["users"][uid] = data
        with open(SAVED_JOBS_FILE, 'w', encoding='utf-8') as f:
            json.dump(existing, f, indent=2, ensure_ascii=False)
    except Exception as e:
        log.warning(f'[DB] Save saved_jobs.json error: {e}')


def toggle_save_job(user_id: str, job: dict, saved: bool = None) -> bool:
    """Save or remove a job from the user's shortlisted jobs."""
    uid = user_id or DEFAULT_USER_ID
    jid = str(job.get('id') or job.get('job_id') or '').strip()
    if not jid:
        raise ValueError("Job ID is required to save job.")
    saved_dict = load_saved(uid)
    currently_saved = jid in saved_dict
    new_state = (not currently_saved) if saved is None else bool(saved)

    if new_state:
        saved_dict[jid] = {
            'id': jid,
            'job_id': jid,
            'title': job.get('title', ''),
            'company': job.get('company', ''),
            'url': job.get('url', ''),
            'source': job.get('source', ''),
            'location': job.get('location', ''),
            'score': job.get('score', 0),
            'description': job.get('description', ''),
            'matching': job.get('matching', {}),
            'saved_at': datetime.now(timezone.utc).isoformat(),
            'role_family': job.get('role_family', ''),
        }
    else:
        saved_dict.pop(jid, None)

    save_saved(saved_dict, user_id=uid)
    return new_state


def is_job_saved(user_id: str, job_id: str) -> bool:
    """Check if a job is saved by the given user."""
    if not job_id:
        return False
    saved = load_saved(user_id)
    return str(job_id) in saved

def load_cycle_stats() -> list:
    if is_mongodb_connected():
        try:
            stats = []
            for doc in _db.cycle_stats.find({}, {'_id': 0}).sort('timestamp', 1):
                stats.append(doc)
            return stats
        except Exception as e:
            _raise_if_mongodb_required('load_cycle_stats', e)
            log.warning(f'[DB] MongoDB load_cycle_stats failed: {e}')
    if CYCLE_STATS_FILE.exists():
        try:
            with open(CYCLE_STATS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_cycle_stats(stats: list):
    if is_mongodb_connected():
        try:
            if stats:
                latest = stats[-1]
                _db.cycle_stats.update_one({'timestamp': latest.get('timestamp')}, {'$set': latest}, upsert=True)
        except Exception as e:
            _raise_if_mongodb_required('save_cycle_stats', e)
            log.warning(f'[DB] MongoDB save_cycle_stats error: {e}')
    LOG_DIR.mkdir(exist_ok=True)
    try:
        with open(CYCLE_STATS_FILE, 'w', encoding='utf-8') as f:
            json.dump(stats[-200:], f, indent=2)
    except Exception as e:
        log.warning(f'[DB] Save cycle_stats.json error: {e}')

def save_raw_jobs(jobs_list: list):
    if not is_mongodb_connected() or not jobs_list:
        return
    try:
        import pymongo
        ops = []
        now_iso = datetime.now(timezone.utc).isoformat()
        for j in jobs_list:
            if not j.get('id'):
                continue
            doc = {
                'id': j['id'],
                'title': j.get('title', ''),
                'company': j.get('company', ''),
                'url': j.get('url', ''),
                'location': j.get('location', ''),
                'description': j.get('description', ''),
                'source': j.get('source', ''),
                'posted_at': j.get('posted_at', ''),
                'last_scraped_at': now_iso,
            }
            ops.append(pymongo.UpdateOne({'id': j['id']}, {'$set': doc}, upsert=True))
        if ops:
            _db.jobs.bulk_write(ops)
    except Exception as e:
        _raise_if_mongodb_required('save_raw_jobs', e)
        log.warning(f'[DB] MongoDB save_raw_jobs error: {e}')

def get_user_profile(user_id: str = None) -> dict:
    uid = user_id or DEFAULT_USER_ID
    if is_mongodb_connected():
        try:
            doc = _db.user_profiles.find_one({'user_id': uid}, {'_id': 0})
            return doc if doc else {'user_id': uid}
        except Exception as e:
            _raise_if_mongodb_required('get_user_profile', e)
            log.warning(f'[DB] MongoDB get_user_profile failed: {e}')
    if USER_PROFILES_FILE.exists():
        try:
            with open(USER_PROFILES_FILE, 'r', encoding='utf-8') as f:
                profiles = json.load(f)
            if isinstance(profiles, dict) and uid in profiles:
                return profiles[uid]
        except Exception as e:
            log.warning(f'[DB] Load user_profiles.json failed: {e}')
    return {'user_id': uid}

def save_user_profile(profile_data: dict, user_id: str = None):
    uid = user_id or DEFAULT_USER_ID
    profile_data['user_id'] = uid
    profile_data['updated_at'] = datetime.now(timezone.utc).isoformat()
    if is_mongodb_connected():
        try:
            _db.user_profiles.update_one({'user_id': uid}, {'$set': profile_data}, upsert=True)
        except Exception as e:
            _raise_if_mongodb_required('save_user_profile', e)
            log.warning(f'[DB] MongoDB save_user_profile error: {e}')
    try:
        profiles = {}
        if USER_PROFILES_FILE.exists():
            try:
                with open(USER_PROFILES_FILE, 'r', encoding='utf-8') as f:
                    profiles = json.load(f)
            except Exception:
                profiles = {}
        if not isinstance(profiles, dict):
            profiles = {}
        profiles[uid] = profile_data
        with open(USER_PROFILES_FILE, 'w', encoding='utf-8') as f:
            json.dump(profiles, f, indent=2, ensure_ascii=False)
    except Exception as e:
        log.warning(f'[DB] Save user_profiles.json error: {e}')

def get_user_settings(user_id: str = None) -> dict:
    uid = user_id or DEFAULT_USER_ID
    if is_mongodb_connected():
        try:
            doc = _db.user_settings.find_one({'user_id': uid}, {'_id': 0})
            return doc if doc else {'user_id': uid}
        except Exception as e:
            _raise_if_mongodb_required('get_user_settings', e)
            log.warning(f'[DB] MongoDB get_user_settings failed: {e}')
    if USER_SETTINGS_FILE.exists():
        try:
            with open(USER_SETTINGS_FILE, 'r', encoding='utf-8') as f:
                settings = json.load(f)
            if isinstance(settings, dict) and uid in settings:
                return settings[uid]
        except Exception as e:
            log.warning(f'[DB] Load user_settings.json failed: {e}')
    return {'user_id': uid}

def save_user_settings(settings_data: dict, user_id: str = None):
    uid = user_id or DEFAULT_USER_ID
    settings_data['user_id'] = uid
    settings_data['updated_at'] = datetime.now(timezone.utc).isoformat()
    if is_mongodb_connected():
        try:
            _db.user_settings.update_one({'user_id': uid}, {'$set': settings_data}, upsert=True)
        except Exception as e:
            _raise_if_mongodb_required('save_user_settings', e)
            log.warning(f'[DB] MongoDB save_user_settings error: {e}')
    try:
        settings = {}
        if USER_SETTINGS_FILE.exists():
            try:
                with open(USER_SETTINGS_FILE, 'r', encoding='utf-8') as f:
                    settings = json.load(f)
            except Exception:
                settings = {}
        if not isinstance(settings, dict):
            settings = {}
        settings[uid] = settings_data
        with open(USER_SETTINGS_FILE, 'w', encoding='utf-8') as f:
            json.dump(settings, f, indent=2, ensure_ascii=False)
    except Exception as e:
        log.warning(f'[DB] Save user_settings.json error: {e}')

def get_order(order_id: str) -> dict | None:
    if not order_id:
        return None
    if is_mongodb_connected():
        try:
            return _db.orders.find_one({'order_id': order_id}, {'_id': 0})
        except Exception as e:
            _raise_if_mongodb_required('get_order', e)
            log.warning(f'[DB] MongoDB get_order failed: {e}')
    if ORDERS_FILE.exists():
        try:
            with open(ORDERS_FILE, 'r', encoding='utf-8') as f:
                orders = json.load(f)
            if isinstance(orders, dict):
                return orders.get(order_id)
        except Exception as e:
            log.warning(f'[DB] Load orders.json failed: {e}')
    return None

def save_order(order_doc: dict):
    order_id = order_doc.get('order_id')
    if not order_id:
        return
    order_doc['updated_at'] = datetime.now(timezone.utc).isoformat()
    if is_mongodb_connected():
        try:
            _db.orders.update_one({'order_id': order_id}, {'$set': order_doc}, upsert=True)
        except Exception as e:
            _raise_if_mongodb_required('save_order', e)
            log.warning(f'[DB] MongoDB save_order error: {e}')
    try:
        orders = {}
        if ORDERS_FILE.exists():
            try:
                with open(ORDERS_FILE, 'r', encoding='utf-8') as f:
                    orders = json.load(f)
            except Exception:
                orders = {}
        if not isinstance(orders, dict):
            orders = {}
        orders[order_id] = order_doc
        with open(ORDERS_FILE, 'w', encoding='utf-8') as f:
            json.dump(orders, f, indent=2, ensure_ascii=False)
    except Exception as e:
        log.warning(f'[DB] Save orders.json error: {e}')

# ── Multi-Tenant SaaS User Authentication & Subscriber Helpers ───────────────

import hmac
import hashlib, secrets
import argon2
from argon2 import PasswordHasher

# Standard OWASP / RFC 9106 Argon2id parameters
ARGON2_TIME_COST = int(os.environ.get('ARGON2_TIME_COST', 3))
ARGON2_MEMORY_COST = int(os.environ.get('ARGON2_MEMORY_COST', 65536))
ARGON2_PARALLELISM = int(os.environ.get('ARGON2_PARALLELISM', 4))
ARGON2_HASH_LEN = int(os.environ.get('ARGON2_HASH_LEN', 32))
ARGON2_SALT_LEN = int(os.environ.get('ARGON2_SALT_LEN', 16))

_hasher = PasswordHasher(
    time_cost=ARGON2_TIME_COST,
    memory_cost=ARGON2_MEMORY_COST,
    parallelism=ARGON2_PARALLELISM,
    hash_len=ARGON2_HASH_LEN,
    salt_len=ARGON2_SALT_LEN,
    type=argon2.Type.ID,
)

# Precomputed dummy Argon2id hash to mitigate timing side channels for non-existent users
_DUMMY_ARGON2_HASH = _hasher.hash("dummy_protection_password_only")

USERS_FILE = BASE_DIR / 'users.json'

def is_argon2_hash(hash_str: str) -> bool:
    """Check if a hash string begins with an Argon2 identifier."""
    if not hash_str or not isinstance(hash_str, str):
        return False
    return hash_str.startswith('$argon2id$') or hash_str.startswith('$argon2')

def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id with standard parameters."""
    if not password or not isinstance(password, str):
        raise ValueError("Password must be a non-empty string.")
    return _hasher.hash(password)

def _verify_legacy_sha256(stored_hash: str, password: str, salt: str = None) -> bool:
    """Verify legacy salted SHA-256 hash using constant-time comparison."""
    if not stored_hash or not salt:
        return False
    expected = hashlib.sha256((password + salt).encode('utf-8')).hexdigest()
    return hmac.compare_digest(expected, stored_hash)

def verify_password(stored_hash: str, password: str, salt: str = None) -> bool:
    """Verify plaintext password against stored hash using constant-time comparison.
    
    Supports modern Argon2id hashes and legacy salted SHA-256 hashes.
    Fails safely on invalid or malformed hashes.
    """
    if not stored_hash or not password:
        return False
    try:
        if is_argon2_hash(stored_hash):
            return _hasher.verify(stored_hash, password)
        if salt:
            return _verify_legacy_sha256(stored_hash, password, salt)
        return False
    except (argon2.exceptions.VerifyMismatchError, argon2.exceptions.VerificationError, argon2.exceptions.InvalidHashError):
        return False
    except Exception as e:
        log.warning(f"[DB] Password verification failed safely with error: {e}")
        return False

def _hash_password(password: str, salt: str = None) -> tuple:
    """Legacy salted SHA-256 hash function (deprecated, kept for backward compatibility)."""
    if not salt:
        salt = secrets.token_hex(16)
    hashed = hashlib.sha256((password + salt).encode('utf-8')).hexdigest()
    return hashed, salt

def load_users() -> dict:
    if is_mongodb_connected():
        try:
            users = {}
            for doc in _db.users.find({}, {'_id': 0}):
                users[doc['email']] = doc
            return users
        except Exception as e:
            _raise_if_mongodb_required('load_users', e)
            log.warning(f'[DB] MongoDB load_users failed: {e}')
    if USERS_FILE.exists():
        try:
            with open(USERS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_user(user_doc: dict) -> bool:
    """Persist a user record and report whether the authoritative store accepted it."""
    email = user_doc.get('email')
    if not email:
        return False

    mongo_enabled = is_mongodb_connected()
    if mongo_enabled:
        try:
            update_spec = {'$set': user_doc}
            if 'salt' not in user_doc:
                update_spec['$unset'] = {'salt': ''}
            _db.users.update_one({'email': email}, update_spec, upsert=True)
        except Exception as e:
            _raise_if_mongodb_required('save_user', e)
            log.warning(f'[DB] MongoDB save_user error: {e}')
            return False

    try:
        users = load_users()
        users[email] = user_doc
        with open(USERS_FILE, 'w', encoding='utf-8') as f:
            json.dump(users, f, indent=2, ensure_ascii=False)
    except Exception as e:
        log.warning(f'[DB] Save users.json error: {e}')
        # MongoDB is authoritative when configured; a failed local mirror does
        # not invalidate a successful MongoDB write.
        return mongo_enabled

    return True

def _user_id_exists(user_id: str) -> bool:
    """Check whether a user_id is already assigned in the authoritative store."""
    if is_mongodb_connected():
        try:
            return bool(_db.users.find_one({'user_id': user_id}, {'_id': 1}))
        except Exception as e:
            _raise_if_mongodb_required('user_id_exists', e)
            log.warning('[DB] MongoDB user ID lookup failed: %s', e)
    users = load_users()
    return any(u.get('user_id') == user_id for u in users.values())

def generate_user_id() -> str:
    """Generate a cryptographically random, collision-free user ID.

    Format: usr_<24 random hex characters> (96 bits of entropy from secrets.token_hex(12)).
    Guarantees uniqueness by checking existing user records in MongoDB and local storage.
    Does NOT use email, timestamps, or sequential numbers.
    """
    for _ in range(10):
        candidate = f"usr_{secrets.token_hex(12)}"
        if not _user_id_exists(candidate):
            return candidate
    return f"usr_{secrets.token_hex(16)}"

def create_user(email: str, password: str, name: str = '') -> dict | None:
    email = email.strip().lower()
    users = load_users()
    if email in users:
        return None  # Email already registered
    hashed_pwd = hash_password(password)
    user_id = generate_user_id()
    now = datetime.now(timezone.utc)
    user_doc = {
        'user_id': user_id,
        'email': email,
        'name': name or email.split('@')[0],
        'password_hash': hashed_pwd,
        'created_at': now.isoformat(),
        'subscription_status': 'trial',
        'plan': 'trial',
        'subscribed_at': now.isoformat(),
        'subscription_expires_at': (now + timedelta(days=7)).isoformat(),
    }
    save_user(user_doc)
    return user_doc

def authenticate_user(email: str, password: str) -> dict | None:
    email = email.strip().lower()
    users = load_users()
    user = users.get(email)
    if not user:
        # Mitigate user enumeration timing discrepancies
        try:
            _hasher.verify(_DUMMY_ARGON2_HASH, password)
        except Exception:
            pass
        return None

    stored_hash = user.get('password_hash', '')
    salt = user.get('salt')

    if not verify_password(stored_hash, password, salt=salt):
        return None

    # Migration-on-login: If user has a legacy SHA-256 hash or hash needs rehash
    if not is_argon2_hash(stored_hash) or _hasher.check_needs_rehash(stored_hash):
        try:
            new_hash = hash_password(password)
            user_to_save = dict(user)
            user_to_save['password_hash'] = new_hash
            user_to_save.pop('salt', None)
            save_user(user_to_save)
            # Update in-memory user document
            user['password_hash'] = new_hash
            user.pop('salt', None)
            log.info(f"[DB] Upgraded password hash to Argon2id for user {user.get('user_id')}")
        except Exception as e:
            log.warning(f"[DB] Failed to upgrade password hash to Argon2id: {e}")

    return user

def get_all_subscribers() -> list:
    """Return all users with active subscriptions or active trial profiles."""
    users = load_users()
    active_users = []
    now = datetime.now(timezone.utc)
    for email, u in users.items():
        status = u.get('subscription_status')
        expires_at_str = u.get('subscription_expires_at')
        if expires_at_str:
            try:
                exp = datetime.fromisoformat(expires_at_str)
                if now > exp:
                    u['subscription_status'] = 'expired'
                    save_user(u)
                    status = 'expired'
            except Exception:
                pass
        if status in ('active', 'trial', 'dev'):
            active_users.append(u)
    if not active_users:
        # Fallback to default user if no users registered yet
        return [{
            'user_id': DEFAULT_USER_ID,
            'email': 'default@a-jent.ai',
            'name': 'Default User',
            'subscription_status': 'active',
            'plan': 'default'
        }]
    return active_users

