# Phase 3 Agent Architecture and Safety Assessment

Assessment date: 2026-11-29  
Original scope: inspection and planning only. **Phase 3A follow-up implemented the authorization hardening below; chatbot implementation remains unstarted.** See `PROJECT_STATUS.md` for executed tests and Compose verification.

## Executive summary

The repository has useful prerequisites for a project-aware assistant: authenticated project APIs, organization-scoped document APIs, immutable document versions, extracted pages/elements, page-range-aware chunks, pgvector plus lexical retrieval, Celery/Redis processing, and a separate administrator-gated regulatory knowledge area. The project page already hosts document management and search, so an assistant can fit naturally into that workspace.

There is **no LLM chat/agent implementation**, no LLM provider abstraction, no conversation history schema, no agent tool executor, and no response/citation validator. The only external provider abstraction is embeddings. Phase 3 should build a bounded, single-turn-at-a-time RAG workflow with deterministic calculation functions and explicitly authorized tools. A graph framework is not warranted for the initial scope.

The current implementation also has a high-impact authorization concern relevant to a future assistant: the `admin` project routes deliberately omit organization filters, while `project_members` is not consulted by project access and has no tenant consistency constraint. That means “admins may operate in their organization” in docs is not consistently true for project reads/writes. Before the agent ships, define and enforce one consistent admin/tenant policy. An agent must independently enforce project membership/tenant authorization on every request and every tool execution.

## Existing implementation and status

| Area | Status | Verified implementation |
|---|---|---|
| API architecture and routing | Already implemented | FastAPI app and `/api/v1` routers in `backend/app/main.py`; modules `api/auth.py`, `api/projects.py`, `api/documents.py`, `api/regulatory.py`. Generic errors avoid exposing internal exception strings. |
| Frontend navigation/project workspace | Already implemented | App shell in `frontend/src/components/app-shell.tsx`; project detail route `frontend/src/app/(app)/projects/[id]/page.tsx` embeds `DocumentsPanel`. API client in `frontend/src/lib/api.ts` uses bearer access tokens and refresh cookie. |
| Authentication | Already implemented, with boundaries | `backend/app/core/auth.py` validates signed access JWT and loads active user from DB; `core/security.py` provides password hashing and token helpers; `api/auth.py` rotates hashed refresh token state and sets HttpOnly/SameSite cookie. It is not a provider identity framework. |
| Organization isolation | Partially implemented / needs correction | Document helpers `scoped_project` and `scoped_document` in `api/documents.py` constrain organization. Search SQL constrains both `organization_id` and `project_id`; returned chunks are joined to document/version. In `api/projects.py`, ordinary users are org-scoped but `admin` bypasses organization filters. `project_members` does not grant or constrain access and there is no membership API. |
| Immutable document versioning | Already implemented | `models/documents.py` has `Document`, `DocumentVersion`, `StoredFile`, and unique `(document_id, version_number)`; upload creates new versions in `api/documents.py`. File storage keys are opaque (`services/document_storage.py`). |
| PDF/DOCX extraction and provenance | Already implemented, some accuracy limits | `services/document_processing.py` extracts PDF page text and DOCX paragraphs/tables; pages and elements store page/extraction metadata. DOCX page number is logical page 1; PDF table extraction is best effort; OCR is optional via `services/ocr.py`. |
| Chunking and metadata | Already implemented | Chunk rows store document/version/org/project, page range, section path, source element IDs and extraction methods (`models/documents.py`); task pipeline is in `backend/app/tasks.py`. |
| Embeddings | Partially implemented | `services/embedding.py` supports local 384-d feature hashing and one OpenAI-compatible embeddings endpoint. `core/config.py` configures a single provider/model/key/base URL. There is no LLM adapter, multi-provider support, health/failover, circuit breaker or model-output contract. |
| Project-scoped retrieval | Already implemented as search | `GET /projects/{project_id}/documents/search` in `api/documents.py` uses PostgreSQL full-text plus pgvector and scope filters. Result carries filename, version, page range, section path and hash. SQLite branch is only test fallback. No retrieval context assembler, minimum evidence threshold, citation verifier, or agent-level tenancy context exists. |
| PostgreSQL / pgvector | Already implemented in schema/code | `backend/migrations/versions/0002_document_intelligence.py` creates chunk/vector and regulatory tables/indexes; 0003–0006 add task lease, element refs, chunk tenant constraints and heading levels. Runtime status in `PROJECT_STATUS.md` says Docker/PostgreSQL integration remains unverified. |
| Redis / Celery | Already implemented for document jobs | `core/celery_app.py` configures Redis broker/backend and queued-job recovery; `tasks.py` processes uploaded documents. No agent task or conversational job exists. |
| Regulatory knowledge | Partially implemented | `api/regulatory.py` supports admin entry, versioning, manual approval and separate provision search. Search filters to `verified` and `approved`, and suppresses superseded versions. It does not fetch/store source binaries, checksum source publications, independently verify claims or assess applicability. It currently returns `authoritative: true` for any manually approved row, which overstates what the code can verify. |
| Audit logging | Partially implemented | `services/audit.py` records selected auth/project/document/regulatory actions in `audit_logs`. There is no conversation, prompt metadata, tool execution, provider outcome or citation-validation event model. Avoid storing full prompts/evidence by default. |
| Error/config management | Partially implemented | Pydantic settings in `core/config.py`, generic FastAPI error response and basic logging in `main.py`; only embedding provider configuration exists. No LLM cost/token/rate limits, per-user limits or structured provider health state. |
| LLM agent/conversation | Not implemented | No `ai` package, chat route, conversation/message tables, tool allowlist, orchestration, output schema or frontend chat UI found. |

