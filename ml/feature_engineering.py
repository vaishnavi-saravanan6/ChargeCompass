"""Feature preparation for the saved ChargeCompass risk model."""

import math


MODEL_FEATURES = [
    'distance_to_charger_km', 'initial_soc_percent', 'battery_capacity_kwh',
    'vehicle_efficiency_kwh_per_km', 'charging_points', 'operational_status',
    'nearby_alternative_chargers', 'distance_to_next_charger_km', 'traffic_factor',
]


def _number(value, field):
    if value is None or isinstance(value, bool):
        raise ValueError(f'{field} is required and must be numeric')
    try:
        value = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{field} must be numeric') from exc
    if not math.isfinite(value):
        raise ValueError(f'{field} must be finite')
    return value


def _operational_bool(status):
    if isinstance(status, bool):
        return status
    if status is None:
        raise ValueError('operational_status is required')
    normalized = str(status).strip().lower()
    if normalized in {'true', 'operational', 'active', 'available'}:
        return True
    if normalized in {'false', 'not operational', 'temporarily unavailable',
                      'planned for future date', 'partly operational (mixed)',
                      'inactive', 'unavailable'}:
        return False
    raise ValueError(f'Unsupported operational_status: {status}')


def validate_inputs(user_inputs, route_info, charger_info):
    """Validate the minimum inputs required for one charger-risk analysis."""
    user_inputs = user_inputs or {}
    route_info = route_info or {}
    charger_info = charger_info or {}
    required = {
        'initial_soc_percent': user_inputs.get('initial_soc_percent'),
        'battery_capacity_kwh': user_inputs.get('battery_capacity_kwh'),
        'vehicle_efficiency_kwh_per_km': user_inputs.get('vehicle_efficiency_kwh_per_km'),
        'distance_to_charger_km': route_info.get('distance_to_charger_km'),
        'traffic_factor': route_info.get('traffic_factor'),
        'charging_points': charger_info.get('charging_points'),
        'operational_status': charger_info.get('operational_status', charger_info.get('status')),
        'nearby_alternative_chargers': charger_info.get('nearby_alternative_chargers'),
        'distance_to_next_charger_km': route_info.get('distance_to_next_charger_km'),
    }
    errors = []
    values = {}
    for field, value in required.items():
        try:
            values[field] = _operational_bool(value) if field == 'operational_status' else _number(value, field)
        except ValueError as exc:
            errors.append(str(exc))
    if not errors:
        if not 0 <= values['initial_soc_percent'] <= 100:
            errors.append('initial_soc_percent must be between 0 and 100')
        if values['battery_capacity_kwh'] <= 0:
            errors.append('battery_capacity_kwh must be positive')
        if values['vehicle_efficiency_kwh_per_km'] <= 0:
            errors.append('vehicle_efficiency_kwh_per_km must be positive')
        if values['distance_to_charger_km'] < 0:
            errors.append('distance_to_charger_km cannot be negative')
        if values['traffic_factor'] <= 0:
            errors.append('traffic_factor must be positive')
        if values['charging_points'] < 0 or values['nearby_alternative_chargers'] < 0:
            errors.append('charger counts cannot be negative')
        if values['distance_to_next_charger_km'] < 0:
            errors.append('distance_to_next_charger_km cannot be negative')
    if errors:
        raise ValueError('; '.join(errors))
    return values


def calculate_estimated_energy_kwh(distance_to_charger_km, vehicle_efficiency_kwh_per_km, traffic_factor):
    return distance_to_charger_km * vehicle_efficiency_kwh_per_km * traffic_factor


def calculate_arrival_soc_percent(initial_soc_percent, battery_capacity_kwh, estimated_energy_kwh):
    consumed_percent = estimated_energy_kwh / battery_capacity_kwh * 100.0
    return max(0.0, min(100.0, initial_soc_percent - consumed_percent))


def calculate_remaining_usable_range_km(initial_soc_percent, battery_capacity_kwh, efficiency, traffic_factor):
    available_energy = initial_soc_percent / 100.0 * battery_capacity_kwh
    return available_energy / (efficiency * traffic_factor)


def build_model_features(validated):
    """Build exactly nine model features; exclude arrival SOC and identifiers."""
    return {
        'distance_to_charger_km': validated['distance_to_charger_km'],
        'initial_soc_percent': validated['initial_soc_percent'],
        'battery_capacity_kwh': validated['battery_capacity_kwh'],
        'vehicle_efficiency_kwh_per_km': validated['vehicle_efficiency_kwh_per_km'],
        'charging_points': validated['charging_points'],
        'operational_status': str(validated['operational_status']),
        'nearby_alternative_chargers': validated['nearby_alternative_chargers'],
        'distance_to_next_charger_km': validated['distance_to_next_charger_km'],
        'traffic_factor': validated['traffic_factor'],
    }
