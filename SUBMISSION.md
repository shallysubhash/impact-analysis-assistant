# RAG prototype submission

## Data chosen

I used six synthetic evidence records for a fictional Bengaluru NGO education programme, Bengaluru Learning Circles, for September 2026. They represent WhatsApp messages, a Gmail assessment summary, a Slack reconciliation note, PDF registration and attendance extracts, and an English audio transcript. They are stored in `data/synthetic_evidence.json`; a fictional impact framework is in `data/synthetic_framework.json`.

I chose synthetic data so I could build and verify the prototype immediately without accessing private NGO information. The records deliberately include conflicting enrolment counts and missing assessments. All source locators and indicator definitions are synthetic. The notebook loads prepared text; actual file extraction, audio transcription, and approval workflows are future work. Next, I will replace the prototype with authorised, redacted NGO exports and the NGO's approved framework.

Other realistic sources are authorised programme exports and registers, or public NGO annual reports for extraction and citation experiments.

## Example query

For Bengaluru Learning Circles in September 2026, draft REACH, ATTENDANCE and LEARNING indicator findings with source citations. What conflicts and evidence gaps need staff review?

## Answer produced by the notebook

**Synthetic demo — draft for staff review**

**Indicator Findings:**

1. **REACH (ID: REACH)**
   - Unique enrolled learners: 48 learners are recorded in the deduplicated registration register (E01, registration-register.pdf, page 2). This number is pending staff approval.
   - Conflict: The WhatsApp report states a reach count of 52 learners (E02, whatsapp-export.txt, message WA-014). Further reconciliation is required as discrepancies exist, including possibly duplicated or late registrations (E03, slack-export.json, message SL-022).

2. **ATTENDANCE (ID: ATTENDANCE)**
   - Attendance rate: 36 out of 48 enrolled learners attended at least 8 of the 10 sessions, resulting in a 75% attendance rate (36/48) (E04, attendance-register.pdf, page 3). This finding awaits approval due to reconciliation with reach figures. 

3. **LEARNING (ID: LEARNING)**
   - Percentage of learners improving: Among 30 learners with matched assessments, 20 improved by at least 10 percentage points, translating to 66.7% of assessed learners (20/30) (E05, gmail-export.mbox, message GM-008). However, 18 learners lack baseline and endline matches, which means overall gains cannot be claimed for the entire cohort (E06, staff-debrief-transcript.txt, 00:42-01:10).

**Conflicts and Gaps:**
- The main conflicts lie in the number of unique learners reported (48 vs. 52) and the absence of assessment data for 18 learners affecting learning claims.
- No final approvals are stated for the registration, attendance, and assessment results. 

**Next Steps for Staff Review:**
- Verify and approve the registration and attendance figures.
- Complete the reconciliation process for the reach count to clarify discrepancies.
- Address missing assessment data for the 18 learners to establish a full understanding of learning outcomes. 

All findings are pending approval from the NGO staff.
