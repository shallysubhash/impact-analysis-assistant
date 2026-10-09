# NGO Evidence and Impact Reporting Assistant

An AI Engineering Buildcamp project that helps a Bengaluru NGO turn scattered programme information into evidence-backed, reviewable impact reports.

## The Problem

Programme information is scattered across WhatsApp, Gmail, Slack, PDFs, and mostly English audio recordings. NGO staff need a way to find relevant evidence, connect it to their existing impact framework, and identify supported results, conflicting information, and evidence gaps.

## What It Does

Programme staff upload authorised exports and files. The system transcribes audio, retrieves relevant evidence, and maps it to the NGO's existing impact framework.

It produces a reviewable report with supported indicator results, source citations, conflicting information, and evidence gaps. NGO staff review and approve findings before they are used.

## Setup

1. Install uv if you don't have it yet: https://docs.astral.sh/uv/getting-started/installation/

2. Clone this repository (or download the zip and extract it).

3. Create a `.env` file from the template and add your API key:

       cp .env.example .env

4. Install dependencies:

       uv sync

5. Start Jupyter:

       uv run jupyter notebook

## Notebooks

- `notebooks/01-setup.ipynb` - smoke test that confirms your environment works
- `notebooks/02-rag.ipynb` - a minimal RAG baseline you can adapt to your own data

## Data

Put your project data in the `data/` folder. See `notebooks/02-rag.ipynb` for how to load it.
