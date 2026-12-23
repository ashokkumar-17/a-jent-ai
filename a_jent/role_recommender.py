"""
Role Recommender Module
-----------------------
Derives transparent, evidence-grounded job-role recommendations directly
from candidate resume evidence.

Guarantees:
- Truly resume-based: Recommendations are derived from extracted resume facts
  (skills, projects, education, seniority), never generic fallback keywords.
- Explainable fit: Every recommendation articulates why the role fits, what
  evidence supports it, and what typical requirements are missing.
- Seniority awareness: Automatically adapts role titles to entry-level, graduate,
  internship, or junior roles when evidence reflects student / early-career status.
- Preference respect without override: User profile preferences are highlighted
  as user interests, but NEVER overwrite or contradict extracted resume facts.
- Deterministic: Identical candidate profile evidence produces identical recommendations.
"""

from dataclasses import dataclass, field
import re
from typing import Any, Optional

from a_jent.candidate_profiler import CandidateProfile, profile_candidate


@dataclass
class RoleRecommendation:
    """A role family recommendation grounded in candidate resume evidence."""

    role_id: str
    role_title: str
    role_family: str
    fit_score: float
    confidence: str  # "HIGH", "MEDIUM", "POTENTIAL"
    fit_explanation: str
    supporting_skills: list[str] = field(default_factory=list)
    supporting_projects: list[str] = field(default_factory=list)
    missing_requirements: list[str] = field(default_factory=list)
    seniority_level: str = "entry_level"
    user_preference_match: bool = False
    evidence_source: str = "resume"

    def to_dict(self) -> dict[str, Any]:
        return {
            "role_id": self.role_id,
            "role_title": self.role_title,
            "role_family": self.role_family,
            "fit_score": self.fit_score,
            "confidence": self.confidence,
            "fit_explanation": self.fit_explanation,
            "supporting_skills": list(self.supporting_skills),
            "supporting_projects": list(self.supporting_projects),
            "missing_requirements": list(self.missing_requirements),
            "seniority_level": self.seniority_level,
            "user_preference_match": self.user_preference_match,
            "evidence_source": self.evidence_source,
        }


