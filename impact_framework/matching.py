"""Evidence-linked indicator lookup and cautious match suggestions."""

import re
from dataclasses import asdict, dataclass
from typing import Any

from impact_framework import FrameworkEntry, load_demo_framework


@dataclass(frozen=True)
class MatchSuggestion:
    """A review suggestion; it never represents an approved count."""

    report_id: str
    indicator_id: str
    indicator_output: str
    status: str
    supporting_evidence: tuple[str, ...]
    missing_evidence: tuple[str, ...]
    reason: str
    countable: bool = False
    review_status: str = "pending"


def indicator_lookup(query: str = "") -> list[dict[str, Any]]:
    """Search the ten allowed framework rows and retain original indicators."""
    normalized = " ".join(query.casefold().split())
    results = []
    for entry in load_demo_framework():
        searchable = " ".join(
            (
                entry.id,
                entry.strategy,
                entry.activity_type,
                entry.activities,
                entry.output,
                entry.output_indicator,
                entry.method,
            )
        ).casefold()
        if normalized and normalized not in " ".join(searchable.split()):
            continue
        results.append(
            {**asdict(entry), "jurisdiction": "Karnataka", "source_mark": "Yes"}
        )
    return results


def _evidence(report: dict[str, Any]) -> str:
    """Join only factual fields from a report for conservative matching."""
    details = report.get("activity_details")
    if not isinstance(details, dict):
        return ""
    values: list[str] = []
    for key in (
        "activity",
        "activity_status",
        "village_coverage",
        "topics",
        "decisions",
        "planned_actions",
    ):
        value = details.get(key)
        if isinstance(value, str):
            values.append(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, str):
                    values.append(item)
                elif isinstance(item, dict) and isinstance(item.get("action"), str):
                    values.append(item["action"])
    translation = report.get("english_translation")
    if isinstance(translation, str):
        values.append(translation)
    return " ".join(values)


def propose_indicator_matches(report: dict[str, Any]) -> list[MatchSuggestion]:
    """Suggest relevant indicators with explicit gaps and source evidence.

    Activity keyword overlap only proposes review. It does not establish impact,
    climate relevance, completion, unique attendance, or an approved count.
    """
    report_id = report.get("record_id", report.get("id"))
    if not isinstance(report_id, str) or not report_id:
        raise ValueError("Report needs a stable record_id or id")
    details = report.get("activity_details")
    if not isinstance(details, dict):
        raise ValueError("Report needs extracted activity_details")
    evidence = _evidence(report)
    if not evidence:
        raise ValueError("Report has no activity evidence")
    words = set(re.findall(r"[a-z]+", evidence.casefold()))
    climate_explicit = bool(words & {"climate", "climatic", "resilience", "resilient"})
    candidates: list[tuple[str, tuple[str, ...], tuple[str, ...], str]] = []
    meeting = bool(words & {"meeting", "meetings", "convening", "convenings"})
    training = bool(words & {"training", "trainings", "trained", "capacity"})
    leadership = bool(words & {"committee", "collective", "collectives", "leadership"})

    if meeting:
        gaps = ["Evidence that the meeting addressed climate change or climate action."]
        gaps.append(
            "Evidence that the meeting built community group capacity, as stated in the indicator."
        )
        if details.get("verified_event_count") is None:
            gaps.append(
                "Verified number of distinct meetings; the report may cover multiple villages."
            )
        candidates.append(
            (
                "KA-P04-R06",
                ("Reported meeting activity.",),
                tuple(gaps),
                "The report describes meeting activity, but the indicator concerns community capacity on climate change/action.",
            )
        )
    if training:
        planned = any(
            "planned" in item.casefold()
            for item in details.get("planned_actions", [])
            if isinstance(item, str)
        )
        gaps = (
            ["Evidence that training actually occurred."]
            if planned or details.get("activity_status") != "completed"
            else []
        )
        gaps.extend(
            [
                "Climate change/action training content.",
                "Stakeholder groups and training detail.",
            ]
        )
        candidates.append(
            (
                "KA-P04-R04",
                ("Training is mentioned in report evidence.",),
                tuple(gaps),
                "Mentioning or planning training does not establish completed climate training.",
            )
        )
    if leadership:
        established = details.get("collective_established") is True
        gaps = (
            []
            if established
            else [
                "Evidence that a representative community leadership structure or collective was established."
            ]
        )
        gaps.extend(
            [
                "Evidence connecting the group to climate action.",
                "Participation and ongoing group activity.",
            ]
        )
        candidates.append(
            (
                "KA-P04-R12",
                ("A committee, collective, or leadership group is mentioned.",),
                tuple(gaps),
                "A group mention alone does not establish formation or climate leadership outcomes.",
            )
        )

    if words & {"research", "study", "studies", "dataset", "handbook"}:
        candidates.append(
            (
                "KA-P01-R04",
                ("Research or documentation is mentioned.",),
                ("Evidence that research was shared with network partners and used.",),
                "A research mention does not establish partner access or learning.",
            )
        )
    if words & {"materials", "module", "modules", "tool", "tools", "publication"}:
        candidates.append(
            (
                "KA-P01-R07",
                ("Communication material or a tool is mentioned.",),
                ("Evidence of a completed material and its dissemination.",),
                "A material mention does not establish publication or reach.",
            )
        )
    if words & {"government", "official", "officials", "department"} and (
        meeting or words & {"workshop", "seminar", "roundtable"}
    ):
        candidates.append(
            (
                "KA-P03-R03",
                ("A meeting with government participants is mentioned.",),
                ("Government department, official roles, and completed event.",),
                "A location name alone cannot establish government engagement.",
            )
        )
    if words & {"campaign", "campaigns"}:
        candidates.append(
            (
                "KA-P04-R01",
                ("A public campaign is mentioned.",),
                ("Evidence the campaign occurred and who it reached.",),
                "A campaign plan does not establish a completed campaign.",
            )
        )
    if words & {"hub", "hubs", "center", "centers", "centre", "centres"}:
        candidates.append(
            (
                "KA-P04-R08",
                ("A local hub or centre is mentioned.",),
                ("Evidence the hub was established and active.",),
                "A hub mention alone does not establish formation or duration.",
            )
        )
    if words & {"pilot", "pilots"}:
        candidates.append(
            (
                "KA-P04-R10",
                ("A pilot initiative is mentioned.",),
                ("Evidence of implementation, groups engaged, and results.",),
                "A proposed pilot does not establish implementation.",
            )
        )
    if words & {"workshop", "workshops", "seminar", "seminars", "roundtable"}:
        candidates.append(
            (
                "KA-P04-R11",
                ("A community workshop or seminar is mentioned.",),
                ("Evidence the event occurred, who engaged, and ideas that emerged.",),
                "A workshop mention alone does not establish community engagement.",
            )
        )

    by_id = {entry.id: entry for entry in load_demo_framework()}
    suggestions = []
    for indicator_id, support, gap_evidence, reason in candidates:
        entry: FrameworkEntry = by_id[indicator_id]
        missing_evidence = gap_evidence
        if not climate_explicit and not any(
            "climate" in gap.casefold() for gap in gaps
        ):
            missing_evidence = (
                *gaps,
                "Climate change/action connection is not explicit in the evidence.",
            )
        suggestions.append(
            MatchSuggestion(
                report_id=report_id,
                indicator_id=indicator_id,
                indicator_output=entry.output,
                status="needs_clarification"
                if missing_evidence
                else "proposed_pending_review",
                supporting_evidence=support,
                missing_evidence=missing_evidence,
                reason=reason,
            )
        )
    return suggestions
