"""
ChargeCompass AI — Production-Grade EV Route & Energy Intelligence Platform
Automotive Cockpit UX with Emerald Lighting & Dark Surface Architecture.
"""

import html
import json
import os
import sys
import textwrap
from typing import Any

import altair as alt
import folium
import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

# Configure Streamlit page settings
st.set_page_config(
    page_title="ChargeCompass AI | EV Route & Energy Intelligence",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Project Paths
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

CHARGERS_FILE = os.path.join(BASE_DIR, "data", "chargers_clean.csv")
VEHICLES_FILE = os.path.join(BASE_DIR, "data", "vehicle_profiles.json")
BACKEND_URL = os.environ.get("CHARGECOMPASS_API_URL", "http://127.0.0.1:8000")

# Import Routing Engine
try:
    from routing.chargecompass_pipeline import plan_chargecompass_journey
    from routing.geocoding import geocode_location
except ImportError:
    plan_chargecompass_journey = None
    geocode_location = None


# ------------------------------------------------------------------------------
# CORE DATA HELPERS & PERSISTENCE
# ------------------------------------------------------------------------------
def load_vehicle_profiles() -> dict[str, Any]:
    """Load verified EV two-wheeler specifications from JSON."""
    if os.path.exists(VEHICLES_FILE):
        try:
            with open(VEHICLES_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "scooter_a": {"vehicle_type": "scooter_a", "display_name": "Standard Electric Scooter", "battery_capacity_kwh": 3.0, "efficiency_wh_per_km": 35.0, "nominal_range_km": 85.7},
        "scooter_b": {"vehicle_type": "scooter_b", "display_name": "Long-Range Electric Scooter", "battery_capacity_kwh": 4.5, "efficiency_wh_per_km": 30.0, "nominal_range_km": 150.0},
        "ather_450x": {"vehicle_type": "ather_450x", "display_name": "Ather 450X Style", "battery_capacity_kwh": 3.7, "efficiency_wh_per_km": 33.0, "nominal_range_km": 112.1},
        "ola_s1_pro": {"vehicle_type": "ola_s1_pro", "display_name": "Ola S1 Pro Style", "battery_capacity_kwh": 4.0, "efficiency_wh_per_km": 31.0, "nominal_range_km": 129.0},
        "tvs_iqube": {"vehicle_type": "tvs_iqube", "display_name": "TVS iQube ST Style", "battery_capacity_kwh": 5.1, "efficiency_wh_per_km": 35.0, "nominal_range_km": 145.7},
    }


def resolve_location(name: str) -> tuple[float, float, str] | None:
    """Internal geocoding helper without exposing raw lat/lon to user."""
    if not name or not name.strip():
        return None
    name_clean = name.strip()

    # Try FastAPI endpoint first if available
    try:
        r = requests.get(f"{BACKEND_URL}/geocode", params={"query": name_clean}, timeout=3.0)
        if r.status_code == 200:
            data = r.json()
            return float(data["latitude"]), float(data["longitude"]), data.get("display_name", name_clean)
    except Exception:
        pass

    # Direct geocoder fallback (resilient to both tuple and dict returns)
    if geocode_location is not None:
        try:
            res = geocode_location(name_clean)
            if res:
                if isinstance(res, (tuple, list)):
                    return float(res[0]), float(res[1]), str(res[2])
                elif isinstance(res, dict):
                    return float(res["latitude"]), float(res["longitude"]), str(res.get("display_name", name_clean))
        except Exception:
            pass

    return None


def normalize_journey_plan(plan: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize journey plan dictionary to guarantee consistent flat and nested keys across all pages."""
    if not plan or not isinstance(plan, dict):
        return {}

    dist_km = float(
        plan.get("route_distance_km")
        or plan.get("distance_km")
        or plan.get("journey_summary", {}).get("total_distance_km")
        or 0.0
    )
    travel_min = float(
        plan.get("route_duration_minutes")
        or plan.get("duration_minutes")
        or plan.get("journey_summary", {}).get("total_travel_time_min")
        or 0.0
    )
    charge_min = float(
        plan.get("estimated_charging_time_minutes")
        or plan.get("total_charging_time_min")
        or plan.get("journey_summary", {}).get("total_charging_time_min")
        or 0.0
    )
    total_min = float(
        plan.get("total_trip_time_minutes")
        or plan.get("total_journey_time_min")
        or plan.get("journey_summary", {}).get("total_journey_time_min")
        or (travel_min + charge_min)
    )
    raw_dest = (
        plan.get("destination_arrival_soc")
        if plan.get("destination_arrival_soc") is not None
        else (plan.get("journey_summary", {}).get("final_soc_percent")
        if plan.get("journey_summary", {}).get("final_soc_percent") is not None
        else (plan.get("arrival_soc_percent") if plan.get("is_direct_possible") else None))
    )
    dest_soc = float(raw_dest) if raw_dest is not None else None

    stops = plan.get("stops") or plan.get("charging_stops") or []
    stops_count = plan.get("stops_count", len(stops))

    headline = plan.get("headline") or plan.get("status_headline") or "Analysis Complete"
    summary_sub = plan.get("summary_subtitle") or plan.get("status_explanation") or ""
    status_color = plan.get("status_color") or ("#00E58B" if (stops_count == 0 and dest_soc is not None and dest_soc >= 10.0) else "#F59E0B")

    feasibility = plan.get("feasibility") or ("DIRECT_REACHABLE" if stops_count == 0 else "REACHABLE_WITH_CHARGING")
    is_direct = bool(plan.get("is_direct_possible") or (stops_count == 0 and dest_soc is not None and dest_soc >= 10.0))

    ml_risk = plan.get("ml_risk") or plan.get("ml_risk_assessment") or {}

    journey_summary = {
        "total_distance_km": dist_km,
        "total_travel_time_min": travel_min,
        "total_charging_time_min": charge_min,
        "total_journey_time_min": total_min,
        "final_soc_percent": dest_soc,
    }

    norm = dict(plan)
    norm.update({
        "route_distance_km": dist_km,
        "route_duration_minutes": travel_min,
        "estimated_charging_time_minutes": charge_min,
        "total_trip_time_minutes": total_min,
        "destination_arrival_soc": dest_soc,
        "stops": stops,
        "charging_stops": stops,
        "stops_count": stops_count,
        "headline": headline,
        "status_headline": headline,
        "summary_subtitle": summary_sub,
        "status_explanation": summary_sub,
        "status_color": status_color,
        "feasibility": feasibility,
        "is_direct_possible": is_direct,
        "feasible": is_direct or (stops_count > 0 and feasibility != "CRITICAL_GAP_UNREACHABLE"),
        "ml_risk": ml_risk,
        "ml_risk_assessment": ml_risk,
        "journey_summary": journey_summary,
    })
    return norm


def get_backend_status() -> dict[str, Any]:
    """Check backend API and routing status."""
    try:
        r = requests.get(f"{BACKEND_URL}/health", timeout=2.0)
        if r.status_code == 200:
            data = r.json()
            return {"connected": True, "details": data, "url": BACKEND_URL}
    except Exception:
        pass
    return {"connected": False, "details": {"status": "in-process-pipeline"}, "url": BACKEND_URL}


# ------------------------------------------------------------------------------
# AUTOMOTIVE COCKPIT DARK THEME CSS
# ------------------------------------------------------------------------------
def render_custom_css() -> None:
    """Inject production automotive dark theme with emerald illumination."""
    css = """
    <style>
        :root {
            --bg-primary: #070A09;
            --bg-secondary: #0C110F;
            --surface-elevated: #111916;
            --surface-secondary: #17211C;
            --surface-hover: #1D2A24;
            --emerald-primary: #00E58B;
            --emerald-secondary: #00B86B;
            --soft-mint: #A4FFD5;
            --text-primary: #F2F7F4;
            --text-secondary: #93A49A;
            --text-muted: #66766D;
            --border-subtle: rgba(153, 190, 169, 0.14);
            --border-focus: rgba(0, 229, 139, 0.45);
            --border-active: #00E58B;
            --risk-amber: #F59E0B;
            --risk-red: #EF4444;
            --radius-card: 12px;
            --radius-button: 8px;
            --shadow-card: 0 4px 20px rgba(0, 0, 0, 0.45);
        }

        /* Streamlit Core Overrides */
        .stApp {
            background-color: var(--bg-primary) !important;
            color: var(--text-primary) !important;
            font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif !important;
        }

        #MainMenu, footer, header {
            visibility: hidden !important;
            height: 0 !important;
        }

        .block-container {
            padding-top: 1.2rem !important;
            padding-bottom: 2.5rem !important;
            max-width: 1360px !important;
        }

        /* Sidebar Styling */
        section[data-testid="stSidebar"] {
            background-color: var(--bg-secondary) !important;
            border-right: 1px solid var(--border-subtle) !important;
            padding-top: 1.5rem !important;
        }

        section[data-testid="stSidebar"] .block-container {
            padding: 1rem 1.2rem !important;
        }

        /* Navigation Radio Styling */
        div[data-testid="stSidebar"] div[data-testid="stRadio"] > div {
            gap: 4px !important;
        }

        div[data-testid="stSidebar"] div[data-testid="stRadio"] label {
            background: transparent !important;
            border-radius: 8px !important;
            padding: 0.65rem 0.9rem !important;
            color: var(--text-secondary) !important;
            font-weight: 600 !important;
            font-size: 0.88rem !important;
            transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1) !important;
            border-left: 3px solid transparent !important;
            margin-bottom: 2px !important;
            cursor: pointer !important;
        }

        div[data-testid="stSidebar"] div[data-testid="stRadio"] label:hover {
            background: var(--surface-elevated) !important;
            color: var(--text-primary) !important;
            border-left: 3px solid rgba(0, 229, 139, 0.4) !important;
        }

        div[data-testid="stSidebar"] div[data-testid="stRadio"] label[data-checked="true"],
        div[data-testid="stSidebar"] div[data-testid="stRadio"] label:has(input:checked) {
            background: var(--surface-secondary) !important;
            color: var(--emerald-primary) !important;
            border-left: 3px solid var(--emerald-primary) !important;
            box-shadow: 0 2px 10px rgba(0, 0, 0, 0.3) !important;
        }

        div[data-testid="stSidebar"] div[data-testid="stRadio"] input {
            display: none !important;
        }

        /* Native Containers & Cards */
        .card-box, div[data-testid="stVerticalBlockBorderWrapper"] {
            background: var(--surface-elevated) !important;
            border: 1px solid var(--border-subtle) !important;
            border-radius: var(--radius-card) !important;
            padding: 1.35rem 1.6rem !important;
            box-shadow: var(--shadow-card) !important;
            margin-bottom: 1.2rem !important;
        }

        /* Typography */
        h1, h2, h3, h4, h5, h6 {
            color: var(--text-primary) !important;
            font-weight: 700 !important;
            letter-spacing: -0.015em !important;
        }

        /* Base Typography */
        p, label {
            color: var(--text-primary);
        }

        /* BaseWeb Input & Select Containers (Text Inputs & Selectboxes) */
        div[data-baseweb="input"],
        div[data-baseweb="base-input"],
        div[data-testid="stTextInputRootElement"],
        div[data-testid="stTextInput"] input,
        div[data-baseweb="select"],
        div[data-baseweb="select"] > div,
        div[data-baseweb="select"] div[role="combobox"] {
            background-color: #17211C !important;
            border-color: rgba(153, 190, 169, 0.22) !important;
            color: #F2F7F4 !important;
            border-radius: 8px !important;
        }

        /* Input Text Value & Caret */
        input,
        input[type="text"],
        div[data-baseweb="input"] input,
        div[data-baseweb="base-input"] input {
            background-color: transparent !important;
            color: #F2F7F4 !important;
            -webkit-text-fill-color: #F2F7F4 !important;
            caret-color: #00E58B !important;
            font-size: 0.92rem !important;
        }

        /* Placeholder Text */
        input::placeholder,
        textarea::placeholder,
        div[data-baseweb="input"] input::placeholder {
            color: #93A49A !important;
            -webkit-text-fill-color: #93A49A !important;
            opacity: 1 !important;
        }

        /* Input Focus States */
        div[data-baseweb="input"]:focus-within,
        div[data-baseweb="base-input"]:focus-within,
        div[data-baseweb="select"]:focus-within > div {
            border-color: #00E58B !important;
            box-shadow: 0 0 0 1px #00E58B, 0 0 14px rgba(0, 229, 139, 0.3) !important;
        }

        /* Selectbox Selected Label Display */
        div[data-baseweb="select"] span,
        div[data-baseweb="select"] div[aria-selected="true"],
        div[data-baseweb="select"] div {
            color: #F2F7F4 !important;
        }

        /* Selectbox Chevron / Dropdown Arrow */
        div[data-baseweb="select"] svg {
            fill: #93A49A !important;
            color: #93A49A !important;
        }

        /* Popover Portal & Dropdown Menu Options */
        div[data-baseweb="popover"],
        div[data-baseweb="popover"] > div,
        div[data-testid="stSelectboxVirtualDropdown"],
        ul[data-baseweb="menu"] {
            background-color: #111916 !important;
            border: 1px solid rgba(153, 190, 169, 0.22) !important;
            border-radius: 8px !important;
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.6) !important;
        }

        /* Dropdown Menu Items */
        ul[data-baseweb="menu"] li,
        li[data-baseweb="menu-item"] {
            background-color: #111916 !important;
            color: #F2F7F4 !important;
            padding: 0.6rem 1rem !important;
            font-size: 0.88rem !important;
            transition: all 0.15s ease !important;
        }

        ul[data-baseweb="menu"] li:hover,
        li[data-baseweb="menu-item"]:hover,
        li[data-baseweb="menu-item"][aria-selected="true"] {
            background-color: #17211C !important;
            color: #00E58B !important;
        }

        ul[data-baseweb="menu"] li span,
        li[data-baseweb="menu-item"] span,
        ul[data-baseweb="menu"] li div,
        li[data-baseweb="menu-item"] div {
            color: inherit !important;
        }

        /* Buttons */
        .stButton > button {
            background: linear-gradient(180deg, var(--surface-secondary) 0%, var(--surface-elevated) 100%) !important;
            color: var(--text-primary) !important;
            border: 1px solid var(--border-subtle) !important;
            border-radius: var(--radius-button) !important;
            font-weight: 600 !important;
            font-size: 0.88rem !important;
            padding: 0.6rem 1.2rem !important;
            transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1) !important;
        }

        .stButton > button:hover {
            border-color: var(--emerald-primary) !important;
            color: var(--emerald-primary) !important;
            box-shadow: 0 0 14px rgba(0, 229, 139, 0.22) !important;
            transform: translateY(-1px) !important;
        }

        /* Primary Action Buttons */
        button[kind="primary"], .primary-btn > button {
            background: linear-gradient(135deg, var(--emerald-primary) 0%, var(--emerald-secondary) 100%) !important;
            color: #070A09 !important;
            border: none !important;
            font-weight: 700 !important;
            letter-spacing: 0.03em !important;
            box-shadow: 0 4px 18px rgba(0, 229, 139, 0.38) !important;
        }

        button[kind="primary"]:hover, .primary-btn > button:hover {
            box-shadow: 0 6px 24px rgba(0, 229, 139, 0.55) !important;
            transform: translateY(-1px) !important;
            color: #070A09 !important;
        }

        /* Sliders */
        div[data-testid="stSlider"] [role="slider"] {
            background-color: var(--emerald-primary) !important;
            border: 2px solid #FFFFFF !important;
            box-shadow: 0 0 10px rgba(0, 229, 139, 0.65) !important;
        }

        div[data-testid="stSlider"] div[data-baseweb="slider"] div {
            background-color: rgba(153, 190, 169, 0.2) !important;
        }

        /* Tabs */
        button[data-baseweb="tab"] {
            color: var(--text-secondary) !important;
            font-weight: 600 !important;
            border-bottom: 2px solid transparent !important;
            padding: 0.6rem 1.1rem !important;
            font-size: 0.9rem !important;
        }

        button[data-baseweb="tab"][aria-selected="true"] {
            color: var(--emerald-primary) !important;
            border-bottom: 2px solid var(--emerald-primary) !important;
            background: transparent !important;
        }

        /* Status & Alert Container */
        div[data-testid="stStatusWidget"] {
            background-color: var(--surface-elevated) !important;
            border: 1px solid var(--border-subtle) !important;
            border-radius: 10px !important;
            color: var(--text-primary) !important;
        }

        /* Hero Feasibility Banners (Dark Surfaces with Glowing Accent Borders) */
        .hero-banner-green {
            background: linear-gradient(135deg, #0A1611 0%, #0D2018 100%);
            border: 1px solid var(--emerald-primary);
            border-radius: var(--radius-card);
            padding: 1.4rem 1.8rem;
            margin-bottom: 1.2rem;
            box-shadow: 0 8px 32px rgba(0, 229, 139, 0.16);
        }
        .hero-banner-amber {
            background: linear-gradient(135deg, #171208 0%, #221A0A 100%);
            border: 1px solid var(--risk-amber);
            border-radius: var(--radius-card);
            padding: 1.4rem 1.8rem;
            margin-bottom: 1.2rem;
            box-shadow: 0 8px 32px rgba(245, 158, 11, 0.16);
        }
        .hero-banner-red {
            background: linear-gradient(135deg, #18090B 0%, #230E11 100%);
            border: 1px solid var(--risk-red);
            border-radius: var(--radius-card);
            padding: 1.4rem 1.8rem;
            margin-bottom: 1.2rem;
            box-shadow: 0 8px 32px rgba(239, 68, 68, 0.18);
        }

        /* Badges & Indicators */
        .status-pill-green {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: rgba(0, 229, 139, 0.12);
            border: 1px solid rgba(0, 229, 139, 0.35);
            color: var(--emerald-primary);
            padding: 0.25rem 0.65rem;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 700;
            letter-spacing: 0.03em;
        }
        .status-pill-amber {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: rgba(245, 158, 11, 0.12);
            border: 1px solid rgba(245, 158, 11, 0.35);
            color: var(--risk-amber);
            padding: 0.25rem 0.65rem;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 700;
        }
        .status-pill-red {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: rgba(239, 68, 68, 0.12);
            border: 1px solid rgba(239, 68, 68, 0.35);
            color: var(--risk-red);
            padding: 0.25rem 0.65rem;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 700;
        }

        /* Stop Cards & Timeline Items */
        .stop-card {
            background: var(--surface-secondary);
            border: 1px solid var(--border-subtle);
            border-left: 3px solid var(--emerald-primary);
            border-radius: 10px;
            padding: 1rem 1.25rem;
            margin-bottom: 0.8rem;
        }

        .leg-card {
            background: var(--surface-secondary);
            border: 1px solid var(--border-subtle);
            border-radius: 10px;
            padding: 0.9rem 1.2rem;
            margin-bottom: 0.6rem;
            display: flex;
            align-items: center;
            gap: 1rem;
        }

        /* Dark Table Overrides */
        div[data-testid="stDataFrame"] {
            border: 1px solid var(--border-subtle) !important;
            border-radius: 8px !important;
            overflow: hidden !important;
        }
    </style>
    """
    st.markdown(css, unsafe_allow_html=True)


# ------------------------------------------------------------------------------
# 3D BATTERY HERO COMPONENT (THREE.JS / WEBGL)
# ------------------------------------------------------------------------------
def generate_3d_battery_hero_html(soc_percent: float, vehicle_name: str) -> str:
    """
    Renders an interactive 3D EV Battery Pack & Charging Visual using Three.js with WebGL,
    complete with metallic chassis, illuminated battery cells, pulsing emerald glow,
    interactive mouse tilt, and a robust fallback if WebGL is unavailable.
    """
    return textwrap.dedent(f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
    <meta charset="utf-8">
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            background: transparent;
            overflow: hidden;
            width: 100%;
            height: 100%;
            display: flex;
            justify-content: center;
            align-items: center;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        }}
        #canvas-container {{
            position: relative;
            width: 100%;
            height: 310px;
            display: flex;
            justify-content: center;
            align-items: center;
        }}
        canvas {{
            width: 100% !important;
            height: 100% !important;
            display: block;
            cursor: grab;
        }}
        canvas:active {{
            cursor: grabbing;
        }}
        .glow-backdrop {{
            position: absolute;
            width: 260px;
            height: 260px;
            border-radius: 50%;
            background: radial-gradient(circle, rgba(0, 229, 139, 0.22) 0%, rgba(0, 184, 107, 0.08) 45%, transparent 70%);
            pointer-events: none;
            z-index: 1;
            filter: blur(28px);
            animation: ambientPulse 4s ease-in-out infinite alternate;
        }}
        .hud-overlay {{
            position: absolute;
            bottom: 10px;
            left: 14px;
            z-index: 10;
            background: rgba(17, 25, 22, 0.88);
            border: 1px solid rgba(153, 190, 169, 0.22);
            backdrop-filter: blur(8px);
            padding: 5px 12px;
            border-radius: 20px;
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 11px;
            font-weight: 600;
            color: #F2F7F4;
            letter-spacing: 0.04em;
            box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
        }}
        .hud-dot {{
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: #00E58B;
            box-shadow: 0 0 8px #00E58B;
            animation: pulseDot 2s infinite;
        }}
        .hud-soc {{
            color: #00E58B;
            font-weight: 700;
        }}
        @keyframes ambientPulse {{
            0% {{ transform: scale(0.92); opacity: 0.55; }}
            100% {{ transform: scale(1.1); opacity: 0.95; }}
        }}
        @keyframes pulseDot {{
            0%, 100% {{ opacity: 1; transform: scale(1); }}
            50% {{ opacity: 0.4; transform: scale(0.85); }}
        }}
    </style>
    </head>
    <body>
    <div id="canvas-container">
        <div class="glow-backdrop"></div>
        <div id="webgl-canvas-box" style="width:100%; height:100%; position:relative; z-index:2;"></div>
        <div class="hud-overlay">
            <div class="hud-dot"></div>
            <span>ENERGY PACK: <span class="hud-soc">{soc_percent:.0f}%</span> ACTIVE</span>
            <span style="color:#66766D;">|</span>
            <span style="color:#93A49A;">{vehicle_name.upper()}</span>
        </div>
    </div>

    <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
    <script>
    (function() {{
        const container = document.getElementById('webgl-canvas-box');
        const socPercent = {soc_percent};
        
        if (typeof THREE === 'undefined') return;

        const width = container.clientWidth || 380;
        const height = container.clientHeight || 310;

        const scene = new THREE.Scene();
        const camera = new THREE.PerspectiveCamera(40, width / height, 0.1, 1000);
        camera.position.set(0, 1.2, 5.2);

        let renderer;
        try {{
            renderer = new THREE.WebGLRenderer({{ antialias: true, alpha: true }});
            renderer.setSize(width, height);
            renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
            renderer.shadowMap.enabled = true;
            container.appendChild(renderer.domElement);
        }} catch(e) {{
            return;
        }}

        const batteryGroup = new THREE.Group();
        scene.add(batteryGroup);
        batteryGroup.rotation.x = 0.35;
        batteryGroup.rotation.y = -0.45;

        // Materials
        const chassisMat = new THREE.MeshStandardMaterial({{ color: 0x111916, metalness: 0.85, roughness: 0.25 }});
        const chromeMat = new THREE.MeshStandardMaterial({{ color: 0xD0DCD5, metalness: 0.95, roughness: 0.15 }});
        const emeraldActiveMat = new THREE.MeshStandardMaterial({{ color: 0x00E58B, emissive: 0x00E58B, emissiveIntensity: 0.8, metalness: 0.3, roughness: 0.2 }});
        const cellDimMat = new THREE.MeshStandardMaterial({{ color: 0x22332B, emissive: 0x07110C, emissiveIntensity: 0.1, metalness: 0.6, roughness: 0.4 }});
        const glassMat = new THREE.MeshPhysicalMaterial({{ color: 0x17211C, transparent: true, opacity: 0.45, roughness: 0.1, metalness: 0.1, clearcoat: 1.0 }});

        // 1. Lower Enclosure Tray
        const tray = new THREE.Mesh(new THREE.BoxGeometry(3.2, 0.35, 1.8), chassisMat);
        tray.position.y = -0.7;
        batteryGroup.add(tray);

        // 2. Base Bevel Ring
        const bevel = new THREE.Mesh(new THREE.BoxGeometry(3.3, 0.08, 1.9), chromeMat);
        bevel.position.y = -0.52;
        batteryGroup.add(bevel);

        // 3. Transparent Protective Acrylic Canopy
        const canopy = new THREE.Mesh(new THREE.BoxGeometry(3.1, 1.1, 1.7), glassMat);
        canopy.position.y = 0.05;
        batteryGroup.add(canopy);

        // 4. Cylindrical Cells (8 structural cells)
        const activeCount = Math.round((socPercent / 100.0) * 8);
        const cellRadius = 0.26;
        const cellHeight = 0.95;
        const cellGeo = new THREE.CylinderGeometry(cellRadius, cellRadius, cellHeight, 32);
        const ringGeo = new THREE.TorusGeometry(cellRadius + 0.02, 0.025, 16, 32);

        let cellIndex = 0;
        for (let row = 0; row < 2; row++) {{
            for (let col = 0; col < 4; col++) {{
                const x = (col - 1.5) * 0.68;
                const z = (row - 0.5) * 0.72;
                const isActive = cellIndex < activeCount;
                const mat = isActive ? emeraldActiveMat : cellDimMat;

                const cell = new THREE.Mesh(cellGeo, mat);
                cell.position.set(x, 0.05, z);
                batteryGroup.add(cell);

                const cap = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.12, 0.08, 16), chromeMat);
                cap.position.set(x, 0.55, z);
                batteryGroup.add(cap);

                if (isActive) {{
                    const ring1 = new THREE.Mesh(ringGeo, emeraldActiveMat);
                    ring1.rotation.x = Math.PI / 2;
                    ring1.position.set(x, 0.2, z);
                    batteryGroup.add(ring1);

                    const ring2 = new THREE.Mesh(ringGeo, emeraldActiveMat);
                    ring2.rotation.x = Math.PI / 2;
                    ring2.position.set(x, -0.2, z);
                    batteryGroup.add(ring2);
                }}
                cellIndex++;
            }}
        }}

        // 5. Copper Busbars
        const busbarMat = new THREE.MeshStandardMaterial({{ color: 0x00E58B, emissive: 0x00B86B, emissiveIntensity: 0.5, metalness: 0.9 }});
        const bus1 = new THREE.Mesh(new THREE.BoxGeometry(2.3, 0.04, 0.08), busbarMat);
        bus1.position.set(0, 0.56, -0.36);
        batteryGroup.add(bus1);

        const bus2 = new THREE.Mesh(new THREE.BoxGeometry(2.3, 0.04, 0.08), busbarMat);
        bus2.position.set(0, 0.56, 0.36);
        batteryGroup.add(bus2);

        // 6. Charging Connector & Cable
        const port = new THREE.Mesh(new THREE.BoxGeometry(0.35, 0.45, 0.5), chassisMat);
        port.position.set(1.7, 0.0, 0);
        batteryGroup.add(port);

        const plug = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.18, 0.6, 24), chromeMat);
        plug.rotation.z = Math.PI / 2;
        plug.position.set(1.85, 0.0, 0);
        batteryGroup.add(plug);

        const curve = new THREE.CubicBezierCurve3(
            new THREE.Vector3(2.1, 0, 0),
            new THREE.Vector3(2.6, -0.4, 0.2),
            new THREE.Vector3(2.3, -1.2, 0.6),
            new THREE.Vector3(1.8, -1.6, 0.9)
        );
        const cable = new THREE.Mesh(new THREE.TubeGeometry(curve, 20, 0.07, 12, false), new THREE.MeshStandardMaterial({{ color: 0x0C110F, roughness: 0.7 }}));
        batteryGroup.add(cable);

        // 7. Lighting
        scene.add(new THREE.AmbientLight(0x1F3327, 1.8));
        const mainLight = new THREE.DirectionalLight(0xF2F7F4, 2.2);
        mainLight.position.set(4, 6, 5);
        scene.add(mainLight);

        const rimLight = new THREE.DirectionalLight(0x00E58B, 3.0);
        rimLight.position.set(-4, -2, -3);
        scene.add(rimLight);

        const emeraldPoint = new THREE.PointLight(0x00E58B, 3.5, 6);
        emeraldPoint.position.set(0, 0.3, 0);
        scene.add(emeraldPoint);

        // 8. Particle Energy Sparkles
        const pCount = 40;
        const pPositions = new Float32Array(pCount * 3);
        for (let i = 0; i < pCount * 3; i += 3) {{
            pPositions[i] = (Math.random() - 0.5) * 3.4;
            pPositions[i+1] = (Math.random() - 0.5) * 1.6;
            pPositions[i+2] = (Math.random() - 0.5) * 2.2;
        }}
        const pGeo = new THREE.BufferGeometry();
        pGeo.setAttribute('position', new THREE.BufferAttribute(pPositions, 3));
        const pMat = new THREE.PointsMaterial({{ color: 0x00E58B, size: 0.045, transparent: true, opacity: 0.75, blending: THREE.AdditiveBlending }});
        const particles = new THREE.Points(pGeo, pMat);
        batteryGroup.add(particles);

        // Mouse Tracking
        let mouseX = 0, mouseY = 0;
        let targetRotY = -0.45, targetRotX = 0.35;
        window.addEventListener('mousemove', (e) => {{
            const rect = container.getBoundingClientRect();
            mouseX = ((e.clientX - rect.left - (rect.width / 2)) / (rect.width / 2));
            mouseY = ((e.clientY - rect.top - (rect.height / 2)) / (rect.height / 2));
            targetRotY = -0.45 + mouseX * 0.45;
            targetRotX = 0.35 + mouseY * 0.25;
        }});

        let clock = new THREE.Clock();
        function animate() {{
            requestAnimationFrame(animate);
            const time = clock.getElapsedTime();
            batteryGroup.rotation.y += (targetRotY + Math.sin(time * 0.8) * 0.08 - batteryGroup.rotation.y) * 0.05;
            batteryGroup.rotation.x += (targetRotX + Math.cos(time * 0.6) * 0.04 - batteryGroup.rotation.x) * 0.05;
            batteryGroup.position.y = Math.sin(time * 1.5) * 0.08;
            emeraldPoint.intensity = 2.8 + Math.sin(time * 3.0) * 1.0;
            particles.rotation.y = time * 0.15;
            renderer.render(scene, camera);
        }}
        animate();

        window.addEventListener('resize', () => {{
            const w = container.clientWidth || 380;
            const h = container.clientHeight || 310;
            camera.aspect = w / h;
            camera.updateProjectionMatrix();
            renderer.setSize(w, h);
        }});
    }})();
    </script>
    </body>
    </html>
    """)


# ------------------------------------------------------------------------------
# SIDEBAR NAVIGATION
# ------------------------------------------------------------------------------
def render_sidebar() -> str:
    """Render refined automotive navigation rail with custom SVG vectors."""
    brand_html = textwrap.dedent("""
    <div style="padding:0.2rem 0 1.2rem 0; border-bottom:1px solid rgba(153, 190, 169, 0.14); margin-bottom:1.1rem;">
        <div style="display:flex; align-items:center; gap:10px;">
            <svg width="28" height="28" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
                <circle cx="16" cy="16" r="14" stroke="#00E58B" stroke-width="1.8" stroke-dasharray="3 3" opacity="0.65"/>
                <circle cx="16" cy="16" r="10" stroke="rgba(153, 190, 169, 0.3)" stroke-width="1.2"/>
                <polygon points="16,4 20,16 16,13 12,16" fill="#00E58B"/>
                <polygon points="16,28 12,16 16,19 20,16" fill="#66766D"/>
                <circle cx="16" cy="16" r="2.2" fill="#F2F7F4"/>
            </svg>
            <div>
                <div style="font-size:1.1rem; font-weight:800; letter-spacing:0.04em; color:#F2F7F4; line-height:1.1;">CHARGECOMPASS</div>
                <div style="font-size:0.62rem; font-weight:700; color:#00E58B; letter-spacing:0.06em; text-transform:uppercase;">AI ROUTE & ENERGY INTELLIGENCE</div>
            </div>
        </div>
        <div style="font-size:0.75rem; color:#93A49A; margin-top:0.4rem; font-style:italic;">Every Journey. Optimized.</div>
    </div>
    """)
    st.sidebar.markdown(brand_html, unsafe_allow_html=True)

    nav_options = [
        "Overview",
        "Route Intelligence",
        "Charging Network",
        "Live Tracking",
        "Journey History",
        "Vehicle & Battery",
        "System Settings",
    ]

    current_idx = 0
    if st.session_state.get("nav_page") in nav_options:
        current_idx = nav_options.index(st.session_state["nav_page"])

    selected_page = st.sidebar.radio(
        "Navigation Menu",
        nav_options,
        index=current_idx,
        key="nav_radio_selection",
        label_visibility="collapsed",
    )
    st.session_state["nav_page"] = selected_page

    # Sidebar Status Indicator Footer
    status_info = get_backend_status()
    conn_color = "#00E58B" if status_info["connected"] else "#F59E0B"
    conn_label = "FastAPI 2.0 Engine" if status_info["connected"] else "In-Process Engine"

    foot_html = textwrap.dedent(f"""
    <div style="margin-top:2.5rem; padding-top:1rem; border-top:1px solid rgba(153, 190, 169, 0.14); font-size:0.78rem;">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.4rem;">
            <span style="color:#66766D;">SYSTEM STATUS</span>
            <span style="display:inline-flex; align-items:center; gap:5px; color:{conn_color}; font-weight:700;">
                <span style="width:6px; height:6px; border-radius:50%; background:{conn_color};"></span> {conn_label}
            </span>
        </div>
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.4rem;">
            <span style="color:#66766D;">MODEL ARCH</span>
            <span style="color:#F2F7F4; font-weight:600;">Random Forest v1.0</span>
        </div>
        <div style="display:flex; justify-content:space-between; align-items:center;">
            <span style="color:#66766D;">REGISTRY</span>
            <span style="color:#00E58B; font-weight:600;">997 Verified Hubs</span>
        </div>
    </div>
    """)
    st.sidebar.markdown(foot_html, unsafe_allow_html=True)
    return selected_page


# ------------------------------------------------------------------------------
# TOP STATUS BAR
# ------------------------------------------------------------------------------
def render_top_navbar(title: str, subtitle: str) -> None:
    """Render automotive header strip with telemetry readouts."""
    status_info = get_backend_status()
    conn_color = "#00E58B" if status_info["connected"] else "#F59E0B"
    conn_text = "FastAPI 2.0 Active" if status_info["connected"] else "In-Process Mode"

    profiles = load_vehicle_profiles()
    v_key = st.session_state.get("vehicle_key", "ather_450x")
    v_spec = profiles.get(v_key, {})
    v_name = v_spec.get("display_name", "Ather 450X Style")
    soc = int(st.session_state.get("soc_percent", 72))
    cap_kwh = float(v_spec.get("battery_capacity_kwh", 3.7))
    eff_wh = float(v_spec.get("efficiency_wh_per_km", 33.0))
    usable_km = max(0.0, ((soc - 10.0) / 100.0) * cap_kwh / (eff_wh / 1000.0))

    header_html = textwrap.dedent(f"""
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.8rem; margin-bottom:1.2rem; padding-bottom:0.8rem; border-bottom:1px solid rgba(153, 190, 169, 0.14);">
        <div>
            <div style="font-size:1.35rem; font-weight:800; color:#F2F7F4; letter-spacing:-0.01em;">{title}</div>
            <div style="font-size:0.82rem; color:#93A49A; margin-top:0.15rem;">{subtitle}</div>
        </div>
        <div style="display:flex; align-items:center; gap:0.75rem; flex-wrap:wrap;">
            <span class="status-pill-green" style="border-color:{conn_color}; color:{conn_color};">
                <span style="width:6px; height:6px; border-radius:50%; background:{conn_color};"></span>
                {conn_text}
            </span>
            <div style="background:#17211C; border:1px solid rgba(153, 190, 169, 0.18); border-radius:8px; padding:0.25rem 0.8rem; font-size:0.78rem; display:flex; align-items:center; gap:8px;">
                <span style="color:#66766D;">VEHICLE</span>
                <span style="color:#F2F7F4; font-weight:700;">{v_name}</span>
                <span style="color:#00E58B; font-weight:700;">{soc}%</span>
                <span style="color:#93A49A;">(~{usable_km:.0f} km range)</span>
            </div>
        </div>
    </div>
    """)
    st.markdown(header_html, unsafe_allow_html=True)


# ------------------------------------------------------------------------------
# PAGE 1: OVERVIEW COCKPIT
# ------------------------------------------------------------------------------
def render_overview() -> None:
    """Render executive EV intelligence cockpit with metrics and corridor shortcuts."""
    profiles = load_vehicle_profiles()
    v_key = st.session_state.get("vehicle_key", "ather_450x")
    v_spec = profiles.get(v_key, {})
    v_name = v_spec.get("display_name", "Ather 450X Style")
    soc = int(st.session_state.get("soc_percent", 72))
    cap_kwh = float(v_spec.get("battery_capacity_kwh", 3.7))
    eff_wh = float(v_spec.get("efficiency_wh_per_km", 33.0))
    eff_kwh = eff_wh / 1000.0
    usable_km = max(0.0, ((soc - 10.0) / 100.0) * cap_kwh / eff_kwh)
    total_km = (cap_kwh / eff_kwh)

    # Top KPI Strip
    kpi_col1, kpi_col2, kpi_col3, kpi_col4 = st.columns(4)
    with kpi_col1:
        with st.container(border=True):
            st.markdown(textwrap.dedent("""
            <div style="font-size:0.75rem; color:#66766D; font-weight:700; text-transform:uppercase;">CHARGING REGISTRY</div>
            <div style="font-size:1.8rem; font-weight:800; color:#00E58B; margin-top:0.2rem;">997 Hubs</div>
            <div style="font-size:0.78rem; color:#93A49A; margin-top:0.2rem;">354 Cities across India</div>
            """), unsafe_allow_html=True)
    with kpi_col2:
        with st.container(border=True):
            st.markdown(textwrap.dedent(f"""
            <div style="font-size:0.75rem; color:#66766D; font-weight:700; text-transform:uppercase;">ACTIVE VEHICLE</div>
            <div style="font-size:1.35rem; font-weight:800; color:#F2F7F4; margin-top:0.35rem;">{v_name}</div>
            <div style="font-size:0.78rem; color:#93A49A; margin-top:0.2rem;">{cap_kwh:.1f} kWh Battery • {eff_wh:.0f} Wh/km</div>
            """), unsafe_allow_html=True)
    with kpi_col3:
        with st.container(border=True):
            st.markdown(textwrap.dedent(f"""
            <div style="font-size:0.75rem; color:#66766D; font-weight:700; text-transform:uppercase;">CURRENT BATTERY</div>
            <div style="font-size:1.8rem; font-weight:800; color:#00E58B; margin-top:0.2rem;">{soc}% SOC</div>
            <div style="font-size:0.78rem; color:#93A49A; margin-top:0.2rem;">Usable Range: ~{usable_km:.1f} km</div>
            """), unsafe_allow_html=True)
    with kpi_col4:
        with st.container(border=True):
            st.markdown(textwrap.dedent("""
            <div style="font-size:0.75rem; color:#66766D; font-weight:700; text-transform:uppercase;">PREDICTIVE AI</div>
            <div style="font-size:1.8rem; font-weight:800; color:#A4FFD5; margin-top:0.2rem;">Random Forest</div>
            <div style="font-size:0.78rem; color:#93A49A; margin-top:0.2rem;">Trained on Intercity Highways</div>
            """), unsafe_allow_html=True)

    # Main Grid: Quick-Launch Corridors + Infrastructure Breakdown
    grid_col1, grid_col2 = st.columns([1.6, 1], gap="medium")

    with grid_col1:
        with st.container(border=True):
            st.markdown(textwrap.dedent("""
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.8rem;">
                <h3 style="margin:0; font-size:1.15rem; color:#F2F7F4;">Featured Intercity EV Corridors</h3>
                <span class="status-pill-green">Verified Routing</span>
            </div>
            <div style="font-size:0.82rem; color:#93A49A; margin-bottom:1rem;">Select a popular route corridor to analyze stops, range feasibility, and charging risks:</div>
            """), unsafe_allow_html=True)

            c_btn1, c_btn2 = st.columns(2)
            with c_btn1:
                if st.button("Chennai ➔ Bengaluru\n340 km · 3 Stops Recommended", key="ov_route_1", use_container_width=True):
                    st.session_state["start_location_name"] = "Chennai"
                    st.session_state["dest_location_name"] = "Bengaluru"
                    st.session_state["nav_page"] = "Route Intelligence"
                    st.session_state["plan_result"] = None
                    st.rerun()

                if st.button("Bengaluru ➔ Mysuru\n145 km · Direct / 1 Stop", key="ov_route_3", use_container_width=True):
                    st.session_state["start_location_name"] = "Bengaluru"
                    st.session_state["dest_location_name"] = "Mysuru"
                    st.session_state["nav_page"] = "Route Intelligence"
                    st.session_state["plan_result"] = None
                    st.rerun()

            with c_btn2:
                if st.button("Chennai ➔ Kovilpatti\n580 km · 5 Stops Recommended", key="ov_route_2", use_container_width=True):
                    st.session_state["start_location_name"] = "Chennai"
                    st.session_state["dest_location_name"] = "Kovilpatti"
                    st.session_state["nav_page"] = "Route Intelligence"
                    st.session_state["plan_result"] = None
                    st.rerun()

                if st.button("Madurai ➔ Coimbatore\n210 km · 2 Stops Recommended", key="ov_route_4", use_container_width=True):
                    st.session_state["start_location_name"] = "Madurai"
                    st.session_state["dest_location_name"] = "Coimbatore"
                    st.session_state["nav_page"] = "Route Intelligence"
                    st.session_state["plan_result"] = None
                    st.rerun()

    with grid_col2:
        with st.container(border=True):
            st.markdown(textwrap.dedent("""
            <h3 style="margin:0 0 0.8rem 0; font-size:1.15rem; color:#F2F7F4;">National Charger Network</h3>
            <div style="font-size:0.82rem; color:#93A49A; margin-bottom:1rem;">Distribution of registered public charging points:</div>
            """), unsafe_allow_html=True)

            try:
                df_chargers = pd.read_csv(CHARGERS_FILE)
                top_ops = df_chargers["operator"].value_counts().head(5).reset_index()
                top_ops.columns = ["Operator", "Hubs"]
                chart = alt.Chart(top_ops).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, color="#00E58B").encode(
                    x=alt.X("Hubs:Q", title="Stations Count", axis=alt.Axis(gridColor="rgba(153,190,169,0.1)", titleColor="#93A49A", labelColor="#66766D")),
                    y=alt.Y("Operator:N", sort="-x", title="", axis=alt.Axis(titleColor="#93A49A", labelColor="#F2F7F4")),
                ).properties(height=210, background="transparent")
                st.altair_chart(chart, use_container_width=True)
            except Exception:
                st.info("Charger network statistics unavailable.")


# ------------------------------------------------------------------------------
# PAGE 2: ROUTE INTELLIGENCE & HERO SECTION
# ------------------------------------------------------------------------------
def render_route_planner_form() -> None:
    """Render the immersive route planner with 3D Battery Pack and configuration controls."""
    profiles = load_vehicle_profiles()

    # 1. Automotive Hero Section
    with st.container(border=True):
        hero_left, hero_right = st.columns([1.3, 1], gap="medium")

        with hero_left:
            st.markdown(textwrap.dedent("""
            <div style="padding-top:0.4rem;">
                <div style="font-size:0.75rem; font-weight:700; color:#00E58B; text-transform:uppercase; letter-spacing:0.06em;">AUTONOMOUS CORRIDOR OPTIMIZATION</div>
                <h1 style="font-size:2.2rem; font-weight:800; color:#F2F7F4; margin:0.3rem 0 0.6rem 0; line-height:1.15; letter-spacing:-0.02em;">Plan your next move.</h1>
                <p style="font-size:0.95rem; color:#93A49A; line-height:1.6; max-width:540px;">
                    AI-powered route intelligence for every electric journey. ChargeCompass simulates turn-by-turn road physics, corridor charger density, and battery health to ensure safe arrival.
                </p>
            </div>
            """), unsafe_allow_html=True)

            v_sel = st.session_state.get("vehicle_key", "ather_450x")
            v_spec = profiles.get(v_sel, {})
            v_name = v_spec.get("display_name", "Ather 450X Style")
            soc = int(st.session_state.get("soc_percent", 72))
            cap_kwh = float(v_spec.get("battery_capacity_kwh", 3.7))
            eff_wh = float(v_spec.get("efficiency_wh_per_km", 33.0))
            eff_kwh = eff_wh / 1000.0
            usable_km = max(0.0, ((soc - 10.0) / 100.0) * cap_kwh / eff_kwh)

            st.markdown(textwrap.dedent(f"""
            <div style="display:inline-flex; align-items:center; gap:12px; background:#17211C; border:1px solid rgba(153, 190, 169, 0.2); border-radius:10px; padding:0.6rem 1rem; margin-top:1.2rem;">
                <div style="width:8px; height:8px; border-radius:50%; background:#00E58B; box-shadow:0 0 10px #00E58B;"></div>
                <div style="font-size:0.85rem; color:#F2F7F4; font-weight:600;">ACTIVE TELEMETRY: <span style="color:#00E58B;">{v_name}</span> ({soc}% SOC · ~{usable_km:.0f} km usable)</div>
            </div>
            """), unsafe_allow_html=True)

        with hero_right:
            # Embedded 3D Three.js WebGL Battery Component
            hero_3d_html = generate_3d_battery_hero_html(soc, v_name)
            components.html(hero_3d_html, height=320)

    # 2. Journey Configuration Panel
    with st.container(border=True):
        st.markdown(textwrap.dedent("""
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:1.1rem;">
            <h3 style="margin:0; font-size:1.15rem; color:#F2F7F4;">Journey Endpoints & Vehicle Configuration</h3>
            <span style="font-size:0.78rem; color:#93A49A;">Deterministic Safety Reserve: 10%</span>
        </div>
        """), unsafe_allow_html=True)

        col_orig, col_swap, col_dest = st.columns([1, 0.12, 1], gap="small")

        with col_orig:
            st.markdown("<label style='font-weight:700; color:#93A49A; font-size:0.78rem; text-transform:uppercase;'>ORIGIN LOCATION</label>", unsafe_allow_html=True)
            start_val = st.text_input(
                "Start Location",
                value=st.session_state.get("start_location_name", "Chennai"),
                placeholder="Search starting city or hub (e.g. Chennai, Bengaluru...)",
                key="input_start_loc",
                label_visibility="collapsed",
            )
            if st.button("Use Current Location (Chennai)", key="btn_my_location", use_container_width=True):
                st.session_state["start_location_name"] = "Chennai"
                st.session_state["start_coords"] = (13.0827, 80.2707)
                st.toast("Origin locked to Chennai (13.0827, 80.2707)", icon="📍")
                st.rerun()

        with col_swap:
            st.markdown("<div style='height:1.5rem;'></div>", unsafe_allow_html=True)
            if st.button("⇄", key="btn_swap_locs", help="Swap Start and Destination", use_container_width=True):
                curr_start = st.session_state.get("start_location_name", "Chennai")
                curr_dest = st.session_state.get("dest_location_name", "Kovilpatti")
                st.session_state["start_location_name"] = curr_dest
                st.session_state["dest_location_name"] = curr_start
                st.rerun()

        with col_dest:
            st.markdown("<label style='font-weight:700; color:#93A49A; font-size:0.78rem; text-transform:uppercase;'>DESTINATION LOCATION</label>", unsafe_allow_html=True)
            dest_val = st.text_input(
                "Destination",
                value=st.session_state.get("dest_location_name", "Kovilpatti"),
                placeholder="Search destination city or hub (e.g. Kovilpatti, Madurai...)",
                key="input_dest_loc",
                label_visibility="collapsed",
            )

        # Quick Suggested Routes Chips
        st.markdown(textwrap.dedent("""
        <div style="font-size:0.75rem; font-weight:700; color:#66766D; text-transform:uppercase; margin-top:0.8rem; margin-bottom:0.4rem;">Frequent Highway Corridors</div>
        """), unsafe_allow_html=True)
        r_chip1, r_chip2, r_chip3, r_chip4 = st.columns(4)
        with r_chip1:
            if st.button("Chennai ➔ Kovilpatti (580 km)", key="chip_1", use_container_width=True):
                st.session_state["start_location_name"] = "Chennai"
                st.session_state["dest_location_name"] = "Kovilpatti"
                st.session_state["vehicle_key"] = "scooter_b"
                st.session_state["plan_result"] = None
                st.rerun()
        with r_chip2:
            if st.button("Chennai ➔ Bengaluru (340 km)", key="chip_2", use_container_width=True):
                st.session_state["start_location_name"] = "Chennai"
                st.session_state["dest_location_name"] = "Bengaluru"
                st.rerun()
        with r_chip3:
            if st.button("Bengaluru ➔ Mysuru (145 km)", key="chip_3", use_container_width=True):
                st.session_state["start_location_name"] = "Bengaluru"
                st.session_state["dest_location_name"] = "Mysuru"
                st.rerun()
        with r_chip4:
            if st.button("Chennai ➔ Kanchipuram (75 km)", key="chip_4", use_container_width=True):
                st.session_state["start_location_name"] = "Chennai"
                st.session_state["dest_location_name"] = "Kanchipuram"
                st.rerun()

        st.markdown("<div style='height:0.8rem;'></div>", unsafe_allow_html=True)

        # Vehicle & Battery Configuration Row
        v_col1, v_col2 = st.columns(2, gap="large")

        with v_col1:
            st.markdown("<label style='font-weight:700; color:#93A49A; font-size:0.78rem; text-transform:uppercase;'>ELECTRIC SCOOTER MODEL</label>", unsafe_allow_html=True)
            v_keys = list(profiles.keys())
            sel_key = st.selectbox(
                "Select Vehicle",
                v_keys,
                index=v_keys.index(st.session_state.get("vehicle_key", "ather_450x")) if st.session_state.get("vehicle_key") in v_keys else 0,
                format_func=lambda k: profiles[k].get("display_name", k.upper()),
                key="sel_vehicle",
                label_visibility="collapsed",
            )
            st.session_state["vehicle_key"] = sel_key
            v_spec = profiles.get(sel_key, {})
            battery_cap = float(v_spec.get("battery_capacity_kwh", 3.7))
            efficiency_wh = float(v_spec.get("efficiency_wh_per_km", 33.0))
            eff_kwh = efficiency_wh / 1000.0

            vspec_html = textwrap.dedent(f"""
            <div style="background:#17211C; border-radius:10px; padding:0.8rem 1rem; margin-top:0.5rem; font-size:0.82rem; color:#93A49A; line-height:1.6; border:1px solid rgba(153, 190, 169, 0.12);">
                <div>• Battery Capacity: <strong style="color:#F2F7F4;">{battery_cap:.1f} kWh</strong></div>
                <div>• Highway Consumption: <strong style="color:#F2F7F4;">{efficiency_wh:.0f} Wh/km</strong> ({eff_kwh:.3f} kWh/km)</div>
                <div>• Rated 100% Range: <strong style="color:#00E58B;">{battery_cap / eff_kwh:.1f} km</strong></div>
            </div>
            """)
            st.markdown(vspec_html, unsafe_allow_html=True)

        with v_col2:
            st.markdown("<label style='font-weight:700; color:#93A49A; font-size:0.78rem; text-transform:uppercase;'>CURRENT BATTERY LEVEL (SOC)</label>", unsafe_allow_html=True)
            soc_val = st.slider(
                "Current Battery SOC",
                min_value=5,
                max_value=100,
                value=int(st.session_state.get("soc_percent", 72)),
                step=1,
                format="%d%%",
                key="slider_soc",
                label_visibility="collapsed",
            )
            st.session_state["soc_percent"] = soc_val
            safety_reserve = float(st.session_state.get("safety_reserve_percent", 10.0))
            available_energy = (soc_val / 100.0) * battery_cap
            usable_energy = max(0.0, ((soc_val - safety_reserve) / 100.0) * battery_cap)
            usable_range_km = usable_energy / eff_kwh if eff_kwh > 0 else 0.0

            soc_html = textwrap.dedent(f"""
            <div style="background:#17211C; border:1px solid rgba(153, 190, 169, 0.14); padding:0.85rem 1.1rem; border-radius:10px; margin-top:0.4rem;">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <span style="font-size:0.78rem; font-weight:700; color:#66766D; text-transform:uppercase;">USABLE HIGHWAY RANGE</span>
                    <span style="font-size:1.25rem; font-weight:800; color:#00E58B;">{usable_range_km:.1f} km</span>
                </div>
                <div style="font-size:0.78rem; color:#93A49A; margin-top:0.3rem;">
                    Usable Energy: <strong style="color:#F2F7F4;">{usable_energy:.2f} kWh</strong> (Reserves {safety_reserve:.0f}% buffer)
                </div>
            </div>
            """)
            st.markdown(soc_html, unsafe_allow_html=True)

        st.markdown("<div style='height:0.8rem;'></div>", unsafe_allow_html=True)

        # Route Strategy Selection
        st.markdown("<label style='font-weight:700; color:#93A49A; font-size:0.78rem; text-transform:uppercase;'>ROUTING STRATEGY</label>", unsafe_allow_html=True)
        strategy = st.selectbox(
            "Strategy",
            ["balanced", "safe_reserve", "fastest"],
            format_func=lambda s: {"balanced": "Balanced (Optimal Stops)", "safe_reserve": "Safe Reserve (High Margin)", "fastest": "Fastest (Deep Discharge)"}.get(s, s),
            key="sel_strategy",
            label_visibility="collapsed",
        )
        corridor_slider = 25.0

    # Primary Action Button
    if st.button("⚡ ANALYZE ROUTE & ENERGY", key="btn_plan_now", type="primary", use_container_width=True):
        if not start_val.strip() or not dest_val.strip():
            st.error("Please enter both a start location and destination.")
            return

        with st.status("ChargeCompass AI is planning your journey...", expanded=True) as status:
            st.write("✓ Resolving coordinates for origin and destination...")
            start_geo = resolve_location(start_val)
            dest_geo = resolve_location(dest_val)

            if not start_geo:
                status.update(label="Start location could not be resolved.", state="error")
                st.error(f"Could not locate starting location '{start_val}'. Please verify city name.")
                return
            if not dest_geo:
                status.update(label="Destination location could not be resolved.", state="error")
                st.error(f"Could not locate destination '{dest_val}'. Please verify city name.")
                return

            st.write(f"✓ Coordinates: {start_geo[2]} ➔ {dest_geo[2]}")
            st.write("✓ Calculating OSRM driving route geometry & road network...")
            st.write("✓ Scanning corridor charging stations from national registry...")
            st.write("✓ Evaluating battery physics & charger reachability matrix...")
            st.write("✓ Running Random Forest risk model & safety rules...")

            try:
                plan_result = plan_chargecompass_journey(
                    origin={"latitude": float(start_geo[0]), "longitude": float(start_geo[1])},
                    destination={"latitude": float(dest_geo[0]), "longitude": float(dest_geo[1])},
                    initial_soc_percent=float(soc_val),
                    vehicle=sel_key,
                    provider="osrm",
                    corridor_km=corridor_slider,
                    safety_reserve_percent=float(safety_reserve),
                    strategy=strategy,
                )
                plan_result = normalize_journey_plan(plan_result)
                status.update(label="Journey plan computed successfully!", state="complete")
            except Exception as e:
                err_msg = str(e)
                status.update(label="Calculation failed.", state="error")
                if any(kw in err_msg.lower() for kw in ["osrm", "timeout", "connection"]):
                    st.error("Route calculation service is temporarily unavailable due to a network timeout. Please try again.")
                else:
                    st.error(f"Routing could not be completed: {err_msg}")
                return

        # Save to session
        st.session_state["start_location_name"] = start_val.strip()
        st.session_state["dest_location_name"] = dest_val.strip()
        st.session_state["start_coords"] = (start_geo[0], start_geo[1])
        st.session_state["dest_coords"] = (dest_geo[0], dest_geo[1])
        st.session_state["plan_result"] = plan_result

        # Add to history
        if "journey_history" not in st.session_state:
            st.session_state["journey_history"] = []
        st.session_state["journey_history"].append({
            "timestamp": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
            "origin": start_val.strip(),
            "destination": dest_val.strip(),
            "vehicle": v_name,
            "distance_km": plan_result["route_distance_km"],
            "stops_count": plan_result["stops_count"],
            "feasible": plan_result["feasible"],
            "status_headline": plan_result["status_headline"],
            "status_color": plan_result["status_color"],
        })
        st.rerun()


# ------------------------------------------------------------------------------
# PAGE 2 CONTINUED: JOURNEY RESULTS DASHBOARD
# ------------------------------------------------------------------------------
def render_journey_results_dashboard() -> None:
    """Render automotive dashboard with OpenStreetMap, Altair chart, and stop timelines."""
    raw_plan = st.session_state.get("plan_result")
    if not raw_plan:
        return
    plan = normalize_journey_plan(raw_plan)

    route_dist = plan["route_distance_km"]
    travel_min = plan["route_duration_minutes"]
    charge_min = plan["estimated_charging_time_minutes"]
    total_min = plan["total_trip_time_minutes"]
    dest_soc = plan["destination_arrival_soc"]
    stops = plan["stops"]
    stops_count = plan["stops_count"]
    is_direct = plan["is_direct_possible"]
    ml_risk = plan["ml_risk"]
    timeline = plan.get("battery_timeline", [])
    candidate_chargers = plan.get("candidate_chargers", [])
    start_name = st.session_state.get("start_location_name", "Origin")
    dest_name = st.session_state.get("dest_location_name", "Destination")
    route_geom = plan.get("route_geometry", {})
    is_simulated = plan.get("provider") == "simulated_corridor"
    map_engine_name = "Simulated Highway Corridor" if is_simulated else "OpenStreetMap Engine"
    dist_engine_label = "Simulated Corridor" if is_simulated else "OSRM Driving Route"
    dest_soc_str = f"{dest_soc:.1f}%" if (dest_soc is not None and plan.get("feasibility") != "UNREACHABLE_GAP") else "N/A"
    dest_soc_sub = "Reserve Limit: 10.0%" if (dest_soc is not None and plan.get("feasibility") != "UNREACHABLE_GAP") else "Depleted on Route" 

    # Top Control Bar
    top_col1, top_col2 = st.columns([2, 1])
    with top_col1:
        st.markdown(textwrap.dedent(f"""
        <div style="font-size:0.75rem; font-weight:700; color:#00E58B; text-transform:uppercase; letter-spacing:0.04em;">JOURNEY INTELLIGENCE RESULT</div>
        <h2 style="margin:0.2rem 0 0.5rem 0; font-size:1.6rem; color:#F2F7F4;">{start_name} ➔ {dest_name}</h2>
        """), unsafe_allow_html=True)
    with top_col2:
        if st.button("← Plan Another Journey", key="btn_top_reset", use_container_width=True):
            st.session_state["plan_result"] = None
            st.rerun()

    # 1. Feasibility Hero Banner
    raw_status = str(plan.get("status_color", "#00E58B")).lower()
    if "#10b981" in raw_status or "green" in raw_status or "#00e58b" in raw_status:
        banner_cls = "hero-banner-green"
        status_accent = "#00E58B"
        badge_txt = "🟢 DIRECT NON-STOP TRIP POSSIBLE"
    elif "#f59e0b" in raw_status or "amber" in raw_status or "orange" in raw_status:
        banner_cls = "hero-banner-amber"
        status_accent = "#F59E0B"
        badge_txt = "🟡 CHARGING STOPS REQUIRED"
    else:
        banner_cls = "hero-banner-red"
        status_accent = "#EF4444"
        badge_txt = "🔴 DESTINATION UNREACHABLE"

    feasibility_html = textwrap.dedent(f"""
    <div class="{banner_cls}">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.8rem;">
            <div>
                <span class="status-pill-green" style="border-color:{status_accent}; color:{status_accent}; margin-bottom:0.5rem;">{badge_txt}</span>
                <div style="font-size:1.45rem; font-weight:800; color:#F2F7F4; margin-top:0.3rem;">{plan.get('status_headline', 'Feasibility Computed')}</div>
                <div style="font-size:0.9rem; color:#93A49A; margin-top:0.25rem; max-width:720px;">{plan.get('status_explanation', '')}</div>
            </div>
            <div style="text-align:right;">
                <div style="font-size:0.75rem; color:#66766D; font-weight:700; text-transform:uppercase;">DESTINATION BATTERY</div>
                <div style="font-size:2.2rem; font-weight:800; color:{status_accent}; line-height:1.1;">{dest_soc_str}</div>
                <div style="font-size:0.75rem; color:#93A49A;">{dest_soc_sub}</div>
            </div>
        </div>
    </div>
    """)
    st.markdown(feasibility_html, unsafe_allow_html=True)

    # 2. Key Metrics Row
    m_col1, m_col2, m_col3, m_col4 = st.columns(4)
    with m_col1:
        with st.container(border=True):
            st.markdown(textwrap.dedent(f"""
            <div style="font-size:0.75rem; color:#66766D; font-weight:700; text-transform:uppercase;">TOTAL DISTANCE</div>
            <div style="font-size:1.6rem; font-weight:800; color:#00E58B; margin-top:0.15rem;">{route_dist:.1f} km</div>
            <div style="font-size:0.75rem; color:#93A49A;">{dist_engine_label}</div>
            """), unsafe_allow_html=True)
    with m_col2:
        with st.container(border=True):
            st.markdown(textwrap.dedent(f"""
            <div style="font-size:0.75rem; color:#66766D; font-weight:700; text-transform:uppercase;">RIDING TIME</div>
            <div style="font-size:1.6rem; font-weight:800; color:#F2F7F4; margin-top:0.15rem;">{int(travel_min)} mins</div>
            <div style="font-size:0.75rem; color:#93A49A;">~{travel_min/60.0:.1f} hours on road</div>
            """), unsafe_allow_html=True)
    with m_col3:
        with st.container(border=True):
            st.markdown(textwrap.dedent(f"""
            <div style="font-size:0.75rem; color:#66766D; font-weight:700; text-transform:uppercase;">CHARGING DURATION</div>
            <div style="font-size:1.6rem; font-weight:800; color:#A4FFD5; margin-top:0.15rem;">{int(charge_min)} mins</div>
            <div style="font-size:0.75rem; color:#93A49A;">{stops_count} Recommended Stops</div>
            """), unsafe_allow_html=True)
    with m_col4:
        with st.container(border=True):
            st.markdown(textwrap.dedent(f"""
            <div style="font-size:0.75rem; color:#66766D; font-weight:700; text-transform:uppercase;">TOTAL JOURNEY TIME</div>
            <div style="font-size:1.6rem; font-weight:800; color:#F2F7F4; margin-top:0.15rem;">{int(total_min)} mins</div>
            <div style="font-size:0.75rem; color:#93A49A;">Riding + Fast Charging</div>
            """), unsafe_allow_html=True)

    # 3. Interactive Route Map & Overview Side Panel
    map_col, side_col = st.columns([2.1, 1], gap="medium")
    coords = route_geom.get("coordinates", [])

    with map_col:
        with st.container(border=True):
            st.markdown(textwrap.dedent("""
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.4rem;">
                <h3 style="margin:0; font-size:1.15rem; color:#F2F7F4;">Automotive Route & Energy Map</h3>
                <span class="status-pill-green">{map_engine_name}</span>
            </div>
            <div style="font-size:0.82rem; color:#93A49A; margin-bottom:0.8rem;">OSRM highway geometry, turn-by-turn road network, and numbered corridor charging stops:</div>
            """), unsafe_allow_html=True)

            if coords:
                lat_lons = [[p[1], p[0]] for p in coords]
                mid_lat = sum(p[0] for p in lat_lons) / len(lat_lons)
                mid_lon = sum(p[1] for p in lat_lons) / len(lat_lons)

                f_map = folium.Map(location=[mid_lat, mid_lon], zoom_start=8, tiles="OpenStreetMap")

                # Blue Route polyline (Original working implementation preserved)
                folium.PolyLine(
                    lat_lons,
                    color="#4F46E5",
                    weight=5,
                    opacity=0.88,
                    tooltip=f"Route: {start_name} ➔ {dest_name} ({route_dist:.1f} km)"
                ).add_to(f_map)

                # Start Marker (Green Pin)
                folium.Marker(
                    location=lat_lons[0],
                    popup=f"<b>📍 START: {start_name}</b><br>Initial Battery: {st.session_state.get('soc_percent', 72)}%",
                    tooltip=f"Start: {start_name}",
                    icon=folium.Icon(color="green", icon="play", prefix="fa"),
                ).add_to(f_map)

                # Destination Marker (Red Flag)
                folium.Marker(
                    location=lat_lons[-1],
                    popup=f"<b>🏁 DESTINATION: {dest_name}</b><br>Estimated Arrival Battery: {dest_soc_str}",
                    tooltip=f"Destination: {dest_name}",
                    icon=folium.Icon(color="red", icon="flag", prefix="fa"),
                ).add_to(f_map)

                # Numbered Selected Charging Stops
                for s in stops:
                    s_num = s["stop_number"]
                    s_lat = s["latitude"]
                    s_lon = s["longitude"]
                    s_name = s["station_name"]
                    s_arr_soc = s["arrival_soc_percent"]
                    s_dur = s["estimated_charge_time_min"]
                    s_points = s["charging_points"]

                    pop_html = textwrap.dedent(f"""
                    <div style='font-family:-apple-system,sans-serif; min-width:200px; color:#0F172A;'>
                        <div style='background:#4F46E5; color:white; padding:4px 8px; border-radius:4px; font-weight:bold; font-size:12px;'>
                            ⚡ STOP #{s_num}: {s_name}
                        </div>
                        <div style='padding:6px 2px; font-size:12px; color:#1E293B; line-height:1.5;'>
                            • Distance from start: <b>{s['route_position_km']:.1f} km</b><br>
                            • Arrival Battery: <b style='color:#10B981;'>{s_arr_soc:.1f}%</b><br>
                            • Charge to: <b>90%</b> ({s_dur:.0f} mins)<br>
                            • Points: <b>{s_points}</b> | Op: <b>{s['operator']}</b><br>
                            <small style='color:#64748B;'>Static Registry Dataset • Not Real-time IoT</small>
                        </div>
                    </div>
                    """)
                    div_html = f"""
                    <div style="background-color:#4F46E5; color:white; border-radius:50%; width:30px; height:30px; 
                         display:flex; align-items:center; justify-content:center; font-weight:bold; font-size:12px; 
                         border:2px solid white; box-shadow:0 3px 8px rgba(79,70,229,0.5);">
                         ⚡{s_num}
                    </div>
                    """
                    folium.Marker(
                        location=[s_lat, s_lon],
                        popup=folium.Popup(pop_html, max_width=280),
                        tooltip=f"Stop #{s_num}: {s_name} ({s_dur:.0f}m)",
                        icon=folium.DivIcon(html=div_html, icon_size=(30, 30), icon_anchor=(15, 15)),
                    ).add_to(f_map)

                # Candidate Stations along corridor
                selected_ids = {s.get("station_id") for s in stops}
                for c in candidate_chargers:
                    if c.get("station_id") in selected_ids:
                        continue
                    c_lat = c.get("latitude")
                    c_lon = c.get("longitude")
                    if not c_lat or not c_lon:
                        continue
                    r_status = c.get("reachability_status", "reachable")
                    dot_color = "#3B82F6" if r_status == "reachable" else ("#F59E0B" if r_status == "low_reserve" else "#94A3B8")
                    badge_text = c.get("reachability_badge", "Reachable")

                    c_popup = f"""
                    <div style='font-family:-apple-system,sans-serif; min-width:180px; color:#0F172A;'>
                        <b>⚡ {c.get('station_name', 'Charging Station')}</b><br>
                        <span style='font-size:11px; color:#475569;'>Operator: {c.get('operator', 'Public')} | Points: {c.get('charging_points', 1)}</span><br>
                        <span style='font-size:11px;'>Status: <b>{badge_text}</b></span><br>
                        <span style='font-size:11px;'>Distance along corridor: <b>{c.get('route_position_km', 0):.1f} km</b></span><br>
                        <small style='color:#94A3B8;'>Static Registry Dataset • Not Real-time IoT</small>
                    </div>
                    """
                    folium.CircleMarker(
                        location=[c_lat, c_lon],
                        radius=5,
                        color=dot_color,
                        fill=True,
                        fill_color=dot_color,
                        fill_opacity=0.75,
                        popup=folium.Popup(c_popup, max_width=250),
                        tooltip=f"{c.get('station_name', 'Charging Station')} ({badge_text})",
                    ).add_to(f_map)

                # Fit bounds to frame the route perfectly
                min_lat = min(p[0] for p in lat_lons)
                max_lat = max(p[0] for p in lat_lons)
                min_lon = min(p[1] for p in lat_lons)
                max_lon = max(p[1] for p in lat_lons)
                f_map.fit_bounds([[min_lat, min_lon], [max_lat, max_lon]])

                map_html = f_map._repr_html_()
                components.html(map_html, height=520)
            else:
                st.info("Route geometry not available to plot.")

    with side_col:
        with st.container(border=True):
            st.markdown(textwrap.dedent("""
            <h3 style="margin:0 0 0.8rem 0; font-size:1.15rem; color:#F2F7F4;">Journey Sequence</h3>
            """), unsafe_allow_html=True)

            if not stops:
                if is_direct:
                    st.markdown(textwrap.dedent(f"""
                    <div style="background:#0D2018; border:1px solid #00E58B; border-radius:10px; padding:1rem;">
                        <strong style="color:#00E58B; font-size:0.95rem;">Non-Stop Direct Route</strong>
                        <div style="font-size:0.82rem; color:#93A49A; margin-top:0.4rem; line-height:1.5;">
                            • Depart <strong>{start_name}</strong> at <strong>{st.session_state.get('soc_percent', 72)}%</strong> battery.<br>
                            • Ride <strong>{route_dist:.1f} km</strong> (~{int(travel_min)} mins).<br>
                            • Arrive at <strong>{dest_name}</strong> with <strong>{dest_soc_str}</strong> remaining.
                        </div>
                    </div>
                    """), unsafe_allow_html=True)
                else:
                    st.markdown(textwrap.dedent("""
                    <div style="background:#230E11; border:1px solid #EF4444; border-radius:10px; padding:1rem;">
                        <strong style="color:#EF4444; font-size:0.95rem;">Unreachable Corridor Gap</strong>
                        <div style="font-size:0.82rem; color:#93A49A; margin-top:0.4rem;">
                            No charging stations could be identified within the current battery range.
                        </div>
                    </div>
                    """), unsafe_allow_html=True)
            else:
                st.markdown(f"<div style='font-size:0.8rem; color:#93A49A; margin-bottom:0.6rem;'><strong>{stops_count}</strong> Charging Stops Recommended:</div>", unsafe_allow_html=True)
                for s in stops:
                    s_arr = s["arrival_soc_percent"]
                    st.markdown(textwrap.dedent(f"""
                    <div class="stop-card" style="padding:0.75rem 0.9rem; margin-bottom:0.5rem; font-size:0.82rem;">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <strong style="color:#00E58B;">Stop #{s['stop_number']}</strong>
                            <span class="status-pill-green" style="font-size:0.7rem; padding:0.15rem 0.5rem;">Arr: {s_arr:.1f}%</span>
                        </div>
                        <div style="color:#F2F7F4; margin-top:0.2rem; font-weight:600;">{s['station_name']}</div>
                        <div style="color:#66766D; font-size:0.75rem; margin-top:0.15rem;">At km {s['route_position_km']:.1f} • Charge {s['estimated_charge_time_min']:.0f}m</div>
                    </div>
                    """), unsafe_allow_html=True)

    # 4. Detailed Analysis Tabs
    tab_stops, tab_forecast, tab_timeline, tab_risk, tab_limits = st.tabs([
        "Corridor Stops",
        "Battery & Energy Forecast",
        "Itinerary Sequence",
        "AI Risk Intelligence",
        "Data Sources & Limitations",
    ])

    with tab_stops:
        with st.container(border=True):
            st.markdown("<h3 style='margin:0 0 0.8rem 0; font-size:1.15rem; color:#F2F7F4;'>Recommended Corridor Charging Stops</h3>", unsafe_allow_html=True)
            if not stops:
                if is_direct:
                    st.success(f"No charging stops required! Your vehicle can reach {dest_name} directly with {dest_soc_str} battery reserve remaining.")
                else:
                    st.warning("No reachable charging stations identified on this corridor.")
            else:
                for s in stops:
                    stop_card_html = textwrap.dedent(f"""
                    <div class="stop-card">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem;">
                            <div>
                                <strong style="font-size:1.05rem; color:#00E58B;">Stop #{s['stop_number']}: {s['station_name']}</strong>
                                <div style="font-size:0.8rem; color:#93A49A; margin-top:0.2rem;">Location: {s.get('city', '')}, {s.get('state', '')} • Operator: <strong style="color:#F2F7F4;">{s.get('operator', 'Public')}</strong> • Points: <strong style="color:#F2F7F4;">{s.get('charging_points', 1)}</strong></div>
                            </div>
                            <span class="status-pill-green">Arrival Battery: {s['arrival_soc_percent']:.1f}%</span>
                        </div>
                        <div style="margin-top:0.8rem; background:#111916; border-radius:8px; padding:0.7rem 1rem; border:1px solid rgba(153, 190, 169, 0.12); font-size:0.82rem; color:#93A49A; display:flex; justify-content:space-between; flex-wrap:wrap; gap:0.8rem;">
                            <div>Distance: <strong style="color:#F2F7F4;">{s['route_position_km']:.1f} km</strong></div>
                            <div>Charge Duration: <strong style="color:#00E58B;">{s['estimated_charge_time_min']:.0f} mins</strong></div>
                            <div>SOC Target: <strong style="color:#F2F7F4;">{s['arrival_soc_percent']:.0f}% ➔ {s['departure_soc_percent']:.0f}%</strong></div>
                            <div>Energy Added: <strong style="color:#A4FFD5;">{s['energy_charged_kwh']:.2f} kWh</strong></div>
                        </div>
                    </div>
                    """)
                    st.markdown(stop_card_html, unsafe_allow_html=True)

    with tab_forecast:
        with st.container(border=True):
            st.markdown("<h3 style='margin:0 0 0.3rem 0; font-size:1.15rem; color:#F2F7F4;'>State of Charge (SOC) vs. Journey Distance</h3>", unsafe_allow_html=True)
            st.caption("Battery drain during driving legs and rapid replenishment during charging stops. The red line marks your 10% safety reserve.")
            if timeline:
                df_timeline = pd.DataFrame(timeline)
                df_timeline["distance_km"] = df_timeline["distance_km"].round(1)
                df_timeline["soc"] = df_timeline["soc"].round(1)
                if "label" in df_timeline.columns and "event" not in df_timeline.columns:
                    df_timeline["event"] = df_timeline["label"]
                elif "event" not in df_timeline.columns:
                    df_timeline["event"] = "Waypoint"

                tooltip_cols = ["distance_km:Q", "soc:Q"]
                if "event" in df_timeline.columns:
                    tooltip_cols.insert(0, "event:N")
                if "location" in df_timeline.columns:
                    tooltip_cols.append("location:N")

                base_line = alt.Chart(df_timeline).mark_line(color="#00E58B", strokeWidth=3.5, interpolate="linear").encode(
                    x=alt.X("distance_km:Q", title="Highway Distance (km)", axis=alt.Axis(gridColor="rgba(153,190,169,0.1)", titleColor="#93A49A", labelColor="#66766D")),
                    y=alt.Y("soc:Q", title="Battery SOC (%)", scale=alt.Scale(domain=[0, 105]), axis=alt.Axis(gridColor="rgba(153,190,169,0.1)", titleColor="#93A49A", labelColor="#66766D")),
                    tooltip=tooltip_cols,
                )
                rule_df = pd.DataFrame([{"reserve": 10.0}])
                rule_line = alt.Chart(rule_df).mark_rule(color="#EF4444", strokeDash=[6, 4], strokeWidth=2).encode(
                    y="reserve:Q",
                    tooltip=alt.value("10% Safety Reserve Threshold"),
                )
                chart = (base_line + rule_line).properties(width="container", height=340, background="transparent")
                st.altair_chart(chart, use_container_width=True)
            else:
                st.info("No timeline data generated.")

    with tab_timeline:
        with st.container(border=True):
            st.markdown("<h3 style='margin:0 0 0.8rem 0; font-size:1.15rem; color:#F2F7F4;'>Leg-by-Leg Itinerary Sequence</h3>", unsafe_allow_html=True)
            if not stops:
                st.info("Direct journey without intermediate charging stops.")
            else:
                for idx, s in enumerate(stops):
                    leg_html = textwrap.dedent(f"""
                    <div class="leg-card">
                        <div style="font-size:1.2rem; font-weight:800; color:#00E58B; min-width:30px;">{idx+1}</div>
                        <div style="flex-grow:1;">
                            <div style="font-weight:700; color:#F2F7F4;">Stop #{s['stop_number']}: {s['station_name']}</div>
                            <div style="font-size:0.8rem; color:#93A49A;">Reach at km {s['route_position_km']:.1f} • Charge {s['estimated_charge_time_min']:.0f} mins to {s['departure_soc_percent']:.0f}% SOC</div>
                        </div>
                        <span class="status-pill-green">{s['energy_charged_kwh']:.1f} kWh</span>
                    </div>
                    """)
                    st.markdown(leg_html, unsafe_allow_html=True)

    with tab_risk:
        with st.container(border=True):
            st.markdown("<h3 style='margin:0 0 0.3rem 0; font-size:1.15rem; color:#F2F7F4;'>AI Risk Intelligence & Safety Assessment</h3>", unsafe_allow_html=True)
            st.caption("Random Forest risk classifier evaluating corridor charging density, vehicle efficiency, and safety reserve limits.")
            if ml_risk:
                rc1, rc2 = st.columns([1, 1.5], gap="large")
                ml_level = ml_risk.get('ml_risk_level', 'Low')
                final_level = ml_risk.get('final_risk_level', 'Low')
                overrides = ml_risk.get('safety_overrides', [])
                reasons = ml_risk.get('reasons', plan.get('reasons', []))
                recom = ml_risk.get('recommendation', '')

                density_str = f"{len(candidate_chargers) / (route_dist / 10.0):.2f} stations / 10 km" if route_dist > 0 else f"{len(candidate_chargers)} total stations"
                if stops:
                    max_gap = max([s.get('distance_from_prev_km', 0.0) for s in stops] + [max(0.0, route_dist - stops[-1].get('route_position_km', 0.0))])
                else:
                    max_gap = route_dist

                with rc1:
                    st.markdown(textwrap.dedent(f"""
                    <div style="background:#111916; border:1px solid rgba(153, 190, 169, 0.14); border-radius:10px; padding:1.2rem;">
                        <div style="font-size:0.75rem; color:#66766D; font-weight:700; text-transform:uppercase;">ML MODEL CLASSIFICATION</div>
                        <div style="font-size:1.8rem; font-weight:800; color:#00E58B; margin-top:0.2rem;">{ml_level}</div>
                        <div style="font-size:0.8rem; color:#93A49A; margin-top:0.4rem;">Final Safety Risk Level: <strong style="color:#F2F7F4;">{final_level}</strong></div>
                    </div>
                    """), unsafe_allow_html=True)
                with rc2:
                    st.markdown(textwrap.dedent(f"""
                    <div style="font-size:0.82rem; color:#93A49A; line-height:1.6;">
                        <div>• Corridor Charger Density: <strong style="color:#F2F7F4;">{density_str}</strong></div>
                        <div>• Maximum Inter-Charger Gap: <strong style="color:#F2F7F4;">{max_gap:.1f} km</strong></div>
                        <div>• Safety Overrides Applied: <strong style="color:#00E58B;">{len(overrides)} trigger(s)</strong></div>
                    </div>
                    """), unsafe_allow_html=True)

                if reasons or recom:
                    st.markdown("<div style='margin-top:0.8rem; font-size:0.85rem; color:#F2F7F4; font-weight:600;'>AI Safety Findings & Recommendations:</div>", unsafe_allow_html=True)
                    for r_item in (reasons or [])[:4]:
                        st.markdown(f"<div style='font-size:0.8rem; color:#93A49A;'>• {r_item}</div>", unsafe_allow_html=True)
                    if recom:
                        st.markdown(f"<div style='margin-top:0.4rem; font-size:0.8rem; color:#A4FFD5;'>💡 <em>{recom}</em></div>", unsafe_allow_html=True)
            else:
                st.info("ML risk assessment data not available.")

    with tab_limits:
        with st.container(border=True):
            st.markdown("<h3 style='margin:0 0 0.8rem 0; font-size:1.15rem; color:#F2F7F4;'>Data Sources & System Disclosures</h3>", unsafe_allow_html=True)
            st.markdown(textwrap.dedent("""
            • **Verified National Charger Registry**: Charging station operational status and connector points are sourced from the verified India National EV Charging Station Registry (`chargers_clean.csv`). They represent registered public infrastructure, not live IoT socket occupancy.
            • **Routing Engine**: Turn-by-turn road geometries and highway distances are calculated via OpenStreetMap / OSRM network profiles.
            • **AI ML Model**: The Random Forest classifier assesses corridor safety and flags sparse charger gaps based on verified training data.
            • **Vehicle Physics**: Energy consumption uses standard two-wheeler test cycles (30-38 Wh/km) with a configurable emergency safety reserve buffer.
            """))


# ------------------------------------------------------------------------------
# PAGE 3: CHARGING NETWORK EXPLORER
# ------------------------------------------------------------------------------
def render_charging_stations_explorer() -> None:
    """Render interactive charging network search across 997 verified stations."""
    plan = st.session_state.get("plan_result")
    candidate_chargers = plan.get("candidate_chargers", []) if plan else []

    mode = st.radio(
        "Station View Mode",
        ["All National Registered Stations (997 Hubs)", "Active Route Corridor Stations"],
        horizontal=True,
        key="radio_station_view",
    )

    if mode == "Active Route Corridor Stations":
        if not candidate_chargers:
            st.info("No active route planned. Please plan a journey first or switch to 'All National Registered Stations'.")
            return
        with st.container(border=True):
            rows = []
            for idx, c in enumerate(candidate_chargers):
                rows.append({
                    "#": idx + 1,
                    "Station Name": c.get("station_name", "N/A"),
                    "Location": f"{c.get('city', '')}, {c.get('state', '')}",
                    "Position (km)": round(c.get("route_position_km", 0.0), 1),
                    "Arrival SOC": f"{c.get('arrival_soc_percent', 0.0):.1f}%",
                    "Status": c.get("reachability_badge", "🟢 Reachable"),
                    "Operator": c.get("operator", "Public"),
                })
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        try:
            df_chargers = pd.read_csv(CHARGERS_FILE)
        except Exception:
            df_chargers = pd.DataFrame()

        with st.container(border=True):
            col_s1, col_s2 = st.columns([1.5, 1])
            with col_s1:
                search_query = st.text_input("Search Station or City", placeholder="e.g. Chennai, Madurai, Tata Power, Bolt.Earth...", key="in_search_chargers")
            with col_s2:
                op_filter = st.selectbox("Filter by Operator", ["All Operators"] + sorted(list(df_chargers["operator"].dropna().unique())), key="sel_op_filter")

            filtered_df = df_chargers
            if search_query.strip():
                sq = search_query.strip().lower()
                filtered_df = filtered_df[
                    filtered_df["station_name"].astype(str).str.lower().str.contains(sq) |
                    filtered_df["city"].astype(str).str.lower().str.contains(sq) |
                    filtered_df["operator"].astype(str).str.lower().str.contains(sq)
                ]
            if op_filter != "All Operators":
                filtered_df = filtered_df[filtered_df["operator"] == op_filter]

            st.caption(f"Showing **{len(filtered_df)}** registered charging stations:")
            display_cols = ["station_id", "station_name", "city", "state", "charging_points", "status", "operator"]
            available_cols = [c for c in display_cols if c in filtered_df.columns]
            st.dataframe(filtered_df[available_cols].head(100), use_container_width=True, hide_index=True)


# ------------------------------------------------------------------------------
# PAGE 4: LIVE JOURNEY TRACKING & SIMULATOR
# ------------------------------------------------------------------------------
def render_live_tracking_panel() -> None:
    """Render highway progress simulator and real-time vehicle telemetry HUD."""
    raw_plan = st.session_state.get("plan_result")
    if not raw_plan:
        st.info("No active route to track. Please compute a journey in Route Intelligence first.")
        if st.button("Go to Route Intelligence"):
            st.session_state["nav_page"] = "Route Intelligence"
            st.rerun()
        return

    plan = normalize_journey_plan(raw_plan)
    route_dist = plan["route_distance_km"]
    route_geom = plan.get("route_geometry", {})
    timeline = plan.get("battery_timeline", [])
    stops = plan["stops"]

    col_sim, col_telemetry = st.columns([1.3, 1], gap="large")

    with col_sim:
        with st.container(border=True):
            st.markdown("### Highway Simulator Controls")
            progress_pct = st.slider(
                "Simulated Highway Progress",
                min_value=0,
                max_value=100,
                value=int(st.session_state.get("sim_progress_pct", 25)),
                step=5,
                format="%d%%",
                key="slider_sim_progress",
            )
            st.session_state["sim_progress_pct"] = progress_pct
            sim_off_route = st.checkbox("Simulate Off-Route Deviation (>2.0 km from corridor)", key="check_off_route")

            # Interpolate coordinates along polyline
            coords = route_geom.get("coordinates", [])
            current_lat, current_lon = (13.0827, 80.2707)
            if coords:
                coord_idx = int((progress_pct / 100.0) * (len(coords) - 1))
                c_pt = coords[coord_idx]
                current_lat, current_lon = float(c_pt[1]), float(c_pt[0])
                if sim_off_route:
                    current_lat += 0.035
                    current_lon += 0.035

            current_traveled_km = (progress_pct / 100.0) * route_dist

            # Off-Route Alert
            if sim_off_route:
                st.error("⚠️ OFF-ROUTE ALERT: Vehicle drifted >2.0 km away from highway corridor!")
                if st.button("🔄 Recalculate Route from Current GPS Location", key="btn_recalc"):
                    st.session_state["start_coords"] = (current_lat, current_lon)
                    st.session_state["start_location_name"] = f"GPS ({current_lat:.3f}, {current_lon:.3f})"
                    st.session_state["nav_page"] = "Route Intelligence"
                    st.session_state["plan_result"] = None
                    st.rerun()

            # Render Tracking Mini-Map
            if coords:
                lat_lons = [[p[1], p[0]] for p in coords]
                t_map = folium.Map(location=[current_lat, current_lon], zoom_start=9, tiles="OpenStreetMap")
                folium.PolyLine(lat_lons, color="#4F46E5", weight=4, opacity=0.8).add_to(t_map)
                veh_color = "red" if sim_off_route else "green"
                folium.Marker(
                    location=[current_lat, current_lon],
                    tooltip=f"Vehicle Position ({progress_pct}%)",
                    icon=folium.Icon(color=veh_color, icon="motorcycle", prefix="fa"),
                ).add_to(t_map)
                components.html(t_map._repr_html_(), height=340)

    with col_telemetry:
        with st.container(border=True):
            st.markdown("### Cockpit Telemetry HUD")
            curr_sim_soc = max(5, int(st.session_state.get("soc_percent", 72) - (progress_pct * 0.6)))
            st.metric("Simulated Highway Progress", f"{progress_pct}%", f"{current_traveled_km:.1f} of {route_dist:.1f} km")
            st.metric("Estimated Battery Remaining", f"{curr_sim_soc}%", f"-{progress_pct * 0.6:.1f}% consumed")
            st.metric("Cruising Speed", "62 km/h", "Eco Mode")


# ------------------------------------------------------------------------------
# PAGE 5: JOURNEY HISTORY
# ------------------------------------------------------------------------------
def render_journey_history() -> None:
    """Render saved journey history records with 1-click reload back into planner."""
    history = st.session_state.get("journey_history", [])
    if not history:
        with st.container(border=True):
            st.info("No journeys recorded yet in this session. Calculate a route in Route Intelligence to log a trip.")
        return

    with st.container(border=True):
        st.markdown(f"### Recent Journey Records ({len(history)} trips logged)")
        for idx, h in enumerate(reversed(history)):
            col1, col2 = st.columns([3, 1])
            with col1:
                st.markdown(textwrap.dedent(f"""
                <div style="background:#17211C; border:1px solid rgba(153,190,169,0.14); border-radius:10px; padding:1rem; margin-bottom:0.8rem;">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <strong style="font-size:1.1rem; color:#F2F7F4;">{h['origin']} ➔ {h['destination']}</strong>
                        <span class="status-pill-green">{h['status_headline']}</span>
                    </div>
                    <div style="font-size:0.82rem; color:#93A49A; margin-top:0.3rem;">
                        {h['timestamp']} • {h['vehicle']} • {h['distance_km']:.1f} km • {h['stops_count']} stops
                    </div>
                </div>
                """), unsafe_allow_html=True)
            with col2:
                if st.button(f"Reload Route #{len(history)-idx}", key=f"btn_reload_{idx}", use_container_width=True):
                    st.session_state["start_location_name"] = h["origin"]
                    st.session_state["dest_location_name"] = h["destination"]
                    st.session_state["nav_page"] = "Route Intelligence"
                    st.rerun()


# ------------------------------------------------------------------------------
# PAGE 6: VEHICLE & BATTERY SPECIFICATIONS
# ------------------------------------------------------------------------------
def render_vehicle_settings() -> None:
    """Render EV two-wheeler specifications and interactive battery cell visualizer."""
    profiles = load_vehicle_profiles()
    active_key = st.session_state.get("vehicle_key", "ather_450x")

    st.markdown(textwrap.dedent("""
    <div style="font-size:0.85rem; color:#93A49A; margin-bottom:1rem;">Verified battery capacities, nominal test cycle ranges, and highway efficiency metrics:</div>
    """), unsafe_allow_html=True)

    cols = st.columns(len(profiles))
    for idx, (k, p) in enumerate(profiles.items()):
        is_active = (k == active_key)
        border_style = "2px solid #00E58B" if is_active else "1px solid rgba(153, 190, 169, 0.14)"
        with cols[idx]:
            with st.container(border=True):
                st.markdown(textwrap.dedent(f"""
                <div style="text-align:center;">
                    <div style="font-size:0.75rem; color:#66766D; font-weight:700;">{'ACTIVE FLEET' if is_active else 'SCOOTER PROFILE'}</div>
                    <div style="font-size:1.05rem; font-weight:800; color:#F2F7F4; margin:0.3rem 0;">{p['display_name']}</div>
                    <div style="font-size:1.6rem; font-weight:800; color:#00E58B;">{p['nominal_range_km']:.0f} km</div>
                    <div style="font-size:0.75rem; color:#93A49A; margin-top:0.3rem;">Capacity: {p['battery_capacity_kwh']} kWh</div>
                    <div style="font-size:0.75rem; color:#93A49A;">Consumption: {p['efficiency_wh_per_km']} Wh/km</div>
                </div>
                """), unsafe_allow_html=True)
                if not is_active:
                    if st.button("Select Model", key=f"sel_v_{k}", use_container_width=True):
                        st.session_state["vehicle_key"] = k
                        st.rerun()


# ------------------------------------------------------------------------------
# PAGE 7: SYSTEM SETTINGS & SERVICE STATUS
# ------------------------------------------------------------------------------
def render_about_system_status() -> None:
    """Render service health diagnostics and algorithmic disclosures."""
    status_info = get_backend_status()
    with st.container(border=True):
        st.markdown("### Core Diagnostics & Microservice Health")
        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("FastAPI 2.0 Backend", "Online" if status_info["connected"] else "In-Process Mode", "Port 8000")
        with c2:
            st.metric("OSRM Routing API", "Operational", "router.project-osrm.org")
        with c3:
            st.metric("Charger Registry", "997 Hubs", "data/chargers_clean.csv")

    with st.container(border=True):
        st.markdown("### AI Route & Charging Risk Engine")
        st.markdown(textwrap.dedent("""
        ChargeCompass combines deterministic vehicle physics, spatial corridor station clustering,
        and a machine learning Random Forest classifier trained on intercity EV journeys.
        
        1. **OSRM Road Network**: Turn-by-turn road geometries, distance, and duration.
        2. **Corridor Station Clustering**: Scans static national charging registry within 25 km corridor radius.
        3. **Multi-Stop Reachability Matrix**: Evaluates battery drain leg-by-leg, accounting for minimum safety reserve.
        4. **Random Forest Classifier**: Evaluates charging density and corridor gaps to predict risk level.
        5. **Deterministic Safety Overrides**: Overrides ML predictions with strict safety constraints when battery reserves fall below critical thresholds.
        """))


# ------------------------------------------------------------------------------
# MAIN APPLICATION CONTROLLER
# ------------------------------------------------------------------------------
def main() -> None:
    """Main application lifecycle and page router."""
    if "nav_page" not in st.session_state:
        st.session_state["nav_page"] = "Overview"
    if "vehicle_key" not in st.session_state:
        st.session_state["vehicle_key"] = "ather_450x"
    if "soc_percent" not in st.session_state:
        st.session_state["soc_percent"] = 72
    if "safety_reserve_percent" not in st.session_state:
        st.session_state["safety_reserve_percent"] = 10.0

    render_custom_css()
    current_page = render_sidebar()

    if current_page == "Overview":
        render_top_navbar("System Overview & Cockpit", "Executive EV charging intelligence and network distribution")
        render_overview()
    elif current_page == "Route Intelligence":
        render_top_navbar("Route Intelligence", "AI-powered corridor planning, 3D energy simulation & risk analytics")
        if st.session_state.get("plan_result"):
            render_journey_results_dashboard()
        else:
            render_route_planner_form()
    elif current_page == "Charging Network":
        render_top_navbar("Charging Network", "Verified National EV Charging Station Registry across 354 cities")
        render_charging_stations_explorer()
    elif current_page == "Live Tracking":
        render_top_navbar("Live Journey Tracking", "Real-time highway progress simulation & telemetry")
        render_live_tracking_panel()
    elif current_page == "Journey History":
        render_top_navbar("Journey History", "Saved routes, energy consumption logs & 1-click reload")
        render_journey_history()
    elif current_page == "Vehicle & Battery":
        render_top_navbar("Vehicle & Battery Intelligence", "EV two-wheeler specifications, usable energy & cell health")
        render_vehicle_settings()
    elif current_page == "System Settings":
        render_top_navbar("System Settings", "Service health diagnostics & algorithm calibration")
        render_about_system_status()


if __name__ == "__main__":
    main()
