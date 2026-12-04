from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from dna.config import settings
from dna.database import Base, engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Development convenience only. Production must use versioned migrations.
    if settings.environment == "development":
        Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "dna-api"}


@app.get("/ready")
def readiness() -> dict[str, str]:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready", "database": "connected"}
