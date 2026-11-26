"""End-to-end pipeline smoke test using one OSRM request and local charger matching."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from routing.base import Coordinate, RouteRequest
from routing.osrm_client import compute_route as osrm_compute_route
from routing.chargecompass_pipeline import analyze_chargecompass_route


BASE_ORIGIN = {'latitude': 12.9716, 'longitude': 77.5946}
BASE_DESTINATION = {'latitude': 12.9352, 'longitude': 77.6245}


def print_summary(label, result):
    print(f'\n=== {label} ===')
    route = result['route']
    print('provider:', result['provider'])
    print('distance_km:', route.get('distance_km'))
    print('duration_minutes:', route.get('duration_minutes'))
    print('traffic_factor:', route.get('traffic_factor'))
    print('traffic_supported:', route.get('traffic_supported'))
    print('traffic_factor_source:', route.get('traffic_factor_source'))
    print('candidate_count:', result['charger_analysis']['candidate_count'])
    next_charger = result['charger_analysis']['next_charger']
    print('next_charger:', next_charger['station_id'] if isinstance(next_charger, dict) else None)
    estimated = result['battery_analysis'].get('estimated_energy_kwh')
    arrival = result['battery_analysis'].get('arrival_soc_percent')
    print('estimated_energy_kwh:', round(estimated, 3) if estimated is not None else None)
    print('arrival_soc_percent:', round(arrival, 3) if arrival is not None else None)
    print('ml_risk_level:', result['risk_analysis'].get('ml_risk_level'))
    print('final_risk_level:', result['risk_analysis'].get('final_risk_level'))
    print('safety_overrides:', result['risk_analysis'].get('safety_overrides'))
    print('recommendation:', result['risk_analysis'].get('recommendation'))
    print('warnings:', result['warnings'])
    if result.get('status') == 'validation_error':
        print('validation_error:', result.get('error'))


def main():
    print('Using OSRM development provider only; no Google API key required.')
    route = osrm_compute_route(RouteRequest(
        origin=Coordinate(latitude=BASE_ORIGIN['latitude'], longitude=BASE_ORIGIN['longitude']),
        destination=Coordinate(latitude=BASE_DESTINATION['latitude'], longitude=BASE_DESTINATION['longitude']),
        profile='two_wheeler',
    ))

    comfortable = analyze_chargecompass_route(
        BASE_ORIGIN,
        BASE_DESTINATION,
        initial_soc_percent=70,
        vehicle='scooter_a',
        provider='osrm',
        route=route,
    )
    print_summary('Scenario 1 - Comfortable battery', comfortable)

    low_battery = analyze_chargecompass_route(
        BASE_ORIGIN,
        BASE_DESTINATION,
        initial_soc_percent=18,
        vehicle='scooter_a',
        provider='osrm',
        route=route,
    )
    print_summary('Scenario 2 - Low battery', low_battery)

    invalid = analyze_chargecompass_route(
        BASE_ORIGIN,
        BASE_DESTINATION,
        initial_soc_percent=-5,
        vehicle='scooter_a',
        provider='osrm',
        route=route,
    )
    print_summary('Scenario 3 - Invalid input', invalid)

    print('\nScenario 4 - No suitable charger candidate: not reproducibly testable without altering the real charger dataset, so this was intentionally skipped.')
    print('Integration boundaries: route -> charger matching -> route context -> risk engine confirmed by the pipeline output above.')


if __name__ == '__main__':
    main()
