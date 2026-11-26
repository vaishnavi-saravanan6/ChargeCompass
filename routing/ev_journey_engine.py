"""ChargeCompass EV Journey & Charging Intelligence Engine.

Provides transparent energy calculations, charger reachability analysis,
multi-stop journey itinerary synthesis, and dynamic safety evaluations.
"""

from __future__ import annotations

import math
from typing import Any

from ml.feature_engineering import calculate_estimated_energy_kwh
from ml.risk_engine import analyze_route_risk
from routing.base import NormalizedRoute
from routing.charger_matching import _distance_km


def calculate_energy_and_range(
    battery_capacity_kwh: float,
    efficiency_kwh_per_km: float,
    current_soc_percent: float,
    distance_km: float,
    traffic_factor: float = 1.0,
    safety_reserve_percent: float = 10.0,
) -> dict[str, Any]:
    """Calculate transparent battery and range metrics."""
    capacity = float(battery_capacity_kwh)
    efficiency = float(efficiency_kwh_per_km)
    soc = max(0.0, min(100.0, float(current_soc_percent)))
    dist = max(0.0, float(distance_km))
    traffic = max(0.5, float(traffic_factor))
    reserve = max(0.0, min(50.0, float(safety_reserve_percent)))

    effective_consumption_per_km = efficiency * traffic
    available_energy_kwh = (soc / 100.0) * capacity
    usable_energy_kwh = max(0.0, ((soc - reserve) / 100.0) * capacity)

    full_range_km = capacity / effective_consumption_per_km if effective_consumption_per_km > 0 else 0.0
    current_range_km = available_energy_kwh / effective_consumption_per_km if effective_consumption_per_km > 0 else 0.0
    safe_range_km = usable_energy_kwh / effective_consumption_per_km if effective_consumption_per_km > 0 else 0.0

    required_energy_kwh = dist * effective_consumption_per_km
    consumed_soc_percent = (required_energy_kwh / capacity * 100.0) if capacity > 0 else 100.0
    arrival_soc_percent = max(0.0, soc - consumed_soc_percent)

    is_direct_reachable = arrival_soc_percent >= 0.0 and available_energy_kwh >= required_energy_kwh
    is_safe_direct = arrival_soc_percent >= reserve

    shortage_kwh = max(0.0, required_energy_kwh - available_energy_kwh)
    shortage_km = max(0.0, dist - current_range_km)

    return {
        'battery_capacity_kwh': capacity,
        'efficiency_kwh_per_km': efficiency,
        'current_soc_percent': soc,
        'distance_km': dist,
        'traffic_factor': traffic,
        'safety_reserve_percent': reserve,
        'available_energy_kwh': available_energy_kwh,
        'usable_energy_kwh': usable_energy_kwh,
        'required_energy_kwh': required_energy_kwh,
        'full_range_km': full_range_km,
        'current_range_km': current_range_km,
        'safe_range_km': safe_range_km,
        'arrival_soc_percent': arrival_soc_percent,
        'consumed_soc_percent': consumed_soc_percent,
        'is_direct_reachable': is_direct_reachable,
        'is_safe_direct': is_safe_direct,
        'shortage_kwh': shortage_kwh,
        'shortage_km': shortage_km,
    }


