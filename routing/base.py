"""Provider-neutral routing contracts."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Coordinate:
    latitude: float
    longitude: float


@dataclass(frozen=True)
class RouteRequest:
    origin: Coordinate
    destination: Coordinate
    profile: str = 'two_wheeler'


@dataclass
class RouteSegment:
    distance_km: float
    duration_minutes: float
    geometry: dict[str, Any] | None = None


@dataclass
class NormalizedRoute:
    distance_km: float
    duration_minutes: float
    static_duration_minutes: float | None
    geometry: dict[str, Any]
    route_segments: list[RouteSegment]
    traffic_factor: float
    traffic_factor_source: str
    traffic_supported: bool
    provider: str
    warnings: list[str] = field(default_factory=list)


class RoutingError(RuntimeError):
    """Raised when a routing provider cannot return a usable route."""