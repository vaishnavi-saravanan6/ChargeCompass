# ChargeCompass Dataset Report

## 1. Dataset Information

- Dataset name: EV Charging Stations Dataset – India
- Source file used (local copy): data/ev_charging_stations_india_cleaned.csv
- Dataset type: Real-world EV infrastructure dataset (station-level)

## 2. Raw Dataset Statistics

- Rows before cleaning: 1000
- Number of columns: 10
- Column names:
  - station_id
  - station_name
  - city
  - state
  - country
  - latitude
  - longitude
  - charging_points
  - status
  - operator

## 3. Column Description

- **station_id**: type object — used for location/identification or metadata
- **station_name**: type object — used for location/identification or metadata
- **city**: type object — used for location/identification or metadata
- **state**: type object — used for location/identification or metadata
- **country**: type object — used for location/identification or metadata
- **latitude**: type float64 — used for location/identification or metadata
- **longitude**: type float64 — used for location/identification or metadata
- **charging_points**: type Int64 — used for location/identification or metadata
- **status**: type object — used for location/identification or metadata
- **operator**: type object — used for location/identification or metadata

## 4. Data Quality

- Missing values (post-coercion):
  - station_id: 0 missing
  - station_name: 0 missing
  - city: 3 missing
  - state: 3 missing
  - country: 3 missing
  - latitude: 3 missing
  - longitude: 3 missing
  - charging_points: 3 missing
  - status: 3 missing
  - operator: 3 missing

- Literal `Unknown` counts per column:
  - station_id: 0
  - station_name: 0
  - city: 382
  - state: 6
  - country: 0
  - latitude: 0
  - longitude: 0
  - charging_points: 0
  - status: 0
  - operator: 388

- Exact duplicate rows removed: 0
- Duplicate rows removed by `station_id`: 0
- Rows with invalid coordinates removed: 3

- Charging points statistics (post-coercion):
  - min: 1
  - max: 600
  - mean: 2.365095285857573
  - suspicious values (>100): 1 (listed below)

  Suspicious charging_points rows:
  - station_id=479330 station_name=Electric Vehicle Charging Station charging_points=600

## 5. Cleaning Operations

- Trimmed whitespace from text fields and normalized state case where safe.
- Coerced `latitude`, `longitude` to numeric and removed rows with invalid coordinates.
- Coerced `charging_points` to integer where possible; suspicious large values were not deleted but reported.
- Removed exact duplicate rows and duplicate entries by `station_id` keeping the first occurrence.

## 6. Before vs After

Raw rows: 1000
Cleaned rows: 997
Rows removed: 3

## 7. Geographic Coverage

- Countries: ['India']
- States (top sample): {'Kerala': 511, 'Odisha': 370, 'Tamil Nadu': 26, 'Uttarakhand': 12, 'Rajasthan': 11, 'Uttar Pradesh': 8, 'Gujarat': 7, 'Karnataka': 6, 'Unknown': 6, 'Telangana': 5, 'MP': 5, 'Keral': 4, 'Maharashtra': 4, 'Madhya Pradesh': 4, 'MH': 2, 'Jharkhand': 2, 'Uttarakhnad': 2, 'GJ': 2, 'West Bengal': 2, 'Himachal Pradesh': 1}
- Cities (top sample): {'Unknown': 382, 'Kozhikode': 19, 'Thrissur': 18, 'Thiruvananthapuram': 13, 'Nedumbassery': 8, 'Alappuzha': 6, 'Kannur': 6, 'Kottayam': 6, 'Haldwani': 6, 'Angamaly': 6, 'Perinthalmanna': 6, 'Palakkad': 6, 'Pathanamthitta': 5, 'Kochi': 5, 'Adoor': 5, 'Kodungallur': 5, 'Kalpetta': 5, 'Rudrapur': 5, 'Kollam': 5, 'Perumbavoor': 5}
- Latitude range: 8.194502907 to 32.21450539
- Longitude range: 72.90804617 to 91.8512

## 8. Important Limitations

- This dataset does NOT include connector types, connector-level counts, charging power (kW), real-time availability, or historical reliability.
- The `status` field is a static record and should not be treated as live availability.
- Many `city` and `operator` values are literal `Unknown`.
- Some `charging_points` values appear suspicious (e.g., 600) and are reported above.

## 9. ChargeCompass Usage

- Use `station_id`, `station_name`, `latitude`, `longitude`, `charging_points`, `status`, `operator` for routing and basic charger-location analysis.
- Connector compatibility and charging power are required from other sources to estimate charging times.
- Historical reliability must be sourced or synthesized separately and should be clearly labeled synthetic if used.
