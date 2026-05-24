# LocalFinder

Find the best route between two points — walking, driving, motorcycle, or public transit. Works anywhere in the world.

---

## Features

- **Multi-modal routing** — walking, driving, motorcycle, public transit
- **3 transit providers** — OpenTripPlanner, Google Directions, smart estimation
- **Global coverage** — works in any city without setup
- **Side-by-side comparison** — compare all modes at once
- **Alternative routes** — selects best from multiple options (time vs distance)
- **Interactive maps** — HTML maps with folium/OpenStreetMap
- **Turn-by-turn directions** — step-by-step route instructions
- **Route history** — save and list searched routes
- **Free default** — no API keys required for walk/car/moto/transit estimation
- **Global CLI** — `lf` command works from any directory

---

## Quick Start

### Prerequisites

```bash
pip install requests folium
```

---

## Install

```bash
git clone https://github.com/yourname/localfinder.git
cd localfinder
pip install -e .
```

---

## Verify

```bash
lf v
```

Example output:

```text
LocalFinder V1.0.0
Walk, Car, Motorcycle, Transit

Data dir: /home/user/.lf

[OK] requests
[OK] folium
[OK] Nominatim (geocoding)
[OK] OSRM (routing)

Transit providers:
[--] OpenTripPlanner (set LF_OTP_URL)
[--] Google Directions (set GOOGLE_MAPS_KEY)
[OK] Smart estimation (always available)

All clear!
```

---

## Usage

### Find a route

```bash
lf find "Avenida Paulista, São Paulo" "Rua Augusta, São Paulo" --mode car
```

Example output:

```text
Geocoding origin... ok
Geocoding destination... ok

Driving São Paulo -> São Paulo
Distance: 1.8km
Duration: 6min

3 routes compared:
   #   Distance      Duration
   --- ----------    ------------
   1      1.5km          5min  <-- selected
   2      1.8km          6min
   3      2.1km          7min

Directions:
 1. Head southeast on Rua Augusta (350m)
 2. Turn right on Rua da Consolação (420m)
 ...
```

---

### Find transit route

```bash
lf find "Copacabana, Rio" "Cristo Redentor, Rio" --mode transit
```

Example output:

```text
Geocoding origin... ok
Geocoding destination... ok

Finding route (public transit)... [estimate] ok

Public Transit Copacabana -> Cristo Redentor
Distance: 8.2km
Duration: 42min
Note: Transit times are estimated
Provider: Smart estimation
Transfers: 1

Directions:
 1. Walk to bus stop (400m, 4min)
 2. Wait for bus (~7min)
 3. Take bus (~6 stops, 4km) (4.0km, 13min)
 4. Walk to metro station (~750m) (750m, 5min)
 5. Wait for metro (~4min)
 6. Take metro (~2 stops, 3km) (3.0km, 5min)
 7. Walk to destination (400m, 4min)
```

---

### Compare all modes

```bash
lf compare "Times Square" "Central Park"
```

Example output:

```text
Times Square, Manhattan -> Central Park, Manhattan

Walking...    2.3km (28min)
Driving...    3.8km (12min)
Motorcycle... 3.8km (10min)
Transit...    2.8km (17min)

Mode         Distance      Duration
----------   ----------    ------------
Walking         2.3km         28min
Driving         3.8km         12min
Motorcycle      3.8km         10min  <-- fastest
Transit         2.8km         17min

Fastest:   Motorcycle (10min)
Shortest:  Walking (2.3km)
```

---

### Generate a map

```bash
lf map "London" "Manchester" --mode transit --open
```

Opens an interactive HTML map in your browser with the route drawn on OpenStreetMap.

---

## International Routes

```bash
# Tokyo
lf find "Tokyo Station" "Shibuya Crossing" --mode transit

# Paris
lf compare "Eiffel Tower" "Louvre Museum"

# New York
lf map "Times Square" "Brooklyn Bridge" --mode walk --open

# São Paulo
lf find "Aeroporto GRU" "Av Paulista" --mode car
```

---

## Commands

