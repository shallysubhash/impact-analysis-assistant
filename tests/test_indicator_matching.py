"""Synthetic evidence tests for framework lookup and cautious matching."""

import pytest

from impact_framework import DEMO_IDS
from impact_framework.matching import indicator_lookup, propose_indicator_matches


def report(**changes: object) -> dict[str, object]:
    value: dict[str, object] = {
        "record_id": "synthetic-report-1",
        "activity_details": {
            "activity": "Community meeting",
            "activity_status": "reported_as_held",
            "verified_event_count": None,
            "topics": ["Monthly meeting preparations"],
            "decisions": ["Everyone should attend the monthly meeting"],
            "planned_actions": [],
        },
    }
    value.update(changes)
    return value


def test_indicator_lookup_stays_within_ten_approved_rows() -> None:
    results = indicator_lookup()
    assert {row["id"] for row in results} == set(DEMO_IDS)
    assert all(
        row["jurisdiction"] == "Karnataka" and row["source_mark"] == "Yes"
        for row in results
    )
    assert len(indicator_lookup("Stakeholders capacities")) == 1


def test_meeting_suggestion_flags_climate_and_unique_event_gaps() -> None:
    matches = propose_indicator_matches(report())
    assert len(matches) == 1
    match = matches[0]
    assert match.indicator_id == "KA-P04-R06"
    assert match.status == "needs_clarification"
    assert any("climate" in gap.lower() for gap in match.missing_evidence)
    assert any("distinct meetings" in gap.lower() for gap in match.missing_evidence)
    assert match.countable is False
    assert match.review_status == "pending"


def test_planned_training_is_not_treated_as_completed() -> None:
    item = report(
        activity_details={
            "activity": "Community meeting",
            "activity_status": "reported_as_held",
            "topics": ["Training discussed"],
            "decisions": [],
            "planned_actions": ["Organise training"],
            "verified_event_count": 1,
        }
    )
    matches = propose_indicator_matches(item)
    assert {match.indicator_id for match in matches} == {"KA-P04-R06", "KA-P04-R04"}
    training = next(match for match in matches if match.indicator_id == "KA-P04-R04")
    assert any("actually occurred" in gap for gap in training.missing_evidence)
    assert training.countable is False


def test_committee_mention_does_not_prove_collective_formed() -> None:
    item = report(
        activity_details={
            "activity": "Youth Climate Action Committee meeting",
            "activity_status": "reported_as_held",
            "topics": ["Climate action"],
            "decisions": [],
            "planned_actions": [],
            "collective_established": None,
        }
    )
    matches = propose_indicator_matches(item)
    leadership = next(match for match in matches if match.indicator_id == "KA-P04-R12")
    assert any("established" in gap for gap in leadership.missing_evidence)
    assert leadership.status == "needs_clarification"


def test_new_demo_areas_are_only_suggestions() -> None:
    item = report(
        activity_details={
            "activity": "Pilot workshop with government officials",
            "activity_status": "planned",
            "topics": ["Community climate campaign and research study"],
            "decisions": [],
            "planned_actions": [],
        }
    )
    matches = propose_indicator_matches(item)
    identifiers = {match.indicator_id for match in matches}
    assert {"KA-P01-R04", "KA-P03-R03", "KA-P04-R01", "KA-P04-R10"} <= identifiers
    assert all(not match.countable for match in matches)
    assert all(match.missing_evidence for match in matches)


@pytest.mark.parametrize(
    "bad", [{}, {"id": "missing-details"}, {"record_id": "x", "activity_details": {}}]
)
def test_malformed_report_is_not_matched(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        propose_indicator_matches(bad)
