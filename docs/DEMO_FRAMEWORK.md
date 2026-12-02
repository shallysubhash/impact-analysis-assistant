# Ten-row Karnataka demo

The application demo loads only these ten source rows. Each row can contain
multiple numbered indicators; these are framework output rows, not ten
standalone numeric measures.

| Demo area | Source ID | What can be extracted from evidence |
| --- | --- | --- |
| Community meetings | KA-P04-R06 | Meetings held, reported stakeholder participation, issues discussed |
| Community training | KA-P04-R04 | Reported stakeholders trained and training topics |
| Community leadership and collectives | KA-P04-R12 | Groups formed, participation, leadership support, ongoing activities |
| Research and documentation shared | KA-P01-R04 | Partners reached, understanding, and resulting action points |
| Communication materials | KA-P01-R07 | Materials created and circulated |
| Government meetings | KA-P03-R03 | Completed meetings and officials engaged |
| Public awareness campaigns | KA-P04-R01 | Campaigns initiated and stakeholders reached |
| Local hubs and collectives | KA-P04-R08 | Hubs established, participants, duration, and activity |
| Community pilots | KA-P04-R10 | Pilot implementation, groups engaged, and readiness for scale |
| Community workshops | KA-P04-R11 | Completed events, stakeholders, and ideas emerging |

These are all marked Yes for Karnataka across strategies 1, 3, and 4.
Their original wording and indicators remain in the reference JSON.
Demo labels above are explanatory summaries, not replacements for the source.

## Use

Run `uv run --locked python -m impact_framework` to display the ten rows.
Python code can call `from impact_framework import load_demo_framework`.
The loader uses an explicit ID allowlist and fails if a required row is missing,
duplicated, malformed or no longer marked Yes.

The matching helpers are in `impact_framework.matching`:

```python
from impact_framework.matching import indicator_lookup, propose_indicator_matches

indicators = indicator_lookup("community meetings")
suggestions = propose_indicator_matches(synthetic_or_reviewed_report)
```

`indicator_lookup` searches only the ten demo rows and returns their source
indicator wording. `propose_indicator_matches` uses extracted English activity
details to propose a possible indicator, show the evidence and list missing
evidence. Results remain pending human review and `countable` is always false;
this helper does not approve impact counts. It is a conservative keyword-based
demo helper, not an LLM agent or a Kannada translation service. Tests use only
synthetic reports and can be run with `uv run --locked pytest tests/test_indicator_matching.py`.

## Evidence rules for the planned demo

- Keep decisions and proposed activities separate from completed activities.
- A proposal to organise training does not establish that anyone was trained.
- A committee meeting can support ongoing activity; it does not by itself prove
  that a new committee was formed or that leadership capacity improved.
- Attendance counts remain unknown when absent. Do not infer demographic groups.
- A Gram Panchayat mentioned as a location does not prove government involvement.
- Allow an outside-demo/needs-review result rather than forcing every message into
  one of these ten categories. Suggestions with missing evidence receive
  `needs_clarification`; they are never silently converted to counts.

## Source and extraction

Source: the user-provided `Impact Framework_Shally - Sheet1.pdf` (six pages).
`impact_framework/karnataka_yes.json` retains all 35 Yes-marked rows as reference,
but the demo loader returns only the ten IDs above. PDF SHA-256, page, extracted
table-row number and cell coordinates are stored for traceability. Row numbers
exclude the repeated header but include separator rows; IDs are source-version
locators, not universal indicator IDs.

All six page images were inspected. Yes counts per page were cross-checked using
text coordinates: 3, 6, 13, 12, 1, 0. Strategy counts: 2, 1, 21, 9, 2, 0.
Nine merged cells were resolved using cell geometry, not generic forward filling.
Source spelling and wrapped cell text are preserved. Blank cells are not invented.
One broader reference row says it may be too granular to measure; that wording is
retained. It is outside this demo subset.

This reference contains no beneficiary messages. Private chat exports, credentials,
and page-rendering intermediates remain outside the public application files.

## Search local report JSON

Run a filter against a local JSON file:

```powershell
uv run --locked python -m impact_framework.search_cli --reports private/ngo_reports_translated.json --place "ವಡ್ಡಗೆರೆ"
uv run --locked python -m impact_framework.search_cli --reports private/ngo_reports_translated.json --topic "monthly meeting" --from-date 09-12 --to-date 09-19
```

Place filters use exact Kannada or English fields already stored in each report;
English matching ignores case. Topic searches use the stored topics plus the
original and draft translation. Period boundaries use `MM-DD`, inclusive; when
the year is absent in a report, search does not invent it. A report with an
aggregate count and no place names does not match a specific place query. Search
returns whole matching records, which include private source text, so use local
output only. This module does not call AI or external services; aliases, fuzzy
matching, date-specific event filters and a dashboard are future additions.
