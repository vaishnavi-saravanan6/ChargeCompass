"""
Script skeleton to clean `data/chargers_raw.csv` into `data/chargers_clean.csv`.
Will handle missing values, duplicate coordinates, and invalid rows.
"""
import pandas as pd
import numpy as np
import hashlib
import os


def _standardize_connector(ct):
    if pd.isna(ct):
        return 'Unknown'
    s = str(ct).strip().lower()
    # Common normalized values
    if 'type' in s and '2' in s:
        return 'Type2'
    if 'ccs' in s:
        return 'CCS'
    if 'chademo' in s or 'cha' in s:
        return 'CHAdeMO'
    if 'mennekes' in s:
        return 'Mennekes'
    if 'tesla' in s:
        return 'Tesla'
    if 'unknown' in s or s == '':
        return 'Unknown'
    # Fallback: capitalize
    return s.capitalize()


def _valid_coord(lat, lon):
    try:
        if pd.isna(lat) or pd.isna(lon):
            return False
        lat = float(lat)
        lon = float(lon)
        return -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0
    except Exception:
        return False


def _synthetic_reliability_for_id(charger_id):
    # Deterministic pseudo-random value in [0.50, 0.99] based on charger_id
    if pd.isna(charger_id):
        return 0.65
    h = hashlib.sha256(str(charger_id).encode('utf8')).hexdigest()
    v = int(h[:8], 16) / 0xFFFFFFFF
    return 0.50 + v * 0.49


