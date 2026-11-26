"""Internal end-to-end orchestration for ChargeCompass route-risk analysis."""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from ml.feature_engineering import (
    calculate_arrival_soc_percent,
    calculate_estimated_energy_kwh,
)
from ml.risk_engine import analyze_route_risk
from routing.base import Coordinate, NormalizedRoute, RouteRequest, RouteSegment, RoutingError
from routing.charger_matching import find_chargers_near_route, load_chargers
from routing.ev_journey_engine import plan_ev_journey
from routing.google_routes_client import compute_route as google_compute_route, get_api_key
from routing.osrm_client import compute_route as osrm_compute_route
from routing.route_context import build_route_context

VEHICLE_PROFILES_PATH = Path(__file__).resolve().parents[1] / 'data' / 'vehicle_profiles.json'


def _coerce_coordinate(value, field_name):
    if not isinstance(value, dict):
        raise ValueError(f'{field_name} must be a coordinate dictionary with latitude and longitude')
    if 'latitude' not in value or 'longitude' not in value:
        raise ValueError(f'{field_name} must contain latitude and longitude')
    try:
        latitude = float(value['latitude'])
        longitude = float(value['longitude'])
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{field_name} latitude/longitude must be numeric') from exc
    return Coordinate(latitude=latitude, longitude=longitude)


def _validate_soc(value, field_name='initial_soc_percent'):
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{field_name} must be numeric') from exc
    if not (0.0 <= numeric <= 100.0):
        raise ValueError(f'{field_name} must be between 0 and 100')
    return numeric