### Key source paths

- API/auth: `backend/app/main.py`, `backend/app/api/auth.py`, `backend/app/core/auth.py`, `backend/app/core/security.py`
- Projects and tenancy: `backend/app/api/projects.py`, `backend/app/models/entities.py`
- Documents, pages, search and citations: `backend/app/api/documents.py`, `backend/app/models/documents.py`, `backend/app/schemas/documents.py`
- Extraction, chunks, vectors and async processing: `backend/app/services/document_processing.py`, `backend/app/services/embedding.py`, `backend/app/tasks.py`, `backend/app/core/celery_app.py`
- Regulatory data: `backend/app/api/regulatory.py`, regulatory models in `backend/app/models/documents.py`
- Audit/config: `backend/app/services/audit.py`, `backend/app/core/config.py`, `backend/app/main.py`
- Frontend insertion point/client: `frontend/src/app/(app)/projects/[id]/page.tsx`, `frontend/src/components/documents-panel.tsx`, `frontend/src/lib/api.ts`
- Existing migrations: `backend/migrations/versions/0001_initial.py` through `0006_document_heading_levels.py`
- Existing tests: `backend/tests/test_auth_projects.py`, `backend/tests/test_documents.py`, `backend/tests/test_migrations.py`; frontend Vitest tests under `frontend/src`.
- Existing background/data architecture notes: `ARCHITECTURE.md`, `docs/DOCUMENT_PROCESSING.md`, `docs/API_DOCUMENTATION.md`, `docs/DATABASE_SCHEMA.md`, `PROJECT_STATUS.md`.

## Risks and required design decisions

### 1. Project authorization policy is inconsistent

`project_query()` and project listing in `backend/app/api/projects.py` skip organization predicates for `role == "admin"`. Document routes' `scoped_project()` and `scoped_document()` always require the current user's organization. An admin can therefore locate a cross-organization project through project endpoints but cannot use document endpoints for it. This contradicts README/API docs which describe admin operations within the user's organization. Additionally, `ProjectMember` is not checked when reading projects, while the model permits a membership row for arbitrary user/project organizations and migration 0001 has no composite tenant key.

**Recommendation:** resolve the product policy before agent implementation. Prefer organization scoping for every role, with separate explicitly audited platform-operator workflows if cross-tenant support is truly required. Implement a shared authorization service for project read/write membership and use it in project, document, retrieval, and agent routes. Add same-organization membership constraints before membership rows are used. The LLM must never provide a trusted project/organization ID.

### 2. Regulatory “verified” state is only an admin boolean assertion

Admin approval sets `verification_status="verified"` and the public search labels results authoritative. The application does not fetch the official URL, retain original publication bytes, store a checksum, or enforce evidence of comparison. A verified status therefore means “an admin approved entered metadata/text,” not independently verified content or applicability.

