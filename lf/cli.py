"""
LocalFinder CLI — global `lf` command interface.

Usage:
    lf <command> [arguments]

Run 'lf help' for full command list.
"""

import os
import sys
import webbrowser

from lf.core import (
    VERSION, DATA_DIR, ROUTES_DIR,
    MODE_LABELS, MODE_PROFILES,
    OTP_URL, GOOGLE_API_KEY,
    ensure_dirs, fmt_distance, fmt_duration,
    geocode_two, find_route, find_all_modes,
    print_route, print_comparison,
    generate_map, generate_comparison_map,
    save_route, list_saved_routes,
)


def main():
    """Main entry point for the lf CLI."""
    ensure_dirs()

    if len(sys.argv) < 2:
        cmd_help([])
        return

    cmd = sys.argv[1].lower()
    args = sys.argv[2:]

    commands = {
        'find': cmd_find,
        'compare': cmd_compare,
        'map': cmd_map,
        'ls': cmd_ls,
        'v': cmd_version,
        'help': cmd_help,
    }

    handler = commands.get(cmd)
    if handler:
        handler(args)
    else:
        print('  Unknown command: {}'.format(cmd))
        print('  Run "lf help" for available commands.\n')


def parse_mode(args):
    """Extract --mode from arguments."""
    mode = 'car'
    remaining = []
    i = 0
    while i < len(args):
        if args[i] == '--mode' and i + 1 < len(args):
            mode = args[i + 1].lower()
            i += 2
        else:
            remaining.append(args[i])
            i += 1
    return mode, remaining


def parse_open_flag(args):
    """Extract --open flag from arguments."""
    should_open = False
    remaining = []
    for arg in args:
        if arg == '--open':
            should_open = True
        else:
            remaining.append(arg)
    return should_open, remaining


# ═══════════════════════════════════════
#  COMMANDS
# ═══════════════════════════════════════

def cmd_find(args):
    """Find the best route between two points."""
    mode, remaining = parse_mode(args)

    if mode not in MODE_PROFILES:
        print('  Unknown mode: {}'.format(mode))
        print('  Use: walk, car, moto, transit\n')
        return

    if len(remaining) < 2:
        print('  Usage: lf find <origin> <dest> '
              '[--mode walk|car|moto|transit]\n')
        return

    print()
    origin, dest = geocode_two(remaining[0], remaining[1])
    if not origin or not dest:
        print('  X Could not find locations.\n')
        return

    print('  From: {}'.format(origin['display_name'][:60]))
    print('  To:   {}'.format(dest['display_name'][:60]))

    label = MODE_LABELS.get(mode, mode)
    print('\n  Finding route ({})...'.format(label.lower()),
          end='', flush=True)
    route = find_route(origin, dest, mode)
    if not route:
        print(' failed')
        print('  X No route found.\n')
        return

    print(' ok')
    print_route(route, origin['display_name'], dest['display_name'])

    saved = save_route(route, origin, dest)
    print('  Saved: {}\n'.format(os.path.basename(saved)))


def cmd_compare(args):
    """Compare all transport modes."""
    args, _ = parse_open_flag(args)

    if len(args) < 2:
        print('  Usage: lf compare <origin> <destination>\n')
        return

    print()
    origin, dest = geocode_two(args[0], args[1])
    if not origin or not dest:
        print('  X Could not find locations.\n')
        return

    print('  From: {}'.format(origin['display_name'][:60]))
    print('  To:   {}'.format(dest['display_name'][:60]))
    print('\n  Finding routes...\n')

    results = find_all_modes(origin, dest)
    print_comparison(
        results, origin['display_name'], dest['display_name'])

    for mode, route in results.items():
        save_route(route, origin, dest)

    print('  Generating map...', end='', flush=True)
    map_path = generate_comparison_map(results, origin, dest)
    if map_path:
        print(' ok')
        print('  Map: {}'.format(map_path))
    else:
        print(' failed')
    print()


def cmd_map(args):
    """Generate an interactive HTML map."""
    should_open, args = parse_open_flag(args)
    mode, remaining = parse_mode(args)

    if mode not in MODE_PROFILES:
        print('  Unknown mode: {}\n'.format(mode))
        return

    if len(remaining) < 2:
        print('  Usage: lf map <origin> <dest> '
              '[--mode MODE] [--open]\n')
        return

    print()
    origin, dest = geocode_two(remaining[0], remaining[1])
    if not origin or not dest:
        print('  X Could not find locations.\n')
        return

    label = MODE_LABELS.get(mode, mode)
    print('  Finding route ({})...'.format(label.lower()),
          end='', flush=True)
    route = find_route(origin, dest, mode)
    if not route:
        print(' failed')
        print('  X No route found.\n')
        return
    print(' ok')

    print('  Generating map...', end='', flush=True)
    map_path = generate_map(route, origin, dest)
    if not map_path:
        print(' failed\n')
        return
    print(' ok')
    print('  Map: {}'.format(map_path))

    if should_open:
        print('  Opening in browser...')
        webbrowser.open('file://' + os.path.abspath(map_path))
    print()


