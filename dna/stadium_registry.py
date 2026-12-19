"""Public NFL home-stadium coordinate registry.

The upstream dataset is community-maintained. Stadium coordinates and team
mappings are inferred aggregator evidence. Retractable-roof stadiums remain
classified as retractable; actual roof position at kickoff is never inferred.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import csv
import io
from urllib.request import Request, urlopen

from .models import EvidenceRecord, EvidenceStatus

STADIUM_REGISTRY_URL = (
    "https://raw.githubusercontent.com/greerreNFL/Stadiums/main/data/team_stadiums.csv"
)
SOURCE_NAME = "greerrenfl-stadium-registry"
REQUIRED_COLUMNS = {
    "team", "is_current", "stadium_name", "lat", "lon", "roof_type",
    "city", "state", "country",
}
RETRACTABLE_ROOF_TEAMS = {"ARI", "ATL", "DAL", "HOU", "IND"}
TEAM_ALIASES = {
    "WSH": "WAS", "WAS": "WSH",
    "JAC": "JAX", "JAX": "JAC",
    "LA": "LAR", "LAR": "LA",
    # The registry's current Raiders row is keyed as OAK even though its
    # stadium coordinates describe Allegiant Stadium in Las Vegas.
    "LV": "OAK",
}


class StadiumRegistryError(RuntimeError):
    """Raised when the stadium registry cannot be trusted."""


def _https_get(url: str, timeout: float) -> str:
    request = Request(url, headers={
        "Accept": "text/csv",
        "User-Agent": "DNA-Fantasy-Intelligence/0.1",
    })
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise StadiumRegistryError(f"stadium registry returned HTTP {response.status}")
        return response.read().decode("utf-8")


@dataclass(frozen=True)
class StadiumRegistryRecord:
    team: str
    stadium: str
    latitude: float
    longitude: float
    roof: str
    source_roof_type: str
    city: str
    state: str
    country: str
    retrieved_at: datetime
    evidence: EvidenceRecord


@dataclass(frozen=True)
class StadiumRegistryResult:
    records: tuple[StadiumRegistryRecord, ...]
    retrieved_at: datetime
    expected_team_count: int
    rejected_rows: tuple[str, ...]

    @property
    def complete(self) -> bool:
        teams = [item.team for item in self.records]
        return (
            len(teams) == self.expected_team_count
            and len(set(teams)) == self.expected_team_count
            and not self.rejected_rows
        )

    def for_team(self, abbreviation: str) -> StadiumRegistryRecord:
        key = abbreviation.strip().upper()
        by_team = {item.team: item for item in self.records}
        record = by_team.get(key)
        if record is None and key in TEAM_ALIASES:
            record = by_team.get(TEAM_ALIASES[key])
        if record is None:
            raise KeyError(f"no current stadium mapping for team {key}")
        return record


class NflStadiumRegistryAdapter:
    def __init__(
        self,
        *,
        transport: Callable[[str, float], str] = _https_get,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        timeout_seconds: float = 20.0,
        expected_team_count: int = 32,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if expected_team_count < 1:
            raise ValueError("expected_team_count must be positive")
        self.transport = transport
        self.clock = clock
        self.timeout_seconds = timeout_seconds
        self.expected_team_count = expected_team_count

    def fetch_current_stadiums(self) -> StadiumRegistryResult:
        try:
            payload = self.transport(STADIUM_REGISTRY_URL, self.timeout_seconds)
            reader = csv.DictReader(io.StringIO(payload))
            headers = set(reader.fieldnames or ())
            missing = REQUIRED_COLUMNS - headers
            if missing:
                raise StadiumRegistryError(
                    "stadium registry missing columns: " + ", ".join(sorted(missing))
                )
            rows = list(reader)
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            raise StadiumRegistryError("stadium registry download or CSV parse failed") from exc
        retrieved_at = self.clock()
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise ValueError("stadium registry clock must be timezone-aware")
        retrieved_at = retrieved_at.astimezone(timezone.utc)

        output: list[StadiumRegistryRecord] = []
        rejected: list[str] = []
        seen: set[str] = set()
        for index, row in enumerate(rows, start=2):
            if str(row.get("is_current", "")).strip().casefold() not in {"true", "1", "yes"}:
                continue
            try:
                team = self._text(row.get("team"), "team").upper()
                if team in seen:
                    raise ValueError("duplicate current team mapping")
                stadium = self._text(row.get("stadium_name"), "stadium_name")
                latitude = self._coordinate(row.get("lat"), "latitude", -90, 90)
                longitude = self._coordinate(row.get("lon"), "longitude", -180, 180)
                source_roof = self._text(row.get("roof_type"), "roof_type")
                roof = self._roof_class(team, source_roof)
                city = self._text(row.get("city"), "city")
                state = self._text(row.get("state"), "state")
                country = self._text(row.get("country"), "country")
                evidence = EvidenceRecord(
                    evidence_id=f"stadium-registry-{team}-{stadium.casefold().replace(' ', '-')}",
                    status=EvidenceStatus.INFERRED,
                    source=SOURCE_NAME,
                    retrieved_at=retrieved_at,
                    statement=(
                        f"Community-maintained current home stadium mapping for {team}: "
                        f"{stadium}, {city}, {state}, {country}; roof category {roof}."
                    ),
                    source_url=STADIUM_REGISTRY_URL,
                )
                output.append(StadiumRegistryRecord(
                    team=team, stadium=stadium, latitude=latitude,
                    longitude=longitude, roof=roof, source_roof_type=source_roof,
                    city=city, state=state, country=country,
                    retrieved_at=retrieved_at, evidence=evidence,
                ))
                seen.add(team)
            except (TypeError, ValueError) as exc:
                rejected.append(f"row[{index}]: {exc}")
        return StadiumRegistryResult(
            records=tuple(sorted(output, key=lambda item: item.team)),
            retrieved_at=retrieved_at,
            expected_team_count=self.expected_team_count,
            rejected_rows=tuple(rejected),
        )

    @staticmethod
    def _text(value: object, field: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} is required")
        return value.strip()

    @staticmethod
    def _coordinate(value: object, field: str, minimum: float, maximum: float) -> float:
        try:
            result = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field} must be numeric") from exc
        if not minimum <= result <= maximum:
            raise ValueError(f"{field} is outside valid range")
        return result

    @staticmethod
    def _roof_class(team: str, source_roof: str) -> str:
        normalized = source_roof.strip().casefold()
        if team in RETRACTABLE_ROOF_TEAMS or "retractable" in normalized:
            return "retractable"
        if normalized in {"dome", "fixed", "indoor", "closed"}:
            return "closed"
        if normalized in {"outdoors", "open"}:
            return "open"
        return "unknown"