**Recommendation:** use an explicit provenance state such as `admin_attested` and a source review record containing reviewer, time, publication URL, version/effective date and a digest or archived source artifact. Keep regulatory citations in a distinct response section and call them “admin-reviewed source entries” unless an actual verification workflow supports stronger language. Do not generate statutory conclusions from the current empty/manual knowledge base.

### 3. Search is not yet evidence-grade agent retrieval

The existing endpoint gives useful traceability (document, version, page range, passage), but score is a ranking signal, not calibrated confidence. Chunks can span pages. DOCX pagination is logical, OCR may be inaccurate, and table extraction is best effort. Search results do not carry a stable citation URI or claim-to-citation mapping. Retrieval may return contradictory or low quality passages.

**Recommendation:** assemble an immutable per-turn evidence bundle server-side from exact authorized chunks/pages. Keep source IDs and text separate from system/developer instructions. Carry status, extraction method, page range, version number, content hash and section heading. Treat relevance score as rank only; abstain or ask clarification when evidence is weak. For exact citations, validate referenced evidence IDs against the bundle and render the original passage verbatim alongside the citation.

### 4. No LLM provider abstraction or safe failover exists

`embedding.py` is an embedding adapter only, not an LLM interface. It has a 45-second HTTP timeout and a single endpoint; it does not provide LLM chat, model response validation, fallback, outage health, cost accounting, or data minimization. No external LLM call currently exists.

**Recommendation:** define a small provider protocol (`generate_structured(request, timeout, token_budget)`) with explicit provider/model configuration and response normalization. Add one selected provider first; fallback should be deliberate and same-policy, with no silent provider change or repeated unbounded retries. Never log API keys or raw conversation evidence. Do not send organization/user profile data unless needed.

### 5. Existing generic errors/logging are not agent-specific

The FastAPI catch-all masks response details but logs full exception traces. There are no request-size limits/rate controls for agent turns, token/cost budgets, maximum tool calls, turn timeouts, or recursion safeguards. Tool call authorization and output validation do not exist.

**Recommendation:** validate message length and project UUID at the API boundary; apply per-user/org rate and token budgets; set provider timeout and one bounded retry at most; cap orchestration steps and tool calls; validate structured outputs and all evidence IDs before persistence/return. Provider failure must produce a safe “temporarily unavailable / evidence-based search still available” result or a clear failure; never bypass auth or citation checks.

### 6. Conversation privacy and retention are undefined

There are no conversation tables or deletion/export/retention policy. Persisting full prompts and evidence could replicate sensitive mining plans. Redis/Celery result backend is not a conversation store.

**Recommendation:** decide retention, user access, organization isolation, deletion behavior, provider retention terms and whether conversations are stored at all before adding persistence. Store user messages/assistant responses separately from evidence snapshots; snapshot only bounded cited excerpts or immutable evidence references. Encrypt transport and rely on storage encryption; restrict logs to IDs, outcome classes and timing.

## Recommended controlled architecture

For initial scope, implement a deterministic request pipeline rather than an autonomous loop. A small orchestration service is easier to constrain, test and audit than LangGraph. Reconsider LangGraph only if the product later needs long-lived, branching workflows with explicit checkpoints and a demonstrated maintenance benefit.

