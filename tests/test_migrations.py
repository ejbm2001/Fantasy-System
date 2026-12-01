from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_migrations_upgrade_and_downgrade(tmp_path, monkeypatch):
    database_path = tmp_path / "migration-test.db"
    database_url = f"sqlite:///{database_path}"
    monkeypatch.setenv("DATABASE_URL", database_url)

    from app.core.config import get_settings

    get_settings.cache_clear()
    config = Config("alembic.ini")
    command.upgrade(config, "head")

    engine = create_engine(database_url)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {
        "alembic_version",
        "evidence_records",
        "player_identity_crosswalk",
        "evidence_conflicts",
        "source_registry",
        "nfl_players",
        "league_profiles",
    }.issubset(tables)
    evidence_indexes = {index["name"]: index for index in inspector.get_indexes("evidence_records")}
    assert evidence_indexes["uq_evidence_provider_record_scope"]["unique"] is True
    assert evidence_indexes["uq_evidence_provider_record_scope"]["column_names"] == [
        "provider", "provider_record_id", "entity_type", "entity_id", "category"
    ]

    command.downgrade(config, "base")
    remaining = set(inspect(engine).get_table_names())
    assert "evidence_records" not in remaining
    assert "league_profiles" not in remaining
    engine.dispose()
    get_settings.cache_clear()
