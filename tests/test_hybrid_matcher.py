import pytest

from a_jent.candidate_profiler import CandidateProfile
import db
from a_jent.hybrid_matcher import (
    EXPLAINABLE_WEIGHT,
    LEXICAL_WEIGHT,
    rank_candidate_jobs,
)


def test_hybrid_score_combines_both_matchers_without_mutating_source_jobs():
    candidate = CandidateProfile(
        normalized_skills=["python", "sql", "flask"],
        seniority="junior",
        work_mode="remote",
    )
    raw_job = {
        "id": "python-job",
        "title": "Junior Python Developer",
        "company": "Example",
        "location": "Remote",
        "description": "Requirements: Python, SQL, and Flask.",
    }

    ranked = rank_candidate_jobs(
        candidate,
        [raw_job],
        "Junior Python developer with Python, SQL, and Flask experience.",
    )

    assert len(ranked) == 1
    result = ranked[0]
    matching = result["matching"]
    expected = (
        EXPLAINABLE_WEIGHT * matching["explainable_score"]
        + LEXICAL_WEIGHT * matching["lexical_similarity"]
    )
    assert result["score"] == pytest.approx(expected, abs=0.0001)
    assert matching["weights"] == {
        "explainable": EXPLAINABLE_WEIGHT,
        "tfidf": LEXICAL_WEIGHT,
    }
    assert "score" not in raw_job


def test_hybrid_score_never_overrides_hard_constraint_failure():
    candidate = CandidateProfile(
        normalized_skills=["python", "sql"],
        seniority="entry_level",
        work_mode="remote",
    )
    job = {
        "id": "senior-job",
        "title": "Senior Software Engineer",
        "location": "Remote",
        "description": "Senior role requiring Python and SQL.",
    }

    result = rank_candidate_jobs(
        candidate,
        [job],
        "Entry-level Python engineer with SQL experience.",
    )[0]

    assert result["lexical_similarity"] > 0
    assert result["score"] == 0
    assert result["match_tier"] == "INCOMPATIBLE"
    assert result["matching"]["hard_constraint_status"] == "FAIL"


def test_hybrid_ranking_is_deterministic_for_equal_inputs():
    candidate = CandidateProfile(normalized_skills=["python"])
    jobs = [
        {"id": "b", "title": "Python Engineer", "description": "Python backend role"},
        {"id": "a", "title": "Python Engineer", "description": "Python backend role"},
    ]

    first = rank_candidate_jobs(candidate, jobs, "Python engineer")
    second = rank_candidate_jobs(candidate, jobs, "Python engineer")

    assert [job["id"] for job in first] == [job["id"] for job in second]
    assert [job["score"] for job in first] == [job["score"] for job in second]


def test_hybrid_match_details_survive_local_persistence(monkeypatch, tmp_path):
    seen_file = tmp_path / "seen_jobs.json"
    monkeypatch.setattr(db, "SEEN_JOBS_FILE", seen_file)
    monkeypatch.setattr(db, "_connected", False)
    matching = {
        "score": 0.73,
        "explainable_score": 0.8,
        "lexical_similarity": 0.45,
        "tier": "MODERATE",
    }

    db.save_seen({
        "job-1": {
            "title": "Python Engineer",
            "description": "Python and SQL",
            "score": 0.73,
            "matching": matching,
        },
    }, user_id="hybrid-test-user")

    loaded = db.load_seen(user_id="hybrid-test-user")
    assert loaded["job-1"]["description"] == "Python and SQL"
    assert loaded["job-1"]["matching"] == matching
