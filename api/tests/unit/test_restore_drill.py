"""The practice restore must never reach any database but the test one."""

import alembic.command
import pytest
from alembic.config import Config
from sqlalchemy.engine import make_url

from tests import restore_drill


def test_migrations_are_given_the_test_database_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, str] = {}

    def upgrade(config: object, target: str) -> None:
        assert isinstance(config, Config)
        seen.update(config.attributes, target=target)

    monkeypatch.setattr(alembic.command, "upgrade", upgrade)
    owner = make_url("postgresql+psycopg://owner:secret@127.0.0.1:5433/nxtrole_test")

    restore_drill.migrate(owner)

    assert seen == {
        "database_url": "postgresql+psycopg://owner:secret@127.0.0.1:5433/nxtrole_test",
        "target": "head",
    }
