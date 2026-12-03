# Conversation redesign V3 live integration, 1 December 2026

Status: initial retrieval incompatibility was corrected; subsequent development replay established a live 10-candidate/full-answer path. The findings below retain the failed initial check separately. Broader acceptance remains incomplete. This report records observed behavior only. All messages and form data were fictional development inputs; held-out cases remain untouched.

The V3 app on `127.0.0.1:8082` responded to its safe status endpoint with `CONVERSATION_V3=true`, `CONVERSATION_V2=false`, document guard disabled, 10 internal candidates, DCR outcome mode, and `gpt-6-luna` for the interpretation/answer classifiers. Registry `cb102847b2fb`, prompt version `cd9c4c1c9052`. A fresh FAQ session initialized simulation `2112329`, graph revision `2014118@a24d226a7084`.

This graph digest differs from the earlier baseline digest `2014118@9c273fdf73db`; those runs cannot establish a controlled before/after comparison. A fresh current-graph baseline replay was started separately.

The live graph metadata names `handicap-faq-v2` on both retrieval Robots, with query and continuation parameter names present. Credential values were never requested or recorded. The triage description still includes the old model interpretation and rewriting policy. Therefore removal of overlapping graph instructions is not yet observed live. The host can avoid invoking that policy on V3; this is distinct from a deployed graph-policy cleanup.

The first English FAQ work-capacity query returned `unavailable` in 6.648 seconds. The first Danish Help query returned `faq_unavailable` in 7.808 seconds. Their dependent follow-ups were stopped because the preceding answers had not been established. The batch was interrupted when the running retrieval service was identified as incompatible with V3; its raw capture `/tmp/redesign-v3-dev-20261201.json` intentionally remains `in_progress` and contains two completed inconclusive case observations. These are service-integration failures, not no-coverage or conversation-quality scores.

No candidate-count or full-answer-checking success is established by this run. A ready service and a stable app revision are required before replaying the matched development cases and checking the fresh synthetic sessions' own traces for the 10-candidate contract and model-call counts. No offline behavioral/model substitute was used.

## Current-graph baseline replay

A separate replay against baseline port 8080 used the current graph digest `2014118@a24d226a7084`. Exact fictional FAQ simulation `2112334` recorded registry `73d3b23e2be8`, prompt bundle `cd9c4c1c9052`, V2 enabled and V3 disabled, three candidates, and the same classifier model names. The work-capacity chain again reached FAQ_15 → FAQ_16 → FAQ_17 through offered choices. Its typed requests took 9.54, 14.906 and 13.423 seconds; clicks took about 0.9–1.0 seconds.

That session's own trace recorded three model calls on its first typed question (triage/context classification, V2 conversation interpretation, answer relevance), four on each contextual follow-up (adding query rewriting), and zero calls on explicit FAQ selections. This establishes the baseline overlap that V3 aims to remove.

The Danish Help question again returned `faq_no_match` and omitted field identity. The documentation FAQ replay returned unavailable on all three typed messages; the run overlapped service integration/restarts, so these results do not support a conversation-quality comparison. A5 Help returned related FAQ_23/24/21 and omitted field identity. Raw capture `/tmp/redesign-current-graph-baseline-dev-20261201.json`.

A subsequent ready-service V3 replay was started with safe diagnostics and fresh fictional sessions. Results and exact candidate/model-call evidence remain pending until the run completes.


## Ready-service V3 development replay

Raw capture `/tmp/redesign-v3-ready-dev-20261201.json` uses port 8082 with the same graph and prompt bundle as the current-graph baseline. These purposeful probes are separate from any later candidate-count or guard comparison.

The English work-capacity chain (simulation `2112340`) reached FAQ_15 → FAQ_16 → FAQ_17. The first two turns directly displayed the answer; the third offered several direct-answer candidates and the driver selected the displayed expected FAQ_17. Typed requests took 13.106, 24.502 and 18.869 seconds; the selection took 1.091 seconds. Fewer model calls did not yield lower observed latency in this small sample.

