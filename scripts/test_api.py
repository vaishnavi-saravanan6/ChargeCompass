"""FastAPI smoke tests using TestClient, without starting a separate server process."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from api.main import app


client = TestClient(app)


def test_root():
    response = client.get('/')
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload['service'] == 'ChargeCompass API'
    assert payload['status'] == 'ok'


def test_health():
    response = client.get('/health')
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload['status'] == 'healthy'


def test_valid_analysis():
    payload = {
        'origin': {'latitude': 12.9716, 'longitude': 77.5946},
        'destination': {'latitude': 12.9352, 'longitude': 77.6245},
        'initial_soc_percent': 70,
        'vehicle': 'scooter_a',
        'provider': 'osrm',
    }
    response = client.post('/analyze', json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['provider'] == 'osrm'
    assert 'route' in body
    assert 'charger_analysis' in body
    assert 'battery_analysis' in body
    assert 'risk_analysis' in body
    assert body['route']['traffic_supported'] is False


def test_invalid_soc():
    payload = {
        'origin': {'latitude': 12.9716, 'longitude': 77.5946},
        'destination': {'latitude': 12.9352, 'longitude': 77.6245},
        'initial_soc_percent': -5,
        'vehicle': 'scooter_a',
        'provider': 'osrm',
    }
    response = client.post('/analyze', json=payload)
    assert response.status_code == 422, response.text


def test_invalid_coordinates():
    payload = {
        'origin': {'latitude': 91, 'longitude': 77.5946},
        'destination': {'latitude': 12.9352, 'longitude': 77.6245},
        'initial_soc_percent': 70,
        'vehicle': 'scooter_a',
        'provider': 'osrm',
    }
    response = client.post('/analyze', json=payload)
    assert response.status_code == 422, response.text


def test_unsupported_vehicle():
    payload = {
        'origin': {'latitude': 12.9716, 'longitude': 77.5946},
        'destination': {'latitude': 12.9352, 'longitude': 77.6245},
        'initial_soc_percent': 70,
        'vehicle': 'unknown_vehicle',
        'provider': 'osrm',
    }
    response = client.post('/analyze', json=payload)
    assert response.status_code == 422, response.text


def main():
    test_root()
    test_health()
    test_valid_analysis()
    test_invalid_soc()
    test_invalid_coordinates()
    test_unsupported_vehicle()
    print('All FastAPI tests passed.')


if __name__ == '__main__':
    main()