def cmd_ls(args):
    """List saved routes."""
    routes = list_saved_routes()
    if not routes:
        print('\n  No saved routes.\n')
        return

    print('\n  Saved routes ({}):\n'.format(len(routes)))
    print('  {:<4} {:<45} {:>8}'.format('#', 'File', 'Size'))
    print('  {:<4} {:<45} {:>8}'.format(
        '----', '-' * 45, '-' * 8))

    for i, (name, path, size) in enumerate(routes, 1):
        display = name if len(name) <= 43 else name[:40] + '...'
        size_str = '{}B'.format(size) if size < 1024 \
            else '{:.1f}KB'.format(size / 1024)
        print('  {:<4} {:<45} {:>8}'.format(i, display, size_str))

    print('\n  Directory: {}'.format(ROUTES_DIR))
    print()


def cmd_version(args):
    """Show version info and verify dependencies."""
    print()
    print('  LocalFinder V{}'.format(VERSION))
    print('  Walk, Car, Motorcycle, Transit')
    print()
    print('  Data dir: {}'.format(DATA_DIR))
    print()

    ok = True

    deps = [
        ('requests', 'requests'),
        ('folium', 'folium'),
    ]
    for name, module in deps:
        try:
            __import__(module)
            print('  [OK] {}'.format(name))
        except ImportError:
            print('  [X]  pip install {}'.format(name))
            ok = False

    # Nominatim
    try:
        import requests as req
        resp = req.get(
            'https://nominatim.openstreetmap.org/status',
            timeout=5)
        if resp.status_code == 200:
            print('  [OK] Nominatim (geocoding)')
        else:
            print('  [--] Nominatim (status {})'.format(
                resp.status_code))
    except Exception:
        print('  [X]  Nominatim (check internet)')
        ok = False

    # OSRM
    try:
        import requests as req
        resp = req.get(
            'https://router.project-osrm.org/'
            'nearest/v1/driving/0,0',
            timeout=5)
        if resp.status_code in (200, 400):
            print('  [OK] OSRM (routing)')
        else:
            print('  [--] OSRM (status {})'.format(resp.status_code))
    except Exception:
        print('  [X]  OSRM (check internet)')
        ok = False

    # Transit providers
    print()
    print('  Transit providers:')

    if OTP_URL:
        print('  [OK] OpenTripPlanner: {}'.format(OTP_URL))
        try:
            import requests as req
            resp = req.get('{}/plan?fromPlace=0,0'
                           '&toPlace=0.1,0.1'.format(
                               OTP_URL.rstrip('/')),
                           timeout=5)
            print('       Server responding')
        except Exception:
            print('       Server not responding')
    else:
        print('  [--] OpenTripPlanner (set LF_OTP_URL)')

    if GOOGLE_API_KEY:
        print('  [OK] Google Directions (key set)')
    else:
        print('  [--] Google Directions (set GOOGLE_MAPS_KEY)')

    print('  [OK] Smart estimation (always available)')

    print()
    if ok:
        print('  All clear!')
    else:
        print('  Resolve the [X] items above.')
    print()


def cmd_help(args):
    """Show all available commands."""
    print()
    print('  LocalFinder V{} — global commands'.format(VERSION))
    print()
    print('  ROUTE FINDING')
    print('  lf find <origin> <dest> [--mode MODE]  Find best route')
    print('  lf compare <origin> <dest>             Compare all modes')
    print('  lf map <origin> <dest> [--mode MODE] [--open]')
    print('                                         Generate HTML map')
    print()
    print('  MODES: walk, car, moto, transit')
    print('  Default: car')
    print()
    print('  TRANSIT PROVIDERS (tried in order)')
    print('    1. OpenTripPlanner (set LF_OTP_URL)')
    print('    2. Google Directions (set GOOGLE_MAPS_KEY)')
    print('    3. Smart estimation (always works)')
    print()
    print('  INFO')
    print('  lf ls                  List saved routes')
    print('  lf v                   Version + dependency check')
    print('  lf help                This help')
    print()
    print('  EXAMPLES')
    print('  lf find "Paulista" "Consolação" --mode car')
    print('  lf compare "Times Square" "Central Park"')
    print('  lf map "London" "Manchester" --mode transit --open')
    print('  lf find "Shibuya" "Shinjuku" --mode walk')
    print()
    print('  ENVIRONMENT')
    print('  LF_HOME          Data directory (default: ~/.lf)')
    print('  LF_OTP_URL       OpenTripPlanner server URL')
    print('  GOOGLE_MAPS_KEY  Google Directions API key')
    print()
