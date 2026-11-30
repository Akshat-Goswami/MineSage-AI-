# Local and production deployment

## Local

Copy `.env.example` to `.env`, replace the placeholder with a unique random `SECRET_KEY` of at least 32 characters and replace development database credentials, then run `docker compose up --build`. The API rejects a short or placeholder signing key at startup. Compose starts pgvector PostgreSQL, Redis, FastAPI, Celery worker, and Next.js on an internal bridge network and publishes only web/API ports. Database, Redis and uploaded development files use persistent named volumes. The worker and API share file storage. Alembic migrations run before API startup. `OCR_ENABLED=true` selects installed Tesseract in the backend image; OCR remains unverified in this environment. Local hash embeddings need no provider credential; configure an API-compatible provider only if desired.

## Production direction

Build frontend and backend images independently. Deploy the frontend and Python 3.12 API to the chosen hosting platform, use managed PostgreSQL with pgvector and managed Redis, and inject connection strings/secrets through the platform secret manager. Configure HTTPS, `COOKIE_SECURE=true`, restrictive `FRONTEND_ORIGIN`, and a stable public `NEXT_PUBLIC_API_URL` at frontend build time. Back up PostgreSQL and apply reviewed migrations as a release step. Production proxy/TLS, object storage, antivirus scanning, worker operations/scaling, and cloud deployment manifests are not complete; this Compose configuration is a development stack, not production hardening.
