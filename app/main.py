import hmac
from datetime import UTC, date, datetime

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings, secret_value
from app.db.models import OAuthTokenRow, SourceRegistryRow
from app.db.predictions import PredictionOutcomeRow, PredictionRow, StartSitDecisionRow, WaiverDecisionRow
from app.db.repositories import get_league_profile
from app.db.session import get_db_session
from app.schemas.health import HealthResponse
from app.schemas.identity import AuthenticatedUser
from app.schemas.prediction import PredictionCaptureCreate, PredictionOutcomeCreate, YahooDisconnectRequest
from app.schemas.league import LeagueProfileResponse
from app.schemas.start_sit import StartSitDecisionCreate, StartSitDecisionCreated, StartSitOutcomeCreate, StartSitOutcomeCreated, LineupOverrideCreate, LineupOverrideCreated
from app.schemas.waiver import (
    WaiverDecisionCreate,
    WaiverDecisionCreated,
    WaiverOutcomeCreate,
    WaiverOutcomeCreated,
)
from app.services.accuracy_reports import (
    projection_accuracy_report,
    ranking_accuracy_report,
)
from app.services.auth import get_authenticated_user
from app.services.data_integrity import INTEGRITY_POLICY_VERSION
from app.services.decision_engine import (
    ScoringFormat,
    StartSitComparisonInput,
)
from app.services.decision_gate import GateStatus, evaluate_persisted_player_evidence
from app.services.oauth_state import InvalidOAuthState
from app.services.oauth_token_vault import (
    TokenVaultUnavailable,
    load_oauth_tokens,
    revoke_oauth_tokens,
)
from app.services.projection_evidence import load_verified_player_projection
from app.services.prediction_ledger import record_prediction
from app.services.verified_outcome_capture import capture_prediction_outcome_from_evidence, capture_start_sit_outcome_from_evidence
from app.services.orchestrator import orchestrate_start_sit_comparison as compare_start_sit, orchestrate_scenarios as analyze_start_sit_scenarios
from app.services.recommendation_explanation import build_recommendation_explanation
from app.services.lineup_override import record_lineup_override
from app.services.roster_eligibility import (
    evaluate_lineup_eligibility,
    is_lineup_slot_configured,
    persist_authenticated_yahoo_roster,
    evaluate_waiver_transaction,
)
from app.services.scenario_engine import (
    ScenarioDecisionInput,
    build_projection_uncertainty_scenarios,
)
from app.services.scenario_evidence import load_candidate_evidence_for_player
from app.services.sportsdataio_api import SportsDataIOError
from app.services.sportsdataio_ingestion import sync_sportsdataio_nfl
from app.services.sportsdataio_registry import ensure_sportsdataio_source
from app.services.start_sit_accuracy import (
    record_start_sit_decision,
    record_start_sit_outcome,
    start_sit_accuracy_report,
)
from app.services.waiver_accuracy import (
    record_waiver_decision,
    record_waiver_outcome,
    waiver_accuracy_report,
)
from app.services.yahoo_api import (
    YahooAPIError,
    fetch_yahoo_league,
    fetch_yahoo_league_teams,
    fetch_yahoo_league_scoreboard,
    fetch_yahoo_free_agents,
    fetch_yahoo_team_roster,
    fetch_yahoo_user_leagues,
    fetch_yahoo_user_teams,
)
from app.services.yahoo_import import (
    extract_yahoo_league_refs,
    extract_yahoo_user_team_ids,
    extract_yahoo_free_agent_refs,
)
from app.services.yahoo_league_import import import_yahoo_league_snapshot
from app.services.yahoo_league_reconciliation import reconcile_yahoo_league_profile
from app.services.yahoo_free_agent_ingestion import ingest_yahoo_free_agents
from app.services.yahoo_oauth import (
    YahooOAuthError,
    build_yahoo_authorization_url,
    complete_yahoo_oauth_callback,
    consume_denied_yahoo_authorization,
    refresh_yahoo_access_token,
)
from app.services.yahoo_roster import parse_yahoo_roster_players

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


@app.post("/v1/operations/sportsdataio/source/register", tags=["operations"])
def register_sportsdataio_source(
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Register the provider as disabled; enabling it remains a separate operator action."""
    expected_key = secret_value(settings.dna_operations_key)
    if not expected_key:
        raise HTTPException(
            status_code=503,
            detail="Operations sync is not configured",
        )
    if not operations_key or not hmac.compare_digest(operations_key, expected_key):
        raise HTTPException(status_code=403, detail="Operations authorization failed")
    try:
        source = ensure_sportsdataio_source(session)
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Existing SportsDataIO source registration requires review",
        ) from exc
    return {
        "provider": source.provider_key,
        "enabled": source.enabled,
        "supported_categories": source.supported_categories,
        "note": "Registration does not enable the source or validate a provider subscription.",
    }


@app.post("/v1/operations/sportsdataio/source/enable", tags=["operations"])
def enable_sportsdataio_source(
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Explicitly enable the provider after an operator configures a subscription key."""
    expected_key = secret_value(settings.dna_operations_key)
    if not expected_key:
        raise HTTPException(status_code=503, detail="Operations sync is not configured")
    if not operations_key or not hmac.compare_digest(operations_key, expected_key):
        raise HTTPException(status_code=403, detail="Operations authorization failed")
    if not secret_value(settings.sportsdataio_api_key):
        raise HTTPException(status_code=503, detail="SportsDataIO API key is not configured")
    try:
        source = ensure_sportsdataio_source(session)
        source.enabled = True
        source.authority_notes = (
            "SportsDataIO NFL provider explicitly enabled by an authenticated operator. "
            "Provider subscription entitlement is still verified by the first feed request."
        )
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Existing SportsDataIO source registration requires review",
        ) from exc
    return {
        "provider": source.provider_key,
        "enabled": source.enabled,
        "note": "Provider access is not confirmed until a real NFL feed request succeeds.",
    }


