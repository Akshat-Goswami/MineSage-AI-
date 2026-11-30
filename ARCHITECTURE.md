# MineSage AI Architecture

## Current repository state

The repository started empty: no application files, Git metadata, environment files, or existing services were present. The local runtime has Python 3.11.4, Node.js 24.13.0, npm 11.6.2, and Docker 29.6.2. The brief requests Python 3.12+, so the container images will use Python 3.12 even though the host interpreter is 3.11.

## MVP architecture

- **Web:** Next.js App Router, TypeScript, Tailwind, shadcn-compatible primitives, TanStack Query, React Hook Form and Zod. The browser uses only the versioned REST API.
- **API:** FastAPI routers under `/api/v1`; SQLAlchemy models and Alembic migrations; JWT auth and role/organization/project authorization; Pydantic request/response contracts.
- **Persistence:** PostgreSQL with pgvector for project records, document chunks, regulatory sources/provisions, conversations, scrutiny, reports, feedback, tickets, and audit records. Redis backs Celery jobs and transient coordination.
- **Files and processing:** Local object storage in development and S3-compatible storage in cloud. API stores validated originals and schedules idempotent Celery work. PyMuPDF/python-docx extraction preserves page/section metadata; OCR is an interchangeable adapter. Chunking and embeddings are services, with lexical retrieval available when embeddings or providers are unavailable.
- **AI:** Provider-neutral LLM and embedding interfaces; configured primary/secondary adapters; bounded orchestration tools. Retrieval keeps user project evidence and verified regulatory passages distinct. No verified source means no authoritative legal conclusion. Deterministic checks and cached retrieval remain usable during provider outages.
- **Compliance:** Applicability and deterministic checks precede bounded semantic assessment; findings persist with evidence citations and undergo citation validation. Reviewer decisions are separately recorded and auditable. Scores are preliminary metrics and exclude non-assessable/not-applicable requirements from the denominator.
- **Delivery:** Docker Compose for web, API, worker, pgvector PostgreSQL, Redis, and local file storage. Production configuration targets managed PostgreSQL/Redis and S3-compatible storage with injected secrets.

## Service boundaries

`auth`, `organizations`, `projects`, `documents`, `processing`, `retrieval`, `regulatory`, `ai/providers`, `ai/agent`, `scrutiny`, `reports`, `support`, `feedback`, and `admin` are separate API/service domains. Shared database models, identity, storage interfaces, and structured logging live in common modules. The LLM receives only explicitly authorized application tools and never direct SQL, filesystem, or shell access.

## Data model (initial normalized core)

UUID-keyed organizations, users, memberships, projects, project memberships, documents and versions, processing jobs, document chunks, regulatory documents and provisions, scrutiny runs and findings, reviewer comments, conversations/messages/tool executions, reports, support tickets, feedback, provider health events, and audit logs. Ownership, organization/project scope, timestamps, foreign keys, uniqueness/idempotency constraints, and query indexes are applied at the persistence boundary. Vector storage is an optional indexed column on chunks, not a substitute for source metadata.

## Trust and regulatory controls

Regulatory sources have provenance, version/effective dates, ingestion and verification status; only administrator-approved, verified sources may support authoritative references. Synthetic examples are visibly marked illustrative. Uploaded content is untrusted evidence, never executable instruction. Authorization is enforced in backend services for every object access and tool call.

## Incremental implementation plan

1. **Phase 0 — complete:** inventory repository/runtime; establish this architecture, service boundaries, risks, and project plan.
2. **Phase 1 — code, automated checks, and dependency/security gate passed; runtime integration pending:** web/API, Compose dependencies, schema/migrations, auth/role/scope checks and data-backed project dashboard are implemented. npm audit is clean. Docker Desktop's engine and local PostgreSQL were unavailable, so PostgreSQL-backed container/browser workflow verification remains.
3. **Phase 2 — implementation available for review; live infrastructure verification pending:** document upload/versioning, filesystem storage, Celery processing, extraction, OCR adapter, page-aware chunks, provider-configurable vectors, hybrid retrieval and gated regulatory ingestion are implemented. See `docs/DOCUMENT_PROCESSING.md` and `PROJECT_STATUS.md` for limitations and tests. PostgreSQL/Redis/Docker runtime is not claimed.
4. **Phase 3A — authorization hardening complete:** organization and project scopes, explicit platform administrator grants, tenant constraints for project owners/members, and non-authoritative labeling of manually reviewed regulatory text are implemented. See `PROJECT_STATUS.md` and `docs/PHASE_3_AGENT_ARCHITECTURE_AND_SAFETY.md` for executed verification and remaining constraints.
5. **Phase 3B — implementation connected; external provider call pending:** Gemini and OpenAI-compatible LLM/embedding adapters, project-scoped hybrid retrieval, persistent conversations, citation validation, deterministic water-balance arithmetic and project details UI are implemented. Credentials are backend-only. The local feature-hash fallback is not semantic. Automated tests use mocked provider responses; no live LLM call is claimed. See `PROJECT_STATUS.md` for executed verification.
6. **Phase 3C — coordinated scrutiny implementation in progress:** migration 0009 is applied; project-scoped run APIs, four structured agent roles, common regulatory retrieval, evidence checks, mandatory-compliance gating, saved results, a project UI, and scrutiny-aware assistant context are implemented. A live Gemini request is blocked because the configured local key fails a non-printing key-shape check and provider requests return HTTP 400. The regulatory corpus and model-driven positive/negative/closure workflow have not yet passed live acceptance. See `PROJECT_STATUS.md`.
7. **Phase 4:** strengthen applicability-aware deterministic checks and evidence entailment, then complete the reviewer workspace and scoring.
8. **Phase 5:** database-backed PDF/XLSX reports, version comparison and review history.
9. **Phase 6:** support, feedback, source administration and operational monitoring.
10. **Phase 7:** complete workflow verification, deployment docs, sample data and honest integration report.

Critical risks are regulatory source currency/applicability, safe tenant isolation, unreliable scanned/table extraction, external provider outages, and trying to present a preliminary model judgment as a statutory decision. The design addresses these through verified-source gates, scoped queries, provenance-preserving extraction, provider-independent fallback, and explicit human-review labeling.

Phase 1 implementation details and verification boundaries are recorded in `PROJECT_STATUS.md`. Local Compose is development infrastructure; production deployment still requires managed services, TLS, secret injection, and release migration operations.