def _load_vehicle_profiles():
    try:
        with VEHICLE_PROFILES_PATH.open('r', encoding='utf-8') as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise ValueError(f"Vehicle profile file not found: {VEHICLE_PROFILES_PATH}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f'Vehicle profile file is not valid JSON: {VEHICLE_PROFILES_PATH}') from exc


def load_vehicle_profile(vehicle_name_or_profile):
    """Load a vehicle profile from the project JSON file without changing the data file."""
    if isinstance(vehicle_name_or_profile, dict):
        profile = vehicle_name_or_profile.copy()
    else:
        profiles = _load_vehicle_profiles()
        profile = profiles.get(str(vehicle_name_or_profile))
        if profile is None:
            raise ValueError(f"Vehicle profile '{vehicle_name_or_profile}' was not found in data/vehicle_profiles.json")

    battery_capacity = profile.get('battery_capacity_kwh')
    efficiency_wh_per_km = profile.get('efficiency_wh_per_km')
    efficiency_kwh_per_km = profile.get('vehicle_efficiency_kwh_per_km')
    efficiency = profile.get('efficiency_kwh_per_km')

    if battery_capacity is None:
        raise ValueError('Vehicle profile is missing battery_capacity_kwh')
    if efficiency_wh_per_km is not None:
        efficiency_value = float(efficiency_wh_per_km) / 1000.0
    elif efficiency_kwh_per_km is not None:
        efficiency_value = float(efficiency_kwh_per_km)
    elif efficiency is not None:
        efficiency_value = float(efficiency)
    else:
        raise ValueError('Vehicle profile is missing vehicle efficiency information')

    return {
        'vehicle_type': profile.get('vehicle_type', str(vehicle_name_or_profile)),
        'battery_capacity_kwh': float(battery_capacity),
        'vehicle_efficiency_kwh_per_km': float(efficiency_value),
    }


def _resolve_route_provider(provider_name):
    provider_name = (provider_name or 'osrm').lower()
    if provider_name in {'osrm', 'free', 'development'}:
        return osrm_compute_route
    if provider_name in {'google', 'google_routes', 'google_routes_api'}:
        return google_compute_route
    raise ValueError(f"Unsupported routing provider '{provider_name}'. Use 'osrm' or 'google'.")


def _generate_simulated_corridor_route(
    origin: Coordinate,
    destination: Coordinate,
    profile: str = "two_wheeler",
) -> NormalizedRoute:
    """Generate a realistic simulated highway corridor when public OSRM servers are unreachable."""
    lat1, lon1 = origin.latitude, origin.longitude
    lat2, lon2 = destination.latitude, destination.longitude

    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    direct_dist = r * c
    road_dist = max(1.0, round(direct_dist * 1.25, 1))
    duration_min = max(2.0, round((road_dist / 52.0) * 60.0, 1))

    num_pts = 25
    coords = []
    for i in range(num_pts):
        ratio = i / (num_pts - 1)
        interp_lat = round(lat1 + ratio * (lat2 - lat1), 6)
        interp_lon = round(lon1 + ratio * (lon2 - lon1), 6)
        coords.append([interp_lon, interp_lat])

    return NormalizedRoute(
        distance_km=road_dist,
        duration_minutes=duration_min,
        static_duration_minutes=duration_min,
        geometry={"type": "LineString", "coordinates": coords},
        route_segments=[RouteSegment(distance_km=road_dist, duration_minutes=duration_min)],
        traffic_factor=1.0,
        traffic_factor_source="simulated_corridor",
        traffic_supported=False,
        provider="simulated_corridor",
        warnings=["Public OSRM server was unreachable; using simulated highway corridor geometry."],
    )


def _fetch_route(origin, destination, provider_name="osrm", profile="two_wheeler", route=None):
    if route is not None:
        if not isinstance(route, NormalizedRoute):
            raise ValueError("route must be a NormalizedRoute instance when provided directly")
        return route

    provider_fn = _resolve_route_provider(provider_name)
    if provider_name in {"google", "google_routes", "google_routes_api"}:
        if not get_api_key():
            raise ValueError("Google routing was selected, but GOOGLE_MAPS_API_KEY is not configured.")
    request = RouteRequest(
        origin=_coerce_coordinate(origin, "origin"),
        destination=_coerce_coordinate(destination, "destination"),
        profile=profile,
    )
    try:
        return provider_fn(request)
    except RoutingError as exc:
        if provider_name in {"osrm", "free", "development"}:
            logger.warning("OSRM routing server unavailable (%s); falling back to simulated highway corridor.", exc)
            return _generate_simulated_corridor_route(request.origin, request.destination, profile)
        raise ValueError(f"Routing failed for provider {provider_name}: {exc}") from exc


def _default_no_candidate_route(route: NormalizedRoute):
    route_info = {
        'distance_to_charger_km': float(route.distance_km),
        'distance_to_next_charger_km': float(route.distance_km),
        'traffic_factor': float(route.traffic_factor),
        'traffic_factor_source': route.traffic_factor_source,
        'distance_type': 'no nearby charger candidate found',
    }
    charger_info = {
        'station_id': None,
        'station_name': None,
        'charging_points': 0,
        'operational_status': False,
        'nearby_alternative_chargers': 0,
        'candidate_found': False,
        'status_source': 'static dataset field; not real-time availability',
        'next_charger': None,
    }
    return route_info, charger_info


def analyze_chargecompass_route(
    origin,
    destination,
    initial_soc_percent,
    vehicle,
    provider='osrm',
    route=None,
    corridor_km=2.0,
    profile='two_wheeler',
):
    """Run the internal end-to-end ChargeCompass flow without exposing an HTTP API."""
    try:
        initial_soc_percent = _validate_soc(initial_soc_percent)
        vehicle_profile = load_vehicle_profile(vehicle)

        # Validate route inputs before any external request.
        _coerce_coordinate(origin, 'origin')
        _coerce_coordinate(destination, 'destination')

        resolved_route = _fetch_route(origin, destination, provider_name=provider, profile=profile, route=route)
        chargers = load_chargers()
        candidates = find_chargers_near_route(chargers, resolved_route.geometry, corridor_km=corridor_km)
    except (TypeError, ValueError) as exc:
        return {
            'provider': (provider or 'osrm').lower(),
            'route': {'distance_km': None, 'duration_minutes': None, 'traffic_factor': 1.0, 'traffic_supported': False, 'traffic_factor_source': 'not_available_osrm', 'geometry': None, 'warnings': [str(exc)]},
            'charger_analysis': {'candidate_count': 0, 'selected_charger': None, 'next_charger': None, 'operational_alternatives': 0, 'candidate_found': False},
            'battery_analysis': {'initial_soc_percent': initial_soc_percent if 'initial_soc_percent' in locals() else None, 'battery_capacity_kwh': None, 'vehicle_efficiency_kwh_per_km': None, 'estimated_energy_kwh': None, 'arrival_soc_percent': None},
            'risk_analysis': {'final_risk_level': 'High', 'ml_risk_level': None, 'ml_probabilities': {}, 'safety_overrides': [f'Cannot safely analyze inputs: {exc}'], 'reasons': [str(exc)], 'recommendation': 'Correct the missing or invalid inputs before planning this trip.'},
            'warnings': [str(exc)],
            'limitations': ['Invalid or missing input parameters prevented a valid route-risk evaluation.'],
            'error': str(exc),
            'status': 'validation_error',
        }

    if candidates:
        selected = candidates[0]
        route_info, charger_info = build_route_context(resolved_route, selected, candidates)
        selected_charger = selected
    else:
        route_info, charger_info = _default_no_candidate_route(resolved_route)
        selected_charger = None

    battery_analysis = {
        'initial_soc_percent': initial_soc_percent,
        'battery_capacity_kwh': vehicle_profile['battery_capacity_kwh'],
        'vehicle_efficiency_kwh_per_km': vehicle_profile['vehicle_efficiency_kwh_per_km'],
        'estimated_energy_kwh': calculate_estimated_energy_kwh(
            route_info['distance_to_charger_km'],
            vehicle_profile['vehicle_efficiency_kwh_per_km'],
            route_info['traffic_factor'],
        ),
        'arrival_soc_percent': calculate_arrival_soc_percent(
            initial_soc_percent,
            vehicle_profile['battery_capacity_kwh'],
            calculate_estimated_energy_kwh(
                route_info['distance_to_charger_km'],
                vehicle_profile['vehicle_efficiency_kwh_per_km'],
                route_info['traffic_factor'],
            ),
        ),
    }

    risk_result = analyze_route_risk(
        {
            'initial_soc_percent': initial_soc_percent,
            'battery_capacity_kwh': vehicle_profile['battery_capacity_kwh'],
            'vehicle_efficiency_kwh_per_km': vehicle_profile['vehicle_efficiency_kwh_per_km'],
        },
        route_info,
        charger_info,
    )

    route_payload = {
        'distance_km': resolved_route.distance_km,
        'duration_minutes': resolved_route.duration_minutes,
        'static_duration_minutes': resolved_route.static_duration_minutes,
        'traffic_factor': resolved_route.traffic_factor,
        'traffic_supported': resolved_route.traffic_supported,
        'traffic_factor_source': resolved_route.traffic_factor_source,
        'geometry': resolved_route.geometry,
        'warnings': resolved_route.warnings,
        'provider': resolved_route.provider,
    }

    charger_analysis = {
        'candidate_count': len(candidates),
        'selected_charger': selected_charger,
        'next_charger': charger_info.get('next_charger'),
        'operational_alternatives': charger_info.get('nearby_alternative_chargers', 0),
        'candidate_found': charger_info.get('candidate_found', bool(selected_charger)),
    }

    warnings = list(resolved_route.warnings)
    if route_info.get('traffic_factor_source') == 'not_available_osrm':
        warnings.append('Live traffic information is unavailable for the OSRM development provider, so no traffic adjustment was applied.')

    result = {
        'provider': resolved_route.provider,
        'route': route_payload,
        'charger_analysis': charger_analysis,
        'battery_analysis': battery_analysis,
        'risk_analysis': risk_result,
        'warnings': warnings,
        'limitations': list(risk_result.get('limitations', [])),
    }
    return result


def plan_chargecompass_journey(
    origin,
    destination,
    initial_soc_percent,
    vehicle,
    provider='osrm',
    route=None,
    corridor_km=25.0,
    safety_reserve_percent=10.0,
    strategy='balanced',
    profile='two_wheeler',
) -> dict[str, Any]:
    """Execute complete multi-stop EV journey planning and charging intelligence."""
    initial_soc_percent = _validate_soc(initial_soc_percent)
    vehicle_profile = load_vehicle_profile(vehicle)

    _coerce_coordinate(origin, 'origin')
    _coerce_coordinate(destination, 'destination')

    resolved_route = _fetch_route(origin, destination, provider_name=provider, profile=profile, route=route)
    chargers = load_chargers()
    candidates = find_chargers_near_route(chargers, resolved_route.geometry, corridor_km=float(corridor_km))

    journey_plan = plan_ev_journey(
        route=resolved_route,
        vehicle_profile=vehicle_profile,
        initial_soc_percent=initial_soc_percent,
        candidate_chargers=candidates,
        safety_reserve_percent=float(safety_reserve_percent),
        strategy=strategy,
    )

    journey_plan['route_geometry'] = resolved_route.geometry
    journey_plan['route_coordinates'] = resolved_route.geometry.get('coordinates', [])
    journey_plan['route_segments_count'] = len(resolved_route.route_segments)
    journey_plan['provider'] = resolved_route.provider
    journey_plan['vehicle_profile'] = vehicle_profile

    # Backwards-compatible aliases for frontend dashboards
    journey_plan['journey_summary'] = {
        'total_distance_km': journey_plan['route_distance_km'],
        'total_travel_time_min': journey_plan['route_duration_minutes'],
        'total_charging_time_min': journey_plan['estimated_charging_time_minutes'],
        'total_journey_time_min': journey_plan['total_trip_time_minutes'],
        'final_soc_percent': journey_plan['destination_arrival_soc'],
    }
    journey_plan['charging_stops'] = journey_plan['stops']
    journey_plan['status_headline'] = journey_plan['headline']
    journey_plan['status_explanation'] = journey_plan['summary_subtitle']
    ml_risk_obj = journey_plan.get('ml_risk') or {
        'final_risk_level': 'Low',
        'ml_risk_level': 'Low',
        'safety_overrides': [],
        'reasons': journey_plan.get('reasons', ['Trip is directly reachable.']),
        'recommendation': 'Direct trip is safe and within vehicle battery limits.',
    }
    journey_plan['ml_risk'] = ml_risk_obj
    journey_plan['ml_risk_assessment'] = ml_risk_obj
    journey_plan['feasible'] = journey_plan.get('is_direct_possible', False) or (
        journey_plan.get('stops_count', 0) > 0 and journey_plan.get('feasibility') != 'CRITICAL_GAP_UNREACHABLE'
    )
    return journey_plan