@app.post("/v1/operations/sportsdataio/source/disable", tags=["operations"])
def disable_sportsdataio_source(
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Disable SportsDataIO evidence ingestion immediately."""
    expected_key = secret_value(settings.dna_operations_key)
    if not expected_key:
        raise HTTPException(status_code=503, detail="Operations sync is not configured")
    if not operations_key or not hmac.compare_digest(operations_key, expected_key):
        raise HTTPException(status_code=403, detail="Operations authorization failed")
    source = session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == "sportsdataio")
    )
    if source is None:
        return {"provider": "sportsdataio", "enabled": False, "status": "not_registered"}
    source.enabled = False
    session.commit()
    return {"provider": source.provider_key, "enabled": False}


@app.post("/v1/operations/sportsdataio/nfl/sync", tags=["operations"])
def run_sportsdataio_nfl_sync(
    season: str = Query(pattern=r"^\d{4}(REG|PRE|POST)$"),
    week: int = Query(ge=0, le=18),
    transaction_date: date = Query(),
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Run one bounded NFL feed batch; never expose this to ordinary fantasy users."""
    expected_key = secret_value(settings.dna_operations_key)
    if not expected_key:
        raise HTTPException(
            status_code=503,
            detail="Operations sync is not configured",
        )
    if not operations_key or not hmac.compare_digest(operations_key, expected_key):
        raise HTTPException(status_code=403, detail="Operations authorization failed")
    try:
        result = sync_sportsdataio_nfl(
            session,
            settings=settings,
            season=season,
            week=week,
            transaction_date=transaction_date,
        )
        session.commit()
    except PermissionError as exc:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="SportsDataIO source is not enabled or authorized",
        ) from exc
    except (SportsDataIOError, RuntimeError, ValueError) as exc:
        session.rollback()
        raise HTTPException(
            status_code=502,
            detail="NFL provider sync failed; no partial batch was committed",
        ) from exc
    return result


@app.get("/v1/me", response_model=AuthenticatedUser, tags=["identity"])
def get_current_user(
    user: AuthenticatedUser = Depends(get_authenticated_user),
) -> AuthenticatedUser:
    """Return identity from a verified token; callers cannot choose their owner ID."""
    return user


@app.get("/v1/oauth/yahoo/authorize", tags=["oauth"])
def start_yahoo_authorization(
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> RedirectResponse:
    """Start Yahoo's server-side consent flow for the authenticated D.N.A. tenant."""
    try:
        authorization_url = build_yahoo_authorization_url(
            session,
            owner_id=user.user_id,
            settings=settings,
        )
        session.commit()
    except (YahooOAuthError, TokenVaultUnavailable, ValueError) as exc:
        session.rollback()
        raise HTTPException(status_code=503, detail="Yahoo OAuth is not safely configured") from exc
    return RedirectResponse(authorization_url, status_code=302)


@app.post("/v1/oauth/yahoo/disconnect", tags=["oauth"])
def disconnect_yahoo_account(
    payload: YahooDisconnectRequest,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Revoke only the selected Yahoo identity owned by the authenticated tenant."""
    try:
        revoked = revoke_oauth_tokens(
            session,
            owner_id=user.user_id,
            provider="yahoo",
            provider_user_id=payload.provider_user_id,
        )
        session.commit()
    except (TokenVaultUnavailable, ValueError) as exc:
        session.rollback()
        raise HTTPException(
            status_code=503,
            detail="Yahoo connection could not be safely disconnected",
        ) from exc
    return {
        "provider": "yahoo",
        "status": "disconnected" if revoked else "not_connected",
    }


@app.get("/v1/oauth/yahoo/callback", tags=["oauth"])
def finish_yahoo_authorization(
    state: str = Query(min_length=20, max_length=256),
    code: str | None = Query(default=None, min_length=1, max_length=4096),
    error: str | None = Query(default=None, max_length=128),
    session: Session = Depends(get_db_session),
) -> dict[str, str]:
    """Complete Yahoo OAuth using the one-time state capability bound to the initiating tenant."""
    if error:
        try:
            consume_denied_yahoo_authorization(session, state=state, settings=settings)
        except (InvalidOAuthState, YahooOAuthError, TokenVaultUnavailable, ValueError) as exc:
            session.rollback()
            raise HTTPException(
                status_code=400,
                detail="Yahoo authorization response was invalid",
            ) from exc
        raise HTTPException(status_code=400, detail="Yahoo authorization was not granted")

    if not code:
        raise HTTPException(status_code=400, detail="Yahoo authorization code is missing")
    try:
        complete_yahoo_oauth_callback(
            session,
            state=state,
            code=code,
            settings=settings,
        )
        session.commit()
    except InvalidOAuthState as exc:
        session.rollback()
        raise HTTPException(
            status_code=400,
            detail="Yahoo authorization state is invalid or expired",
        ) from exc
    except (YahooOAuthError, TokenVaultUnavailable, ValueError) as exc:
        session.rollback()
        raise HTTPException(
            status_code=502,
            detail="Yahoo authorization could not be completed",
        ) from exc
    return {"provider": "yahoo", "status": "connected"}


@app.post("/v1/yahoo/leagues/import", tags=["leagues"])
def import_authenticated_yahoo_leagues(
    game_key: str = Query(default="nfl", min_length=1, max_length=12),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Discover and import only leagues/teams returned for this authenticated Yahoo user."""
    token_rows = list(
        session.scalars(
            select(OAuthTokenRow).where(
                OAuthTokenRow.owner_id == user.user_id,
                OAuthTokenRow.provider == "yahoo",
            )
        ).all()
    )
    if not token_rows:
        raise HTTPException(status_code=409, detail="Yahoo account is not connected")
    if len(token_rows) != 1:
        raise HTTPException(
            status_code=409,
            detail="Multiple Yahoo accounts are connected; account selection is required",
        )
    provider_user_id = token_rows[0].provider_user_id
    try:
        tokens = load_oauth_tokens(
            session,
            owner_id=user.user_id,
            provider="yahoo",
            provider_user_id=provider_user_id,
        )
        if tokens is None:
            raise HTTPException(status_code=409, detail="Yahoo account is not connected")
        expires_at = tokens.get("expires_at")
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at is not None and expires_at <= datetime.now(UTC):
            tokens = refresh_yahoo_access_token(
                session,
                owner_id=user.user_id,
                provider_user_id=provider_user_id,
                settings=settings,
            )
            session.commit()
        league_payload = fetch_yahoo_user_leagues(tokens["access_token"], game_key=game_key)
        team_payload = fetch_yahoo_user_teams(tokens["access_token"], game_key=game_key)
        league_refs = extract_yahoo_league_refs(league_payload)
        team_ids = extract_yahoo_user_team_ids(team_payload)
        imported = []
        for league_ref in league_refs:
            league_key = league_ref["league_key"]
            league_id = league_ref["league_id"]
            settings_payload = fetch_yahoo_league(tokens["access_token"], league_key)
            profile = import_yahoo_league_snapshot(
                session,
                owner_id=user.user_id,
                provider_user_id=provider_user_id,
                payload=settings_payload,
                retrieved_at=datetime.now(UTC),
                provider_team_id=team_ids.get(league_id),
            )
            imported.append(
                {
                    "league_id": profile.provider_league_id,
                    "name": league_ref["name"],
                    "season": profile.season,
                    "team_id": profile.provider_team_id,
                    "verification_state": profile.verification_state,
                    "configuration_hash": profile.configuration_hash,
                }
            )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                "Yahoo league import conflicted with another update; "
                "refresh the league list and retry"
            ),
        ) from exc
    except YahooAPIError as exc:
        session.rollback()
        message = str(exc)
        safe_detail = (
            message
            if message.startswith(
                (
                    "Yahoo Fantasy Sports API access is not approved",
                    "Yahoo rejected the access token",
                )
            )
            else "Yahoo league discovery or import failed; no unverified data was promoted"
        )
        raise HTTPException(status_code=502, detail=safe_detail) from exc
    except (YahooOAuthError, TokenVaultUnavailable, ValueError) as exc:
        session.rollback()
        raise HTTPException(
            status_code=502,
            detail="Yahoo league discovery or import failed; no unverified data was promoted",
        ) from exc
    return {
        "provider": "yahoo",
        "provider_user_id": provider_user_id,
        "game_key": game_key,
        "imported_count": len(imported),
        "leagues": imported,
        "verification_state": "partial",
        "note": (
            "League settings are imported as partial until all required truth fields are verified."
        ),
    }


