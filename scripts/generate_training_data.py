import pandas as pd
import numpy as np
import random
import math
import os

def haversine_km(lat1, lon1, lat2, lon2):
    # Haversine formula
    R = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    return R * (2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))


def label_risk(row):
    # Design assumptions for two-wheeler scenarios (prototype thresholds):
    # HIGH risk if:
    # - vehicle cannot reach the charger with current SOC (estimated energy > available energy)
    # - charger not operational and no nearby operational alternatives
    # - very large gap to next charger (>40 km for two-wheelers)
    # MEDIUM risk if:
    # - arrival SOC low but not critical (5% <= arrival < 20%)
    # - no nearby alternatives and only 1 or fewer plugs
    # - traffic increases uncertainty and arrival SOC is modest (<30%)
    # LOW otherwise
    # Note: these are heuristic project assumptions, not validated thresholds.
    # Check inability to reach first (explicit unsafe case)
    available_kwh = (row.get('initial_soc_percent', 0.0) / 100.0) * row.get('battery_capacity_kwh', 0.0)
    if row.get('estimated_energy_kwh', 0.0) > available_kwh:
        return 'High'
    if (not row['operational_status']) and (row['nearby_alternative_chargers'] == 0):
        return 'High'
    if row.get('distance_to_next_charger_km') is not None and row['distance_to_next_charger_km'] > 40:
        return 'High'

    arrival = row.get('arrival_soc_percent', 0.0)
    if 5 <= arrival < 20:
        return 'Medium'
    if (row['nearby_alternative_chargers'] == 0) and (row['charging_points'] <= 1):
        return 'Medium'
    if row['traffic_factor'] > 1.25 and arrival < 30:
        return 'Medium'

    return 'Low'


