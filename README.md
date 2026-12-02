# NGO Evidence and Impact Reporting Assistant

An AI Engineering Buildcamp project that helps a Bengaluru NGO turn scattered programme information into evidence-backed, reviewable impact reports.

## The Problem

Programme information is scattered across WhatsApp, Gmail, Slack, PDFs, and mostly English audio recordings. NGO staff need a way to find relevant evidence, connect it to their existing impact framework, and identify supported results, conflicting information, and evidence gaps.

## What It Does

Programme staff upload authorised exports and files. The system transcribes audio, retrieves relevant evidence, and maps it to the NGO's existing impact framework.

It produces a reviewable report with supported indicator results, source citations, conflicting information, and evidence gaps. NGO staff review and approve findings before they are used.

## Setup

The [demo framework](docs/DEMO_FRAMEWORK.md) uses ten Karnataka Yes-marked rows.
Run `uv run --locked python -m impact_framework` to load them. Full source-row
provenance is retained; message classification is not implemented by this loader.

Optional Kannada-to-English translation is implemented as a separate, explicit
cloud command. It preserves originals, caches versioned results, flags review
issues and exports English records separately. See [translation setup and limits](docs/TRANSLATION.md).
Live translation and language-quality evaluation have not yet been completed.

The current collection pilot supports local WhatsApp text-export imports with
durable storage and provisional overlap detection. See
[WhatsApp import instructions and limitations](docs/WHATSAPP_IMPORT.md).
Google Drive upload supports durable batches, verified checksums and restart-safe
retries after account/folder setup. A local Streamlit dashboard can generate a
source-linked PDF summary from selected reports. The broader
features above describe the intended product; notebooks are an earlier prototype.

1. Install uv if you don't have it yet: https://docs.astral.sh/uv/getting-started/installation/

2. Clone this repository (or download the zip and extract it).

3. Create a `.env` file from the template and add your actual API key for the
   optional question assistant. The assistant reads this file when you click
   Ask; `OPENAI_MODEL` defaults to `gpt-4.1-mini`:

       cp .env.example .env

4. Install dependencies:

       uv sync

5. Start Jupyter:

       uv run jupyter notebook

## Python quality checks

From this repository folder, install the locked development tools and run all checks:

```powershell
uv sync --locked
uv run --locked python scripts/check.py
```

No API key, WhatsApp session or Google Drive access is needed for these checks.
The runner checks lint, formatting, types and tests, and returns a nonzero exit
code if any check fails. It does not rewrite files.

To run a single check:

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
```

To apply formatting intentionally, run `uv run --locked ruff format .`.
Ruff checks imports, common errors and selected bug-prone patterns; mypy uses
strict mode. Python modules and tests are checked, while exploratory notebooks,
local data and managed environments are excluded. The initial six tests verify
that the tools accept valid code and reject sample errors. Application behaviour
tests will be added with the integration; passing these tests does not validate
WhatsApp or Drive functionality. GitHub Actions is not configured yet.

See [coding standards](docs/CODING_STANDARDS.md) for project rules.

## Notebooks

- `notebooks/01-setup.ipynb` - smoke test that confirms your environment works
- `notebooks/02-rag.ipynb` - a minimal RAG baseline you can adapt to your own data

## Data

Put your project data in the `data/` folder. See `notebooks/02-rag.ipynb` for how to load it.

Local staff review demo: see [dashboard instructions](docs/DASHBOARD.md).
