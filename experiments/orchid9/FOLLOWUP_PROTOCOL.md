# Predeclared follow-up, frozen before collection (22 Dec 2026)

A version-sensitivity replication of the ten-question Orchid-9 synthetic pilot.
The comparison retains exactly the same document, query order, generation model
local Ollama qwen2.5:3b-instruct, embedding model nomic-embed-text, scoring
rules, 4-turn/160-token PageIndex budget, 160-token baseline cap, and
wall-clock budget. Rebuild both indexes in a dedicated local-only scratch
database and storage directory. Only upgrade PageIndex to 0.8.13 and its
mandatory LiteLLM to 1.109.0 (lock complete dependency freeze). Do not use the
Studio GPU while another model is resident. This is a package-stack replication,
not an isolated causal ablation attributing all differences to one package.

Record the exact SDK version and actual tool calls, output text, errors and
latency. Keep all 10 scheduled cases/system. The pilot guard and adapter run
without API keys; no paid services. Raw tool returns, truncated JSON envelopes,
time-outs and ambiguous "None" are not correct under the original strict rubric.
Do not promote this as a scientific comparison, or explain a difference by
model capability without evidence. If version-specific API breaks prevent
execution, preserve those results, diagnose, and explicitly label any subsequent
changed configuration as a separate experiment.
