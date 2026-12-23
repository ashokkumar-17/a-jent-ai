/* A-Jent dashboard — vanilla JS view layer */

const ROUTES = {
  jobs: { view: 'jobs', breadcrumb: 'Workspace / Jobs', title: 'Jobs', subtitle: 'A clearer next step for your search.' },
  agent: { view: 'agent', breadcrumb: 'Workspace / AI Agent', title: 'AI Agent', subtitle: 'A clear view of the work A-Jent has done for you.' },
  applied: { view: 'applied', breadcrumb: 'Workspace / Applications', title: 'Applications', subtitle: 'See only the progress returned by the application service.' },
  resume: { view: 'resume', breadcrumb: 'Workspace / Resume', title: 'Resume', subtitle: 'Keep one current document ready for matching.' },
  log: { view: 'log', breadcrumb: 'Workspace / Activity', title: 'Activity stream', subtitle: 'Technical details stay available when you need them.' },
  subscription: { view: 'subscription', breadcrumb: 'Workspace / Account', title: 'Subscription', subtitle: 'Keep notification delivery connected to your workspace.' },
  settings: { view: 'settings', breadcrumb: 'Workspace / Settings', title: 'Settings', subtitle: 'Manage search criteria, thresholds, and automation genuinely supported by the backend.' },
  profile: { view: 'profile', breadcrumb: 'Workspace / Profile', title: 'Profile', subtitle: 'A quiet ledger of the details A-Jent can use.' },
  interview: { view: 'interview', breadcrumb: 'Workspace / Interview', title: 'Interview', subtitle: 'A ready destination for practice when a question library is connected.' },
  notifications: { view: 'notifications', breadcrumb: 'Workspace / Notifications', title: 'Notifications', subtitle: 'Choose how A-Jent should keep you informed.' },
  help: { view: 'help', breadcrumb: 'Workspace / Help', title: 'Help', subtitle: 'Understand what A-Jent can confirm from the current workspace.' },
};

const state = {
  activeRoute: 'jobs',
  authenticated: false,
  user: null,
  authMode: 'login',
  allJobs: [],
  filteredJobs: [],
  matchThreshold: 0.12,
  selectedJobId: null,
  jobLoadState: 'idle',
  jobFilters: { query: '', source: '', location: '', minimumScore: 0, date: '', remoteOnly: false },
  jobSort: 'score',
  browseTab: 'recommended',
  detailOpen: false,
  lastDetailTrigger: null,
  stats: null,
  applied: { jobs: [], in_progress: 0, submitted: 0 },
  resume: null,
  resumeStatusLoading: false,
  resumeStatusError: false,
  subscription: null,
  logLines: [],
  logPaused: false,
  logSource: null,
  logRetryTimer: null,
  logRetryCount: 0,
  logBootstrapped: false,
  logAuthBlocked: false,
  appliedPoll: null,
  toastTimer: null,
};

class ApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

function esc(value) {
  return String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#039;');
}

function safeInitial(value) {
  const initial = String(value || 'J').trim().charAt(0).toUpperCase();
  return /[A-Z0-9]/.test(initial) ? initial : 'J';
}

function formatCount(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toLocaleString() : '—';
}

function formatScore(value) {
  const score = Number(value);
  return Number.isFinite(score) ? Math.max(0, Math.min(score, 1)) : 0;
}

function formatDate(iso) {
  if (!iso) return '';
  const parsed = new Date(iso);
  return Number.isNaN(parsed.getTime()) ? '' : parsed.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

function fmtAgo(iso) {
  if (!iso) return '';
  const time = new Date(iso).getTime();
  if (Number.isNaN(time)) return '';
  const minutes = Math.floor((Date.now() - time) / 60000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return days < 7 ? `${days}d ago` : formatDate(iso);
}

function isWithinDate(iso, range) {
  if (!range) return true;
  const time = new Date(iso || '').getTime();
  if (Number.isNaN(time)) return false;
  const age = Date.now() - time;
  return range === 'today' ? age <= 86400000 : age <= 604800000;
}

function normalizeJob(job, index = 0) {
  return {
    id: String(job?.id || `job-${index}`),
    title: String(job?.title || 'Untitled role'),
    company: String(job?.company || 'Company not returned'),
    url: String(job?.url || ''),
    source: String(job?.source || 'Source not returned'),
    location: String(job?.location || 'Location not returned'),
    work_mode: String(job?.work_mode || ''),
    seniority: String(job?.seniority || ''),
    score: formatScore(job?.score),
    is_match: Boolean(job?.is_match),
    explainable_score: formatScore(job?.explainable_score),
    lexical_similarity: formatScore(job?.lexical_similarity),
    match_tier: String(job?.match_tier || 'MODERATE'),
    matched_skills: Array.isArray(job?.matched_skills) ? job.matched_skills : [],
    missing_required_skills: Array.isArray(job?.missing_required_skills) ? job.missing_required_skills : [],
    missing_preferred_skills: Array.isArray(job?.missing_preferred_skills) ? job.missing_preferred_skills : [],
    required_skills: Array.isArray(job?.required_skills) ? job.required_skills : [],
    preferred_skills: Array.isArray(job?.preferred_skills) ? job.preferred_skills : [],
    component_scores: job?.component_scores || {},
    explanation: String(job?.explanation || ''),
    role_family: String(job?.role_family || ''),
    is_saved: Boolean(job?.is_saved),
    application_status: job?.application_status || null,
    application_note: String(job?.application_note || ''),
    applied_at: String(job?.applied_at || ''),
    found_at: String(job?.found_at || ''),
  };
}


function showToast(message, isError = false) {
  const toast = $('#toast');
  if (!toast) return;
  window.clearTimeout(state.toastTimer);
  toast.textContent = message;
  toast.classList.toggle('is-error', isError);
  toast.classList.add('is-visible');
  state.toastTimer = window.setTimeout(() => toast.classList.remove('is-visible'), 3200);
}

function getCookie(name) {
  const match = document.cookie.match(new RegExp('(?:^|;\\s*)' + name.replace(/[-.\\+*?[\\]^$(){}|=!<>:-]/g, '\\$&') + '=([^;]*)'));
  return match ? decodeURIComponent(match[1]) : null;
}

async function getCsrfToken() {
  let token = getCookie('csrf_token');
  if (!token) {
    try {
      const res = await fetch('/api/csrf-token');
      const data = await res.json();
      token = data?.csrf_token;
    } catch (_) {}
  }
  return token;
}

async function fetchJSON(url, options = {}) {
  const method = (options.method || 'GET').toUpperCase();
  if (['POST', 'PUT', 'DELETE', 'PATCH'].includes(method)) {
    const token = await getCsrfToken();
    if (token) {
      if (!options.headers) options.headers = {};
      if (options.headers instanceof Headers) {
        options.headers.set('X-CSRFToken', token);
      } else {
        options.headers['X-CSRFToken'] = token;
      }
    }
  }
  const response = await fetch(url, options);
  const payload = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(payload?.error || `HTTP ${response.status}`, response.status);
  return payload;
}

function setAuthGate(visible) {
  $('#authGate')?.classList.toggle('is-hidden', !visible);
  document.body.classList.toggle('auth-required', visible);
  if (visible) {
    window.setTimeout(() => $('#authEmail')?.focus(), 40);
  }
}

function renderUser(user) {
  state.user = user || null;
  const displayName = user?.name || user?.email?.split('@')[0] || 'Your workspace';
  const initial = safeInitial(displayName);
  const shortName = displayName.split(/\s+/)[0] || 'Account';
  $('#topAvatar').textContent = initial;
  $('#sidebarAvatar').textContent = initial;
  $('#accountButtonLabel').textContent = shortName;
  $('#accountMenuName').textContent = displayName;
  $('#accountMenuEmail').textContent = user?.email || 'Signed-in workspace';
  $$('.account-copy strong').forEach((element) => { element.textContent = displayName; });
  $$('.account-copy span').forEach((element) => { element.textContent = user?.email || 'Current resume connected'; });
  renderJobsUtility();
  renderSubscription();
}

function setAuthMode(mode) {
  state.authMode = mode === 'register' ? 'register' : 'login';
  const registering = state.authMode === 'register';
  $('#authNameField')?.classList.toggle('is-hidden', !registering);
  $('#authPassword')?.setAttribute('autocomplete', registering ? 'new-password' : 'current-password');
  $('#authSubmit').textContent = registering ? 'Create account' : 'Log in to A-Jent';
  $('#authTitle').textContent = registering ? 'Start with a connected workspace.' : 'Keep your search connected.';
  $$('.auth-tab').forEach((tab) => {
    const active = tab.dataset.authMode === state.authMode;
    tab.classList.toggle('is-active', active);
    tab.setAttribute('aria-selected', String(active));
  });
  $('#authError').textContent = '';
}

async function checkSession() {
  try {
    const data = await fetchJSON('/api/auth/me', { credentials: 'same-origin' });
    if (!data.authenticated || !data.user) throw new ApiError('Authentication required.', 401);
    state.authenticated = true;
    renderUser(data.user);
    setAuthGate(false);
    return true;
  } catch (_) {
    state.authenticated = false;
    setAuthGate(true);
    setConnection('Sign in to continue', 'warning');
    return false;
  }
}

async function submitAuth(event) {
  event.preventDefault();
  const registering = state.authMode === 'register';
  const name = $('#authName')?.value.trim() || '';
  const email = $('#authEmail')?.value.trim() || '';
  const password = $('#authPassword')?.value || '';
  const error = $('#authError');
  const button = $('#authSubmit');
  error.textContent = '';
  if (!email || !email.includes('@')) { error.textContent = 'Enter a valid email address.'; return; }
  if (password.length < 4) { error.textContent = 'Password must be at least 4 characters.'; return; }
  button.disabled = true;
  button.textContent = registering ? 'Creating account…' : 'Signing in…';
  try {
    const data = await fetchJSON(`/api/auth/${registering ? 'register' : 'login'}`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, email, password }),
    });
    if (!data.authenticated || !data.user) throw new ApiError('The session could not be created.');
    state.authenticated = true;
    renderUser(data.user);
    setAuthGate(false);
    showRoute('jobs');
    await loadAll();
    startLiveLog();
    maybeShowEmailModal();
    showToast(registering ? 'Account created' : 'Welcome back');
  } catch (authError) {
    error.textContent = authError.message || 'Could not authenticate. Try again.';
  } finally {
    button.disabled = false;
    button.textContent = registering ? 'Create account' : 'Log in to A-Jent';
  }
}

async function logout() {
  try {
    await fetchJSON('/api/auth/logout', { method: 'POST', credentials: 'same-origin' });
  } catch (_) {
    // Clear the local UI even if the server is already unavailable.
  }
  state.authenticated = false;
  state.user = null;
  state.logAuthBlocked = true;
  if (state.logSource) state.logSource.close();
  closeRoleDetails({ restoreFocus: false });
  setAuthGate(true);
  $('#accountMenu')?.classList.add('is-hidden');
  showToast('Signed out');
}

function toggleAccountMenu() {
  const menu = $('#accountMenu');
  const button = $('[data-action="toggle-account"]');
  const open = menu?.classList.toggle('is-hidden') === false;
  button?.setAttribute('aria-expanded', String(open));
}

function setConnection(text, tone = 'normal') {
  const stateEl = $('#connectionState');
  const textEl = $('#connectionText');
  if (textEl) textEl.textContent = text;
  stateEl?.classList.toggle('is-warning', tone === 'warning');
  stateEl?.classList.toggle('is-error', tone === 'error');
}

function setRouteHeader(route) {
  const config = ROUTES[route] || ROUTES.jobs;
  $('#pageBreadcrumb').textContent = config.breadcrumb;
  $('#pageTitle').textContent = config.title;
  $('#pageSubtitle').textContent = config.subtitle;
  document.title = `A-Jent — ${config.title}`;
}

function updateNavigation(route) {
  $$('[data-route]').forEach((control) => {
    const isActive = control.dataset.route === route;
    if (control.classList.contains('nav-item')) {
      control.classList.toggle('is-active', isActive);
      if (isActive) control.setAttribute('aria-current', 'page');
      else control.removeAttribute('aria-current');
    }
  });
}

function updateBrowseTabs() {
  $$('.jobs-browse-tab').forEach((tab) => {
    const active = tab.dataset.browseTab === state.browseTab;
    tab.classList.toggle('is-active', active);
    if (active) tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  });
}

function handleBrowseTab(tab) {
  const browseTab = tab?.dataset.browseTab;
  if (!browseTab || tab.disabled || tab.getAttribute('aria-disabled') === 'true') {
    if (browseTab === 'external') showToast('External roles are not connected yet');
    return;
  }
  state.browseTab = browseTab;
  updateBrowseTabs();
  if (browseTab === 'applications') {
    showRoute('applied');
    return;
  }
  showRoute('jobs', false);
}

