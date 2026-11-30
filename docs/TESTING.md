# MineSage AI testing

## Backend

Run `python -m pytest` from `backend/`. The tests cover password hashing, signing-key validation, access-token expiry, refresh rotation/replay/logout, cookie flags, auth/project/role-change audit records, invalid/unauthorized requests, registration role-escalation prevention, role-sensitive project CRUD, cross-organization list/detail/update/archive/membership isolation, null validation, and dashboard metrics. API endpoint tests use SQLite in memory and replace the database dependency; they do not require a provider key or running Postgres.

## Frontend

From `frontend/` run `npm test`, `npm run typecheck`, `npm run lint`, and `npm run build`. Component tests cover login/register, dashboard data and loading/error rendering, project form submission/failure, and project listing. `npm audit` is also part of the verification gate.

## Integrated stack

Run `docker compose up --build`, then register a user in the browser and create a project. Verify the dashboard count changes, project detail/edit/archive, and sign out. Compose startup applies Alembic migrations. This workflow requires Docker Desktop's Linux engine and is not exercised when that engine is unavailable.

## Phase 2 document tests

Backend tests also cover PDF/DOCX extraction (including a test table), page/chunk provenance, file signature and archive validation, organization-scoped document access, real Celery task-body execution against the test fixture, duplicate delivery, persisted page/chunk/vector records, lexical results when vector generation fails, and the admin-only regulatory approval gate. Frontend tests cover document list loading/empty states and upload validation/submission. Run the same backend and frontend commands above.

The endpoint fixture is in-memory SQLite. It does not stand in for PostgreSQL GIN/pgvector behavior, Redis brokering or Docker worker recovery. `alembic upgrade head --sql` validates PostgreSQL SQL generation only. Those integrations remain pending until executed with the Docker Compose stack.
