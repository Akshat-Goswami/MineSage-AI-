# AI-Driven Automated Technical Scrutiny of Mining Plans and Mine Closure Plans

MineSage AI

MineSage AI supports preliminary AI-assisted scrutiny of mining and mine-closure submissions. It does not provide IBM approval, statutory certification, or a legally binding compliance determination. Qualified human review remains necessary.

## Current status

Phase 1/2 provide the web/API foundation, document processing and project-scoped retrieval. Phase 3A hardened organization/project permissions. Phase 3B adds a project assistant and persistent conversations. Multi-agent scrutiny is now being implemented on migration 0009 with a project-scoped workflow, structured agent roles, and a mandatory-compliance gate. The local Gemini key assignment is present, but a live request returned HTTP 400, so provider-backed scrutiny is not yet accepted. The default local feature-hash embeddings are not semantic; configure semantic embeddings and upload new document versions to create compatible vectors. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for executed checks and remaining limitations.

## Requirements

- Docker Desktop with the Linux container engine running
- Docker Compose v2
- Node.js 24+ and Python 3.12+ for optional host-based development

## Start locally

```powershell
Copy-Item .env.example .env
# Set SECRET_KEY to a random value of at least 32 bytes.
docker compose up --build
```

The web app is at <http://localhost:3000>; FastAPI/OpenAPI is at <http://localhost:8000/docs>. PostgreSQL and Redis are internal to the Compose network. PostgreSQL data persists in the `postgres_data` volume and Redis data in `redis_data`. The API container runs `alembic upgrade head` before starting. `Copy-Item` below is for first setup only; do not overwrite an existing `.env`.

Create an account at `/register`. Registration creates an organization and a least-privilege `mining_company` user. A trusted operator can assign organization reviewer/admin access with `docker compose exec api python -m scripts.set_user_role user@example.com technical_reviewer` (or `admin`). Organization `admin` never grants cross-organization access. Platform-wide access is a separate explicit grant: `docker compose exec api python -m scripts.set_platform_admin user@example.com grant --operator change-ticket-123`; revoke with the same command and `revoke`. These operator actions are audited; there is no public role escalation.

For an external frontend origin, set `FRONTEND_ORIGIN` in `.env`. For HTTPS production, set `COOKIE_SECURE=true`, use a deployment-managed secret, and replace development credentials. `NEXT_PUBLIC_API_URL` is compiled into the frontend; set it before building for a non-local API hostname.

## Database migrations

Compose applies migrations at API startup. To run them manually:

```powershell
docker compose exec api alembic upgrade head
docker compose exec api alembic current
```

Create a future migration after changing SQLAlchemy models:

```powershell
docker compose exec api alembic revision --autogenerate -m "describe change"
```

Review generated migrations before applying them. The initial migration enables pgvector and creates identity, organization, project, refresh-token, membership, and audit tables. Later revisions add document versions, stored file keys, processing jobs, extracted pages/elements, chunks, embeddings and regulatory source/version/provision/approval records.

## Phase 1 runtime verification

Once Docker Desktop's Linux engine is running, use the real Compose services and APIs:

```powershell
Copy-Item .env.example .env # only if .env does not already exist
# Edit .env and replace SECRET_KEY with a unique random value of at least 32 characters.
docker compose down # stop the ordinary stack first to free ports 3000 and 8000; keeps its data
.\scripts\verify-phase1-runtime.ps1
```

The script builds and starts a separate Compose project named `minesage-phase1-verify`, waits for PostgreSQL, Redis, FastAPI and Next.js, verifies a fresh Alembic revision/pgvector schema, then exercises registration, login, project/dashboard APIs, cross-organization denials, refresh rotation/replay, audit rows queried directly from PostgreSQL, and data persistence after container restart. It generates random account credentials in memory and never prints passwords, access tokens, refresh cookies, or database credentials. A successful run ends with all checks marked `PASS` and exit code `0`; a failed prerequisite/check is marked `FAIL` and dependent checks are `SKIP`.

The verification stack uses host ports 3000/8000, so stop the ordinary stack before running it. Its volumes are separate from the ordinary Compose project. If the verification project's database volume already exists, the script refuses to claim a fresh database unless explicitly reset:

```powershell
.\scripts\verify-phase1-runtime.ps1 -Reset
```

