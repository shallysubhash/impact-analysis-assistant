# Project coding standards

Version 1.0 | 26 October 2026

## Purpose and sources

Build a small, understandable system that preserves NGO updates accurately and can recover from connection failures. This document defines our project policy. It adapts selected principles from the references below; it does not incorporate an entire external style guide or book as mandatory rules.

| Reference | What we adopt |
| --- | --- |
| [Python PEP 8](https://peps.python.org/pep-0008/) | Clear naming, readable code and consistent layout. |
| [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html) | Useful docstrings, explicit exception handling and type annotations. |
| [Ruff documentation](https://docs.astral.sh/ruff/) | One Python formatting and linting tool, configured in the repository. |
| [pytest good practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html) | Repeatable tests, fixtures and isolated test data. |
| [TypeScript strict mode](https://www.typescriptlang.org/tsconfig/strict.html) | Strict checking for a future Node collector. |
| [Glific Maytapi integration](https://github.com/glific/glific/tree/master/lib/glific/providers/maytapi) | Separate provider adapters, explicit message records and background work. |
| [Glific safe logging check](https://github.com/glific/glific/blob/master/.credo/checks/no_raw_inspect.ex) | Prevent secrets and sensitive runtime data entering logs. |

Books are useful for learning design and testing principles, but are not the executable specification for this project. Repository rules and configured checks are the working standard. Review licences before copying third-party code; these rules are our own adaptation of ideas.

## How the rules are applied

`AGENTS.md` tells the coding assistant to read these standards. It is guidance, not a test runner. There is no need to paste a long standards prompt before every request when working in this repository with an assistant that supports this convention. Other tools may require an explicit reference to the file.

Before coding, read the relevant implementation and check for existing changes. After coding, run the applicable checks. Once configured, CI should repeat the checks on pull requests. Avoid running the entire test suite before every discussion or documentation prompt.

Current status: Python development checks are configured in `pyproject.toml` and pinned in `uv.lock`. Run `uv sync --locked`, then `uv run --locked python scripts/check.py`. The runner checks lint, formatting, types and tests without rewriting source. It returns failure if any gate fails. Research notebooks, local data and managed environments are excluded. The initial six tests validate the tools with synthetic code; application behaviour tests will follow implementation. CI and the Node connector are not configured yet.

## Scope and component boundaries

Phase 1 collects from the authorised WhatsApp group and archives to Google Drive. Keep the existing research notebooks available, but put reusable production logic in importable modules when implementation begins.

Separate five responsibilities: the WhatsApp connection; message validation; persistent records and attachments; export generation; Google Drive upload. Connection-specific fields should be translated into a documented, versioned internal record at the adapter boundary.

Use SQLite for the local pilot's processing state unless demonstrated requirements justify a different database. Keep business logic independent of network clients, clocks and scheduling so tests can replace those dependencies. Do not add FastAPI, PostgreSQL, queues, a dashboard or AI solely to satisfy a design pattern.

## Python conventions

- Use `snake_case` for functions and variables, `PascalCase` for classes and `UPPER_CASE` for constants. Prefer names that describe domain meaning.
- Use four-space indentation and UTF-8. The configured Ruff line length is 88, a project choice rather than literal adoption of PEP 8's line-length recommendation.
- Annotate public functions and adapter boundaries. Validate external records at runtime; annotations alone do not validate data.
- Document public functions where behaviour, side effects, return values or exceptions are not obvious. Comments explain why, not merely repeat the code.
- Catch specific exceptions. A broad exception handler is acceptable at a worker boundary only if it records a safe error and preserves recoverable work.
- Keep settings in validated configuration. Use environment variables or a protected credential store for secrets. Do not hard-code machine-specific paths.
- Use timezone-aware UTC internally and convert to the configured NGO timezone for display and dated folders. Preserve source time and receipt time separately.
- Avoid introducing mutable global application state and import-time network or file operations.

## Data integrity and recovery

1. Allowlist stable group IDs. A matching group display name is insufficient authority to collect data.
2. Preserve original text and captions exactly, including regional scripts and emoji. Translation must later be stored separately with provenance.
3. Record source message ID, source/group identity, available sender identifier, source and receipt timestamps, message type, attachment references and schema version. Sender phone numbers may be unavailable; record that explicitly.
4. Use database uniqueness constraints for the documented source/group/message identity. Do not deduplicate solely by text, sender name, filename or date. Records lacking a reliable source ID need an explicit review/fallback policy, not silent suppression.
5. Persist safely across crashes. Publish complete local files using temporary writes followed by an atomic rename on the same filesystem; use database transactions for related state changes.
6. Track message capture, attachment download and Drive export independently. A text message with missing media must remain visible as incomplete rather than disappearing or being labelled fully archived.
7. Use a durable upload ledger with stable export IDs and returned Drive file IDs. Reconcile uncertain remote outcomes before creating another file. Filenames alone are not an idempotency mechanism.
8. Prevent overlapping scheduled jobs from processing the same export concurrently. Retry transient failures with bounded backoff; authentication and validation failures need a visible actionable status.
9. Download available attachments promptly. Do not assume temporary provider URLs or missed message history remain recoverable.
10. Retain local originals during the pilot. Introduce deletion only through an agreed retention policy after verifying remote copies. Keep backup and restore instructions for processing state.

## Privacy and external input

Keep credentials, QR/session data, raw payloads, real NGO records and local databases out of source control. Use synthetic fixtures. Review exports and notebook outputs before committing; ignored files alone do not protect embedded data.

Operational logs should include event type, internal correlation ID, component, outcome and safe error category. Do not log message contents, full phone numbers, access tokens, authenticated URLs or entire provider responses. Raw evidence belongs in restricted storage with a retention policy, not general logs.

Treat attachments as untrusted: sanitise filenames, enforce destination path boundaries, set size limits and verify supported types. Never execute an attachment. Validate external download destinations and avoid forwarding credentials across redirects. If AI is added later, retrieved content remains data rather than instructions.

Use the minimum Drive access required. For personal My Drive, use an appropriate OAuth user flow; do not assume sharing an ordinary folder provides a service account with storage ownership. Document credential revocation and reconnection procedures.

## Tests and quality gates

Tests must verify observable behaviour, not mirror implementation details. Essential scenarios as the integration is built:

- Regional-language text, emoji and captions survive export unchanged.
- Only the approved group is captured; unrelated groups and direct messages are excluded.
- Duplicate delivery produces one record, including after restart.
- Unknown senders and failed attachments produce explicit incomplete/review states.
- Network outages preserve the backlog and resume without data loss or duplicate uploads.
- A crash after Drive accepts an upload but before local acknowledgement is reconciled.
- Overlapping scheduled runs cannot create duplicate exports.
- Date folders are correct across midnight in the configured timezone.
- Credentials and sensitive content do not appear in operational logs.

Use temporary directories and databases; fake clocks where time matters. Mock WhatsApp and Drive for normal tests. Live acceptance tests are separate, opt-in and use an agreed test group/folder.

The Python gates below run through `uv run --locked python scripts/check.py`. Run `uv run --locked ruff format .` separately to apply formatting. Pin compatible tool versions in development dependencies and update lockfiles. Do not weaken checks merely to hide a failure; explain narrow exceptions in code or configuration.

| Component | Checks and status |
| --- | --- |
| Python integration | Configured: Ruff lint and format check, strict mypy on Python modules/tests, pytest. Application behaviour tests still need implementation. |
| Node collector when created | TypeScript `strict` and no-emit check, ESLint, Prettier check and collector behaviour tests. |
| Repository | Secret/dependency checks appropriate to the chosen tooling and a review of changed files. |
| Future C# and Blazor work | Define a scoped standard and .NET checks when that component starts. |

Do not impose a blanket coverage percentage before the application exists. Prioritise meaningful coverage of capture, persistence and retry failure paths. Documentation-only changes need content and link/path verification, not new unit tests.

## Definition of done

- The requested behaviour is implemented without unrelated changes.
- Relevant configured checks pass, or failures and unavailable checks are explicitly reported.
- No credentials, session material or real beneficiary data appear in the diff.
- Recovery behaviour is tested for changed persistence or upload paths.
- Setup and operating instructions reflect changes that affect users.
- Any material architectural decision includes its reason and consequences.
- Completion reports state what was actually verified; documentation describing a gate is not proof of enforcement.
