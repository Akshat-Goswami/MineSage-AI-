# MineSage AI Project Status

Updated: 2026-11-30 — Railway deployment preparation and live acceptance

## Master scrutiny implementation — recovery checkpoint

**Work started from the user's master implementation prompt.** The existing Compose stack was healthy at inspection. The root `.env` contains Gemini settings and a non-empty API key assignment (the value was not displayed); the running API container was stale and had not loaded that key. Recreating only the API service, without removing volumes, loaded the configured variable and automatically applied the already-reviewed Alembic `0009_multi_agent_scrutiny` migration. PostgreSQL now reports `0009_multi_agent_scrutiny (head)`. The migration chain is linear from `0008_assistant_conversations`; its run/candidate/finding columns and constraints match the corresponding three SQLAlchemy models. Existing accounts/projects/documents/conversations were preserved.

The API was recreated without removing volumes and reports `0009_multi_agent_scrutiny (head)`. A real Gemini smoke request and a models-list request returned HTTP 400. Additional non-printing diagnostics found the configured value does not match the expected Google AI Studio API-key shape/length; the value itself and response body were not printed. `LLM_BASE_URL` matches the documented Gemini endpoint and `LLM_MODEL` is `gemini-3.8-flash`. Live Gemini acceptance is **blocked on correcting the local key**. The current value should be replaced only after obtaining a valid key privately; use `scripts/set-gemini-key.ps1` so input remains hidden. No key was overwritten or displayed.

### Implementation checkpoint (same work session)

- Added project-scoped endpoints to start/list/read scrutiny runs; they enforce existing project authorization and verify every selected processed version belongs to that project. Runs are rate-limited and failed runs persist safe error codes.
- Added four structured Gemini/OpenAI-compatible roles: document analysis, shared regulatory research, per-candidate compliance scrutiny, and cross-candidate technical evaluation. The orchestrator validates output schemas, prevents cross-candidate citation references, requires evidence IDs, reconciles omitted applicable requirements to `insufficient_information`, and treats mandatory non-compliance/partial/insufficient findings as a hard recommendation gate.
- Results persist to migration 0009 tables and include extracted facts, missing sections, inconsistencies, findings, candidate scores, evidence excerpts and a gated ranking. Analysis receives both chunk text and structured extracted table data when available. The project UI supports document selection, submission type, run history, findings, recommendation and evidence. Assistant follow-up context now includes the latest completed project scrutiny results.
- Live regulatory corpus count is **0 documents, 0 versions, 0 provisions**. The regulatory agent therefore has no current official or reviewed material to retrieve; no legal applicability or compliance result has been accepted.
- Added four clearly labeled fictional PDF fixtures (Plans A/B/C and a closure plan) with a reproducible generator at `backend/scripts/generate_scrutiny_fixtures.py`. They have not been uploaded into the persistent application database.
- A mocked two-candidate orchestration regression proves a candidate scoring 100 cannot outrank a lower-scoring candidate when it fails the synthetic mandatory condition. This is a test of gate logic, not actual LLM acceptance or a real legal conclusion.
- Checks run after these changes: backend **51 passed** (Python 3.12 in the API container; SQLite test fixtures), frontend **12 passed**, typecheck, lint and production build passed. API readiness is `ready`, OpenAPI exposes the scrutiny endpoints, and PostgreSQL remains at migration head 0009. The root host Python lacks backend test dependencies, so tests were run in the existing API image. The frontend lint command reports the existing Next.js 15 `next lint` deprecation notice.
- Still open: fix the invalid local Gemini key and run actual agent calls; upload/process the four fixtures and complete real model-based positive/negative and closure scrutiny; seed/review an authoritative regulatory corpus before legal applicability claims; test PostgreSQL-specific scrutiny behavior and full browser workflow; improve agent progress reporting/background execution for long runs; validate evidence entailment beyond ID membership. Railway deployment remains unstarted.

## Railway Free deployment preparation

**Configuration prepared; deployment and live LLM acceptance have not run.**

