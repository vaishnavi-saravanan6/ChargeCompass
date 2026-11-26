"""Independent routing-layer smoke test.

This script supports both a live Google request when configured and a live OSRM
request for development/testing without requiring an API key. The script must not
crash if either provider is unavailable.
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from routing.base import Coordinate, RouteRequest, RoutingError
from routing.charger_matching import (
    find_chargers_near_route,
    find_next_charger,
    load_chargers,
)
from routing.google_routes_client import compute_route as google_compute_route, get_api_key
from routing.osrm_client import compute_route as osrm_compute_route
from routing.route_context import build_route_context


def print_route(route, label='Route'):
    print(f'\n{label}')
    print('provider:', route.provider)
    print('distance_km:', round(route.distance_km, 3))
    print('duration_minutes:', round(route.duration_minutes, 3))
    print('static_duration_minutes:', route.static_duration_minutes)
    print('traffic_factor:', round(route.traffic_factor, 4))
    print('traffic_factor_source:', route.traffic_factor_source)
    print('traffic_supported:', route.traffic_supported)
    print('geometry_type:', route.geometry.get('type'))
    print('geometry_points:', len(route.geometry.get('coordinates', [])))
    print('route_segments:', len(route.route_segments))
    print('warnings:', route.warnings)


def print_charger_summary(candidates):
    print('\nB. Charger matching')
    print('candidate_chargers:', len(candidates))
    for candidate in candidates[:5]:
        print({
            'station_id': candidate['station_id'],
            'station_name': candidate['station_name'],
            'distance_to_route_km': round(candidate['distance_to_route_km'], 3),
            'route_position_km': round(candidate['route_position_km'], 3),
            'charging_points': candidate['charging_points'],
            'static_operational_status': candidate['operational_status'],
        })

    print('\nC. Charger ordering')
    for candidate in candidates[:5]:
        print(candidate['station_id'], round(candidate['route_position_km'], 3), 'km along route')
    if candidates:
        selected = candidates[0]
        next_charger = find_next_charger(selected, candidates)
        print('selected_charger:', selected['station_id'])
        print('next_charger:', next_charger['station_id'] if next_charger else None)
        if next_charger:
            print('distance_after_selected_km:', round(next_charger['distance_after_selected_km'], 3))


def main():
    request = RouteRequest(
        origin=Coordinate(latitude=12.9716, longitude=77.5946),
        destination=Coordinate(latitude=12.9352, longitude=77.6245),
        profile='two_wheeler',
    )

    api_key = get_api_key()
    print('Configured API key:', bool(api_key))
    print('External Google requests planned: 1 if configured, otherwise 0')

    route = None
    if api_key:
        try:
            route = google_compute_route(request, api_key=api_key)
            print_route(route, 'A. Google route')
        except RoutingError as exc:
            print(f'\nGoogle routing failed safely: {exc}')
    else:
        print('\nGoogle request skipped safely: Missing GOOGLE_MAPS_API_KEY configuration.')
        print('Create a local .env from .env.example to run the live request.')

    osrm_route = None
    try:
        osrm_route = osrm_compute_route(request)
        print_route(osrm_route, 'A. OSRM route')
    except RoutingError as exc:
        print(f'\nOSRM routing failed safely: {exc}')

    chargers = load_chargers()
    selected_route = route or osrm_route
    if selected_route is None:
        print('\nNo live route was available from Google or OSRM; skipping charger matching.')
        return

    candidates = find_chargers_near_route(chargers, selected_route.geometry, corridor_km=2.0)
    print_charger_summary(candidates)

    if candidates:
        selected = candidates[0]
        route_info, charger_info = build_route_context(selected_route, selected, candidates)
        print('\nD. Route context smoke test')
        print('route_info_keys:', sorted(route_info.keys()))
        print('charger_info_keys:', sorted(charger_info.keys()))
        print('traffic_factor_in_context:', route_info['traffic_factor'])
        print('next_charger_in_context:', charger_info['next_charger']['station_id'] if charger_info['next_charger'] else None)


if __name__ == '__main__':
    main()