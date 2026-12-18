"""Derive month counts from evidence-backed resume activities."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date

from .contracts import ResumeActivity, ResumeIntelligence
from .experience_fit import CandidateExperience


@dataclass(frozen=True)
class ResumeTimeline:
    candidate: CandidateExperience
    dated_employment_months: int
    unresolved_activity_ids: tuple[str, ...]


def _month(date_text: str) -> int:
    return int(date_text[:4]) * 12 + int(date_text[5:7]) - 1


def _activity_months(activity: ResumeActivity, as_of: date) -> set[int] | None:
    start = activity.start_date
    end = activity.end_date
    if start is None or len(start) < 7 or start > as_of.isoformat():
        return None

    first = _month(start)
    if len(start) == 10 and int(start[8:10]) != 1:
        first += 1

    # Count completed months. A dated end month counts when it is fully covered,
    # or when the resume gives the end as a month rather than a specific day.
    stop = _month(as_of.isoformat())
    if end is not None:
        if len(end) < 7:
            return None
        last_day = monthrange(int(end[:4]), int(end[5:7]))[1]
        includes_end_month = len(end) == 7 or int(end[8:10]) == last_day
        stop = min(stop, _month(end) + int(includes_end_month))
    elif activity.is_current is not True:
        return None
    return set(range(first, stop))


def _union_months(activity_ids: list[str], months: dict[str, set[int] | None]) -> int | None:
    if not activity_ids or any(months[activity_id] is None for activity_id in activity_ids):
        return None
    return len(set().union(*(months[activity_id] for activity_id in activity_ids)))


def calculate_resume_timeline(resume: ResumeIntelligence, *, as_of: date) -> ResumeTimeline:
    """Use employment for overall and titled roles, and linked activities for skills."""
    months = {activity.activity_id: _activity_months(activity, as_of)
              for activity in resume.activities}
    roles: dict[str, list[str]] = {}
    employment = []
    for activity in resume.activities:
        if activity.activity_type == "employment":
            employment.append(activity.activity_id)
            title = " ".join(activity.title.casefold().replace("’", "'").split())
            roles.setdefault(title, []).append(activity.activity_id)

    role_months = {
        title: count for title, ids in roles.items()
        if (count := _union_months(ids, months)) is not None
    }
    skill_months: dict[str, int] = {}
    for skill in resume.skills:
        count = (skill.experience_months if skill.duration_source == "explicit"
                 else _union_months(skill.activity_ids, months))
        if count is not None:
            skill_months[skill.name] = count

    return ResumeTimeline(
        candidate=CandidateExperience(
            overall_months=_union_months(employment, months),
            role_months=role_months, skill_months=skill_months,
        ),
        dated_employment_months=len(set().union(*(months[key] or set() for key in employment))),
        unresolved_activity_ids=tuple(key for key, value in months.items() if value is None),
    )
