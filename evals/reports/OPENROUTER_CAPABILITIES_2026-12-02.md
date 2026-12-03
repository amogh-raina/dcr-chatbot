# OpenRouter migration: live capability probes

These are fictional transport/schema probes, separate from conversation quality or the complete dataset regression. The user requested GLM 5.3 Flash through Cohere NVFP4, GPT-OSS 20B through AkashML FP4, and Luna through OpenAI. Normal private startup loaded the key in memory; `.env` was not inspected or printed.

Public model metadata initially marked GLM and GPT-OSS reasoning mandatory. With the initial strict-off policy, the adapter blocked both before paid generation. The user subsequently authorized low effort specifically for those two tests. Reasoning remains disabled by default; no automatic none-to-low fallback exists.

| Requested model | Provider restriction | Authorized effort | Actual provider | Structured probe | Reported reasoning tokens |
|---|---|---|---|---|---:|
| z-ai/glm-5.3-flash | cohere/nvfp4 | low | Cohere | Valid JSON matching schema | 25 |
| openai/gpt-oss-20b | akashml/fp4 | low | AkashML | Valid JSON matching schema | 45 |
| openai/gpt-6-luna | openai | none | OpenAI | Valid JSON matching schema | 0 |

Each authorized probe made exactly one generation request, with `require_parameters=true`, one allowed provider route and provider fallbacks disabled. The test asks a tiny fictional classification question; it does not establish that a model is suitable for every nested V3 schema or chatbot task. Recorded latencies were 1.713, 1.671 and 1.392 seconds respectively. One short request is not a performance ranking.

The separate typed Decisions probe used `openai/gpt-6-luna-decisions` restricted to OpenAI. It returned valid `noul` and `choice` answers through `/api/alpha/decisions`, normalized to the existing application contract without generating probabilities from chat text. The reported actual model was `openai/gpt-6-luna-decisions-20261006`; reported usage was 279 input tokens and zero output tokens. Existing probability thresholds have not thereby been calibrated for a new provider/model.

Raw synthetic captures are `/tmp/dcr-openrouter-capabilities-off.json` and `/tmp/dcr-openrouter-capabilities-authorized-low.json`. The first preserves strict-policy exclusions; the second records the user-authorized low-effort tests. The reusable runner is `evals/openrouter_capabilities_live.py`; it requires a key already provided by the normal private launcher and never reads dotenv itself. No reasoning text or details are retained.

Implementation uses an explicit provider setting, role-level model/provider/effort overrides, local schema validation, metadata preflight, safe diagnostics and available usage/cost fields. OpenAI remains available for rollback. Model-to-task assignments remain undecided. The live Luna test profile uses Luna generation with reasoning off and the distinct Luna Decisions model; its complete staged dataset run is reported separately.

Official references: [model metadata](https://openrouter.ai/api/v1/models), [structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs), [provider routing](https://openrouter.ai/docs/guides/routing/provider-selection), [reasoning controls](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens), and [Decisions](https://openrouter.ai/docs/guides/features/decisions).
