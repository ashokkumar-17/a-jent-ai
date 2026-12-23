"""Batch matcher combining explainable fit with lexical similarity."""
from __future__ import annotations

import logging
from typing import Any

from a_jent import job_matcher, job_normalizer
from a_jent.candidate_profiler import CandidateProfile
from a_jent.explainable_matcher import (
    MatchTier,
    match_candidate_to_job,
)

log = logging.getLogger(__name__)

EXPLAINABLE_WEIGHT = 0.8
LEXICAL_WEIGHT = 0.2


def current_resume_revision(user: dict | None) -> str:
    """Return a non-sensitive version token for a user's active resume."""
    if not isinstance(user, dict):
        return ""
    revision = user.get("resume_updated_at")
    if revision:
        return str(revision)
    resumes = user.get("resumes", [])
    if isinstance(resumes, list):
        primary = next(
            (resume for resume in resumes if isinstance(resume, dict) and resume.get("is_primary")),
            None,
        )
        if primary:
            return str(primary.get("uploaded_at") or primary.get("id") or "")
    return ""


def _lexical_scores(resume_text: str, raw_jobs: list[dict]) -> dict[int, float]:
    if not raw_jobs or not resume_text.strip():
        return {}

    copies = []
    for index, raw_job in enumerate(raw_jobs):
        copy = dict(raw_job)
        copy["_hybrid_index"] = index
        copies.append(copy)

    try:
        ranked = job_matcher.rank_by_similarity(
            resume_text,
            copies,
            similarity_threshold=0.0,
        )
    except ValueError as exc:
        if "empty vocabulary" not in str(exc).lower():
            raise
        log.info("TF-IDF could not tokenize the resume and job batch.")
        return {}

    return {
        int(item["_hybrid_index"]): float(item.get("score") or 0.0)
        for item in ranked
        if "_hybrid_index" in item
    }


def _tier(score: float, hard_constraint_status: str) -> str:
    if hard_constraint_status == "FAIL":
        return MatchTier.INCOMPATIBLE.value
    percentage = score * 100
    if percentage >= 75:
        return MatchTier.STRONG.value
    if percentage >= 50:
        return MatchTier.MODERATE.value
    return MatchTier.WEAK.value


def rank_candidate_jobs(
    candidate: CandidateProfile,
    raw_jobs: list[dict],
    resume_text: str,
    resume_revision: str = "",
) -> list[dict[str, Any]]:
    """Return one deterministic ranking with a stored, explainable hybrid score.

    The structured matcher remains the dominant signal; TF-IDF adds a smaller
    lexical signal. Weights are provisional and must be recalibrated against a
    larger human-labelled benchmark before treating scores as probabilities.
    """
    if not raw_jobs:
        return []

    lexical_scores = _lexical_scores(resume_text, raw_jobs)
    ranked = []
    for index, raw_job in enumerate(raw_jobs):
        if not isinstance(raw_job, dict):
            continue

        result = match_candidate_to_job(
            candidate,
            job_normalizer.normalize_job(raw_job),
        )
        lexical_score = max(0.0, min(1.0, lexical_scores.get(index, 0.0)))
        explainable_score = result.overall_score
        if result.hard_constraint_status == "FAIL":
            score = 0.0
        else:
            score = (
                EXPLAINABLE_WEIGHT * explainable_score
                + LEXICAL_WEIGHT * lexical_score
            )
        score = round(max(0.0, min(1.0, score)), 4)
        lexical_score = round(lexical_score, 4)
        explainable_score = round(explainable_score, 4)
        tier = _tier(score, result.hard_constraint_status)

        match_details = result.to_dict()
        match_details.update({
            "score": score,
            "explainable_score": explainable_score,
            "lexical_similarity": lexical_score,
            "weights": {
                "explainable": EXPLAINABLE_WEIGHT,
                "tfidf": LEXICAL_WEIGHT,
            },
            "explainable_tier": result.tier,
            "tier": tier,
            "resume_revision": resume_revision,
            "explanation": (
                f"Hybrid score {score:.1%}: "
                f"{EXPLAINABLE_WEIGHT:.0%} explainable "
                f"({explainable_score:.1%}) + "
                f"{LEXICAL_WEIGHT:.0%} TF-IDF "
                f"({lexical_score:.1%}). {result.explanation}"
            ),
        })

        item = dict(raw_job)
        item.update({
            "score": score,
            "explainable_score": explainable_score,
            "lexical_similarity": lexical_score,
            "match_tier": tier,
            "matched_skills": result.matched_skills,
            "missing_required_skills": list(result.missing_required_skills),
            "missing_preferred_skills": list(result.missing_preferred_skills),
            "component_scores": dict(result.component_scores),
            "explanation": match_details["explanation"],
            "matching": match_details,
        })
        ranked.append(item)

    ranked.sort(
        key=lambda item: (
            -item["score"],
            -item["lexical_similarity"],
            str(item.get("id") or ""),
        )
    )
    return ranked
