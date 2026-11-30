"""Railway API entry point: migrate the attached PostgreSQL database, then serve."""
import os
import subprocess
import sys

import uvicorn


def main() -> None:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
