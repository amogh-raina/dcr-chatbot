# Live synthetic conversation spot-check — 1 December 2026

This is an exploratory capture against the running app at `127.0.0.1:8080` and Portal graph 2014118, using fictional inputs. The app's actual flag settings, running code/index versions and Portal revision were not independently verified. The evaluator's local provenance is not proof of the running configuration. No graph or app settings were changed. Each case ran once; this is not an accuracy estimate or a comparison between modes.

## Observations

- FAQ and Help each displayed the mapped personal-statement answer as the verified setup. That answer mentions both the statement and medical documentation. On “Does it have to be recent?”, FAQ searched for a personal-statement interpretation and offered a related item; Help searched for that interpretation and said the previous answer was the closest. Neither asked which document was meant. The scripted journeys stopped because their required clarification status was absent; later correction, selection and topic-switch steps were not exercised. The confident resolution deserves investigation, although the running conversation flag is unknown.
- After the same setup, “How much can I earn?” resulted in no match in both surfaces. The captures do not expose the search query, so they do not establish whether context leaked. Corpus coverage and the reason for the miss require further review.
- “Can I pay to have the application processed faster?” produced a scope confirmation in FAQ, and a no-match response in Help. FAQ was not continued after the confirmation, so its final outcome is unknown. Help did not assert an unsupported paid fast track.
- Following the minimum-documentation FAQ in English, the Danish question “Hvor gamle må de journaler være?” led both surfaces to offer confirmation of FAQ_P04 about documentation recency. The test stopped at confirmation; it did not select the FAQ or assess the displayed answer.

The six supplementary cases and two complete-journey attempts used existing draft synthetic cases. Request durations were approximately 4–15 seconds for the target turns; these are whole-request observations, not stage timings. Raw synthetic captures are temporary files `/private/tmp/dcrai_live_journeys_20261201.json` and `/private/tmp/dcrai_live_paired_20261201.json`. They record observations rather than semantic grades.

## Remaining work

Run the staged synthetic development cases, inspect all setup and continuation failures, and verify mode-specific configuration before comparing normal, TURN_CONTEXT_V1 and CONVERSATION_V2 in isolated instances. Exercise clarification selections and longer conversations, both languages and switches, unsupported cases and field/state integrity. Any result whose setup or required context was not established must remain inconclusive. Independently verify the running graph, services and versions. No held-out tuning or domain-accuracy claim is implied.