| Command | Description |
|---------|-------------|
| `lf find <origin> <dest> [--mode MODE]` | Find best route |
| `lf compare <origin> <dest>` | Compare all modes |
| `lf map <origin> <dest> [--mode MODE] [--open]` | Generate HTML map |
| `lf ls` | List saved routes |
| `lf v` | Version + dependency check |
| `lf help` | Show help |

---

## Modes

| Mode | OSRM Profile | Description |
|------|--------------|-------------|
| `walk` | `foot` | Walking routes |
| `car` | `driving` | Car routes |
| `moto` | `driving` | Motorcycle routes |
| `transit` | — | Public transit |

---

## Transit Providers

LocalFinder tries transit providers in order. First success wins.

| # | Provider | Setup | Precision | Coverage |
|---|----------|-------|-----------|----------|
| 1 | OpenTripPlanner | Run OTP server + load GTFS | Exact | City/region |
| 2 | Google Directions | API key | Exact | Global |
| 3 | Smart Estimation | None | Approximate | Global |

---

## OpenTripPlanner (Exact, Free, Local)

Best for cities with GTFS feeds available.

```bash
# Download GTFS feed for your city

# Run OTP with Docker
docker run -p 8080:8080 \
  -v /path/to/gtfs:/var/opentripplanner \
  opentripplanner/opentripplanner:latest \
  --build --serve

# Windows
set LF_OTP_URL=http://localhost:8080/otp/routers/default

# Linux/macOS
export LF_OTP_URL=http://localhost:8080/otp/routers/default

# Use transit mode
lf find "Central Station" "Airport" --mode transit
```

---

## Google Directions (Exact, Global, Paid)

```bash
# Windows
set GOOGLE_MAPS_KEY=your_api_key

# Linux/macOS
export GOOGLE_MAPS_KEY=your_api_key

lf find "Tokyo Station" "Shinjuku" --mode transit
```

---

## Smart Estimation (Approximate, Free)

Always available with no setup required.

### Transit profiles

| Mode | Speed | Avg Wait | Stop Spacing |
|------|-------|----------|--------------|
| Bus | ~18 km/h | 8 min | 400m |
| Metro | ~34 km/h | 4 min | 1.2km |
| Tram | ~23 km/h | 6 min | 500m |
| Train | ~50 km/h | 10 min | 3km |

### Strategy by distance

| Distance | Strategy |
|----------|----------|
| `< 1.5 km` | Bus option |
| `1.5–5 km` | Single bus |
| `5–15 km` | Bus + metro |
| `> 15 km` | Bus + metro + train |

---

## How It Works

### Geocoding

```text
"Av Paulista, São Paulo"
    ↓ Nominatim (OpenStreetMap)
-46.6547, -23.5614
```

---

### Routing (walk/car/moto)

```text
Coordinates → OSRM → Route
    ↓ multiple alternatives
    ↓ compares duration vs distance
    ↓ selects best route
```

---

### Routing (transit)

```text
Coordinates
    ↓ Try OpenTripPlanner
    ↓ Try Google Directions
    ↓ Smart estimation fallback
        ↓ walking geometry base
        ↓ transit profiles
        ↓ estimated transfers
```

---

### Map Generation

```text
Route geometry
    ↓ folium
    ↓ Interactive HTML
        • OpenStreetMap tiles
        • Route polyline
        • Start/end markers
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LF_HOME` | `~/.lf` | Data directory |
| `LF_OTP_URL` | none | OpenTripPlanner URL |
| `GOOGLE_MAPS_KEY` | none | Google Directions API key |

---

## Project Structure

```text
~/.lf/
└── routes/
    ├── route_*.json
    ├── route_*.html
    └── compare_*.html
```

---

## Dependencies

| Package | Purpose |
|---------|---------|
| `requests` | API requests |
| `folium` | Interactive map generation |

### Optional

| Tool | Purpose |
|------|---------|
| OpenTripPlanner | Local GTFS routing |
| Google Directions API | Global transit routing |

---

## Limitations

- Smart estimation does not use real schedules or real-time delays
- OSRM demo server is rate-limited
- Nominatim allows ~1 request/second
- OpenTripPlanner requires GTFS feeds and local hosting

---

## License

MIT License — see `LICENSE`.