function showRoute(route = 'jobs', resetBrowseTab = true) {
  const config = ROUTES[route] || ROUTES.jobs;
  state.activeRoute = route;
  setRouteHeader(route);
  updateNavigation(route);
  document.body.classList.toggle('jobs-route', config.view === 'jobs');
  $$('.route-view').forEach((view) => view.classList.toggle('is-active', view.dataset.view === config.view));

  if (config.view === 'jobs') {
    if (resetBrowseTab && !['recommended', 'saved'].includes(state.browseTab)) {
      state.browseTab = 'recommended';
    }
    updateBrowseTabs();
    renderJobs();
    if (state.authenticated && state.resume === null && !state.resumeStatusLoading && !state.resumeStatusError) {
      loadResumeStatus();
    }
  }
  if (config.view === 'agent') renderAgent();
  if (config.view === 'applied') loadApplied();
  if (config.view === 'resume') loadResumeStatus();
  if (config.view === 'log') {
    startLiveLog();
    renderLogLines();
  }
  if (config.view === 'subscription') checkSubscriptionStatus();
  if (config.view === 'profile') renderProfile();
  if (config.view === 'settings') renderSettings();
  if (config.view === 'notifications') renderNotifications();
  if (config.view === 'interview') renderInterview();
  if (config.view === 'help') renderHelp();
}