@app.get(
    "/v1/leagues/{provider}/{league_id}",
    response_model=LeagueProfileResponse,
    tags=["leagues"],
)
def read_league_profile(
    provider: str,
    league_id: str,
    season: int = Query(ge=2000, le=2100),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> LeagueProfileResponse:
    """Read only the authenticated user's league profile; caller-supplied owner IDs are ignored."""
    profile = get_league_profile(
        session,
        owner_id=user.user_id,
        provider=provider,
        provider_league_id=league_id,
        season=season,
    )
    if profile is None:
        raise HTTPException(status_code=404, detail="League profile not found")
    return LeagueProfileResponse(
        provider=profile.provider,
        provider_league_id=profile.provider_league_id,
        provider_team_id=profile.provider_team_id,
        season=profile.season,
        configuration=profile.configuration,
        configuration_hash=profile.configuration_hash,
        verification_state=profile.verification_state,
        retrieved_at=profile.retrieved_at,
    )


@app.get("/v1/leagues/yahoo/{league_id}/roster", tags=["leagues"])
def read_yahoo_team_roster(
    league_id: str,
    game_key: str = Query(min_length=1, max_length=12),
    season: int = Query(ge=2000, le=2100),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Read the authenticated tenant's Yahoo roster using its encrypted OAuth token."""
    profile = get_league_profile(
        session,
        owner_id=user.user_id,
        provider="yahoo",
        provider_league_id=league_id,
        season=season,
    )
    if profile is None:
        raise HTTPException(status_code=404, detail="Yahoo league profile not found")
    if not profile.provider_team_id:
        raise HTTPException(
            status_code=409,
            detail="Yahoo team ID is missing from the league profile",
        )

    tokens = load_oauth_tokens(
        session,
        owner_id=user.user_id,
        provider="yahoo",
        provider_user_id=profile.provider_user_id,
    )
    if tokens is None:
        raise HTTPException(status_code=409, detail="Yahoo account is not connected")
    now = datetime.now(UTC)
    expires_at = tokens.get("expires_at")
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at is not None and expires_at <= now:
        try:
            tokens = refresh_yahoo_access_token(
                session,
                owner_id=user.user_id,
                provider_user_id=profile.provider_user_id,
                settings=settings,
            )
            session.commit()
        except (YahooOAuthError, TokenVaultUnavailable, ValueError) as exc:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail=(
                    "Yahoo access token expired and could not be refreshed; reconnect the account"
                ),
            ) from exc

    league_key = f"{game_key}.l.{league_id}"
    try:
        provider_payload = fetch_yahoo_team_roster(
            tokens["access_token"],
            league_key,
            profile.provider_team_id,
        )
        players = parse_yahoo_roster_players(session, provider_payload)
        retrieved_at = datetime.now(UTC)
        persisted = persist_authenticated_yahoo_roster(
            session,
            owner_id=user.user_id,
            profile=profile,
            players=players,
            retrieved_at=retrieved_at,
        )
        session.commit()
    except LookupError as exc:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Yahoo roster contains player IDs without canonical crosswalks",
        ) from exc
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail="Yahoo roster data failed validation") from exc
    except YahooAPIError as exc:
        session.rollback()
        message = str(exc)
        safe_detail = (
            message
            if message.startswith(
                (
                    "Yahoo Fantasy Sports API access is not approved",
                    "Yahoo rejected the access token",
                )
            )
            else "Yahoo roster request failed"
        )
        raise HTTPException(status_code=502, detail=safe_detail) from exc

    persisted_by_player = {row.canonical_player_id: row for row in persisted}
    response_players = []
    for player in players:
        record = persisted_by_player[player.canonical_player_id]
        response_player = player.model_dump()
        response_player["eligibility_state"] = record.verification_state
        response_players.append(response_player)
    all_eligibility_verified = bool(response_players) and all(
        player["eligibility_state"] == "verified" for player in response_players
    )
    return {
        "provider": "yahoo",
        "league_id": profile.provider_league_id,
        "team_id": profile.provider_team_id,
        "retrieved_at": retrieved_at,
        "roster_identity_state": "canonical_crosswalk_resolved",
        "eligibility_state": "verified" if all_eligibility_verified else "partial",
        "players": response_players,
    }


