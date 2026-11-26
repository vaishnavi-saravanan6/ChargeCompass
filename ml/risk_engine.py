"""Orchestration layer for ChargeCompass route-risk analysis."""

from .feature_engineering import (
    build_model_features,
    calculate_arrival_soc_percent,
    calculate_estimated_energy_kwh,
    calculate_remaining_usable_range_km,
    validate_inputs,
)
from .risk_model import load_risk_model, predict_risk
from .safety_rules import RISK_ORDER, evaluate_safety_rules


LIMITATIONS = [
    'The Random Forest was trained on synthetic, rule-based labels.',
    'Model metrics and probabilities do not represent real-world EV risk accuracy.',
    'Charger status comes from a static dataset and is not real-time availability.',
    'Battery percentage is manually entered; there is no BMS or hardware connection.',
    'No historical charger reliability data or operator reliability signal is used.',
]


def _max_risk(first, second):
    return first if RISK_ORDER[first] >= RISK_ORDER[second] else second


def _reasons(ml_risk, final_risk, checks, validated, arrival_soc):
    reasons = []
    if checks['insufficient_energy']:
        reasons.append('The estimated trip energy is greater than the battery energy currently available.')
    else:
        reasons.append(f'Estimated arrival battery is {arrival_soc:.1f}%.')
    if checks['critically_low_arrival_soc']:
        reasons.append('Arrival battery is below the critical 5% safety assumption.')
    if checks['static_non_operational_charger']:
        reasons.append('The selected charger is marked non-operational in the static dataset.')
    if validated['nearby_alternative_chargers'] > 0:
        reasons.append(f"{int(validated['nearby_alternative_chargers'])} operational alternative charger(s) were reported nearby.")
    else:
        reasons.append('No operational alternative chargers were reported nearby.')
    if checks['large_gap_to_next_charger']:
        reasons.append('The next charger gap exceeds the two-wheeler prototype threshold.')
    if checks['no_suitable_charger_candidate']:
        reasons.append('Route analysis did not provide a suitable charger candidate.')
    if final_risk != ml_risk:
        reasons.append(f'Safety rules raised the ML result from {ml_risk} to {final_risk}.')
    return reasons


def _recommendation(final_risk, checks):
    if checks['no_suitable_charger_candidate']:
        return 'Do not rely on this route until a suitable charger candidate is found.'
    if checks['insufficient_energy']:
        return 'Do not attempt this leg without charging first or selecting a closer charger.'
    if final_risk == 'High':
        return 'Choose a closer operational charger or add a verified operational alternative before travelling.'
    if final_risk == 'Medium':
        return 'Proceed cautiously and keep the nearby alternative charger available as a fallback.'
    return 'The scenario appears reachable under the supplied assumptions; verify charger status before departure.'


def analyze_route_risk(user_inputs, route_info, charger_info, model=None):
    """Analyze one route-to-charger scenario and return a frontend-ready structure."""
    try:
        validated = validate_inputs(user_inputs, route_info, charger_info)
    except ValueError as exc:
        return {
            'final_risk_level': 'High',
            'ml_risk_level': None,
            'ml_probabilities': {},
            'charger': charger_info or {},
            'route': route_info or {},
            'battery': user_inputs or {},
            'safety_checks': {'invalid_or_missing_inputs': True, 'validation_error': str(exc)},
            'safety_overrides': [f'Cannot safely analyze inputs: {exc}'],
            'reasons': [str(exc)],
            'recommendation': 'Correct the missing or invalid inputs before planning this trip.',
            'limitations': LIMITATIONS,
        }

    estimated_energy = calculate_estimated_energy_kwh(
        validated['distance_to_charger_km'], validated['vehicle_efficiency_kwh_per_km'], validated['traffic_factor']
    )
    arrival_soc = calculate_arrival_soc_percent(
        validated['initial_soc_percent'], validated['battery_capacity_kwh'], estimated_energy
    )
    remaining_range = calculate_remaining_usable_range_km(
        validated['initial_soc_percent'], validated['battery_capacity_kwh'],
        validated['vehicle_efficiency_kwh_per_km'], validated['traffic_factor']
    )
    model_features = build_model_features(validated)
    model = model or load_risk_model()
    ml_result = predict_risk(model, model_features)
    safety_checks, overrides = evaluate_safety_rules(validated, estimated_energy, arrival_soc, charger_info)
    final_risk = _max_risk(ml_result['risk_level'], safety_checks['minimum_risk_from_safety_rules'])

    return {
        'final_risk_level': final_risk,
        'ml_risk_level': ml_result['risk_level'],
        'ml_probabilities': ml_result['probabilities'],
        'model_class_order': ml_result['class_order'],
        'charger': {
            'station_id': charger_info.get('station_id'),
            'station_name': charger_info.get('station_name'),
            'charging_points': validated['charging_points'],
            'operational_status': validated['operational_status'],
            'status_source': 'static dataset field; not real-time availability',
        },
        'route': {
            'distance_to_charger_km': validated['distance_to_charger_km'],
            'distance_to_next_charger_km': validated['distance_to_next_charger_km'],
            'traffic_factor': validated['traffic_factor'],
        },
        'battery': {
            'initial_soc_percent': validated['initial_soc_percent'],
            'battery_capacity_kwh': validated['battery_capacity_kwh'],
            'vehicle_efficiency_kwh_per_km': validated['vehicle_efficiency_kwh_per_km'],
            'estimated_energy_kwh': estimated_energy,
            'arrival_soc_percent': arrival_soc,
            'remaining_usable_range_km': remaining_range,
        },
        'safety_checks': safety_checks,
        'safety_overrides': overrides,
        'reasons': _reasons(ml_result['risk_level'], final_risk, safety_checks, validated, arrival_soc),
        'recommendation': _recommendation(final_risk, safety_checks),
        'limitations': LIMITATIONS,
    }