# Oracle-page diagnostic control (predeclared post-pilot; not an independent benchmark)

After the version replication, run 8 answerable cases from the frozen fixture,
using the exact registered document filename and the annotated gold page for
each. Fetch pages using the current PageIndex SDK's real get_page_content tool
under the one-document ID scope. Pass only returned page texts to the original
pgvector baseline's grounded question prompt, using the same local Qwen 3B model
and temperature 0 / 160-token cap. Run one generation call per question, no
pilot-layer retries. Keep every failure; stop within 180 seconds total.
Record actual tool arguments, content, page numbers, response, and timing.

This is deliberately oracle evidence: a positive control for document access and
answer generation with known relevant content, NOT autonomous retrieval and NOT
a fair alternative system. Exclude the two unanswerable cases (no gold page).
Use the original strict factual grading. Contrast with the same model's
pipeline failures; no inference that the model will reliably locate evidence in
real documents. A success demonstrates the model can synthesize these particular
answers after the tool returns the relevant page. A failed control locates a
remaining gate, not necessarily a PageIndex bug.
