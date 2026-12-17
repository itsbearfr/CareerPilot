# Intelligence implementation and measured limits

Historical embedding benchmark. Later Groq public-research integration is described in the README; its requests are not part of the token/cost counts below.

CareerPilot now runs genuine local embeddings. It does **not** claim that deterministic rules
or synthetic provider responses are LLM inference, nor that embeddings improved ranking.

## Implemented models and tasks

- Local model: [sentence-transformers/all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2),
  Apache-2.0 model card, pinned revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`.
  Quantized AVX2 ONNX graph; five retained assets total 23,524,340 bytes. No remote Python code.
  Graph SHA-256: `b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21`.
- CPU ONNX Runtime, 384 dimensions, attention-mask mean pooling, L2 normalization,
  256-token truncation, batches of 16. Cache keys hash text; inference has no network surface.
- Structured extraction covers skills, education, experience, dates, duration, location,
  arrangement, compensation and constraints. Every extracted value needs an exact source quote.
  Machine extraction never marks a requirement as human-reviewed.
- Writing uses a model-selected plan of approved fact IDs and a permitted template. Rendering
  emits the approved factual sentences; it cannot freely invent candidate-specific prose.
  The disabled-provider fallback is explicitly labeled deterministic.
- Existing OpenAI adapter and optional loopback-compatible provider implement the same schema
  interface. PostgreSQL stores model/prompt version, hashed input identity, reservations,
  usage, latency and cache output. Unknown-cost calls remain held; no automatic retry.
- Default blend weight is **zero**, because the measured 20% blend was worse. Semantic scores
  are advisory. Neither similarity nor a generated answer proves eligibility or grants consent.

## Actual evaluation

Run `python scripts/evaluate_intelligence.py`. Machine-readable results:
[`intelligence_evaluation.json`](intelligence_evaluation.json). Dataset:
[`evaluation/intelligence_cases.json`](../evaluation/intelligence_cases.json).

Two development queries and six held-out queries (30 query/job pairs), author-written and
author-labeled, cover ML, backend, AI agents, data, full-stack and evaluation engineering.
This is a compact engineering benchmark, not an independent or statistically powered study.
Held-out labels were not changed to obtain an improvement. Hard eligibility labels are supplied
filters for the ranking comparison; ranking accuracy is not eligibility accuracy.

| Ranker | Mean NDCG@3 | Precision@2 |
| --- | ---: | ---: |
| Keyword-overlap comparator | 0.8935 | 0.8333 |
| Actual local embeddings | 0.8935 | 0.8333 |
| 80% keyword / 20% semantic blend | 0.8395 | 0.6667 |

The keyword comparator is intentionally small; it is **not** the entire production 30/25/20/15/10
rubric. Separately, the existing deterministic eligibility engine scored **20/20** on its retained
synthetic policy regression cases. That result tests policy implementation, not real employer
eligibility generalization. No classifier accuracy is attributed to supplied ranking labels.

The final deterministic extraction fallback measured **0.90 precision / 0.8182 recall** on two
small annotated descriptions. This sample is too small for a broad quality claim. Source-grounding
validation prevents unsupported quotes but cannot guarantee that a grounded quote was interpreted
correctly. Numeric and complex eligibility constraints still require review.

Measured on this machine: model initialization **443.81 ms**; mean held-out query evaluation
**8.19 ms** after initialization. This includes comparator work and benefits from the local cache;
it is not a server throughput benchmark. See the JSON for per-query values. A rerun will vary.

Actual remote model tokens: **0**. Actual paid API cost: **$0**. Local CPU/energy cost was not
metered. Unsupported factual-claim rate for an actual generative LLM is **not measured**; unit
tests verify exact approved-fact composition and rejection of invented IDs. These are safety
tests, not genuine model-quality measurements.

## Next genuine LLM experiment

Use the same held-out set with a separately authorized provider/model. Record exact version,
prompt, request/response hashes, input/output usage, rejected output rate, quote-grounding
precision/recall, unsupported claims, p50/p95 latency and cost per usable answer. Include refusal,
missing-information and prompt-injection examples. Evaluate model-selected fact relevance
against human labels; do not reward fluent but unsupported text.

Cost is configured from reviewed provider rates: input tokens × input price + output tokens ×
output price, with a conservative byte-based input reservation and 1,500-token output cap before
dispatch. No market price is assumed here. A credential, model choice, explicit spending ceiling
and separate private-data permission are required before remote candidate-writing evaluation.
Alternatively supply a suitable local generative service; none was silently installed.

## Trade-offs

The small local model is private, cheap to run and useful for paraphrase-level similarity, but
has limited context and does not replace technical qualification checks. No pgvector service
is needed for the present catalogue: bounded batched comparisons and a process cache are enough.
Add persistent vectors/vector indexes only when measured catalogue scale or query latency
justifies them. Long descriptions are currently truncated and sparse descriptions are labeled.

Typed-chat consent is separate from public research consent and defaults off. Typed private
information is shared if the user explicitly enables that mode. Stored private documents and
operational records are never included by that consent. This capability is not a new AI-quality
benchmark; historical embedding measurements remain unchanged.