That fictional session's own trace `fc4efd4587cb413e91a362fe322d024f` proves exactly one `conversation_turn_v3` and one `result_relevance_tiers` call on each of the three searched typed turns, no triage/rewrite model call, and zero model calls on its explicit selection. Every checker input contained 10 distinct `{id, question, answer}` records. All 30 supplied answers equal the complete mapped catalogue answers after whitespace normalization. DCR execution records show FAQ_Triage value 1 and the versioned `[faq-candidates-v1:10]` query transport through FAQ_UserQuestion. The trace's search summary strips version fields, so explicit catalogue/index contract versions require the later status diagnostics; successful hydration is indirect evidence that the checked versions matched.

The Danish Help work-capacity question displayed mapped English FAQ_15 with the email field retained (16.399 seconds). The Danish follow-up was rewritten as a standalone question but offered only related FAQ_P09/FAQ_03, omitting expected FAQ_16 (23.748 seconds). The third dependent turn was therefore stopped. On the second turn, the application marking hash remained equal before/after; the older diagnostic implementation did not produce a pre-first-ask hash.

The documentation FAQ journey (simulation `2112343`) directly displayed FAQ_26 for the congenital-records question (13.751 seconds). Its written-explanation correction returned interpreter unavailable (15.358 seconds); its own trace records one failed interpretation call, one attempt and no model output. A subsequent correction about medical-record content offered FAQ_26/23/21; selecting the displayed FAQ_23 reached its mapped answer (27.140 + 1.102 seconds). Sequence completion therefore does not mean all intended answers were reached.

On the verified fictional personal-statement field `Form0:A5`, V3 answered the written-explanation question directly with FAQ_P05 (24.745 seconds), improving on the earlier baseline's related-only options. A Danish correction asking what medical records should describe directly displayed FAQ_23 (17.896 seconds). The current field remained A5 on both responses and the second turn's marking hash was equal before/after. Fresh first-turn marking evidence was not available from that older diagnostic endpoint; a separate latest-endpoint replay was started to verify it. These two observed answers are a positive example, not a general claim about documentation coverage or Danish accuracy.

Some later development probes ran concurrently with other integration checks against the same retrieval service. Its encoder serializes searches, and live effect calls can time out under load. Latencies and temporary retrieval failures from overlapping runs cannot establish an isolated throughput comparison or be scored as semantic failures. A controlled sequential replay is required for a latency decision.

## Fresh DCR state and contract evidence on documentation Help

The exact A5 case was replayed separately on the latest isolated V3 instance at port 8085: simulation `2112348`, interaction `62020cc312b344cbb3e660961b0e6c1a`, same graph/configuration/prompt versions. Raw capture `/tmp/redesign-v3-fresh-state-dev-20261201.json`. No additional ambiguity or recency probes were run afterward.

Both requests retained field A5 and the fresh DCR application-marking hash `b87652f0fc155bc4` before and after Help. English written-explanation question directly displayed FAQ_P05 (21.069 seconds); Danish correction directly displayed FAQ_23 (23.215 seconds). These hashes verify the application marking in these exercised paths, not all production-state guarantees.

The observed interpretation contract was `conversation.v3`: first `new_question`, `in_scope`, `search_original`, current-message reference, English; then `correction`, `in_scope`, `search_original`, current-message reference, Danish. Both live search results used `faq-candidates-v1`, catalogue `sha256:60a2952f9bfdde939230d6692d215c77cad84edd55fa704a308a512e038176ed` and index `sha256:b294bcc521d64ddc34f3ae927e8665ea4ed3873228c2671c85df8d272be54dbf`, with ten candidate IDs. FAQ_P05 was sixth in the first result, directly demonstrating why the wider candidate pool mattered for this example.

The session's own trace shows one `conversation_turn_v3`, one `result_relevance_tiers` with ten full answer records, and an additional `same_0+same_1+same_2+same_3` Help context check on each typed turn. Thus Help used three model calls here; the successful FAQ chain used two. The one-interpretation-call requirement is observed, but Help still has additional model work beyond interpretation and answerability.
