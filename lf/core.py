"""
LocalFinder core engine.

Handles geocoding, routing, and map generation.

Geocoding:  OpenStreetMap Nominatim (free, no API key)
Routing:    OSRM (driving/walk), OTP/Google/Estimate (transit)
Maps:       folium (OpenStreetMap tiles)
"""

import os
import sys
import json
import math
import time
import webbrowser
import requests

# ═══════════════════════════════════════
#  CONSTANTS
# ═══════════════════════════════════════

VERSION = '1.0.0'

DATA_DIR = os.environ.get(
    'LF_HOME', os.path.join(os.path.expanduser('~'), '.lf'))
ROUTES_DIR = os.path.join(DATA_DIR, 'routes')

NOMINATIM_URL = 'https://nominatim.openstreetmap.org/search'
OSRM_URL = 'https://router.project-osrm.org/route/v1'

# Transit providers (all optional, auto-detected)
OTP_URL = os.environ.get('LF_OTP_URL', '')
"""OpenTripPlanner server URL.
Example: http://localhost:8080/otp/routers/default
Requires OTP running locally with GTFS data loaded."""

GOOGLE_API_KEY = os.environ.get('GOOGLE_MAPS_KEY', '')
"""Google Directions API key for transit.
Optional. Falls back to estimation if not set."""

TRANSIT_PROVIDER_ORDER = ['otp', 'google', 'estimate']
"""Try providers in this order. First success wins."""

MODE_PROFILES = {
    'walk': 'foot',
    'car': 'driving',
    'moto': 'driving',
    'transit': None,
}

MODE_LABELS = {
    'walk': 'Walking',
    'car': 'Driving',
    'moto': 'Motorcycle',
    'transit': 'Public Transit',
}

# ═══ Global transit speed profiles (m/s) ═══
# Based on real-world averages across major cities worldwide.
# These are used by the estimation engine.

TRANSIT_PROFILES = {
    'bus': {
        'speed': 5.0,           # ~18 km/h with stops
        'wait_avg': 480,        # 8 min average wait
        'board_time': 30,       # 30s to board
        'stop_spacing': 400,    # ~400m between stops
    },
    'metro': {
        'speed': 9.5,           # ~34 km/h
        'wait_avg': 240,        # 4 min average wait
        'board_time': 20,       # 20s to board
        'stop_spacing': 1200,   # ~1.2km between stations
    },
    'tram': {
        'speed': 6.5,           # ~23 km/h
        'wait_avg': 360,        # 6 min average wait
        'board_time': 25,
        'stop_spacing': 500,
    },
    'train': {
        'speed': 14.0,          # ~50 km/h (urban rail)
        'wait_avg': 600,        # 10 min average wait
        'board_time': 45,
        'stop_spacing': 3000,   # ~3km between stations
    },
    'walk': {
        'speed': 1.39,          # ~5 km/h
    },
    'transfer': {
        'time': 300,            # 5 min between lines
    },
}

WALK_SPEED = 1.39
"""Average walking speed in m/s (~5 km/h)."""


# ═══════════════════════════════════════
#  UTILITIES
# ═══════════════════════════════════════

def ensure_dirs():
    """Create data directories if they don't exist."""
    os.makedirs(ROUTES_DIR, exist_ok=True)


def fmt_distance(meters):
    """Format distance in meters to human-readable string."""
    if meters < 1000:
        return '{}m'.format(int(meters))
    return '{:.1f}km'.format(meters / 1000)


