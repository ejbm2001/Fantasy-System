import hmac
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    LeagueProfileRow,
    OAuthTokenRow,
    SourceClaimRow,
    SourceGovernanceEventRow,
    SourceGovernanceRow,
    SourceRegistryRow,
)
from app.db.predictions import PredictionOutcomeRow, PredictionRow, WaiverDecisionRow
from app.db.repositories import get_league_profile
from app.db.storyline_repositories import relate_source_claims
from app.db.session import get_db_session
from app.integrations.nflverse_results import ResultsFeedError
from app.schemas.flaim_snapshot import FlaimYahooSnapshotUpload
from app.schemas.health import HealthResponse
from app.schemas.identity import AuthenticatedUser
from app.schemas.prediction import PredictionCaptureCreate, YahooDisconnectRequest
from app.schemas.league import LeagueProfileResponse
from app.schemas.start_sit import StartSitDecisionCreate, StartSitDecisionCreated
from app.schemas.source_intake import (
    SourceAdjudicationCreate,
    SourceClaimCreate,
    SourceFeedConfiguration,
    SourceForecastOutcomeCreate,
    SourceGovernanceCreate,
)
from app.schemas.waiver_ranking import WaiverRankingRequest
from app.schemas.matchup_forecast import MatchupForecastRequest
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
    analyze_start_sit_scenarios,
    compare_start_sit,
)
from app.services.decision_gate import GateStatus, evaluate_persisted_player_evidence
from app.services.oauth_state import InvalidOAuthState
from app.services.oauth_token_vault import (
    TokenVaultUnavailable,
    load_oauth_tokens,
    revoke_oauth_tokens,
)
from app.services.projection_evidence import load_verified_player_projection
from app.services.weekly_results_refresh import preview_weekly_results_refresh
from app.services.prediction_ledger import record_prediction
from app.services.prediction_calibration import prediction_calibration_report
from app.services.platform_projection_benchmark import (
    build_platform_projection_snapshot,
)
from app.services.probability_forecasts import (
    probability_calibration_report,
    record_probability_forecast,
)
from app.services.recommendation_explanation import build_recommendation_explanation
from app.services.roster_eligibility import (
    LEAGUE_PROFILE_MAX_AGE,
    evaluate_lineup_eligibility,
    is_lineup_slot_configured,
    persist_authenticated_yahoo_roster,
)
from app.services.scenario_engine import (
    ScenarioDecisionInput,
    build_projection_uncertainty_scenarios,
)
from app.services.scenario_evidence import load_candidate_evidence_for_player
from app.services.sportsdataio_api import SportsDataIOError
from app.services.sportsdataio_ingestion import sync_sportsdataio_nfl
from app.services.sportsdataio_registry import ensure_sportsdataio_source
from app.services.source_intake import (
    SourceIntakeRejected,
    configure_registered_source_feeds,
    poll_registered_source_feeds,
    ingest_registered_claim,
)
from app.services.source_reliability import (
    build_source_scorecard,
    record_adjudication_event,
    record_forecast_outcome,
)
from app.services.start_sit_accuracy import (
    record_start_sit_decision,
    start_sit_accuracy_report,
)
from app.services.dna_orchestrator import (
    orchestrate_waiver_ranking,
    orchestrate_generated_matchup_win_forecast,
)
from app.services.waiver_ranking import WaiverRankingCandidate
from app.services.waiver_claim_verification import verify_waiver_candidate_claims
from app.services.authenticated_matchup_snapshot import (
    build_authenticated_yahoo_matchup_snapshot,
    build_matchup_decision_request,
)
from app.services.matchup_source_verification import verify_joint_environment_claims
from app.services.yahoo_waiver_pool import build_yahoo_waiver_pool_snapshot
from app.services.waiver_accuracy import (
    record_waiver_decision,
    record_waiver_outcome,
    waiver_accuracy_report,
)
from app.services.yahoo_api import (
    YahooAPIError,
    fetch_yahoo_league,
    fetch_yahoo_league_teams,
    fetch_yahoo_team_roster,
    fetch_yahoo_user_leagues,
    fetch_yahoo_user_teams,
)
from app.services.yahoo_import import (
    extract_yahoo_league_refs,
    extract_yahoo_user_team_ids,
)
from app.services.yahoo_league_import import import_authenticated_yahoo_league_snapshot
from app.services.yahoo_league_targets import select_configured_yahoo_leagues
from app.services.yahoo_oauth import (
    YahooOAuthError,
    build_yahoo_authorization_url,
    complete_yahoo_oauth_callback,
    consume_denied_yahoo_authorization,
    refresh_yahoo_access_token,
)
from app.services.yahoo_roster import parse_yahoo_roster_players
from app.services.yahoo_team_rosters import ingest_authenticated_yahoo_team_rosters
from app.services.flaim_snapshot_store import (
    latest_flaim_yahoo_snapshot,
    store_flaim_yahoo_snapshot,
)

settings = get_settings()


def _authorize_operations_key(operations_key: str | None) -> None:
    expected_key = settings.dna_operations_key
    if not expected_key:
        raise HTTPException(status_code=503, detail="Operations sync is not configured")
    if not operations_key or not hmac.compare_digest(operations_key, expected_key):
        raise HTTPException(status_code=403, detail="Operations authorization failed")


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


