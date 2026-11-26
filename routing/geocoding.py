"""Geocoding service for ChargeCompass.

Combines high-performance offline presets for Indian cities, transit hubs,
and localities with Nominatim online geocoder fallback.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from geopy.geocoders import Nominatim

logger = logging.getLogger(__name__)

# Comprehensive Indian cities, hubs, and localities database
PRESET_LOCATIONS: dict[str, tuple[float, float, str]] = {
    # Tamil Nadu — Metros & Major Cities
    "chennai": (13.0827, 80.2707, "Chennai, Tamil Nadu"),
    "chennai airport": (12.9941, 80.1709, "Chennai International Airport (MAA), Chennai"),
    "chennai central": (13.0823, 80.2755, "Puratchi Thalaivar Dr. M.G. Ramachandran Central Railway Station, Chennai"),
    "anna nagar": (13.0878, 80.2170, "Anna Nagar, Chennai, Tamil Nadu"),
    "anna nagar, chennai": (13.0878, 80.2170, "Anna Nagar, Chennai, Tamil Nadu"),
    "t. nagar": (13.0418, 80.2341, "T. Nagar, Chennai, Tamil Nadu"),
    "t. nagar, chennai": (13.0418, 80.2341, "T. Nagar, Chennai, Tamil Nadu"),
    "t nagar": (13.0418, 80.2341, "T. Nagar, Chennai, Tamil Nadu"),
    "velachery": (12.9750, 80.2206, "Velachery, Chennai, Tamil Nadu"),
    "velachery, chennai": (12.9750, 80.2206, "Velachery, Chennai, Tamil Nadu"),
    "guindy": (13.0067, 80.2020, "Guindy, Chennai, Tamil Nadu"),
    "guindy, chennai": (13.0067, 80.2020, "Guindy, Chennai, Tamil Nadu"),
    "adyar": (13.0012, 80.2565, "Adyar, Chennai, Tamil Nadu"),
    "adyar, chennai": (13.0012, 80.2565, "Adyar, Chennai, Tamil Nadu"),
    "omr": (12.8950, 80.2270, "Old Mahabalipuram Road (OMR), Chennai"),
    "tambaram": (12.9249, 80.1000, "Tambaram, Chennai, Tamil Nadu"),
    "porur": (13.0382, 80.1565, "Porur, Chennai, Tamil Nadu"),
    "chromepet": (12.9516, 80.1462, "Chromepet, Chennai, Tamil Nadu"),
    "ambattur": (13.1143, 80.1548, "Ambattur, Chennai, Tamil Nadu"),

    # Tamil Nadu — Intercity & South Corridor (NH45 / NH38 / NH44)
    "kovilpatti": (9.1734, 77.8683, "Kovilpatti, Tamil Nadu"),
    "madurai": (9.9252, 78.1198, "Madurai, Tamil Nadu"),
    "tiruchirappalli": (10.7905, 78.7047, "Tiruchirappalli (Trichy), Tamil Nadu"),
    "trichy": (10.7905, 78.7047, "Tiruchirappalli (Trichy), Tamil Nadu"),
    "tirunelveli": (8.7139, 77.7567, "Tirunelveli, Tamil Nadu"),
    "thoothukudi": (8.7642, 78.1348, "Thoothukudi (Tuticorin), Tamil Nadu"),
    "tuticorin": (8.7642, 78.1348, "Thoothukudi (Tuticorin), Tamil Nadu"),
    "nagercoil": (8.1833, 77.4119, "Nagercoil, Tamil Nadu"),
    "kanyakumari": (8.0883, 77.5385, "Kanyakumari, Tamil Nadu"),
    "dindigul": (10.3673, 77.9803, "Dindigul, Tamil Nadu"),
    "virudhunagar": (9.5680, 77.9624, "Virudhunagar, Tamil Nadu"),
    "sattur": (9.3584, 77.9175, "Sattur, Tamil Nadu"),
    "sivakasi": (9.4533, 77.7983, "Sivakasi, Tamil Nadu"),
    "villupuram": (11.9401, 79.4861, "Villupuram, Tamil Nadu"),
    "tindivanam": (12.2343, 79.6548, "Tindivanam, Tamil Nadu"),
    "chengalpattu": (12.6841, 79.9836, "Chengalpattu, Tamil Nadu"),
    "kanchipuram": (12.8342, 79.7036, "Kanchipuram, Tamil Nadu"),
    "mahabalipuram": (12.6269, 80.1927, "Mahabalipuram, Tamil Nadu"),
    "pondicherry": (11.9416, 79.8083, "Puducherry (Pondicherry)"),
    "puducherry": (11.9416, 79.8083, "Puducherry (Pondicherry)"),
    "cuddalore": (11.7480, 79.7714, "Cuddalore, Tamil Nadu"),
    "thanjavur": (10.7870, 79.1378, "Thanjavur, Tamil Nadu"),
    "kumbakonam": (10.9602, 79.3845, "Kumbakonam, Tamil Nadu"),

    # Tamil Nadu — West Corridor
    "coimbatore": (11.0168, 76.9558, "Coimbatore, Tamil Nadu"),
    "salem": (11.6643, 78.1460, "Salem, Tamil Nadu"),
    "erode": (11.3410, 77.7172, "Erode, Tamil Nadu"),
    "tiruppur": (11.1085, 77.3411, "Tiruppur, Tamil Nadu"),
    "karur": (10.9601, 78.0766, "Karur, Tamil Nadu"),
    "namakkal": (11.2189, 78.1674, "Namakkal, Tamil Nadu"),
    "hosur": (12.7409, 77.8253, "Hosur, Tamil Nadu"),
    "vellore": (12.9165, 79.1325, "Vellore, Tamil Nadu"),
    "dharmapuri": (12.1211, 78.1582, "Dharmapuri, Tamil Nadu"),
    "krishnagiri": (12.5186, 78.2137, "Krishnagiri, Tamil Nadu"),
    "ooty": (11.4102, 76.6950, "Udhagamandalam (Ooty), Tamil Nadu"),
    "pollachi": (10.6609, 77.0089, "Pollachi, Tamil Nadu"),

    # Karnataka
    "bengaluru": (12.9716, 77.5946, "Bengaluru, Karnataka"),
    "bangalore": (12.9716, 77.5946, "Bengaluru, Karnataka"),
    "koramangala": (12.9352, 77.6245, "Koramangala, Bengaluru, Karnataka"),
    "indiranagar": (12.9784, 77.6408, "Indiranagar, Bengaluru, Karnataka"),
    "whitefield": (12.9698, 77.7499, "Whitefield, Bengaluru, Karnataka"),
    "electronic city": (12.8452, 77.6602, "Electronic City, Bengaluru, Karnataka"),
    "hsr layout": (12.9121, 77.6446, "HSR Layout, Bengaluru, Karnataka"),
    "yelahanka": (13.1007, 77.5963, "Yelahanka, Bengaluru, Karnataka"),
    "mysuru": (12.2958, 76.6394, "Mysuru (Mysore), Karnataka"),
    "mysore": (12.2958, 76.6394, "Mysuru (Mysore), Karnataka"),
    "mangalore": (12.9141, 74.8560, "Mangaluru, Karnataka"),
    "mangaluru": (12.9141, 74.8560, "Mangaluru, Karnataka"),
    "hubballi": (15.3647, 75.1240, "Hubballi, Karnataka"),
    "belagavi": (15.8497, 74.4977, "Belagavi, Karnataka"),

    # Telangana & Andhra Pradesh
    "hyderabad": (17.3850, 78.4867, "Hyderabad, Telangana"),
    "secunderabad": (17.4399, 78.4983, "Secunderabad, Telangana"),
    "gachibowli": (17.4401, 78.3489, "Gachibowli, Hyderabad, Telangana"),
    "vijayawada": (16.5062, 80.6480, "Vijayawada, Andhra Pradesh"),
    "visakhapatnam": (17.6868, 83.2185, "Visakhapatnam, Andhra Pradesh"),
    "tirupati": (13.6288, 79.4192, "Tirupati, Andhra Pradesh"),

    # Kerala
    "kochi": (9.9312, 76.2673, "Kochi, Kerala"),
    "ernakulam": (9.9816, 76.2999, "Ernakulam, Kochi, Kerala"),
    "thiruvananthapuram": (8.5241, 76.9366, "Thiruvananthapuram, Kerala"),
    "trivandrum": (8.5241, 76.9366, "Thiruvananthapuram, Kerala"),
    "kozhikode": (11.2588, 75.7804, "Kozhikode, Kerala"),
    "thrissur": (10.5276, 76.2144, "Thrissur, Kerala"),
    "palakkad": (10.7867, 76.6548, "Palakkad, Kerala"),

    # Other Major Metros
    "mumbai": (19.0760, 72.8777, "Mumbai, Maharashtra"),
    "pune": (18.5204, 73.8567, "Pune, Maharashtra"),
    "delhi": (28.6139, 77.2090, "New Delhi, Delhi"),
    "kolkata": (22.5726, 88.3639, "Kolkata, West Bengal"),
}


def _clean_query(query: str) -> str:
    cleaned = re.sub(r'[,.\-_]', ' ', str(query).lower()).strip()
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned


def geocode_location(location_name: str) -> tuple[float, float, str] | None:
    """Resolve location string to (latitude, longitude, display_name).

    Order of resolution:
    1. Exact preset match
    2. Tokenized/partial preset match
    3. Online Nominatim geocoding with timeout safety
    """
    if not location_name or not str(location_name).strip():
        return None

    raw_query = str(location_name).strip()
    cleaned = _clean_query(raw_query)

    # 1. Exact preset lookup
    if cleaned in PRESET_LOCATIONS:
        lat, lon, name = PRESET_LOCATIONS[cleaned]
        return lat, lon, name

    # 2. Key contains cleaned or vice versa
    for key, (lat, lon, name) in PRESET_LOCATIONS.items():
        if key == cleaned:
            return lat, lon, name

    for key, (lat, lon, name) in PRESET_LOCATIONS.items():
        if len(cleaned) >= 4 and (cleaned in key or key in cleaned):
            return lat, lon, name

    # 3. Online Nominatim geocoding
    try:
        geolocator = Nominatim(user_agent="ChargeCompass_App/2.0", timeout=5)
        query = raw_query
        if "india" not in query.lower():
            query += ", India"
        location = geolocator.geocode(query)
        if location and location.latitude is not None and location.longitude is not None:
            return float(location.latitude), float(location.longitude), str(location.address)
    except Exception as exc:
        logger.warning("Nominatim geocoding failed for %s: %s", raw_query, exc)

    return None


def reverse_geocode(latitude: float, longitude: float) -> str:
    """Return a readable place name for given coordinates."""
    # Check closest preset if within 3 km
    for lat, lon, name in PRESET_LOCATIONS.values():
        if abs(lat - latitude) < 0.03 and abs(lon - longitude) < 0.03:
            return name

    try:
        geolocator = Nominatim(user_agent="ChargeCompass_App/2.0", timeout=4)
        location = geolocator.reverse((latitude, longitude), exactly_one=True)
        if location and location.address:
            # Shorten address for clean display
            parts = [p.strip() for p in location.address.split(',')]
            return ', '.join(parts[:3])
    except Exception:
        pass

    return f"{latitude:.4f}, {longitude:.4f}"