@app.post("/v1/predictions/projections", tags=["predictions"])
def capture_verified_projection(
    payload: PredictionCaptureCreate,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Capture a server-resolved, source-verified projection before kickoff."""
    profile = get_league_profile(
        session,
        owner_id=user.user_id,
        provider=payload.provider,
        provider_league_id=payload.league_id,
        season=payload.season,
    )
    if profile is None or profile.verification_state != "verified":
        raise HTTPException(
            status_code=409,
            detail="A verified league truth profile is required before prediction capture",
        )
    if profile.configuration_hash != payload.league_configuration_hash:
        raise HTTPException(
            status_code=409,
            detail="League configuration changed; refresh league truth before prediction capture",
        )
    configured_format = (
        profile.configuration.get("scoring_format")
        if isinstance(profile.configuration, dict)
        else None
    )
    if configured_format != payload.scoring_format:
        raise HTTPException(
            status_code=409,
            detail="The requested scoring format is not verified by the league profile",
        )
    issued_at = datetime.now(UTC)
    try:
        projection = load_verified_player_projection(
            session,
            player_id=payload.subject_id,
            season=payload.season,
            week=payload.week,
            season_type=payload.season_type,
            scoring_format=payload.scoring_format,
            now=issued_at,
        )
        if projection.kickoff_at is None:
            raise HTTPException(
                status_code=409,
                detail="Verified projection evidence does not include authoritative kickoff time",
            )
        if issued_at >= projection.kickoff_at:
            raise HTTPException(
                status_code=409,
                detail="Projection evidence is for a game that has already kicked off",
            )
        row = record_prediction(
            session,
            owner_id=user.user_id,
            prediction_key=payload.prediction_key,
            league_id=payload.league_id,
            season=payload.season,
            week=payload.week,
            season_type=payload.season_type,
            subject_type="player",
            subject_id=payload.subject_id,
            position=payload.position,
            prediction_type="projection",
            scoring_format=payload.scoring_format,
            predicted_value=projection.projected_points,
            confidence=payload.confidence,
            model_version=payload.model_version,
            evidence_snapshot={
                "source": projection.source,
                "source_record_id": projection.source_record_id,
                "retrieved_at": projection.retrieved_at.isoformat(),
                "standard_deviation": projection.standard_deviation,
                "scoring_format": payload.scoring_format,
                "league_configuration_hash": profile.configuration_hash,
            },
            issued_at=issued_at,
            lock_at=projection.kickoff_at,
            kickoff_at=projection.kickoff_at,
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Prediction key already exists for this account",
        ) from exc
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "prediction_id": row.id,
        "prediction_digest": row.prediction_digest,
        "predicted_value": row.predicted_value,
        "source": projection.source,
        "source_record_id": projection.source_record_id,
        "retrieved_at": projection.retrieved_at,
        "issued_at": row.issued_at,
        "lock_at": projection.kickoff_at,
        "kickoff_at": projection.kickoff_at,
        "status": "captured_pre_kickoff",
    }


@app.get("/v1/predictions", tags=["predictions"])
def list_predictions(
    season: int = Query(ge=2000, le=2100),
    week: int | None = Query(default=None, ge=1, le=22),
    league_id: str | None = Query(default=None, min_length=1, max_length=160),
    limit: int = Query(default=50, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """List only the authenticated tenant's immutable prediction snapshots."""
    statement = (
        select(PredictionRow, PredictionOutcomeRow)
        .outerjoin(
            PredictionOutcomeRow,
            PredictionOutcomeRow.prediction_id == PredictionRow.id,
        )
        .where(PredictionRow.owner_id == user.user_id, PredictionRow.season == season)
        .order_by(PredictionRow.issued_at.desc(), PredictionRow.id)
        .limit(limit)
    )
    if week is not None:
        statement = statement.where(PredictionRow.week == week)
    if league_id is not None:
        statement = statement.where(PredictionRow.league_id == league_id)
    rows = session.execute(statement).all()
    return {
        "count": len(rows),
        "predictions": [
            {
                "prediction_id": prediction.id,
                "league_id": prediction.league_id,
                "season": prediction.season,
                "week": prediction.week,
                "season_type": prediction.season_type,
                "subject_type": prediction.subject_type,
                "subject_id": prediction.subject_id,
                "position": prediction.position,
                "prediction_type": prediction.prediction_type,
                "scoring_format": prediction.scoring_format,
                "predicted_value": prediction.predicted_value,
                "confidence": prediction.confidence,
                "model_version": prediction.model_version,
                "evidence_snapshot": prediction.evidence_snapshot,
                "prediction_digest": prediction.prediction_digest,
                "issued_at": prediction.issued_at,
                "lock_at": prediction.lock_at,
                "kickoff_at": prediction.kickoff_at,
                "outcome": (
                    {
                        "actual_value": outcome.actual_value,
                        "actual_source": outcome.actual_source,
                        "source_record_id": outcome.source_record_id,
                        "retrieved_at": outcome.retrieved_at,
                        "scored_at": outcome.scored_at,
                    }
                    if outcome is not None
                    else None
                ),
            }
            for prediction, outcome in rows
        ],
    }


@app.get("/v1/predictions/{prediction_id}", tags=["predictions"])
def read_prediction(
    prediction_id: str,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Read one prediction and optional outcome without disclosing other tenants."""
    row = session.scalar(
        select(PredictionRow).where(
            PredictionRow.id == prediction_id,
            PredictionRow.owner_id == user.user_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Prediction not found")
    outcome = session.scalar(
        select(PredictionOutcomeRow).where(
            PredictionOutcomeRow.prediction_id == row.id,
        )
    )
    return {
        "prediction_id": row.id,
        "league_id": row.league_id,
        "season": row.season,
        "week": row.week,
        "season_type": row.season_type,
        "subject_type": row.subject_type,
        "subject_id": row.subject_id,
        "position": row.position,
        "prediction_type": row.prediction_type,
        "scoring_format": row.scoring_format,
        "predicted_value": row.predicted_value,
        "confidence": row.confidence,
        "model_version": row.model_version,
        "evidence_snapshot": row.evidence_snapshot,
        "prediction_digest": row.prediction_digest,
        "issued_at": row.issued_at,
        "lock_at": row.lock_at,
        "kickoff_at": row.kickoff_at,
        "outcome": (
            {
                "actual_value": outcome.actual_value,
                "actual_source": outcome.actual_source,
                "source_record_id": outcome.source_record_id,
                "retrieved_at": outcome.retrieved_at,
                "scored_at": outcome.scored_at,
            }
            if outcome is not None
            else None
        ),
    }


@app.get("/v1/accuracy/projections", tags=["accuracy"])
def read_projection_accuracy(
    season: int = Query(ge=2000, le=2100),
    week: int | None = Query(default=None, ge=1, le=22),
    season_type: str = Query(default="REG", pattern="^(REG|POST)$"),
    league_id: str | None = Query(default=None, min_length=1, max_length=160),
    position: str | None = Query(default=None, min_length=1, max_length=8),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Return only the authenticated user's scored projection accuracy."""
    return projection_accuracy_report(
        session,
        owner_id=user.user_id,
        season=season,
        week=week,
        season_type=season_type,
        league_id=league_id,
        position=position,
    )


@app.get("/v1/accuracy/rankings", tags=["accuracy"])
def read_ranking_accuracy(
    season: int = Query(ge=2000, le=2100),
    week: int | None = Query(default=None, ge=1, le=22),
    season_type: str = Query(default="REG", pattern="^(REG|POST)$"),
    league_id: str | None = Query(default=None, min_length=1, max_length=160),
    position: str | None = Query(default=None, min_length=1, max_length=8),
    top_k: int = Query(default=5, ge=1, le=25),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Return authenticated-tenant ranking correlation and top-k hit rate."""
    return ranking_accuracy_report(
        session,
        owner_id=user.user_id,
        season=season,
        week=week,
        season_type=season_type,
        league_id=league_id,
        position=position,
        top_k=top_k,
    )


@app.post(
    "/v1/decisions/start-sit",
    response_model=StartSitDecisionCreated,
    tags=["decisions"],
)
def create_start_sit_decision(
    payload: StartSitDecisionCreate,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> StartSitDecisionCreated:
    """Capture the recommendation and eligible alternative before lineup lock."""
    profile = get_league_profile(
        session,
        owner_id=user.user_id,
        provider=payload.provider,
        provider_league_id=payload.league_id,
        season=payload.season,
    )
    if profile is None or profile.verification_state != "verified":
        raise HTTPException(
            status_code=409,
            detail="A verified league truth profile is required before start/sit capture",
        )
    if profile.configuration_hash != payload.league_configuration_hash:
        raise HTTPException(
            status_code=409,
            detail=(
                "League configuration changed; refresh league truth before capturing this decision"
            ),
        )
    if not is_lineup_slot_configured(profile.configuration, payload.lineup_slot):
        raise HTTPException(
            status_code=409,
            detail="Requested lineup slot is not configured in verified league settings",
        )
    if payload.explanation.recommendation_type != "start_sit":
        raise HTTPException(
            status_code=422,
            detail="start/sit capture requires a start_sit explanation",
        )
    eligibility_results = evaluate_lineup_eligibility(
        session,
        owner_id=user.user_id,
        provider=payload.provider,
        league_id=payload.league_id,
        season=payload.season,
        player_ids=[payload.recommended_player_id, payload.alternative_player_id],
        lineup_slot=payload.lineup_slot,
    )
    blocked_eligibility = {
        player_id: result["reasons"]
        for player_id, result in eligibility_results.items()
        if result["status"] == "block"
    }
    if blocked_eligibility:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Server-verified roster eligibility blocked start/sit capture",
                "blocked_players": blocked_eligibility,
            },
        )
    try:
        scenario_evidence = {
            player_id: load_candidate_evidence_for_player(
                session,
                player_id=player_id,
            )
            for player_id in [
                payload.recommended_player_id,
                payload.alternative_player_id,
            ]
        }
    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    "Scenario evidence gate requires current verified usage, availability, "
                    "opponent and defense evidence"
                ),
                "reason": str(exc),
            },
        ) from exc
    safety_results = evaluate_persisted_player_evidence(
        session,
        [payload.recommended_player_id, payload.alternative_player_id],
    )
    blocked_players = {
        player_id: result.reasons
        for player_id, result in safety_results.items()
        if result.status == GateStatus.BLOCK
    }
    if blocked_players:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Decision Safety Gate blocked start/sit capture",
                "blocked_players": blocked_players,
            },
        )
    explanation_report = build_recommendation_explanation(payload.explanation)
    if explanation_report["decision_status"] != "ready_for_human_review":
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Recommendation explanation is incomplete",
                "missing_categories": explanation_report["coverage"]["missing_categories"],
                "stale_categories": explanation_report["coverage"]["stale_categories"],
            },
        )

    # The request's projected points, confidence, model version and preferred-player
    # designation are untrusted. Rebuild both projections from authorized persisted
    # evidence, then let the server choose the preferred candidate.
    configured_scoring = profile.configuration.get("scoring_format") or profile.configuration.get(
        "scoring", {}
    ).get("format")
    if not configured_scoring:
        raise HTTPException(
            status_code=409,
            detail="League scoring format has not been authoritatively reconciled",
        )
    try:
        scoring_format = ScoringFormat(str(configured_scoring).lower())
    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail="League scoring format is unsupported or requires custom-scoring review",
        ) from exc
    if payload.scoring_format.lower() != scoring_format.value:
        raise HTTPException(
            status_code=409,
            detail="Request scoring format does not match verified league settings",
        )

    checked_at = datetime.now(UTC)
    try:
        candidate_a = load_verified_player_projection(
            session,
            player_id=payload.recommended_player_id,
            season=payload.season,
            week=payload.week,
            season_type=payload.season_type,
            scoring_format=scoring_format,
            now=checked_at,
        )
        candidate_b = load_verified_player_projection(
            session,
            player_id=payload.alternative_player_id,
            season=payload.season,
            week=payload.week,
            season_type=payload.season_type,
            scoring_format=scoring_format,
            now=checked_at,
        )
        league_retrieved_at = profile.retrieved_at
        if league_retrieved_at.tzinfo is None or league_retrieved_at.utcoffset() is None:
            league_retrieved_at = league_retrieved_at.replace(tzinfo=UTC)
        comparison = compare_start_sit(
            StartSitComparisonInput(
                league_id=profile.provider_league_id,
                league_configuration_hash=profile.configuration_hash,
                league_truth_verified=True,
                league_truth_retrieved_at=league_retrieved_at,
                scoring_format=scoring_format,
                lineup_slot=payload.lineup_slot,
                recommended_candidate=candidate_a,
                alternative_candidate=candidate_b,
                recommended_eligibility_verified=True,
                alternative_eligibility_verified=True,
                decision_gate_passed=all(
                    result.status == GateStatus.ALLOW for result in safety_results.values()
                ),
                lock_at=payload.lock_at,
                recommended_kickoff_at=payload.recommended_kickoff_at,
                alternative_kickoff_at=payload.alternative_kickoff_at,
            ),
            now=checked_at,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Server-side projection comparison could not safely run",
                "reason": str(exc),
            },
        ) from exc

    scenario_analysis = None
    if candidate_a.standard_deviation is not None and candidate_b.standard_deviation is not None:
        try:
            scenario_input = ScenarioDecisionInput(
                league_id=profile.provider_league_id,
                league_configuration_hash=profile.configuration_hash,
                league_truth_verified=True,
                league_truth_retrieved_at=league_retrieved_at,
                scoring_format=scoring_format.value,
                lineup_slot=payload.lineup_slot,
                recommended_player_id=candidate_a.player_id,
                alternative_player_id=candidate_b.player_id,
                recommended_eligibility_verified=True,
                alternative_eligibility_verified=True,
                evidence_gate_passed=all(
                    result.status == GateStatus.ALLOW for result in safety_results.values()
                ),
                candidate_evidence=list(scenario_evidence.values()),
                pair_scenarios=build_projection_uncertainty_scenarios(
                    recommended_player_id=candidate_a.player_id,
                    recommended_points=candidate_a.projected_points,
                    recommended_standard_deviation=candidate_a.standard_deviation,
                    alternative_player_id=candidate_b.player_id,
                    alternative_points=candidate_b.projected_points,
                    alternative_standard_deviation=candidate_b.standard_deviation,
                ),
                lock_at=payload.lock_at,
                recommended_kickoff_at=payload.recommended_kickoff_at,
                alternative_kickoff_at=payload.alternative_kickoff_at,
            )
            scenario_analysis = analyze_start_sit_scenarios(
                scenario_input,
                now=checked_at,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Projection scenario analysis could not safely run",
                    "reason": str(exc),
                },
            ) from exc
    preferred_id = (
        scenario_analysis["preferred_player_id"]
        if scenario_analysis is not None
        else comparison["preferred_player_id"]
    )
    if preferred_id is None:
        raise HTTPException(
            status_code=409,
            detail="Candidates have equal projected value; no automatic preference was selected",
        )
    if preferred_id == payload.recommended_player_id:
        selected_projection, alternative_projection = candidate_a, candidate_b
        selected_kickoff, alternative_kickoff = (
            payload.recommended_kickoff_at,
            payload.alternative_kickoff_at,
        )
    else:
        selected_projection, alternative_projection = candidate_b, candidate_a
        selected_kickoff, alternative_kickoff = (
            payload.alternative_kickoff_at,
            payload.recommended_kickoff_at,
        )

    try:
        decision_payload = payload.model_dump(
            mode="json", exclude={"provider", "explanation", "evidence_snapshot"}
        )
        decision_payload.update(
            {
                "recommended_player_id": selected_projection.player_id,
                "alternative_player_id": alternative_projection.player_id,
                "recommended_projected_points": selected_projection.projected_points,
                "alternative_projected_points": alternative_projection.projected_points,
                "recommended_eligibility_verified": True,
                "alternative_eligibility_verified": True,
                "recommended_position": eligibility_results[selected_projection.player_id][
                    "verified_position"
                ],
                "alternative_position": eligibility_results[alternative_projection.player_id][
                    "verified_position"
                ],
                "recommended_kickoff_at": selected_kickoff.isoformat(),
                "alternative_kickoff_at": alternative_kickoff.isoformat(),
                "confidence": None,
                "model_version": comparison["model_version"],
            }
        )
        decision_payload["roster_snapshot"] = {
            "source": "authenticated_yahoo_roster",
            "league_id": profile.provider_league_id,
            "season": profile.season,
            "players": eligibility_results,
        }
        decision_payload["recommended_eligibility_verified"] = True
        decision_payload["alternative_eligibility_verified"] = True
        decision_payload["evidence_snapshot"] = {
            "roster_eligibility": eligibility_results,
            "recommendation_explanation": explanation_report,
            "decision_safety_gate": {
                player_id: result.model_dump(mode="json")
                for player_id, result in safety_results.items()
            },
            "scenario_evidence": {
                player_id: result.model_dump(mode="json")
                for player_id, result in scenario_evidence.items()
            },
            "server_generated_projection_comparison": comparison,
            "projection_evidence": {
                selected_projection.player_id: selected_projection.model_dump(mode="json"),
                alternative_projection.player_id: alternative_projection.model_dump(mode="json"),
            },
            "scenario_analysis": scenario_analysis,
            "scenario_analysis_status": (
                "projection_uncertainty_scenarios_generated_uncalibrated"
                if scenario_analysis is not None
                else "projection_uncertainty_unavailable_scenario_analysis_withheld"
            ),
            "scenario_generation_assumptions": (
                {
                    "method": "bounded_two_point_projection_envelope",
                    "candidate_outcomes_assumed_independent": True,
                    "candidate_correlation": "unknown_not_estimated",
                    "context_evidence_role": (
                        "freshness_and_safety_gates_plus_provenance; "
                        "does_not_adjust_projection_points_or_probabilities"
                    ),
                    "probabilities_calibrated": False,
                    "team_win_probability": "not_generated_without_lineup_level_scenarios",
                }
                if scenario_analysis is not None
                else None
            ),
        }
        decision = record_start_sit_decision(
            session,
            owner_id=user.user_id,
            issued_at=checked_at,
            league_truth_verified=True,
            **decision_payload,
        )
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return StartSitDecisionCreated(
        decision_id=decision.id,
        decision_digest=decision.decision_digest,
        status="captured_pre_kickoff",
        explanation_report=explanation_report,
    )


@app.get("/v1/accuracy/start-sit", tags=["accuracy"])
def read_start_sit_accuracy(
    season: int = Query(ge=2000, le=2100),
    week: int | None = Query(default=None, ge=1, le=22),
    season_type: str = Query(default="REG", pattern="^(REG|POST)$"),
    league_id: str | None = Query(default=None, min_length=1, max_length=160),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Return paired start/sit decision accuracy for the authenticated tenant."""
    return start_sit_accuracy_report(
        session,
        owner_id=user.user_id,
        season=season,
        week=week,
        season_type=season_type,
        league_id=league_id,
    )


@app.post(
    "/v1/decisions/waiver",
    response_model=WaiverDecisionCreated,
    tags=["decisions"],
)
def create_waiver_decision(
    payload: WaiverDecisionCreate,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> WaiverDecisionCreated:
    """Capture a tenant-bound add/drop recommendation before waiver processing."""
    profile = get_league_profile(
        session,
        owner_id=user.user_id,
        provider=payload.provider,
        provider_league_id=payload.league_id,
        season=payload.season,
    )
    if profile is None or profile.verification_state != "verified":
        raise HTTPException(
            status_code=409,
            detail="A verified league truth profile is required before waiver capture",
        )
    if profile.configuration_hash != payload.league_configuration_hash:
        raise HTTPException(
            status_code=409,
            detail="League configuration changed; refresh league truth before waiver capture",
        )
    if payload.explanation.recommendation_type != "waiver":
        raise HTTPException(
            status_code=422,
            detail="waiver capture requires a waiver explanation",
        )
    transaction_eligibility = evaluate_waiver_transaction(
        session,
        owner_id=user.user_id,
        league_id=payload.league_id,
        season=payload.season,
        add_player_id=payload.add_player_id,
        drop_player_id=payload.drop_player_id,
    )
    if not transaction_eligibility["eligible"]:
        raise HTTPException(
            status_code=409,
            detail={"message":"Yahoo roster/free-agent gate blocked waiver capture",
                    "reasons":transaction_eligibility["reasons"]},
        )
    safety_results = evaluate_persisted_player_evidence(
        session,
        [payload.add_player_id, payload.drop_player_id],
    )
    blocked_players = {
        player_id: result.reasons
        for player_id, result in safety_results.items()
        if result.status == GateStatus.BLOCK
    }
    if blocked_players:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Decision Safety Gate blocked waiver capture",
                "blocked_players": blocked_players,
            },
        )
    explanation_report = build_recommendation_explanation(payload.explanation)
    if explanation_report["decision_status"] != "ready_for_human_review":
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Recommendation explanation is incomplete",
                "missing_categories": explanation_report["coverage"]["missing_categories"],
                "stale_categories": explanation_report["coverage"]["stale_categories"],
            },
        )
    try:
        decision_payload = payload.model_dump(
            mode="json", exclude={"provider", "explanation", "evidence_snapshot"}
        )
        decision_payload["evidence_snapshot"] = {
            "recommendation_explanation": explanation_report,
            "decision_safety_gate": {
                player_id: result.model_dump(mode="json")
                for player_id, result in safety_results.items()
            },
        }
        decision = record_waiver_decision(
            session,
            owner_id=user.user_id,
            issued_at=datetime.now(UTC),
            **decision_payload,
        )
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return WaiverDecisionCreated(
        decision_id=decision.id,
        decision_digest=decision.decision_digest,
        status="captured_pre_waiver_deadline",
        explanation_report=explanation_report,
    )