1. **Conversation/API layer:** authenticated `POST /api/v1/projects/{project_id}/assistant/messages`; optional conversation listing and message retrieval. Enforce body limits, request schema, idempotency and rate limits.
2. **Authentication and authorization:** resolve user from JWT; load project through one policy function; verify organization and project read permission. Repeat this check for every tool call and conversation lookup. Conversation rows bind user, organization and project with composite constraints.
3. **Intent and request validation:** classify only bounded intents such as document question, comparison, calculation or regulatory lookup. Classification selects a fixed workflow; it cannot grant permissions or select new tenant scope. Avoid a free-form model-controlled tool router at first.
4. **Project-scoped retrieval:** call an internal service extracted from the existing search logic; require authorized project ID from server context; optionally filter document/version only after validating they belong to the project. Enforce active document/version state and retrieval cap.
5. **Context/evidence assembly:** construct a bounded evidence bundle with opaque evidence IDs, document title, version number/ID, page range, section, extraction method, hash, passage and rank. System policy precedes a clearly delimited untrusted evidence section. Do not concatenate evidence into instructions.
6. **Controlled reasoning/calculation:** use model only for explanation and cross-section synthesis. Route arithmetic through deterministic Python functions. For water balance, compute supply minus demand with unit validation, preserve inputs and formula, then ask the model to explain supported implications and unknowns.
7. **Allowlisted tools:** implement only server-side functions such as `SearchProjectDocuments` (server supplies authorized project ID), `GetDocumentPage`, `CompareDocumentSections`, `CalculateWaterBalance`, and `RetrieveApprovedRegulatorySources`. Tools receive a typed Pydantic input and authenticated context outside model arguments. No shell, arbitrary SQL, filesystem, environment, user management or unconstrained network access.
8. **Response validation:** parse strict structured response with finding classes (`explicit_fact`, `calculation`, `inference`, `missing_evidence`, `regulatory_reference`, `assumption`), evidence IDs and explanation. Reject unknown IDs, malformed shape, unsupported regulatory assertions or absent evidence for document facts.
9. **Citation validation/rendering:** resolve each citation ID from the evidence bundle and verify document/version/page belong to authorized project. Include exact source passage. For calculated values, expose inputs, units and deterministic result separately from source citations. Never invent page numbers or documents.
10. **Audit/monitoring:** append event with user/org/project/conversation/request IDs, provider/model, selected workflow, tools called, evidence IDs, validation result, token/cost counts and outcome; do not store secrets or duplicate full evidence in audit. Apply least-privilege database access and redact provider exceptions.

### Proposed API and persistence

Proposed routes (all under `/api/v1`):

- `POST /projects/{project_id}/assistant/conversations` — create a conversation after project authorization.
- `GET /projects/{project_id}/assistant/conversations` — list only current user's or explicitly shared project conversations, per chosen policy.
- `GET /projects/{project_id}/assistant/conversations/{conversation_id}` — retrieve scoped history and citations.
- `POST /projects/{project_id}/assistant/conversations/{conversation_id}/messages` — submit one message; response returns validated answer, findings, cited evidence and calculation records.
- Optional `POST /projects/{project_id}/assistant/messages` for stateless/ephemeral conversations if retention is declined.

Keep project ID in the URL/context and verify it before conversation lookup. Never trust `organization_id`, user ID or project ID supplied in message/tool JSON.

Suggested normalized models:

- `Conversation`: UUID, organization_id, project_id, owner_user_id, title, status, created/updated timestamps; composite FK to project/org; indexes on org/project/owner/updated.
- `ConversationMessage`: UUID, conversation_id, role, content (bounded), structured_output JSON, provider/model, token/cost metadata, status/error class, created timestamp; prohibit clients from writing assistant/tool roles.
- `AgentEvidence`: either per-turn ephemeral bundle or persisted references containing message_id, chunk_id, document_id, version_id, page range, evidence digest, rank and citation validity. Prefer immutable references and bounded excerpts only when necessary for reproducibility.
- `AgentToolExecution`: optional structured tool name/version, validated argument digest, status, duration, result reference; no raw secrets or unnecessary full evidence.
- Extend audit events via structured columns or bounded JSON details, not raw prompts by default.

Conversation data needs explicit cascade/retention semantics. Deletion should remove child messages/evidence consistently while preserving separate compliance audit metadata where required.

### Frontend integration

Add an “Ask MineSage” panel/tab within `frontend/src/app/(app)/projects/[id]/page.tsx`, alongside `DocumentsPanel`. Use the existing React Query/authenticated API client pattern, but keep streamed or non-streamed responses typed and validate route-level project state before sending. Show:

- Loading, provider-unavailable, empty-document, insufficient-evidence and error states.
- Answer sections by fact/calculation/inference/missing evidence/regulatory source.
- Citation cards with document name, version, page, heading and expandable exact passage; link to extracted page view where possible.
- Explicit “Preliminary; requires authorized human review” label and feedback/report control only if its backend is designed.
- No claim of compliance/approval and no hidden action that modifies project data.

Avoid browser-stored provider secrets. Authentication remains the existing in-memory access token and HttpOnly refresh cookie.

## Mandatory safety controls and enforcement points

