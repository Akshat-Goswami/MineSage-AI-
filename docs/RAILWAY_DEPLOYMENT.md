# Railway Free deployment preparation

This guide prepares the current app for Railway. It does **not** claim the app has
been deployed. Deployment needs a Railway account/project and a Git repository
connected to that project; neither is currently available from this workspace.

## Free plan limits and design

The proposed layout uses three Railway services: Next.js frontend, FastAPI API,
and PostgreSQL. PostgreSQL is the only service attached to Railway's 0.5 GB
persistent volume. Uploaded files use a private Railway Bucket (S3 API), not a
container filesystem. The API uses the existing processing task body in inline
mode and runs interrupted queued jobs at startup. Local Docker Compose continues
to use Redis and Celery. The Railway arrangement preserves upload, extraction,
chunking and embedding paths, but inline work has less isolation and throughput
than a separately supervised worker; deploy one API replica and keep uploads
within the configured limits.

Railway Free includes $1/month of resource credits and services may sleep after
inactivity. Free is suitable for a low-traffic demo, not dependable always-on
service. The credit can be exhausted; check usage before public testing. Do not
upgrade to a paid plan or enable paid resources without explicit authorization.
Review current [Railway Free plan limits](https://docs.railway.com/pricing/free-plan).

## Prerequisites and source setup

1. Create a private Git repository containing only the project files. Do not
   publish `.env`, local databases, backups, PDFs, or unrelated personal files.
2. Push the intended branch and connect it to a Railway project.
3. Create three services from that same repository. Set service root directories
   to `backend`, `frontend`, and Railway's PostgreSQL service respectively.
4. For the backend and frontend, select the repository Dockerfile configuration
   in the root directory (`Dockerfile`); the corresponding `railway.toml` files
   declare Docker builds and health checks.
5. Generate the backend and frontend Railway domains. Build the frontend only
   after the backend domain is known, since `NEXT_PUBLIC_API_URL` is compiled
   into the Next.js bundle.

## Backend variables

Set these in the Railway backend service. Use Railway variable references, not
copied credentials, for service-provided values:

```text
DATABASE_URL=${{Postgres.DATABASE_URL}}
ENVIRONMENT=production
SECRET_KEY=<new unique random value, at least 32 characters>
FRONTEND_ORIGIN=https://<frontend-domain>
COOKIE_SECURE=true
TASK_DISPATCH_MODE=inline
STORAGE_BACKEND=s3
S3_ENDPOINT_URL=${{Bucket.ENDPOINT}}
S3_BUCKET=${{Bucket.BUCKET}}
S3_ACCESS_KEY_ID=${{Bucket.ACCESS_KEY_ID}}
S3_SECRET_ACCESS_KEY=${{Bucket.SECRET_ACCESS_KEY}}
S3_REGION=${{Bucket.REGION}}
S3_ADDRESSING_STYLE=virtual
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.8-flash
LLM_API_KEY=<secret variable set in Railway dashboard>
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta
```

Replace `Postgres` and `Bucket` in the Railway reference expressions with the
actual service names. Create a private Bucket first and use its generated
variables. Keep `LLM_API_KEY`, `SECRET_KEY`, bucket credentials, and database
credentials on the backend only. `DATABASE_URL` accepts Railway's standard
`postgres://` and `postgresql://` forms and normalizes them to psycopg 3.

Do not add a Redis service to this three-service Free layout. Set
`TASK_DISPATCH_MODE=inline` only on Railway; leave the local `.env` at `celery`.
The API applies Alembic migrations before serving. A failed migration prevents
the API from starting and is visible in deployment logs.

## Frontend variables

Set this build variable on the frontend service before its first build:

```text
NEXT_PUBLIC_API_URL=https://<backend-domain>/api/v1
```

This URL is public by design. Never place API credentials in a `NEXT_PUBLIC_`
variable. Redeploy the frontend after changing it.

## Local verification before deployment

The existing Compose volumes are preserved by these commands:

```powershell
Copy-Item .env.example .env   # only if .env does not already exist
docker compose config
docker compose up --build -d
docker compose ps
Invoke-RestMethod http://localhost:8000/health/ready
Invoke-WebRequest http://localhost:3000 -UseBasicParsing
docker compose exec api alembic current
```

Expected: database readiness reports `ready`, frontend returns HTTP 200, and
Alembic reports the current head migration. Do not run `docker compose down -v`;
that deletes local database and document volumes. Local full test commands are
in the main README.

## Data and operations

Before migrating real data, take and validate a PostgreSQL backup and copy
uploaded originals into the private Bucket using a separately reviewed transfer
procedure. The current local DB and file storage are not automatically copied to
Railway. Check database and Bucket usage against Free limits before upload.
Schedule an external backup: Railway's attached volume is persistence, not a
backup. Confirm migrations, login, one document upload/processing run, assistant
citations, restart behavior, and sleep/wake behavior after deployment. Avoid
posting deployment logs that may contain user data.

## Current state

Deployment configuration is prepared, but no Railway deployment/runtime check
has run. This workspace has no Git metadata/remote and no Railway CLI login. A
user must connect the intended repository in Railway, create the service domains
and private Bucket, enter secrets in Railway's variable dashboard, then run the
deployment checks above plus the application acceptance workflow.
