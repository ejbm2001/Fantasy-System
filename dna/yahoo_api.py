"""Authenticated Yahoo Fantasy API transport for team-level schedules.

OAuth access tokens are supplied at runtime by the caller and are never stored.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from xml.etree import ElementTree
from urllib.request import Request, urlopen

from .yahoo_schedule import YahooScheduleResult, parse_yahoo_team_matchups
from .yahoo_truth import YahooLeagueTruth, parse_yahoo_league_truth


class YahooApiError(RuntimeError):
    """Raised when Yahoo schedule retrieval fails."""


Transport = Callable[[str, str, float], str]


def _https_get_xml(url: str, access_token: str, timeout: float) -> str:
    request = Request(
        url,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/xml",
            "User-Agent": "DNA-Fantasy-Intelligence/0.1",
        },
    )
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise YahooApiError(f"Yahoo returned HTTP {response.status}")
        return response.read().decode("utf-8")


class YahooFantasyScheduleClient:
    """Fetch one authenticated team-level schedule per expected team.

    OAuth token lifecycle is intentionally external: pass a current access
    token from a secure runtime secret store. No refresh token is persisted.
    """

    base_url = "https://fantasysports.yahooapis.com/fantasy/v2"

    def __init__(
        self,
        access_token: str,
        *,
        transport: Transport = _https_get_xml,
        timeout_seconds: float = 20.0,
    ):
        if not access_token or not access_token.strip():
            raise ValueError("Yahoo access token is required")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._access_token = access_token
        self.transport = transport
        self.timeout_seconds = timeout_seconds

    def fetch_team_matchups(
        self,
        league_key: str,
        team_keys: Iterable[str],
        weeks: Iterable[int],
    ) -> YahooScheduleResult:
        keys = tuple(dict.fromkeys(str(key) for key in team_keys))
        week_values = tuple(sorted({int(week) for week in weeks}))
        if not league_key or not keys or not week_values:
            raise ValueError("league_key, team_keys, and weeks are required")
        if any(not key.startswith(f"{league_key}.t.") for key in keys):
            raise ValueError("every team key must belong to the requested Yahoo league")
        if any(week < 1 or week > 30 for week in week_values):
            raise ValueError("week is outside supported range")

        week_selector = ",".join(str(week) for week in week_values)
        documents = {}
        for team_key in keys:
            url = f"{self.base_url}/team/{team_key}/matchups;weeks={week_selector}"
            try:
                documents[team_key] = self.transport(
                    url, self._access_token, self.timeout_seconds
                )
            except Exception as exc:
                raise YahooApiError(f"Yahoo schedule request failed for {team_key}") from exc

        result = parse_yahoo_team_matchups(documents, keys, week_values)
        if not result.complete:
            raise YahooApiError(
                "Yahoo schedule coverage incomplete: "
                f"missing={result.missing_team_responses}, "
                f"unmatched={result.unmatched_team_keys}, conflicts={result.conflicts}"
            )
        return result



@dataclass(frozen=True)
class YahooPlayerWeekPoint:
    player_key: str
    week: int
    points: float | None
    stats: tuple[tuple[str, str], ...]
    retrieved_at: datetime
    payload_sha256: str


@dataclass(frozen=True)
class YahooPlayerWeekPointsResult:
    league_key: str
    week: int
    requested_player_keys: tuple[str, ...]
    players: tuple[YahooPlayerWeekPoint, ...]
    missing_player_keys: tuple[str, ...]
    duplicate_player_keys: tuple[str, ...]
    retrieved_at: datetime

    @property
    def complete(self) -> bool:
        return (
            not self.missing_player_keys
            and not self.duplicate_player_keys
            and len(self.players) == len(self.requested_player_keys)
            and all(item.points is not None for item in self.players)
        )


@dataclass(frozen=True)
class YahooResourceSnapshot:
    resource_name: str
    league_key: str
    team_key: str | None
    retrieved_at: datetime
    payload_sha256: str


class YahooFantasyReadOnlyClient(YahooFantasyScheduleClient):
    """Fetch raw, hashed Yahoo league-truth resources without exposing payloads."""

    def __init__(
        self,
        access_token: str,
        *,
        transport: Transport = _https_get_xml,
        timeout_seconds: float = 20.0,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        super().__init__(
            access_token, transport=transport, timeout_seconds=timeout_seconds
        )
        self.clock = clock

    @staticmethod
    def _local_name(tag: str) -> str:
        return tag.rsplit("}", 1)[-1]

    def _fetch_resource(
        self, league_key: str, resource_name: str, *, team_key: str | None = None
    ) -> YahooResourceSnapshot:
        if not resource_name or resource_name.startswith("/") or ".." in resource_name:
            raise ValueError("Yahoo resource path must be a safe relative path")
        if team_key and not team_key.startswith(f"{league_key}.t."):
            raise ValueError("team key does not belong to requested Yahoo league")
        url = f"{self.base_url}/{resource_name}"
        try:
            payload = self.transport(url, self._access_token, self.timeout_seconds)
        except Exception as exc:
            raise YahooApiError(f"Yahoo resource request failed: {resource_name}") from exc
        try:
            root = ElementTree.fromstring(payload)
        except (ElementTree.ParseError, TypeError) as exc:
            raise YahooApiError(f"Yahoo returned malformed XML for {resource_name}") from exc
        if self._local_name(root.tag) != "fantasy_content":
            raise YahooApiError(f"Yahoo returned an unexpected XML root for {resource_name}")
        values = {}
        for node in root.iter():
            name = self._local_name(node.tag)
            if name in {"league_key", "team_key", "game_key"} and node.text:
                values.setdefault(name, node.text.strip())
        if values.get("league_key") and values["league_key"] != league_key:
            raise YahooApiError("Yahoo resource response belongs to a different league")
        if team_key and values.get("team_key") and values["team_key"] != team_key:
            raise YahooApiError("Yahoo roster response belongs to a different team")
        if resource_name.startswith("game/"):
            requested_game = resource_name.split("/", 2)[1]
            if values.get("game_key") != requested_game:
                raise YahooApiError("Yahoo stat category response belongs to a different or unknown game")
        retrieved_at = self.clock()
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise ValueError("Yahoo resource clock must be timezone-aware")
        return YahooResourceSnapshot(
            resource_name=resource_name,
            league_key=league_key,
            team_key=team_key,
            retrieved_at=retrieved_at.astimezone(timezone.utc),
            payload_sha256=sha256(payload.encode("utf-8")).hexdigest(),
        )

    def fetch_league_truth_resources(
        self, league_key: str, team_keys: Iterable[str], week: int
    ) -> tuple[YahooResourceSnapshot, ...]:
        """Read league settings/teams/standings and every expected team roster.

        Raw XML is never returned or logged. Snapshots expose only request
        identity, retrieval time, and a content hash for later normalization.
        """
        keys = tuple(dict.fromkeys(str(key) for key in team_keys))
        if not league_key or not keys:
            raise ValueError("league_key and team_keys are required")
        if any(not key.startswith(f"{league_key}.t.") for key in keys):
            raise ValueError("every team key must belong to the requested Yahoo league")
        if not isinstance(week, int) or week < 1 or week > 30:
            raise ValueError("week is outside supported range")

        snapshots = []
        for suffix in ("settings", "teams", "standings"):
            snapshots.append(self._fetch_resource(
                league_key, f"league/{league_key}/{suffix}"
            ))
        snapshots.append(self._fetch_resource(
            league_key, f"game/{league_key.split('.', 1)[0]}/stat_categories"
        ))
        for team_key in keys:
            snapshots.append(self._fetch_resource(
                league_key, f"team/{team_key}/roster;week={week}", team_key=team_key
            ))
        return tuple(snapshots)


    def fetch_weekly_player_points(
        self,
        league_key: str,
        player_keys: Iterable[str],
        week: int,
        *,
        chunk_size: int = 100,
    ) -> YahooPlayerWeekPointsResult:
        """Fetch actual historical player points in one league's scoring context.

        This endpoint is read-only. Missing player_points are retained as
        unknown rather than converted to zero.
        """
        keys = tuple(dict.fromkeys(str(key) for key in player_keys))
        if not league_key or not keys:
            raise ValueError("league_key and player_keys are required")
        if not isinstance(week, int) or week < 1 or week > 30:
            raise ValueError("week is outside supported range")
        if not 1 <= chunk_size <= 100:
            raise ValueError("chunk_size must be between 1 and 100")
        game_key = league_key.split(".", 1)[0]
        if any(not key.startswith(f"{game_key}.p.") for key in keys):
            raise ValueError("every player key must belong to the requested Yahoo game")

        players: list[YahooPlayerWeekPoint] = []
        duplicates: list[str] = []
        for start in range(0, len(keys), chunk_size):
            chunk = keys[start:start + chunk_size]
            resource = (
                f"league/{league_key}/players;player_keys={','.join(chunk)}"
                f"/stats;type=week;week={week}"
            )
            url = f"{self.base_url}/{resource}"
            try:
                payload = self.transport(url, self._access_token, self.timeout_seconds)
            except Exception as exc:
                raise YahooApiError("Yahoo weekly player-points request failed") from exc
            try:
                root = ElementTree.fromstring(payload)
            except (ElementTree.ParseError, TypeError) as exc:
                raise YahooApiError("Yahoo returned malformed player-points XML") from exc
            if self._local_name(root.tag) != "fantasy_content":
                raise YahooApiError("Yahoo returned an unexpected player-points XML root")
            response_league = next(
                (node.text.strip() for node in root.iter()
                 if self._local_name(node.tag) == "league_key" and node.text),
                None,
            )
            if response_league and response_league != league_key:
                raise YahooApiError("Yahoo player-points response belongs to another league")
            returned: set[str] = set()
            retrieved_at = self.clock()
            if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
                raise ValueError("Yahoo resource clock must be timezone-aware")
            retrieved_at = retrieved_at.astimezone(timezone.utc)
            digest = sha256(payload.encode("utf-8")).hexdigest()
            for node in root.iter():
                if self._local_name(node.tag) != "player":
                    continue
                player_key = next(
                    (child.text.strip() for child in node.iter()
                     if self._local_name(child.tag) == "player_key" and child.text),
                    None,
                )
                if not player_key:
                    continue
                if player_key not in chunk:
                    raise YahooApiError("Yahoo returned an unrequested player key")
                if player_key in returned:
                    duplicates.append(player_key)
                    continue
                returned.add(player_key)
                points_node = next(
                    (child for child in node.iter()
                     if self._local_name(child.tag) == "player_points"),
                    None,
                )
                total_text = None
                if points_node is not None:
                    total_text = next(
                        (child.text.strip() for child in points_node.iter()
                         if self._local_name(child.tag) == "total" and child.text),
                        None,
                    )
                points = None
                if total_text is not None:
                    try:
                        points = float(total_text)
                    except ValueError as exc:
                        raise YahooApiError("Yahoo returned a non-numeric player-points total") from exc
                    if points != points or points in (float("inf"), float("-inf")):
                        raise YahooApiError("Yahoo returned a non-finite player-points total")
                stats: list[tuple[str, str]] = []
                stats_node = next(
                    (child for child in node.iter()
                     if self._local_name(child.tag) == "player_stats"),
                    None,
                )
                if stats_node is not None:
                    for stat in stats_node.iter():
                        if self._local_name(stat.tag) != "stat":
                            continue
                        stat_id = next(
                            (child.text.strip() for child in stat.iter()
                             if self._local_name(child.tag) == "stat_id" and child.text),
                            None,
                        )
                        value = next(
                            (child.text.strip() for child in stat.iter()
                             if self._local_name(child.tag) == "value" and child.text),
                            None,
                        )
                        if stat_id is not None and value is not None:
                            stats.append((stat_id, value))
                players.append(YahooPlayerWeekPoint(
                    player_key=player_key, week=week, points=points,
                    stats=tuple(stats), retrieved_at=retrieved_at,
                    payload_sha256=digest,
                ))
            missing_chunk = set(chunk) - returned
            # Missing players are aggregated after all chunks; do not infer zero.
            if missing_chunk:
                duplicates.extend([])
        returned_keys = {item.player_key for item in players}
        missing = tuple(sorted(set(keys) - returned_keys))
        duplicate_keys = tuple(sorted(set(duplicates)))
        final_time = self.clock()
        if final_time.tzinfo is None or final_time.utcoffset() is None:
            raise ValueError("Yahoo resource clock must be timezone-aware")
        return YahooPlayerWeekPointsResult(
            league_key=league_key, week=week,
            requested_player_keys=keys,
            players=tuple(sorted(players, key=lambda item: item.player_key)),
            missing_player_keys=missing,
            duplicate_player_keys=duplicate_keys,
            retrieved_at=final_time.astimezone(timezone.utc),
        )

    def fetch_normalized_league_truth(
        self, league_key: str, team_keys: Iterable[str], week: int
    ) -> YahooLeagueTruth:
        """Fetch and normalize settings, all teams, standings, and every roster.

        Raw XML exists only in this method's transient memory. The returned
        object contains normalized roster/standing facts and payload hashes,
        never provider XML or OAuth credentials.
        """
        keys = tuple(dict.fromkeys(str(key) for key in team_keys))
        if not league_key or not keys:
            raise ValueError("league_key and team_keys are required")
        if any(not key.startswith(f"{league_key}.t.") for key in keys):
            raise ValueError("every team key must belong to the requested Yahoo league")
        if not isinstance(week, int) or week < 1 or week > 30:
            raise ValueError("week is outside supported range")

        resources = [
            f"league/{league_key}/settings",
            f"league/{league_key}/teams",
            f"league/{league_key}/standings",
            f"game/{league_key.split('.', 1)[0]}/stat_categories",
        ]
        resources.extend(f"team/{team_key}/roster;week={week}" for team_key in keys)
        payloads: dict[str, str] = {}
        retrieved: dict[str, datetime] = {}
        for resource in resources:
            url = f"{self.base_url}/{resource}"
            try:
                payloads[resource] = self.transport(
                    url, self._access_token, self.timeout_seconds
                )
            except Exception as exc:
                raise YahooApiError(
                    f"Yahoo normalized truth request failed: {resource}"
                ) from exc
            stamp = self.clock()
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                raise ValueError("Yahoo resource clock must be timezone-aware")
            retrieved[resource] = stamp.astimezone(timezone.utc)

        try:
            return parse_yahoo_league_truth(
                league_key=league_key,
                expected_team_keys=keys,
                week=week,
                payloads=payloads,
                retrieved_at=retrieved,
            )
        except (ValueError, TypeError) as exc:
            raise YahooApiError("Yahoo league truth failed normalization") from exc