# ---------------------------------------------------------------------------
# ROLE FAMILY DEFINITIONS
# ---------------------------------------------------------------------------
ROLE_DEFINITIONS = [
    {
        "id": "data_analyst",
        "family": "Data Analysis & Business Intelligence",
        "base_title": "Data Analyst",
        "intern_title": "Data Analyst Intern",
        "junior_title": "Junior Data Analyst",
        "senior_title": "Senior Data Analyst",
        "keywords": ["data analyst", "business analyst", "bi analyst", "analytics", "data analytics"],
        "core_skills": ["sql", "data analysis", "tableau", "power bi", "pandas", "excel", "statistics", "business intelligence", "looker", "r"],
        "typical_requirements": ["sql", "excel", "tableau", "power bi", "data analysis", "python"],
        "summary": "data querying, statistical reporting, dashboard creation, and quantitative analysis",
    },
    {
        "id": "python_backend",
        "family": "Backend & Python Engineering",
        "base_title": "Python Developer",
        "intern_title": "Backend Engineering Intern",
        "junior_title": "Junior Python Developer",
        "senior_title": "Senior Backend Engineer",
        "keywords": ["python developer", "backend developer", "backend engineer", "software engineer", "api developer"],
        "core_skills": ["python", "fastapi", "django", "flask", "postgresql", "mysql", "mongodb", "rest api", "docker", "redis", "sql"],
        "typical_requirements": ["python", "rest api", "sql", "postgresql", "fastapi", "docker"],
        "summary": "backend API development, relational database management, and server-side architecture",
    },
    {
        "id": "data_scientist_ml",
        "family": "Data Science & Machine Learning",
        "base_title": "Machine Learning Engineer",
        "intern_title": "Machine Learning Intern",
        "junior_title": "Junior Machine Learning Engineer",
        "senior_title": "Senior Machine Learning Engineer",
        "keywords": ["data scientist", "machine learning", "ml engineer", "ai engineer", "deep learning"],
        "core_skills": ["machine learning", "deep learning", "pytorch", "tensorflow", "scikit-learn", "data science", "nlp", "computer vision", "pandas", "numpy"],
        "typical_requirements": ["machine learning", "python", "pytorch", "scikit-learn", "pandas", "statistics"],
        "summary": "predictive modeling, statistical experimentation, and machine learning pipeline construction",
    },
    {
        "id": "frontend_developer",
        "family": "Frontend & Web Engineering",
        "base_title": "Frontend Developer",
        "intern_title": "Frontend Engineering Intern",
        "junior_title": "Junior Frontend Developer",
        "senior_title": "Senior Frontend Engineer",
        "keywords": ["frontend developer", "frontend engineer", "ui developer", "web developer", "react developer"],
        "core_skills": ["javascript", "typescript", "react", "next.js", "vue", "html", "css", "tailwind", "redux"],
        "typical_requirements": ["javascript", "react", "html", "css", "typescript"],
        "summary": "responsive web interfaces, component architecture, and modern JavaScript applications",
    },
    {
        "id": "fullstack_developer",
        "family": "Full Stack Engineering",
        "base_title": "Full Stack Developer",
        "intern_title": "Full Stack Intern",
        "junior_title": "Junior Full Stack Developer",
        "senior_title": "Senior Full Stack Engineer",
        "keywords": ["full stack", "fullstack", "full stack developer", "full stack engineer"],
        "core_skills": ["javascript", "react", "python", "node.js", "sql", "postgresql", "rest api", "html", "css"],
        "typical_requirements": ["javascript", "react", "python", "node.js", "sql", "rest api"],
        "summary": "end-to-end web architecture combining responsive client interfaces and scalable backend services",
    },
    {
        "id": "qa_engineer",
        "family": "QA & Test Automation",
        "base_title": "QA Automation Engineer",
        "intern_title": "Software Testing Intern",
        "junior_title": "Junior QA Engineer",
        "senior_title": "Senior QA Engineer",
        "keywords": ["qa engineer", "quality assurance", "test engineer", "automation tester", "sdett"],
        "core_skills": ["selenium", "pytest", "testing", "automation", "cypress", "postman", "qa", "unit testing"],
        "typical_requirements": ["testing", "selenium", "pytest", "test automation", "python"],
        "summary": "automated test suite design, quality verification, regression testing, and API validation",
    },
    {
        "id": "devops_cloud",
        "family": "DevOps & Cloud Infrastructure",
        "base_title": "DevOps Engineer",
        "intern_title": "Cloud & DevOps Intern",
        "junior_title": "Junior DevOps Engineer",
        "senior_title": "Senior DevOps Engineer",
        "keywords": ["devops engineer", "cloud engineer", "site reliability engineer", "sre", "platform engineer"],
        "core_skills": ["docker", "kubernetes", "aws", "gcp", "azure", "ci/cd", "linux", "bash", "terraform"],
        "typical_requirements": ["docker", "kubernetes", "aws", "ci/cd", "linux"],
        "summary": "container orchestration, CI/CD automated deployment, and scalable cloud infrastructure",
    },
    {
        "id": "business_analyst",
        "family": "Business Analysis & Systems",
        "base_title": "Business Analyst",
        "intern_title": "Business Analyst Intern",
        "junior_title": "Junior Business Analyst",
        "senior_title": "Senior Business Analyst",
        "keywords": ["business analyst", "systems analyst", "product analyst", "business analysis"],
        "core_skills": ["business analysis", "requirements gathering", "agile", "scrum", "jira", "sql", "excel", "process modeling"],
        "typical_requirements": ["business analysis", "requirements gathering", "sql", "agile", "excel"],
        "summary": "business requirements translation, stakeholder analysis, Agile project workflows, and systems design",
    },
]