def fmt_duration(seconds):
    """Format duration in seconds to human-readable string."""
    if seconds < 60:
        return '{}s'.format(int(seconds))
    if seconds < 3600:
        m = int(seconds // 60)
        s = int(seconds % 60)
        return '{}min {}s'.format(m, s) if s else '{}min'.format(m)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    return '{}h {}min'.format(h, m) if m else '{}h'.format(h)


def haversine(lat1, lon1, lat2, lon2):
    """Calculate straight-line distance between two points.

    Uses the Haversine formula for accuracy on a sphere.

    Args:
        lat1, lon1: First point coordinates.
        lat2, lon2: Second point coordinates.

    Returns:
        Distance in meters.
    """
    R = 6371000  # Earth radius in meters
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = math.sin(d_phi / 2) ** 2 + \
        math.cos(phi1) * math.cos(phi2) * \
        math.sin(d_lambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return R * c


def safe_get(url, params=None, headers=None, timeout=15):
    """Make an HTTP GET request with error handling."""
    try:
        resp = requests.get(
            url, params=params, headers=headers, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.Timeout:
        print('  X Request timed out ({}s)'.format(timeout))
    except requests.exceptions.ConnectionError:
        print('  X Connection error')
    except requests.exceptions.HTTPError as e:
        print('  X HTTP error: {}'.format(e))
    except json.JSONDecodeError:
        print('  X Invalid response from server')
    except Exception as e:
        print('  X Error: {}'.format(e))
    return None


# ═══════════════════════════════════════
#  GEOCODING
# ═══════════════════════════════════════

def geocode(query):
    """Convert an address to coordinates using Nominatim."""
    params = {
        'q': query,
        'format': 'json',
        'limit': 1,
        'addressdetails': 1,
    }
    headers = {
        'User-Agent': 'LocalFinder/{}'.format(VERSION),
    }

    data = safe_get(NOMINATIM_URL, params=params, headers=headers)
    if not data or len(data) == 0:
        return None

    result = data[0]
    return {
        'lat': float(result['lat']),
        'lon': float(result['lon']),
        'display_name': result.get('display_name', query),
    }


def geocode_two(origin_query, dest_query):
    """Geocode origin and destination with rate limiting."""
    print('  Geocoding origin...', end='', flush=True)
    origin = geocode(origin_query)
    if not origin:
        print(' not found')
        return None, None
    print(' ok')
    time.sleep(1)

    print('  Geocoding destination...', end='', flush=True)
    dest = geocode(dest_query)
    if not dest:
        print(' not found')
        return None, None
    print(' ok')

    return origin, dest


# ═══════════════════════════════════════
#  ROUTE SELECTION
# ═══════════════════════════════════════

def select_best_route(routes):
    """Select the best route from alternatives."""
    if len(routes) == 1:
        return routes[0]

    scored = []
    for route in routes:
        scored.append({
            'route': route,
            'duration': route['duration'],
            'distance': route['distance'],
        })

    fastest = min(scored, key=lambda r: r['duration'])
    shortest = min(scored, key=lambda r: r['distance'])

    if fastest['route'] is shortest['route']:
        return fastest['route']

    fastest_time = fastest['duration']
    shortest_time = shortest['duration']
    fastest_dist = fastest['distance']
    shortest_dist = shortest['distance']

    time_diff_pct = (shortest_time - fastest_time) / fastest_time * 100 \
        if fastest_time > 0 else 0
    dist_diff_pct = (fastest_dist - shortest_dist) / shortest_dist * 100 \
        if shortest_dist > 0 else 0

    if time_diff_pct < 15 and dist_diff_pct > 10:
        return shortest['route']
    if time_diff_pct >= 15:
        return fastest['route']
    if time_diff_pct < 5:
        return shortest['route']
    return fastest['route']


def build_route_comparison(routes, selected):
    """Build comparison of alternative routes."""
    comparison = []
    for route in routes:
        comparison.append({
            'distance': route['distance'],
            'duration': route['duration'],
            'selected': route is selected,
        })
    comparison.sort(key=lambda r: r['duration'])
    return comparison


# ═══════════════════════════════════════
#  ROUTING — OSRM (walk, car, moto)
# ═══════════════════════════════════════

def find_route(origin, dest, mode='car'):
    """Find the best route using OSRM.

    For walk/car/moto modes. Transit uses find_route_transit().
    """
    profile = MODE_PROFILES.get(mode)
    if profile is None:
        return find_route_transit(origin, dest)

    coords = '{},{};{},{}'.format(
        origin['lon'], origin['lat'],
        dest['lon'], dest['lat'])

    url = '{}/{}/{}'.format(OSRM_URL, profile, coords)
    params = {
        'overview': 'full',
        'geometries': 'geojson',
        'steps': 'true',
    }

    data = safe_get(url, params=params)
    if not data:
        return None

    if data.get('code') != 'Ok':
        print('  X OSRM: {}'.format(
            data.get('message', data.get('code', 'unknown'))))
        return None

    routes = data.get('routes', [])
    if not routes:
        return None

    best = select_best_route(routes)
    alternatives_count = len(routes)

    steps = []
    for leg in best.get('legs', []):
        for step in leg.get('steps', []):
            maneuver = step.get('maneuver', {})
            steps.append({
                'instruction': step.get('name', '(unnamed road)'),
                'type': maneuver.get('type', ''),
                'modifier': maneuver.get('modifier', ''),
                'distance': step.get('distance', 0),
                'duration': step.get('duration', 0),
                'mode': step.get('mode', ''),
            })

    result = {
        'distance': best['distance'],
        'duration': best['duration'],
        'geometry': best.get('geometry', {}),
        'steps': steps,
        'mode': mode,
        'alternatives_found': alternatives_count,
    }

    if alternatives_count > 1:
        result['route_comparison'] = build_route_comparison(
            routes, best)

    return result


# ═══════════════════════════════════════
#  ROUTING — TRANSIT (multi-provider)
# ═══════════════════════════════════════

def find_route_transit(origin, dest):
    """Find a public transit route using the best available provider.

    Tries providers in order:
    1. OpenTripPlanner (LF_OTP_URL) — exact, with GTFS data
    2. Google Directions (GOOGLE_MAPS_KEY) — exact, global
    3. Smart estimation — always works, anywhere in the world

    Args:
        origin: Dict with 'lat' and 'lon'.
        dest: Dict with 'lat' and 'lon'.

    Returns:
        Dict with route info.
    """
    for provider in TRANSIT_PROVIDER_ORDER:
        if provider == 'otp' and OTP_URL:
            print('  [OTP]', end='', flush=True)
            result = find_route_transit_otp(origin, dest)
            if result:
                return result
            print(' failed, trying next...')

        elif provider == 'google' and GOOGLE_API_KEY:
            print('  [Google]', end='', flush=True)
            result = find_route_transit_google(origin, dest)
            if result:
                return result
            print(' failed, trying next...')

        elif provider == 'estimate':
            print('  [estimate]', end='', flush=True)
            result = find_route_transit_estimate(origin, dest)
            if result:
                return result

    return None


# ═══════════════════════════════════════
#  TRANSIT PROVIDER 1: OpenTripPlanner
# ═══════════════════════════════════════

def find_route_transit_otp(origin, dest):
    """Find transit route using OpenTripPlanner.

    OTP must be running with GTFS data loaded.
    Set LF_OTP_URL env var (e.g., http://localhost:8080/otp/routers/default).

    Args:
        origin: Dict with 'lat' and 'lon'.
        dest: Dict with 'lat' and 'lon'.

    Returns:
        Dict with route info, or None.
    """
    url = '{}/plan'.format(OTP_URL.rstrip('/'))
    params = {
        'fromPlace': '{},{}'.format(origin['lat'], origin['lon']),
        'toPlace': '{},{}'.format(dest['lat'], dest['lon']),
        'mode': 'TRANSIT,WALK',
        'maxWalkDistance': 2000,
        'arriveBy': 'false',
        'numItineraries': 3,
        'walkSpeed': WALK_SPEED,
    }

    headers = {
        'Accept': 'application/json',
    }

    data = safe_get(url, params=params, headers=headers)
    if not data:
        return None

    plan = data.get('plan', {})
    itineraries = plan.get('itineraries', [])
    if not itineraries:
        return None

    # Pick best itinerary (fewest transfers, then shortest time)
    best = min(itineraries, key=lambda it: (
        len(it.get('legs', [])),
        it.get('duration', 999999),
    ))

    legs = best.get('legs', [])
    steps = []
    all_coords = []
    total_distance = 0

    for leg in legs:
        mode = leg.get('mode', 'WALK')
        distance = leg.get('distance', 0)
        duration = leg.get('duration', 0)
        total_distance += distance

        # Collect geometry
        leg_geom = leg.get('legGeometry', {})
        leg_points = decode_polyline(leg_geom.get('points', ''))
        all_coords.extend(leg_points)

        if mode == 'WALK':
            if distance < 50:
                continue  # Skip trivial walks
            to_name = leg.get('to', {}).get('name', 'destination')
            steps.append({
                'instruction': 'Walk to {}'.format(to_name),
                'type': 'walk',
                'modifier': '',
                'distance': distance,
                'duration': duration / 1000,  # OTP uses ms
                'mode': 'walk',
            })
        else:
            route_name = leg.get('routeShortName', '') or \
                leg.get('routeLongName', '?')
            agency = leg.get('agencyName', '')
            from_stop = leg.get('from', {}).get('name', '?')
            to_stop = leg.get('to', {}).get('name', '?')
            n_stops = leg.get('to', {}).get('stopIndex', 0) - \
                leg.get('from', {}).get('stopIndex', 0)

            instruction = 'Take {} {}'.format(mode, route_name)
            if from_stop and to_stop:
                instruction += ' ({} -> {})'.format(from_stop, to_stop)
            if n_stops > 0:
                instruction += ' [{} stops]'.format(n_stops)
            if agency:
                instruction += ' [{}]'.format(agency)

            steps.append({
                'instruction': instruction,
                'type': 'transit',
                'modifier': '',
                'distance': distance,
                'duration': duration / 1000,
                'mode': 'transit',
                'transit_mode': mode,
                'route': route_name,
            })

    # Build geometry
    if all_coords:
        geometry = {
            'type': 'LineString',
            'coordinates': [[c[1], c[0]] for c in all_coords],
        }
    else:
        geometry = {'type': 'LineString', 'coordinates': []}

    return {
        'distance': total_distance,
        'duration': best.get('duration', 0),
        'geometry': geometry,
        'steps': steps,
        'mode': 'transit',
        'transfers': max(0, len([l for l in legs
                                 if l.get('mode') != 'WALK']) - 1),
        'source': 'otp',
    }


def decode_polyline(encoded):
    """Decode a Google encoded polyline string.

    Args:
        encoded: Encoded polyline string.

    Returns:
        List of (lat, lon) tuples.
    """
    if not encoded:
        return []

    points = []
    index = 0
    lat = 0
    lng = 0

    while index < len(encoded):
        # Latitude
        shift = 0
        result = 0
        while True:
            b = ord(encoded[index]) - 63
            index += 1
            result |= (b & 0x1f) << shift
            shift += 5
            if b < 0x20:
                break
        dlat = ~(result >> 1) if (result & 1) else (result >> 1)
        lat += dlat

        # Longitude
        shift = 0
        result = 0
        while True:
            b = ord(encoded[index]) - 63
            index += 1
            result |= (b & 0x1f) << shift
            shift += 5
            if b < 0x20:
                break
        dlng = ~(result >> 1) if (result & 1) else (result >> 1)
        lng += dlng

        points.append((lat / 1e5, lng / 1e5))

    return points


# ═══════════════════════════════════════
#  TRANSIT PROVIDER 2: Google Directions
# ═══════════════════════════════════════

def find_route_transit_google(origin, dest):
    """Find transit route using Google Directions API.

    Requires GOOGLE_MAPS_KEY environment variable.

    Args:
        origin: Dict with 'lat' and 'lon'.
        dest: Dict with 'lat' and 'lon'.

    Returns:
        Dict with route info, or None.
    """
    url = 'https://maps.googleapis.com/maps/api/directions/json'
    params = {
        'origin': '{},{}'.format(origin['lat'], origin['lon']),
        'destination': '{},{}'.format(dest['lat'], dest['lon']),
        'mode': 'transit',
        'departure_time': str(int(time.time())),
        'key': GOOGLE_API_KEY,
        'language': 'en',
        'alternatives': 'true',
    }

    data = safe_get(url, params=params)
    if not data or data.get('status') != 'OK':
        return None

    routes = data.get('routes', [])
    if not routes:
        return None

    best = routes[0]
    leg = best['legs'][0]

    all_points = []
    steps = []
    for step in leg['steps']:
        start = step['start_location']
        end = step['end_location']
        all_points.append([start['lng'], start['lat']])
        all_points.append([end['lng'], end['lat']])

        travel_mode = step.get('travel_mode', 'WALKING')
        transit = step.get('transit_details', {})

        if travel_mode == 'TRANSIT':
            line = transit.get('line', {})
            vehicle = line.get('vehicle', {})
            line_name = line.get('short_name') or \
                line.get('name', '?')
            vehicle_type = vehicle.get('type', 'bus')
            departure = transit.get('departure_stop', {}) \
                .get('name', '')
            arrival = transit.get('arrival_stop', {}) \
                .get('name', '')
            num_stops = transit.get('num_stops', 0)

            instruction = 'Take {} {} ({} stops: {} -> {})'.format(
                vehicle_type, line_name, num_stops,
                departure, arrival)
        else:
            raw = step.get('html_instructions', 'Walk')
            instruction = raw.replace('<b>', '').replace(
                '</b>', '').replace('/', ' ')

        steps.append({
            'instruction': instruction,
            'type': 'transit' if travel_mode == 'TRANSIT' else 'walk',
            'modifier': '',
            'distance': step['distance']['value'],
            'duration': step['duration']['value'],
            'mode': 'transit' if travel_mode == 'TRANSIT' else 'walk',
        })

    geometry = {
        'type': 'LineString',
        'coordinates': all_points,
    }

    result = {
        'distance': leg['distance']['value'],
        'duration': leg['duration']['value'],
        'geometry': geometry,
        'steps': steps,
        'mode': 'transit',
        'source': 'google',
    }

    if len(routes) > 1:
        comparison = []
        for route in routes:
            r_leg = route['legs'][0]
            comparison.append({
                'distance': r_leg['distance']['value'],
                'duration': r_leg['duration']['value'],
                'selected': route is best,
            })
        comparison.sort(key=lambda r: r['duration'])
        result['route_comparison'] = comparison
        result['alternatives_found'] = len(routes)

    return result


# ═══════════════════════════════════════
#  TRANSIT PROVIDER 3: Smart Estimation
# ═══════════════════════════════════════

def find_route_transit_estimate(origin, dest):
    """Estimate transit route using walking route + heuristics.

    Works anywhere in the world without API keys.
    Uses realistic transit speed profiles based on global averages.

    Route planning logic:
    - < 1.5km: Walking is faster, show bus as option
    - 1.5-5km: Single bus route
    - 5-15km: Bus + possible transfer
    - > 15km: Bus + metro/rail combination

    Args:
        origin: Dict with 'lat' and 'lon'.
        dest: Dict with 'lat' and 'lon'.

    Returns:
        Dict with estimated route info.
    """
    # Get walking route as base for geometry
    walk_route = find_route(origin, dest, mode='walk')
    if not walk_route:
        return None

    walk_dist = walk_route['distance']
    walk_duration = walk_route['duration']

    # Straight-line distance for heuristic
    straight_dist = haversine(
        origin['lat'], origin['lon'],
        dest['lat'], dest['lon'])

    # Road factor: real routes are typically 1.2-1.5x straight-line
    road_factor = walk_dist / straight_dist if straight_dist > 0 \
        else 1.3
    road_factor = min(road_factor, 2.0)  # Cap at 2x

    # Choose transit strategy based on distance
    if straight_dist < 1500:
        return _estimate_short(walk_route, walk_dist, walk_duration,
                               straight_dist, road_factor)
    elif straight_dist < 5000:
        return _estimate_medium(walk_route, walk_dist, walk_duration,
                                straight_dist, road_factor)
    elif straight_dist < 15000:
        return _estimate_long(walk_route, walk_dist, walk_duration,
                              straight_dist, road_factor)
    else:
        return _estimate_very_long(walk_route, walk_dist,
                                   walk_duration, straight_dist,
                                   road_factor)


def _estimate_short(walk_route, walk_dist, walk_dur,
                    straight_dist, road_factor):
    """Estimate for short trips (< 1.5km)."""
    bus = TRANSIT_PROFILES['bus']
    walk = TRANSIT_PROFILES['walk']

    walk_to_stop = 120       # 2 min walk to stop
    wait_time = bus['wait_avg']
    ride_dist = walk_dist * 1.2
    ride_time = ride_dist / bus['speed']
    walk_from_stop = 120

    transit_total = walk_to_stop + wait_time + ride_time + walk_from_stop
    transit_dist = walk_dist + 400  # extra for bus route

    # If walking is much faster, still show transit as option
    steps = [
        _step('Walk to nearest bus stop', 'depart', 200,
              walk_to_stop, 'walk'),
        _step('Wait for bus (~{}min)'.format(
            int(wait_time / 60)), 'wait', 0, wait_time, 'transit'),
        _step('Take bus (~{} stops)'.format(
            max(2, int(ride_dist / 400))), 'ride',
              int(ride_dist), int(ride_time), 'transit'),
        _step('Walk to destination', 'arrive', 200,
              walk_from_stop, 'walk'),
    ]

    return _build_transit_result(
        walk_route, int(transit_dist), int(transit_total),
        steps, 0, 'estimate-bus')


def _estimate_medium(walk_route, walk_dist, walk_dur,
                     straight_dist, road_factor):
    """Estimate for medium trips (1.5-5km)."""
    bus = TRANSIT_PROFILES['bus']
    walk = TRANSIT_PROFILES['walk']

    walk_to_stop = 180       # 3 min walk to stop
    wait_time = int(bus['wait_avg'] * 0.8)
    ride_dist = straight_dist * road_factor * 1.25
    ride_time = ride_dist / bus['speed']
    walk_from_stop = 180

    n_stops = max(3, int(ride_dist / bus['stop_spacing']))
    n_transfers = 0

    transit_total = walk_to_stop + wait_time + ride_time + \
        walk_from_stop
    transit_dist = ride_dist

    steps = [
        _step('Walk to bus stop', 'depart', 300,
              walk_to_stop, 'walk'),
        _step('Wait for bus (~{}min)'.format(
            int(wait_time / 60)), 'wait', 0, wait_time, 'transit'),
        _step('Take bus (~{} stops, ~{}km)'.format(
            n_stops, int(ride_dist / 1000)), 'ride',
              int(ride_dist), int(ride_time), 'transit'),
        _step('Walk to destination', 'arrive', 300,
              walk_from_stop, 'walk'),
    ]

    return _build_transit_result(
        walk_route, int(transit_dist), int(transit_total),
        steps, n_transfers, 'estimate-bus')


def _estimate_long(walk_route, walk_dist, walk_dur,
                   straight_dist, road_factor):
    """Estimate for long trips (5-15km)."""
    bus = TRANSIT_PROFILES['bus']
    metro = TRANSIT_PROFILES['metro']

    # First/last mile by bus
    first_mile = min(straight_dist * 0.15, 1500)
    last_mile = min(straight_dist * 0.15, 1500)

    # Core by metro
    core_dist = straight_dist - first_mile - last_mile
    if core_dist < 2000:
        core_dist = straight_dist * 0.7
        first_mile = straight_dist * 0.15
        last_mile = straight_dist * 0.15

    core_dist_road = core_dist * road_factor
    first_mile_road = first_mile * road_factor * 0.8
    last_mile_road = last_mile * road_factor * 0.8

    # Timing
    walk_to_bus = 240        # 4 min walk to bus stop
    bus_wait = int(bus['wait_avg'] * 0.7)
    bus_ride_time = first_mile_road / bus['speed']
    transfer_time = TRANSIT_PROFILES['transfer']['time']
    metro_wait = metro['wait_avg']
    metro_ride_time = core_dist_road / metro['speed']
    walk_from_stop = 240

    total_time = walk_to_bus + bus_wait + bus_ride_time + \
        transfer_time + metro_wait + metro_ride_time + walk_from_stop
    total_dist = first_mile_road + core_dist_road + last_mile_road

    n_stops_bus = max(2, int(first_mile_road / bus['stop_spacing']))
    n_stops_metro = max(2, int(core_dist_road / metro['stop_spacing']))

    steps = [
        _step('Walk to bus stop', 'depart', 400,
              walk_to_bus, 'walk'),
        _step('Wait for bus (~{}min)'.format(
            int(bus_wait / 60)), 'wait', 0, bus_wait, 'transit'),
        _step('Take bus (~{} stops)'.format(n_stops_bus), 'ride',
              int(first_mile_road), int(bus_ride_time), 'transit'),
        _step('Walk to metro station (~{}m)'.format(
            int(last_mile * 0.5)), 'transfer',
              int(last_mile * 0.5), transfer_time, 'walk'),
        _step('Wait for metro (~{}min)'.format(
            int(metro_wait / 60)), 'wait', 0, metro_wait, 'transit'),
        _step('Take metro (~{} stops, ~{}km)'.format(
            n_stops_metro, int(core_dist_road / 1000)), 'ride',
              int(core_dist_road), int(metro_ride_time), 'transit'),
        _step('Walk to destination', 'arrive', 400,
              walk_from_stop, 'walk'),
    ]

    return _build_transit_result(
        walk_route, int(total_dist), int(total_time),
        steps, 1, 'estimate-bus+metro')


def _estimate_very_long(walk_route, walk_dist, walk_dur,
                        straight_dist, road_factor):
    """Estimate for very long trips (> 15km)."""
    bus = TRANSIT_PROFILES['bus']
    metro = TRANSIT_PROFILES['metro']
    train = TRANSIT_PROFILES['train']

    # Multi-modal: bus + train/metro
    first_mile = min(straight_dist * 0.1, 2000)
    last_mile = min(straight_dist * 0.1, 2000)

    # 40% metro, 50% train for very long trips
    core_dist = straight_dist - first_mile - last_mile
    metro_part = core_dist * 0.4
    train_part = core_dist * 0.6

    # Apply road factor
    first_road = first_mile * road_factor * 0.8
    metro_road = metro_part * road_factor
    train_road = train_part * road_factor
    last_road = last_mile * road_factor * 0.8

    # Timing
    walk_to = 300
    bus_wait = int(bus['wait_avg'] * 0.7)
    bus_time = first_road / bus['speed']
    t1 = TRANSIT_PROFILES['transfer']['time']
    metro_wait = metro['wait_avg']
    metro_time = metro_road / metro['speed']
    t2 = TRANSIT_PROFILES['transfer']['time']
    train_wait = train['wait_avg']
    train_time = train_road / train['speed']
    walk_from = 300

    total_time = walk_to + bus_wait + bus_time + t1 + \
        metro_wait + metro_time + t2 + train_wait + train_time + \
        walk_from
    total_dist = first_road + metro_road + train_road + last_road

    n_bus = max(2, int(first_road / bus['stop_spacing']))
    n_metro = max(2, int(metro_road / metro['stop_spacing']))
    n_train = max(1, int(train_road / train['stop_spacing']))

    steps = [
        _step('Walk to bus stop', 'depart', 500, walk_to, 'walk'),
        _step('Wait for bus (~{}min)'.format(
            int(bus_wait / 60)), 'wait', 0, bus_wait, 'transit'),
        _step('Take bus (~{} stops)'.format(n_bus), 'ride',
              int(first_road), int(bus_time), 'transit'),
        _step('Transfer to metro (~{}min)'.format(
            int(t1 / 60)), 'transfer', 300, t1, 'walk'),
        _step('Wait for metro (~{}min)'.format(
            int(metro_wait / 60)), 'wait', 0, metro_wait, 'transit'),
        _step('Take metro (~{} stops, ~{}km)'.format(
            n_metro, int(metro_road / 1000)), 'ride',
              int(metro_road), int(metro_time), 'transit'),
        _step('Transfer to train (~{}min)'.format(
            int(t2 / 60)), 'transfer', 300, t2, 'walk'),
        _step('Wait for train (~{}min)'.format(
            int(train_wait / 60)), 'wait', 0, train_wait, 'transit'),
        _step('Take train (~{} stops, ~{}km)'.format(
            n_train, int(train_road / 1000)), 'ride',
              int(train_road), int(train_time), 'transit'),
        _step('Walk to destination', 'arrive', 500,
              walk_from, 'walk'),
    ]

    return _build_transit_result(
        walk_route, int(total_dist), int(total_time),
        steps, 2, 'estimate-bus+metro+train')


def _step(instruction, step_type, distance, duration, mode):
    """Helper to build a step dict."""
    return {
        'instruction': instruction,
        'type': step_type,
        'modifier': '',
        'distance': distance,
        'duration': duration,
        'mode': mode,
    }


def _build_transit_result(walk_route, total_dist, total_dur,
                          steps, n_transfers, source):
    """Build a standard transit result dict."""
    return {
        'distance': total_dist,
        'duration': total_dur,
        'geometry': walk_route.get('geometry', {}),
        'steps': steps,
        'mode': 'transit',
        'transit_approximate': True,
        'transfers': n_transfers,
        'source': source,
    }


# ═══════════════════════════════════════
#  ALL MODES
# ═══════════════════════════════════════

def find_all_modes(origin, dest):
    """Find routes for all transport modes."""
    results = {}
    for mode in ['walk', 'car', 'moto', 'transit']:
        label = MODE_LABELS[mode]
        print('  {}...'.format(label), end='', flush=True)
        route = find_route(origin, dest, mode)
        if route:
            print(' {} ({})'.format(
                fmt_distance(route['distance']),
                fmt_duration(route['duration'])))
            results[mode] = route
        else:
            print(' failed')
        time.sleep(0.5)
    return results


# ═══════════════════════════════════════
#  DISPLAY
# ═══════════════════════════════════════

def print_route(route, origin_name, dest_name):
    """Print route details to stdout."""
    mode = route.get('mode', 'car')
    label = MODE_LABELS.get(mode, mode)

    print()
    print('  {} {} -> {}'.format(label, origin_name, dest_name))
    print('  Distance: {}'.format(fmt_distance(route['distance'])))
    print('  Duration: {}'.format(fmt_duration(route['duration'])))

    if route.get('transit_approximate'):
        print('  Note: Transit times are estimated')

    source = route.get('source', '')
    if source == 'otp':
        print('  Provider: OpenTripPlanner')
    elif source == 'google':
        print('  Provider: Google Directions')
    elif source.startswith('estimate'):
        print('  Provider: Smart estimation')

    transfers = route.get('transfers')
    if transfers is not None:
        print('  Transfers: {}'.format(transfers))

    # Alternatives
    alternatives = route.get('alternatives_found', 1)
    comparison = route.get('route_comparison', [])
    if alternatives > 1 and comparison:
        print()
        print('  {} routes compared:'.format(alternatives))
        print('  {:>4} {:>10} {:>12}'.format(
            '#', 'Distance', 'Duration'))
        print('  {:>4} {:>10} {:>12}'.format(
            '-' * 4, '-' * 10, '-' * 12))
        for i, alt in enumerate(comparison, 1):
            tag = '  <-- selected' if alt['selected'] else ''
            print('  {:>4} {:>10} {:>12}{}'.format(
                i,
                fmt_distance(alt['distance']),
                fmt_duration(alt['duration']),
                tag))

    # Directions
    steps = route.get('steps', [])
    if steps:
        print()
        print('  Directions:')
        for i, step in enumerate(steps, 1):
            name = step.get('instruction', '(unnamed)')
            dist = fmt_distance(step.get('distance', 0))
            dur = fmt_duration(step.get('duration', 0))
            step_type = step.get('type', '')

            # Format based on step type
            if step_type == 'wait':
                print('  {:>2}. {}'.format(i, name))
            elif step_type == 'transfer':
                print('  {:>2}. {} ({})'.format(i, name, dur))
            elif step_type == 'transit' or step_type == 'ride':
                print('  {:>2}. {} ({}, {})'.format(
                    i, name, dist, dur))
            elif step_type == 'arrive':
                print('  {:>2}. {} ({})'.format(i, name, dist))
            else:
                action = format_maneuver(
                    step.get('type', ''),
                    step.get('modifier', ''))
                if name and name != '(unnamed road)':
                    text = '{} on {}'.format(action, name)
                else:
                    text = action
                print('  {:>2}. {} ({})'.format(i, text, dist))

    print()


def print_comparison(results, origin_name, dest_name):
    """Print a comparison table of all modes."""
    print()
    print('  {} -> {}'.format(origin_name, dest_name))
    print()

    if not results:
        print('  No routes found.')
        return

    fastest_mode = min(results, key=lambda m: results[m]['duration'])
    shortest_mode = min(results, key=lambda m: results[m]['distance'])

    print('  {:<12} {:>10} {:>12} {}'.format(
        'Mode', 'Distance', 'Duration', ''))
    print('  {:<12} {:>10} {:>12} {}'.format(
        '-' * 12, '-' * 10, '-' * 12, ''))

    for mode in ['walk', 'car', 'moto', 'transit']:
        if mode not in results:
            continue
        route = results[mode]
        label = MODE_LABELS.get(mode, mode)
        dist = fmt_distance(route['distance'])
        dur = fmt_duration(route['duration'])

        tags = []
        if mode == fastest_mode:
            tags.append('fastest')
        if mode == shortest_mode:
            tags.append('shortest')
        tag_str = '  <-- ' + ', '.join(tags) if tags else ''

        print('  {:<12} {:>10} {:>12}{}'.format(
            label, dist, dur, tag_str))

    print()
    fastest = results[fastest_mode]
    print('  Fastest:   {} ({})'.format(
        MODE_LABELS[fastest_mode],
        fmt_duration(fastest['duration'])))

    if shortest_mode != fastest_mode:
        shortest = results[shortest_mode]
        print('  Shortest:  {} ({})'.format(
            MODE_LABELS[shortest_mode],
            fmt_distance(shortest['distance'])))
    print()


def format_maneuver(maneuver_type, modifier):
    """Convert OSRM maneuver to human-readable instruction."""
    maneuvers = {
        'depart': 'Head',
        'arrive': 'Arrive at destination',
        'turn': 'Turn',
        'new name': 'Continue on',
        'merge': 'Merge onto',
        'on ramp': 'Take the ramp onto',
        'off ramp': 'Take the exit onto',
        'fork': 'Keep',
        'end of road': 'At the end of the road, turn',
        'continue': 'Continue on',
        'roundabout': 'At the roundabout, take the exit onto',
        'rotary': 'At the rotary, take the exit onto',
        'roundabout turn': 'At the roundabout, turn onto',
        'notification': 'Note',
    }
    modifiers = {
        'uturn': 'U-turn',
        'sharp right': 'sharp right',
        'right': 'right',
        'slight right': 'slight right',
        'straight': 'straight',
        'slight left': 'slight left',
        'left': 'left',
        'sharp left': 'sharp left',
    }
    base = maneuvers.get(maneuver_type, 'Continue on')
    mod = modifiers.get(modifier, '')

    if maneuver_type == 'arrive':
        return base
    if maneuver_type == 'depart':
        return '{} {}'.format(base, mod) if mod else base
    if maneuver_type in ('roundabout', 'rotary', 'roundabout turn'):
        return base
    if mod:
        return '{} {}'.format(base, mod)
    return base


# ═══════════════════════════════════════
#  MAP GENERATION
# ═══════════════════════════════════════

def generate_map(route, origin, dest, output_path=None):
    """Generate an interactive HTML map with the route."""
    try:
        import folium
    except ImportError:
        print('  X pip install folium')
        return None

    geometry = route.get('geometry', {})
    coords = geometry.get('coordinates', [])
    if not coords:
        print('  X No geometry data')
        return None

    route_points = [[c[1], c[0]] for c in coords]
    mid = len(route_points) // 2
    center = route_points[mid] if route_points else [
        origin['lat'], origin['lon']]

    m = folium.Map(location=center, zoom_start=13)

    mode = route.get('mode', 'car')
    colors = {
        'walk': '#2ecc71',
        'car': '#3498db',
        'moto': '#e74c3c',
        'transit': '#9b59b6',
    }
    color = colors.get(mode, '#3498db')

    folium.PolyLine(route_points, weight=5, color=color,
                    opacity=0.8).add_to(m)

    folium.Marker(
        location=[origin['lat'], origin['lon']],
        popup=folium.Popup(
            '<b>Start</b><br>{}'.format(
                origin['display_name'][:80]), max_width=300),
        icon=folium.Icon(color='green', icon='play'),
    ).add_to(m)

    folium.Marker(
        location=[dest['lat'], dest['lon']],
        popup=folium.Popup(
            '<b>End</b><br>{}'.format(
                dest['display_name'][:80]), max_width=300),
        icon=folium.Icon(color='red', icon='stop'),
    ).add_to(m)

    mode_label = MODE_LABELS.get(mode, mode)
    info_html = '<b>{}</b><br>{} — {}'.format(
        mode_label,
        fmt_distance(route['distance']),
        fmt_duration(route['duration']))
    folium.Marker(
        location=route_points[mid],
        popup=folium.Popup(info_html, max_width=200),
        icon=folium.Icon(color='blue', icon='info-sign'),
    ).add_to(m)

    if not output_path:
        safe_origin = ''.join(
            c if c.isalnum() else '_'
            for c in origin['display_name'][:20])
        safe_dest = ''.join(
            c if c.isalnum() else '_'
            for c in dest['display_name'][:20])
        filename = 'route_{}_{}_{}.html'.format(
            safe_origin, safe_dest, mode)
        output_path = os.path.join(ROUTES_DIR, filename)

    m.save(output_path)
    return output_path


def generate_comparison_map(results, origin, dest):
    """Generate a map with all modes overlaid."""
    try:
        import folium
    except ImportError:
        print('  X pip install folium')
        return None

    m = folium.Map(location=[origin['lat'], origin['lon']],
                   zoom_start=13)

    colors = {
        'walk': '#2ecc71',
        'car': '#3498db',
        'moto': '#e74c3c',
        'transit': '#9b59b6',
    }

    for mode, route in results.items():
        geometry = route.get('geometry', {})
        coords = geometry.get('coordinates', [])
        if not coords:
            continue

        route_points = [[c[1], c[0]] for c in coords]
        label = MODE_LABELS.get(mode, mode)
        color = colors.get(mode, '#333')

        folium.PolyLine(
            route_points, weight=4, color=color, opacity=0.7,
            popup='{}: {} — {}'.format(
                label,
                fmt_distance(route['distance']),
                fmt_duration(route['duration'])),
        ).add_to(m)

    folium.Marker(
        location=[origin['lat'], origin['lon']],
        popup='Start: {}'.format(origin['display_name'][:60]),
        icon=folium.Icon(color='green', icon='play'),
    ).add_to(m)

    folium.Marker(
        location=[dest['lat'], dest['lon']],
        popup='End: {}'.format(dest['display_name'][:60]),
        icon=folium.Icon(color='red', icon='stop'),
    ).add_to(m)

    legend_items = []
    for mode in ['walk', 'car', 'moto', 'transit']:
        if mode in results:
            r = results[mode]
            legend_items.append(
                '<span style="color:{}">'
                '&#9644;</span> {}: {} — {}'.format(
                    colors[mode],
                    MODE_LABELS[mode],
                    fmt_distance(r['distance']),
                    fmt_duration(r['duration'])))

    legend_html = (
        '<div style="position:fixed;bottom:30px;left:30px;'
        'background:white;padding:10px;border:2px solid grey;'
        'border-radius:5px;font-size:13px;z-index:9999;">'
        '<b>Routes</b><br>' + '<br>'.join(legend_items) +
        '</div>')
    m.get_root().html.add_child(folium.Element(legend_html))

    safe_origin = ''.join(
        c if c.isalnum() else '_'
        for c in origin['display_name'][:20])
    safe_dest = ''.join(
        c if c.isalnum() else '_'
        for c in dest['display_name'][:20])
    filename = 'compare_{}_{}.html'.format(safe_origin, safe_dest)
    output_path = os.path.join(ROUTES_DIR, filename)

    m.save(output_path)
    return output_path


# ═══════════════════════════════════════
#  SAVE / LOAD
# ═══════════════════════════════════════

def save_route(route, origin, dest):
    """Save a route to a JSON file."""
    data = {
        'origin': origin,
        'destination': dest,
        'mode': route.get('mode'),
        'distance': route.get('distance'),
        'duration': route.get('duration'),
        'source': route.get('source', 'osrm'),
        'transfers': route.get('transfers'),
        'steps_count': len(route.get('steps', [])),
        'saved_at': time.strftime('%Y-%m-%d %H:%M:%S'),
    }

    mode = route.get('mode', 'car')
    safe_origin = ''.join(
        c if c.isalnum() else '_'
        for c in origin['display_name'][:30])
    safe_dest = ''.join(
        c if c.isalnum() else '_'
        for c in dest['display_name'][:30])
    filename = '{}_{}_{}.json'.format(mode, safe_origin, safe_dest)
    output_path = os.path.join(ROUTES_DIR, filename)

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    return output_path


def list_saved_routes():
    """List all saved route files."""
    if not os.path.isdir(ROUTES_DIR):
        return []
    result = []
    for name in sorted(os.listdir(ROUTES_DIR)):
        path = os.path.join(ROUTES_DIR, name)
        if os.path.isfile(path):
            result.append((name, path, os.path.getsize(path)))
    return result
