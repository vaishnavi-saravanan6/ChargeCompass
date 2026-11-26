"""
Download Open Charge Map POI data for India and save the untouched JSON to data/chargers_raw.json

Notes:
- This preserves the raw API response exactly as received.
- You can set an environment variable OCM_API_KEY to include a key, otherwise the public endpoint is used.
"""
import os
import requests
import json
from datetime import datetime

API_URL = 'https://api.openchargemap.io/v3/poi/'
PARAMS = {
    'output': 'json',
    'countrycode': 'IN',
    'maxresults': 5000,
    'compact': 'true'
}

if __name__ == '__main__':
    key = os.environ.get('OCM_API_KEY')
    params = PARAMS.copy()
    if key:
        params['key'] = key
    print('Requesting Open Charge Map data...')
    headers = {
        'User-Agent': 'ChargeCompass/0.1 (+https://example.com)'
    }
    r = requests.get(API_URL, params=params, headers=headers, timeout=30)
    r.raise_for_status()
    data = r.json()
    out_path = 'data/chargers_raw.json'
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, 'w', encoding='utf8') as f:
        json.dump({'fetched_at': datetime.utcnow().isoformat() + 'Z', 'source_url': r.url, 'count': len(data), 'data': data}, f, ensure_ascii=False, indent=2)
    print(f'Wrote {out_path} ({len(data)} records)')
