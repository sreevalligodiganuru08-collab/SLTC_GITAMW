"""Academic cohort values used by course eligibility (branch and year of study).

Keep this list in sync with the B.Tech branches offered at GITAMW. The frontend
reads these values from ``GET /api/courses/access/`` so they only live here.
"""

COURSE_BRANCHES = ["CSE", "CSE (AI&ML)", "ECE", "EEE"]
COURSE_YEARS = [1, 2, 3, 4]


def has_academic_profile(user):
    return bool(getattr(user, "branch", "") and getattr(user, "year_of_study", None))


def matches_eligibility(user, branches, years):
    """True when the user's confirmed branch and year satisfy a course's eligibility.

    An empty branch or year list means the course is open to every branch or year.
    """
    if not has_academic_profile(user):
        return False
    branches = branches or []
    years = years or []
    return (not branches or user.branch in branches) and (not years or user.year_of_study in years)
