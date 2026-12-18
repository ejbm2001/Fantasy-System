"""PostgreSQL acceptance check for append-only sportsbook market history."""

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import MetaData, create_engine, delete, insert, text, update
from sqlalchemy.exc import DBAPIError

DATABASE_URL = os.getenv("DNA_POSTGRES_TEST_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="requires the dedicated PostgreSQL acceptance database",
)


def test_postgres_sportsbook_market_observations_are_append_only():
    engine = create_engine(DATABASE_URL)
    metadata = MetaData()
    metadata.reflect(bind=engine, only=["sportsbook_market_snapshots"])
    table = metadata.tables["sportsbook_market_snapshots"]
    now = datetime.now(UTC)
    row_id = str(uuid4())
    with engine.begin() as connection:
        trigger_names = set(
            connection.scalars(
                text("""
                    SELECT trg.tgname
                    FROM pg_trigger AS trg
                    JOIN pg_class AS tbl ON tbl.oid = trg.tgrelid
                    WHERE NOT trg.tgisinternal
                      AND tbl.relname = 'sportsbook_market_snapshots'
                """)
            ).all()
        )
        assert trigger_names == {"dna_sportsbook_market_snapshots_immutable"}
        connection.execute(
            insert(table).values(
                id=row_id,
                game_id=f"postgres-game-{row_id}",
                season=2026,
                week=16,
                home_team="BUF",
                away_team="KC",
                provider="postgres-test",
                sportsbook="Synthetic Book",
                source_record_id=f"postgres-market-{row_id}",
                phase="current",
                retrieved_at=now,
                kickoff_at=now + timedelta(hours=3),
                snapshot_sha256="a" * 64,
                snapshot={"game_total_points": 48.5, "home_spread": -3.5},
                created_at=now,
            )
        )
    with engine.connect() as connection:
        transaction = connection.begin()
        with pytest.raises(DBAPIError):
            with connection.begin_nested():
                connection.execute(
                    update(table).where(table.c.id == row_id).values(sportsbook="Changed")
                )
        with pytest.raises(DBAPIError):
            with connection.begin_nested():
                connection.execute(delete(table).where(table.c.id == row_id))
        transaction.rollback()
    engine.dispose()