def clean(in_path='data/chargers_raw.csv', out_path='data/chargers_clean.csv'):
    # Prefer the real dataset copy if present (do NOT modify original)
    real_src = 'data/ev_charging_stations_india_cleaned.csv'
    if os.path.exists(real_src):
        in_path = real_src

    if not os.path.exists(in_path):
        raise FileNotFoundError(f"Input file not found: {in_path}")

    # If a raw JSON from Open Charge Map exists and the in_path is that CSV default, prefer reading JSON mapping
    if os.path.exists('data/chargers_raw.json') and in_path == 'data/chargers_raw.csv':
        import json as _json
        with open('data/chargers_raw.json', 'r', encoding='utf8') as f:
            raw = _json.load(f)
        records = raw.get('data') if isinstance(raw, dict) and 'data' in raw else raw
        rows = []
        for poi in records:
            aid = poi.get('ID') or poi.get('id')
            addr = poi.get('AddressInfo', {}) or {}
            connections = poi.get('Connections', []) or []
            operator = (poi.get('OperatorInfo') or {}).get('Title') if poi.get('OperatorInfo') else None
            usage = (poi.get('UsageType') or {}).get('Title') if poi.get('UsageType') else None
            status = (poi.get('StatusType') or {}).get('Title') if poi.get('StatusType') else None
            country = (addr.get('Country') or {}).get('ISOCode') if addr.get('Country') else None
            connector = None
            power_kw = None
            if connections:
                c0 = connections[0]
                connector = (c0.get('ConnectionType') or {}).get('Title') if c0.get('ConnectionType') else None
                power_kw = c0.get('PowerKW') if c0.get('PowerKW') is not None else None
            row = {
                'station_id': aid,
                'station_name': addr.get('Title') or poi.get('AddressLine1') or None,
                'latitude': addr.get('Latitude'),
                'longitude': addr.get('Longitude'),
                'power_kw': power_kw,
                'connector_type': connector,
                'operator': operator,
                'access': usage,
                'status': status,
                'city': addr.get('Town'),
                'state': addr.get('StateOrProvince'),
                'country': country,
                'raw_poi': poi
            }
            rows.append(row)
        df = pd.DataFrame(rows)
        initial_count = len(df)
    else:
        df = pd.read_csv(in_path, comment='#', dtype=str)
        initial_count = len(df)

    # Normalize column names
    df.columns = [c.strip() for c in df.columns]

    # Count literal 'Unknown' entries
    unknown_counts = {c: int((df[c].astype(str).str.strip().fillna('') == 'Unknown').sum()) for c in df.columns}

    # Coerce numeric fields
    if 'latitude' in df.columns:
        df['latitude'] = pd.to_numeric(df['latitude'], errors='coerce')
    if 'longitude' in df.columns:
        df['longitude'] = pd.to_numeric(df['longitude'], errors='coerce')
    if 'charging_points' in df.columns:
        df['charging_points'] = pd.to_numeric(df['charging_points'], errors='coerce').astype('Int64')

    # Identify missing required fields conservatively
    required = ['station_id', 'latitude', 'longitude']
    missing_required_mask = df[required].isnull().any(axis=1) if set(required).issubset(df.columns) else pd.Series([False]*len(df))
    missing_required = df[missing_required_mask]

    # Identify invalid coordinates and remove them from cleaned dataset (can't be used for routing)
    coord_valid_mask = df.apply(lambda r: _valid_coord(r.get('latitude'), r.get('longitude')), axis=1)
    invalid_coords = df[~coord_valid_mask].copy()
    df_clean = df[coord_valid_mask].copy()

    # Remove exact duplicate rows
    exact_dups = int(df_clean.duplicated(keep='first').sum())
    df_clean = df_clean.drop_duplicates(keep='first')

    # Remove duplicate station_id entries conservatively (keep first)
    dup_by_id = 0
    if 'station_id' in df_clean.columns:
        before = len(df_clean)
        df_clean = df_clean.drop_duplicates(subset=['station_id'], keep='first')
        dup_by_id = before - len(df_clean)

    # Normalize text fields
    if 'city' in df_clean.columns:
        df_clean['city'] = df_clean['city'].astype(str).str.strip()
    if 'state' in df_clean.columns:
        def _norm_state(s):
            if pd.isna(s):
                return s
            s2 = str(s).strip()
            if len(s2) <= 3 and s2.isupper():
                return s2
            return s2.title()
        df_clean['state'] = df_clean['state'].apply(_norm_state)

    # Inspect suspicious charging_points but do not drop
    suspicious_cp = pd.DataFrame()
    if 'charging_points' in df_clean.columns:
        suspicious_cp = df_clean[df_clean['charging_points'].notna() & (df_clean['charging_points'] > 100)].copy()

    # Ensure station_id as string
    if 'station_id' in df_clean.columns:
        df_clean['station_id'] = df_clean['station_id'].astype(str)

    # Final output columns
    keep_cols = [c for c in ['station_id','station_name','city','state','country','latitude','longitude','charging_points','status','operator'] if c in df_clean.columns]
    df_out = df_clean[keep_cols].copy()

    # Save cleaned CSV
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    if 'raw_poi' in df_out.columns:
        df_out = df_out.drop(columns=['raw_poi'])
    df_out.to_csv(out_path, index=False)

    # Build report
    report = {
        'input_file': in_path,
        'initial_count': int(initial_count),
        'rows_with_invalid_coords': int(len(invalid_coords)),
        'exact_duplicate_rows_removed': int(exact_dups),
        'duplicate_station_id_removed': int(dup_by_id),
        'final_count': int(len(df_out)),
        'unknown_counts': unknown_counts,
        'suspicious_charging_points_count': int(len(suspicious_cp))
    }

    # Write human-readable markdown report
    report_path = os.path.join('data', 'DATASET_REPORT.md')
    with open(report_path, 'w', encoding='utf8') as f:
        f.write('# ChargeCompass Dataset Report\n\n')
        f.write('## 1. Dataset Information\n\n')
        f.write(f'- Dataset name: EV Charging Stations Dataset – India\n')
        f.write(f'- Source file used (local copy): {in_path}\n')
        f.write('- Dataset type: Real-world EV infrastructure dataset (station-level)\n\n')

        f.write('## 2. Raw Dataset Statistics\n\n')
        f.write(f'- Rows before cleaning: {report["initial_count"]}\n')
        f.write(f'- Number of columns: {len(df.columns)}\n')
        f.write('- Column names:\n')
        for c in df.columns:
            f.write(f'  - {c}\n')
        f.write('\n## 3. Column Description\n\n')
        for c in keep_cols:
            f.write(f'- **{c}**: type {str(df_out[c].dtype)} — used for location/identification or metadata\n')

        f.write('\n## 4. Data Quality\n\n')
        f.write('- Missing values (post-coercion):\n')
        for c in df.columns:
            f.write(f'  - {c}: {int(df[c].isna().sum())} missing\n')
        f.write('\n- Literal `Unknown` counts per column:\n')
        for c, v in unknown_counts.items():
            f.write(f'  - {c}: {v}\n')
        f.write(f"\n- Exact duplicate rows removed: {report['exact_duplicate_rows_removed']}\n")
        f.write(f"- Duplicate rows removed by `station_id`: {report['duplicate_station_id_removed']}\n")
        f.write(f"- Rows with invalid coordinates removed: {report['rows_with_invalid_coords']}\n")

        f.write('\n- Charging points statistics (post-coercion):\n')
        if 'charging_points' in df_out.columns:
            cp = pd.to_numeric(df_out['charging_points'], errors='coerce')
            try:
                f.write(f"  - min: {int(cp.min()) if not pd.isna(cp.min()) else 'NA'}\n")
                f.write(f"  - max: {int(cp.max()) if not pd.isna(cp.max()) else 'NA'}\n")
                f.write(f"  - mean: {float(cp.mean()) if not pd.isna(cp.mean()) else 'NA'}\n")
            except Exception:
                f.write('  - stats: NA\n')
            f.write(f"  - suspicious values (>100): {report['suspicious_charging_points_count']} (listed below)\n")
            if report['suspicious_charging_points_count'] > 0:
                f.write('\n  Suspicious charging_points rows:\n')
                for _, r in suspicious_cp.iterrows():
                    f.write(f"  - station_id={r.get('station_id')} station_name={r.get('station_name')} charging_points={r.get('charging_points')}\n")

        f.write('\n## 5. Cleaning Operations\n\n')
        f.write('- Trimmed whitespace from text fields and normalized state case where safe.\n')
        f.write('- Coerced `latitude`, `longitude` to numeric and removed rows with invalid coordinates.\n')
        f.write('- Coerced `charging_points` to integer where possible; suspicious large values were not deleted but reported.\n')
        f.write('- Removed exact duplicate rows and duplicate entries by `station_id` keeping the first occurrence.\n')

        f.write('\n## 6. Before vs After\n\n')
        f.write(f'Raw rows: {report["initial_count"]}\n')
        f.write(f'Cleaned rows: {report["final_count"]}\n')
        f.write(f'Rows removed: {report["initial_count"] - report["final_count"]}\n')

        f.write('\n## 7. Geographic Coverage\n\n')
        if 'country' in df_out.columns:
            f.write(f'- Countries: {list(df_out["country"].dropna().unique())}\n')
        else:
            f.write('- Countries: []\n')
        if 'state' in df_out.columns:
            f.write(f'- States (top sample): {df_out["state"].value_counts().head(20).to_dict()}\n')
        if 'city' in df_out.columns:
            f.write(f'- Cities (top sample): {df_out["city"].value_counts().head(20).to_dict()}\n')
        if 'latitude' in df_out.columns and 'longitude' in df_out.columns:
            f.write(f'- Latitude range: {df_out["latitude"].min()} to {df_out["latitude"].max()}\n')
            f.write(f'- Longitude range: {df_out["longitude"].min()} to {df_out["longitude"].max()}\n')

        f.write('\n## 8. Important Limitations\n\n')
        f.write('- This dataset does NOT include connector types, connector-level counts, charging power (kW), real-time availability, or historical reliability.\n')
        f.write('- The `status` field is a static record and should not be treated as live availability.\n')
        f.write('- Many `city` and `operator` values are literal `Unknown`.\n')
        f.write('- Some `charging_points` values appear suspicious (e.g., 600) and are reported above.\n')

        f.write('\n## 9. ChargeCompass Usage\n\n')
        f.write('- Use `station_id`, `station_name`, `latitude`, `longitude`, `charging_points`, `status`, `operator` for routing and basic charger-location analysis.\n')
        f.write('- Connector compatibility and charging power are required from other sources to estimate charging times.\n')
        f.write('- Historical reliability must be sourced or synthesized separately and should be clearly labeled synthetic if used.\n')

    return df_out, report, missing_required, invalid_coords


if __name__ == '__main__':
    cleaned, report, missing_required, invalid_coords = clean()
    print('Cleaning report:')
    for k, v in report.items():
        print(f" - {k}: {v}")
    print('\nExample cleaned rows:')
    print(cleaned.head().to_string(index=False))
    if len(missing_required) > 0:
        print('\nRows with missing required fields:')
        print(missing_required.to_string(index=False))
    if len(invalid_coords) > 0:
        print('\nRows with invalid coordinates:')
        print(invalid_coords.to_string(index=False))
    print('\nWrote data/chargers_clean.csv')