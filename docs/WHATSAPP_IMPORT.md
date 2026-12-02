# Local WhatsApp export pilot

The agreed November scope uses manually exported text files, not a continuous
WhatsApp connection. Messages omitted from an export cannot be recovered here.
Import is local-only. A separate upload command sends new source records to the
configured private Google Drive folder. Neither command uses an AI service.

## Run

Keep private files under the ignored `private/` directory. Export the approved
group without media, then save the UTF-8 `.txt` there. From the repository root:

```powershell
uv sync --locked
uv run --locked python -m collector private/export.txt --group-id approved-pilot --approved-group approved-pilot --date-order DMY --utc-offset-minutes 330
```

The group key is your stable local identifier. Text exports contain no verifiable
group ID: the operator must check the source group each time. This is an explicit
manual-source exception to the live-connector allowlist rule, not automatic proof
of group membership. Do not mix different groups under one key.

Use DMY for day/month/year or MDY for month/day/year according to the export.
330 means UTC+05:30. The offset must describe the exported timestamps. Regions
with daylight-saving changes require separate handling; this pilot uses a fixed
offset. Android `date, time - ...` and iOS `[date, time] ...` slash-date headers
are supported, including AM/PM, seconds, multiline text and Unicode. Files are
limited to 20 MiB. Unrecognised preambles and invalid timestamps reject the import.
ZIP archives and attachments are not supported. Media placeholder text does not
mean the attachment has been captured. System notices retain an unknown sender.

## Overlap policy and evidence

SQLite retains original file bytes, receipt time, parsed messages and per-import
message references in one transaction. Repeat files are recognised by SHA-256.
Different date settings for an already-imported file are rejected.

Without native WhatsApp message IDs, group + timestamp + sender + exact text is
a provisional fingerprint. Repeated identical occurrences within an export are
preserved using an occurrence counter. Cross-file matches reuse the existing
candidate while retaining both source files and references. Truly distinct but
identical same-time messages cannot always be distinguished across partial exports.
All candidates remain pending human review; these are not approved activity counts.
Changed text is retained as a separate candidate. Semantic duplicate detection,
correction linking and the review interface are not implemented yet.

Original bytes are preserved exactly. Parsed message line endings become LF;
body spelling, Unicode and spacing are not normalised. A multiline body that
looks exactly like a message header is inherently ambiguous in a text export.
Review source evidence before approving records. No embedded content is executed.

## Privacy and recovery

The database contains private sender identifiers and message text in plaintext.
Keep the folder on a restricted, encrypted device. Fingerprints are not
anonymisation. Do not commit exports, databases or backups. The CLI prints counts
or safe error categories only. The import command does not use the network; the
upload command sends original message text and available sender identifiers to
the configured Drive folder. Keep that folder restricted to authorised users.

Each invocation acquires a SQLite write transaction with a ten-second lock timeout.
An interrupted transaction rolls back; rerun the same command after a failure.
For a backup, stop imports and copy `private/state.sqlite3` to restricted storage.
Restore the copy with imports stopped, then rerun an export to check overlap counts.
Retain original exports during the pilot; no automatic deletion is performed.

## Upload new messages

After importing a file and completing Google sign-in/folder selection, run:

```powershell
uv run --locked python -m collector.upload --group-id approved-pilot --approved-group approved-pilot
```

Use the same group key used during import. The command reads private/pilot.json
for the destination and private/google-token.json for OAuth. It sends batches of
up to 100 messages, at most 4 MiB each, as `whatsapp-messages-<export-id>.json`.
There are at most ten batches per run by default (`--max-batches` changes this).
Remaining message counts show work still waiting, including unbatched messages.
No full chat exports are uploaded. Source text, sender, UTC timestamp, provisional
identity, media limitation, review status and local evidence references are included.
These are **unreviewed source archives**, not approved activity totals. The review
status stays pending; upload never changes it. Source originals remain local.

Each immutable JSON payload is stored transactionally as a SQLite BLOB with its
message membership before upload. This avoids a partly written standalone file.
The uploader reserves a Drive file ID and commits it before sending content.
Every retry looks up that same ID. Completion requires matching folder, ID,
export property, JSON MIME type, byte count and MD5 content checksum. MD5 here is
a transfer-integrity check, not a security signature. A crash after Drive accepts
the file is reconciled on restart; the same ID prevents a second remote creation.