function populateJobFilters() {
  const sources = [...new Set(state.allJobs.map((job) => job.source).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const locations = [...new Set(state.allJobs.map((job) => job.location).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const roles = [
    ...new Set([
      ...(state.roleRecommendations || []).map((r) => r.role_title),
      ...state.allJobs.map((job) => job.role_family).filter(Boolean),
    ]),
  ].sort((a, b) => a.localeCompare(b));

  const roleFilter = $('#roleFilter');
  if (roleFilter) {
    const current = roleFilter.value;
    roleFilter.innerHTML = '<option value="">All Roles</option>' + roles.map((r) => `<option value="${esc(r)}">${esc(r)}</option>`).join('');
    roleFilter.value = roles.includes(current) ? current : '';
  }
  const sourceFilter = $('#sourceFilter');
  const locationFilter = $('#locationFilter');
  if (sourceFilter) {
    const current = sourceFilter.value;
    sourceFilter.innerHTML = '<option value="">Source</option>' + sources.map((source) => `<option value="${esc(source)}">${esc(source)}</option>`).join('');
    sourceFilter.value = sources.includes(current) ? current : '';
  }
  if (locationFilter) {
    const current = locationFilter.value;
    locationFilter.innerHTML = '<option value="">Location</option>' + locations.map((location) => `<option value="${esc(location)}">${esc(location)}</option>`).join('');
    locationFilter.value = locations.includes(current) ? current : '';
  }
}

function renderRecommendedRolesShelf() {
  const shelf = $('#recommendedRolesShelf');
  const chipsContainer = $('#recommendedRolesChips');
  if (!shelf || !chipsContainer) return;
  const recs = state.roleRecommendations || [];
  if (!recs.length) {
    shelf.classList.add('is-hidden');
    return;
  }
  shelf.classList.remove('is-hidden');
  chipsContainer.innerHTML = recs.map((r) => {
    const active = state.jobFilters.role === r.role_title;
    return `
      <button class="role-recommendation-chip ${active ? 'is-active' : ''}" type="button" data-action="filter-role-chip" data-role="${esc(r.role_title)}">
        <i class="ti ti-sparkles" aria-hidden="true"></i>
        <span>${esc(r.role_title)}</span>
        <span class="chip-fit">${Math.round(r.fit_score)}% fit</span>
      </button>
    `;
  }).join('');
}

function scoreBand(score) {
  if (score >= .75) return { key: 'strong', title: 'Strong alignment', description: 'Roles closest to your current resume', className: '', color: 'mint' };
  if (score >= .5) return { key: 'review', title: 'Worth reviewing', description: 'Good signals with a little more to check', className: 'review', color: 'blue' };
  return { key: 'other', title: 'Other matches', description: 'Roles A-Jent found, with a lighter signal', className: 'other', color: 'gray' };
}

function companyMarkStyle(company) {
  const colors = [
    ['#1d2723', '#ffffff'],
    ['#3869c8', '#ffffff'],
    ['#e7f6ef', '#087455'],
    ['#c86045', '#ffffff'],
    ['#13211a', '#ffffff'],
    ['#eef3ef', '#1d2723'],
    ['#dff2e7', '#087455'],
  ];
  const value = [...String(company || 'J')].reduce((sum, char) => sum + char.charCodeAt(0), 0);
  const [background, color] = colors[value % colors.length];
  return `background:${background};color:${color}`;
}

function renderJobResult(job) {
  const band = scoreBand(job.score);
  const percent = Math.round(job.score * 100);
  const found = fmtAgo(job.found_at) || 'Time not returned';
  const selected = state.selectedJobId === job.id;
  const actionState = job.url ? '' : ' disabled';

  const skillsHtml = (job.matched_skills && job.matched_skills.length)
    ? `<div class="job-result-skills">${job.matched_skills.slice(0, 4).map(s => `<span class="skill-tag"><i class="ti ti-check" aria-hidden="true"></i>${esc(s)}</span>`).join('')}${job.matched_skills.length > 4 ? `<span class="skill-tag">+${job.matched_skills.length - 4} more</span>` : ''}</div>`
    : '';

  const missingHtml = (job.missing_required_skills && job.missing_required_skills.length)
    ? `<div class="job-result-skills">${job.missing_required_skills.slice(0, 2).map(s => `<span class="missing-tag"><i class="ti ti-alert-circle" aria-hidden="true"></i>Missing: ${esc(s)}</span>`).join('')}</div>`
    : '';

  const workModeBadge = job.work_mode
    ? `<span class="workmode-badge ${job.work_mode.toLowerCase().includes('remote') ? 'remote' : ''}">${esc(job.work_mode)}</span>`
    : '';

  const bookmarkBtn = `<button class="bookmark-btn ${job.is_saved ? 'is-saved' : ''}" type="button" data-action="toggle-save-job" data-job-id="${esc(job.id)}" aria-label="${job.is_saved ? 'Remove from saved' : 'Save job'}"><i class="ti ${job.is_saved ? 'ti-bookmark-filled' : 'ti-bookmark'}" aria-hidden="true"></i><span>${job.is_saved ? 'Saved' : 'Save'}</span></button>`;

  return `<article class="job-result ${band.className}${selected ? ' is-selected' : ''}" data-job-id="${esc(job.id)}">
    <div class="job-result-main">
      <button class="job-result-select" type="button" data-action="select-job" data-job-id="${esc(job.id)}" aria-label="Open role details for ${esc(job.title)} at ${esc(job.company)}" aria-pressed="${selected}">
        <span class="company-mark" style="${companyMarkStyle(job.company)}">${esc(safeInitial(job.company))}</span>
        <span class="job-result-identity">
          <span class="job-result-kicker">
            <span class="job-age">${esc(found)}</span>
            <span class="source-badge">${esc(job.source)}</span>
            ${workModeBadge}
          </span>
          <span class="job-result-title">${esc(job.title)}</span>
          <span class="job-result-company">${esc(job.company)}</span>
        </span>
      </button>
      ${skillsHtml}
      ${missingHtml}
      <div class="job-result-facts" aria-label="Role facts">
        <span><i class="ti ti-map-pin" aria-hidden="true"></i>${esc(job.location || 'Location not returned')}</span>
        <span><i class="ti ti-clock" aria-hidden="true"></i>${esc(found)}</span>
        <span><i class="ti ti-file-text" aria-hidden="true"></i>${esc(job.role_family || 'Resume matched')}</span>
      </div>
      <div class="job-result-actions">
        ${bookmarkBtn}
        <span class="job-result-source">Found by A-Jent</span>
        <button class="ghost-button" type="button" data-action="open-role" data-job-id="${esc(job.id)}"${actionState}>Open role <i class="ti ti-arrow-up-right" aria-hidden="true"></i></button>
        <button class="icon-button" type="button" data-action="copy-role" data-job-id="${esc(job.id)}" aria-label="Copy role link"${actionState}><i class="ti ti-link" aria-hidden="true"></i></button>
      </div>
    </div>
    <aside class="job-score-panel" aria-label="${percent}% resume match">
      <span class="job-score-kicker">Resume match</span>
      <strong class="job-score-number">${percent}%</strong>
      <span class="job-score-label">${esc(band.title)}</span>
      <div class="job-score-bar"><span style="width:${percent}%"></span></div>
      <span class="job-score-note">${esc(job.match_tier || 'Explainable match')}</span>
    </aside>
  </article>`;
}

function renderMatchBand(band, jobs) {
  if (!jobs.length) return '';
  const className = band.className || (band.key === 'review' ? 'review' : band.key === 'other' ? 'other' : '');
  return `<section class="match-band ${className}"><div class="band-label"><div><h3>${esc(band.title)}</h3><p>${esc(band.description)}</p></div><span class="band-counter">${String(jobs.length).padStart(2, '0')} roles</span></div><div class="job-result-list">${jobs.map(renderJobResult).join('')}</div></section>`;
}

function readJobFilters() {
  state.jobFilters = {
    query: ($('#searchInput')?.value || '').trim(),
    role: $('#roleFilter')?.value || '',
    source: $('#sourceFilter')?.value || '',
    location: $('#locationFilter')?.value || '',
    minimumScore: Number($('#scoreFilter')?.value || 0),
    date: $('#dateFilter')?.value || '',
    remoteOnly: Boolean(state.jobFilters.remoteOnly),
  };
  state.jobSort = $('#sortSelect')?.value === 'recent' ? 'recent' : 'score';
}

function getActiveJobFilters() {
  const filters = state.jobFilters;
  return [
    filters.query ? { key: 'query', label: `Search: ${filters.query}` } : null,
    filters.role ? { key: 'role', label: `Role: ${filters.role}` } : null,
    filters.source ? { key: 'source', label: `Source: ${filters.source}` } : null,
    filters.location ? { key: 'location', label: `Location: ${filters.location}` } : null,
    filters.minimumScore ? { key: 'minimumScore', label: `${Math.round(filters.minimumScore * 100)}%+ match` } : null,
    filters.date ? { key: 'date', label: filters.date === 'today' ? 'Posted today' : 'Posted this week' } : null,
    filters.remoteOnly ? { key: 'remoteOnly', label: 'Remote only' } : null,
  ].filter(Boolean);
}

function updateJobFilterSummary(resultCount = state.filteredJobs.length, matchedCount = null) {
  const active = getActiveJobFilters();
  const count = active.length;
  const countEl = $('#filterCount');
  if (countEl) countEl.textContent = String(count).padStart(2, '0');
  const utilityCount = $('#utilityFilterCount');
  if (utilityCount) utilityCount.textContent = String(count).padStart(2, '0');
  const status = $('#filterStatus');
  const matchSummary = matchedCount === null
    ? ''
    : ` · ${formatCount(matchedCount)} matched at ${Math.round(state.matchThreshold * 100)}%+ · ${formatCount(resultCount - matchedCount)} other roles`;
  if (status) status.textContent = `${active.length ? `${active.map((item) => item.label).join(' · ')} · ` : ''}Showing ${formatCount(resultCount)} role${resultCount === 1 ? '' : 's'}${matchSummary} · sorted by ${state.jobSort === 'recent' ? 'most recent' : 'strongest alignment'}`;
  const chips = $('#activeFilterChips');
  if (chips) chips.innerHTML = active.length ? active.map((item) => `<button class="active-filter-chip" type="button" data-action="remove-filter" data-filter-key="${esc(item.key)}">${esc(item.label)} <i class="ti ti-x" aria-hidden="true"></i></button>`).join('') : '<span class="active-filter-empty">No active filters</span>';
  $('#remoteFilter')?.classList.toggle('is-active', state.jobFilters.remoteOnly);
  $('#remoteFilter')?.setAttribute('aria-pressed', String(state.jobFilters.remoteOnly));
  $('#scoreFilterChip')?.classList.toggle('is-active', state.jobFilters.minimumScore >= .7);
  $('#scoreFilterChip')?.setAttribute('aria-pressed', String(state.jobFilters.minimumScore >= .7));
  renderJobsUtility(active);
}

function renderJobsUtility(activeFilters = getActiveJobFilters()) {
  const displayName = state.user?.name || state.user?.email?.split('@')[0] || 'Your workspace';
  const email = state.user?.email || 'Not signed in';
  const applicationCount = Array.isArray(state.applied?.jobs) ? state.applied.jobs.length : 0;
  const savedCount = state.allJobs.filter((j) => j.is_saved).length;

  if ($('#utilityAvatar')) $('#utilityAvatar').textContent = safeInitial(displayName);
  if ($('#utilityUserName')) $('#utilityUserName').textContent = displayName;
  if ($('#utilityUserEmail')) $('#utilityUserEmail').textContent = email;
  if ($('#utilityApplicationsCount')) $('#utilityApplicationsCount').textContent = formatCount(applicationCount);
  if ($('#jobsApplicationsTabCount')) $('#jobsApplicationsTabCount').textContent = formatCount(applicationCount);
  if ($('#utilitySavedCount')) $('#utilitySavedCount').textContent = formatCount(savedCount);
  if ($('#jobsSavedTabCount')) $('#jobsSavedTabCount').textContent = formatCount(savedCount);
  if ($('#utilityFilterCount')) $('#utilityFilterCount').textContent = String(activeFilters.length).padStart(2, '0');
  if ($('#utilityFilterSummary')) $('#utilityFilterSummary').textContent = activeFilters.length ? activeFilters.map((item) => item.label).join(' · ') : 'No active filters';
}

function renderJobsLoading() {
  const grid = $('#jobsGrid');
  if (!grid) return;
  $('#resultsCount').textContent = 'Loading…';
  grid.innerHTML = `<div class="job-skeleton-list" aria-label="Loading roles" aria-busy="true">${[0, 1, 2].map(() => `<div class="job-skeleton"><span class="skeleton-mark"></span><span class="skeleton-lines"><i></i><i></i><i></i></span><span class="skeleton-score"><i></i><i></i></span></div>`).join('')}</div>`;
}

function renderJobsError(message) {
  const grid = $('#jobsGrid');
  if (!grid) return;
  grid.innerHTML = `<div class="empty-state jobs-empty-state surface"><div><i class="ti ti-refresh-alert" aria-hidden="true"></i><h3>Jobs could not refresh</h3><p>${esc(message || 'A-Jent could not read the latest jobs response.')}</p><button class="primary-button" type="button" data-action="retry-jobs">Retry jobs</button></div></div>`;
}

function renderJobs(jobs = null) {
  if (state.jobLoadState === 'loading') { renderJobsLoading(); return; }
  populateJobFilters();
  readJobFilters();
  renderRecommendedRolesShelf();

  let list = jobs || state.allJobs;

  // Filter by browse tab
  if (state.browseTab === 'saved') {
    list = list.filter((j) => j.is_saved);
  }

  const { query, role, source, location, minimumScore, date, remoteOnly } = state.jobFilters;
  let filtered = list.filter((job) => {
    const searchable = `${job.title} ${job.company} ${(job.matched_skills || []).join(' ')}`.toLowerCase();
    const locationText = (job.location || '').toLowerCase();
    const workMode = (job.work_mode || '').toLowerCase();
    const roleMatch = !role || (job.role_family && job.role_family.toLowerCase().includes(role.toLowerCase())) || job.title.toLowerCase().includes(role.toLowerCase());
    return (
      (!query || searchable.includes(query.toLowerCase())) &&
      roleMatch &&
      (!source || job.source === source) &&
      (!location || job.location === location) &&
      job.score >= minimumScore &&
      isWithinDate(job.found_at, date) &&
      (!remoteOnly || locationText.includes('remote') || workMode.includes('remote'))
    );
  });

  filtered.sort((a, b) => (
    Number(b.is_match) - Number(a.is_match) ||
    (state.jobSort === 'recent'
      ? (new Date(b.found_at).getTime() || 0) - (new Date(a.found_at).getTime() || 0) || b.score - a.score
      : b.score - a.score || (new Date(b.found_at).getTime() || 0) - (new Date(a.found_at).getTime() || 0))
  ));

  state.filteredJobs = filtered;
  $('#resultsCount').textContent = `${formatCount(filtered.length)} role${filtered.length === 1 ? '' : 's'}`;
  const matchedJobs = filtered.filter((job) => job.is_match);
  const otherJobs = filtered.filter((job) => !job.is_match);
  updateJobFilterSummary(filtered.length, matchedJobs.length);

  const grid = $('#jobsGrid');
  if (!grid) return;
  if (!filtered.length) {
    if (state.jobLoadState === 'error' && !state.allJobs.length) {
      renderJobsError('The jobs service did not return a usable response. Your workspace is still available.');
    } else if (state.browseTab === 'saved') {
      grid.innerHTML = `<div class="empty-state jobs-empty-state surface"><div><i class="ti ti-bookmark-off" aria-hidden="true"></i><h3>No saved roles yet</h3><p>Click the bookmark icon on any recommended job to save it to your shortlist.</p><button class="outline-button" type="button" data-browse-tab="recommended">Browse recommended jobs</button></div></div>`;
    } else {
      const hasResume = state.resume?.has_resume === true;
      const checkingResume = state.resumeStatusLoading || (state.resume === null && !state.resumeStatusError);
      const title = state.allJobs.length
        ? 'No roles match these filters'
        : checkingResume
          ? 'Checking resume status…'
          : state.resumeStatusError
            ? 'Resume status unavailable'
            : hasResume
              ? 'No roles returned yet'
              : 'Upload a resume to start';
      const description = state.allJobs.length
        ? 'Clear one filter to widen the field without losing your place.'
        : checkingResume
          ? 'Checking whether a primary resume is ready for personalized matching.'
          : state.resumeStatusError
            ? 'Open the Resume section to check your document and retry the status request.'
            : hasResume
              ? 'Your primary resume is ready. Start a search to find matching roles from connected sources.'
              : 'A primary resume is required before A-Jent can match and show recommended roles.';
      const action = state.allJobs.length
        ? '<button class="outline-button" type="button" data-action="reset-filters">Clear filters</button>'
        : checkingResume
          ? ''
          : hasResume
            ? '<button class="outline-button" type="button" data-action="start-search">Start job search</button><div class="search-status-banner is-hidden" role="status"></div>'
            : `<button class="outline-button" type="button" data-action="focus-upload">${state.resumeStatusError ? 'Check resume' : 'Upload resume'}</button>`;
      grid.innerHTML = `<div class="empty-state jobs-empty-state surface"><div><i class="ti ti-search-off" aria-hidden="true"></i><h3>${title}</h3><p>${description}</p>${action}</div></div>`;
    }
    state.selectedJobId = null;
    renderRoleDetails(null);
    closeRoleDetails({ restoreFocus: false });
    return;
  }
  grid.innerHTML = renderMatchBand(
    { title: `Matched roles · ${Math.round(state.matchThreshold * 100)}%+`, description: 'Qualified by your threshold and search filters', className: '' },
    matchedJobs
  ) + renderMatchBand(
    { title: 'Other roles', description: 'Below your threshold or outside the search filters', className: 'other' },
    otherJobs
  );
  if (!state.selectedJobId || !filtered.some((job) => job.id === state.selectedJobId)) state.selectedJobId = filtered[0].id;
  renderRoleDetails(filtered.find((job) => job.id === state.selectedJobId) || filtered[0]);
}

function findJobById(id) {
  return state.allJobs.find((item) => item.id === String(id)) || state.filteredJobs.find((item) => item.id === String(id)) || null;
}

function jobFromEvent(event) {
  const node = event?.target?.closest('[data-job-id]');
  return findJobById(node?.dataset.jobId) || findJobById(state.selectedJobId);
}

function renderRoleDetails(job) {
  const container = $('#roleDetailsContent');
  if (!container) return;
  if (!job) {
    container.innerHTML = `<div class="detail-empty"><div><i class="ti ti-layout-sidebar-right" aria-hidden="true"></i><h2>Select a role</h2><p>Choose a match from the results to review the local score and source details.</p></div></div>`;
    return;
  }
  const percent = Math.round(job.score * 100);
  const band = scoreBand(job.score);
  const found = fmtAgo(job.found_at) || 'Not returned';
  const appStatus = job.application_status || 'interested';
  const appStatusLabel = formatAppliedStatus({ status: appStatus });
  const appStatusClass = appliedStatusClass(appStatus);

  // Component breakdown
  const comp = job.component_scores || {};
  const hasComp = Object.keys(comp).length > 0;
  const compHtml = hasComp ? `
    <div style="margin-top:12px;display:flex;flex-direction:column;gap:6px;">
      <div style="display:flex;justify-content:space-between;font-size:11px;"><span>Required skills (40% of score)</span><strong>${Math.round(comp.required_skills ?? 0)}%</strong></div>
      <div style="display:flex;justify-content:space-between;font-size:11px;"><span>Role affinity (20% of score)</span><strong>${Math.round(comp.role_affinity ?? 0)}%</strong></div>
      <div style="display:flex;justify-content:space-between;font-size:11px;"><span>Preferred skills (8% of score)</span><strong>${Math.round(comp.preferred_skills ?? 0)}%</strong></div>
      <div style="display:flex;justify-content:space-between;font-size:11px;"><span>Experience alignment (12% of score)</span><strong>${Math.round(comp.experience_alignment ?? 0)}%</strong></div>
      <div style="display:flex;justify-content:space-between;font-size:11px;"><span>TF-IDF lexical similarity (20% of score)</span><strong>${Math.round(job.lexical_similarity * 100)}%</strong></div>
    </div>` : '';

  // Skills lists
  const matchedPills = (job.matched_skills && job.matched_skills.length)
    ? `<div class="job-result-skills" style="margin-top:8px;">${job.matched_skills.map(s => `<span class="skill-tag"><i class="ti ti-check" aria-hidden="true"></i>${esc(s)}</span>`).join('')}</div>`
    : '<p style="font-size:12px;color:var(--muted);margin-top:6px;">No required skills directly verified in resume.</p>';

  const missingPills = (job.missing_required_skills && job.missing_required_skills.length)
    ? `<div class="job-result-skills" style="margin-top:8px;">${job.missing_required_skills.map(s => `<span class="missing-tag"><i class="ti ti-alert-circle" aria-hidden="true"></i>${esc(s)}</span>`).join('')}</div>`
    : '<p style="font-size:12px;color:var(--mint-deep);margin-top:6px;"><i class="ti ti-check" aria-hidden="true"></i> No missing required skills identified.</p>';

  container.innerHTML = `
    <div class="detail-header">
      <div>
        <div class="eyebrow">Role details</div>
        <div class="detail-status">Selected from results</div>
      </div>
      <button class="icon-button detail-close" id="roleDetailsClose" type="button" data-action="close-details" aria-label="Close role details"><i class="ti ti-x" aria-hidden="true"></i></button>
    </div>

    <div class="detail-job-head">
      <span class="company-mark" style="${companyMarkStyle(job.company)}">${esc(safeInitial(job.company))}</span>
      <div>
        <h2 id="roleDetailsTitle">${esc(job.title)}</h2>
        <p>${esc(job.company)}</p>
      </div>
    </div>

    <div style="display:flex;gap:8px;margin-bottom:14px;">
      <button class="bookmark-btn ${job.is_saved ? 'is-saved' : ''}" type="button" data-action="toggle-save-job" data-job-id="${esc(job.id)}" style="flex:1;justify-content:center;">
        <i class="ti ${job.is_saved ? 'ti-bookmark-filled' : 'ti-bookmark'}" aria-hidden="true"></i>
        <span>${job.is_saved ? 'Saved to shortlist' : 'Save to shortlist'}</span>
      </button>
    </div>

    <div class="match-coordinate">
      <div class="match-coordinate-row">
        <div>
          <div class="eyebrow text-mint">Resume match</div>
          <div class="coordinate-score">${percent}%</div>
        </div>
        <div class="coordinate-label">${esc(band.title)}<span>${esc(job.match_tier || 'Explainable match')}</span></div>
      </div>
      <div class="coordinate-ticks" aria-label="${percent}% match">
        ${[0, 1, 2, 3, 4].map((tick) => `<span class="${tick < Math.ceil(percent / 20) ? 'is-on' : ''}"></span>`).join('')}
      </div>
      <div class="coordinate-bar"><span style="width:${percent}%"></span></div>
      ${compHtml}
    </div>

    <dl class="detail-list">
      <div><dt>Location</dt><dd>${esc(job.location || 'Location not returned')}</dd></div>
      <div><dt>Arrangement</dt><dd>${esc(job.work_mode || 'Not specified')}</dd></div>
      <div><dt>Seniority</dt><dd>${esc(job.seniority || 'Entry level')}</dd></div>
      <div><dt>Found by A-Jent</dt><dd class="mono">${esc(found)}</dd></div>
      <div><dt>Source</dt><dd class="mono">${esc(job.source.toUpperCase())}</dd></div>
    </dl>

    <div class="detail-section">
      <div class="detail-section-heading"><h3>Verified skills in resume</h3><span class="panel-note">MATCHED</span></div>
      ${matchedPills}
    </div>

    <div class="detail-section">
      <div class="detail-section-heading"><h3>Missing job requirements</h3><span class="panel-note">UNVERIFIED</span></div>
      ${missingPills}
    </div>

    <div class="detail-section">
      <h3><i class="ti ti-file-text" aria-hidden="true"></i>Explainable match breakdown</h3>
      <p style="font-size:12px;line-height:1.5;color:var(--ink);">${esc(job.explanation || 'Score reflects deterministic coverage of required/preferred skills and role affinity from your primary resume.')}</p>
    </div>

    <div class="detail-section">
      <div class="detail-section-heading"><h3>Application lifecycle</h3><span class="panel-note">TRACK PROGRESS</span></div>
      <div class="application-manager-box">
        <label style="display:block;font-size:11px;font-weight:700;text-transform:uppercase;color:var(--muted);margin-bottom:4px;">Application status</label>
        <select class="app-status-select" id="drawerAppStatus" aria-label="Application status">
          <option value="interested" ${appStatus === 'interested' ? 'selected' : ''}>Interested</option>
          <option value="ready_to_apply" ${appStatus === 'ready_to_apply' ? 'selected' : ''}>Ready to apply</option>
          <option value="applied" ${appStatus === 'applied' ? 'selected' : ''}>Applied</option>
          <option value="interview" ${appStatus === 'interview' ? 'selected' : ''}>Interview</option>
          <option value="offer" ${appStatus === 'offer' ? 'selected' : ''}>Offer</option>
          <option value="rejected" ${appStatus === 'rejected' ? 'selected' : ''}>Rejected</option>
          <option value="withdrawn" ${appStatus === 'withdrawn' ? 'selected' : ''}>Withdrawn</option>
        </select>
        <label style="display:block;font-size:11px;font-weight:700;text-transform:uppercase;color:var(--muted);margin-bottom:4px;">Date applied (optional)</label>
        <input type="date" id="drawerAppDate" class="filter-control" style="width:100%;min-height:36px;margin-bottom:8px;" value="${esc(job.applied_at ? job.applied_at.split('T')[0] : '')}" />
        <label style="display:block;font-size:11px;font-weight:700;text-transform:uppercase;color:var(--muted);margin-bottom:4px;">Notes &amp; tracking</label>
        <textarea id="drawerAppNote" class="app-note-input" placeholder="Add recruiter contact, interview round notes, or follow-up dates...">${esc(job.application_note || '')}</textarea>
        <button class="primary-button" type="button" data-action="save-app-status" data-job-id="${esc(job.id)}" style="width:100%;"><i class="ti ti-device-floppy" aria-hidden="true"></i> Save application status</button>
      </div>
    </div>

    <div class="detail-actions" style="margin-top:16px;">
      <button class="dark-button" type="button" data-action="open-role" data-job-id="${esc(job.id)}" ${job.url ? '' : 'disabled'}>Open role on employer site <i class="ti ti-arrow-up-right" aria-hidden="true"></i></button>
      <button class="outline-button" type="button" data-action="copy-role" data-job-id="${esc(job.id)}" aria-label="Copy role link" ${job.url ? '' : 'disabled'}><i class="ti ti-link" aria-hidden="true"></i></button>
    </div>
    <p style="font-size:11px;color:var(--muted);margin-top:6px;line-height:1.4;">Note: Clicking the external link opens the employer listing and does not mark the job as applied.</p>

    <div class="detail-footer">
      <span>Role <span class="mono">${String(state.filteredJobs.indexOf(job) + 1).padStart(2, '0')}</span> of ${state.filteredJobs.length}</span>
      <span class="detail-nav">
        <button class="outline-button" type="button" data-action="previous-role" aria-label="Previous role"><i class="ti ti-chevron-left" aria-hidden="true"></i></button>
        <button class="outline-button" type="button" data-action="next-role" aria-label="Next role"><i class="ti ti-chevron-right" aria-hidden="true"></i></button>
      </span>
    </div>`;
}

function openRoleDetails(job, trigger = null) {
  if (!job) return;
  const details = $('#roleDetails');
  const scrim = $('#roleDetailsScrim');
  if (!details || !scrim) return;
  state.selectedJobId = job.id;
  state.detailOpen = true;
  state.lastDetailTrigger = trigger || document.activeElement;
  renderRoleDetails(job);
  details.classList.remove('is-hidden');
  scrim.classList.remove('is-hidden');
  document.body.classList.add('role-drawer-open');
  window.requestAnimationFrame(() => $('#roleDetailsClose')?.focus());
}

function closeRoleDetails({ restoreFocus = true } = {}) {
  state.detailOpen = false;
  $('#roleDetails')?.classList.add('is-hidden');
  $('#roleDetailsScrim')?.classList.add('is-hidden');
  document.body.classList.remove('role-drawer-open');
  const trigger = state.lastDetailTrigger;
  state.lastDetailTrigger = null;
  if (restoreFocus && trigger?.isConnected) window.requestAnimationFrame(() => trigger.focus());
}

function selectJob(id, trigger = null) {
  const job = findJobById(id);
  if (!job) return;
  state.selectedJobId = job.id;
  renderJobs();
  const renderedTrigger = $$('[data-action="select-job"]').find((element) => element.dataset.jobId === job.id);
  openRoleDetails(job, renderedTrigger || trigger);
}

function removeFilter(key) {
  if (key === 'query') $('#searchInput').value = '';
  if (key === 'source') $('#sourceFilter').value = '';
  if (key === 'location') $('#locationFilter').value = '';
  if (key === 'minimumScore') $('#scoreFilter').value = '0';
  if (key === 'date') $('#dateFilter').value = '';
  if (key === 'remoteOnly') state.jobFilters.remoteOnly = false;
  renderJobs();
}

function resetFilters() {
  ['searchInput', 'sourceFilter', 'locationFilter', 'dateFilter'].forEach((id) => { const el = $(`#${id}`); if (el) el.value = ''; });
  const score = $('#scoreFilter');
  if (score) score.value = '0';
  state.jobFilters.remoteOnly = false;
  renderJobs();
}

function selectRelativeJob(direction) {
  if (!state.filteredJobs.length) return;
  const current = Math.max(0, state.filteredJobs.findIndex((job) => job.id === state.selectedJobId));
  const next = (current + direction + state.filteredJobs.length) % state.filteredJobs.length;
  selectJob(state.filteredJobs[next].id, state.lastDetailTrigger);
}

function renderAgent() {
  const stats = state.stats || {};
  const last = stats.last_cycle || null;
  const cycles = Array.isArray(stats.recent_cycles) ? stats.recent_cycles : [];
  const outcomes = [
    { label: 'Roles seen', value: formatCount(stats.total_seen), suffix: 'all sources', color: 'mint', ticks: 4 },
    { label: 'Matches found', value: formatCount(stats.total_matches), suffix: 'qualified roles', color: 'soft', ticks: 3 },
    { label: 'Applications sent', value: formatCount(stats.total_applied), suffix: 'from the agent queue', color: 'warm', ticks: 2 },
  ];
  $('#agentOutcomes').innerHTML = outcomes.map((item) => `<div class="outcome-cell"><div class="outcome-label">${item.label}</div><div class="outcome-value"><strong>${esc(item.value)}</strong><span>${item.suffix}</span></div><div class="outcome-ticks">${[0, 1, 2, 3, 4].map((tick) => `<span class="${tick < item.ticks ? 'is-on' : ''}"></span>`).join('')}</div></div>`).join('');
  $('#agentLastChecked').textContent = last?.timestamp ? `${fmtAgo(last.timestamp)} · source results available` : 'No completed cycle returned';
  const newMatches = last?.new_matches;
  $('#latestSearchPanel').innerHTML = `<div class="latest-summary"><div><strong>${esc(newMatches == null ? '—' : formatCount(newMatches))}</strong><span>new matches</span></div><div class="cycle-status"><strong>${last ? 'Search finished' : 'Waiting for a cycle'}</strong><span>${last?.timestamp ? esc(fmtAgo(last.timestamp)) : 'last_cycle not returned'}</span></div></div><div class="metric-grid"><div class="metric"><strong>${esc(last?.total_fetched == null ? '—' : formatCount(last.total_fetched))}</strong><label>Roles fetched</label></div><div class="metric"><strong>${esc(last?.unseen == null ? '—' : formatCount(last.unseen))}</strong><label>Unseen roles</label></div><div class="metric"><strong>${esc(last?.passed_location_filter == null ? '—' : formatCount(last.passed_location_filter))}</strong><label>Passed filters</label></div><div class="metric match"><strong>${esc(newMatches == null ? '—' : formatCount(newMatches))}</strong><label>New matches</label></div></div>`;
  renderSourceBreakdown(stats.source_breakdown || {});
  renderCycleHistory(cycles);
  renderAgentApplications();
  renderLogLines();
}

function renderSourceBreakdown(sourceBreakdown) {
  const entries = Object.entries(sourceBreakdown).filter(([, count]) => Number.isFinite(Number(count))).sort((a, b) => Number(b[1]) - Number(a[1])).slice(0, 8);
  const max = Math.max(...entries.map(([, count]) => Number(count)), 1);
  $('#sourceBreakdown').innerHTML = entries.length ? `<div class="source-list">${entries.map(([name, count]) => `<div class="source-row"><span class="source-name">${esc(name)}</span><span class="source-track"><span class="source-fill" style="width:${(Number(count) / max) * 100}%"></span></span><span class="source-count">${esc(formatCount(count))}</span></div>`).join('')}</div>` : '<div class="empty-state"><div><i class="ti ti-chart-bar-off" aria-hidden="true"></i><p>No source totals returned by the current stats response.</p></div></div>';
}

function renderCycleHistory(cycles) {
  const rows = [...cycles].reverse().slice(0, 10);
  $('#cycleHistory').innerHTML = rows.length ? rows.map((cycle) => `<div class="history-row"><span class="history-time">${esc(fmtAgo(cycle.timestamp) || 'time not returned')}</span><div class="history-main"><strong>Search completed</strong><span>${esc(cycle.total_fetched == null ? '—' : formatCount(cycle.total_fetched))} fetched · ${esc(cycle.unseen == null ? '—' : formatCount(cycle.unseen))} unseen · ${esc(cycle.passed_location_filter == null ? '—' : formatCount(cycle.passed_location_filter))} passed</span></div><div class="history-score"><strong>${esc(cycle.new_matches == null ? '—' : formatCount(cycle.new_matches))}</strong><span>new matches</span></div></div>`).join('') : '<div class="empty-state"><div><i class="ti ti-history" aria-hidden="true"></i><p>No completed cycles returned yet.</p></div></div>';
}

function formatAppliedStatus(job) {
  if (job?.status === 'in_progress') return String({ starting: 'Starting', checking_login: 'Checking login', navigating: 'Opening job page', finding_apply_button: 'Finding apply button', filling_form: 'Filling form', submitting: 'Submitting' }[job.progress_stage] || 'In progress');
  return String(job?.status || 'Interested').replace(/_/g, ' ');
}

function appliedStatusClass(status) {
  const map = {
    interested: 'status-interested',
    ready_to_apply: 'status-ready_to_apply',
    applied: 'status-applied',
    interview: 'status-interview',
    offer: 'status-offer',
    rejected: 'status-rejected',
    withdrawn: 'status-withdrawn',
  };
  return map[status] || 'status-interested';
}

async function toggleSaveJob(jobId) {
  if (!jobId) return;
  try {
    const data = await fetchJSON('/api/save-job', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: jobId }),
    });
    if (data.success) {
      const isSaved = Boolean(data.is_saved);
      state.savedCount = Number(data.saved_count || 0);

      [state.allJobs, state.filteredJobs].forEach((list) => {
        const j = list.find((item) => item.id === String(jobId));
        if (j) j.is_saved = isSaved;
      });

      const savedTabCount = $('#jobsSavedTabCount');
      if (savedTabCount) savedTabCount.textContent = state.savedCount;
      const utilitySavedCount = $('#utilitySavedCount');
      if (utilitySavedCount) utilitySavedCount.textContent = state.savedCount;

      if (state.selectedJobId === String(jobId)) {
        const drawerJob = findJobById(jobId);
        if (drawerJob) renderRoleDetails(drawerJob);
      }

      renderJobs();
      showToast(isSaved ? 'Job saved to shortlist' : 'Job removed from shortlist');
    }
  } catch (err) {
    showToast(err.message || 'Could not update saved job', true);
  }
}

async function saveApplicationStatus(jobId) {
  if (!jobId) return;
  const statusEl = $('#drawerAppStatus');
  const dateEl = $('#drawerAppDate');
  const noteEl = $('#drawerAppNote');
  const status = statusEl?.value || 'interested';
  const date = dateEl?.value || '';
  const note = noteEl?.value || '';

  try {
    const data = await fetchJSON('/api/update-application-status', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        job_id: jobId,
        status: status,
        applied_at: date,
        note: note,
      }),
    });
    if (data.success) {
      [state.allJobs, state.filteredJobs].forEach((list) => {
        const j = list.find((item) => item.id === String(jobId));
        if (j) {
          j.application_status = status;
          if (date) j.applied_at = date;
          j.application_note = note;
        }
      });
      showToast(`Application updated: "${status.replace(/_/g, ' ')}"`);
      await loadApplied();
      const current = findJobById(jobId);
      if (current) renderRoleDetails(current);
    }
  } catch (err) {
    showToast(err.message || 'Failed to update application status', true);
  }
}