@app.post(
    "/v1/decisions/waiver/{decision_id}/outcomes",
    response_model=WaiverOutcomeCreated,
    tags=["decisions"],
)
def create_waiver_outcome(
    decision_id: str,
    payload: WaiverOutcomeCreate,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
) -> WaiverOutcomeCreated:
    """Record an acquisition result or immutable add/drop value at a horizon."""
    expected_key = secret_value(settings.dna_operations_key)
    if not expected_key:
        raise HTTPException(status_code=503, detail="Outcome ingestion is not configured")
    if not operations_key or not hmac.compare_digest(operations_key, expected_key):
        raise HTTPException(status_code=403, detail="Outcome ingestion authorization failed")

    decision = session.get(WaiverDecisionRow, decision_id)
    if decision is None or decision.owner_id != user.user_id:
        raise HTTPException(status_code=404, detail="Waiver decision not found")
    try:
        outcome = record_waiver_outcome(
            session,
            owner_id=user.user_id,
            decision_id=decision_id,
            scored_at=datetime.now(UTC),
            **payload.model_dump(),
        )
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return WaiverOutcomeCreated(outcome_id=outcome.id, status="recorded_immutable")


@app.get("/v1/accuracy/waivers", tags=["accuracy"])
def read_waiver_accuracy(
    season: int = Query(ge=2000, le=2100),
    week: int | None = Query(default=None, ge=1, le=22),
    league_id: str | None = Query(default=None, min_length=1, max_length=160),
    horizon_weeks: int | None = Query(default=None, ge=1, le=17),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Return authenticated-tenant waiver acquisition and add/drop performance."""
    return waiver_accuracy_report(
        session,
        owner_id=user.user_id,
        season=season,
        week=week,
        league_id=league_id,
        horizon_weeks=horizon_weeks,
    )


@app.post("/v1/predictions/{prediction_id}/outcomes", tags=["predictions"])
def capture_prediction_outcome(
    prediction_id: str,
    payload: PredictionOutcomeCreate,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
) -> dict:
    """Append a verified post-kickoff result to this tenant's prediction ledger."""
    expected_key = secret_value(settings.dna_operations_key)
    if not expected_key:
        raise HTTPException(status_code=503, detail="Outcome ingestion is not configured")
    if not operations_key or not hmac.compare_digest(operations_key, expected_key):
        raise HTTPException(status_code=403, detail="Outcome ingestion authorization failed")

    try:
        outcome = capture_prediction_outcome_from_evidence(
            session,
            owner_id=user.user_id,
            prediction_id=prediction_id,
            source_record_id=payload.source_record_id,
            scored_at=datetime.now(UTC),
        )
        session.commit()
    except LookupError as exc:
        session.rollback()
        raise HTTPException(status_code=404, detail="Prediction not found") from exc
    except (ValueError, IntegrityError) as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="Prediction outcome failed validation or already exists") from exc
    return {"outcome_id": outcome.id, "prediction_id": prediction_id, "status": "recorded_immutable"}