def _match_user_preferences(role_def: dict, user_profile: Optional[Any]) -> bool:
    """Check if role aligns with user's optional profile target roles."""
    if not user_profile:
        return False
    if isinstance(user_profile, list):
        target_roles = user_profile
    elif isinstance(user_profile, dict):
        target_roles = user_profile.get("target_roles") or user_profile.get("target_role") or []
    else:
        return False
    if isinstance(target_roles, str):
        target_roles = [r.strip() for r in target_roles.split(",") if r.strip()]
    if not isinstance(target_roles, list):
        return False

    targets_lower = [t.lower() for t in target_roles if isinstance(t, str)]
    for target in targets_lower:
        for kw in role_def["keywords"]:
            if kw in target or target in kw:
                return True
    return False


def _select_title_for_seniority(role_def: dict, seniority: Optional[str], exp_years: Optional[float]) -> tuple[str, str]:
    """Select appropriate role title matching the candidate's actual seniority evidence."""
    s_clean = (seniority or "").lower().strip()
    if s_clean in ("student", "intern"):
        return role_def["intern_title"], "intern"
    if s_clean in ("entry_level", "junior") or (exp_years is not None and exp_years <= 1.5):
        return role_def["junior_title"], "junior"
    if s_clean in ("senior", "lead") and (exp_years is not None and exp_years >= 5.0):
        return role_def["senior_title"], "senior"
    if s_clean == "mid_level" or (exp_years is not None and exp_years >= 2.0):
        return role_def["base_title"], "mid_level"
    # Default for unspecified early-stage candidate
    return role_def["junior_title"], "junior"


def recommend_roles(
    candidate: CandidateProfile,
    user_profile: Optional[dict] = None,
    top_n: int = 5,
) -> list[RoleRecommendation]:
    """Infer likely role families from the candidate's actual resume evidence.

    Args:
        candidate: CandidateProfile with extracted skills, evidence, seniority.
        user_profile: Optional user profile preferences (target roles).
        top_n: Maximum recommendations to return.

    Returns:
        List of RoleRecommendation objects sorted by fit score descending.
    """
    if not candidate:
        return []

    candidate_skills = (
        set(s.lower().strip() for s in (candidate.normalized_skills or []))
        | set(s.lower().strip() for s in (getattr(candidate, "unknown_skills", None) or []))
        | set(s.lower().strip() for s in (getattr(candidate, "raw_skills", None) or []))
    )
    if not candidate_skills and not candidate.evidence:
        return []

    recommendations: list[RoleRecommendation] = []
    evidence_text = " ".join(str(v).lower() for v in (candidate.evidence or {}).values())

    for role_def in ROLE_DEFINITIONS:
        role_id = role_def["id"]
        core_skills = role_def["core_skills"]
        typical_reqs = role_def["typical_requirements"]

        matched_skills = [s for s in core_skills if s in candidate_skills]

        # Full stack requires both frontend and backend skills
        if role_id == "fullstack_developer":
            fe_matched = [s for s in ["javascript", "typescript", "react", "html", "css", "vue"] if s in candidate_skills]
            be_matched = [s for s in ["python", "fastapi", "django", "flask", "node.js", "postgresql", "mysql", "sql"] if s in candidate_skills]
            if not fe_matched or not be_matched:
                continue
            matched_skills = fe_matched + be_matched

        # Must have at least one verified core skill in resume
        if not matched_skills:
            continue

        # Fit calculation
        core_coverage = len(matched_skills) / max(3, len(core_skills) * 0.4)
        score_ratio = min(1.0, core_coverage)

        # Check project evidence boost
        proj_evidence = []
        for p in candidate.projects:
            p_lower = p.lower()
            if any(kw in p_lower for kw in role_def["keywords"]) or any(s in p_lower for s in matched_skills):
                proj_evidence.append(p[:90])

        proj_boost = 0.15 if proj_evidence else (0.08 if any(kw in evidence_text for kw in role_def["keywords"]) else 0.0)

        # Check degree / coursework boost
        edu_boost = 0.0
        degree_str = (candidate.degree or "").lower()
        if "computer" in degree_str or "data" in degree_str or "information technology" in degree_str or "software" in degree_str:
            edu_boost = 0.10

        raw_score = (score_ratio * 75.0) + (proj_boost * 100.0) + (edu_boost * 100.0)
        fit_score = round(min(98.0, max(25.0, raw_score)), 1)

        # Determine confidence tier
        if fit_score >= 65.0 or len(matched_skills) >= 3:
            confidence = "HIGH"
        elif fit_score >= 40.0 or len(matched_skills) >= 2:
            confidence = "MEDIUM"
        else:
            confidence = "POTENTIAL"

        # Missing requirements
        missing_reqs = [r for r in typical_reqs if r not in candidate_skills]

        # Check user profile preference alignment
        pref_match = _match_user_preferences(role_def, user_profile)

        # Select seniority-adjusted title
        role_title, seniority_level = _select_title_for_seniority(
            role_def, candidate.seniority, candidate.experience_years
        )

        # Build evidence-grounded explanation
        matched_str = ", ".join(matched_skills[:5])
        explanation = (
            f"Your resume demonstrates verified competency in {matched_str}, "
            f"directly supporting {role_def['summary']}."
        )
        if proj_evidence:
            explanation += f" Confirmed through projects: {proj_evidence[0]}."
        if pref_match:
            explanation += " Aligns with your specified career preferences."

        recommendations.append(
            RoleRecommendation(
                role_id=role_id,
                role_title=role_title,
                role_family=role_def["family"],
                fit_score=fit_score,
                confidence=confidence,
                fit_explanation=explanation,
                supporting_skills=matched_skills,
                supporting_projects=proj_evidence[:2],
                missing_requirements=missing_reqs,
                seniority_level=seniority_level,
                user_preference_match=pref_match,
                evidence_source="resume",
            )
        )

    # Sort recommendations: highest fit score first, user preference match breaks ties
    recommendations.sort(
        key=lambda r: (r.user_preference_match, r.fit_score),
        reverse=True,
    )
    return recommendations[:top_n]