async function retryResumeExtraction() {
  const retryBtn = $('#retryExtractionBtn');
  if (retryBtn) {
    retryBtn.disabled = true;
    retryBtn.innerHTML = '<i class="ti ti-loader-2 ti-spin" aria-hidden="true"></i> Re-extracting…';
  }
  try {
    const data = await fetchJSON('/api/retry-resume-extraction', { method: 'POST' });
    if (!data.success) throw new ApiError(data.error || 'Retry extraction failed.');
    showToast(`Extraction succeeded: ${(data.chars_extracted || 0).toLocaleString()} characters analyzed.`);
    await loadResumeStatus();
    await loadAll();
  } catch (err) {
    showToast(err.message || 'Retry extraction failed.', true);
  } finally {
    if (retryBtn) {
      retryBtn.disabled = false;
      retryBtn.innerHTML = '<i class="ti ti-refresh" aria-hidden="true"></i> Retry extraction';
    }
  }
}

function renderAgentApplications() {
  const jobs = Array.isArray(state.applied.jobs) ? state.applied.jobs.slice(0, 5) : [];
  $('#agentApplicationQueue').innerHTML = jobs.length ? jobs.map(renderApplicationRow).join('') + '<div class="application-empty">Statuses reflect the agent response. If a submission fails, A-Jent keeps the backend note here and leaves the source link available.</div>' : '<div class="application-empty">No application records returned yet. A-Jent will keep this space available when the application service responds.</div>';
}

