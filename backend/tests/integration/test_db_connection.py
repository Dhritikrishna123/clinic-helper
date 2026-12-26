import os

import pytest
from sqlalchemy import create_engine, text

from app.infrastructure.database import check_db_connection


@pytest.mark.integration
def test_disposable_postgres_connection() -> None:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set; local PostgreSQL/Docker is not running.")

    engine = create_engine(url, pool_pre_ping=True)
    try:
        assert check_db_connection(engine) is True
        with engine.connect() as conn:
            version = conn.execute(text("SHOW server_version")).scalar_one()
            assert isinstance(version, str) and len(version) > 0
    finally:
        engine.dispose()