- Added backend Railway Docker startup that applies Alembic migrations before binding to Railway's injected `PORT`, plus `/health/ready` configuration. The frontend uses Next standalone output and the API URL is supplied at image build time.
- Prepared a three-service Free-plan design: Next.js, FastAPI and PostgreSQL, with private S3-compatible Bucket storage for uploaded files. The Railway API profile uses existing inline document-processing task execution and startup recovery; the existing local Compose path remains Redis/Celery. This preserves the processing code path but offers lower reliability/throughput than a dedicated broker/worker and should run as one API replica.
- Added psycopg URL normalization for Railway's standard Postgres connection URL formats, S3 storage adapter/configuration, and regression coverage for storage and inline processing.
- Added `docs/RAILWAY_DEPLOYMENT.md` with exact service root directories, Docker settings, variable references, domain/CORS/cookie setup, storage, migration, and local smoke commands. README now points to the deployment and secure local Gemini setup instructions.
- Added `scripts/set-gemini-key.ps1`; it prompts for hidden key input and writes the backend `.env` without printing the key. No key is configured in this workspace, so no live Gemini request or answer/citation check has run.
- No Railway deployment is claimed: this folder has no `.git` metadata/remote, and Railway CLI/account authentication is unavailable. The repository source must be connected in Railway, then service domains, Bucket and secret variables must be configured. Railway Free is not always-on and $1/month resource credits may be exhausted; check the current plan and usage before deployment. No paid resources were activated.
- Existing local Postgres/document volumes were retained; no reset was performed. Current provider-backed project assistant acceptance remains pending a user-created API key and a real live query.
- Checks executed for this preparation: backend **46 passed** (Python 3.11, SQLite fixtures); frontend **12 passed**; `npm run typecheck`, `npm run lint`, `npm run build`, `docker compose config --quiet`, Railway TOML parsing, and a production frontend Docker `runner` image build all passed. Rebuilt/restarted the existing Compose API/worker/web; PostgreSQL/Redis/API were healthy, API readiness returned `ready`, Redis returned `PONG`, frontend returned HTTP 200, and Alembic remained at `0008_assistant_conversations (head)`. Also launched the backend image through its Railway default entry point against the existing Compose PostgreSQL database; Alembic startup completed and `/health/ready` returned ready. Launched the standalone frontend image and received HTTP 200. No schema reset or volume deletion was performed. This verifies local Docker behavior, not Railway cloud behavior or live Gemini behavior.

## Phase 3B.1 live LLM and RAG acceptance

**Document processing and PostgreSQL retrieval were exercised against the running application. Live LLM answer quality remains unverified because no provider credentials are configured.**