@app.post("/v1/decisions/start-sit/{decision_id}/outcomes", response_model=StartSitOutcomeCreated, tags=["decisions"])
def capture_start_sit_outcome(
    decision_id: str,
    payload: StartSitOutcomeCreate,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
) -> StartSitOutcomeCreated:
    """Record the verified realized scores for a previously captured start/sit pair."""
    expected_key = secret_value(settings.dna_operations_key)
    if not expected_key:
        raise HTTPException(status_code=503, detail="Outcome ingestion is not configured")
    if not operations_key or not hmac.compare_digest(operations_key, expected_key):
        raise HTTPException(status_code=403, detail="Outcome ingestion authorization failed")

    try:
        outcome = capture_start_sit_outcome_from_evidence(
            session,
            owner_id=user.user_id,
            decision_id=decision_id,
            recommended_source_record_id=payload.recommended_source_record_id,
            alternative_source_record_id=payload.alternative_source_record_id,
            scored_at=datetime.now(UTC),
        )
        session.commit()
    except LookupError as exc:
        session.rollback()
        raise HTTPException(status_code=404, detail="Start/sit decision not found") from exc
    except (ValueError, IntegrityError) as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="Start/sit outcome failed validation or already exists") from exc
    return StartSitOutcomeCreated(outcome_id=outcome.id, status="recorded_immutable")


