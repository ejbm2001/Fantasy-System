from fastapi import Depends, FastAPI

from app.core.config import get_settings
from app.schemas.health import HealthResponse
from app.schemas.identity import AuthenticatedUser
from app.services.auth import get_authenticated_user
from app.services.data_integrity import INTEGRITY_POLICY_VERSION

settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Evidence-led fantasy football decision support.",
)


@app.get("/health", response_model=HealthResponse, tags=["operations"])
def health_check() -> HealthResponse:
    """Process-level health only; external providers are not checked."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.app_env,
        integrity_policy_version=INTEGRITY_POLICY_VERSION,
    )


@app.get("/", tags=["operations"])
def root() -> dict[str, str]:
    return {"service": settings.app_name, "health": "/health"}


@app.get("/v1/me", response_model=AuthenticatedUser, tags=["identity"])
def get_current_user(
    user: AuthenticatedUser = Depends(get_authenticated_user),
) -> AuthenticatedUser:
    """Return identity from a verified token; callers cannot choose their owner ID."""
    return user