def recommend_roles_from_resume_text(
    resume_text: str,
    user_profile: Optional[dict] = None,
    top_n: int = 5,
) -> list[RoleRecommendation]:
    """Convenience entry point: extracts CandidateProfile from resume text and generates role recommendations."""
    if not resume_text or not resume_text.strip():
        return []
    profile = profile_candidate(resume_text)
    return recommend_roles(profile, user_profile=user_profile, top_n=top_n)


def infer_role_family_for_job(job_title: str) -> str:
    """Infer the role family for a job title based on standard role definitions."""
    if not job_title:
        return "General"
    t_lower = job_title.lower()
    for rdef in ROLE_DEFINITIONS:
        for kw in rdef.get("keywords", []):
            if kw in t_lower:
                return rdef.get("family", "Engineering")
    if any(k in t_lower for k in ["data", "analyst", "analytics", "bi "]):
        return "Data Analysis & Business Intelligence"
    if any(k in t_lower for k in ["backend", "python", "developer", "engineer", "software"]):
        return "Backend & Software Engineering"
    if any(k in t_lower for k in ["qa", "test", "quality", "automation", "sdet"]):
        return "QA & Test Automation"
    if any(k in t_lower for k in ["devops", "cloud", "infra", "sre", "aws", "kubernetes"]):
        return "DevOps & Cloud Engineering"
    if any(k in t_lower for k in ["business analyst", "product analyst", "process"]):
        return "Business & Product Analysis"
    return "Engineering"


def recommend_roles_for_candidate(
    candidate: CandidateProfile,
    profile_target_roles: Optional[list[str]] = None,
    user_profile: Optional[dict] = None,
    top_n: int = 5,
) -> list[dict]:
    """Helper returning dictionary representations for candidate role recommendations."""
    u_prof = user_profile or {}
    if profile_target_roles and not u_prof.get("target_roles"):
        u_prof = dict(u_prof)
        u_prof["target_roles"] = profile_target_roles
    results = recommend_roles(candidate, user_profile=u_prof, top_n=top_n)
    return [
        {
            "role_title": r.role_title,
            "role_family": r.role_family,
            "fit_score": r.fit_score,
            "confidence": r.confidence,
            "why_it_fits": r.fit_explanation,
            "supporting_skills": r.supporting_skills,
            "missing_requirements": r.missing_requirements,
        }
        for r in results
    ]