@app.get("/v1/leagues/yahoo/{league_id}/free-agents", tags=["leagues"])
def read_yahoo_free_agents(
    league_id: str,
    season: int = Query(ge=2000, le=2100),
    position: str | None = Query(default=None, min_length=1, max_length=8),
    game_key: str = Query(default="nfl", min_length=1, max_length=12),
    count: int = Query(default=25, ge=1, le=100),
    start: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Fetch and persist only Yahoo-confirmed available players for this tenant's league."""
    profile = get_league_profile(session, owner_id=user.user_id, provider="yahoo",
                                 provider_league_id=league_id, season=season)
    if profile is None or not profile.provider_user_id:
        raise HTTPException(status_code=404, detail="Yahoo league profile not found")
    tokens = load_oauth_tokens(session, owner_id=user.user_id, provider="yahoo",
                               provider_user_id=profile.provider_user_id)
    if tokens is None:
        raise HTTPException(status_code=409, detail="Yahoo account is not connected")
    expires_at = tokens.get("expires_at")
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at is not None and expires_at <= datetime.now(UTC):
        try:
            tokens = refresh_yahoo_access_token(session, owner_id=user.user_id,
                provider_user_id=profile.provider_user_id, settings=settings)
            session.commit()
        except (YahooOAuthError, TokenVaultUnavailable, ValueError) as exc:
            session.rollback()
            raise HTTPException(status_code=409, detail="Yahoo token refresh failed; reconnect the account") from exc
    league_key = f"{game_key}.l.{league_id}"
    try:
        provider_payload = fetch_yahoo_free_agents(tokens["access_token"], league_key,
            position=position, count=count, start=start)
        player_refs = extract_yahoo_free_agent_refs(provider_payload)
        result = ingest_yahoo_free_agents(session, owner_id=user.user_id, profile=profile,
            player_refs=player_refs, retrieved_at=datetime.now(UTC))
        session.commit()
    except (YahooAPIError, ValueError, LookupError) as exc:
        session.rollback()
        raise HTTPException(status_code=502, detail="Yahoo free-agent pool could not be safely reconciled") from exc
    return {"provider":"yahoo","league_id":league_id,"position":position,
            "retrieved_at":result["retrieved_at"],"available_count":len(result["available"]),
            "unmapped_provider_player_ids":result["unmapped_provider_player_ids"],
            "players":result["available"]}


@app.post("/v1/leagues/yahoo/{league_id}/reconcile", tags=["leagues"])
def reconcile_yahoo_league(
    league_id: str,
    season: int = Query(ge=2000, le=2100),
    week: int = Query(ge=1, le=22),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Re-fetch provider truth and promote a league only when every safety fact is fresh."""
    profile = get_league_profile(session, owner_id=user.user_id, provider="yahoo",
                                 provider_league_id=league_id, season=season)
    if profile is None:
        raise HTTPException(status_code=404, detail="Yahoo league profile not found")
    tokens = load_oauth_tokens(session, owner_id=user.user_id, provider="yahoo",
                               provider_user_id=profile.provider_user_id)
    if tokens is None:
        raise HTTPException(status_code=409, detail="Yahoo account is not connected")
    expires_at = tokens.get("expires_at")
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at is not None and expires_at <= datetime.now(UTC):
        try:
            tokens = refresh_yahoo_access_token(session, owner_id=user.user_id,
                provider_user_id=profile.provider_user_id, settings=settings)
            session.commit()
        except (YahooOAuthError, TokenVaultUnavailable, ValueError) as exc:
            session.rollback()
            raise HTTPException(status_code=409, detail="Yahoo token refresh failed; reconnect required") from exc
    try:
        result = reconcile_yahoo_league_profile(session, owner_id=user.user_id,
            profile=profile, access_token=tokens["access_token"], week=week)
        session.commit()
    except PermissionError as exc:
        session.rollback()
        raise HTTPException(status_code=403, detail="League profile is outside authenticated tenant") from exc
    except LookupError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="Yahoo roster contains unresolved canonical player identities") from exc
    except (YahooAPIError, ValueError) as exc:
        session.rollback()
        raise HTTPException(status_code=502, detail="Yahoo league truth reconciliation failed safely") from exc
    return result


@app.post("/v1/decisions/start-sit/{decision_id}/override", response_model=LineupOverrideCreated, tags=["decisions"])
def create_lineup_override(
    decision_id: str,
    payload: LineupOverrideCreate,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> LineupOverrideCreated:
    """Record an explicit user override without silently changing the Yahoo lineup."""
    decision = session.scalar(select(StartSitDecisionRow).where(
        StartSitDecisionRow.id == decision_id, StartSitDecisionRow.owner_id == user.user_id
    ))
    if decision is None:
        raise HTTPException(status_code=404, detail="Start/sit decision not found")
    snapshot = decision.decision_snapshot
    eligibility = evaluate_lineup_eligibility(
        session, owner_id=user.user_id, provider=decision.provider,
        league_id=decision.league_id, season=decision.season,
        player_ids=[payload.override_player_id], lineup_slot=snapshot.get("lineup_slot", ""),
    )
    result = eligibility[payload.override_player_id]
    if result["status"] != "allow":
        raise HTTPException(status_code=409, detail={"message":"Override player is not verified as eligible","reasons":result["reasons"]})
    try:
        row = record_lineup_override(session, owner_id=user.user_id, decision_id=decision_id,
            override_player_id=payload.override_player_id, reason=payload.reason,
            created_at=datetime.now(UTC), eligibility_verified=True)
        session.commit()
    except (ValueError, PermissionError) as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail="Lineup override failed validation") from exc
    return LineupOverrideCreated(override_id=row.id,decision_id=decision_id,
        original_player_id=row.original_player_id,override_player_id=row.override_player_id,
        status="override_recorded_no_provider_write")