function renderApplicationRow(job) {
  const status = job.status === 'submitted' ? 'done' : job.status === 'failed' ? 'failed' : 'progress';
  return `<article class="application-row"><div><div class="application-title">${esc(job.title || 'Untitled role')}</div><div class="application-company">${esc(job.company || 'Company not returned')}</div><div class="application-meta"><span>${esc(job.platform || job.source || 'Source not returned')}</span><span>applied ${esc(fmtAgo(job.applied_at) || 'time not returned')}</span><span>stage: ${esc(job.progress_stage || job.status || 'unknown')}</span></div></div><div class="application-score"><strong>${job.score == null ? '—' : `${Math.round(formatScore(job.score) * 100)}%`}</strong><span class="application-status ${status}">${esc(formatAppliedStatus(job))}</span></div></article>`;
}

async function renderProfile() {
  const nameInput = $('#profileName');
  const emailInput = $('#profileEmail');
  const headlineInput = $('#profileHeadline');
  const skillsInput = $('#profileSkills');
  const rolesInput = $('#profileRoles');
  const expInput = $('#profileExperience');
  const locInput = $('#profileLocation');
  const ghInput = $('#profileGithub');
  const liInput = $('#profileLinkedin');
  const bioInput = $('#profileBio');

  if (emailInput && state.user?.email) {
    emailInput.value = state.user.email;
  }
  if (nameInput && state.user?.name && !nameInput.value) {
    nameInput.value = state.user.name;
  }

  try {
    const data = await fetchJSON('/api/profile');
    if (data?.success && data.profile) {
      const p = data.profile;
      if (nameInput) nameInput.value = p.name || state.user?.name || '';
      if (emailInput) emailInput.value = p.email || state.user?.email || '';
      if (headlineInput) headlineInput.value = p.headline || '';
      if (skillsInput) skillsInput.value = Array.isArray(p.skills) ? p.skills.join(', ') : (p.skills || '');
      if (rolesInput) rolesInput.value = Array.isArray(p.target_roles) ? p.target_roles.join(', ') : (p.target_roles || '');
      if (expInput) expInput.value = p.experience_years ?? 0;
      if (locInput) locInput.value = p.location || '';
      if (ghInput) ghInput.value = p.github_url || '';
      if (liInput) liInput.value = p.linkedin_url || '';
      if ($('#profilePortfolio')) $('#profilePortfolio').value = p.portfolio_url || '';
      if (bioInput) bioInput.value = p.bio || '';
    }
  } catch (err) {
    showToast('Could not load profile: ' + (err.message || 'Network error'), true);
  }
}

async function saveProfile() {
  const btn = $('#saveProfileBtn');
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<i class="ti ti-loader-2" aria-hidden="true"></i> Saving…';
  }

  const payload = {
    name: $('#profileName')?.value.trim() || '',
    headline: $('#profileHeadline')?.value.trim() || '',
    skills: $('#profileSkills')?.value.trim() || '',
    target_roles: $('#profileRoles')?.value.trim() || '',
    experience_years: parseFloat($('#profileExperience')?.value) || 0,
    location: $('#profileLocation')?.value.trim() || '',
    github_url: $('#profileGithub')?.value.trim() || '',
    linkedin_url: $('#profileLinkedin')?.value.trim() || '',
    portfolio_url: $('#profilePortfolio')?.value.trim() || '',
    bio: $('#profileBio')?.value.trim() || '',
  };

  try {
    const res = await fetchJSON('/api/profile', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (res?.success) {
      showToast('Profile updated successfully');
      if (payload.name && state.user) {
        state.user.name = payload.name;
        renderUser(state.user);
      }
    } else {
      throw new Error(res?.error || 'Save failed');
    }
  } catch (err) {
    showToast('Failed to save profile: ' + (err.message || 'Error'), true);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = '<i class="ti ti-device-floppy" aria-hidden="true"></i> Save profile';
    }
  }
}

async function renderSettings() {
  try {
    const data = await fetchJSON('/api/settings');
    if (data?.success && data.settings) {
      const s = data.settings;
      if ($('#settingSimThreshold')) $('#settingSimThreshold').value = s.similarity_threshold ?? 0.08;
      if ($('#settingInterval')) $('#settingInterval').value = s.check_interval_hours ?? 2;
      if ($('#settingLocations')) $('#settingLocations').value = Array.isArray(s.preferred_locations) ? s.preferred_locations.join(', ') : (s.preferred_locations || '');
      if ($('#settingLevels')) $('#settingLevels').value = Array.isArray(s.level_filters) ? s.level_filters.join(', ') : (s.level_filters || '');
      if ($('#settingPreferRemote')) $('#settingPreferRemote').checked = Boolean(s.prefer_remote);
      if ($('#settingHackathons')) $('#settingHackathons').checked = Boolean(s.unstop_include_hackathons);
      if ($('#settingAutoApplyEnabled')) $('#settingAutoApplyEnabled').checked = Boolean(s.auto_apply_enabled);
      if ($('#settingAutoApplyThreshold')) $('#settingAutoApplyThreshold').value = s.auto_apply_threshold ?? 0.25;
      if ($('#settingCoverLetter')) $('#settingCoverLetter').value = s.cover_letter_template || '';
    }
  } catch (err) {
    showToast('Could not load settings: ' + (err.message || 'Network error'), true);
  }
}

async function saveSettings() {
  const btn = $('#saveSettingsBtn');
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<i class="ti ti-loader-2" aria-hidden="true"></i> Saving…';
  }

  const payload = {
    similarity_threshold: parseFloat($('#settingSimThreshold')?.value) || 0.08,
    check_interval_hours: parseInt($('#settingInterval')?.value, 10) || 2,
    preferred_locations: $('#settingLocations')?.value.trim() || '',
    level_filters: $('#settingLevels')?.value.trim() || '',
    prefer_remote: $('#settingPreferRemote')?.checked ?? true,
    unstop_include_hackathons: $('#settingHackathons')?.checked ?? true,
    auto_apply_enabled: $('#settingAutoApplyEnabled')?.checked ?? false,
    auto_apply_threshold: parseFloat($('#settingAutoApplyThreshold')?.value) || 0.25,
    cover_letter_template: $('#settingCoverLetter')?.value || '',
  };

  try {
    const res = await fetchJSON('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (res?.success) {
      showToast('Settings saved successfully');
    } else {
      throw new Error(res?.error || 'Save failed');
    }
  } catch (err) {
    showToast('Failed to save settings: ' + (err.message || 'Error'), true);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = '<i class="ti ti-device-floppy" aria-hidden="true"></i> Save preferences';
    }
  }
}

async function renderNotifications() {
  const container = $('#notificationsChannelsList');
  if (!container) return;

  container.innerHTML = `<div class="empty-state surface" style="grid-column:1/-1;"><div><i class="ti ti-loader-2" aria-hidden="true"></i><h3>Checking configured channels…</h3><p>Querying delivery status from backend.</p></div></div>`;

  try {
    const data = await fetchJSON('/api/notifications/status');
    if (!data?.success || !Array.isArray(data.channels)) {
      container.innerHTML = `<div class="empty-state surface" style="grid-column:1/-1;"><div><i class="ti ti-alert-triangle" aria-hidden="true"></i><h3>Could not load channels</h3><p>Unable to retrieve notification channel status.</p></div></div>`;
      return;
    }

    const cardsHtml = data.channels.map((ch) => {
      const isReady = ch.configured;
      const badgeStyle = isReady
        ? 'background:var(--surface-mint);color:var(--mint-deep);border:1px solid #bde6d1;'
        : 'background:var(--surface-soft);color:var(--muted);border:1px solid var(--rule);';
      const icon = ch.type === 'email' ? 'ti-mail' : ch.type === 'mobile' ? 'ti-brand-telegram' : ch.type === 'webhook' ? 'ti-brand-discord' : 'ti-bolt';

      return `
        <article class="surface" style="padding:20px;display:flex;flex-direction:column;justify-content:space-between;gap:16px;">
          <div>
            <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:12px;">
              <div style="display:flex;align-items:center;gap:10px;">
                <span style="display:grid;place-items:center;width:36px;height:36px;border-radius:var(--radius-sm);background:var(--canvas);border:1px solid var(--rule);color:var(--ink);font-size:18px;">
                  <i class="ti ${icon}"></i>
                </span>
                <strong>${esc(ch.name)}</strong>
              </div>
              <span class="status-badge" style="${badgeStyle}">${isReady ? 'Active' : 'Not Configured'}</span>
            </div>
            <p style="font-size:12px;color:var(--muted);margin:0 0 10px;line-height:1.5;">${esc(ch.description)}</p>
          </div>
          <div style="padding-top:10px;border-top:1px solid var(--rule);font-size:11px;color:var(--faint);font-family:var(--font-mono);">
            <span>${esc(ch.requires)}</span>
          </div>
        </article>
      `;
    }).join('');

    container.innerHTML = cardsHtml;
  } catch (err) {
    container.innerHTML = `<div class="empty-state surface" style="grid-column:1/-1;"><div><i class="ti ti-alert-triangle" aria-hidden="true"></i><h3>Error loading notifications</h3><p>${esc(err.message || 'Network error')}</p></div></div>`;
  }
}



function renderInterview() {
  // Semantic layout rendered in HTML
}

function renderHelp() {
  // Semantic layout rendered in HTML
}

async function loadAll() {
  setConnection('A-Jent is checking the workspace');
  state.jobLoadState = 'loading';
  if (!state.allJobs.length) renderJobsLoading();
  const [statsResult, jobsResult, appliedResult] = await Promise.allSettled([fetchJSON('/api/stats'), fetchJSON('/api/jobs'), fetchJSON('/api/applied-jobs')]);
  const results = [statsResult, jobsResult, appliedResult];
  if (results.some((result) => result.status === 'rejected' && (result.reason?.status === 401 || result.reason?.status === 403))) {
    state.authenticated = false;
    state.jobLoadState = 'error';
    setAuthGate(true);
    setConnection('Session expired — sign in again', 'warning');
    return;
  }
  let hadError = false;
  if (statsResult.status === 'fulfilled') state.stats = statsResult.value;
  else hadError = true;
  if (jobsResult.status === 'fulfilled') {
    state.matchThreshold = Number(jobsResult.value?.match_threshold) || state.matchThreshold;
    state.allJobs = Array.isArray(jobsResult.value?.jobs) ? jobsResult.value.jobs.map(normalizeJob) : [];
    state.roleRecommendations = Array.isArray(jobsResult.value?.role_recommendations) ? jobsResult.value.role_recommendations : [];
    state.savedCount = Number(jobsResult.value?.saved_count || 0);
    state.jobLoadState = 'ready';
    $('#jobsStateBanner')?.classList.add('is-hidden');
    renderRecommendedRolesShelf();
    populateJobFilters();
    const savedTabCount = $('#jobsSavedTabCount');
    if (savedTabCount) savedTabCount.textContent = state.savedCount;
    const utilitySavedCount = $('#utilitySavedCount');
    if (utilitySavedCount) utilitySavedCount.textContent = state.savedCount;
    const browseCount = $('#jobsBrowseTabCount');
    if (browseCount) browseCount.textContent = state.allJobs.length;
  } else {
    hadError = true;
    state.jobLoadState = 'error';
    const banner = $('#jobsStateBanner');
    if (banner) {
      banner.innerHTML = `<strong>Jobs are showing the last successful results.</strong> ${esc(jobsResult.reason?.message || 'A-Jent could not refresh the jobs service.')} <button class="banner-action" type="button" data-action="retry-jobs">Retry jobs</button>`;
      banner.className = 'state-banner is-warning';
      banner.classList.remove('is-hidden');
    }
  }
  if (appliedResult.status === 'fulfilled') {
    state.applied = appliedResult.value;
  } else {
    hadError = true;
  }
  state.allJobs = state.allJobs.map(normalizeJob);
  renderJobs();
  renderJobsUtility();
  renderAgent();
  renderAgentApplications();
  renderApplied();
  checkSubscriptionStatus();
  const updated = $('#jobsUpdated');
  if (updated) updated.textContent = hadError ? 'last successful data · partial refresh' : `updated ${new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`;
  setConnection(hadError ? 'Some workspace sources are unavailable' : 'Search connected', hadError ? 'warning' : 'normal');
  $('#lastUpdated')?.remove();
}

