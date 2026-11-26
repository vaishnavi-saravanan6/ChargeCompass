"""Open Source Routing Machine (OSRM) development/test routing adapter with mirror fallback."""

from __future__ import annotations

import json
import logging
import time

import requests

from .base import Coordinate, NormalizedRoute, RouteRequest, RouteSegment, RoutingError

logger = logging.getLogger(__name__)

OSRM_BASE_URLS = [
    'https://router.project-osrm.org/route/v1/driving/',
    'https://routing.openstreetmap.de/routed-car/route/v1/driving/',
]
DEFAULT_TIMEOUT_SECONDS = 15


def _validate_coordinate(coordinate: Coordinate, name: str) -> None:
    if not isinstance(coordinate, Coordinate):
        raise RoutingError(f'{name} must be a Coordinate')
    if not -90 <= coordinate.latitude <= 90 or not -180 <= coordinate.longitude <= 180:
        raise RoutingError(f'{name} has invalid latitude/longitude')


def _build_url(base_url: str, request: RouteRequest) -> str:
    _validate_coordinate(request.origin, 'origin')
    _validate_coordinate(request.destination, 'destination')
    if request.profile not in {'two_wheeler', 'driving'}:
        raise RoutingError('OSRM adapter supports the two_wheeler or driving profile')
    origin = f"{request.origin.longitude},{request.origin.latitude}"
    destination = f"{request.destination.longitude},{request.destination.latitude}"
    return f"{base_url}{origin};{destination}?overview=full&geometries=geojson&steps=true"


def _route_segments(route: dict) -> list[RouteSegment]:
    segments = []
    for leg in route.get('legs', []):
        for step in leg.get('steps', []):
            distance = step.get('distance')
            duration = step.get('duration')
            if distance is None or duration is None:
                continue
            geometry = step.get('geometry')
            if geometry is not None and isinstance(geometry, dict):
                geometry = {
                    'type': geometry.get('type', 'LineString'),
                    'coordinates': geometry.get('coordinates', []),
                }
            segments.append(RouteSegment(
                distance_km=float(distance) / 1000.0,
                duration_minutes=float(duration) / 60.0,
                geometry=geometry,
            ))
    if not segments:
        distance = route.get('distance')
        duration = route.get('duration')
        if distance is not None and duration is not None:
            segments.append(RouteSegment(
                distance_km=float(distance) / 1000.0,
                duration_minutes=float(duration) / 60.0,
                geometry={'type': 'LineString', 'coordinates': []},
            ))
    return segments


def compute_route(request: RouteRequest, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> NormalizedRoute:
    """Request one OSRM route and normalize it to the provider-neutral route contract.

    Includes retry logic across primary and secondary public OSRM servers.
    """
    _validate_coordinate(request.origin, 'origin')
    _validate_coordinate(request.destination, 'destination')

    response = None
    last_exception = None

    for base_url in OSRM_BASE_URLS:
        url = _build_url(base_url, request)
        for attempt in range(2):
            try:
                current_timeout = timeout_seconds if attempt == 0 else timeout_seconds + 5
                response = requests.get(url, timeout=current_timeout)
                if response.status_code == 200:
                    break
            except requests.Timeout as exc:
                last_exception = exc
                logger.warning("OSRM timeout on %s (attempt %d): %s", base_url, attempt + 1, exc)
                time.sleep(0.5)
            except requests.RequestException as exc:
                last_exception = exc
                logger.warning("OSRM request exception on %s (attempt %d): %s", base_url, attempt + 1, exc)
                time.sleep(0.5)

        if response is not None and response.status_code == 200:
            break

    if response is None or response.status_code != 200:
        if isinstance(last_exception, requests.Timeout):
            raise RoutingError('Route service is temporarily unavailable due to a network timeout. Please try again.')
        if response is not None:
            raise RoutingError(f'Route service returned status {response.status_code}. Please try again.')
        raise RoutingError('Route service could not be reached. Please check your internet connection and try again.')

    try:
        payload = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise RoutingError('Route service returned invalid data') from exc

    code = payload.get('code')
    if code != 'Ok':
        message = payload.get('message') or 'No route found between these locations.'
        raise RoutingError(f'Routing failed ({code}): {message}')

    routes = payload.get('routes')
    if not isinstance(routes, list) or not routes:
        raise RoutingError('No route could be found connecting these locations.')

    route = routes[0]
    distance = route.get('distance')
    duration = route.get('duration')
    if distance is None or duration is None:
        raise RoutingError('Route response is missing distance or duration data')

    geometry = route.get('geometry')
    if not isinstance(geometry, dict):
        raise RoutingError('Route geometry is missing or invalid')
    coordinates = geometry.get('coordinates')
    if geometry.get('type') != 'LineString' or not isinstance(coordinates, list) or len(coordinates) < 2:
        raise RoutingError('Route geometry is missing a valid LineString with coordinate pairs')

    # OSRM uses [longitude, latitude] order in GeoJSON.
    normalized_geometry = {
        'type': 'LineString',
        'coordinates': coordinates,
    }

    duration_minutes = float(duration) / 60.0
    warnings = [
        'OSRM development routing does not provide live traffic information; traffic_factor is set to 1.0.'
    ]

    return NormalizedRoute(
        distance_km=float(distance) / 1000.0,
        duration_minutes=duration_minutes,
        static_duration_minutes=duration_minutes,
        geometry=normalized_geometry,
        route_segments=_route_segments(route),
        traffic_factor=1.0,
        traffic_factor_source='not_available_osrm',
        traffic_supported=False,
        provider='osrm',
        warnings=warnings,
    )
