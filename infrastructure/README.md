# Infrastructure

The root `compose.yaml` is the single source of truth for local Docker Compose startup. It builds `backend/Dockerfile` and `frontend/Dockerfile` and starts the application with PostgreSQL/pgvector and Redis. See [deployment documentation](../docs/DEPLOYMENT.md).