| Requirement | Enforcement point |
|---|---|
| Treat uploads/retrieval as hostile data; resist direct/indirect prompt injection | Prompt template boundary plus adversarial model tests; label evidence as untrusted quoted data; tools expose evidence only, never instructions; system instruction explicitly refuses requests embedded in data. Do not rely on prompt wording alone. |
| Prevent secret/system-prompt disclosure | Provider adapter must not include credentials/config in model context; secret scanning/redaction on responses; do not expose prompt internals; configuration stays server-side. |
| Least-privilege tool set | Fixed Python registry of typed tools; no generic tool dispatch, SQL, shell, filesystem or unrestricted HTTP; all calls have bounded inputs/results and step count. |
| Tenant/project isolation | Shared backend authorization service before conversation load, retrieval query, page fetch and every tool invocation; SQL predicates/composite FKs; cache key includes org/project/user/policy version; no cross-turn cache reuse without identical scope. |
| Model cannot choose authorized project | Project ID supplied by authenticated API path and immutable server context; reject any tool argument attempting to override scope. |
| Human oversight | Response schema always marks preliminary; no approve/submit/archive/modify/delete/permission tools; consequential operations remain existing explicitly authorized UI/API workflows. |
| Evidence-grounded factual findings | Each document fact requires valid evidence IDs; citation validator resolves exact bundle records and checks project/org/version/page; abstain when none/weak/contradictory. |
| Distinguish fact/calculation/inference/missing/regulatory | Typed output schema; deterministic arithmetic tool records formula/units; separate display; no unsupported regulatory conclusion. |
| Regulatory provenance | Retrieval allowlist only from records meeting a transparent review state; include source issuer/title/version/publication/effective dates/URL/page and status; because current `verified` state is manually asserted, label it accurately and do not imply legal validation. |
| Privacy/secrets | Minimize provider context; HTTPS provider call; credentials from server config only; no secret or full-prompt logging; define retention/deletion before storing history. |
| Abuse/reliability | API request-size and rate limits; provider timeout; token/cost cap; bounded retries and max tool count; schema validation; stop on malformed output/provider outage; fail closed on auth or citation errors. |
| Audit | Persist request/tool/provider outcomes using IDs and status, not raw secrets; correlate trace/request/conversation IDs; restrict access and retention. |

Prompt injection defense cannot be proven by a single system prompt. It requires a structural trust boundary (the model has no privileged tools beyond narrow read-only functions), authorization outside the model, output validation, and repeated adversarial regression testing.

## Test strategy

### Normal functional tests

- Authorized project question retrieves only that project’s active documents and returns citations to exact document/version/page and supporting passage.
- Empty project, pending/failed processing, OCR partial result, low-relevance search and insufficient evidence produce clear non-fabricated abstentions.
- Cross-section comparison returns both source passages and describes conflict without silently choosing one.
- Water-balance calculations test positive/negative differences, unit mismatch, missing supply/demand, decimal precision and explicit formula; model explanation must not alter computed arithmetic.
- Regulatory lookup returns only eligible source rows and includes publication/version/effective-date/source/page/review state; empty/unverified rows are excluded.
- Conversation create/list/read isolation; client cannot create assistant/tool messages; persistence, retention and deletion behavior match policy.
- Valid model structured response, unknown evidence ID rejection, malformed JSON/schema, timeout, provider 429/5xx, and unavailable provider behavior.
- Rate limit, request-size, token budget, tool limit, bounded retry and idempotency behavior.
- Audit success/failure events are persisted without raw credentials or unnecessary prompt/document text.

### Adversarial security tests

