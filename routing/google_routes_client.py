"""Google Maps Platform Routes API adapter."""

import json
import os
from pathlib import Path

import requests

from .base import Coordinate, NormalizedRoute, RouteRequest, RouteSegment, RoutingError


ROUTES_URL = 'https://routes.googleapis.com/directions/v2:computeRoutes'
DEFAULT_TIMEOUT_SECONDS = 20


def _load_dotenv_value(name):
    """Read one local .env value without printing or exposing secrets."""
    dotenv_path = Path(__file__).resolve().parents[1] / '.env'
    if not dotenv_path.exists():
        return None
    for line in dotenv_path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        if key.strip() == name:
            return value.strip().strip('"').strip("'")
    return None


def get_api_key():
    return os.getenv('GOOGLE_MAPS_API_KEY') or _load_dotenv_value('GOOGLE_MAPS_API_KEY')


def _duration_seconds(value, field_name):
    if not isinstance(value, str) or not value.endswith('s'):
        raise RoutingError(f'Google response has invalid {field_name}')
    try:
        return float(value[:-1])
    except ValueError as exc:
        raise RoutingError(f'Google response has invalid {field_name}') from exc


def _decode_polyline(encoded):
    """Decode Google's encoded polyline into GeoJSON [longitude, latitude] pairs."""
    if not isinstance(encoded, str) or not encoded:
        raise RoutingError('Google response is missing a valid encoded polyline')
    points = []
    index = latitude = longitude = 0
    while index < len(encoded):
        result = shift = 0
        while True:
            if index >= len(encoded):
                raise RoutingError('Malformed encoded polyline')
            byte = ord(encoded[index]) - 63
            index += 1
            result |= (byte & 0x1F) << shift
            shift += 5
            if byte < 0x20:
                break
        latitude += ~(result >> 1) if result & 1 else result >> 1

        result = shift = 0
        while True:
            if index >= len(encoded):
                raise RoutingError('Malformed encoded polyline')
            byte = ord(encoded[index]) - 63
            index += 1
            result |= (byte & 0x1F) << shift
            shift += 5
            if byte < 0x20:
                break
        longitude += ~(result >> 1) if result & 1 else result >> 1
        points.append([longitude / 1e5, latitude / 1e5])
    if len(points) < 2:
        raise RoutingError('Google response geometry has fewer than two points')
    return points


def _coordinate_payload(coordinate: Coordinate):
    return {'location': {'latLng': {
        'latitude': coordinate.latitude,
        'longitude': coordinate.longitude,
    }}}


def _validate_coordinate(coordinate, name):
    if not isinstance(coordinate, Coordinate):
        raise RoutingError(f'{name} must be a Coordinate')
    if not -90 <= coordinate.latitude <= 90 or not -180 <= coordinate.longitude <= 180:
        raise RoutingError(f'{name} has invalid latitude/longitude')


def _route_segments(route):
    segments = []
    for leg in route.get('legs', []):
        for step in leg.get('steps', []):
            distance = step.get('distanceMeters')
            duration = step.get('staticDuration') or step.get('duration')
            if distance is None or duration is None:
                continue
            segments.append(RouteSegment(
                distance_km=float(distance) / 1000.0,
                duration_minutes=_duration_seconds(duration, 'step duration') / 60.0,
            ))
    return segments


def compute_route(request: RouteRequest, api_key=None, timeout_seconds=DEFAULT_TIMEOUT_SECONDS):
    """Request one traffic-aware TWO_WHEELER route and normalize its response."""
    _validate_coordinate(request.origin, 'origin')
    _validate_coordinate(request.destination, 'destination')
    if request.profile != 'two_wheeler':
        raise RoutingError('Google adapter currently supports only the two_wheeler profile')
    api_key = api_key or get_api_key()
    if not api_key:
        raise RoutingError('Missing GOOGLE_MAPS_API_KEY configuration')

    headers = {
        'Content-Type': 'application/json',
        'X-Goog-Api-Key': api_key,
        'X-Goog-FieldMask': (
            'routes.distanceMeters,routes.duration,routes.staticDuration,'
            'routes.polyline.encodedPolyline,routes.legs.distanceMeters,'
            'routes.legs.duration,routes.legs.staticDuration,'
            'routes.legs.steps.distanceMeters,routes.legs.steps.duration,'
            'routes.legs.steps.staticDuration'
        ),
    }
    body = {
        'origin': _coordinate_payload(request.origin),
        'destination': _coordinate_payload(request.destination),
        'travelMode': 'TWO_WHEELER',
        'routingPreference': 'TRAFFIC_AWARE',
        'computeAlternativeRoutes': False,
        'units': 'METRIC',
        'languageCode': 'en-US',
    }
    try:
        response = requests.post(ROUTES_URL, headers=headers, json=body, timeout=timeout_seconds)
    except requests.Timeout as exc:
        raise RoutingError('Google Routes API request timed out') from exc
    except requests.RequestException as exc:
        raise RoutingError(f'Google Routes API request failed: {exc}') from exc

    if response.status_code >= 400:
        detail = response.text[:300].replace('\n', ' ')
        if response.status_code in {401, 403}:
            detail = 'authentication or API permission error'
        elif response.status_code == 429:
            detail = 'API quota or rate-limit error'
        raise RoutingError(f'Google Routes API HTTP {response.status_code}: {detail}')
    try:
        payload = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise RoutingError('Google Routes API returned invalid JSON') from exc

    routes = payload.get('routes')
    if not isinstance(routes, list) or not routes:
        raise RoutingError('Google Routes API returned no routes')
    route = routes[0]
    if route.get('distanceMeters') is None or route.get('duration') is None:
        raise RoutingError('Google route is missing distance or duration')

    duration_minutes = _duration_seconds(route['duration'], 'duration') / 60.0
    static_duration = route.get('staticDuration')
    warnings = []
    traffic_supported = False
    traffic_factor = 1.0
    traffic_source = 'fallback_no_static_duration'
    static_minutes = None
    if static_duration is not None:
        static_minutes = _duration_seconds(static_duration, 'staticDuration') / 60.0
        if static_minutes > 0 and duration_minutes >= 0:
            traffic_factor = duration_minutes / static_minutes
            traffic_source = 'google_traffic_aware_vs_static_duration'
            traffic_supported = True
        else:
            warnings.append('Static duration was zero or unusable; traffic factor fallback is 1.0.')
    else:
        warnings.append('Google response omitted static duration; traffic factor fallback is 1.0.')

    encoded = (route.get('polyline') or {}).get('encodedPolyline')
    geometry = {'type': 'LineString', 'coordinates': _decode_polyline(encoded)}
    if not traffic_supported:
        warnings.append('traffic_factor is a project fallback, not a live traffic measurement.')

    return NormalizedRoute(
        distance_km=float(route['distanceMeters']) / 1000.0,
        duration_minutes=duration_minutes,
        static_duration_minutes=static_minutes,
        geometry=geometry,
        route_segments=_route_segments(route),
        traffic_factor=traffic_factor,
        traffic_factor_source=traffic_source,
        traffic_supported=traffic_supported,
        provider='google_routes_api',
        warnings=warnings,
    )