import pandas as pd
import numpy as np
import json

def inspect(path='data/chargers_clean.csv'):
    df = pd.read_csv(path, dtype=str)
    # Coerce numeric
    if 'charging_points' in df.columns:
        df['charging_points'] = pd.to_numeric(df['charging_points'], errors='coerce')
    if 'latitude' in df.columns:
        df['latitude'] = pd.to_numeric(df['latitude'], errors='coerce')
    if 'longitude' in df.columns:
        df['longitude'] = pd.to_numeric(df['longitude'], errors='coerce')

    rows = len(df)
    cols = len(df.columns)
    usable_fields = [c for c in df.columns if df[c].notna().sum() > 0]

    status_counts = df['status'].fillna('NA').value_counts().to_dict() if 'status' in df.columns else {}
    op_counts = df['operator'].fillna('NA').apply(lambda s: s.strip() if isinstance(s, str) else s).value_counts().to_dict() if 'operator' in df.columns else {}
    unknown_operators = int((df['operator'].astype(str).str.strip().fillna('') == 'Unknown').sum()) if 'operator' in df.columns else 0
    unknown_cities = int((df['city'].astype(str).str.strip().fillna('') == 'Unknown').sum()) if 'city' in df.columns else 0

    cp_stats = None
    if 'charging_points' in df.columns:
        cp = df['charging_points']
        cp_stats = {
            'count_non_null': int(cp.notna().sum()),
            'missing': int(cp.isna().sum()),
            'min': float(cp.min()) if not pd.isna(cp.min()) else None,
            'max': float(cp.max()) if not pd.isna(cp.max()) else None,
            'mean': float(cp.mean()) if not pd.isna(cp.mean()) else None,
            'median': float(cp.median()) if not pd.isna(cp.median()) else None,
            'suspicious_over_100': int((cp > 100).sum())
        }

    geographic = {}
    if 'country' in df.columns:
        geographic['countries'] = df['country'].dropna().unique().tolist()
    if 'state' in df.columns:
        geographic['states_top20'] = df['state'].dropna().value_counts().head(20).to_dict()
    if 'city' in df.columns:
        geographic['cities_top20'] = df['city'].dropna().value_counts().head(20).to_dict()
    if 'latitude' in df.columns and 'longitude' in df.columns:
        geographic['lat_min'] = float(df['latitude'].min()) if not pd.isna(df['latitude'].min()) else None
        geographic['lat_max'] = float(df['latitude'].max()) if not pd.isna(df['latitude'].max()) else None
        geographic['lon_min'] = float(df['longitude'].min()) if not pd.isna(df['longitude'].min()) else None
        geographic['lon_max'] = float(df['longitude'].max()) if not pd.isna(df['longitude'].max()) else None

    result = {
        'rows': rows,
        'columns': cols,
        'fields': list(df.columns),
        'usable_fields': usable_fields,
        'status_counts': status_counts,
        'operator_total_unique': int(len(op_counts)),
        'unknown_operators_count': unknown_operators,
        'unknown_cities_count': unknown_cities,
        'charging_points_stats': cp_stats,
        'geographic': geographic
    }
    print(json.dumps(result, indent=2))

if __name__ == '__main__':
    inspect()
