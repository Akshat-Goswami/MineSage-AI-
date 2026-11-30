# MineSage AI database schema

Alembic migration `0001_initial` enables PostgreSQL's `vector` extension and creates:

- `organizations`: UUID, name and timestamps.
- `users`: unique email, Argon2 password hash, one of `mining_company`, `technical_reviewer`, `admin`, active flag, organization foreign key, timestamps.
- `projects`: organization and owner foreign keys, mine/location/mineral/description, status, timestamps.
- `project_members`: project/user composite primary key and membership role.
- `refresh_tokens`: only SHA-256 token digest, user foreign key, expiry and revocation timestamp.
- `audit_logs`: organization, actor, action, resource, details and creation timestamp.

Organization/owner relationships are enforced with foreign keys. API writes use the authenticated user's organization and ID; clients cannot submit owner or organization IDs. Indexes cover user email/organization, project organization/creation, member lookup, refresh-token user, and audit organization/time.

The email uniqueness index is unique (rather than a second redundant unique constraint plus ordinary index). Audit rows contain action/resource identifiers and limited role-transition metadata; passwords, raw tokens, and credentials are never stored in audit details.

`project_members` currently has no same-organization composite foreign key. There is no membership-management API in Phase 1, and backend project retrieval remains constrained by the user's organization. Add a database-level tenant constraint before exposing membership creation or invitation workflows.

Revision `0007_authorization_boundaries` enforces tenant consistency for project owners and members using composite organization foreign keys. It adds `organization_id` to memberships (backfilled from each project) and refuses upgrade if any historical owner/member belongs to another organization; it does not silently delete or rewrite those rows. It also adds `platform_administrators`, a separate explicit platform-wide grant. The existing `admin` role means organization administrator only. Use the operator command documented in README to grant/revoke platform privileges.

## Phase 2 revisions

`0002_document_intelligence` adds:

- `documents`: organization/project composite FK, owner, title/category/status and timestamps.
- `document_versions`: immutable numbered versions, original filename/MIME/size/SHA-256 and version-specific processing state.
- `stored_files`: opaque storage key, one per version.
- `processing_jobs`: unique `(document_version_id, pipeline_version)`, retries, state and error classification.
- `extracted_pages` and `document_elements`: page-level text/method/OCR metadata; normalized text/heading/table/bounding-box elements. Revision `0006` stores heading depth for DOCX hierarchy.
- `document_chunks`: chunk number, organization/project/document/version, source page range, sections, element identifiers and extraction methods; scoped lookup, organization-consistent composite FKs and PostgreSQL GIN full-text indexes.
- `document_chunk_elements` (revision `0004`): normalized chunk-to-element provenance links, preserving ordering and cascading on source cleanup.
- `embeddings`: pgvector 384 dimensions plus model identifier, uniqueness by chunk/model and cosine index.
- `regulatory_documents`, `regulatory_versions`, `regulatory_provisions`, and `regulatory_approvals`: separate official-source metadata, version/effective dates, supersession, provision provenance and admin approval history. Manual approval is `admin_reviewed`; it does not mean independent source verification. Existing legacy `verified` rows are relabeled without deleting the records.

The migration adds the project `(id, organization_id)` unique key so document/project ownership is enforced by a composite FK. Document versions and chunks reference their parent scope. `0003_processing_task_lease` adds the Celery task ID used for safe worker-loss redelivery. `0005_chunk_tenant_constraints` enforces that chunk organization/project references match both its document and project. `0006_document_heading_levels` stores normalized heading depth. These migrations were generated as PostgreSQL offline SQL only in this environment; no live PostgreSQL schema was applied or checked.

Local originals live in the configured filesystem root, keyed by a generated random value. The shared Compose `documents_data` volume is mounted into API and worker. It is not a DB BLOB; DB backups must be paired with storage-volume backups.

Apply using `docker compose exec api alembic upgrade head`; inspect applied revision with `alembic current`. Generate future revisions from `backend` with `alembic revision --autogenerate -m "message"`, then review the result.
