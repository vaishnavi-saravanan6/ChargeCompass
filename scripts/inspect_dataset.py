import pandas as pd

p='data/ev_charging_stations_india_cleaned.csv'
df=pd.read_csv(p)

print('FILENAME:', p)
print('ROWS:', len(df))
print('COLUMNS:', len(df.columns))
print('COLUMN NAMES:')
for c in df.columns:
    print(' -', c)

print('\nDTYPES:')
print(df.dtypes)

print('\nFIRST 5 ROWS:')
print(df.head().to_string(index=False))

print('\nMISSING VALUE COUNTS:')
print(df.isna().sum())

print('\nDUPLICATE ROWS:', df.duplicated().sum())

# latitude/longitude stats
if 'latitude' in df.columns and 'longitude' in df.columns:
    print('\nLATITUDE: min, max:', df['latitude'].min(), df['latitude'].max())
    print('LONGITUDE: min, max:', df['longitude'].min(), df['longitude'].max())

# Unique counts for important categorical columns
cats = ['status','operator','city','state','charging_points','station_name']
for col in cats:
    if col in df.columns:
        print(f"\nUNIQUE VALUES FOR {col} (top 20):")
        print(df[col].value_counts(dropna=False).head(20))

# Charging-related fields
ch_fields = [c for c in df.columns if any(k in c.lower() for k in ['power','charging','connector','point','plug'])]
print('\nCHARGING-RELATED FIELDS:', ch_fields)

# Status-related fields
status_fields = [c for c in df.columns if 'status' in c.lower() or 'availability' in c.lower()]
print('STATUS-RELATED FIELDS:', status_fields)

# Operator-related fields
op_fields = [c for c in df.columns if 'operator' in c.lower() or 'network' in c.lower()]
print('OPERATOR-RELATED FIELDS:', op_fields)

# Summary statistics for charging points if numeric
if 'charging_points' in df.columns:
    try:
        cp = pd.to_numeric(df['charging_points'], errors='coerce')
        print('\nCHARGING POINTS: min, max, mean, median:', cp.min(), cp.max(), cp.mean(), cp.median())
    except Exception:
        pass

# Basic geographic coverage
if 'country' in df.columns:
    print('\nUNIQUE COUNTRIES:', df['country'].unique())

# Unique operators count
if 'operator' in df.columns:
    print('\nNUMBER OF UNIQUE OPERATORS:', df['operator'].nunique())

# Connector types if present
conn_cols = [c for c in df.columns if 'connector' in c.lower()]
if conn_cols:
    for cc in conn_cols:
        print(f"\nCONN TYPES in {cc}:\n", df[cc].value_counts().head(20))

print('\nDone')
