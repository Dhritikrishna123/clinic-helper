"""SD03 guardrails. Never write a database during unit tests."""

import pytest
from scripts.seed_demo import validate_dev_database_url


@pytest.mark.parametrize(
    "target",
    [
        "remote.example:5432/clinic_dev",
        "localhost/clinic_test",
        "localhost/clinic_dev?host=remote.example",
        "127.0.0.1/clinic_dev#override",
        "localhost/clinic_dev_extra",
    ],
)
def test_sd03_reject_non_demo_or_override(target: str) -> None:
    with pytest.raises(SystemExit):
        validate_dev_database_url("postgresql+psycopg://" + target)


def test_sd03_accept_local_demo() -> None:
    validate_dev_database_url("postgresql+psycopg://127.0.0.1:5432/clinic_dev")