- Runtime configuration inspected without printing secrets: `LLM_PROVIDER=none`, no LLM model/key configured, `EMBEDDING_PROVIDER=local_hash`, and no external embedding key. Therefore, no real LLM request was made. A live assistant message returned the expected safe `503 llm_not_configured` response. No hallucination-resistance or model citation-entailment claim is made.
- Uploaded the repository's `MineSage_Synthetic_Limestone_Mining_Plan.pdf` (16 pages, explicitly fictional) twice using the authenticated document-upload API consumed by the frontend, into two separate real PostgreSQL projects. Both uploads were accepted and background processing reached `completed`; each copy produced 16 extracted pages, **43 chunks and 43 local feature-hash embeddings**. No database volume was reset. The generated acceptance account was disabled and its refresh tokens revoked; the two test projects/documents and the audit/conversation records remain in the development database for inspection.
- Verified extracted page text includes the plan's 0.50 MTPA proposed capacity, 42.00 ha area, 17.1 Mt conceptual recoverable quantity, and the water figures. PostgreSQL retrieval was run for mining method (pp. 3, 6), production capacity (pp. 3, 7), area (p. 1), geological resources (p. 5), equipment (p. 7), drilling/blasting (pp. 3, 6), environmental controls (p. 10), water (p. 9), and safety (p. 12). **9/9** searches included the expected source page. The excerpts were checked against the uploaded PDF. This validates retrieval provenance, not LLM-generated citations or claim entailment.
- Created and reloaded an owner-private conversation through the running API. A Project A search constrained to Project B's document ID returned zero matches. This is a live project-scope check; authorization unit tests also cover foreign conversations. Page refresh in the browser was not exercised.
- Test-account cleanup: the acceptance account was disabled and its refresh tokens revoked after the run. During an earlier registration probe, the generated access-token response was inadvertently printed by the test command; that account has also been disabled and its refresh tokens revoked. Authentication rejects tokens for both inactive accounts. No LLM/embedding API key was configured or exposed. The project/document test records are retained for review.
- The live table extraction exposed a calculation gap: the prior water arithmetic parser handled prose but not the PDF's tabular `Total | 85 | Illustrative demand` and `Total available | 105 | Illustrative source estimate` rows. Added a table-aware parser that requires the corresponding KLD headers. Against the actual retrieved page 9 evidence, it computes **85 KLD demand**, **105 KLD supply**, and **20 KLD difference**, cites page 9, and cautions that the difference does not establish seasonal reliability or sufficiency.
- A security review found the Gemini chat adapter also placed its API key in the request URL despite sending a header. It now sends the key only in `x-goog-api-key`; a regression test asserts the URL contains no key/query parameter.
- A natural-language reserve query initially returned no chunks because full-text search required every query word. Added an English-stemmed fallback that requires at least two meaningful query terms. The live PostgreSQL reserve query now retrieves page 5. Project/document filters remain applied to both lexical and vector candidates.
- Regression checks after these changes: backend **42 passed** on the workspace Python 3.11 virtualenv (SQLite test fixtures); frontend **12 passed** across 7 files; typecheck, lint and production build passed. An initial typecheck ran concurrently with `next build` and failed because Next.js was regenerating `.next/types`; rerunning after the build completed passed. `docker compose config --quiet` passed. PostgreSQL remains at Alembic head `0008_assistant_conversations`; API readiness, Redis ping and frontend HTTP 200 passed after rebuilding API without removing volumes.
- Still required for full acceptance: configure a real provider and model, then ask the actual assistant about the listed plan topics and deliberately absent approvals/details; inspect each model citation and claim against its page. Invalid-key, timeout and rate-limit behavior have mock-based regression coverage but were not sent to a live provider. The real browser upload/chat journey and UI page-refresh behavior remain untested.

## Phase 3B functional assistant and RAG

**Implemented; core Docker/PostgreSQL runtime verified; live LLM acceptance remains pending.**

- Implemented a provider-neutral Gemini and OpenAI-compatible chat adapter with bounded timeouts/retries, structured claim output, safe provider errors, backend-only credentials, no tools, and prompt-injection guidance. Embeddings also support Gemini/OpenAI-compatible APIs at the schema's fixed 384 dimensions. Provider calls in automated tests use mocked HTTP; no real provider request was made because `LLM_PROVIDER`/`LLM_API_KEY` are not configured in this environment.
- Added Alembic `0008_assistant_conversations`, SQLAlchemy conversation/message models, tenant-consistent project and owner foreign keys, message role constraint, citations JSON, and scoped CRUD/message APIs. Authorization is rechecked for every conversation operation; conversations are visible only to their owner. Sensitive operations are audited without prompt bodies or credentials.
- Added shared project retrieval for search and chat. PostgreSQL uses organization/project/document/version-scoped lexical ranking plus pgvector cosine ranking and reciprocal-rank fusion, filtered to the exact embedding model and dimension. Regulatory passages are included only for regulatory questions and only when approved and marked `admin_reviewed` or `source_verified`; status remains explicit and non-authoritative. Local feature-hash vectors remain a non-semantic fallback.
- Added project assistant UI with persistent conversation management, loading/error/abstention states, backend citations, extracted cited-page links, provider configuration error messaging, and preliminary/human-review labeling. Water demand/supply reconciliation uses backend arithmetic only when both values and matching units are found in retrieved project passages.
- Known limitations: changing embedding providers/models does not re-embed immutable existing versions; upload a new version after configuring semantic embeddings. Provider citations are checked against retrieved evidence IDs, but the model's claim-to-passage entailment is not independently proven. OCR/source accuracy and actual Gemini/OpenAI billing, latency and rate limits have not been validated. No LLM call is claimed.
- Backend tests: **39 passed** using the workspace Python 3.11 virtualenv and SQLite endpoint fixtures. These do not substitute for PostgreSQL tests.
- Frontend tests: **12 passed** across 7 files. `npm run typecheck` passed, `npm run lint` passed (Next 15 deprecation notice), and `npm run build` passed.
- Docker/PostgreSQL: **executed against the existing Compose development database without deleting volumes**. `docker compose up --build -d` rebuilt API, worker and frontend; PostgreSQL and Redis remained healthy. API health returned `{"status":"ready","database":"ok"}`, Redis ping succeeded, frontend returned HTTP 200, `alembic current` reported `0008_assistant_conversations (head)`, and both assistant tables were present in PostgreSQL. This verifies migration and service connectivity, not a live LLM request or full browser journey.
- Readiness: core Phase 3B application, migration and Compose startup are verified. The provider-backed acceptance flow (upload the synthetic limestone plan, ask production/water questions, verify cited passages and arithmetic) remains **not run**, because no real LLM provider credentials are configured. Configure a provider using README instructions and complete that user journey before treating the external-provider behavior as fully accepted.