@app.put("/v1/operations/sources/{source_key}/governance", tags=["operations"])
def upsert_source_governance(
    source_key: str,
    payload: SourceGovernanceCreate,
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Create or revise one explicitly reviewed source policy; never auto-approves a provider."""
    _authorize_operations_key(operations_key)
    normalized_key = source_key.strip().lower()
    source = session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == normalized_key)
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Source is not registered")
    if payload.active and not source.enabled:
        raise HTTPException(
            status_code=409, detail="A disabled source cannot have active governance"
        )
    supported_categories = {item.strip().lower() for item in (source.supported_categories or [])}
    requested_categories = {item.strip().lower() for item in payload.freshness_seconds}
    if not requested_categories or not requested_categories.issubset(supported_categories):
        raise HTTPException(
            status_code=422,
            detail="Freshness categories must be a non-empty subset of registered source coverage",
        )
    policy = session.get(SourceGovernanceRow, normalized_key)
    if policy is not None and policy.policy_version == payload.policy_version:
        raise HTTPException(status_code=409, detail="Policy revisions require a new policy_version")
    prior_event = session.scalar(
        select(SourceGovernanceEventRow).where(
            SourceGovernanceEventRow.provider_key == normalized_key,
            SourceGovernanceEventRow.policy_version == payload.policy_version,
        )
    )
    if prior_event is not None:
        raise HTTPException(status_code=409, detail="A source policy version cannot be reused")
    action = "revised" if policy is not None else "created"
    values = payload.model_dump()
    values["provider_key"] = normalized_key
    if policy is None:
        policy = SourceGovernanceRow(**values)
        session.add(policy)
    else:
        for key, value in values.items():
            if key != "provider_key":
                setattr(policy, key, value)
    session.add(
        SourceGovernanceEventRow(
            provider_key=normalized_key,
            policy_version=payload.policy_version,
            action=action,
            policy_snapshot=payload.model_dump(mode="json"),
            reviewed_by=payload.reviewed_by,
            review_reference=payload.review_reference,
            recorded_at=datetime.now(UTC),
        )
    )
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise
    return {
        "source_key": normalized_key,
        "policy_version": policy.policy_version,
        "active": policy.active,
        "trust_tier": policy.trust_tier,
        "license_status": policy.license_status,
        "timestamp_semantics": policy.timestamp_semantics,
        "supported_entity_types": policy.supported_entity_types,
        "freshness_seconds": policy.freshness_seconds,
        "reviewed_by": policy.reviewed_by,
        "reviewed_at": policy.reviewed_at,
        "status": "source_governance_saved",
    }


@app.put("/v1/operations/sources/{source_key}/feeds", tags=["operations"])
def configure_source_feeds(
    source_key: str,
    payload: SourceFeedConfiguration,
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Replace one publisher's explicit RSS/Atom allowlist; never enables the source."""
    expected_key = settings.dna_operations_key
    if not expected_key:
        raise HTTPException(status_code=503, detail="Operations sync is not configured")
    if not operations_key or not hmac.compare_digest(operations_key, expected_key):
        raise HTTPException(status_code=403, detail="Operations authorization failed")
    try:
        source = configure_registered_source_feeds(
            session,
            source_key=source_key,
            feed_urls=payload.feed_urls,
        )
        session.commit()
    except SourceIntakeRejected as exc:
        session.rollback()
        raise HTTPException(
            status_code=422, detail={"code": exc.code, "message": str(exc)}
        ) from exc
    return {
        "source_key": source.provider_key,
        "enabled": source.enabled,
        "feed_urls": source.feed_urls,
        "note": "Feed configuration does not enable the source.",
    }


@app.post("/v1/operations/sources/{source_key}/poll", tags=["operations"])
def poll_source_feeds(
    source_key: str,
    max_feeds: int = Query(default=3, ge=1, le=5),
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Run one bounded operator-triggered poll; returned items await human classification."""
    expected_key = settings.dna_operations_key
    if not expected_key:
        raise HTTPException(status_code=503, detail="Operations sync is not configured")
    if not operations_key or not hmac.compare_digest(operations_key, expected_key):
        raise HTTPException(status_code=403, detail="Operations authorization failed")
    try:
        result = poll_registered_source_feeds(
            session,
            source_key=source_key,
            max_feeds=max_feeds,
        )
        session.commit()
    except SourceIntakeRejected as exc:
        session.rollback()
        raise HTTPException(
            status_code=409, detail={"code": exc.code, "message": str(exc)}
        ) from exc
    except Exception:
        session.rollback()
        raise HTTPException(
            status_code=502,
            detail="Feed polling failed; inspect retrieval audit where available.",
        ) from None
    return result


@app.post("/v1/operations/source-claims", tags=["operations"])
def create_reviewed_source_claim(
    payload: SourceClaimCreate,
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Persist an operator-reviewed claim from an approved, enabled source."""
    _authorize_operations_key(operations_key)
    if (payload.evidence_class == "correction") != bool(payload.correction_of_id):
        raise HTTPException(
            status_code=422,
            detail="Correction claims must reference exactly one existing claim.",
        )
    try:
        claim = ingest_registered_claim(session, **payload.model_dump())
        if payload.correction_of_id:
            relate_source_claims(
                session,
                claim_id=claim.id,
                related_claim_id=payload.correction_of_id,
                relation_type="corrects",
            )
        session.commit()
    except SourceIntakeRejected as exc:
        session.rollback()
        raise HTTPException(
            status_code=422, detail={"code": exc.code, "message": str(exc)}
        ) from exc
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "claim_id": claim.id,
        "fingerprint": claim.fingerprint,
        "source_key": claim.source_key,
        "subject_id": claim.subject_id,
        "evidence_class": claim.evidence_class,
        "status": "stored_immutable_operator_reviewed_claim",
    }


@app.post("/v1/operations/source-claims/{claim_id}/outcomes", tags=["operations"])
def create_source_forecast_outcome(
    claim_id: str,
    payload: SourceForecastOutcomeCreate,
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Record a resolved outcome for a locked probabilistic source claim."""
    _authorize_operations_key(operations_key)
    if session.get(SourceClaimRow, claim_id) is None:
        raise HTTPException(status_code=404, detail="Source claim not found")
    try:
        evaluation = record_forecast_outcome(session, claim_id=claim_id, **payload.model_dump())
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "evaluation_id": evaluation.id,
        "claim_id": evaluation.claim_id,
        "horizon_bucket": evaluation.horizon_bucket,
        "status": "recorded_immutable_outcome",
    }


@app.post("/v1/operations/source-claims/{claim_id}/adjudications", tags=["operations"])
def create_source_adjudication(
    claim_id: str,
    payload: SourceAdjudicationCreate,
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Append a human adjudication event; disputed outcomes require evidence URLs."""
    _authorize_operations_key(operations_key)
    if session.get(SourceClaimRow, claim_id) is None:
        raise HTTPException(status_code=404, detail="Source claim not found")
    if payload.status == "resolved" and not payload.evaluation_id:
        raise HTTPException(
            status_code=422, detail="Resolved adjudication must reference an outcome evaluation"
        )
    try:
        event = record_adjudication_event(session, claim_id=claim_id, **payload.model_dump())
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "adjudication_event_id": event.id,
        "claim_id": event.claim_id,
        "status": event.status,
        "recorded_at": event.recorded_at,
    }


@app.get("/v1/operations/source-scorecards", tags=["operations"])
def read_source_scorecard(
    category: str = Query(min_length=1, max_length=80),
    horizon: str = Query(pattern="^(0-1d|2-7d|8-30d|31d\\+)$"),
    source_key: str | None = Query(default=None, max_length=80),
    author_name: str | None = Query(default=None, max_length=160),
    minimum_sample: int = Query(default=20, ge=20, le=10000),
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Return uncertainty-aware reliability metrics scoped to one source or analyst."""
    _authorize_operations_key(operations_key)
    try:
        score = build_source_scorecard(
            session,
            category=category,
            horizon=horizon,
            source_key=source_key,
            author_name=author_name,
            minimum_sample=minimum_sample,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return asdict(score)


@app.post("/v1/operations/sportsdataio/source/register", tags=["operations"])
def register_sportsdataio_source(
    operations_key: str | None = Header(default=None, alias="X-DNA-Operations-Key"),
    session: Session = Depends(get_db_session),
) -> dict:
    """Register the provider as disabled; enabling it remains a separate operator action."""
    expected_key = settings.dna_operations_key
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
    expected_key = settings.dna_operations_key
    if not expected_key:
        raise HTTPException(status_code=503, detail="Operations sync is not configured")
    if not operations_key or not hmac.compare_digest(operations_key, expected_key):
        raise HTTPException(status_code=403, detail="Operations authorization failed")
    if not settings.sportsdataio_api_key:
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
    expected_key = settings.dna_operations_key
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
    expected_key = settings.dna_operations_key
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
    game_key: str = Query(default="470", min_length=1, max_length=12),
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
        if expires_at is None:
            raise HTTPException(
                status_code=409,
                detail="Yahoo access-token expiry is missing; reconnect the account",
            )
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC):
            tokens = refresh_yahoo_access_token(
                session,
                owner_id=user.user_id,
                provider_user_id=provider_user_id,
                settings=settings,
            )
            session.commit()
            expires_at = tokens.get("expires_at")
            if expires_at is None:
                raise HTTPException(
                    status_code=409,
                    detail="Yahoo refresh did not return a valid token expiry; reconnect the account",
                )
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            if expires_at <= datetime.now(UTC):
                raise HTTPException(
                    status_code=409,
                    detail="Yahoo refresh returned an expired access token; reconnect the account",
                )
        league_payload = fetch_yahoo_user_leagues(tokens["access_token"], game_key=game_key)
        team_payload = fetch_yahoo_user_teams(tokens["access_token"], game_key=game_key)
        league_refs = extract_yahoo_league_refs(league_payload)
        team_ids = extract_yahoo_user_team_ids(team_payload)
        configured_league_refs = select_configured_yahoo_leagues(
            league_refs,
            team_ids=team_ids,
            game_key=game_key,
        )
        imported = []
        for league_ref in configured_league_refs:
            league_key = league_ref["league_key"]
            league_id = league_ref["league_id"]
            settings_payload = fetch_yahoo_league(tokens["access_token"], league_key)
            profile = import_authenticated_yahoo_league_snapshot(
                session,
                owner_id=user.user_id,
                authenticated_owner_id=user.user_id,
                provider_user_id=provider_user_id,
                authenticated_provider_user_id=token_rows[0].provider_user_id,
                league_ref=league_ref,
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
        "verification_state": (
            "verified"
            if imported and all(item["verification_state"] == "verified" for item in imported)
            else "partial"
        ),
        "note": (
            "Verified profiles require an authenticated league reference, an owned team, "
            "and complete validated league settings; incomplete imports remain partial."
        ),
    }


@app.post("/v1/yahoo/leagues/{league_id}/flaim-snapshots", tags=["leagues"])
def upload_flaim_yahoo_league_snapshot(
    league_id: str,
    request: FlaimYahooSnapshotUpload,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Persist a validated, read-only Flaim snapshot under the authenticated D.N.A. tenant."""
    try:
        row = store_flaim_yahoo_snapshot(
            session,
            owner_id=user.user_id,
            path_league_id=league_id,
            snapshot=request.snapshot,
        )
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(
            status_code=422,
            detail="Flaim snapshot failed league identity or completeness validation",
        ) from exc
    return {
        "id": row.id,
        "provider_league_id": row.provider_league_id,
        "provider_team_id": row.provider_team_id,
        "season": row.season,
        "verification_state": row.verification_state,
        "source_authority": row.source_authority,
        "retrieved_at": row.retrieved_at.isoformat(),
        "snapshot_sha256": row.snapshot_sha256,
        "read_only": True,
    }


@app.get("/v1/yahoo/leagues/{league_id}/flaim-snapshots/latest", tags=["leagues"])
def read_latest_flaim_yahoo_league_snapshot(
    league_id: str,
    season: int = Query(default=2026, ge=2000, le=2100),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Read only the authenticated tenant's latest imported-unverified Flaim snapshot."""
    row = latest_flaim_yahoo_snapshot(
        session,
        owner_id=user.user_id,
        league_id=league_id,
        season=season,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Flaim Yahoo snapshot not found")
    return {
        "id": row.id,
        "provider": row.provider,
        "provider_league_id": row.provider_league_id,
        "provider_team_id": row.provider_team_id,
        "season": row.season,
        "bridge_source": row.bridge_source,
        "source_authority": row.source_authority,
        "verification_state": row.verification_state,
        "retrieved_at": row.retrieved_at.isoformat(),
        "snapshot_sha256": row.snapshot_sha256,
        "snapshot": row.snapshot,
        "read_only": True,
        "note": "This Flaim snapshot remains imported_unverified and cannot authorize lineup or transaction actions.",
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
    if profile.verification_state != "verified":
        raise HTTPException(
            status_code=409,
            detail="A verified Yahoo league profile is required before roster retrieval",
        )
    profile_now = datetime.now(UTC)
    profile_retrieved_at = profile.retrieved_at
    if profile_retrieved_at.tzinfo is None:
        profile_retrieved_at = profile_retrieved_at.replace(tzinfo=UTC)
    profile_age = profile_now - profile_retrieved_at
    if profile_age < timedelta(0) or profile_age > LEAGUE_PROFILE_MAX_AGE:
        raise HTTPException(
            status_code=409,
            detail="Yahoo league profile is stale or future-dated; refresh league settings before roster retrieval",
        )
    if not profile.provider_team_id:
        raise HTTPException(
            status_code=409,
            detail="Yahoo team ID is missing from the league profile",
        )

    provenance = profile.configuration.get("_dna", {})
    stored_league_key = provenance.get("league_key") if isinstance(provenance, dict) else None
    stored_team_key = provenance.get("team_key") if isinstance(provenance, dict) else None
    expected_league_key = f"{game_key}.l.{league_id}"
    if (
        stored_league_key != expected_league_key
        or stored_team_key != f"{expected_league_key}.t.{profile.provider_team_id}"
    ):
        raise HTTPException(
            status_code=409,
            detail="Yahoo game, league, or team identity does not match the verified league profile",
        )

    try:
        tokens = load_oauth_tokens(
            session,
            owner_id=user.user_id,
            provider="yahoo",
            provider_user_id=profile.provider_user_id,
        )
    except (TokenVaultUnavailable, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Yahoo credentials could not be safely loaded; reconnect the account",
        ) from exc
    if tokens is None:
        raise HTTPException(status_code=409, detail="Yahoo account is not connected")
    now = datetime.now(UTC)
    expires_at = tokens.get("expires_at")
    if expires_at is None:
        raise HTTPException(
            status_code=409,
            detail="Yahoo access-token expiry is missing; reconnect the account",
        )
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        try:
            tokens = refresh_yahoo_access_token(
                session,
                owner_id=user.user_id,
                provider_user_id=profile.provider_user_id,
                settings=settings,
            )
            session.commit()
            expires_at = tokens.get("expires_at")
            if expires_at is None:
                raise YahooOAuthError("Yahoo refresh did not return a token expiry")
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            if expires_at <= datetime.now(UTC):
                raise YahooOAuthError("Yahoo refresh returned an expired access token")
        except (YahooOAuthError, TokenVaultUnavailable, ValueError) as exc:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail=(
                    "Yahoo access token expired or could not be refreshed; reconnect the account"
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


@app.post("/v1/leagues/yahoo/{league_id}/team-rosters/sync", tags=["leagues"])
def sync_yahoo_league_team_rosters(
    league_id: str,
    game_key: str = Query(min_length=1, max_length=12),
    season: int = Query(ge=2000, le=2100),
    week: int = Query(ge=1, le=18),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Fetch and verify every team roster for one exact OAuth-bound Yahoo league.

    This is read-only. Membership and eligible positions are verified from authenticated
    provider responses; this does not infer active starting lineups or current game status.
    """
    profile = get_league_profile(
        session,
        owner_id=user.user_id,
        provider="yahoo",
        provider_league_id=league_id,
        season=season,
    )
    if profile is None:
        raise HTTPException(status_code=404, detail="Yahoo league profile not found")
    if profile.verification_state != "verified":
        raise HTTPException(
            status_code=409,
            detail="A verified Yahoo league profile is required before team-roster retrieval",
        )
    now = datetime.now(UTC)
    retrieved_at = profile.retrieved_at
    if retrieved_at.tzinfo is None:
        retrieved_at = retrieved_at.replace(tzinfo=UTC)
    age = now - retrieved_at
    if age < timedelta(0) or age > LEAGUE_PROFILE_MAX_AGE:
        raise HTTPException(
            status_code=409,
            detail="Yahoo league profile is stale or future-dated; refresh league settings before team-roster retrieval",
        )

    provenance = profile.configuration.get("_dna", {})
    expected_league_key = f"{game_key}.l.{league_id}"
    expected_team_key = f"{expected_league_key}.t.{profile.provider_team_id}"
    expected_team_count = profile.configuration.get("num_teams")
    if (
        not isinstance(provenance, dict)
        or provenance.get("league_key") != expected_league_key
        or provenance.get("team_key") != expected_team_key
        or not profile.provider_team_id
        or isinstance(expected_team_count, bool)
        or not isinstance(expected_team_count, int)
        or not 2 <= expected_team_count <= 20
    ):
        raise HTTPException(
            status_code=409,
            detail="Verified league team count or Yahoo game/league/team identity is missing or inconsistent",
        )

    try:
        tokens = load_oauth_tokens(
            session,
            owner_id=user.user_id,
            provider="yahoo",
            provider_user_id=profile.provider_user_id,
        )
    except (TokenVaultUnavailable, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Yahoo credentials could not be safely loaded; reconnect the account",
        ) from exc
    if tokens is None:
        raise HTTPException(status_code=409, detail="Yahoo account is not connected")
    expires_at = tokens.get("expires_at")
    if expires_at is None:
        raise HTTPException(
            status_code=409,
            detail="Yahoo access-token expiry is missing; reconnect the account",
        )
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        try:
            tokens = refresh_yahoo_access_token(
                session,
                owner_id=user.user_id,
                provider_user_id=profile.provider_user_id,
                settings=settings,
            )
            session.commit()
            expires_at = tokens.get("expires_at")
            if expires_at is None:
                raise YahooOAuthError("Yahoo refresh did not return a token expiry")
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            if expires_at <= datetime.now(UTC):
                raise YahooOAuthError("Yahoo refresh returned an expired access token")
        except (YahooOAuthError, TokenVaultUnavailable, ValueError) as exc:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Yahoo access token expired or could not be refreshed; reconnect the account",
            ) from exc

    league_key = expected_league_key
    access_token = tokens["access_token"]
    try:
        roster_retrieved_at = datetime.now(UTC)
        snapshots = ingest_authenticated_yahoo_team_rosters(
            session,
            profile=profile,
            authenticated_owner_id=user.user_id,
            authenticated_provider_user_id=profile.provider_user_id,
            week=week,
            league_key=league_key,
            expected_team_count=expected_team_count,
            authenticated_team_id=profile.provider_team_id,
            fetch_team_directory=lambda: fetch_yahoo_league_teams(access_token, league_key),
            fetch_team_roster=lambda team: fetch_yahoo_team_roster(
                access_token, league_key, team.provider_team_id, week=week
            ),
            parse_roster_players=lambda payload: parse_yahoo_roster_players(session, payload),
            retrieved_at=roster_retrieved_at,
            now=roster_retrieved_at,
        )
        session.commit()
    except LookupError as exc:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="A Yahoo roster contains player IDs without canonical crosswalks",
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
            else "Yahoo league team-roster retrieval failed; no partial snapshot set was committed"
        )
        raise HTTPException(status_code=502, detail=safe_detail) from exc
    except ValueError as exc:
        session.rollback()
        raise HTTPException(
            status_code=422,
            detail="Yahoo league team-roster data failed validation; no partial snapshot set was committed",
        ) from exc

    return {
        "provider": "yahoo",
        "league_id": profile.provider_league_id,
        "season": profile.season,
        "week": week,
        "team_count": len(snapshots),
        "retrieved_at": snapshots[0].retrieved_at if snapshots else None,
        "snapshot_state": "authenticated_verified",
        "lineup_state": "not_verified",
        "teams": [
            {
                "team_id": snapshot.provider_team_id,
                "team_key": snapshot.provider_team_key,
                "player_count": snapshot.player_count,
                "completeness_state": snapshot.completeness_state,
            }
            for snapshot in snapshots
        ],
        "note": (
            "Authenticated Yahoo roster membership and eligible positions were verified "
            "and stored append-only. Active lineup selection and current player availability "
            "remain separate evidence gates."
        ),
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
        platform_snapshot = None
        if payload.platform_projection is not None:
            platform = payload.platform_projection
            if platform.player_id != payload.subject_id:
                raise HTTPException(
                    status_code=409,
                    detail="Platform projection player does not match the D.N.A. forecast",
                )
            if platform.position.upper() != (payload.position or "").upper():
                raise HTTPException(
                    status_code=409,
                    detail="Platform projection position does not match the D.N.A. forecast",
                )
            if platform.scoring_format != payload.scoring_format:
                raise HTTPException(
                    status_code=409,
                    detail="Platform projection scoring does not match the D.N.A. forecast",
                )
            if platform.league_configuration_hash != profile.configuration_hash:
                raise HTTPException(
                    status_code=409,
                    detail="Platform projection league configuration does not match verified league truth",
                )
            platform_snapshot = build_platform_projection_snapshot(
                platform_name=platform.platform_name,
                source_record_id=platform.source_record_id,
                player_id=platform.player_id,
                position=platform.position,
                projected_points=platform.projected_points,
                scoring_format=platform.scoring_format,
                league_configuration_hash=platform.league_configuration_hash,
                observed_at=platform.observed_at,
                retrieved_at=platform.retrieved_at,
                issued_at=issued_at,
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
                **({"platform_projection": platform_snapshot} if platform_snapshot else {}),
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
        "platform_projection": platform_snapshot,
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


@app.get("/v1/results/weekly/preview", tags=["results"])
def preview_weekly_results(
    season: int = Query(ge=1999, le=2100),
    week: int = Query(ge=1, le=22),
    season_type: str = Query(default="REG", pattern="^(REG|POST)$"),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Preview trusted weekly NFL results for this tenant without scoring or writing."""
    try:
        return preview_weekly_results_refresh(
            session,
            owner_id=user.user_id,
            season=season,
            week=week,
            season_type=season_type,
        )
    except ResultsFeedError as exc:
        raise HTTPException(
            status_code=503,
            detail="The weekly results source is unavailable or invalid; no outcomes were scored",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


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


@app.get("/v1/accuracy/probability-calibration", tags=["accuracy"])
def read_probability_calibration(
    event_type: str = Query(
        pattern="^(matchup_win|start_sit_win|player_threshold|playoff_qualification)$"
    ),
    league_id: str | None = Query(default=None, min_length=1, max_length=160),
    season: int | None = Query(default=None, ge=2000, le=2100),
    week: int | None = Query(default=None, ge=1, le=22),
    model_version: str | None = Query(default=None, min_length=1, max_length=80),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Return explicit event-probability diagnostics for this authenticated tenant."""
    return probability_calibration_report(
        session,
        owner_id=user.user_id,
        event_type=event_type,
        league_id=league_id,
        season=season,
        week=week,
        model_version=model_version,
    )


@app.get("/v1/accuracy/prediction-calibration", tags=["accuracy"])
def read_prediction_calibration(
    season: int = Query(ge=2000, le=2100),
    week: int | None = Query(default=None, ge=1, le=22),
    season_type: str = Query(default="REG", pattern="^(REG|POST)$"),
    league_id: str | None = Query(default=None, min_length=1, max_length=160),
    position: str | None = Query(default=None, min_length=1, max_length=8),
    model_version: str | None = Query(default=None, min_length=1, max_length=80),
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Return diagnostic calibration metrics from this authenticated tenant's ledger."""
    return prediction_calibration_report(
        session,
        owner_id=user.user_id,
        season=season,
        week=week,
        season_type=season_type,
        league_id=league_id,
        position=position,
        model_version=model_version,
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
        if candidate_a.kickoff_at is None or candidate_b.kickoff_at is None:
            raise ValueError(
                "verified projection evidence must include authoritative kickoff_at "
                "for both start/sit candidates"
            )
        # Request timestamps are untrusted. Use provider-derived kickoff times and
        # conservatively close the paired decision at the earlier candidate kickoff.
        authoritative_lock_at = min(candidate_a.kickoff_at, candidate_b.kickoff_at)
        if checked_at >= authoritative_lock_at:
            raise ValueError(
                "source-authoritative kickoff has already occurred; start/sit capture is closed"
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
                lock_at=authoritative_lock_at,
                recommended_kickoff_at=candidate_a.kickoff_at,
                alternative_kickoff_at=candidate_b.kickoff_at,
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
                lock_at=authoritative_lock_at,
                recommended_kickoff_at=candidate_a.kickoff_at,
                alternative_kickoff_at=candidate_b.kickoff_at,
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
            candidate_a.kickoff_at,
            candidate_b.kickoff_at,
        )
    else:
        selected_projection, alternative_projection = candidate_b, candidate_a
        selected_kickoff, alternative_kickoff = (
            candidate_b.kickoff_at,
            candidate_a.kickoff_at,
        )

    try:
        decision_payload = payload.model_dump(
            exclude={"provider", "explanation", "evidence_snapshot"}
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
                "lock_at": authoritative_lock_at,
                "recommended_kickoff_at": selected_kickoff,
                "alternative_kickoff_at": alternative_kickoff,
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
        if scenario_analysis is not None:
            record_probability_forecast(
                session,
                owner_id=user.user_id,
                forecast_key=f"start-sit:{decision.id}",
                league_id=profile.provider_league_id,
                season=payload.season,
                week=payload.week,
                season_type=payload.season_type,
                event_type="start_sit_win",
                event_definition_version="start-sit-outscores-v1",
                event_description=(
                    f"Recommended player {decision.recommended_player_id} outscores "
                    f"eligible alternative {decision.alternative_player_id} in "
                    f"{payload.season} {payload.season_type} week {payload.week} "
                    f"under {scoring_format.value} scoring"
                ),
                subject_type="start_sit_decision",
                subject_id=decision.id,
                probability=scenario_analysis["probability_recommended_outscores_alternative"],
                model_version=scenario_analysis["model_version"],
                evidence_snapshot={
                    "decision_digest": decision.decision_digest,
                    "scenario_analysis": scenario_analysis,
                    "probability_basis": "bounded_projection_uncertainty_scenarios_uncalibrated",
                    "tie_probability": scenario_analysis["probability_of_player_score_tie"],
                },
                issued_at=checked_at,
                lock_at=authoritative_lock_at,
                event_cutoff_at=max(candidate_a.kickoff_at, candidate_b.kickoff_at),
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
            exclude={"provider", "explanation", "evidence_snapshot"}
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
) -> WaiverOutcomeCreated:
    """Record an acquisition result or immutable add/drop value at a horizon."""
    decision = session.get(WaiverDecisionRow, decision_id)
    if decision is None or decision.owner_id != user.user_id:
        raise HTTPException(status_code=404, detail="Waiver decision not found")
    try:
        outcome = record_waiver_outcome(
            session,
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


@app.post("/v1/dna/leagues/yahoo/{league_id}/waivers/rankings", tags=["dna"])
def rank_authenticated_yahoo_waivers(
    league_id: str,
    payload: WaiverRankingRequest,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Rank candidates against a freshly fetched, complete Yahoo waiver pool.

    Candidate evidence references must resolve to enabled, registered, verified-fact
    source claims. The authenticated tenant and provider account are resolved server
    side; request-supplied owner IDs or availability lists are never authoritative.
    """
    checked_at = datetime.now(UTC)
    token_rows = list(
        session.scalars(
            select(OAuthTokenRow).where(
                OAuthTokenRow.owner_id == user.user_id,
                OAuthTokenRow.provider == "yahoo",
            )
        ).all()
    )
    if len(token_rows) != 1:
        raise HTTPException(
            status_code=409,
            detail="Exactly one connected Yahoo account is required for waiver ranking",
        )
    provider_user_id = token_rows[0].provider_user_id
    profile = session.scalar(
        select(LeagueProfileRow).where(
            LeagueProfileRow.owner_id == user.user_id,
            LeagueProfileRow.provider == "yahoo",
            LeagueProfileRow.provider_user_id == provider_user_id,
            LeagueProfileRow.provider_league_id == league_id,
            LeagueProfileRow.season == payload.season,
        )
    )
    if profile is None or profile.verification_state != "verified" or not profile.provider_team_id:
        raise HTTPException(
            status_code=409,
            detail="A verified Yahoo league and exact team import is required",
        )
    profile_retrieved_at = (
        profile.retrieved_at.replace(tzinfo=UTC)
        if profile.retrieved_at.tzinfo is None
        else profile.retrieved_at.astimezone(UTC)
    )
    profile_age = checked_at - profile_retrieved_at
    if profile_age < timedelta(0) or profile_age > timedelta(hours=24):
        raise HTTPException(status_code=409, detail="Yahoo league settings snapshot is stale")
    dna_meta = (
        profile.configuration.get("_dna", {}) if isinstance(profile.configuration, dict) else {}
    )
    league_key = str(dna_meta.get("league_key", "")).strip()
    if (
        dna_meta.get("verification_source") != "authenticated_yahoo_oauth_import"
        or dna_meta.get("provider_user_id") != provider_user_id
        or dna_meta.get("team_key") != f"{league_key}.t.{profile.provider_team_id}"
        or not league_key
    ):
        raise HTTPException(status_code=409, detail="Yahoo league provenance is not authenticated")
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
        if expires_at is None:
            raise HTTPException(
                status_code=409, detail="Yahoo token expiry is unavailable; reconnect"
            )
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= checked_at:
            tokens = refresh_yahoo_access_token(
                session,
                owner_id=user.user_id,
                provider_user_id=provider_user_id,
                settings=settings,
            )
            session.commit()
            expires_at = tokens.get("expires_at")
            if expires_at is None or (
                (expires_at.replace(tzinfo=UTC) if expires_at.tzinfo is None else expires_at)
                <= datetime.now(UTC)
            ):
                raise HTTPException(status_code=409, detail="Yahoo token refresh failed; reconnect")
        pool = build_yahoo_waiver_pool_snapshot(
            session,
            owner_id=user.user_id,
            provider_user_id=provider_user_id,
            league_id=league_id,
            season=payload.season,
            league_key=league_key,
            access_token=tokens["access_token"],
            now=checked_at,
        )
        candidates = [WaiverRankingCandidate.model_validate(item) for item in payload.candidates]
        for candidate in candidates:
            decision = candidate.decision
            if (
                decision.owner_id != user.user_id
                or decision.provider.strip().lower() != "yahoo"
                or decision.league_id != league_id
                or decision.season != payload.season
                or decision.week != payload.week
                or decision.league_configuration_hash != profile.configuration_hash
            ):
                raise PermissionError(
                    "candidate league/team scope does not match authenticated Yahoo profile"
                )
            verify_waiver_candidate_claims(session, candidate, now=checked_at)
        result = orchestrate_waiver_ranking(
            session,
            candidates,
            pool=pool,
            authenticated_owner_id=user.user_id,
            top_n=payload.top_n,
            positions=payload.positions,
            now=checked_at,
        )
    except HTTPException:
        raise
    except YahooAPIError as exc:
        raise HTTPException(
            status_code=502,
            detail="Yahoo waiver-pool retrieval failed; no partial pool was used",
        ) from exc
    except (YahooOAuthError, TokenVaultUnavailable) as exc:
        raise HTTPException(
            status_code=502,
            detail="Yahoo authorization could not be refreshed; reconnect the account",
        ) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result


@app.post("/v1/dna/leagues/yahoo/{league_id}/matchups/forecast", tags=["dna"])
def create_authenticated_matchup_forecast(
    league_id: str,
    payload: MatchupForecastRequest,
    user: AuthenticatedUser = Depends(get_authenticated_user),
    session: Session = Depends(get_db_session),
) -> dict:
    """Build full-lineup matchup odds from authenticated rosters and registered claims."""
    checked_at = datetime.now(UTC)
    token_rows = list(
        session.scalars(
            select(OAuthTokenRow).where(
                OAuthTokenRow.owner_id == user.user_id,
                OAuthTokenRow.provider == "yahoo",
            )
        ).all()
    )
    if len(token_rows) != 1:
        raise HTTPException(
            status_code=409,
            detail="Exactly one connected Yahoo account is required for matchup forecasting",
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
        generation = payload.generation_request.model_copy(update={"issued_at": checked_at})
        if generation.league_id != league_id:
            raise ValueError("joint scenario league identity is invalid")
        profile = session.scalar(
            select(LeagueProfileRow).where(
                LeagueProfileRow.owner_id == user.user_id,
                LeagueProfileRow.provider == "yahoo",
                LeagueProfileRow.provider_user_id == provider_user_id,
                LeagueProfileRow.provider_league_id == league_id,
                LeagueProfileRow.season == payload.season,
            )
        )
        if profile is None:
            raise ValueError("verified Yahoo league profile is required")
        if generation.league_configuration_hash.lower() != profile.configuration_hash.lower():
            raise ValueError("joint scenario scoring hash does not match verified Yahoo settings")
        configuration = profile.configuration if isinstance(profile.configuration, dict) else {}
        configured_scoring = configuration.get("scoring_format")
        if configured_scoring is None:
            scoring = configuration.get("scoring")
            if isinstance(scoring, dict):
                configured_scoring = scoring.get("format") or scoring.get("name")
            elif isinstance(scoring, str):
                configured_scoring = scoring
        if (
            not configured_scoring
            or generation.scoring_format.strip().lower() != str(configured_scoring).strip().lower()
        ):
            raise ValueError("joint scenario scoring format does not match verified Yahoo settings")
        configured_slots = configuration.get("roster")
        if isinstance(configured_slots, dict):
            raw_slot_counts = configured_slots
        else:
            raw_positions = configuration.get("roster_positions")
            if not isinstance(raw_positions, list):
                raise ValueError("verified Yahoo roster-slot configuration is unavailable")
            raw_slot_counts = {}
            for item in raw_positions:
                if not isinstance(item, dict):
                    raise ValueError("verified Yahoo roster-slot configuration is malformed")
                slot = str(item.get("position", "")).strip().upper()
                count = item.get("count")
                if not slot or isinstance(count, bool) or not isinstance(count, int):
                    raise ValueError("verified Yahoo roster-slot configuration is malformed")
                if slot in raw_slot_counts:
                    raise ValueError("verified Yahoo roster-slot configuration has duplicate slots")
                raw_slot_counts[slot] = count
        if any(
            not str(slot).strip()
            or isinstance(count, bool)
            or not isinstance(count, int)
            or count < 0
            for slot, count in raw_slot_counts.items()
        ):
            raise ValueError("verified Yahoo roster-slot counts are invalid")
        inactive_slots = {"BN", "BENCH", "IR", "IL", "RESERVE", "TAXI"}
        expected_slots = {
            str(slot).strip().upper(): count
            for slot, count in raw_slot_counts.items()
            if str(slot).strip().upper() not in inactive_slots
            and isinstance(count, int)
            and not isinstance(count, bool)
            and count > 0
        }
        supplied_slots = {
            str(slot).strip().upper(): count
            for slot, count in generation.slot_counts.items()
            if count > 0
        }
        if not expected_slots or supplied_slots != expected_slots:
            raise ValueError(
                "joint scenario lineup slots do not match verified Yahoo roster settings"
            )
        relevant_ids = frozenset(
            assignment.player_id
            for lineup in (generation.user_lineup, generation.opponent_lineup)
            for assignments in lineup.values()
            for assignment in assignments
        )
        snapshot, opponent_team_id = build_authenticated_yahoo_matchup_snapshot(
            session,
            owner_id=user.user_id,
            provider_user_id=provider_user_id,
            league_id=league_id,
            season=payload.season,
            week=payload.week,
            relevant_player_ids=relevant_ids,
            now=checked_at,
        )
        schedule_subject = f"{league_id}:{snapshot.scope.team_id}:{payload.season}:w{payload.week}"
        environment_provenance = verify_joint_environment_claims(
            session,
            generation,
            matchup_subject_id=schedule_subject,
            now=checked_at,
        )
        decision_request = build_matchup_decision_request(
            snapshot,
            evaluated_at=checked_at,
            relevant_player_ids=relevant_ids,
        )
        result = orchestrate_generated_matchup_win_forecast(
            session,
            snapshot,
            decision_request,
            generation,
            authenticated_owner_id=user.user_id,
            opponent_team_id=opponent_team_id,
            week=payload.week,
            season_type=payload.season_type,
            forecast_key=payload.forecast_key,
            event_definition_version=payload.event_definition_version,
            event_description=payload.event_description,
            now=checked_at,
        )
        result["environment_source_verification"] = environment_provenance
        session.commit()
        return result
    except HTTPException:
        session.rollback()
        raise
    except PermissionError as exc:
        session.rollback()
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="An immutable matchup forecast with this key already exists or conflicts",
        ) from exc
    except (YahooOAuthError, TokenVaultUnavailable) as exc:
        session.rollback()
        raise HTTPException(
            status_code=502, detail="Yahoo account credentials are unavailable"
        ) from exc
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
