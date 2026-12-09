"""CLI argument parsing and server startup."""

import argparse
import hmac
import os
import socket
import sys
import threading
import webbrowser

from .config import DEFAULT_DISCOVERY_PORT, DEFAULT_HTTP_PORT, DISCOVERY_MULTICAST, VERSION
from .crypto import auth_hash
from .net import discovery_receiver, discovery_sender, gossip_loop, janitor
from .server import LanXHandler, LanXServer
from .state import AppState


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="lanx", description="Connected LAN file sharing.")
    parser.add_argument("--name", default=None, help="Display name (default: hostname)")
    parser.add_argument("--port", type=int, default=DEFAULT_HTTP_PORT,
                        help="Web port (default 8321, auto-increments if busy)")
    parser.add_argument("--discovery-port", type=int, default=DEFAULT_DISCOVERY_PORT,
                        help="UDP discovery port (default 45231)")
    parser.add_argument("--downloads", default=None,
                        help="Folder for the library and downloads (default: ./received)")
    parser.add_argument("--passcode", default=None, help="Shared network passcode")
    parser.add_argument("--no-browser", action="store_true", help="Don't open a browser tab")
    parser.add_argument("--verbose", action="store_true", help="Log HTTP requests")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    data_dir = os.path.abspath(args.downloads or os.path.join(os.getcwd(), "received"))
    os.makedirs(data_dir, exist_ok=True)
    state = AppState(
        data_dir=data_dir,
        name=args.name,
        passcode=args.passcode,
        downloads_dir=os.path.abspath(args.downloads) if args.downloads else None,
    )
    state.discovery_port = args.discovery_port

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        sock.bind(("0.0.0.0", args.discovery_port))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                        socket.inet_aton(DISCOVERY_MULTICAST) + socket.inet_aton("0.0.0.0"))
    except OSError as exc:
        print("Could not open discovery socket: %s" % exc, file=sys.stderr)
        return 1

    server = None
    for port in range(args.port, args.port + 30):
        try:
            server = LanXServer(("0.0.0.0", port), LanXHandler)
            state.port = port
            break
        except OSError:
            continue
    if server is None:
        print("Could not find a free port near %d" % args.port, file=sys.stderr)
        sock.close()
        return 1

    LanXHandler.state = state
    LanXHandler.verbose = args.verbose
    server.daemon_threads = True

    url = "http://127.0.0.1:%d" % state.port
    unlock_url = "http://%s:%d/?unlock=%s" % (state.ip, state.port, state.admin_secret)
    has_pass = not hmac.compare_digest(state.auth, auth_hash(""))
    print("\n  " + "=" * 58)
    print("  LanX v%s is running" % VERSION)
    print("  Local UI:          " + url)
    print("  Remote admin URL:  " + unlock_url + "  (keep private)")
    print("  Device: %s   LAN IP: %s   Passcode: %s" %
          (state.name, state.ip, "set" if has_pass else "(none)"))
    print("  Library folder:    %s" % state.library_dir)
    print("  Downloads folder:  %s" % state.downloads_dir)
    print("  Press Ctrl+C to stop")
    print("  " + "=" * 58 + "\n")

    for thread in (
        threading.Thread(target=discovery_sender, args=(state,), daemon=True),
        threading.Thread(target=discovery_receiver, args=(state, sock), daemon=True),
        threading.Thread(target=gossip_loop, args=(state,), daemon=True),
        threading.Thread(target=janitor, args=(state,), daemon=True),
    ):
        thread.start()

    if not args.no_browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\nStopping LanX...")
    finally:
        server.shutdown()
        server.server_close()
        sock.close()
        state.save()
    return 0