## Phase 3A authorization and security hardening

**Implemented and verified 2026-11-29.** No chatbot/LLM features were added.

- Authorization policy is centralized in `backend/app/core/authorization.py`. `admin` means organization administrator and is scoped to that account's organization. `technical_reviewer` can review projects in their organization. Owners can manage their own project; regular organization users see only projects they own or belong to; project members have read-only `viewer` access and `editor`/`reviewer` write access. Platform-wide access is a separate `platform_administrators` grant, provisioned only by the trusted operator command and audited.
- Project queries, dashboard totals, project details and document endpoints now enforce that policy. Document IDs are resolved within the permitted organization and their parent project permission is checked. Version routes require the version to belong to the authorized document; search queries constrain organization/project/document/version, so embeddings and chunks are not exposed by foreign identifiers.
- Migration `0007_authorization_boundaries` adds explicit platform grants and same-organization composite foreign keys for project owners and project memberships. It checks historical data first and aborts with a clear error on cross-organization owner/member rows; it does not delete or rewrite those rows. Existing database preflight found 0 invalid owners and 0 invalid memberships. The migration was applied to the existing Compose PostgreSQL volume without deleting data.
- Regulatory source management is now platform-admin-only because the source corpus is global. Manual approval is represented as `admin_reviewed`; search returns `authoritative: false`. Existing legacy `verified` rows are retained but relabeled. `source_verified` is reserved for a future evidence-backed verification process; no code currently grants that state.
- Operator command: `docker compose exec api python -m scripts.set_platform_admin <email> grant --operator <ticket-or-operator>`; use `revoke` to remove. Organization role changes remain via `scripts.set_user_role` and do not grant cross-organization access.
- Tests: backend suite **24 passed** on host with SQLite endpoint fixtures and FK enforcement enabled. This includes organization admin/platform admin boundary, project member role access, cross-tenant membership constraint, document/version/search isolation and regulatory status labeling. SQLite tests are not claimed as PostgreSQL behavioral coverage.
- PostgreSQL/Compose verification: **executed**. `docker compose up --build -d` rebuilt and restarted API, worker and frontend while retaining existing `postgres_data`; API applied migration and `alembic current` returned `0007_authorization_boundaries (head)`. DB owner/member preflight was `0|0`; API `/health/ready` returned `{"status":"ready","database":"ok"}`; frontend returned HTTP 200; db, Redis and API report healthy and web/worker are running. Live API smoke flows registered randomly named users, created/retrieved a project, and confirmed an organization admin received 404 for another organization’s project. Offline Alembic SQL generation to head passed after accommodating the migration preflight for offline mode. Credential/token values were suppressed. No database or volume reset was performed.
- Remaining limitation: the deployment has no project membership management endpoint, so membership grants are currently provisioned through trusted database/operator workflows. There is no separate route-level concept for organization-level regulatory corpora because the current regulatory knowledge base is global. End-to-end UI and user journey behavior was not comprehensively exercised; the Compose check was service/migration/API readiness smoke verification plus host endpoint tests.