async function loadApplied() {
  try {
    const data = await fetchJSON('/api/applied-jobs');
    state.applied = data || { jobs: [] };
    renderApplied();
    renderAgentApplications();
    renderJobsUtility();
    if (Number(data?.in_progress) > 0 && !state.appliedPoll) {
      state.appliedPoll = window.setInterval(() => { if (state.activeRoute === 'applied' || state.activeRoute === 'agent') loadApplied(); else { window.clearInterval(state.appliedPoll); state.appliedPoll = null; } }, 5000);
    } else if (!Number(data?.in_progress) && state.appliedPoll) {
      window.clearInterval(state.appliedPoll); state.appliedPoll = null;
    }
  } catch (error) {
    $('#appliedContent').innerHTML = `<div class="empty-state"><div><i class="ti ti-database-off" aria-hidden="true"></i><h3>Application service not connected</h3><p>${error.status === 401 || error.status === 403 ? 'Sign in to see application records returned for your workspace.' : 'Try again when the application service is available.'}</p></div></div>`;
  }
}

function renderApplied() {
  const allApplied = Array.isArray(state.applied?.jobs) ? state.applied.jobs : [];
  const statusFilter = $('#appliedStatusFilter')?.value || '';
  const jobs = statusFilter ? allApplied.filter((j) => (j.status || 'interested') === statusFilter) : allApplied;

  const appliedCountEl = $('#appliedCount');
  if (appliedCountEl) {
    appliedCountEl.textContent = `${formatCount(jobs.length)} of ${formatCount(allApplied.length)} record${allApplied.length === 1 ? '' : 's'}`;
  }

  const content = $('#appliedContent');
  if (!content) return;

  if (!jobs.length) {
    content.innerHTML = `<div class="empty-state"><div><i class="ti ti-send-off" aria-hidden="true"></i><h3>${statusFilter ? `No applications in "${statusFilter.replace(/_/g, ' ')}" status` : 'No tracked jobs yet'}</h3><p>${statusFilter ? 'Try selecting a different status filter or track more jobs from the Jobs view.' : 'Open any job detail drawer in the Jobs view to set its application status (Interested, Ready to Apply, Applied, Interview, Offer, Rejected, Withdrawn).'}</p></div></div>`;
    return;
  }

  content.innerHTML = `
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>Job &amp; Company</th>
            <th>Platform</th>
            <th>Match Score</th>
            <th>Applied Date</th>
            <th>Status</th>
            <th>Notes</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          ${jobs.map((job) => {
            const status = job.status || 'interested';
            const statusClass = appliedStatusClass(status);
            const statusLabel = formatAppliedStatus(job);
            const formattedDate = job.applied_at ? formatDate(job.applied_at) : (job.created_at ? formatDate(job.created_at) : '—');
            const jId = String(job.id || job.job_id || '');
            return `
              <tr>
                <td>
                  <strong>${job.url ? `<a href="${esc(job.url)}" target="_blank" rel="noopener">${esc(job.title || 'Untitled role')}</a>` : esc(job.title || 'Untitled role')}</strong>
                  <div class="muted" style="font-size:12px;">${esc(job.company || '—')} · ${esc(job.location || 'Remote')}</div>
                </td>
                <td>${esc(job.platform || job.source || '—')}</td>
                <td><strong>${job.score == null ? '—' : `${Math.round(formatScore(job.score) * 100)}%`}</strong></td>
                <td class="muted">${esc(formattedDate)}</td>
                <td><span class="status-badge ${statusClass}">${esc(statusLabel)}</span></td>
                <td style="max-width:200px;font-size:12px;color:var(--ink);">${esc(job.application_note || job.notes || '—')}</td>
                <td>
                  <button class="outline-button" type="button" data-action="select-job" data-job-id="${esc(jId)}" style="padding:4px 8px;font-size:11px;">
                    Manage
                  </button>
                </td>
              </tr>
            `;
          }).join('')}
        </tbody>
      </table>
    </div>
  `;
}

async function loadResumeStatus() {
  if (state.resumeStatusLoading) return;
  state.resumeStatusLoading = true;
  try {
    state.resume = await fetchJSON('/api/resume-status');
    state.resumeStatusError = false;
    renderResumeStatus();
  } catch (error) {
    state.resumeStatusError = true;
    const banner = $('#resumeStateBanner');
    if (banner) { banner.textContent = error.status === 401 || error.status === 403 ? 'Connect your workspace to read the current resume status.' : 'The resume status could not be loaded. You can retry without losing the current surface.'; banner.className = 'state-banner is-warning'; }
    $('#resumeStatus').innerHTML = '<div class="empty-state"><div><i class="ti ti-file-off" aria-hidden="true"></i><h3>Resume status unavailable</h3><p>A-Jent will not guess the current document until the endpoint responds.</p></div></div>';
  } finally {
    state.resumeStatusLoading = false;
    if (state.activeRoute === 'jobs' && !state.allJobs.length) renderJobs();
  }
}

function renderResumeStatus() {
  const info = state.resume?.resume;
  const resumes = state.resume?.resumes || [];
  const badge = $('#resumePrimaryBadge');
  const agentNameEl = $('#agentPrimaryResumeName');
  const countBadge = $('#resumesCountBadge');

  const extractionStatus = state.resume?.extraction_status || info?.extraction_status || (info ? 'success' : 'no_document');
  const extractionError = state.resume?.extraction_error || info?.extraction_error || null;
  const charsExtracted = Number(state.resume?.chars_extracted ?? info?.chars_extracted ?? 0);
  const banner = $('#resumeStateBanner');

  if (info && (extractionStatus === 'corrupt' || extractionStatus === 'zero_bytes' || extractionStatus === 'scanned_pdf' || extractionStatus === 'extraction_failed' || extractionStatus === 'error' || charsExtracted === 0)) {
    if (banner) {
      banner.innerHTML = `<strong>Resume text extraction issue (${esc(extractionStatus)}):</strong> ${esc(extractionError || 'No readable text could be extracted from this file. Scanned or image-based files cannot be parsed.')} <button class="banner-action" type="button" data-action="retry-extraction"><i class="ti ti-refresh" aria-hidden="true"></i> Retry extraction</button>`;
      banner.className = 'state-banner is-warning';
      banner.classList.remove('is-hidden');
    }
  } else if (banner && banner.textContent.includes('Resume text extraction')) {
    banner.classList.add('is-hidden');
    banner.textContent = '';
  }

  if (countBadge) {
    countBadge.textContent = `${resumes.length} ${resumes.length === 1 ? 'resume' : 'resumes'}`;
  }

  if (agentNameEl) {
    if (info?.filename) {
      agentNameEl.textContent = info.filename;
      agentNameEl.title = `Current Primary Resume: ${info.filename}`;
    } else {
      agentNameEl.textContent = 'No resume uploaded';
    }
  }

  if (!info) {
    badge.textContent = 'No document';
    badge.className = 'status-badge neutral';
    $('#resumeStatus').innerHTML = '<div class="empty-state"><div><i class="ti ti-file-off" aria-hidden="true"></i><h3>No current resume returned</h3><p>Upload a PDF, DOCX, or DOC to give A-Jent a comparison source.</p></div></div>';
    const uploadResultEl = $('#uploadResult');
    if (uploadResultEl) {
      uploadResultEl.innerHTML = '';
      uploadResultEl.className = 'upload-result';
    }
  } else {
    badge.textContent = 'Primary Resume';
    badge.className = 'status-badge';
    const isDocx = (info.filename || '').endsWith('.docx') || (info.filename || '').endsWith('.doc');
    $('#resumeStatus').innerHTML = `
      <div class="document-info">
        <span class="file-icon"><i class="${isDocx ? 'ti ti-file-type-doc' : 'ti ti-file-type-pdf'}" aria-hidden="true"></i></span>
        <div>
          <h3>${esc(info.filename)}</h3>
          <p>Primary document connected to your A-Jent workspace.</p>
        </div>
      </div>
      <div class="document-metrics">
        <div class="document-metric"><strong>${esc(`${info.size_kb ?? '—'} KB`)}</strong><span>File size</span></div>
        <div class="document-metric"><strong>${esc(fmtAgo(info.modified) || '—')}</strong><span>Last updated</span></div>
        <div class="document-metric"><strong>${charsExtracted ? `${charsExtracted.toLocaleString()} chars` : '0 chars (unextracted)'}</strong><span>Text extraction</span></div>
      </div>
      <div class="document-status">
        <span><i class="ti ti-circle-check" aria-hidden="true"></i>Source of truth for AI Agent job matching &amp; auto-apply.</span>
        <span class="mono">${esc(info.modified ? formatDate(info.modified) : '')}</span>
      </div>`;
    const uploadResultEl = $('#uploadResult');
    if (uploadResultEl && uploadResultEl.children.length === 0) {
      renderSearchTrigger(uploadResultEl, false);
    }
  }

  const listEl = $('#uploadedResumesList');
  if (listEl) {
    if (resumes.length === 0) {
      listEl.innerHTML = `
        <div class="empty-state resume-empty-state">
          <div>
            <i class="ti ti-file-upload" aria-hidden="true"></i>
            <h3>No uploaded resumes yet</h3>
            <p>Upload your first resume using the drop zone above. It will automatically be set as your Primary Resume for the AI Agent.</p>
          </div>
        </div>`;
    } else {
      listEl.innerHTML = resumes.map((r) => {
        const isPrimary = Boolean(r.is_primary);
        const isDocx = (r.filename || '').endsWith('.docx') || (r.filename || '').endsWith('.doc');
        return `
          <div class="resume-item-card ${isPrimary ? 'is-primary' : ''}" data-resume-id="${esc(r.id)}">
            <div class="resume-item-main">
              <div class="resume-item-icon ${isPrimary ? 'is-primary' : ''}">
                <i class="${isDocx ? 'ti ti-file-type-doc' : 'ti ti-file-type-pdf'}" aria-hidden="true"></i>
              </div>
              <div class="resume-item-details">
                <div class="resume-item-title-row">
                  <h4 class="resume-item-name">${esc(r.filename)}</h4>
                  ${isPrimary ? '<span class="status-badge primary-badge"><i class="ti ti-star-filled" aria-hidden="true"></i> Primary Resume</span>' : ''}
                  ${isPrimary ? '<span class="agent-source-tag"><i class="ti ti-robot" aria-hidden="true"></i> Used by Agent</span>' : ''}
                </div>
                <div class="resume-item-meta">
                  <span><i class="ti ti-file" aria-hidden="true"></i> ${esc(`${r.size_kb ?? '—'} KB`)}</span>
                  <span><i class="ti ti-clock" aria-hidden="true"></i> Uploaded ${esc(fmtAgo(r.uploaded_at) || formatDate(r.uploaded_at) || 'Recently')}</span>
                  ${r.chars_extracted ? `<span><i class="ti ti-text-caption" aria-hidden="true"></i> ${r.chars_extracted.toLocaleString()} chars</span>` : ''}
                </div>
              </div>
            </div>
            <div class="resume-item-actions">
              ${isPrimary ? `
                <button class="primary-indicator-btn" type="button" disabled title="Currently set as your Primary Resume for all agent actions">
                  <i class="ti ti-check" aria-hidden="true"></i> Current Primary
                </button>
              ` : `
                <button class="outline-button make-primary-btn" type="button" data-action="set-primary" data-resume-id="${esc(r.id)}" data-resume-name="${esc(r.filename)}">
                  <i class="ti ti-star" aria-hidden="true"></i> Set as Primary
                </button>
                <button class="icon-button delete-resume-btn" type="button" data-action="delete-resume" data-resume-id="${esc(r.id)}" data-resume-name="${esc(r.filename)}" title="Remove this resume">
                  <i class="ti ti-trash" aria-hidden="true"></i>
                </button>
              `}
            </div>
          </div>`;
      }).join('');
    }
  }

  const evidenceSec = $('#resumeEvidenceSection');
  const evidenceContent = $('#resumeCandidateProfileContent');
  const profile = state.resume?.candidate_profile || null;
  const roleRecs = state.resume?.role_recommendations || state.roleRecommendations || [];

  if (evidenceSec && evidenceContent) {
    if (!info || !profile || (charsExtracted === 0 && (!profile.extracted_skills || !profile.extracted_skills.length))) {
      evidenceSec.classList.add('is-hidden');
    } else {
      evidenceSec.classList.remove('is-hidden');

      const skills = profile.extracted_skills || [];
      const transferable = profile.transferable_skills || [];
      const degrees = profile.degrees || [];
      const coursework = profile.coursework || [];
      const projects = profile.projects || [];
      const certs = profile.certifications || [];
      const seniority = profile.seniority_level || 'Entry level';

      evidenceContent.innerHTML = `
        <div class="evidence-card">
          <h4><i class="ti ti-code" aria-hidden="true"></i> Verified Skills in Resume (${skills.length})</h4>
          ${skills.length ? `
            <div class="evidence-pill-wrap">
              ${skills.map(s => `<span class="skill-tag"><i class="ti ti-check" aria-hidden="true"></i>${esc(s)}</span>`).join('')}
            </div>
          ` : '<p class="muted" style="font-size:12px;">No technical skills explicitly identified in text.</p>'}
          ${transferable.length ? `
            <div style="margin-top:10px;">
              <small class="muted" style="text-transform:uppercase;font-weight:700;font-size:10px;">Transferable skills</small>
              <div class="evidence-pill-wrap" style="margin-top:4px;">
                ${transferable.map(s => `<span class="skill-tag" style="background:var(--sand-light);"><i class="ti ti-sparkles" aria-hidden="true"></i>${esc(s)}</span>`).join('')}
              </div>
            </div>
          ` : ''}
        </div>

        <div class="evidence-card">
          <h4><i class="ti ti-school" aria-hidden="true"></i> Education &amp; Coursework</h4>
          ${degrees.length ? `
            <ul style="margin:0 0 8px 16px;padding:0;font-size:12px;color:var(--ink);">
              ${degrees.map(d => `<li>${esc(d)}</li>`).join('')}
            </ul>
          ` : '<p class="muted" style="font-size:12px;">No formal degree explicitly matched.</p>'}
          ${coursework.length ? `
            <div style="margin-top:6px;">
              <small class="muted" style="text-transform:uppercase;font-weight:700;font-size:10px;">Relevant coursework</small>
              <div class="evidence-pill-wrap" style="margin-top:4px;">
                ${coursework.map(c => `<span class="missing-tag" style="background:var(--sand-light);color:var(--ink);">${esc(c)}</span>`).join('')}
              </div>
            </div>
          ` : ''}
          ${certs.length ? `
            <div style="margin-top:6px;">
              <small class="muted" style="text-transform:uppercase;font-weight:700;font-size:10px;">Certifications</small>
              <div class="evidence-pill-wrap" style="margin-top:4px;">
                ${certs.map(c => `<span class="skill-tag">${esc(c)}</span>`).join('')}
              </div>
            </div>
          ` : ''}
        </div>

        <div class="evidence-card">
          <h4><i class="ti ti-briefcase" aria-hidden="true"></i> Experience &amp; Projects</h4>
          <p style="font-size:12px;color:var(--ink);margin-bottom:6px;">
            <strong>Seniority level:</strong> <span class="status-badge" style="display:inline-block;margin-left:4px;">${esc(seniority)}</span>
          </p>
          ${projects.length ? `
            <div>
              <small class="muted" style="text-transform:uppercase;font-weight:700;font-size:10px;">Projects &amp; Tools demonstrated</small>
              <ul style="margin:4px 0 0 16px;padding:0;font-size:12px;color:var(--ink);">
                ${projects.map(p => `<li>${esc(p)}</li>`).join('')}
              </ul>
            </div>
          ` : '<p class="muted" style="font-size:12px;">No dedicated project titles parsed from resume.</p>'}
        </div>

        <div class="evidence-card">
          <h4><i class="ti ti-compass" aria-hidden="true"></i> Resume-Derived Role Recommendations</h4>
          ${roleRecs.length ? `
            <div style="display:flex;flex-direction:column;gap:8px;">
              ${roleRecs.map(r => `
                <div style="padding:8px;background:var(--sand-light);border-radius:6px;border:1px solid var(--border-soft);">
                  <div style="display:flex;justify-content:space-between;align-items:center;">
                    <strong style="font-size:13px;color:var(--ink);">${esc(r.role_title)}</strong>
                    <span class="status-badge ${r.confidence === 'HIGH' ? '' : 'neutral'}" style="font-size:10px;">${esc(r.confidence)} (${Math.round(r.fit_score)}%)</span>
                  </div>
                  <p style="font-size:11px;color:var(--muted);margin:4px 0 0;">${esc(r.why_it_fits || '')}</p>
                </div>
              `).join('')}
            </div>
          ` : '<p class="muted" style="font-size:12px;">No role recommendations computed yet.</p>'}
        </div>
      `;
    }
  }
}

