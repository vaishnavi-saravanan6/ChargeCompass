"""ChargeCompass End-to-End Verification Test Suite
Tests geocoding, energy engine, multi-stop journey planning, API endpoints, and live tracking.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from routing.geocoding import geocode_location
from routing.ev_journey_engine import calculate_energy_and_range
from routing.chargecompass_pipeline import plan_chargecompass_journey, analyze_chargecompass_route
from api.main import (
    root,
    health,
    geocode,
    plan_journey,
    track_progress,
    analyze,
    CoordinateInput,
    JourneyPlanRequest,
    TrackProgressRequest,
    AnalyzeRequest,
)


def test_geocoding():
    print("[1/5] Testing Geocoding Engine...")
    cases = ["chennai", "kovilpatti", "bengaluru", "mysuru", "coimbatore"]
    for city in cases:
        res = geocode_location(city)
        assert res is not None, f"Failed to geocode '{city}'"
        lat, lon, name = res
        assert 6.0 <= lat <= 36.0, f"Latitude {lat} out of range for {city}"
        assert 68.0 <= lon <= 98.0, f"Longitude {lon} out of range for {city}"
        print(f"  ✓ {city.capitalize()}: ({lat:.4f}, {lon:.4f}) -> {name}")
    print("  -> Geocoding Engine passed all tests!\n")


def test_energy_physics():
    print("[2/5] Testing Energy & Range Physics...")
    # Ather 450X: 3.7 kWh battery, 35 Wh/km (0.035 kWh/km)
    # At 100% SOC: 3.7 kWh / 0.035 = 105.7 km range
    # 70 km trip at 80% SOC (2.96 kWh available)
    # Energy required = 70 * 0.035 = 2.45 kWh
    # Remaining = 2.96 - 2.45 = 0.51 kWh -> 0.51 / 3.7 = 13.78% arrival SOC
    res = calculate_energy_and_range(
        battery_capacity_kwh=3.7,
        efficiency_kwh_per_km=0.035,
        current_soc_percent=80.0,
        distance_km=70.0,
        safety_reserve_percent=10.0,
    )
    assert res["is_direct_reachable"] is True
    assert 13.0 <= res["arrival_soc_percent"] <= 14.5
    assert abs(res["required_energy_kwh"] - 2.45) < 0.01
    print(f"  ✓ Physics check: 70 km trip -> Arrival SOC: {res['arrival_soc_percent']:.1f}%, Safe Reserve: {res['arrival_soc_percent'] >= 10.0}")
    print("  -> Energy & Range Physics passed all tests!\n")


def test_journey_planning():
    print("[3/5] Testing Journey Planning Engine...")

    # Case A: Short direct trip (Chennai -> Kanchipuram, 80% battery)
    chennai = {"latitude": 13.0827, "longitude": 80.2707}
    kanchipuram = {"latitude": 12.8342, "longitude": 79.7036}
    kovilpatti = {"latitude": 9.1734, "longitude": 77.8683}

    print("  * Planning Short Route: Chennai -> Kanchipuram (Direct with scooter_b)...")
    direct_plan = plan_chargecompass_journey(
        origin=chennai,
        destination=kanchipuram,
        initial_soc_percent=80.0,
        vehicle="scooter_b",
    )
    assert direct_plan["is_direct_possible"] is True
    assert direct_plan["stops_count"] == 0
    assert direct_plan["status_color"] in ["#10B981", "green"]
    print(f"    ✓ Direct Trip confirmed: 0 stops, Arrival SOC: {direct_plan['destination_arrival_soc']:.1f}%")

    # Case B: Long highway trip (Chennai -> Kovilpatti, 72% battery, scooter_b)
    print("  * Planning Long Highway Route: Chennai -> Kovilpatti (Multi-Stop)...")
    long_plan = plan_chargecompass_journey(
        origin=chennai,
        destination=kovilpatti,
        initial_soc_percent=72.0,
        vehicle="scooter_b",
    )
    assert long_plan["is_direct_possible"] is False
    assert long_plan["stops_count"] >= 4
    assert len(long_plan["stops"]) == long_plan["stops_count"]
    assert len(long_plan["candidate_chargers"]) > 0
    assert len(long_plan["battery_timeline"]) > 0
    print(f"    ✓ Multi-Stop confirmed: {long_plan['stops_count']} stops planned, Total Time: {long_plan['total_trip_time_minutes']:.0f} mins")
    for s in long_plan["stops"]:
        print(f"      - Stop #{s['stop_number']}: {s['station_name']} (Arr: {s['arrival_soc_percent']:.1f}%, Charge: {s['estimated_charge_time_min']:.0f}m)")

    # Case C: Low battery trip (Chennai -> Kovilpatti, 15% battery, scooter_a)
    print("  * Planning Low Battery Route: Chennai -> Kovilpatti (15% battery)...")
    low_plan = plan_chargecompass_journey(
        origin=chennai,
        destination=kovilpatti,
        initial_soc_percent=15.0,
        vehicle="scooter_a",
    )
    assert low_plan["is_direct_possible"] is False
    print(f"    ✓ Feasibility Status: {low_plan['feasibility']}, Status Color: {low_plan['status_color']}")
    print("  -> Journey Planning Engine passed all tests!\n")


def test_api_endpoints():
    print("[4/5] Testing FastAPI Endpoints...")

    async def run_async_tests():
        # Health check
        h = await health()
        assert h["status"] == "healthy"
        print("  ✓ GET /health -> healthy")

        # Geocode endpoint
        g = await geocode(query="Madurai")
        assert 9.0 <= g["latitude"] <= 10.5
        print(f"  ✓ GET /geocode?query=Madurai -> ({g['latitude']:.4f}, {g['longitude']:.4f})")

        # Plan Journey endpoint
        req = JourneyPlanRequest(
            origin=CoordinateInput(latitude=13.0827, longitude=80.2707),
            destination=CoordinateInput(latitude=12.8342, longitude=79.7036),
            initial_soc_percent=85.0,
            vehicle="scooter_b",
        )
        plan_resp = await plan_journey(req)
        assert plan_resp["is_direct_possible"] is True
        print(f"  ✓ POST /plan-journey -> Headline: {plan_resp['headline'].encode('ascii', 'ignore').decode().strip()}")

        # Track Progress endpoint (normal on-route)
        track_req = TrackProgressRequest(
            current_location=CoordinateInput(latitude=13.0827, longitude=80.2707),
            current_soc_percent=65.0,
            vehicle="scooter_b",
            next_stop_location=CoordinateInput(latitude=12.6000, longitude=79.9000),
            next_stop_name="Test Stop",
        )
        t_resp = await track_progress(track_req)
        assert t_resp["is_off_route"] is False
        assert t_resp["distance_to_next_stop_km"] is not None
        print(f"  ✓ POST /track-progress (On-Route) -> Dist to next: {t_resp['distance_to_next_stop_km']:.1f} km, Arrival SOC: {t_resp['estimated_arrival_soc_at_next']:.1f}%")

        # Legacy /analyze endpoint
        legacy_req = AnalyzeRequest(
            origin=CoordinateInput(latitude=13.0827, longitude=80.2707),
            destination=CoordinateInput(latitude=12.8342, longitude=79.7036),
            initial_soc_percent=80.0,
            vehicle="scooter_a",
        )
        leg_resp = await analyze(legacy_req)
        assert "risk_analysis" in leg_resp
        assert "battery_analysis" in leg_resp
        print(f"  ✓ POST /analyze (Backward Compatibility) -> Risk: {leg_resp['risk_analysis']['final_risk_level']}")

    asyncio.run(run_async_tests())
    print("  -> FastAPI Endpoints passed all tests!\n")


def test_streamlit_integration():
    print("[5/5] Testing Streamlit Frontend Module...")
    import app.streamlit_app as st_app
    profiles = st_app.load_vehicle_profiles()
    assert len(profiles) >= 5, "Vehicle profiles should contain at least 5 models"
    print(f"  ✓ Streamlit loaded {len(profiles)} vehicle profiles: {list(profiles.keys())}")
    print("  -> Streamlit Frontend module passed all tests!\n")


if __name__ == "__main__":
    print("==================================================")
    print("   CHARGECOMPASS EV JOURNEY SYSTEM VERIFICATION   ")
    print("==================================================\n")
    test_geocoding()
    test_energy_physics()
    test_journey_planning()
    test_api_endpoints()
    test_streamlit_integration()
    print("==================================================")
    print("   ALL TESTS PASSED SUCCESSFULLY (100% PASS RATE) ")
    print("==================================================")
