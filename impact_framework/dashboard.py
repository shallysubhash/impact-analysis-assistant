"""Streamlit interface for local report search and impact summaries."""

import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import streamlit as st
from openai import OpenAIError

from collector.drive_client import DriveError
from collector.drive_intake import check_drive
from collector.local_translations import translate_and_export
from collector.translation_client import GoogleTranslator, TranslationError
from impact_framework.agent import agent_error_message, ask_agent
from impact_framework.counts import (
    meeting_report_ids,
    reported_meeting_summary,
    supported_meetings,
)
from impact_framework.matching import propose_indicator_matches
from impact_framework.reporting import (
    build_report_summary,
    indicator_display,
    render_report_pdf,
    supporting_details,
)
from impact_framework.search import ReportQuery, search_reports
from impact_framework.translated_reports import load_translated_reports

DATA = Path(__file__).parents[1] / "data" / "synthetic_reports.json"

DATABASE = Path(__file__).parents[1] / "private" / "staff_reviews.sqlite3"


def load_demo_reports() -> list[dict[str, Any]]:
    """Load only the explicitly synthetic dashboard fixtures."""

    document = json.loads(DATA.read_text(encoding="utf-8"))

    reports = document.get("reports", [])

    if not isinstance(reports, list) or any(
        not isinstance(row, dict) or row.get("synthetic") is not True for row in reports
    ):
        raise ValueError("Dashboard data must contain synthetic reports only")

    return reports


