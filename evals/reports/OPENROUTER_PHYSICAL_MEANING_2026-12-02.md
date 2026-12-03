# Physical-only meaning: fictional live regression review

The captures show different answer-selection behavior on the same short English development journey. They do not prove that any model consistently understands “ability to work”, answers it correctly, or is ready for production. A mapped answer displayed after an explicit selection is a **selection-assisted outcome**, not an automatic direct answer.

## Evidence and scope

Reviewed only the five named `/tmp/dcr-physical-regression-*-v1.json` captures, [the capability report](OPENROUTER_CAPABILITIES_2026-12-02.md), and API metadata from four explicitly identified fictional Luna interaction traces. No new model calls, unrelated traces, `.env` reads, source/prompt/driver edits, staging or commits were involved.

Each profile attempted FAQ and Help using `work-ability-meaning.v1`, marked synthetic/development. The three typed messages asked what existing medical records should contain, specified concentration/exhaustion rather than lifting/walking, then asked whether “ability to work” means physical ability only. Captures record V3, ten internal candidates, guard off, `OUTCOME_MODE=dcr`, graph `2014118@a24d226a7084`, prompt version `cd9c4c1c9052`, and the same catalogue/index identifiers. Help setup reached the actual documentation-related personal-statement field `Form0:A5`.

## Final typed turn versus later selection

| Captured profile | FAQ final typed response | Help final typed response | Recorded continuation / limitation |
|---|---|---|---|
| OpenAI reference | Explicit related-information offer, including FAQ_15 | FAQ choice, including FAQ_15 | Displayed FAQ_15 selected on both surfaces; both outcomes are selection-assisted |
| GLM 5.3 Flash / Cohere NVFP4, low | Mapped FAQ_15 displayed automatically | FAQ choice, including FAQ_15 | Help displayed FAQ_15 only after selection |
| GPT-OSS 20B / AkashML FP4, low | Further free-text clarification; no final mapped answer | Initial documentation question requested clarification | Help stopped because FAQ_23 context was not established; final meaning question was not exercised there |
| Luna / OpenAI, none, earlier run (`luna-off`) | Mapped FAQ_15 displayed automatically | Mapped FAQ_15 displayed automatically | FAQ middle turn returned interpreter unavailable; later answer does not make the full journey uninterrupted |
| Luna / OpenAI, none, later run (`luna-both-apis`) | Explicit related-information offer, including FAQ_15 | Mapped FAQ_07 displayed automatically | FAQ displayed FAQ_15 after selection; Help did not display the same mapped answer as the earlier run |

“Automatically” describes the observed route, not verified answerability. FAQ_15 is the existing work-assessment answer; its text includes a reading/writing-difficulty example. FAQ_07 lists the Agency's assessment factors. Neither displayed answer is a newly generated yes/no explanation of the physical-only distinction. Whether either fully answers that precise question still requires independent content review. Related-only offers honestly signal a coverage limit; clicking one does not retroactively establish a direct answer to the original question.

The captures' `final_status` can describe the typed response before a later selection. The table follows event order rather than treating that summary field as the final displayed outcome.

## Interpretation and Help anchoring

GLM's final FAQ turn used `search_original`; its final Help rewrite asked about the meaning of work ability in the handicaptillæg context. OpenAI reference and later Luna FAQ rewrites retained the physical-versus-concentration/exhaustion contrast, though some wording still introduced the documentation context. Their final Help rewrites explicitly began from what the medical records describe. That is observable documentation anchoring; the captures alone do not establish that it caused an incorrect result. The later Luna Help run returned FAQ_07, whereas the reference Help run offered choices and the earlier Luna Help run returned FAQ_15.

GPT-OSS repeatedly classified the FAQ follow-ups as clarification replies and asked for further clarification. Its final clarification did not resolve the already explicit physical-only question. Help asked an additional clarification on the initial documentation question and never established the intended FAQ_23 setup. That path is incomplete, not evidence that the final Help meaning question failed or passed.

All 13 explicitly paired Help typed-turn snapshots across the five captures retained the same within-session application marking hash and `Form0:A5`. Two selection events had after-only snapshots retaining that field/hash; they lack a separately captured immediate before snapshot. These observations concern the exercised field and fictional setup, not all application states or verified applicant facts.

## Transport distinction and limitations

The two Luna captures expose identical visible model/provider settings but different registry versions (`f5c5a4d72ab0` and `7e9188c66974`). Authorized per-call metadata provides the narrower distinction: earlier Luna Help used a structured-generation `followup_pick` call; later Luna Help recorded separate `openrouter_decisions` calls using `openai/gpt-6-luna-decisions`. Generation entries in both are labeled `responses` with provider OpenAI. A filename or those visible settings alone would not prove which APIs actually executed, and differences between these single runs cannot be attributed to routing alone.

The [capability probes](OPENROUTER_CAPABILITIES_2026-12-02.md) separately show schema-valid toy responses on the requested provider routes and a valid typed Decisions probe. Their reported reasoning-token counts apply to those probes, not automatically to every conversation capture. They do not validate this complete meaning-resolution task or calibrate answerability thresholds.

There is one journey per profile/surface, one scenario family, English only, and one Help field. There are no repeated matched samples, expert answer labels or a causal isolation of model, API configuration and stochastic variation. Initial context was established in nine of ten attempted journeys; one of those nine had a middle-turn interpreter failure. No captured path showed an unexplained end or a generated personal eligibility verdict, but these limited observations are not a correctness or safety guarantee. Keep the incomplete paths and related offers in any comparison; do not rank models by counting every selected mapped answer as a direct success.