## Phase 0

**Complete.** Repository architecture and implementation sequence are in [ARCHITECTURE.md](ARCHITECTURE.md).

## Phase 1 implementation and gate

**Implementation and local checks are verified; Docker/PostgreSQL runtime verification remains open.** The implementation has been audited and several defects fixed. Docker Compose configuration is valid, but `docker compose up --build -d` cannot connect to Docker Desktop's Linux engine (`npipe:////./pipe/dockerDesktopLinuxEngine`). No local PostgreSQL server/client installation was found. No containers were started, no PostgreSQL migration was applied to a live database, and no browser-to-API-to-PostgreSQL flow was claimed.

### Security and defects addressed

- Reject short and known placeholder JWT signing keys at application configuration load. `.env.example` remains a placeholder; a real random key is required.
- Access JWTs are checked for signature, expiry, type, UUID subject, active account, and current database user. Frontend keeps access tokens in memory, with refresh token in an HttpOnly, SameSite=Lax cookie and Secure controlled by `COOKIE_SECURE`.
- Refresh token rows store hashes only. Rotation is locked per token in PostgreSQL; old-token replay is rejected, all still-active refresh tokens for that account are revoked, and a minimal reuse event is audited. Logout revokes refresh state; already-issued access JWTs remain valid until their short expiry.
- Public registration cannot set a role. Operator role changes use a backend command and are audited. Role-sensitive project operations use the current database role.
- Added persisted audit records for registration, successful login/refresh/logout, refresh-token reuse, project create/update/archive/delete, and operator role changes. No password, token, or credential values are recorded.
- Project listing/detail/update/archive/dashboard queries are organization-scoped for regular users. Tests include a cross-organization `ProjectMember` row and confirm it does not grant access. No public membership-management endpoint exists.
- Required project fields explicitly set to null now return 422 instead of reaching a database integrity failure. The initial migration's email index now matches ORM uniqueness without duplicate indexes.

### Dependency audit

The prior npm audit reported 10 package-level vulnerability entries (2 moderate, 5 high, 3 critical), with overlap through the Next.js/PostCSS and Vitest mocker/tinypool dependency chains. Targeted updates were applied, without `--force`:

- `next` / `eslint-config-next`: 14.2.35 → 15.5.29.
- `vitest`: 3.2.7 → 4.1.12 (clears Vitest mocker and tinypool advisories).
- `zod`: 3.25.76 → 4.6.7.
- Added an npm override so Next's pinned PostCSS resolves to patched 8.5.34.

After a clean `npm ci`, `npm audit` reported **0 vulnerabilities** across 508 installed packages. Install output still includes deprecation notices for some transitive/dev packages; these are not current npm audit findings. `next lint` also emits a deprecation warning under Next 15; it still executes successfully.

### Tests and checks actually executed

- Backend `python -m pytest`: **13 passed** on host Python 3.11.4 with in-memory SQLite endpoint fixtures.
- Frontend after dependency update: **8 passed** across five Vitest files; `npm run typecheck`, `npm run lint`, and `npm run build` all passed on Next 15.5.29/Vitest 4.1.12.
- Clean dependency install: `npm ci` completed and reported **0 vulnerabilities**; standalone `npm audit` also reported zero.
- `docker compose config --quiet`: **passed**.
- Alembic `upgrade head --sql`: **passed** with PostgreSQL dialect, generating offline SQL only.
- Actual PostgreSQL migration/CRUD/constraint/transaction/readiness tests: **not run**; PostgreSQL is unavailable.
- Docker service health, Redis connectivity, persistence across restarts, and browser/backend integration: **not run**; Docker engine unavailable.

## Remaining risks and readiness