Repeated imports do not produce new upload batches for already assigned messages.
Distinct reports of the same event can still be separate source messages; semantic
activity deduplication is later work. The current database permanently pins each
group to its initial upload destination. Changing it requires an explicit migration.

A separate SQLite lock database excludes concurrent uploaders for the same state
database. Both live under private/ and are ignored by Git. Each batch has at most
three attempts with 1- and 2-second backoff; requests and OAuth refresh have bounded
timeouts. Outages preserve the backlog. Re-run the upload command to resume.
Authentication, permission, quota and checksum failures stop the batch with a safe
error category. Fix the cause, then use `--retry-blocked` to retry explicitly.
For `sign_in_required`, run the sign-in/folder-selection command again first.
For `storage_quota_exceeded`, make space in the signed-in Google account before
retrying; permission changes will not fix an exhausted storage allocation.
Never delete the state database to fix an upload error: it holds remote file IDs.
Back up the state database only with both import and upload processes stopped.
Losing or restoring a stale ledger can cause duplicates; live remote copies are
not a substitute for that ledger backup. Completed remote files are not continually
audited for later deletion or edits; this pilot has no repair/delete workflow.

Files or individual messages over the batch size limit require manual handling;
there is no resumable large-media uploader. Folder watching and scheduling are
not installed: both import and upload are explicit commands at this stage.

### Synthetic live check (optional)

```powershell
uv run --locked python -m collector.drive_smoke --live
```

This deliberately creates one synthetic JSON file in the configured Drive folder
and retains it for inspection. It uses an isolated database in
private/synthetic-upload-check/, verifies the remote checksum, and imports/uploads
the same synthetic export twice to check that no second batch is made. It never
reads real exports. Normal tests mock Drive and do not run this command.
If a live check was blocked, fix the reported cause and run the same command with
`--retry-blocked`. It reuses the durable export and reserved Drive file ID.

Live acceptance passed on 11 November 2026: the saved synthetic batch containing
two messages uploaded successfully, and its remote content checksum and destination
were verified. Repeating the import/upload produced zero additional uploads. No
real WhatsApp records were used. The previous storage-quota rejection was recovered
using the existing ledger and reserved file ID. Offline tests additionally verify
crash reconciliation, bounded retries, permission/quota failures, checksum
mismatches, concurrent-worker exclusion, group isolation and incremental uploads.

### Google sign-in (connection preparation)

Create a Google Cloud Desktop OAuth client with the Drive API enabled. Keep its
JSON in `private/google-oauth-client.json`. Add your account as a test user if the
consent configuration is External and in Testing. Run:

```powershell
uv run --locked python -m collector.drive_auth
```

The browser opens a Google consent screen, with a five-minute local callback
timeout. Credentials are stored atomically in ignored `private/google-token.json`.
This file contains a refresh token: protect it like a password. The app requests
only `drive.file`, not access to all of your Drive. A pasted folder link alone
does not authorise that existing folder. Enable Google Picker API and run
`uv run --locked python -m collector.drive_auth --select-folder` to select the
destination configured in private/pilot.json. The desktop Picker is integrated
into consent, restricted to that folder. The application then checks the Drive
API for the expected folder ID, folder type, non-trashed status and permission to
add files. It does not request access to all Drive files. Basic sign-in does not upload anything
or verify the destination folder. Do not broaden permissions to bypass this step.

To revoke access, remove the app in your Google account's connected-app settings.
To reconnect, run the sign-in command again; failed sign-in preserves an existing
token. Testing-mode credentials may expire and require sign-in again. The two
new runtime dependencies are `google-auth-oauthlib` for OAuth and `requests` for
its HTTP integration. Mocked tests never open a browser or contact Google.

## Verification

Run `uv run --locked python scripts/check.py`. Synthetic tests cover repeated and
overlapping imports across connections, identical occurrences, changed/older
messages, Unicode, unknown senders, date interpretation, source allowlisting and
invalid-input rejection without partial persistence.