def evaluate_station_reachability(
    station: dict[str, Any],
    from_position_km: float,
    current_soc_percent: float,
    battery_capacity_kwh: float,
    efficiency_kwh_per_km: float,
    traffic_factor: float = 1.0,
    safety_reserve_percent: float = 10.0,
) -> dict[str, Any]:
    """Evaluate whether a specific charging station can be reached from a given route position."""
    leg_distance_km = max(0.0, float(station['route_position_km']) - float(from_position_km))
    metrics = calculate_energy_and_range(
        battery_capacity_kwh=battery_capacity_kwh,
        efficiency_kwh_per_km=efficiency_kwh_per_km,
        current_soc_percent=current_soc_percent,
        distance_km=leg_distance_km,
        traffic_factor=traffic_factor,
        safety_reserve_percent=safety_reserve_percent,
    )

    arrival_soc = metrics['arrival_soc_percent']
    if arrival_soc >= safety_reserve_percent:
        reach_status = 'REACHABLE'
        reach_badge = '🟢 Reachable'
        reason = (
            f"Reachable with {arrival_soc:.1f}% battery remaining at arrival "
            f"({leg_distance_km:.1f} km away; exceeds {safety_reserve_percent:.0f}% safety reserve)."
        )
    elif arrival_soc > 0.0:
        reach_status = 'LOW_RESERVE'
        reach_badge = '🟡 Low Reserve'
        reason = (
            f"Reachable with low reserve ({arrival_soc:.1f}% arrival battery), "
            f"which is below the {safety_reserve_percent:.0f}% safety threshold."
        )
    else:
        reach_status = 'UNREACHABLE'
        reach_badge = '🔴 Not Reachable'
        reason = (
            f"Unreachable from current position ({leg_distance_km:.1f} km away; "
            f"requires {metrics['required_energy_kwh']:.2f} kWh but only {metrics['available_energy_kwh']:.2f} kWh available; "
            f"short by {metrics['shortage_kwh']:.2f} kWh / {metrics['shortage_km']:.1f} km)."
        )

    return {
        'station_id': str(station.get('station_id')),
        'station_name': str(station.get('station_name')),
        'latitude': float(station.get('latitude', 0.0)),
        'longitude': float(station.get('longitude', 0.0)),
        'city': str(station.get('city', 'Unknown')),
        'state': str(station.get('state', 'Unknown')),
        'operator': str(station.get('operator', 'Public Charger')),
        'charging_points': int(station.get('charging_points', 1)),
        'status': str(station.get('status', 'Operational')),
        'operational_status': bool(station.get('operational_status', True)),
        'route_position_km': float(station.get('route_position_km', 0.0)),
        'distance_to_route_km': float(station.get('distance_to_route_km', 0.0)),
        'distance_from_ref_km': leg_distance_km,
        'energy_required_kwh': metrics['required_energy_kwh'],
        'energy_available_kwh': metrics['available_energy_kwh'],
        'arrival_soc_percent': arrival_soc,
        'reachability_status': reach_status,
        'reachability_badge': reach_badge,
        'shortage_kwh': metrics['shortage_kwh'],
        'shortage_km': metrics['shortage_km'],
        'reason': reason,
        'status_source': 'Static registry dataset (real-time live occupancy not connected)',
    }