def generate(n=6000, out_path='data/training_data.csv', seed=42):
    random.seed(seed)
    np.random.seed(seed)

    chargers = pd.read_csv('data/chargers_clean.csv', dtype=str)
    # coerce useful fields
    chargers['latitude'] = pd.to_numeric(chargers['latitude'], errors='coerce')
    chargers['longitude'] = pd.to_numeric(chargers['longitude'], errors='coerce')
    chargers['charging_points'] = pd.to_numeric(chargers['charging_points'], errors='coerce').fillna(1).astype(int)
    chargers['operational_status'] = chargers['status'].fillna('').str.strip().str.lower() == 'operational'

    latitudes = chargers['latitude'].values
    longitudes = chargers['longitude'].values

    rows = []
    idxs = list(range(len(chargers)))

    for i in range(n):
        idx = random.choice(idxs)
        station = chargers.iloc[idx]

        # distance to charger (km): two-wheeler appropriate distribution (0.5 - 80 km)
        r = random.random()
        if r < 0.7:
            # common short trips: normal around 5 km, sd 4 km, clipped
            d = random.gauss(5.0, 4.0)
            d = max(0.5, min(d, 30.0))
            distance_to_charger_km = round(d, 3)
        elif r < 0.95:
            # medium trips
            distance_to_charger_km = round(random.uniform(30.0, 60.0), 3)
        else:
            # occasional longer trips up to 80 km
            distance_to_charger_km = round(random.uniform(60.0, 80.0), 3)

        # vehicle parameters adjusted for two-wheelers
        battery_capacity_kwh = round(random.uniform(2.0, 10.0), 3)  # two-wheeler prototype sizes
        vehicle_efficiency_kwh_per_km = round(random.uniform(0.03, 0.06), 4)  # 30-60 Wh/km

        # traffic factor (multiplier on energy consumption)
        traffic_factor = round(random.uniform(0.9, 1.3), 3)

        # estimated energy to charger
        estimated_energy_kwh = distance_to_charger_km * vehicle_efficiency_kwh_per_km * traffic_factor

        # initial SOC: sample independent mixture so we get healthy mix of margins
        m = random.random()
        if m < 0.5:
            # comfortable: 60-100%
            initial_soc_percent = round(random.uniform(60.0, 100.0), 3)
        elif m < 0.8:
            # moderate: 30-60%
            initial_soc_percent = round(random.uniform(30.0, 60.0), 3)
        else:
            # low: 5-30%
            initial_soc_percent = round(random.uniform(5.0, 30.0), 3)

        # required percent of battery to reach charger
        required_percent = (estimated_energy_kwh / battery_capacity_kwh) * 100.0
        required_percent = max(required_percent, 0.0)

        # arrival SOC (can be negative theoretically; clamp to 0-100)
        arrival_soc_percent = initial_soc_percent - required_percent
        arrival_soc_percent = round(max(0.0, min(100.0, arrival_soc_percent)), 3)

        # nearby alternatives: count operational stations within 5 km excluding self
        nearby_radius_km = 5.0
        lat0 = station['latitude']
        lon0 = station['longitude']
        dists = []
        for j, (lat2, lon2) in enumerate(zip(latitudes, longitudes)):
            if j == idx:
                dists.append(float('inf'))
                continue
            try:
                d = haversine_km(float(lat0), float(lon0), float(lat2), float(lon2))
            except Exception:
                d = float('inf')
            dists.append(d)
        dists = np.array(dists)
        nearby_count = int(((dists <= nearby_radius_km)).sum())
        # count operational nearby
        op_nearby = 0
        if nearby_count > 0:
            nearby_idxs = np.where(dists <= nearby_radius_km)[0]
            for ni in nearby_idxs:
                if chargers.iloc[ni]['operational_status']:
                    op_nearby += 1

        # distance to next charger (nearest other station)
        finite_dists = dists[np.isfinite(dists)]
        if len(finite_dists) == 0:
            distance_to_next_charger_km = None
        else:
            distance_to_next_charger_km = float(np.nanmin(finite_dists))

        row = {
            'station_id': station['station_id'],
            'station_name': station.get('station_name', ''),
            'distance_to_charger_km': round(distance_to_charger_km, 3),
            'initial_soc_percent': round(float(initial_soc_percent), 3),
            'battery_capacity_kwh': round(float(battery_capacity_kwh), 3),
            'vehicle_efficiency_kwh_per_km': round(float(vehicle_efficiency_kwh_per_km), 3),
            'estimated_energy_kwh': round(float(estimated_energy_kwh), 3),
            'arrival_soc_percent': round(float(arrival_soc_percent), 3),
            'charging_points': int(station['charging_points']) if not pd.isna(station['charging_points']) else 1,
            'operational_status': bool(station['operational_status']),
            'nearby_alternative_chargers': int(op_nearby),
            'distance_to_next_charger_km': round(distance_to_next_charger_km, 3) if distance_to_next_charger_km is not None else None,
            'traffic_factor': float(traffic_factor)
        }

        # label
        row['risk_level'] = label_risk(row)
        rows.append(row)

    df_out = pd.DataFrame(rows)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    df_out.to_csv(out_path, index=False)

    # Basic validation
    summary = {
        'rows': len(df_out),
        'columns': len(df_out.columns),
        'feature_names': list(df_out.columns),
        'missing_values': df_out.isna().sum().to_dict(),
        'duplicate_rows': int(df_out.duplicated().sum()),
        'class_distribution': df_out['risk_level'].value_counts().to_dict(),
        'numerical_stats': {
            'distance_to_charger_km': {'min': float(df_out['distance_to_charger_km'].min()), 'max': float(df_out['distance_to_charger_km'].max()), 'mean': float(df_out['distance_to_charger_km'].mean())},
            'initial_soc_percent': {'min': float(df_out['initial_soc_percent'].min()), 'max': float(df_out['initial_soc_percent'].max()), 'mean': float(df_out['initial_soc_percent'].mean())},
            'arrival_soc_percent': {'min': float(df_out['arrival_soc_percent'].min()), 'max': float(df_out['arrival_soc_percent'].max()), 'mean': float(df_out['arrival_soc_percent'].mean())},
            'estimated_energy_kwh': {'min': float(df_out['estimated_energy_kwh'].min()), 'max': float(df_out['estimated_energy_kwh'].max()), 'mean': float(df_out['estimated_energy_kwh'].mean())},
            'battery_capacity_kwh': {'min': float(df_out['battery_capacity_kwh'].min()), 'max': float(df_out['battery_capacity_kwh'].max()), 'mean': float(df_out['battery_capacity_kwh'].mean())}
        }
    }

    print('Generated', out_path)
    print('Summary:')
    import json
    print(json.dumps(summary, indent=2))
    return df_out, summary


if __name__ == '__main__':
    generate()
"""
Script to generate synthetic training data for the risk classifier.
Records will be explicitly synthetic; used for teaching and prototyping only.
"""
import pandas as pd
import numpy as np


def generate(n=500):
    rng = np.random.default_rng(42)
    distance_km = rng.uniform(1, 50, size=n)
    duration_min = distance_km / rng.uniform(20, 40) * 60
    initial_soc = rng.integers(5, 100, size=n)
    traffic_factor = rng.uniform(0.8, 1.5, size=n)
    avg_charger_reliability = rng.uniform(0.5, 0.99, size=n)
    # Simple synthetic label: higher risk when estimated energy > available energy or low reliability
    efficiency = 35  # wh/km placeholder
    estimated_kwh = distance_km * efficiency / 1000.0
    battery_kwh = 3.0
    risk = ((estimated_kwh > (battery_kwh * (initial_soc/100.0))) | (avg_charger_reliability < 0.7)).astype(int)
    df = pd.DataFrame({
        'distance_km': distance_km,
        'duration_min': duration_min,
        'initial_soc_percent': initial_soc,
        'traffic_factor': traffic_factor,
        'avg_charger_reliability': avg_charger_reliability,
        'estimated_energy_kwh': estimated_kwh,
        'risk_label': risk
    })
    return df

if __name__ == '__main__':
    df = generate(500)
    df.to_csv('data/routes_training.csv', index=False)
    print('Wrote data/routes_training.csv (synthetic)')