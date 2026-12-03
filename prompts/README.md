# Model instructions

The [prompt loader](../dcrai/prompts.py) reads fixed model instructions from these files. Runtime inputs include the message, conversation context, allowed choices, and FAQ candidates. The graph supplies its scope description and controls which events can execute.

| Name | Purpose | Model |
|---|---|---|
| `conversation/interpret_v3_reliability` | Interpret a question, reply, or request for clarification in chat or Help | OpenRouter generation |
| `relevance/tiers` | Check which retrieved FAQs answer the question or cover a related topic | OpenRouter generation |
| `followup/same` | Check whether a DCR determination belongs to the answered FAQ | OpenRouter Decisions |
| `followup/pick` | Choose among the same DCR determinations when the Decisions call is eligible for fallback | OpenRouter generation |
| `forms/interpret` | Interpret a typed form answer | OpenRouter generation |

End each file with one newline and trim trailing spaces. Keep credentials, evaluation cases and applicant data out of these files. Evaluate changes to model inputs and record `prompts.version()` with the results. [Evaluation guide](../evals/README.md)