async function setPrimaryResume(resumeId, resumeName, buttonEl) {
  if (!resumeId) return;
  const originalText = buttonEl ? buttonEl.innerHTML : '';
  if (buttonEl) {
    buttonEl.disabled = true;
    buttonEl.innerHTML = '<i class="ti ti-loader-2 ti-spin" aria-hidden="true"></i> Setting…';
  }
  try {
    const data = await fetchJSON('/api/set-primary-resume', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ resume_id: resumeId }),
    });
    if (!data.success) throw new ApiError(data.error || 'Could not update primary resume.');
    await loadResumeStatus();
    showToast(`Primary resume updated to ${resumeName}. AI Agent updated.`);
  } catch (err) {
    showToast(err.message || 'Failed to update primary resume.', true);
    if (buttonEl) {
      buttonEl.disabled = false;
      buttonEl.innerHTML = originalText;
    }
  }
}

async function deleteResume(resumeId, resumeName) {
  if (!resumeId) return;
  const confirmed = window.confirm(`Delete "${resumeName}" from your uploaded resumes?`);
  if (!confirmed) return;
  try {
    const data = await fetchJSON('/api/delete-resume', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ resume_id: resumeId }),
    });
    if (!data.success) throw new ApiError(data.error || 'Could not delete resume.');
    await loadResumeStatus();
    showToast(`"${resumeName}" removed.`);
  } catch (err) {
    showToast(err.message || 'Failed to delete resume.', true);
  }
}


let _searchPollInterval = null;

function renderSearchTrigger(container, isFreshUpload = false) {
  if (!container) return;
  const headerText = isFreshUpload ? '✓ Resume uploaded successfully' : '✓ Primary resume ready';
  const subText = 'Your resume is ready for job matching.';
  container.className = 'upload-result success';
  container.innerHTML = `
    <div class="upload-confirm-box">
      <div class="upload-confirm-header">
        <i class="ti ti-circle-check" aria-hidden="true"></i>
        <strong>${headerText}</strong>
      </div>
      <p class="upload-confirm-subtext">${subText}</p>
      <div class="search-trigger-actions">
        <button class="primary-button start-search-btn" id="startSearchBtn" type="button">
          🚀 Start Job Search
        </button>
      </div>
      <div class="search-status-banner is-hidden" id="searchTriggerStatus" role="status"></div>
    </div>
  `;
  const startBtn = $('#startSearchBtn');
  if (startBtn) {
    startBtn.addEventListener('click', () => handleStartSearch(startBtn));
  }
}

async function handleStartSearch(btn = $('#startSearchBtn')) {
  if (!btn) return;
  const statusEl = btn.closest('.upload-confirm-box, .jobs-empty-state')?.querySelector('.search-status-banner') || $('#searchTriggerStatus');

  btn.disabled = true;
  btn.textContent = '⏳ Starting Job Search...';

  if (statusEl) {
    statusEl.className = 'search-status-banner is-hidden';
    statusEl.textContent = '';
  }

  try {
    const token = await getCsrfToken();
    const headers = { 'Content-Type': 'application/json' };
    if (token) headers['X-CSRFToken'] = token;

    const response = await fetch('/api/start-search', {
      method: 'POST',
      headers,
    });
    const data = await response.json().catch(() => ({}));

    if (!response.ok || !data.success) {
      const errMsg = data.message || data.error || 'Unable to start job search. Please try again.';
      throw new Error(errMsg);
    }

    if (statusEl) {
      statusEl.className = 'search-status-banner running';
      statusEl.innerHTML = `
        <div class="search-status-header">
          <i class="ti ti-search" aria-hidden="true"></i>
          <strong>🔎 Job search started</strong>
        </div>
        <p>A-Jent is now searching for matching jobs.</p>
      `;
      statusEl.classList.remove('is-hidden');
    }
    btn.textContent = '🔎 Job Search Running...';
    btn.disabled = true;
    showToast('Job search started');

    pollSearchStatus(btn, statusEl);
  } catch (error) {
    if (statusEl) {
      statusEl.className = 'search-status-banner error';
      statusEl.innerHTML = `
        <div class="search-status-header">
          <i class="ti ti-alert-triangle" aria-hidden="true"></i>
          <strong>⚠ Unable to start job search.</strong>
        </div>
        <p>${esc(error.message || 'Please try again.')}</p>
      `;
      statusEl.classList.remove('is-hidden');
    }
    btn.disabled = false;
    btn.textContent = '🚀 Start Job Search';
    showToast(error.message || 'Unable to start job search', true);
  }
}

function pollSearchStatus(btn = $('#startSearchBtn'), statusEl = $('#searchTriggerStatus')) {
  if (_searchPollInterval) clearInterval(_searchPollInterval);
  let pollAttempts = 0;
  const maxAttempts = 30;

  _searchPollInterval = setInterval(async () => {
    pollAttempts++;
    try {
      const res = await fetch('/api/search-status');
      if (!res.ok) return;
      const data = await res.json();
      if (!data.running || pollAttempts >= maxAttempts) {
        clearInterval(_searchPollInterval);
        _searchPollInterval = null;
        if (btn) {
          btn.disabled = false;
          btn.textContent = '🚀 Start Job Search';
        }
        if (statusEl && !data.running) {
          statusEl.className = 'search-status-banner running';
          statusEl.innerHTML = `
            <div class="search-status-header">
              <i class="ti ti-circle-check" aria-hidden="true"></i>
              <strong>✓ Job search completed</strong>
            </div>
            <p>A-Jent has completed matching roles against your resume.</p>
          `;
        }
        loadAll();
      }
    } catch (e) {
      // Ignore polling errors
    }
  }, 3000);
}

async function uploadResume(file) {
  if (!file) return;
  const result = $('#uploadResult');
  result.className = 'upload-result';
  result.textContent = `Uploading ${file.name}…`;
  try {
    const form = new FormData();
    form.append('file', file);
    const token = await getCsrfToken();
    const headers = {};
    if (token) headers['X-CSRFToken'] = token;
    const response = await fetch('/api/upload-resume', { method: 'POST', headers, body: form });
    const data = await response.json();
    if (!response.ok || !data.success) throw new ApiError(data.error || `HTTP ${response.status}`, response.status);
    renderSearchTrigger(result, true);
    await loadResumeStatus();
    showToast('Resume uploaded');
  } catch (error) {
    result.className = 'upload-result error';
    result.textContent = `⚠ ${error.message || 'Upload failed.'}`;
    showToast('Resume upload could not finish', true);
  }
}

function handleDrop(event) {
  event.preventDefault();
  $('#dropZone')?.classList.remove('is-dragging');
  uploadResume(event.dataTransfer?.files?.[0]);
}

async function checkSubscriptionStatus() {
  try {
    state.subscription = await fetchJSON('/api/subscription-status');
    renderSubscription();
    const params = new URLSearchParams(window.location.search);
    const status = params.get('sub');
    if (status === 'success') { showToast('Subscription activated'); window.history.replaceState({}, '', '/'); }
    if (status === 'pending') { showToast('Payment pending — checking again'); window.history.replaceState({}, '', '/'); window.setTimeout(checkSubscriptionStatus, 5000); }
  } catch (error) {
    $('#subscriptionStatusBadge').textContent = 'Unavailable';
    $('#subscriptionStatusBadge').className = 'status-badge warn';
    $('#subLoading').innerHTML = '<div><i class="ti ti-credit-card-off" aria-hidden="true"></i><h3>Subscription status unavailable</h3><p>A-Jent will keep the checkout surface available when the endpoint responds.</p></div>';
  }
}

function renderSubscription() {
  const data = state.subscription || {};
  const active = Boolean(data.active);
  $('#subLoading')?.classList.toggle('is-hidden', active || data.active === false);
  $('#subActiveCard')?.classList.toggle('is-hidden', !active);
  $('#subPaywall')?.classList.toggle('is-hidden', active || data.active !== false);

  const planName = data.plan === 'trial' ? 'Trial' : data.plan === 'monthly' ? 'Monthly' : (data.plan || 'Standard');
  if ($('#subscriptionStatusBadge')) {
    $('#subscriptionStatusBadge').textContent = active ? (data.plan === 'trial' ? 'Trial Active' : 'Active') : (data.active === false ? 'Inactive' : 'Checking');
    $('#subscriptionStatusBadge').className = `status-badge ${active ? '' : 'warn'}`;
  }
  $('#subAlertBanner')?.classList.toggle('is-hidden', !(data.subscription_required && !active));

  const userEmail = data.email || state.user?.email || '—';
  const userName = data.name || state.user?.name || (userEmail.includes('@') ? userEmail.split('@')[0] : 'Your account');

  if ($('#subActiveEmail')) $('#subActiveEmail').textContent = userEmail;
  if ($('#subActivePlan')) $('#subActivePlan').textContent = planName;
  if ($('#subDaysLeft')) $('#subDaysLeft').textContent = data.days_left == null ? '—' : `${data.days_left} days`;
  if ($('#subAmount')) $('#subAmount').textContent = data.amount == null ? '₹75 / mo' : `₹${data.amount} / mo`;
  if ($('#subActiveUserLabel')) $('#subActiveUserLabel').textContent = `${userName} (${userEmail})`;

  if ($('#subPaywallAvatar')) $('#subPaywallAvatar').textContent = safeInitial(userName);
  if ($('#subPaywallUserName')) $('#subPaywallUserName').textContent = userName;
  if ($('#subPaywallUserEmail')) $('#subPaywallUserEmail').textContent = userEmail;
}

