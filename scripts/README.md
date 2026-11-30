# Development scripts

Phase 1 has no extra bootstrap dependencies. Use the root PowerShell commands in `README.md` for Compose startup and test runs. To assign an account role, use the operator-only backend command `docker compose exec api python -m scripts.set_user_role <email> <role>`.