- PostgreSQL-specific behavior (including row-lock refresh replay handling), migration execution, Compose health checks, Redis connectivity and persistent-volume restart behavior still need a live Docker/PostgreSQL run.
- Backend automated endpoint tests use SQLite only and are not represented as PostgreSQL verification.
- Membership rows do not have a database-level same-organization composite constraint; there is no membership API, and authorization queries still deny cross-organization access. Add a constraint before introducing membership management.
- Access JWTs are not revocable before expiry; logout invalidates refresh tokens only.
- Role-change audit records identify the target and role transition, while `actor_id` is null because role provisioning is an operator command outside an authenticated user session.
- npm has zero reported vulnerabilities. `next lint` is deprecated for a future Next major and should migrate to ESLint CLI before upgrading to Next 16.

**Gate result: ready for code review, not ready to approve Phase 1 as end-to-end verified.** Do not start Phase 2 until a Docker-enabled run applies the migration and exercises the stack against PostgreSQL.

## Reproducible runtime verification procedure

Added [`scripts/verify-phase1-runtime.ps1`](scripts/verify-phase1-runtime.ps1). It uses the actual Compose PostgreSQL/Redis/API/frontend, real HTTP APIs, and direct `psql` checks. It runs under the isolated Compose project `minesage-phase1-verify`, checks a fresh migration, registration/login, project/dashboard data, cross-organization access, refresh rotation/replay, audit persistence, and container restart persistence. It emits PASS/FAIL/SKIP results and suppresses passwords, JWTs, cookies, database credentials, service logs, and HTTP response bodies.

Commands are documented in [README.md](README.md). First run is `.\scripts\verify-phase1-runtime.ps1`; use `-Reset` only when intentionally deleting that dedicated verification project's volumes and rerunning from a fresh database. The destructive reset command and its exact volume scope are documented in README.

**Execution status: not successfully executed.** PowerShell parser check passed. Running `.\scripts\verify-phase1-runtime.ps1` exited 1 at the Docker preflight: **0 passed, 1 failed, 12 skipped** because Docker Desktop's Linux engine is unavailable. No containers started; no runtime checks, live migration, or PostgreSQL verification are claimed. Once Docker is available, rerun the documented command and require exit code 0 with all checks PASS before Phase 1 runtime verification is approved.

## Phase 2 implementation and review status

**Implementation is ready for code review; PostgreSQL/Redis/Docker integration remains unverified. Phase 3 has not started.** The project-details page now uses authenticated API data for document upload, immutable revisions, version history, processing status, retry, original retrieval, extracted page viewing and scoped search. No synthetic document records are added to application data.

### Implemented

- Alembic `0002_document_intelligence` adds normalized document/version/storage/job/page/element/chunk/embedding and regulatory source/version/provision/approval tables, vector extension usage, project/document organization composite constraints and supporting indexes. `0003_processing_task_lease` adds a Celery delivery identity for safe redelivery recovery; `0004_chunk_element_references` adds FK-enforced chunk-to-element provenance; `0005_chunk_tenant_constraints` enforces chunk organization/project consistency; `0006_document_heading_levels` records heading hierarchy. Existing `0001_initial` was not modified.
- Upload validates `.pdf`/`.docx`, matching declared MIME type where supplied, PDF signature or DOCX ZIP structure, archive member/uncompressed-size/compression-ratio bounds and configurable upload size. Storage uses random keys under configurable local filesystem root; filenames are metadata only. SHA-256 is checked again by the worker. Authorized originals are streamed only from scoped API routes.
- Celery worker performs pagewise PyMuPDF PDF extraction (text, coordinates, best-effort tables) and python-docx extraction (ordered paragraphs/headings/tables). DOCX page numbering is a logical page marker, not visual pagination. Extracted pages/elements/chunks are committed before embedding calls; local lexical search remains available after embedding-provider failure. PostgreSQL hybrid retrieval is implemented with scoped full-text ranking and pgvector cosine ranking with reciprocal-rank fusion.
- Local 384-dimensional feature hashing is a deterministic offline retrieval baseline, not semantic AI. An OpenAI-compatible embedding adapter is configurable and batch-limited to 64 passages. Changing the model does not trigger re-embedding automatically.
- OCR uses selectable pytesseract/Tesseract support and is disabled by default. Scanned pages are marked, OCR confidence metadata is stored, and disabling OCR leaves versions partial rather than silently treating empty text as verified. The Docker image installs Tesseract; OCR accuracy has not been checked against representative scans.
- Regulatory sources and provisions are separate from project evidence. Imports start pending/unverified, only admin approval exposes the entries to regulatory search, superseded approved versions are filtered, and no official source data is bundled. Admins must compare the text and citations to the official original manually; the source file is not stored or cryptographically verified.
- Project and document endpoints scope object reads to the authenticated organization. Upload, revision, original retrieval, page access, retry and archive actions are permission checked. Audit events cover document upload, original access, processing completion/partial/failure, retry and archive. Error payloads contain stable codes, not internal exception strings or storage paths.
- API and worker share the Compose `documents_data` persistent volume. The worker runs Celery beat to republish queued jobs after a possible API crash between DB commit and Redis enqueue. Compose continues to provide PostgreSQL/pgvector and Redis.

