"""FastAPI application for ChargeCompass EV Journey Planning & Charging Intelligence."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from routing.chargecompass_pipeline import (
    analyze_chargecompass_route,
    load_vehicle_profile,
    plan_chargecompass_journey,
)
from routing.charger_matching import _distance_km, calculate_point_to_route_distance
from routing.ev_journey_engine import calculate_energy_and_range
from routing.geocoding import geocode_location, reverse_geocode
from routing.google_routes_client import get_api_key

app = FastAPI(
    title="ChargeCompass API",
    version="2.0.0",
    description="AI-powered EV Journey & Charging Intelligence Service",
)


class CoordinateInput(BaseModel):
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)


class AnalyzeRequest(BaseModel):
    origin: CoordinateInput
    destination: CoordinateInput
    initial_soc_percent: float = Field(..., ge=0, le=100)
    vehicle: str
    provider: str = 'osrm'

    @field_validator('vehicle')
    @classmethod
    def validate_vehicle_name(cls, value: str) -> str:
        if not value or not str(value).strip():
            raise ValueError('vehicle is required')
        try:
            load_vehicle_profile(value)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return str(value).strip()

    @field_validator('provider')
    @classmethod
    def validate_provider(cls, value: str) -> str:
        normalized = str(value).strip().lower()
        if normalized not in {'osrm', 'google'}:
            raise ValueError("provider must be either 'osrm' or 'google'")
        return normalized


class JourneyPlanRequest(BaseModel):
    origin: CoordinateInput
    destination: CoordinateInput
    initial_soc_percent: float = Field(72.0, ge=0, le=100)
    vehicle: str = 'scooter_a'
    corridor_km: float = Field(25.0, ge=1.0, le=50.0)
    safety_reserve_percent: float = Field(10.0, ge=0.0, le=40.0)
    strategy: str = 'balanced'
    provider: str = 'osrm'

    @field_validator('vehicle')
    @classmethod
    def validate_vehicle(cls, value: str) -> str:
        if not value or not str(value).strip():
            raise ValueError('vehicle is required')
        try:
            load_vehicle_profile(value)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return str(value).strip()

    @field_validator('strategy')
    @classmethod
    def validate_strategy(cls, value: str) -> str:
        normalized = str(value).strip().lower()
        if normalized not in {'balanced', 'safe_reserve', 'fastest'}:
            return 'balanced'
        return normalized


class TrackProgressRequest(BaseModel):
    current_location: CoordinateInput
    current_soc_percent: float = Field(..., ge=0, le=100)
    vehicle: str = 'scooter_a'
    next_stop_location: CoordinateInput | None = None
    next_stop_name: str | None = None
    destination_location: CoordinateInput | None = None
    route_geometry: dict[str, Any] | None = None


@app.get('/')
async def root() -> dict[str, Any]:
    return {
        'service': 'ChargeCompass EV Journey & Charging Intelligence API',
        'status': 'ok',
        'version': '2.0.0',
    }


@app.get('/health')
async def health() -> dict[str, Any]:
    return {
        'status': 'healthy',
        'engine': 'ChargeCompass EV Journey Engine v2.0',
    }


@app.get('/geocode')
async def geocode(query: str = Query(..., min_length=2)) -> dict[str, Any]:
    """Resolve a city or place name into geographic coordinates."""
    result = geocode_location(query)
    if not result:
        raise HTTPException(
            status_code=404,
            detail=f"Could not find coordinates for location '{query}'. Please check spelling or select from presets.",
        )
    lat, lon, display_name = result
    return {
        'query': query,
        'latitude': lat,
        'longitude': lon,
        'display_name': display_name,
    }


@app.post('/plan-journey')
async def plan_journey(request: JourneyPlanRequest) -> dict[str, Any]:
    """Calculate complete multi-stop EV journey plan with reachability analysis."""
    if request.provider == 'google' and not get_api_key():
        raise HTTPException(
            status_code=503,
            detail='Google routing selected but GOOGLE_MAPS_API_KEY is not configured.',
        )

    try:
        plan = plan_chargecompass_journey(
            origin=request.origin.model_dump(),
            destination=request.destination.model_dump(),
            initial_soc_percent=request.initial_soc_percent,
            vehicle=request.vehicle,
            provider=request.provider,
            corridor_km=request.corridor_km,
            safety_reserve_percent=request.safety_reserve_percent,
            strategy=request.strategy,
        )
        return plan
    except ValueError as exc:
        msg = str(exc)
        if any(kw in msg.lower() for kw in ['osrm', 'httpconnectionpool', 'read timed out', 'connectionerror', 'timeout']):
            msg = 'Route analysis is temporarily unavailable due to a routing service timeout. Please try again.'
        raise HTTPException(status_code=400, detail=msg) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail='Journey planning is temporarily unavailable. Please try again in a few moments.',
        ) from exc


@app.post('/track-progress')
async def track_progress(request: TrackProgressRequest) -> dict[str, Any]:
    """Evaluate live tracking progress, off-route detection, and dynamic battery safety."""
    vehicle_profile = load_vehicle_profile(request.vehicle)
    capacity = vehicle_profile['battery_capacity_kwh']
    efficiency = vehicle_profile['vehicle_efficiency_kwh_per_km']
    current_soc = request.current_soc_percent

    current_coord = (request.current_location.latitude, request.current_location.longitude)

    # 1. Off-route detection
    is_off_route = False
    off_route_distance_km = 0.0
    if request.route_geometry and request.route_geometry.get('coordinates'):
        try:
            pt_dict = {'latitude': current_coord[0], 'longitude': current_coord[1]}
            off_route_distance_km = calculate_point_to_route_distance(pt_dict, request.route_geometry)
            if off_route_distance_km > 2.0:
                is_off_route = True
        except Exception:
            pass

    # 2. Distance to next stop
    dist_to_next_km = None
    arrival_soc_at_next = None
    next_reachable = True

    if request.next_stop_location:
        next_coord = (request.next_stop_location.latitude, request.next_stop_location.longitude)
        dist_to_next_km = _distance_km(current_coord, next_coord)
        metrics = calculate_energy_and_range(
            battery_capacity_kwh=capacity,
            efficiency_kwh_per_km=efficiency,
            current_soc_percent=current_soc,
            distance_km=dist_to_next_km,
        )
        arrival_soc_at_next = metrics['arrival_soc_percent']
        next_reachable = metrics['is_direct_reachable']

    # 3. Distance to destination
    dist_to_dest_km = None
    if request.destination_location:
        dest_coord = (request.destination_location.latitude, request.destination_location.longitude)
        dist_to_dest_km = _distance_km(current_coord, dest_coord)

    current_range_km = ((current_soc / 100.0) * capacity) / efficiency if efficiency > 0 else 0.0

    return {
        'current_location': request.current_location.model_dump(),
        'current_soc_percent': current_soc,
        'current_range_km': round(current_range_km, 1),
        'is_off_route': is_off_route,
        'off_route_distance_km': round(off_route_distance_km, 2),
        'next_stop_name': request.next_stop_name or 'Next Stop',
        'distance_to_next_stop_km': round(dist_to_next_km, 1) if dist_to_next_km is not None else None,
        'estimated_arrival_soc_at_next': round(arrival_soc_at_next, 1) if arrival_soc_at_next is not None else None,
        'is_next_stop_reachable': next_reachable,
        'distance_to_destination_km': round(dist_to_dest_km, 1) if dist_to_dest_km is not None else None,
    }


@app.post('/analyze')
async def analyze(request: AnalyzeRequest) -> dict[str, Any]:
    """Legacy single-charger route risk endpoint preserved for backward compatibility."""
    if request.provider == 'google' and not get_api_key():
        raise HTTPException(
            status_code=503,
            detail='Google routing selected but GOOGLE_MAPS_API_KEY is not configured.',
        )

    try:
        result = analyze_chargecompass_route(
            origin=request.origin.model_dump(),
            destination=request.destination.model_dump(),
            initial_soc_percent=request.initial_soc_percent,
            vehicle=request.vehicle,
            provider=request.provider,
        )
    except ValueError as exc:
        msg = str(exc)
        if any(kw in msg.lower() for kw in ['osrm', 'httpconnectionpool', 'read timed out', 'connectionerror', 'timeout']):
            msg = 'Route analysis is temporarily unavailable due to a routing service timeout. Please try again.'
        raise HTTPException(status_code=400, detail=msg) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail='Route analysis is temporarily unavailable. Please try again.') from exc

    if isinstance(result, dict) and result.get('status') == 'validation_error':
        err_msg = str(result.get('error', 'Invalid input'))
        raise HTTPException(status_code=400, detail=err_msg)

    return result
