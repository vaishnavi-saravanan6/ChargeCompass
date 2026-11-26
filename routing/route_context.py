"""Adapt normalized routes and matched chargers to Risk Engine inputs."""

from .base import NormalizedRoute
from .charger_matching import count_nearby_operational_alternatives, find_next_charger


def build_route_context(route: NormalizedRoute, selected_charger, candidates):
    """Build route_info and charger_info without duplicating Risk Engine calculations."""
    next_charger = find_next_charger(selected_charger, candidates)
    if next_charger is None:
        next_distance = route.distance_km
    else:
        next_distance = next_charger['distance_after_selected_km']
    alternatives = count_nearby_operational_alternatives(selected_charger, candidates)
    route_info = {
        # These are route-position estimates, not road distances to the charger.
        'distance_to_charger_km': selected_charger['route_position_km'],
        'distance_to_next_charger_km': next_distance,
        'traffic_factor': route.traffic_factor,
        'distance_type': 'geometric route-position estimate',
        'traffic_factor_source': route.traffic_factor_source,
    }
    charger_info = {
        'station_id': selected_charger['station_id'],
        'station_name': selected_charger['station_name'],
        'charging_points': selected_charger['charging_points'],
        'operational_status': selected_charger['operational_status'],
        'nearby_alternative_chargers': alternatives,
        'candidate_found': True,
        'status_source': 'static dataset field; not real-time availability',
        'next_charger': next_charger,
    }
    return route_info, charger_info