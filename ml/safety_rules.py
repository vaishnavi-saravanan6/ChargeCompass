"""Deterministic safety checks kept independent from the ML model."""

RISK_ORDER = {'Low': 0, 'Medium': 1, 'High': 2}
LARGE_GAP_KM = 40.0
CRITICAL_ARRIVAL_SOC_PERCENT = 5.0


def _minimum_risk(current, minimum):
    return minimum if RISK_ORDER[minimum] > RISK_ORDER[current] else current


def evaluate_safety_rules(validated, estimated_energy_kwh, arrival_soc_percent, charger_info):
    """Evaluate safety conditions without calling or depending on the ML model."""
    available_energy_kwh = validated['initial_soc_percent'] / 100.0 * validated['battery_capacity_kwh']
    insufficient_energy = estimated_energy_kwh > available_energy_kwh
    critically_low_arrival_soc = arrival_soc_percent < CRITICAL_ARRIVAL_SOC_PERCENT
    static_non_operational = not validated['operational_status']
    has_alternative = validated['nearby_alternative_chargers'] > 0
    non_operational_without_alternative = static_non_operational and not has_alternative
    large_gap_to_next_charger = validated['distance_to_next_charger_km'] > LARGE_GAP_KM
    candidate_found = charger_info.get('candidate_found', True) is not False

    checks = {
        'insufficient_energy': insufficient_energy,
        'critically_low_arrival_soc': critically_low_arrival_soc,
        'static_non_operational_charger': static_non_operational,
        'non_operational_without_alternative': non_operational_without_alternative,
        'large_gap_to_next_charger': large_gap_to_next_charger,
        'no_suitable_charger_candidate': not candidate_found,
    }
    overrides = []
    minimum_risk = 'Low'
    if insufficient_energy:
        overrides.append('Insufficient energy to reach the selected charger.')
        minimum_risk = _minimum_risk(minimum_risk, 'High')
    if critically_low_arrival_soc:
        overrides.append('Estimated arrival battery is critically low.')
        minimum_risk = _minimum_risk(minimum_risk, 'High')
    if non_operational_without_alternative:
        overrides.append('The charger is statically marked non-operational and no operational alternatives are nearby.')
        minimum_risk = _minimum_risk(minimum_risk, 'High')
    elif static_non_operational:
        overrides.append('The charger is statically marked non-operational; an alternative is available.')
        minimum_risk = _minimum_risk(minimum_risk, 'Medium')
    if large_gap_to_next_charger:
        overrides.append(f'The next charger is more than {LARGE_GAP_KM:.0f} km away.')
        minimum_risk = _minimum_risk(minimum_risk, 'High')
    if not candidate_found:
        overrides.append('No suitable charger candidate was supplied by route analysis.')
        minimum_risk = _minimum_risk(minimum_risk, 'High')
    checks['minimum_risk_from_safety_rules'] = minimum_risk
    checks['available_energy_kwh'] = available_energy_kwh
    checks['status_source'] = 'static dataset field; not real-time availability'
    return checks, overrides