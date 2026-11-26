"""Match real charger stations to a normalized route geometry."""

import math
from pathlib import Path

import pandas as pd


DEFAULT_CHARGER_PATH = Path(__file__).resolve().parents[1] / 'data' / 'chargers_clean.csv'
EARTH_RADIUS_KM = 6371.0


def load_chargers(path=DEFAULT_CHARGER_PATH):
    """Load station metadata without modifying the source CSV."""
    frame = pd.read_csv(path, dtype=str)
    required = {'station_id', 'station_name', 'latitude', 'longitude', 'charging_points', 'status'}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f'Charger dataset is missing columns: {sorted(missing)}')
    frame['latitude'] = pd.to_numeric(frame['latitude'], errors='coerce')
    frame['longitude'] = pd.to_numeric(frame['longitude'], errors='coerce')
    frame['charging_points'] = pd.to_numeric(frame['charging_points'], errors='coerce').fillna(0)
    frame = frame.dropna(subset=['latitude', 'longitude']).copy()
    return frame


def _xy(latitude, longitude, reference_latitude):
    scale = math.cos(math.radians(reference_latitude))
    return (
        math.radians(longitude) * EARTH_RADIUS_KM * scale,
        math.radians(latitude) * EARTH_RADIUS_KM,
    )


def _distance_km(first, second):
    lat1, lon1 = first
    lat2, lon2 = second
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = math.sin(d_lat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2
    return EARTH_RADIUS_KM * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _project_point(point, start, end, reference_latitude):
    px, py = _xy(point[0], point[1], reference_latitude)
    sx, sy = _xy(start[0], start[1], reference_latitude)
    ex, ey = _xy(end[0], end[1], reference_latitude)
    dx, dy = ex - sx, ey - sy
    denominator = dx * dx + dy * dy
    t = 0.0 if denominator == 0 else ((px - sx) * dx + (py - sy) * dy) / denominator
    t = max(0.0, min(1.0, t))
    projected = (sx + t * dx, sy + t * dy)
    distance = math.hypot(px - projected[0], py - projected[1])
    segment_length = math.hypot(dx, dy)
    return distance, t, segment_length


def project_charger_onto_route(charger, geometry):
    """Return geometric distance and approximate route position for one charger."""
    coordinates = geometry.get('coordinates', [])
    if len(coordinates) < 2:
        raise ValueError('Route geometry must contain at least two points')
    point = (float(charger['latitude']), float(charger['longitude']))
    reference_latitude = sum(float(pair[1]) for pair in coordinates) / len(coordinates)
    best = None
    cumulative = 0.0
    for start_pair, end_pair in zip(coordinates, coordinates[1:]):
        start = (float(start_pair[1]), float(start_pair[0]))
        end = (float(end_pair[1]), float(end_pair[0]))
        distance, fraction, segment_length = _project_point(point, start, end, reference_latitude)
        candidate = {
            'distance_to_route_km': distance,
            'route_position_km': cumulative + fraction * segment_length,
        }
        if best is None or candidate['distance_to_route_km'] < best['distance_to_route_km']:
            best = candidate
        cumulative += segment_length
    return best


def calculate_point_to_route_distance(charger, geometry):
    """Calculate geometric point-to-polyline distance in kilometres."""
    return project_charger_onto_route(charger, geometry)['distance_to_route_km']


def _is_operational(status):
    return str(status).strip().lower() == 'operational'


def find_chargers_near_route(chargers, geometry, corridor_km=2.0):
    """Find stations within a configurable geometric corridor of the route."""
    coordinates = geometry.get('coordinates', [])
    if len(coordinates) < 2:
        raise ValueError('Route geometry must contain at least two points')
    min_lon = min(float(pair[0]) for pair in coordinates)
    max_lon = max(float(pair[0]) for pair in coordinates)
    min_lat = min(float(pair[1]) for pair in coordinates)
    max_lat = max(float(pair[1]) for pair in coordinates)
    lat_padding = corridor_km / 111.0
    lon_padding = corridor_km / max(111.0 * math.cos(math.radians((min_lat + max_lat) / 2)), 1.0)
    prefiltered = chargers[
        chargers['latitude'].between(min_lat - lat_padding, max_lat + lat_padding)
        & chargers['longitude'].between(min_lon - lon_padding, max_lon + lon_padding)
    ]
    candidates = []
    for _, station in prefiltered.iterrows():
        projection = project_charger_onto_route(station, geometry)
        if projection['distance_to_route_km'] <= corridor_km:
            candidates.append({
                'station_id': str(station['station_id']),
                'station_name': str(station['station_name']),
                'city': str(station.get('city', 'Unknown')),
                'state': str(station.get('state', 'Unknown')),
                'operator': str(station.get('operator', 'Public Charger')),
                'latitude': float(station['latitude']),
                'longitude': float(station['longitude']),
                'charging_points': int(station['charging_points']),
                'status': str(station['status']),
                'operational_status': _is_operational(station['status']),
                'distance_to_route_km': projection['distance_to_route_km'],
                'route_position_km': projection['route_position_km'],
                'distance_type': 'geometric point-to-route estimate',
            })
    return sorted(candidates, key=lambda item: item['route_position_km'])


def find_next_charger(selected_charger, candidates):
    """Find the next candidate by route position, not geographic proximity."""
    selected_position = selected_charger['route_position_km']
    later = [
        candidate for candidate in candidates
        if candidate['station_id'] != selected_charger['station_id']
        and candidate['route_position_km'] > selected_position
    ]
    if not later:
        return None
    next_charger = min(later, key=lambda item: item['route_position_km'])
    return {
        **next_charger,
        'distance_after_selected_km': next_charger['route_position_km'] - selected_position,
        'distance_type': 'geometric route-position estimate',
    }


def count_nearby_operational_alternatives(selected_charger, candidates, radius_km=5.0):
    """Count other operational stations near a selected candidate using static status."""
    return sum(
        candidate['station_id'] != selected_charger['station_id']
        and candidate['operational_status']
        and _distance_km(
            (selected_charger['latitude'], selected_charger['longitude']),
            (candidate['latitude'], candidate['longitude']),
        ) <= radius_km
        for candidate in candidates
    )