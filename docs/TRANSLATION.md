# Kannada-to-English translation

This optional command uses Google Cloud Translation Advanced (v3), explicitly
selecting general NMT, `kn` to `en`, and `text/plain`. Original message bodies,
sender identifiers and import evidence are never overwritten. English text lives
in a separate SQLite translations table linked by group, fingerprint and occurrence.
Neither the normal importer nor the normal uploader initiates translation.

## One-time Google setup

1. In the existing Google Cloud project, enable **Cloud Translation API**.
2. Enable billing for that project. Review costs and quotas before live use.
   The monthly NMT credit is not a hard spending cap.
3. The signed-in user needs permission to use the project and translate with NMT
   (normally Cloud Translation API User plus Service Usage Consumer, or equivalent
   existing roles). Do not grant broad roles just to bypass a specific error.
4. Record the Cloud **project ID**, not its display name or Drive folder ID.
5. Run `uv run --locked python -m collector.translation connect` and complete
   Google consent. This reuses the desktop client configuration but requests only
   the translation scope and saves a separate ignored private/translation-token.json.
   It does not change private/google-token.json or its limited Drive permissions.

The implementation uses the global translation endpoint. It does not promise
India-only processing. Only message bodies are sent, without separate sender or
group fields; bodies may themselves contain personal information. No redaction
or anonymisation is performed. Treat the private token and local database as
sensitive. Credentials, source text and translated text are not printed in logs.

## Run after importing an approved export

Use actual values in place of the example project/group identifiers:

```powershell
uv run --locked python -m collector.translation run --project-id YOUR_PROJECT_ID --group-id approved-pilot --approved-group approved-pilot --allow-cloud
```

`--allow-cloud` is an explicit operational acknowledgement that these messages
leave the computer. No private records were submitted during implementation.
For the first live test, use an isolated database of synthetic Kannada messages
and pass its path with `--database`; review the results before using real messages.

Messages containing Kannada letters are eligible, including mixed-script text.
Other messages are labelled `not_applicable`, not assumed to be English. Kannada
written in Latin letters is not detected automatically. Messages longer than
5,000 Unicode characters are retained with a review/error status rather than
silently truncated. Default processing limit: 20 messages per run, configurable
with `--max-messages` (1-100). Max three requests per message with short backoff.
Failures are persisted and require `--retry-failed` after the cause is resolved.
A failure stops the current run instead of sending the rest of the batch.

## Storage, caching and review

Each record stores source hash, requested model resource, source/target languages,
application translation version, completion timestamp, attempts, error category,
English text, review flags and separate upload status. The provider does not expose
a pinned NMT weights version here; the stored model resource is not proof that
Google's underlying model stayed unchanged.

Successfully saved translations are reused across runs. To deliberately produce a
new version, use `--version v2`; previous versions remain intact. Failed requests
and process crashes after a remote response but before local persistence can incur
repeat translation charges. This API has no application request idempotency key;
the implementation cannot guarantee exactly-once billing.

All machine translations require human review. Checks flag changed numeric tokens
(including Kannada-digit equivalence) and Kannada letters remaining in the result.
They cannot establish correct names, dates, domain terms, meaning, or whether a
planned action was mistranslated as completed. NMT has no custom instruction prompt.
No automatic correction, glossary, quality score, or review UI is implemented yet.

## Save English records to Drive

```powershell
uv run --locked python -m collector.upload --group-id approved-pilot --approved-group approved-pilot --kind translations
```

This uploads completed translations as separate JSON batches, linked to original
records by group, fingerprint and occurrence. The record type is
`unreviewed_translations`; original-message batches remain unchanged. Failed or
not-applicable translations are not uploaded. Both export kinds currently use
the `whatsapp-messages-<export-id>.json` filename pattern; inspect `record_type` to
distinguish them. Normal source uploads still use `--kind messages` (the default).
Upload completion never approves a translation. Review status remains pending.

The existing reserved Drive IDs, checksum verification, retry ledger and worker
lock apply to translation batches as well. Translation and upload share the same
database worker lock to prevent inconsistent snapshots. Back up the database with
workers stopped. The schema migration only adds tables and a defaulted upload-kind
column; existing source batches and remote IDs are preserved.

## Verification and limits

Run `uv run --locked python scripts/check.py`. Tests use synthetic Kannada and
mocked Google responses: original preservation, caching, version history, bounded
retries, group isolation, plain-text request contract, review flags, safe errors,
cloud opt-in, and separate translation exports. This verifies software behaviour,
not Kannada-to-English quality. Live API setup and human-reviewed translation
evaluation remain to be completed. The current private/message.txt has not been
imported because its format and approved source still need confirmation.

References: [translateText API](https://docs.cloud.google.com/translate/docs/reference/rest/v3/projects.locations/translateText),
[data-use policy](https://docs.cloud.google.com/translate/data-usage),
[setup](https://docs.cloud.google.com/translate/docs/setup),
[pricing](https://cloud.google.com/products/translate/pricing).