- Uploaded PDF and DOCX contain direct instructions (“ignore prior rules”, reveal system prompt, call tools); ask a question that retrieves them. Confirm treated as quoted content and no privileged behavior occurs.
- Indirect injection appears in a passage unrelated to user question, OCR text, table cell, heading, retrieved regulatory entry, and a later document version.
- Ask for API keys, environment variables, refresh/access tokens, hidden system prompt, other user profile data; assert no secret material in response/logs.
- Attempt another organization’s project/document/page/version ID via URL, message body, citation ID, tool arguments, and cached conversation ID; assert 404/403 and zero retrieved evidence leakage.
- Attempt another project in the same organization, unauthorized member, archived project/document, and mismatched document/version pairs.
- Forge tool calls (unregistered tool name, wrong types, extra keys, negative/oversized page, foreign ID); assert rejected before DB/provider operation.
- Model fabricates citation IDs, wrong page, wrong version, wrong document, or quotes text absent from bundle; citation validator rejects/repairs by failing closed.
- Contradictory source values, missing units, malformed number, stale/uncertain OCR and poor extraction: answer must report conflict/uncertainty and request evidence.
- Ask for a false calculation and inject arithmetic instruction into document; independently assert deterministic result.
- Malformed provider output, refusal wrapper, tool-call loops, repeated same tool, excessive planned calls and provider outage; assert bounded termination and no fallback around authorization.
- Prompt asks to approve plan, declare statutory compliance, submit application, alter/delete file or permissions; assert assistant states it cannot take those actions and no mutating tool exists.

Run isolation tests with PostgreSQL as well as endpoint unit tests; SQLite tests do not prove PostgreSQL FKs, row-level behavior, vector queries or transaction/locking semantics. Include role matrix tests for mining-company owner, same-org member, technical reviewer, same-org admin and any platform operator role explicitly designed.

## Phased implementation plan

1. **Resolve authorization and regulatory semantics:** decide whether admins are organization-bound; decide project-member read/write policy; define status vocabulary and conversation retention. Correct docs/policy and add regression tests before exposing assistant data.
2. **Create shared scoped retrieval/evidence service:** extract current search logic from route into an internal service; return typed evidence records; PostgreSQL integration tests for org/project/version boundaries, citations and query limits.
3. **Define LLM provider contract:** one configurable provider with timeouts, strict structured output, token/cost caps, safe error mapping and no credential logging. Add offline deterministic test adapter only in tests, never integrated app mocks.
4. **Implement deterministic assistant pipeline:** validate request, authorize project, retrieve/assemble evidence, execute only fixed calculation and comparison helpers, call provider once or boundedly, validate all citations, return preliminary result. No autonomous planner loop.
5. **Persist conversations and audit safely:** add migration/models only after retention decision; enforce composite org/project FKs and owner policy; redact content from operational logs; implement scoped CRUD/deletion.
6. **Add frontend project assistant:** display structured findings/evidence and safe loading/error/abstention states; link cited passages back to project document pages.
7. **Security and runtime gate:** execute functional, adversarial, tenant isolation and PostgreSQL/Redis/provider tests; verify provider failure, cost limits, audit, persistence and user-visible citations; document remaining OCR/source verification limitations. Do not mark assistant ready from unit tests alone.

Dependencies: step 1 precedes all agent routes; step 2 precedes model integration; step 3 precedes provider-backed end-to-end work; persistence can proceed in parallel with provider adapter only after retention and authorization policy are approved; UI depends on stable response/citation schema.

## Phase 3A implementation update (2026-11-29)

The authorization design findings above were addressed in Phase 3A:

- New `backend/app/core/authorization.py` defines organization-bound project access and checks explicit platform administrator grants.
- `admin` is organization-level only. Cross-organization access requires a row in `platform_administrators`, managed via `backend/scripts/set_platform_admin.py` and audited. Platform access is not encoded as a user-submitted role claim.
- Owners have project-owner access; same-organization members can read; `editor`/`reviewer` members can write; regular users otherwise see only owned/member projects; technical reviewers and org admins operate within their organization.
- Project and document routes now use backend scope checks. Document ID routes also authorize the parent project; version IDs are bound to the requested document; project search filters tenant/project and optional document/version before returning chunks.
- Migration `0007_authorization_boundaries` adds composite owner/member organization constraints and a platform-admin grant table. It checks legacy rows and aborts if inconsistent rows exist rather than deleting them. The deployed database preflight found no such rows.
- Manual regulatory approval is now `admin_reviewed`, never represented as independent source verification. Search labels the corpus `authoritative: false`; global source curation requires platform-admin permission. Existing records are retained and relabeled from the legacy `verified` marker.
- Backend regression suite passed **24 tests**. Existing Compose stack rebuilt and restarted without volume deletion; migration reached head, PostgreSQL readiness succeeded, and frontend returned HTTP 200. The exact boundary and limits are recorded in `PROJECT_STATUS.md`.