**Destructive reset:** `-Reset` runs `docker compose -p minesage-phase1-verify down -v --remove-orphans`. It permanently deletes the verification project's PostgreSQL and Redis volumes, including data from earlier verification runs. It does not target the ordinary Compose project's volumes. Without `-Reset`, existing verification data is preserved and the script stops with instructions.

The script leaves its services running after a successful run for inspection. Stop them without deleting data using:

```powershell
docker compose -p minesage-phase1-verify down
```

Expected checks include service health, Alembic/pgvector/foreign keys, register-login-current-user, create/list/update/dashboard, organization isolation, refresh rotation and replay rejection, restart persistence, and seven distinct persisted audit action types. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for whether the script has actually run in this environment.

## Phase 2 documents and retrieval

The project details page accepts PDF/DOCX files (up to `MAX_UPLOAD_BYTES`, default 50 MiB), shows upload progress and each latest version/state, supports immutable revision uploads, extracted page viewing, original-file access, retries and project-scoped search. Processing runs in the Celery `worker` service, not in the request handler. The development worker also runs a periodic dispatcher that republishes queued DB jobs if the API stopped between commit and Redis enqueue. The worker and API must share the `documents_data` volume and Redis/PostgreSQL.

`EMBEDDING_PROVIDER=local_hash` is the default offline feature-hash baseline, not a semantic embedding model. Configure a compatible service with `EMBEDDING_PROVIDER=openai_compatible`, `EMBEDDING_MODEL`, `EMBEDDING_API_KEY`, and `EMBEDDING_BASE_URL`; output must be 384-dimensional for the current schema. PostgreSQL uses lexical/full-text and pgvector retrieval. Text remains lexically retrievable if provider embeddings fail. For scanned pages set `OCR_ENABLED=true`; the backend image includes Tesseract. OCR has not been verified on representative scans here. DOCX references use logical page 1 because pagination requires a layout engine.

Regulatory sources can be entered and reviewed by administrators, but the database starts empty. Source ingestion does not fetch or checksum the official source document. An admin must manually verify all metadata and clause text against the official publication before approval. This is provenance workflow infrastructure, not legal validation.

Details, environment settings, storage limits and known constraints are in [Document processing](docs/DOCUMENT_PROCESSING.md).

## Project assistant (Phase 3B)

The project details page includes persistent MineSage AI conversations. Replies use authorized project passages and, for regulatory questions, approved `admin_reviewed` or `source_verified` entries. Citations are built and validated by the backend and include the uploaded filename, immutable version, page range, heading and supporting excerpt. The interface can open an extracted cited page. `admin_reviewed` content is not independently source-verified or authoritative law.

Configure an LLM provider in the backend `.env`; never use `NEXT_PUBLIC_*` for a key:

```dotenv
LLM_PROVIDER=gemini                 # or openai_compatible
LLM_MODEL=<provider-model-name>
LLM_API_KEY=<provider-api-key>
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta  # Gemini
# OpenAI-compatible APIs use the provider's /v1 base URL.
LLM_TEMPERATURE=0.1
LLM_MAX_OUTPUT_TOKENS=1400
LLM_TIMEOUT_SECONDS=45
ASSISTANT_TOP_K=6
ASSISTANT_CONTEXT_CHARS=18000
```

For semantic document retrieval, also configure a provider compatible with the fixed 384-dimensional pgvector schema:

```dotenv
EMBEDDING_PROVIDER=gemini             # or openai_compatible
EMBEDDING_MODEL=gemini-embedding-001
EMBEDDING_API_KEY=<embedding-api-key>
EMBEDDING_BASE_URL=https://generativelanguage.googleapis.com/v1beta
EMBEDDING_DIMENSIONS=384
```

LLM and embedding settings are independent. `EMBEDDING_PROVIDER=local_hash` is a deterministic feature-hash fallback, not semantic AI. Vectors are filtered by exact model name and dimension. Changing the configured embedding model does not reinterpret existing vectors; upload a new immutable version after configuring semantic embeddings to generate compatible vectors. Existing versions and hash vectors remain intact. Workers receive embedding credentials but not the LLM key.

Restart services and apply migrations without removing volumes:

```powershell
docker compose up --build -d api worker web
docker compose exec api alembic upgrade head
docker compose exec api alembic current
```