def main() -> None:
    """Render report search, indicator suggestions, and supported counts."""

    st.set_page_config(page_title="Impact Analysis Assistant", layout="wide")

    st.title("Impact Analysis Assistant")

    st.subheader("Import from Google Drive")
    if st.button("Select chat export from Drive"):
        st.info(
            "A Google window will open. Use the Google account that owns the input folder. Select the actual .txt export, not a ZIP archive or Google document. If needed, upload the local .txt to that folder first. Cancel or finish within five minutes."
        )
        try:
            with st.spinner("Waiting for Google file selection..."):
                selection = subprocess.run(
                    [sys.executable, "-m", "collector.drive_auth", "--select-chat"],
                    cwd=Path(__file__).resolve().parents[1],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=330,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            if selection.returncode == 0:
                st.success(
                    "Google selection finished. Confirm the source below, then click Check Google Drive to verify and import accessible files."
                )
            else:
                st.error(
                    "Selection was cancelled or could not finish. Retry and check that Google Picker API is enabled in your Google project."
                )
        except (OSError, subprocess.TimeoutExpired):
            st.error(
                "Selection could not finish in time. Retry when ready to complete Google sign-in."
            )
    confirmed_source = st.checkbox(
        "All text exports in the configured folder are from the approved Koratagere source, "
        "with month/day/year dates and India time."
    )
    translation_project = st.text_input(
        "Google Cloud translation project", value="impact-analysis-assistant"
    )
    st.caption(
        "Checking Drive also sends new Kannada message text to Google Translation and saves English JSON in private/translated. Up to 20 messages are translated per click; completed translations are reused."
    )
    retry_translation = st.checkbox("Retry previously failed translations", value=False)
    if st.button(
        "Check Google Drive",
        disabled=not confirmed_source or not translation_project.strip(),
    ):
        try:
            with st.spinner("Checking files and importing new messages..."):
                intake = check_drive(DATABASE.parent)
        except DriveError as error:
            st.error(
                f"Drive import could not finish ({error.category}). Check Google access and retry. Completed local imports remain safe to retry."
            )
        except (OSError, ValueError, KeyError, sqlite3.Error):
            st.error(
                "Could not finish the import. Check the saved Google setup, export format, and local storage, then retry."
            )
        else:
            st.success(
                f"{intake.processed} files processed; {intake.new_messages} new messages; "
                f"{intake.overlapping_messages} overlapping entries; {intake.skipped} unchanged files skipped."
            )
            if intake.processed == 0 and intake.skipped == 0:
                st.info(
                    "No supported .txt exports are accessible in the configured folder. Check the Google account, folder and file type. A ZIP archive is not supported: upload its extracted .txt file and select that file to grant access."
                )
            translator = None
            try:
                with st.spinner(
                    "Translating pending messages and saving English files..."
                ):
                    translator = GoogleTranslator(
                        translation_project.strip(),
                        DATABASE.parent / "translation-token.json",
                    )
                    translated = translate_and_export(
                        DATABASE.parent,
                        translator,
                        "koratagere-tumkur-export",
                        retry_failed=retry_translation,
                    )
                st.success(
                    f"{translated['completed']} newly translated; {translated['files_saved']} English JSON files saved to private/translated."
                )
                if translated["failed"] or translated["remaining"]:
                    st.warning(
                        f"{translated['failed']} failed; {translated['remaining']} still pending. Completed work is saved. Fix API access or connection errors before selecting Retry previously failed translations; click again for pending messages."
                    )
                if translated["not_applicable"]:
                    st.caption(
                        f"{translated['not_applicable']} entries contain no Kannada script and were not translated."
                    )
            except TranslationError as error:
                st.error(
                    f"Messages imported, but translation could not finish ({error.category})."
                )
            except (OSError, ValueError, sqlite3.Error):
                st.error(
                    "Import finished, but translation or local JSON saving could not finish. Check translation sign-in, project, and local storage, then retry. Originals and completed database translations are retained."
                )
            finally:
                if translator is not None:
                    translator.close()
    st.caption(
        "Originals and English JSON are saved locally. Choose reports below to explore them."
    )

    source = st.radio(
        "Reports",
        ["Translated NGO reports (local only)", "Synthetic demo reports"],
    )
    is_demo = source == "Synthetic demo reports"
    st.caption(
        "Place names are extracted from labelled fields only. Other details may remain unknown."
    )

    try:
        reports = (
            load_demo_reports()
            if is_demo
            else load_translated_reports(DATABASE.parent / "translated")
        )

    except (OSError, ValueError):
        st.error("Reports could not be loaded. Check the selected local JSON files.")

        return

    if not reports:
        st.info("No reports are available for this source yet.")

        return

    st.subheader("Ask about the reports")
    if not is_demo:
        st.info(
            "For NGO reports, answering a question may send matching English message "
            "text and supported count evidence to the OpenAI API. The Kannada "
            "originals stay local. Ask only if this use of the reports is approved."
        )
    with st.form("agent-question"):
        question = st.text_input(
            "Ask a question",
            placeholder="How many supported community meetings are recorded?",
        )
        share_ngo_data = True
        if not is_demo:
            share_ngo_data = st.checkbox(
                "I confirm this NGO question and its matching English report text "
                "may be sent to the OpenAI API."
            )
        ask = st.form_submit_button("Ask")
    if ask:
        answer_key = "demo_agent_answer" if is_demo else "ngo_agent_answer"
        st.session_state.pop(answer_key, None)
        if not share_ngo_data:
            st.warning(
                "Confirm the data sharing choice before asking about NGO reports."
            )
        else:
            try:
                st.session_state[answer_key] = ask_agent(question, reports)
            except ValueError as error:
                st.warning(str(error))
            except OpenAIError as error:
                st.error(agent_error_message(error))
            except RuntimeError:
                st.error(
                    "The assistant used all its tool steps. Try a simpler question."
                )
            except Exception:
                st.error(
                    "The assistant could not complete the request. The report data was not changed."
                )
    answer_key = "demo_agent_answer" if is_demo else "ngo_agent_answer"
    if st.session_state.get(answer_key):
        answer = str(st.session_state[answer_key])
        answer_summary = build_report_summary(reports, source)
        for record in answer_summary["records"]:
            answer = answer.replace(
                record["id"], supporting_details(answer_summary, [record["id"]])
            )
        st.markdown(answer)

    st.caption(
        "Supported counts require explicit evidence of a distinct completed activity."
    )

    left, right = st.columns(2)

    place = left.text_input("Village or Gram Panchayat")

    topic = right.text_input("Topic")

    filtered = search_reports(
        reports, ReportQuery(place=place or None, topic=topic or None)
    )

    st.write(f"{len(filtered)} reports")
    completed = reported_meeting_summary(filtered)
    st.subheader("KA-P04-R06: Meetings reported as held")
    st.metric("Meetings reported as held", completed["total"])
    st.write(
        ", ".join(f"{name} ({count})" for name, count in completed["villages"].items())
        or "No meetings with a single named village yet."
    )
    st.caption(
        "Each report that describes a held meeting counts once. Shared event references are counted once. Without an event reference, duplicate reports may affect the total. Capacity building is assessed separately."
    )
    st.write(
        f"Meetings without a single village: {completed['unknown_village']}; mentions without evidence of a held meeting: {len(completed['excluded_report_ids'])}."
    )
    if completed["unverified_identity"]:
        st.info(
            f"{completed['unverified_identity']} counted reports lack a unique event reference. They may describe duplicate meetings."
        )

    st.subheader("Generate an impact report")
    st.caption(
        "Uses the selected source and the place/topic filters above. The PDF is "
        "created locally; suggested indicator matches are labelled as suggestions."
    )
    scope_hash = hashlib.sha256(
        json.dumps(filtered, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    report_scope = (source, place, topic, scope_hash, "reported-meetings-v3")
    if st.button("Generate report", disabled=not filtered):
        try:
            summary = build_report_summary(filtered, source)
            pdf = render_report_pdf(summary)
        except (OSError, ValueError):
            st.error("The report could not be generated. Check the selected records.")
        except Exception:
            st.error(
                "The PDF could not be created. The source reports were not changed."
            )
        else:
            st.session_state["generated_report"] = {
                "scope": report_scope,
                "summary": summary,
                "pdf": pdf,
            }
    generated = st.session_state.get("generated_report")
    if isinstance(generated, dict) and generated.get("scope") == report_scope:
        summary = generated["summary"]
        st.success("Report ready")
        st.write(
            f"{summary['report_count']} source reports; "
            f"{len(summary['meeting_report_ids'])} reports mention meetings; "
            f"{len(summary['supported_meetings'])} supported completed meetings."
        )
        st.table(
            [
                {
                    "Framework ID": row["id"],
                    "Output": row["output"],
                    "Supporting activities": indicator_display(summary, row),
                }
                for row in summary["indicators"]
            ]
        )
        st.download_button(
            "Download report (PDF)",
            data=generated["pdf"],
            file_name="impact-activity-report.pdf",
            mime="application/pdf",
        )

    if not filtered:
        st.info(
            "No reports match. Try the exact translated place spelling or use Topic to search the message text."
        )
        return

    display_summary = build_report_summary(filtered, source)
    st.subheader("Supporting details")
    st.table(
        [
            {
                "Meeting date": row["date"],
                "Village": row["village"],
                "Activity": row["activity"],
            }
            for row in display_summary["records"]
        ]
    )
    selected_id = st.selectbox(
        "Choose a report",
        [str(item.get("record_id", item.get("id"))) for item in filtered],
        format_func=lambda identifier: supporting_details(
            display_summary, [identifier]
        ),
    )

    report = next(
        item
        for item in filtered
        if str(item.get("record_id", item.get("id"))) == selected_id
    )

    original_column, translated_column = st.columns(2)

    original_column.text_area(
        "Original message", str(report.get("original_text", "")), disabled=True
    )

    translated_column.text_area(
        "English translation", str(report.get("english_translation", "")), disabled=True
    )

    suggestions = propose_indicator_matches(report)

    if not suggestions:
        st.info("No demo indicator was suggested for this report.")

    for match in suggestions:
        st.subheader(match.indicator_output)

        st.write("Status:", match.status)

        st.write("Evidence:", "; ".join(match.supporting_evidence))

        st.write("Needs checking:", "; ".join(match.missing_evidence))
        st.caption("This is a suggested match, not a supported count.")

    st.subheader("Supported counts — selected report source")

    counted = supported_meetings(reports)
    mentioned = meeting_report_ids(reports)
    mention_column, supported_column = st.columns(2)
    mention_column.metric("Reports mentioning meetings", len(mentioned))
    supported_column.metric("Supported completed community meetings", len(counted))
    st.caption(
        "The first number counts report records that mention meetings, including plans; it is not a count of distinct meetings. The second requires one verified completed event, a unique reference, and explicit climate and capacity-building evidence. Zero supported meetings does not mean no meetings were reported."
    )
    for _reference, source, evidence in counted:
        st.text(
            supporting_details(
                build_report_summary(reports, "Selected reports"), [source]
            )
        )
        st.write(evidence)


if __name__ == "__main__":
    main()
