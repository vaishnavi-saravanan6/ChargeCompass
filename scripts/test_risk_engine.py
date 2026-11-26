from pathlib import Path
import sys
from pprint import pprint

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml.risk_engine import analyze_route_risk


BASE_USER = {
    'initial_soc_percent': 70.0,
    'battery_capacity_kwh': 6.0,
    'vehicle_efficiency_kwh_per_km': 0.045,
}


def scenario(distance, soc, status='Operational', alternatives=2, next_distance=15.0, traffic=1.0, candidate_found=True):
    return (
        {**BASE_USER, 'initial_soc_percent': soc},
        {
            'distance_to_charger_km': distance,
            'distance_to_next_charger_km': next_distance,
            'traffic_factor': traffic,
        },
        {
            'station_id': 'demo-station',
            'station_name': 'Demo real-dataset station',
            'charging_points': 2,
            'operational_status': status,
            'nearby_alternative_chargers': alternatives,
            'candidate_found': candidate_found,
        },
    )


TESTS = [
    ('Clearly safe/reachable charger', scenario(5.0, 85.0, alternatives=3, next_distance=10.0)),
    ('Insufficient battery to reach charger', scenario(70.0, 10.0, alternatives=0, next_distance=20.0, traffic=1.2)),
    ('Non-operational charger with no alternatives', scenario(10.0, 70.0, status='Not Operational', alternatives=0, next_distance=20.0)),
    ('Non-operational charger with an alternative', scenario(10.0, 70.0, status='Not Operational', alternatives=2, next_distance=20.0)),
    ('Critically low arrival SOC', scenario(35.0, 15.0, alternatives=1, next_distance=20.0)),
    ('Large gap to next charger', scenario(8.0, 80.0, alternatives=1, next_distance=55.0)),
]


def main():
    for name, inputs in TESTS:
        result = analyze_route_risk(*inputs)
        print(f'\n=== {name} ===')
        print('Important inputs:')
        print('  user:', inputs[0])
        print('  route:', inputs[1])
        print('  charger:', inputs[2])
        print('Calculated energy:', result['battery'].get('estimated_energy_kwh'))
        print('Calculated arrival SOC:', result['battery'].get('arrival_soc_percent'))
        print('ML prediction:', result['ml_risk_level'])
        print('ML probabilities:', result['ml_probabilities'])
        print('Safety checks:')
        pprint(result['safety_checks'])
        print('Safety overrides:', result['safety_overrides'])
        print('Final risk:', result['final_risk_level'])
        print('Reasons:', result['reasons'])
        print('Recommendation:', result['recommendation'])


if __name__ == '__main__':
    main()