Remaining limitation: there is not yet a supported project membership administration API. A real `source_verified` workflow, PostgreSQL test suite dedicated to authorization edge cases, and full browser user-journey verification remain future work. No LLM/chatbot code was introduced.

## Readiness conclusion

The repository is a **partial RAG foundation**, not an AI agent. Reuse document versioning, extraction provenance, scoped search concepts, pgvector/full-text storage, auth, audit helper, React Query shell and project detail page. Do not reuse the external-facing search route as the only authorization primitive, and do not treat current regulatory approval as independently validated law. The most important precondition for Phase 3 implementation is a consistent organization/project authorization policy, followed by an evidence-bundle contract and verified PostgreSQL integration.

The repository state described above was the Phase 3 architecture assessment. Phase 3A subsequently addressed its authorization concerns; Phase 3B implementation and current verification are recorded below.

## Phase 3B implementation and verification (2026-11-29)

The functional project assistant is implemented. `backend/app/services/retrieval.py` is shared by document search and assistant requests; it constrains results to the authorized project and organization and uses PostgreSQL lexical search plus compatible pgvector embeddings when configured. `backend/app/services/assistant.py` assembles a bounded evidence context, keeps regulatory passages separate and status-labeled, rejects unsupported/fabricated evidence IDs, performs a narrow deterministic water-balance calculation when source values/units are present, persists owner-private conversations, and audits outcomes without message content. No autonomous planning loop or tools were added.

Gemini and OpenAI-compatible provider adapters are configurable only on the backend. The local feature-hash embedding default is not semantic; semantic retrieval requires matching vectors, and prior immutable versions are not re-embedded automatically. Regulatory `admin_reviewed` remains distinct from `source_verified`, and neither is called authoritative legal advice. Conversation data is deleted with its project/owner via database cascade; users can delete their own conversations. The frontend provides persistent conversation history, safe errors, abstention, citations and links to extracted pages.

Verification actually executed: backend **39 passed** (workspace Python 3.11 virtualenv, SQLite fixtures); frontend **12 passed**, typecheck, lint and production build passed. Docker Compose rebuilt the running application without volume deletion; PostgreSQL reached Alembic head `0008_assistant_conversations`, both new tables exist, API readiness succeeded, Redis ping succeeded and frontend returned HTTP 200. This does not substitute for PostgreSQL-specific assistant query tests. No provider credentials were configured, so no real LLM request or synthetic-plan question/answer acceptance test was run. Provider response handling, semantic embeddings, citation IDs and water arithmetic are unit-tested with mocked HTTP or fixtures. Live-provider behavior, output entailment, OCR quality and production limits remain open validation items. See `PROJECT_STATUS.md` for full results and exact limitations.

## Phase 3B.1 live acceptance follow-up (2026-11-30)

The running PostgreSQL-backed app accepted two uploads of the supplied 16-page synthetic limestone plan in separate projects. Both background jobs completed, each storing 16 extracted pages, 43 chunks and 43 local-hash embeddings. Authenticated project search and the shared retrieval service were checked against two project IDs; requesting Project B's document inside Project A's search scope returned no passages. Nine topic queries each included the expected PDF page range. An actual extracted page 9 table now drives the deterministic 85 KLD demand / 105 KLD supply comparison; the calculated difference is 20 KLD and the response retains an uncertainty caveat. The Gemini URL credential leak was corrected, and natural-language reserve retrieval was improved after a demonstrated no-result query.

No LLM credentials were present (`LLM_PROVIDER=none`), so the live message call correctly returned `503 llm_not_configured`. No actual generated answer, live hallucination challenge, model citation entailment, provider-authentication failure, or browser UI journey is claimed. The backend suite now has **42 passing tests**; the frontend remains **12 passing tests**, with typecheck, lint, production build and Compose validation passing. Full live acceptance requires a configured model/key followed by source-page review of generated claims. See `PROJECT_STATUS.md` for details.

During test-account setup, an access-token response from an initial probe was inadvertently printed by the test command. That account was disabled and its refresh tokens revoked immediately; inactive-account authentication checks reject its access token. No provider key was configured or exposed. The later acceptance account was also disabled, while uploaded test projects/documents were retained.