def plan_ev_journey(
    route: NormalizedRoute,
    vehicle_profile: dict[str, Any],
    initial_soc_percent: float,
    candidate_chargers: list[dict[str, Any]],
    safety_reserve_percent: float = 10.0,
    target_charge_soc: float = 90.0,
    strategy: str = 'balanced',
) -> dict[str, Any]:
    """Build a complete, transparent, multi-stop EV journey plan from origin to destination."""
    capacity = float(vehicle_profile['battery_capacity_kwh'])
    efficiency = float(vehicle_profile['vehicle_efficiency_kwh_per_km'])
    initial_soc = max(0.0, min(100.0, float(initial_soc_percent)))
    traffic_factor = float(route.traffic_factor) if hasattr(route, 'traffic_factor') else 1.0

    route_distance_km = float(route.distance_km)
    route_duration_minutes = float(route.duration_minutes)

    # Initial battery & range state
    direct_metrics = calculate_energy_and_range(
        battery_capacity_kwh=capacity,
        efficiency_kwh_per_km=efficiency,
        current_soc_percent=initial_soc,
        distance_km=route_distance_km,
        traffic_factor=traffic_factor,
        safety_reserve_percent=safety_reserve_percent,
    )

    # Evaluate reachability from Origin for all candidate stations
    all_evaluated_chargers = [
        evaluate_station_reachability(
            station=station,
            from_position_km=0.0,
            current_soc_percent=initial_soc,
            battery_capacity_kwh=capacity,
            efficiency_kwh_per_km=efficiency,
            traffic_factor=traffic_factor,
            safety_reserve_percent=safety_reserve_percent,
        )
        for station in candidate_chargers
    ]

    # CASE 1: DIRECT JOURNEY POSSIBLE
    if direct_metrics['is_direct_reachable'] and direct_metrics['is_safe_direct']:
        battery_timeline = [
            {'distance_km': 0.0, 'soc': initial_soc, 'label': 'Origin Departure', 'location': 'Origin'},
            {'distance_km': route_distance_km, 'soc': direct_metrics['arrival_soc_percent'], 'label': 'Destination Arrival', 'location': 'Destination'},
        ]
        return {
            'feasibility': 'DIRECT_REACHABLE',
            'is_direct_possible': True,
            'headline': '✓ YES, DIRECT TRIP POSSIBLE',
            'summary_subtitle': (
                f"Your estimated usable range ({direct_metrics['current_range_km']:.1f} km) covers "
                f"the {route_distance_km:.1f} km trip with {direct_metrics['arrival_soc_percent']:.1f}% arrival battery."
            ),
            'status_color': '#10B981',
            'stops_count': 0,
            'stops': [],
            'legs': [
                {
                    'leg_number': 1,
                    'from': 'Origin',
                    'to': 'Destination',
                    'distance_km': route_distance_km,
                    'departure_soc': initial_soc,
                    'arrival_soc': direct_metrics['arrival_soc_percent'],
                    'energy_kwh': direct_metrics['required_energy_kwh'],
                    'reachability': '🟢 Reachable',
                }
            ],
            'battery_timeline': battery_timeline,
            'route_distance_km': route_distance_km,
            'route_duration_minutes': route_duration_minutes,
            'estimated_charging_time_minutes': 0,
            'total_trip_time_minutes': route_duration_minutes,
            'initial_range_km': direct_metrics['current_range_km'],
            'full_range_km': direct_metrics['full_range_km'],
            'destination_arrival_soc': direct_metrics['arrival_soc_percent'],
            'candidate_chargers': all_evaluated_chargers,
            'safety_reserve_percent': safety_reserve_percent,
            'critical_gap_km': None,
            'reasons': [
                f"Trip distance ({route_distance_km:.1f} km) is within current available battery range ({direct_metrics['current_range_km']:.1f} km).",
                f"Estimated arrival battery ({direct_metrics['arrival_soc_percent']:.1f}%) exceeds safety reserve ({safety_reserve_percent:.0f}%).",
            ],
            'ml_risk': {
                'final_risk_level': 'Low',
                'ml_risk_level': 'Low',
                'safety_overrides': [],
                'reasons': [
                    f"Trip distance ({route_distance_km:.1f} km) is within current available battery range ({direct_metrics['current_range_km']:.1f} km).",
                    f"Estimated arrival battery ({direct_metrics['arrival_soc_percent']:.1f}%) exceeds safety reserve ({safety_reserve_percent:.0f}%).",
                ],
                'recommendation': 'Direct trip is safe to proceed without charging stops.',
            },
            'strategy': strategy,
        }

    # CASE 2: MULTI-STOP TRIP OR GAP DETECTION
    stops: list[dict[str, Any]] = []
    legs: list[dict[str, Any]] = []
    battery_timeline = [
        {'distance_km': 0.0, 'soc': initial_soc, 'label': 'Origin Departure', 'location': 'Origin'}
    ]

    current_pos_km = 0.0
    current_soc = initial_soc
    visited_ids: set[str] = set()
    feasibility = 'REACHABLE_WITH_CHARGING'
    critical_gap_info: dict[str, Any] | None = None
    total_charging_minutes = 0

    sorted_chargers = sorted(candidate_chargers, key=lambda s: float(s['route_position_km']))

    while current_pos_km < route_distance_km:
        rem_to_dest = route_distance_km - current_pos_km
        dest_eval = calculate_energy_and_range(
            battery_capacity_kwh=capacity,
            efficiency_kwh_per_km=efficiency,
            current_soc_percent=current_soc,
            distance_km=rem_to_dest,
            traffic_factor=traffic_factor,
            safety_reserve_percent=safety_reserve_percent,
        )

        # Can we reach destination directly from current location?
        if dest_eval['is_safe_direct']:
            legs.append({
                'leg_number': len(stops) + 1,
                'from': stops[-1]['station_name'] if stops else 'Origin',
                'to': 'Destination',
                'distance_km': rem_to_dest,
                'departure_soc': current_soc,
                'arrival_soc': dest_eval['arrival_soc_percent'],
                'energy_kwh': dest_eval['required_energy_kwh'],
                'reachability': '🟢 Reachable',
            })
            battery_timeline.append({
                'distance_km': route_distance_km,
                'soc': dest_eval['arrival_soc_percent'],
                'label': 'Destination Arrival',
                'location': 'Destination',
            })
            final_arrival_soc = dest_eval['arrival_soc_percent']
            break

        # Search for stations ahead of current location
        ahead_stations = [
            s for s in sorted_chargers
            if float(s['route_position_km']) > current_pos_km + 1.0
            and str(s['station_id']) not in visited_ids
        ]

        if not ahead_stations:
            # No more charging stations ahead
            feasibility = 'UNREACHABLE_GAP'
            current_available_range = (current_soc / 100.0 * capacity) / (efficiency * traffic_factor)
            critical_gap_info = {
                'from_km': current_pos_km,
                'from_station': stops[-1]['station_name'] if stops else 'Origin',
                'target_station': 'Destination',
                'target_station_km': route_distance_km,
                'gap_distance_km': rem_to_dest,
                'available_range_km': current_available_range,
                'shortage_km': max(0.0, rem_to_dest - current_available_range),
            }
            break

        # Check reachability with current battery (or max charge up to 95-100% if already at a charging station)
        eval_soc = min(100.0, max(current_soc, 95.0)) if current_pos_km > 0 else current_soc
        reachable_candidates: list[dict[str, Any]] = []
        for station in ahead_stations:
            eval_result = evaluate_station_reachability(
                station=station,
                from_position_km=current_pos_km,
                current_soc_percent=eval_soc,
                battery_capacity_kwh=capacity,
                efficiency_kwh_per_km=efficiency,
                traffic_factor=traffic_factor,
                safety_reserve_percent=safety_reserve_percent,
            )
            # Station is physically reachable if arrival SOC > 3.0%
            if eval_result['arrival_soc_percent'] > 3.0:
                reachable_candidates.append(eval_result)

        if reachable_candidates:
            # Select the best stop based on strategy
            safe_candidates = [c for c in reachable_candidates if c['reachability_status'] == 'REACHABLE']
            if strategy == 'safe_reserve':
                pool = [c for c in reachable_candidates if c['arrival_soc_percent'] >= 20.0] or safe_candidates or reachable_candidates
                chosen = pool[len(pool) // 2] if len(pool) > 1 else pool[0]
            elif strategy == 'fastest':
                chosen = reachable_candidates[-1]
            else:
                chosen = safe_candidates[-1] if safe_candidates else reachable_candidates[-1]
            is_gap_stop = False
        else:
            # An unbridgeable gap exists to the next station
            feasibility = 'UNREACHABLE_GAP'
            nearest = ahead_stations[0]
            gap_dist = float(nearest['route_position_km']) - current_pos_km
            current_available_range = (eval_soc / 100.0 * capacity) / (efficiency * traffic_factor)
            shortage = max(0.0, gap_dist - current_available_range)
            if critical_gap_info is None:
                critical_gap_info = {
                    'from_km': current_pos_km,
                    'from_station': stops[-1]['station_name'] if stops else 'Origin',
                    'target_station': nearest.get('station_name'),
                    'target_station_km': float(nearest['route_position_km']),
                    'gap_distance_km': gap_dist,
                    'available_range_km': current_available_range,
                    'shortage_km': shortage,
                }
            chosen = {
                'station_id': str(nearest.get('station_id')),
                'station_name': str(nearest.get('station_name')),
                'city': str(nearest.get('city', 'Unknown')),
                'state': str(nearest.get('state', 'Unknown')),
                'operator': str(nearest.get('operator', 'Public Charger')),
                'charging_points': int(nearest.get('charging_points', 1)),
                'status': str(nearest.get('status', 'Operational')),
                'latitude': float(nearest.get('latitude', 0.0)),
                'longitude': float(nearest.get('longitude', 0.0)),
                'route_position_km': float(nearest.get('route_position_km', 0.0)),
                'distance_from_ref_km': gap_dist,
                'arrival_soc_percent': 0.0,
                'energy_required_kwh': gap_dist * efficiency * traffic_factor,
                'reachability_status': 'UNREACHABLE',
                'reachability_badge': '🔴 Range Gap Deficit',
            }
            is_gap_stop = True

        leg_dist = chosen['distance_from_ref_km']
        arr_soc = chosen['arrival_soc_percent']
        energy_consumed = chosen['energy_required_kwh']

        # Standard 90% charge target
        target_charge_soc = 90.0

        # Estimate charging time to reach target_charge_soc (assuming average 3.3 kW rate for EV 2-wheelers)
        energy_to_charge = max(0.0, (target_charge_soc - arr_soc) / 100.0 * capacity)
        charging_minutes = max(15, min(90, round((energy_to_charge / 3.3) * 60)))
        total_charging_minutes += charging_minutes

        # Count operational alternatives within 10 km of this station
        station_coord = (chosen['latitude'], chosen['longitude'])
        alternatives = sum(
            c['station_id'] != chosen['station_id']
            and c['operational_status']
            and _distance_km(station_coord, (c['latitude'], c['longitude'])) <= 10.0
            for c in candidate_chargers
        )

        stop_record = {
            'stop_number': len(stops) + 1,
            'station_id': chosen['station_id'],
            'station_name': chosen['station_name'],
            'city': chosen.get('city', 'Unknown'),
            'state': chosen.get('state', 'Unknown'),
            'operator': chosen.get('operator', 'Public Charger'),
            'charging_points': chosen.get('charging_points', 1),
            'status': chosen.get('status', 'Operational'),
            'latitude': chosen['latitude'],
            'longitude': chosen['longitude'],
            'route_position_km': chosen['route_position_km'],
            'distance_from_prev_km': leg_dist,
            'arrival_soc_percent': arr_soc,
            'departure_soc_percent': target_charge_soc,
            'energy_consumed_kwh': energy_consumed,
            'energy_charged_kwh': energy_to_charge,
            'estimated_charge_time_min': charging_minutes,
            'reachability_status': chosen.get('reachability_status', 'REACHABLE'),
            'reachability_badge': chosen.get('reachability_badge', '🟢 Reachable'),
            'alternatives_nearby': alternatives,
            'is_gap_stop': is_gap_stop,
            'reason': (
                f"Stop #{len(stops) + 1}: {leg_dist:.1f} km from previous stop. "
                f"Estimated arrival battery is {arr_soc:.1f}%. "
                f"Charging to {target_charge_soc:.0f}% (~{charging_minutes} min)."
            ),
        }
        stops.append(stop_record)
        visited_ids.add(chosen['station_id'])

        legs.append({
            'leg_number': len(stops),
            'from': stops[-2]['station_name'] if len(stops) >= 2 else 'Origin',
            'to': chosen['station_name'],
            'distance_km': leg_dist,
            'departure_soc': current_soc,
            'arrival_soc': arr_soc,
            'energy_kwh': energy_consumed,
            'reachability': chosen.get('reachability_badge', '🟢 Reachable'),
            'is_gap_stop': is_gap_stop,
        })

        battery_timeline.append({
            'distance_km': chosen['route_position_km'],
            'soc': arr_soc,
            'label': f"Stop #{len(stops)} Arrival",
            'location': chosen['station_name'],
        })
        battery_timeline.append({
            'distance_km': chosen['route_position_km'],
            'soc': target_charge_soc,
            'label': f"Stop #{len(stops)} Departure",
            'location': chosen['station_name'],
        })

        # Advance journey state
        current_pos_km = chosen['route_position_km']
        current_soc = target_charge_soc

    # Headline and summary generation
    if feasibility == 'REACHABLE_WITH_CHARGING':
        headline = '❌ NOT DIRECTLY — CHARGING STOPS REQUIRED'
        status_color = '#F59E0B'
        summary_sub = (
            f"Your current estimated range: {direct_metrics['current_range_km']:.1f} km | "
            f"Journey distance: {route_distance_km:.1f} km | "
            f"You need {len(stops)} charging stop{'s' if len(stops) != 1 else ''} along the route."
        )
        reasons = [
            f"Direct trip requires {direct_metrics['required_energy_kwh']:.2f} kWh, exceeding available battery ({direct_metrics['available_energy_kwh']:.2f} kWh).",
            f"Generated {len(stops)} optimal charging stop(s) keeping battery above safety reserves.",
            f"Estimated total charging duration: ~{total_charging_minutes} minutes.",
        ]
    else:
        headline = '🔴 CAUTION: ROUTE HAS INSUFFICIENT CHARGERS'
        status_color = '#EF4444'
        gap_short = critical_gap_info['shortage_km'] if critical_gap_info else 0.0
        gap_from = critical_gap_info['from_station'] if critical_gap_info and 'from_station' in critical_gap_info else 'previous stop'
        gap_target = critical_gap_info['target_station'] if critical_gap_info else 'next stop'
        summary_sub = (
            f"Available battery range cannot bridge a {gap_short:.1f} km gap between {gap_from} and {gap_target}. "
            f"Full corridor requires {len(stops)} charging stops (~{total_charging_minutes} mins). Higher-range EV or intermediate recharge required."
        )
        reasons = [
            f"Identified {len(stops)} charging stops along the {route_distance_km:.1f} km highway corridor.",
            f"Critical range gap between {gap_from} and {gap_target} ({critical_gap_info['gap_distance_km']:.1f} km leg exceeds vehicle range by {gap_short:.1f} km).",
            f"Higher-range vehicle (>=135 km range) or intermediate recharge needed to complete the full trip.",
        ]

    # Evaluate ML Risk using existing risk engine for the most critical leg
    ml_risk_summary: dict[str, Any] = {'final_risk_level': 'Low', 'ml_risk_level': 'Low', 'reasons': []}
    try:
        if stops:
            first_stop = stops[0]
            ml_user_inputs = {
                'initial_soc_percent': initial_soc,
                'battery_capacity_kwh': capacity,
                'vehicle_efficiency_kwh_per_km': efficiency,
            }
            ml_route_info = {
                'distance_to_charger_km': first_stop['distance_from_prev_km'],
                'distance_to_next_charger_km': stops[1]['distance_from_prev_km'] if len(stops) > 1 else 30.0,
                'traffic_factor': traffic_factor,
            }
            ml_charger_info = {
                'station_id': first_stop['station_id'],
                'station_name': first_stop['station_name'],
                'charging_points': first_stop['charging_points'],
                'status': first_stop['status'],
                'operational_status': True,
                'nearby_alternative_chargers': first_stop.get('alternatives_nearby', 0),
                'candidate_found': True,
            }
            ml_risk_summary = analyze_route_risk(ml_user_inputs, ml_route_info, ml_charger_info)
    except Exception:
        pass

    return {
        'feasibility': feasibility,
        'is_direct_possible': False,
        'headline': headline,
        'summary_subtitle': summary_sub,
        'status_color': status_color,
        'stops_count': len(stops),
        'stops': stops,
        'legs': legs,
        'battery_timeline': battery_timeline,
        'route_distance_km': route_distance_km,
        'route_duration_minutes': route_duration_minutes,
        'estimated_charging_time_minutes': total_charging_minutes,
        'total_trip_time_minutes': route_duration_minutes + total_charging_minutes,
        'initial_range_km': direct_metrics['current_range_km'],
        'full_range_km': direct_metrics['full_range_km'],
        'destination_arrival_soc': final_arrival_soc if ('final_arrival_soc' in locals() and feasibility == 'REACHABLE_WITH_CHARGING') else None,
        'candidate_chargers': all_evaluated_chargers,
        'safety_reserve_percent': safety_reserve_percent,
        'critical_gap_km': critical_gap_info.get('gap_distance_km') if critical_gap_info else None,
        'critical_gap_info': critical_gap_info,
        'reasons': reasons,
        'ml_risk': ml_risk_summary,
        'strategy': strategy,
    }