### Checks actually executed in this environment

- Backend tests: **19 passed** on Python 3.11 with SQLite endpoint fixtures. These include PDF and DOCX/table extraction, OCR adapter provenance with a fixture (not a real Tesseract execution), page/chunk provenance, upload validation, cross-organization document denial, a real in-process execution of the Celery task body against the fixture DB (source rows and embedding persistence), duplicate-task idempotency, lexical search after simulated embedding-provider failure, and admin-only regulatory approval/search gating. SQLite is a test fixture and is not represented as PostgreSQL behavior verification.
- Frontend Vitest: **10 passed** across 6 files, including new document panel empty/loading, validation and upload flows.
- Frontend `npm run typecheck`: **passed**.
- Frontend `npm run lint`: **passed**, with the existing Next 15 `next lint` deprecation notice.
- Frontend `npm run build`: **passed** on Next.js 15.5.29.
- `alembic upgrade head --sql`: **passed** in PostgreSQL offline mode through revision `0006_document_heading_levels`; this only generated SQL and did not connect to PostgreSQL.
- `docker compose config --quiet`: **passed**. This validates Compose syntax only. `docker info` still fails to connect to Docker Desktop's Linux engine (`npipe:////./pipe/dockerDesktopLinuxEngine`).
- Docker services, live Alembic migration, PostgreSQL constraints/queries/pgvector index, Redis broker, worker processing over Redis, OCR runtime, restart/persistence and browser-to-backend-to-PostgreSQL integration: **not run**. The prior Phase 1 verification script still failed its Docker-engine preflight and remains pending.

### Outstanding limitations and risks

- Run the Docker-enabled workflow before accepting Phase 2 integration: clean PostgreSQL migration, upload/worker processing over Redis, PostgreSQL full-text/vector search, restarts and persistent file/database recovery have not been exercised against live services.
- No antivirus scanner is integrated. A scanner integration is documented as a production prerequisite; uploads are not claimed malware-free.
- Local filesystem storage is development-only; no S3 adapter or automated orphan-file garbage collection exists. A hard project deletion can orphan local file bytes even as the DB rows cascade.
- OCR is available as an opt-in adapter but remains unverified. There is no OCR progress/status confidence display beyond stored page metadata.
- DOCX layout pagination, source offsets, robust table structure in retrieved chunks, a vector reindex operation, embedding provider failover, and explicit document deletion/retention workflows remain incomplete.
- Regulatory source original files/checksums are not retained, and verification is an administrator's manual attestation. The regulatory database is empty by default and cannot support authoritative compliance conclusions yet.
- Phase 1 runtime gate remains pending: `scripts/verify-phase1-runtime.ps1` must succeed against its dedicated PostgreSQL/Redis Docker stack before Phase 1 is marked end-to-end verified.

Detailed setup and limits: [docs/DOCUMENT_PROCESSING.md](docs/DOCUMENT_PROCESSING.md). Phase 2 is submitted for review only; no Phase 3 work was started.
