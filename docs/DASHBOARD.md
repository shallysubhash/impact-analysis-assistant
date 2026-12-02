# Local report dashboard

From the application repository in PowerShell:

```powershell
.\.tools\bin\uv.exe sync --locked
.\.tools\bin\uv.exe run --locked python -m streamlit run impact_framework/dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

Open http://localhost:8501 and keep the terminal open. Press Ctrl+C to stop.
Choose a report to see the original message, English translation, and suggested
indicator matches. The dashboard has no staff decision form because the incoming
messages are screened upstream. Suggestions still show evidence gaps.

## Generate a local PDF report

KA-P04-R06 shows reports describing meetings that happened and a village
breakdown where one village is named. A report saying a meeting was held, or
describing a meeting venue and discussion, counts as one meeting. A message
only announcing a future meeting does not count. References shared across
reports count once. Without an event reference, each report counts separately,
so duplicate event reports may affect the total. Missing villages are shown
separately. Climate and capacity-building evidence are assessed separately.

Choose **Translated NGO reports** or **Synthetic demo reports**, optionally enter
a Village/Gram Panchayat or Topic filter, then click **Generate report**. The
dashboard previews the ten Karnataka framework rows and offers **Download report
(PDF)**. The PDF includes an executive summary, report-mention and supported
meeting counts, suggested indicator matches with source report IDs, a Gram
Panchayat breakdown, a source index, and evidence gaps. It is generated locally
without an OpenAI request. The selected reports and filters define its scope;
empty results disable the button.

The PDF is a provisional activity summary, not a verified impact claim. It does
not infer unique participants, soil-test totals, completed activities, or missing
dates. Those remain unknown until supporting datasets and event evidence are
available. No PDF is saved automatically; use the download button and keep the
file in approved private storage.

The two reports in `data/synthetic_reports.json` are invented demo messages.
They contain no real NGO records. Matching uses the existing conservative
English keyword helper. Older review databases remain on disk but are no longer
read or changed by this dashboard.

Missing demo data is shown on the page. No API key, phone connection, or Google
Drive access is required to view the synthetic reports.

The dashboard shows two different numbers for the selected source. **Reports
mentioning meetings** counts distinct report IDs whose English translation,
original Kannada text, or activity field mentions a meeting; this includes
planned meetings and is not a
count of distinct events. The assistant answers a general “How many meetings
are recorded?” question using this report count and its IDs, while explaining
that the total number of distinct meetings is unknown.

**Supported completed community meetings** comes from explicit evidence in
the selected reports, not old dashboard decisions. A report qualifies only when
`activity_details` has
`activity_status: "completed"`, `verified_event_count: 1`, and a
`meeting_evidence` object with nonempty `event_reference`, `completion`,
`climate`, and `capacity` text. The same event reference counts once across
reports. Current imported translations leave completion and event count unknown,
so they do not qualify automatically. Zero means no report meets these evidence
requirements; it does not mean no meetings happened. No participant total is
calculated.

## Optional question assistant

Put `OPENAI_API_KEY=your-actual-key` in the repository's ignored `.env` file,
then restart the dashboard. `OPENAI_MODEL` is optional and defaults to
`gpt-4.1-mini`; it can also be set in `.env`. Settings in the PowerShell window
take precedence over `.env`. The assistant uses the currently selected report
source and the approved demo indicators. For NGO reports, the dashboard requires
confirmation before each API question. Example questions: Find reports about
training; Which indicator covers community meetings?; How many supported
community meetings are recorded? It uses at most three read-only tool rounds.
Its count tool uses the same report evidence rules as the dashboard. A live API
call requires your own key and is not part of local checks.

If Ask fails, the dashboard shows a safe category for authentication, model
access, request format, usage limits, timeout, or connection problems. It does
not display the provider's raw error, which could contain private content.

## Check Google Drive

The dashboard now has a Check Google Drive button. Confirm the folder contains
only exports from the approved Koratagere source before clicking. This source
uses month/day/year and India time, matching the earlier manual import.

The button reads the folder from private/pilot.json using the existing Google
token. It downloads accessible text/plain .txt exports (up to 20 MiB each) to
private/drive_inbox with generated names, verifies size and checksum, and calls
the existing importer. The local intake ledger records file IDs and versions.
Repeated clicks skip unchanged versions; changed and overlapping exports still
use the importer's message deduplication. Interrupted imports can be retried.
Concurrent intake runs are excluded with a local database lock. Drive originals
are not modified. A folder listing is limited to 1,000 entries per check.

The current per-file Google permission only exposes files authorized for this
app. Selecting a folder does not grant access to all manually uploaded children.
An empty accessible list is not proof that the folder is empty. Use Select chat export from Drive to grant access to a text export. This does not widen OAuth scopes.

If sign-in is required, from the application repository run:

```powershell
.\.tools\bin\uv.exe run --locked python -m collector.drive_auth
```

Then retry the button. The connection check during implementation returned
sign_in_required; live downloading remains unverified until reconnection.
Intake now translates pending Kannada messages and saves local JSON after a successful Drive check. It does not load real messages into the synthetic review dashboard.


### Select a chat export

Click **Select chat export from Drive**. Google sign-in and its file picker
open in the default browser on the computer running Streamlit. Select the .txt
export inside the configured input folder and return to the dashboard. Then
confirm the source checkbox and click **Check Google Drive**. Selecting a file
does not import it, and files outside the configured folder are not imported.
Each newly uploaded file may need selection once. Google Picker API must be
enabled for the existing OAuth project. Cancellation or timeout displays a safe
error; the previous saved token is retained when consent fails. The wait is
bounded to five minutes, with a 330-second helper process timeout.

The same operation is available from the project terminal:

```powershell
.\.tools\bin\uv.exe run --locked python -m collector.drive_auth --select-chat
```

Uses Google's desktop/mobile Picker integration:
https://developers.google.com/workspace/drive/picker/guides/desktop-mobile-picker
Mocked authorization tests pass; actual Google file selection still requires
user interaction and has not yet been verified for the NGO export.

If the picker appears empty, check the selected Google account. The picker now shows all file types so archives are visible, but import still accepts only .txt text/plain exports. Upload the extracted .txt from your local private folder if the Drive copy is a ZIP. Select that uploaded text file. Changing file visibility does not widen Google permissions.


## Drive import, translation and local English files

The Check Google Drive button now imports accessible exports, translates pending
Kannada messages, and writes one JSON file per completed translation into
private/translated/. Enter the Google Cloud project in the dashboard (the pilot
uses impact-analysis-assistant). Translation sign-in must already be saved by
`python -m collector.translation connect`. The page explains that clicking sends
message bodies to Google Cloud Translation; names within message text are not
redacted. Original downloads remain in private/drive_inbox/.

Each JSON contains original_text, english_text, UTC timestamp, source fingerprint
and occurrence, model/version, review flags and pending review status. These are
unreviewed translations, not extracted activity reports or approved counts.
Existing completed v1 translations are reused. Unchanged files still trigger
processing of pending translations, so retries do not require re-uploading.
At most 20 messages are translated per click. Remaining and failed counts are
shown separately. Select Retry previously failed translations after correcting
the cause; successful messages are not retransmitted. Entries without Kannada
script are left in the original database and are not exported as translations.

JSON files are replaced atomically. If writing fails, the cached translation stays
in the database and the next click can export it without translating it again.
Stop workers before backing up the database and private folders. Both folders
contain private text and are excluded from Git. No translated JSON is uploaded
to Drive by this button. The dashboard can show synthetic or local translated reports.

Synthetic tests: `python -m pytest tests/test_local_translations.py tests/test_translation.py`.
They cover cached exports, original preservation, failed writes and recovery,
translation failures and explicit retry. No real NGO text is used in these tests.

## Explore translated reports
The Reports selector defaults to local translated NGO reports. It loads private/translated JSON and extracts plain comma-separated village and Gram Panchayat lists from explicit English field labels. Coverage descriptions remain unknown. Place matching uses the exact translated spelling, ignoring case. Topic search also searches full message text. This is limited label extraction, not full activity extraction; dates, participants and completion remain unknown. Originals are preserved. AI questions are available for either source. NGO questions require an explicit confirmation on each Ask submission. The agent receives the question and can receive matching English report text or supported meeting evidence through its read-only tools; Kannada originals are not included in those tool results. Do not use this option unless sharing those NGO records with the configured OpenAI API account is approved. Switching between demo and NGO reports keeps answers separate. Local search does not require the OpenAI API.
