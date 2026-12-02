"""Local, evidence-linked PDF summary of selected report records."""

import os
from collections import defaultdict
from datetime import datetime
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFError, TTFont
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from impact_framework import load_demo_framework
from impact_framework.counts import (
    completed_meeting_summary,
    meeting_report_ids,
    reported_meeting_summary,
    supported_meetings,
)
from impact_framework.matching import propose_indicator_matches


def _report_id(report: dict[str, Any]) -> str:
    identifier = report.get("record_id", report.get("id"))
    if not isinstance(identifier, str) or not identifier.strip():
        raise ValueError("A selected report has no ID")
    return identifier


def _place_names(details: dict[str, Any], field: str) -> list[str]:
    values = details.get(field)
    if not isinstance(values, list):
        return []
    names: list[str] = []
    for value in values:
        if isinstance(value, dict):
            name = value.get("english", value.get("original"))
            if isinstance(name, str) and name.strip():
                names.append(name.strip())
    return names


def build_report_summary(
    reports: list[dict[str, Any]], source: str, generated_at: datetime | None = None
) -> dict[str, Any]:
    """Summarize selected records without inferring activities or attendance."""
    if not reports:
        raise ValueError("There are no reports to include")
    timestamp = generated_at or datetime.now(ZoneInfo("Asia/Kolkata"))
    if timestamp.tzinfo is None:
        raise ValueError("Report generation time must include a timezone")
    indicators = load_demo_framework()
    matched: dict[str, set[str]] = {entry.id: set() for entry in indicators}
    places: dict[str, set[str]] = defaultdict(set)
    records: list[dict[str, str]] = []
    for report in reports:
        identifier = _report_id(report)
        details = report.get("activity_details")
        if not isinstance(details, dict):
            raise ValueError("A selected report has no activity details")
        gpus = _place_names(details, "gram_panchayats")
        villages = _place_names(details, "named_villages")
        for name in gpus:
            places[name].add(identifier)
        matches = propose_indicator_matches(report)
        for match in matches:
            matched[match.indicator_id].add(identifier)
        topics = details.get("topics")
        topic = (
            "; ".join(item for item in topics if isinstance(item, str))
            if isinstance(topics, list)
            else ""
        )
        records.append(
            {
                "id": identifier,
                "date": str(details.get("activity_date") or "Date not recorded"),
                "activity": str(
                    details.get("activity")
                    or topic
                    or "Activity not described in the translated fields"
                ),
                "gram_panchayat": ", ".join(gpus) or "Unknown",
                "village": ", ".join(villages) or "Unknown",
                "topic": topic or "Unknown",
                "indicator_ids": ", ".join(match.indicator_id for match in matches)
                or "No suggestion",
            }
        )
    return {
        "source": source,
        "generated_at": timestamp.astimezone(ZoneInfo("Asia/Kolkata")).strftime(
            "%d %B %Y, %I:%M %p IST"
        ),
        "report_count": len(reports),
        "completed_meetings": completed_meeting_summary(reports),
        "reported_meetings": reported_meeting_summary(reports),
        "meeting_report_ids": meeting_report_ids(reports),
        "supported_meetings": supported_meetings(reports),
        "indicators": [
            {
                "id": entry.id,
                "output": " ".join(entry.output.split()),
                "report_ids": sorted(matched[entry.id]),
            }
            for entry in indicators
        ],
        "gram_panchayats": [
            {"name": name, "report_ids": sorted(ids)}
            for name, ids in sorted(places.items())
        ],
        "records": records,
    }


def supporting_details(summary: dict[str, Any], identifiers: list[str]) -> str:
    """Describe source records without exposing internal identifiers."""
    selected = set(identifiers)
    return (
        "\n".join(
            f"{row['date']} | {row['village']} | {row['activity'][:160]}"
            for row in summary["records"]
            if row["id"] in selected
        )
        or "No supporting activity recorded"
    )


def indicator_display(summary: dict[str, Any], row: dict[str, Any]) -> str:
    """Show meeting results for R06 instead of its broad keyword suggestions."""
    if row["id"] != "KA-P04-R06":
        return supporting_details(summary, row["report_ids"])
    meetings = summary["reported_meetings"]
    villages = (
        ", ".join(f"{name} ({count})" for name, count in meetings["villages"].items())
        or "No village counts verified"
    )
    return (
        f"Meetings reported as held: {meetings['total']}. "
        f"Villages: {villages}. {meetings['unknown_village']} without a single village. "
        f"{len(meetings['excluded_report_ids'])} meeting mentions without evidence of a held meeting excluded. "
        f"{meetings['unverified_identity']} reports lack a unique event reference; "
        "duplicates may affect the total. Capacity building is not yet verified."
    )


