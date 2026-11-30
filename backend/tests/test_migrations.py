import importlib.util
import io
import re
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations


INITIAL_MIGRATION = Path(__file__).parents[1] / "migrations" / "versions" / "0001_initial.py"
SPEC = importlib.util.spec_from_file_location("minesage_0001_initial", INITIAL_MIGRATION)
assert SPEC and SPEC.loader
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def render_postgresql(operation):
    output = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql",
        opts={"as_sql": True, "output_buffer": output},
    )
    with Operations.context(context):
        operation()
    return output.getvalue()


def test_initial_migration_creates_and_drops_user_role_once():
    upgrade_sql = render_postgresql(MIGRATION.upgrade)
    downgrade_sql = render_postgresql(MIGRATION.downgrade)

    assert len(re.findall(r"CREATE TYPE user_role AS ENUM", upgrade_sql)) == 1
    assert re.search(r"CREATE TABLE users\s*\(.*?role user_role NOT NULL", upgrade_sql, re.S)
    assert len(re.findall(r"DROP TYPE user_role", downgrade_sql)) == 1
