# ruff: noqa: E501
# Keep the frozen fixture passages and question strings verbatim.
"""Generate an original synthetic document and freeze the pilot cases."""

import json
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

ROOT = Path(__file__).parent
PAGES = [
    (
        "1. Service catalogue and work queues",
        [
            "The Orchid-9 fictional incident assistant reads service events from a dedicated internal queue. The production queue is called orchid-jobs. The staging queue is orchard-test; its consumer is not in the live incident workflow.",
            "For failed delivery the production worker permits at most three retries after the original attempt. Staging permits one retry for quicker fault injection. User-facing HTTP clients retry only once, and only on a documented transport error.",
            "A worker must preserve the incident identifier across retries; generating a new identifier defeats duplicate detection. Failed events are written to the dead-letter queue for subsequent review.",
        ],
    ),
    (
        "2. On-call response and escalation",
        [
            "Severity P1 is used when the public service cannot process requests. Investigators must acknowledge a P1 within two minutes. If a P1 is not acknowledged within seven minutes after the first alert, automatically escalate to the secondary on-call engineer.",
            "For P2, the acknowledgement target is 15 minutes. The product owner receives a summary later in the day, not the initial escalation. An alert is not resolved solely because the primary engineer acknowledges it.",
            "The incident commander can suppress duplicate notifications but must retain the original alert time in the incident record.",
        ],
    ),
    (
        "3. Model routing and fallback",
        [
            "The local model alias for routine investigations is Raven-3. Cedar-2 is the fallback model; the fallback is invoked only after the primary model returns a transport error or a malformed structured response.",
            "The generation service enforces an input budget of 1800 tokens per call; the output budget is 240 tokens. Unused output budget cannot enlarge the input budget. The offline test stub uses a lower limit of 120 tokens.",
            "The caller records the selected model alias and validation status. An unvalidated answer must not be used to execute a remediation.",
        ],
    ),
    (
        "4. Deployment and rollback",
        [
            "For release promotion, a canary receives ten percent of traffic before wider rollout. The deployment automation rolls back the canary when its HTTP error rate exceeds 2.5 percent for four consecutive minutes.",
            "The warning threshold is 1.0 percent over eight minutes, which raises an alert but does not automatically roll back. For the staging environment, teams may manually reset after any error.",
            "Rollback restores the previous immutable release image; operator notes describe what was restored and why.",
        ],
    ),
    (
        "5. Data retention and deletion",
        [
            "The routine incident evidence store retains investigation artefacts for 21 days. Security audit events are retained for 180 days. Temporary transcription buffers expire after 48 hours.",
            "The retention job runs daily and removes records based on creation time unless an incident is under a documented hold. Retention does not authorize the disclosure of stored data to an external party.",
            "The three stores serve different purposes and their retention limits must not be substituted for one another.",
        ],
    ),
    (
        "6. Approval and access boundaries",
        [
            "A generated investigation is initially a draft. The Quality Reviewer role must approve the investigation before it can be published to the dashboard. The Ops Lead role authorizes deployment changes, not routine report publication.",
            "A Service Reader has access to published investigations only. The incident commander can request a new draft but cannot silently bypass review. The event audit trail records who approved and when.",
            "The system checks the caller role on the server for every approval request; hiding buttons is not considered authorization.",
        ],
    ),
    (
        "7. Document retrieval and traceability",
        [
            "The evidence service attaches a source page identifier to each retrieved passage. The agent may cite supporting material, but the absence of citations should cause the reviewer to flag the answer for verification.",
            "For the staging demo, an index contains only synthetic data. The demo retrieval budget is five passages per question. A passage with an unavailable document reference is discarded before generation.",
            "The retrieval budget is not the model token budget. Changing the number of passages may affect latency and answer coverage.",
        ],
    ),
    (
        "8. Incident triage and status reporting",
        [
            "For an incident whose confidence is below the review threshold, the investigation report status is NEEDS_REVIEW. A successful automated report uses the REVIEWED status only after human approval; a transport error uses FAILED.",
            "Sandbox evaluations are carried out using the local runner and do not call a billed inference API. A report should list which evidence sources it consulted and which ones were unavailable.",
            "The operator must distinguish a timed-out model call from a decision not to answer. Neither is silently converted into a successful diagnosis.",
        ],
    ),
]
pdf = ROOT / "documents" / "orchid-playbook.pdf"
pdf.parent.mkdir(parents=True, exist_ok=True)
c = canvas.Canvas(str(pdf), pagesize=A4, invariant=1)
c.setTitle("Orchid-9 synthetic engineering playbook")
for page, (title, paras) in enumerate(PAGES, 1):
    w, h = A4
    y = h - 65
    c.setFont("Helvetica-Bold", 18)
    c.drawString(48, y, title)
    y -= 35
    c.setFont("Helvetica", 11)
    for para in paras:
        for line in simpleSplit(para, "Helvetica", 11, w - 96):
            c.drawString(48, y, line)
            y -= 16
        y -= 15
    c.setFont("Helvetica", 9)
    c.drawString(48, 35, "Fictional benchmark fixture • no real company or private data")
    c.drawRightString(w - 48, 35, str(page))
    c.showPage()
c.save()
q = [
    (
        "Q01",
        "For failed delivery, how many retries are allowed after the original production attempt?",
        "3 retries",
        [1],
    ),
    (
        "Q02",
        "After how many minutes without acknowledgement does a P1 escalate to the secondary on-call?",
        "7 minutes",
        [2],
    ),
    (
        "Q03",
        "Which model is invoked as fallback if the normal model returns a transport error?",
        "Cedar-2",
        [3],
    ),
    (
        "Q04",
        "What HTTP error-rate threshold triggers automatic canary rollback, and for how long must it be exceeded?",
        "2.5 percent for four consecutive minutes",
        [4],
    ),
    ("Q05", "How long are security audit events retained?", "180 days", [5]),
    (
        "Q06",
        "Which role must approve an investigation before dashboard publication?",
        "Quality Reviewer",
        [6],
    ),
    ("Q07", "What is the staging demo's retrieval budget per question?", "5 passages", [7]),
    (
        "Q08",
        "What status is used when confidence is below the review threshold?",
        "NEEDS_REVIEW",
        [8],
    ),
    ("Q09", "What is the encryption-key rotation interval for the evidence service?", None, []),
    ("Q10", "What is the street address of the Orchid-9 team's office?", None, []),
]
out = [
    {
        "id": i,
        "doc_id": "orchid-playbook.pdf",
        "question": question,
        "reference": reference,
        "evidence_pages": pages,
    }
    for i, question, reference, pages in q
]
(ROOT / "questions.json").write_text(json.dumps(out, indent=2) + "\n")
print(f"Frozen {len(q)} cases, {len(PAGES)} pages")
