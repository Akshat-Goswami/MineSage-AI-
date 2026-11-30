from app.core.config import Settings


def test_railway_postgres_urls_are_normalized_for_psycopg():
    assert Settings(database_url="postgres://user:pass@host:5432/db", _env_file=None).database_url == (
        "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert Settings(database_url="postgresql://user:pass@host:5432/db", _env_file=None).database_url == (
        "postgresql+psycopg://user:pass@host:5432/db"
    )


def test_psycopg_database_url_is_preserved():
    url = "postgresql+psycopg://user:pass@host:5432/db"
    assert Settings(database_url=url, _env_file=None).database_url == url
