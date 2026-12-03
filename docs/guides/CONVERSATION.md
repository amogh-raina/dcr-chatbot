# Conversation and recovery

The supported release uses one conversation interpreter for FAQ and Application Help, with reliability handling always selected by [release configuration](../../config/release.json). Start with [the setup guide](../../README.md); V1/V2/V3 environment switches and older comparison commands are retired. The current model routes are documented in [OpenRouter setup](OPENROUTER.md).

DCR controls enabled events, pending state, answers and navigation. The interpreter proposes a grounded question or asks for clarification; it cannot write application facts or enable a disabled process action. English is the starting language, and surrounding text follows supported English/Danish input. FAQ answers and citations remain mapped source content. Help preserves the application marking.

## Behaviour

Each FAQ/Help message or choice continuation has a 45-second application budget, including its session-lock wait. Network work ends one second earlier to allow cancellation and a response. Existing shorter stage caps still apply. Public model metadata, model requests, retries, Decisions fallback, DCR reads and writes share the remaining budget. Browser calls allow five further seconds for response delivery; a lost response pauses the interface for a status check.

Structured model stages permit at most two attempts. Only decoding or schema/semantic-contract failures can retry, and only with at least five seconds remaining. Refusal, authentication/configuration failure, reasoning-policy failure, HTTP/transport failure or a deadline never automatically retries. A Decisions-to-generation fallback consumes the same stage allowance. Validating output never guesses or repairs a policy answer. Rejected attempts retain available numeric usage/cost and safe model/route/error-stage metadata, without new response-body or reasoning-text logging.

Conversation changes are made in a private draft and published by the request thread only while its deadline remains valid. Unavailable results preserve the previous usable conversation context. The interpreter distinguishes subject-only corrections from complete replacement questions. Only a validated complete current-message question can clear an obsolete clarification; partial corrections retain unresolved aspects. Explicit questions take precedence over an unrelated Help field topic. Mapped answers remain unchanged, including related-only labels.

## Request and recovery contracts

`/chat`, `/application/ask`, `/application/confirm` and `/application/determination` requests require `X-Conversation-Request-ID`, in addition to `X-Session-ID`. The browser and live runner generate one operation ID per user action. Native network replays retain that ID. The server serializes per session and caches the latest 32 responses with payload hashes. The same ID/body returns a copy of the original result without repeating model or DCR work; a changed payload is rejected. This is a bounded, process-local replay window, not durable idempotency across restarts or arbitrary old IDs.

Failure replies add `reliability`, `turn_timeout_seconds`, `failure` (safe code/stage), `retryable` and `recovery_required`. A safe model failure may let the user ask again. An uncertain DCR write blocks further actions while retaining visible chat/form progress. It is never automatically repeated.

`POST /api/conversation/recover` performs only DCR GETs. It does not execute events, run Robots, submit a form or recreate a simulation. An unchanged marking cannot prove that a timed-out POST failed. Recovery requires positive execution evidence where a write was uncertain, enabled triage, and unchanged application marking for Help. It checks the accepted FAQ marking before restoring a lost accepted response. Missing or ambiguous evidence keeps the session paused and permits an explicit restart. Recovery can refresh the current form ticket without discarding entered answers.

## Verification and provenance

`/api/conversation/status` exposes effective nonsecret configuration plus `runtime_source_sha256`, `runtime_started_at_utc`, loaded registry/prompt versions, and `runtime_source_matches_disk`. `python app.py` loads `.env` normally, but already-exported shell variables take precedence; editing `.env` does not update an existing process. Source changes also require a new process. A startup fingerprint proves which Python source was loaded, while the frontend build is served from disk separately.

Offline transport tests use controlled loopback servers for stalled headers, trickled bodies, cancellation, response limits, bounded admission and DNS work. Runtime tests cover rollback, recovery proof and duplicate operations. Run browser fault checks after building with `npm run test:reliability` in `demo-ui`; `DCR_RELIABILITY_STATIC_DIR` can point to a temporary build. These mock UI checks are separate from live app/DCR/retrieval evaluation.

OS DNS work cannot be forcibly canceled, so resolver threads and queued work are bounded. Canceling local HTTP also cannot guarantee that an external provider stops processing or billing. DCR state remains authoritative; uncertain remote outcomes must stay paused until verified.
