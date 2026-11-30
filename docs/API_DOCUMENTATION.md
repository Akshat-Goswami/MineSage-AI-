# MineSage AI API

Base path: `/api/v1`. Interactive OpenAPI: `/docs`.

## Authentication

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/register` | Create organization + mining_company user; returns short-lived bearer token and sets HttpOnly refresh cookie |
| POST | `/auth/login` | Verify password and issue token pair |
| POST | `/auth/refresh` | Rotate refresh cookie and issue a fresh bearer token |
| POST | `/auth/logout` | Revoke current refresh token and clear cookie |
| GET | `/auth/me` | Return authenticated user and organization |

Refresh cookie: `minesage_refresh`; HttpOnly, SameSite=Lax, scoped to `/api/v1/auth`, Secure according to `COOKIE_SECURE`. Access token is sent as `Authorization: Bearer <token>` and is held in frontend memory only. Registration cannot set roles. A trusted operator assigns organization roles with `docker compose exec api python -m scripts.set_user_role <email> <technical_reviewer|admin>`; `admin` is organization-scoped. Platform-wide access is a separate grant using `docker compose exec api python -m scripts.set_platform_admin <email> grant --operator <ticket-or-operator>` (or `revoke`). There is no public role mutation endpoint. Reuse of a rotated/revoked refresh token is rejected and revokes all active refresh tokens for that user. Access JWTs remain valid until their short expiry; logout revokes refresh state only.

## Projects and dashboard

| Method | Path | Purpose |
|---|---|---|
| GET | `/projects?include_archived=false&limit=50&offset=0` | List projects visible to caller |
| POST | `/projects` | Create project in caller organization |
| GET | `/projects/{project_id}` | Get project, 404 outside caller organization |
| PATCH | `/projects/{project_id}` | Update (owner, reviewer, or admin) |
| POST | `/projects/{project_id}/archive` | Archive (owner or admin) |
| DELETE | `/projects/{project_id}` | Permanently delete (admin only) |
| GET | `/dashboard/stats` | Project and active document counts plus real audit activity; unimplemented scrutiny metrics are null |

`POST /projects` fields: `name`, `mine_name`, `location`, `mineral_type`, optional `description`. IDs are UUIDs. Required project fields cannot be set to null in PATCH; description may be cleared with null. Project create/update/archive/delete operations append organization-scoped audit records. Successful registration, login, refresh, logout, refresh-token reuse detection, and operator role changes are also logged without credentials or token material.

## Automated scrutiny (migration 0009)

| Method | Path | Purpose |
|---|---|---|
| POST | `/projects/{project_id}/scrutiny` | Run a comparative scrutiny over 1–4 completed document versions; body has `version_ids` and `document_type` (`mining_plan`, `mine_closure_plan`, or `combined`) |
| GET | `/projects/{project_id}/scrutiny` | List the 50 most recent project scrutiny runs and their results |
| GET | `/projects/{project_id}/scrutiny/{run_id}` | Read one project-scoped run |

The workflow coordinates distinct document-analysis, regulatory-research, compliance-scrutiny, and technical-evaluation structured LLM roles. All selected versions are authorized against the requested project before retrieval. Regulatory retrieval uses only approved `admin_reviewed` or `source_verified` entries and labels the verification state. A candidate with a mandatory non-compliance, partial compliance, or insufficient-information finding is blocked from recommendation. Output is preliminary and requires qualified human review. This initial implementation runs the agents synchronously and requires a configured Gemini or OpenAI-compatible provider; provider-backed acceptance is still pending.

## Health

`GET /health` is a process liveness response. `GET /health/ready` tests database connectivity and returns safe status only.

Organization administrators and technical reviewers are restricted to their own organization. Project owners have owner permissions. Same-organization project members can read; `editor` and `reviewer` memberships can update/upload/retry, while `viewer` is read-only. Regular users see only owned/member projects. Explicit platform administrators can access across organizations and are granted only through the operator command. Cross-organization IDs return 404. Composite foreign keys enforce that project owners and membership rows match the project organization.

## Documents and versions (Phase 2)

All routes below require authentication and are under `/api/v1`. Project upload/list/search routes require the project to be in the caller's organization. Document ID routes resolve the document within that same organization and return 404 when it is outside scope. Project owners can upload/archive; technical reviewers can upload; admin role can operate on projects in its organization. There is no public storage-key route.

| Method | Path | Purpose |
|---|---|---|
| POST | `/projects/{project_id}/documents` | Multipart upload: `file`, `title`, optional `category`; returns 202 plus version and processing job IDs |
| GET | `/projects/{project_id}/documents` | List active project documents with latest version/status |
| GET | `/documents/{document_id}` | Document details and version history |
| POST | `/documents/{document_id}/versions` | Multipart immutable revision upload; returns 202 |
| GET | `/documents/{document_id}/versions/{version_id}/status` | Per-version processing status and safe error code |
| GET | `/documents/{document_id}/versions/{version_id}/pages` | Extracted page text and extraction method |
| GET | `/documents/{document_id}/versions/{version_id}/original` | Authorized original file stream |
| POST | `/documents/{document_id}/versions/{version_id}/retry` | Retry eligible failed/partial job (202) |
| POST | `/documents/{document_id}/archive` | Archive a project document |
| GET | `/projects/{project_id}/documents/search?q=...&limit=10` | Organization/project-scoped hybrid passage search |

Supported types are PDF and DOCX; the server checks extension, declared MIME where available, signatures/package structure and byte limit. Upload response status begins at `queued`; processing runs asynchronously through Redis/Celery. Versions are immutable. Status values include `queued`, `processing`, `completed`, `partially_processed`, and `failed`. A partial version means extracted text is retained but OCR or embeddings need work. API error codes are not internal exception strings.

Search result passages return `document_id`, document name, `version_id`, `chunk_id`, page range, section path, excerpt, extraction method, source filename and SHA-256. PostgreSQL executes full-text and pgvector ranking; if vector generation is unavailable the lexical path can still return source chunks.

## Regulatory source foundation

| Method | Path | Purpose |
|---|---|---|
| GET | `/admin/regulatory-sources` | Admin review queue with version and approval states |
| POST | `/admin/regulatory-sources` | Admin enters a source/version and provision text; status starts unverified/pending |
| GET | `/admin/regulatory-sources/{source_id}` | Admin views immutable source version history |
| POST | `/admin/regulatory-sources/{version_id}/approve` | Admin records approval after manual comparison to the official publication |
| GET | `/regulatory/provisions/search?q=...` | Retrieve only verified and approved provisions, separately from project evidence |

Global source management is platform-administrator-only. New versions may name `source_id` and `supersedes_version_id`. Regulatory intake does not fetch the URL or retain the original source binary. Manual approval is labeled `admin_reviewed`, not independently verified; search returns `authoritative: false`. `source_verified` is reserved for a future evidence-backed workflow. Existing `verified` rows are migrated to `admin_reviewed` without deleting content. The database starts empty; no provision is supplied by the application, and admin approval is not a legal validation service.

## Project assistant (Phase 3B)

All endpoints require authentication and are project-authorized through the backend. A conversation is private to its owner, even when another user can access the project. Client requests cannot submit assistant messages or citations; the backend creates those after retrieval and provider validation. Foreign project or conversation IDs return 404.

| Method | Path | Purpose |
|---|---|---|
| POST | `/projects/{project_id}/assistant/conversations` | Create an owner-private project conversation |
| GET | `/projects/{project_id}/assistant/conversations` | List the current user's conversations in the project |
| GET | `/projects/{project_id}/assistant/conversations/{conversation_id}` | Retrieve owner-scoped history and citations |
| PATCH | `/projects/{project_id}/assistant/conversations/{conversation_id}` | Rename the conversation |
| DELETE | `/projects/{project_id}/assistant/conversations/{conversation_id}` | Delete conversation and messages |
| POST | `/projects/{project_id}/assistant/conversations/{conversation_id}/messages` | Retrieve scoped evidence, call configured provider and persist validated response |

Message input is limited to 4,000 characters and 10 requests per user per minute. Replies are preliminary, include only citations returned by project retrieval, and may abstain when evidence is absent. Provider errors use safe codes; credentials and prompt content are not written to audit logs. Configure `LLM_PROVIDER`, `LLM_MODEL`, and `LLM_API_KEY` in the backend environment. Automated tests mock provider HTTP; live external-provider behavior is not verified unless explicitly stated in `PROJECT_STATUS.md`.

If the provider is unset, the message endpoint returns HTTP 503 with `detail.code = "llm_not_configured"` and instructions naming the missing backend variables. Credential rejection, provider rate limiting, transient outage, timeout, and malformed model output have distinct safe error codes. Gemini uses the `x-goog-api-key` request header; provider keys are not sent in URLs.