def render_report_pdf(summary: dict[str, Any]) -> bytes:
    """Render the local report as PDF; no data is sent to an external service."""
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=42,
        rightMargin=42,
        topMargin=48,
        bottomMargin=48,
    )
    styles = getSampleStyleSheet()
    windows_dir = os.environ.get("WINDIR")
    if windows_dir:
        font_path = Path(windows_dir) / "Fonts" / "Nirmala.ttc"
        if font_path.is_file():
            try:
                if "ImpactKannada" not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(
                        TTFont("ImpactKannada", str(font_path), subfontIndex=0)
                    )
                styles["BodyText"].fontName = "ImpactKannada"
                styles["BodyText"].shaping = 1
            except (OSError, TTFError):
                pass

    def paragraph(value: object, style: str = "BodyText") -> Paragraph:
        text = escape(str(value)).replace("\n", "<br/>")
        return Paragraph(text, styles[style])

    def table(headers: list[str], rows: list[list[object]], widths: list[int]) -> Table:
        data = [[paragraph(item) for item in headers]]
        data.extend([[paragraph(item) for item in row] for row in rows])
        result = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
        result.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EFF4")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#B7C4CC")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        return result

    story: list[Any] = [
        paragraph("Impact Activity Report", "Title"),
        paragraph(f"Source: {summary['source']}"),
        paragraph(f"Generated: {summary['generated_at']}"),
        Spacer(1, 12),
        paragraph("Executive Summary", "Heading2"),
        paragraph(
            "This report summarizes selected message records. Indicator matches "
            "are suggestions; unsupported figures remain unknown."
        ),
        Spacer(1, 7),
        table(
            ["Measure", "Result", "Meaning"],
            [
                [
                    "Selected report records",
                    summary["report_count"],
                    "Supporting activity details listed below",
                ],
                [
                    "Reports mentioning meetings",
                    len(summary["meeting_report_ids"]),
                    "Includes planned meetings; not distinct events",
                ],
                [
                    "Supported completed meetings",
                    len(summary["supported_meetings"]),
                    "Only events with explicit completion and framework evidence",
                ],
                ["Unique participants", "Unknown", "No verified deduplicated register"],
                [
                    "Soil test or sapling totals",
                    "Unknown",
                    "Not in the selected report data",
                ],
            ],
            [170, 72, 286],
        ),
        Spacer(1, 14),
        paragraph("Karnataka Framework Mapping", "Heading2"),
        paragraph("KA-P04-R06: Meetings reported as held", "Heading3"),
        paragraph(
            f"Meetings reported as held: {summary['reported_meetings']['total']}"
        ),
        paragraph(
            ", ".join(
                f"{name} ({count})"
                for name, count in summary["reported_meetings"]["villages"].items()
            )
            or "No meetings with a single named village."
        ),
        paragraph(
            f"{summary['reported_meetings']['unknown_village']} meetings lack one village. {len(summary['reported_meetings']['excluded_report_ids'])} meeting mentions have no evidence the meeting happened. {summary['reported_meetings']['unverified_identity']} lack a unique event reference, so duplicates may affect the total. Capacity building is assessed separately."
        ),
        table(
            ["Meeting date", "Village", "Activity"],
            [
                [
                    event["date"],
                    event["village"],
                    event["activity"],
                ]
                for event in summary["reported_meetings"]["events"]
            ]
            or [["Unknown", "Unknown", "No eligible events"]],
            [130, 150, 248],
        ),
        Spacer(1, 12),
        paragraph(
            "The ten selected Karnataka Yes rows below show possible matches. "
            "A suggested activity is not proof of a completed output."
        ),
        Spacer(1, 7),
        table(
            ["Framework ID", "Output", "Supporting activities (suggested)"],
            [
                [
                    row["id"],
                    row["output"],
                    indicator_display(summary, row),
                ]
                for row in summary["indicators"]
            ],
            [100, 253, 175],
        ),
        Spacer(1, 14),
        paragraph("Gram Panchayat Breakdown", "Heading2"),
        table(
            ["Gram Panchayat", "Supporting activities"],
            [
                [row["name"], supporting_details(summary, row["report_ids"])]
                for row in summary["gram_panchayats"]
            ]
            or [["Unknown", "No explicit Gram Panchayat names in selected records"]],
            [180, 348],
        ),
        Spacer(1, 14),
        paragraph("Supporting Activity Details", "Heading2"),
        table(
            ["Meeting date", "Gram Panchayat / village", "Activity / topic"],
            [
                [
                    row["date"],
                    f"{row['gram_panchayat']} / {row['village']}",
                    f"{row['activity'][:160]} | {row['topic'][:160]}",
                ]
                for row in summary["records"]
            ],
            [90, 164, 274],
        ),
        Spacer(1, 14),
        paragraph("Evidence Gaps and Next Steps", "Heading2"),
        paragraph(
            "Check whether each activity happened or was only planned. Add event "
            "dates and unique event references before reporting distinct totals. "
            "Verify attendance and demographic figures from registers. Connect "
            "soil and other programme datasets before including their totals. "
            "Records with an unclear village, completion status, or event identity "
            "are excluded from meeting totals. The totals may therefore be incomplete. "
            "Inspect the original messages in the dashboard for clarification."
        ),
    ]

    def footer(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.drawString(42, 30, "Provisional local report - verify before sharing")
        canvas.drawRightString(letter[0] - 42, 30, f"Page {doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
