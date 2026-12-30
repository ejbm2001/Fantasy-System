import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError


def test_sportsbook_migration_creates_append_only_market_history(tmp_path, monkeypatch):
    database_path = tmp_path / "sportsbook-market.db"
    database_url = f"sqlite:///{database_path}"
    monkeypatch.setenv("DATABASE_URL", database_url)

    from app.core.config import get_settings

    get_settings.cache_clear()
    config = Config("alembic.ini")
    command.upgrade(config, "head")

    engine = create_engine(database_url)
    assert "sportsbook_market_snapshots" in set(inspect(engine).get_table_names())
    with engine.begin() as connection:
        connection.execute(
            text("""
                INSERT INTO sportsbook_market_snapshots (
                    id, game_id, season, week, home_team, away_team, provider,
                    sportsbook, source_record_id, phase, retrieved_at, kickoff_at,
                    snapshot_sha256, snapshot, created_at
                ) VALUES (
                    'market-test', 'game-2026-16', 2026, 16, 'BUF', 'KC',
                    'synthetic-provider', 'Synthetic Book', 'market-record-1',
                    'current', '2026-12-18T14:00:00+00:00',
                    '2026-12-18T18:00:00+00:00', 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
                    '{}', '2026-12-18T14:00:00+00:00'
                )
            """)
        )
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(
                text("UPDATE sportsbook_market_snapshots SET sportsbook='Changed' WHERE id='market-test'")
            )
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(
                text("DELETE FROM sportsbook_market_snapshots WHERE id='market-test'")
            )

    command.downgrade(config, "base")
    assert "sportsbook_market_snapshots" not in set(inspect(engine).get_table_names())
    engine.dispose()
    get_settings.cache_clear()