Open a project, upload a PDF/DOCX, wait for processing, then open **Ask MineSage AI**. If no supporting evidence is found, it abstains. Missing/invalid provider setup produces a clear error. Water-balance demand/supply values found in cited passages are reconciled with backend arithmetic independent of the LLM.

For Gemini, create a key at [Google AI Studio](https://aistudio.google.com/apikey), then run `.\scripts\set-gemini-key.ps1` in PowerShell. It prompts with hidden input and updates only the Gemini variables in `.env`; the key is not displayed. Restart the API and test a question in a project with a completed document. Automated provider tests mock HTTP; no live LLM API call is claimed until an actual provider response is confirmed in PROJECT_STATUS.md.

## Railway Free deployment

Deployment preparation, service layout, required Railway variable references,
health checks, storage and Free-plan constraints are documented in
[docs/RAILWAY_DEPLOYMENT.md](docs/RAILWAY_DEPLOYMENT.md). Current preparation is
not a live deployment. Railway needs a connected Git source, generated service
domains, a private Bucket and backend-only secrets. The prepared deployment
uses PostgreSQL, private S3-compatible document storage and inline processing;
local Compose continues to use Redis/Celery.

## Phase 3B.1 live acceptance status

The supplied synthetic limestone plan was uploaded through the running authenticated document API into two separate projects. Both copies completed processing with 16 extracted pages, 43 chunks and 43 local-hash embeddings. Live PostgreSQL retrieval found the expected plan pages for nine tested topics, and the Project A search returned no passages when constrained to Project B's document ID. The actual page 9 water tables now produce a deterministic 85 KLD versus 105 KLD comparison with a cited 20 KLD arithmetic difference. These checks do not include a generated LLM answer.

The current local runtime has `LLM_PROVIDER=none`, no configured model/key, and `EMBEDDING_PROVIDER=local_hash`. The actual assistant endpoint correctly returns `503 llm_not_configured`; no real LLM request, hallucination test, or model citation accuracy claim has been made. To enable the provider adapter, set the following in the backend `.env` and restart the API. Keep the API key private and out of `NEXT_PUBLIC_*` variables.

```dotenv
LLM_PROVIDER=gemini                 # or openai_compatible
LLM_MODEL=<provider-model-name>
LLM_API_KEY=<provider-api-key>
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta  # Gemini
```

For an OpenAI-compatible endpoint, set `LLM_BASE_URL` to that provider's `/v1` API base. Then apply/recheck the existing database migration and restart the API without removing volumes:

```powershell
docker compose up --build -d api
docker compose exec api alembic upgrade head
docker compose exec api alembic current
```

Ask the assistant questions supported by a processed project plan and inspect every claim against its cited page. Also ask about approvals or details absent from the plan; it should state that the document does not provide evidence. Live-provider credentials, model behavior, page-level claim entailment and a full browser journey remain to be verified. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for the exact checks already run and the remaining acceptance items.

## Host development

Backend (Python 3.12 recommended):

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql+psycopg://minesage:minesage@localhost:5432/minesage"
$env:SECRET_KEY = "use-a-long-local-development-secret"
alembic upgrade head
uvicorn app.main:app --reload
```

Frontend, in a second terminal:

```powershell
cd frontend
npm install
$env:NEXT_PUBLIC_API_URL = "http://localhost:8000/api/v1"
npm run dev
```

For a connected host workflow, start only the data services with `docker compose up -d db redis` (requires Docker Desktop running).

## Test and quality commands

```powershell
cd backend; .\.venv\Scripts\python -m pytest
cd ..\frontend; npm test; npm run typecheck; npm run lint; npm run build
```

Backend tests use isolated SQLite databases for fast endpoint tests. Production/local application persistence uses PostgreSQL. Compose builds use Python 3.12; host tests on Python 3.11 are useful checks but do not replace a container run.

## Documentation

- [Architecture](ARCHITECTURE.md)
- [Project status](PROJECT_STATUS.md)
- [API endpoints](docs/API_DOCUMENTATION.md)
- [Database schema](docs/DATABASE_SCHEMA.md)
- [Document processing](docs/DOCUMENT_PROCESSING.md)
- [Testing](docs/TESTING.md)
- [Deployment](docs/DEPLOYMENT.md)
- [.env.example](.env.example)
