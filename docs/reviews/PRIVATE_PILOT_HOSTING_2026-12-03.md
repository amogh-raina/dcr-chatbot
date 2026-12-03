# Private FAQ and Help demo: hosting assessment

Reviewed: 2026-12-03. Status: preliminary fit assessment, not a deployed architecture or cost quote.

The user has no existing host. Only standalone FAQ and Application Help need functional chatbot behavior; login, file attachments and the surrounding application remain simulated. Keep the existing React shell and mapped answers. Do not add real applicant submission, identity verification or file storage for this demo.

The application currently needs process-local session continuity, a single supervised app process and a warm separate retrieval service. A frontend-only deployment does not deliver the chatbot. A stable authenticated retrieval endpoint must be callable by DCR Robots, independently of the browser access gate.

| Option | Fit and remaining checks |
|---|---|
| Small persistent AWS host | Strong initial fit for the existing two-process architecture and user-reported credits. Inspect account/credit eligibility, region, memory needs and monthly resource estimate before selecting or creating resources. TLS, access protection, supervision and updates still need packaging. No assumption that an advertised credit applies to this account/service. |
| Railway | A plausible container-hosting alternative. Its current Free plan allows 0.5 GB RAM per service and apps that sleep while idle; the local Qwen encoder has not been demonstrated to fit that limit. Measure the warmed process and cold starts before claiming a free deployment. Paid capacity or a separately hosted encoder may be necessary. |
| Vercel | The default Flask integration deploys the app as one scaling Vercel Function. That does not establish continuity for this application's in-memory session/recovery state. Shared state or a verified persistent/container topology would be needed. Vercel Services supports multiple components in Beta; investigate its concrete runtime/lifecycle/plan constraints before excluding or choosing it. Moving only the React frontend here adds another origin without solving the current backend needs. |

Provisional direction: package the existing app and retrieval service portably, then favor a small persistent AWS host if the account's usable credits and sizing support it. Railway remains an alternative. No provider is selected, no paid resources were created, and no cloud secrets were requested or copied.

Access findings: after the user reconnected AWS Core, actual `GetCallerIdentity`, `DescribeRegions` and `GetAccountPlanState` calls succeeded. The account has an active Free plan with remaining credits. Account identifiers and billing amounts are intentionally omitted from this repository review. This does not establish permissions to provision resources, service-specific eligibility, host sizing or an approved cost estimate. Vercel's documentation connector also returned results. Public official documentation was used for platform facts, while the named API responses established the limited account facts above.

Sources checked on the review date:

- [Railway plans, resource limits and usage pricing](https://docs.railway.com/pricing/plans).
- [Vercel Flask runtime](https://vercel.com/docs/frameworks/backend/flask).
- [Vercel Services](https://vercel.com/docs/services).
- [AWS Free Tier terms and eligibility overview](https://aws.amazon.com/free/).

Next checkpoint: current behavior fixes accepted; one supported configuration chosen; reproducible app/retrieval artifacts prepared; memory and cold-start measured; account access restored; concrete pilot bill of resources and rollback/start-stop procedure reviewed. Hosted smoke testing must exercise both FAQ and Help through the actual DCR effect.