async function startPayment(kind) {
  if (!state.authenticated || !state.user) {
    showToast('Please sign in to manage your subscription', true);
    setAuthGate(true);
    return;
  }
  const button = kind === 'renew' ? $('#renewBtn') : $('#payBtn');
  const originalText = button ? button.textContent : '';
  if (button) {
    button.disabled = true;
    button.textContent = 'Preparing subscription…';
  }
  try {
    const data = await fetchJSON('/api/create-order', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    if (data.error) throw new Error(data.error);

    if (data.simulated) {
      showToast(data.message || 'Subscription activated successfully!');
      await checkSubscriptionStatus();
      if (button) {
        button.disabled = false;
        button.textContent = originalText;
      }
      return;
    }

    if (button) button.textContent = 'Connecting to payment gateway…';
    await loadScript('https://sdk.cashfree.com/js/v3/cashfree.js');
    const cashfree = window.Cashfree({ mode: data.env === 'prod' ? 'production' : 'sandbox' });
    cashfree.checkout({ paymentSessionId: data.payment_session_id, redirectTarget: '_self' });
    if (button) button.textContent = 'Redirecting to Cashfree…';
  } catch (error) {
    showToast(`Payment could not start: ${error.message}`, true);
    if (button) {
      button.disabled = false;
      button.textContent = originalText || (kind === 'renew' ? 'Renew for ₹75/mo' : 'Pay ₹75 & Activate Subscription');
    }
  }
}

function loadScript(src) {
  return new Promise((resolve, reject) => {
    if (document.querySelector(`script[src="${src}"]`)) { resolve(); return; }
    const script = document.createElement('script');
    script.src = src; script.onload = resolve; script.onerror = reject; document.head.appendChild(script);
  });
}

function renderLogLines() {
  const html = state.logLines.length ? state.logLines.map((line) => { const cls = line.includes('[ERROR]') || line.includes('[CRITICAL]') ? 'level-error' : line.includes('[WARNING]') || line.includes('[WARN]') ? 'level-warn' : line.includes('[INFO]') ? 'level-ok' : ''; return `<div class="log-line-main ${cls}">${esc(line)}</div>`; }).join('') : '<div class="log-line-main">Waiting for activity from the agent…</div>';
  if ($('#logLines')) $('#logLines').innerHTML = html;
  if ($('#agentLogLines')) $('#agentLogLines').innerHTML = state.logLines.map((line) => `<div class="log-line ${line.includes('[ERROR]') ? 'level-error' : line.includes('[WARN') ? 'level-warn' : 'level-ok'}">${esc(line)}</div>`).join('') || '<div class="log-line">Waiting for activity from the agent…</div>';
  $('#logLineCount').textContent = `${state.logLines.length} lines`;
}

function setLogConnection(text, warning = true) {
  $('#liveBadge').textContent = text;
  $('#agentStreamState').textContent = text;
  $('#agentReconnectNote').textContent = warning ? 'Activity updates are paused while A-Jent reconnects. Your last loaded history remains visible.' : 'Live activity is connected.';
}

async function startLiveLog() {
  if (state.logAuthBlocked) return;
  if (state.logSource) state.logSource.close();
  if (state.logRetryTimer) window.clearTimeout(state.logRetryTimer);

  if (!state.logBootstrapped) {
    state.logBootstrapped = true;
    try {
      const history = await fetchJSON('/api/log?n=80');
      if (Array.isArray(history.lines)) { state.logLines = history.lines.map(String).slice(-500); renderLogLines(); }
    } catch (error) {
      if (error.status === 401 || error.status === 403) {
        state.logAuthBlocked = true;
        setLogConnection('Sign in for activity', true);
        renderLogLines();
        return;
      }
    }
  }

  if (state.logRetryCount >= 2) {
    setLogConnection('Unavailable', true);
    return;
  }
  try {
    state.logSource = new EventSource('/api/log/stream');
    state.logSource.onopen = () => { state.logRetryCount = 0; setLogConnection('Live stream', false); };
    state.logSource.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data);
        if (!state.logPaused && payload.line) { state.logLines.push(String(payload.line)); state.logLines = state.logLines.slice(-500); renderLogLines(); }
      } catch (_) { /* Ignore malformed stream events. */ }
    };
    state.logSource.onerror = () => {
      state.logRetryCount += 1;
      setLogConnection(state.logRetryCount >= 2 ? 'Unavailable' : 'Reconnecting…', true);
      if (state.logSource) { state.logSource.close(); state.logSource = null; }
      if (state.logRetryCount < 2) state.logRetryTimer = window.setTimeout(startLiveLog, 5000);
    };
  } catch (_) {
    setLogConnection('Unavailable', true);
  }
}

function togglePause() {
  state.logPaused = !state.logPaused;
  const label = state.logPaused ? 'Resume updates' : 'Pause updates';
  $('#logPauseButton').textContent = state.logPaused ? 'Resume' : 'Pause';
  $('#agentPauseButton').textContent = label;
  setLogConnection(state.logPaused ? 'Updates paused' : state.logAuthBlocked ? 'Sign in for activity' : 'Reconnecting…', state.logPaused || state.logAuthBlocked);
}

function dismissEmailModal() {
  localStorage.setItem('a_jent_email_dismissed', '1');
  $('#emailModalBackdrop')?.classList.add('is-hidden');
}

async function submitEmailModal() {
  const input = $('#emailModalInput');
  const error = $('#emailModalError');
  const button = $('#emailModalBtn');
  const email = input.value.trim();
  error.textContent = '';
  if (!email || !email.includes('@')) { error.textContent = 'Enter a valid email address.'; input.focus(); return; }
  button.disabled = true; button.textContent = 'Saving…';
  try {
    const data = await fetchJSON('/api/subscribe-email', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email }) });
    if (!data.success) throw new Error(data.error || 'Could not save email.');
    localStorage.setItem('a_jent_email', email);
    $('#emailModal').innerHTML = '<div class="modal-icon" aria-hidden="true"><i class="ti ti-circle-check"></i></div><h2>You are all set</h2><p>A-Jent will use this address for new-match alerts when notifications are active.</p>';
    showToast('Email registered');
    window.setTimeout(dismissEmailModal, 1400);
  } catch (errorValue) {
    error.textContent = errorValue.message || 'Network error. Try again later.';
    button.disabled = false; button.textContent = 'Set up job alerts';
  }
}

function maybeShowEmailModal() {
  if (localStorage.getItem('a_jent_email_dismissed') || localStorage.getItem('jent_email_dismissed') || localStorage.getItem('a_jent_email') || localStorage.getItem('jent_email')) return;
  window.setTimeout(() => { $('#emailModalBackdrop')?.classList.remove('is-hidden'); $('#emailModalInput')?.focus(); }, 450);
}

function bindEvents() {
  document.addEventListener('click', (event) => {
    const routeControl = event.target.closest('[data-route]');
    if (routeControl) { event.preventDefault(); showRoute(routeControl.dataset.route); return; }
    const browseTab = event.target.closest('[data-browse-tab]');
    if (browseTab) { handleBrowseTab(browseTab); return; }
    const action = event.target.closest('[data-action]')?.dataset.action;
    if (!action) return;
    if (action === 'toggle-filters') $('#filterControls')?.classList.toggle('is-collapsed');
    if (action === 'sort-score') { $('#sortSelect').value = 'score'; renderJobs(); }
    if (action === 'reset-filters') resetFilters();
    if (action === 'start-search') handleStartSearch(event.target.closest('[data-action="start-search"]'));
    if (action === 'remove-filter') removeFilter(event.target.closest('[data-filter-key]')?.dataset.filterKey);
    if (action === 'remote-filter') { state.jobFilters.remoteOnly = !state.jobFilters.remoteOnly; renderJobs(); }
    if (action === 'score-filter') { $('#scoreFilter').value = state.jobFilters.minimumScore >= .7 ? '0' : '0.7'; renderJobs(); }
    if (action === 'retry-jobs') loadAll();
    if (action === 'select-job') selectJob(event.target.closest('[data-job-id]')?.dataset.jobId, event.target.closest('[data-action="select-job"]'));
    if (action === 'close-details') closeRoleDetails();
    if (action === 'open-role') { const job = jobFromEvent(event); if (job?.url) window.open(job.url, '_blank', 'noopener'); }
    if (action === 'copy-role') { const job = jobFromEvent(event); if (job?.url) navigator.clipboard?.writeText(job.url).then(() => showToast('Role link copied')).catch(() => showToast('Role link could not be copied', true)); }
    if (action === 'previous-role') selectRelativeJob(-1);
    if (action === 'next-role') selectRelativeJob(1);
    if (action === 'toggle-technical') { const section = $('#technicalDetails'); const open = section.classList.toggle('is-open'); event.target.closest('[data-action="toggle-technical"]')?.setAttribute('aria-expanded', String(open)); }
    if (action === 'toggle-log-pause') togglePause();
    if (action === 'scroll-log') $('#logLines').scrollTop = $('#logLines').scrollHeight;
    if (action === 'refresh-applied') loadApplied();
    if (action === 'focus-upload') { showRoute('resume'); window.setTimeout(() => $('#dropZone')?.focus(), 40); }
    if (action === 'set-primary') {
      const btn = event.target.closest('[data-action="set-primary"]');
      const resId = btn?.dataset.resumeId;
      const resName = btn?.dataset.resumeName || 'Selected resume';
      if (resId) setPrimaryResume(resId, resName, btn);
    }
    if (action === 'delete-resume') {
      const btn = event.target.closest('[data-action="delete-resume"]');
      const resId = btn?.dataset.resumeId;
      const resName = btn?.dataset.resumeName || 'Selected resume';
      if (resId) deleteResume(resId, resName);
    }
    if (action === 'toggle-save-job') {
      const jobId = event.target.closest('[data-action="toggle-save-job"]')?.dataset.jobId || event.target.closest('[data-job-id]')?.dataset.jobId;
      if (jobId) toggleSaveJob(jobId);
    }
    if (action === 'save-app-status') {
      const jobId = event.target.closest('[data-action="save-app-status"]')?.dataset.jobId;
      if (jobId) saveApplicationStatus(jobId);
    }
    if (action === 'retry-extraction') retryResumeExtraction();
    if (action === 'filter-role-chip') {
      const chipRole = event.target.closest('[data-action="filter-role-chip"]')?.dataset.role;
      const rf = $('#roleFilter');
      if (rf && chipRole) {
        rf.value = rf.value === chipRole ? '' : chipRole;
        renderJobs();
        renderRecommendedRolesShelf();
      }
    }
    if (action === 'view-saved') {
      const savedTab = $('[data-browse-tab="saved"]');
      if (savedTab) handleBrowseTab(savedTab);
    }
    if (action === 'save-profile') saveProfile();
    if (action === 'save-settings') saveSettings();
    if (action === 'refresh-notifications') renderNotifications();
    if (action === 'notifications') showRoute('notifications');
    if (action === 'toggle-account') toggleAccountMenu();
    if (action === 'account-settings') { $('#accountMenu')?.classList.add('is-hidden'); showRoute('settings'); }
    if (action === 'logout') logout();
    if (action === 'mobile-menu') $('#mobileRouteNav')?.classList.toggle('is-hidden');
  });

  $('#searchInput')?.addEventListener('input', () => renderJobs());
  ['roleFilter', 'sourceFilter', 'locationFilter', 'scoreFilter', 'dateFilter', 'sortSelect'].forEach((id) => $(`#${id}`)?.addEventListener('change', () => renderJobs()));
  $('#appliedStatusFilter')?.addEventListener('change', () => renderApplied());
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && state.detailOpen) closeRoleDetails();
  });
  $('#dropZone')?.addEventListener('click', () => $('#resumeInput')?.click());
  $('#dropZone')?.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); $('#resumeInput')?.click(); } });
  $('#dropZone')?.addEventListener('dragover', (event) => { event.preventDefault(); $('#dropZone').classList.add('is-dragging'); });
  $('#dropZone')?.addEventListener('dragleave', () => $('#dropZone').classList.remove('is-dragging'));
  $('#dropZone')?.addEventListener('drop', handleDrop);
  $('#resumeInput')?.addEventListener('change', (event) => uploadResume(event.target.files[0]));
  $('#emailModalBtn')?.addEventListener('click', submitEmailModal);
  $('#emailModalSkip')?.addEventListener('click', dismissEmailModal);
  $('#emailModalInput')?.addEventListener('keydown', (event) => { if (event.key === 'Enter') submitEmailModal(); });
  $('#payBtn')?.addEventListener('click', () => startPayment('subscribe'));
  $('#renewBtn')?.addEventListener('click', () => startPayment('renew'));
  $('#authForm')?.addEventListener('submit', submitAuth);
  $$('.auth-tab').forEach((tab) => tab.addEventListener('click', () => setAuthMode(tab.dataset.authMode)));
  document.addEventListener('click', (event) => {
    if (!event.target.closest('.account-control')) {
      $('#accountMenu')?.classList.add('is-hidden');
      $('[data-action="toggle-account"]')?.setAttribute('aria-expanded', 'false');
    }
  });
}

bindEvents();
setAuthMode('login');
checkSession().then((authenticated) => {
  if (!authenticated) return;
  showRoute('jobs');
  loadAll();
  startLiveLog();
  maybeShowEmailModal();
});
window.setInterval(() => {
  if (state.authenticated) loadAll();
}, 60000);
