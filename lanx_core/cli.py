"""CLI argument parsing and server startup."""

import argparse
import hmac
import os
import socket
import sys
import threading
import webbrowser

from . import autostart
from .config import (
    DEFAULT_DISCOVERY_PORT,
    DEFAULT_HTTP_PORT,
    DEFAULT_PORTAL_PORT,
    DISCOVERY_MULTICAST,
    VERSION,
)
from .crypto import auth_hash
from .net import discovery_receiver, discovery_sender, gossip_loop, janitor
from .portal import start_portal_server
from .server import LanXHandler, LanXServer
from .state import AppState


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="lanx", description="Connected LAN file sharing.")
    parser.add_argument("--name", default=None, help="Display name (default: hostname)")
    parser.add_argument("--port", type=int, default=DEFAULT_HTTP_PORT,
                        help="Web port (default 8321, auto-increments if busy)")
    parser.add_argument("--portal-port", type=int, default=DEFAULT_PORTAL_PORT,
                        help="Dedicated OS download portal port (default 4444)")
    parser.add_argument("--no-portal", action="store_true",
                        help="Disable the public LAN OS download portal")
    parser.add_argument("--discovery-port", type=int, default=DEFAULT_DISCOVERY_PORT,
                        help="UDP discovery port (default 45231)")
    parser.add_argument("--downloads", default=None,
                        help="Folder for the library and downloads (default: ./received or ~/LanX)")
    parser.add_argument("--passcode", default=None, help="Shared network passcode")
    parser.add_argument("--no-browser", action="store_true", help="Don't open a browser tab")
    parser.add_argument("--autostart", choices=("on", "off"), default=None,
                        help="Enable or disable starting LanX automatically at login")
    parser.add_argument("--verbose", action="store_true", help="Log HTTP requests")
    return parser.parse_args(argv)


def _default_data_dir():
    cwd_received = os.path.join(os.getcwd(), "received")
    if os.path.isdir(cwd_received):
        return cwd_received
    # Check if running straight from a repo checkout vs global install.
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.isfile(os.path.join(repo_root, "lanx.py")) and os.path.abspath(os.getcwd()) == repo_root:
        return cwd_received
    return os.path.expanduser("~/LanX")


def main(argv=None):
    args = parse_args(argv)
    data_dir = os.path.abspath(os.path.expanduser(args.downloads)) if args.downloads else _default_data_dir()
    os.makedirs(data_dir, exist_ok=True)
    state = AppState(
        data_dir=data_dir,
        name=args.name,
        passcode=args.passcode,
        downloads_dir=os.path.abspath(os.path.expanduser(args.downloads)) if args.downloads else None,
        network_mode="lan",
        public_host="",
        wan_profile="private_p2p",
    )
    state.discovery_port = args.discovery_port
    state.no_portal = args.no_portal

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        sock.bind(("0.0.0.0", args.discovery_port))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                        socket.inet_aton(DISCOVERY_MULTICAST) + socket.inet_aton("0.0.0.0"))
    except OSError as exc:
        print("Could not open discovery socket: %s" % exc, file=sys.stderr)
        sock.close()
        return 1

    server = None
    for port in range(args.port, args.port + 30):
        if not args.no_portal and port == args.portal_port:
            continue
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

    portal_server = None
    portal_fallback = False
    if not args.no_portal:
        portal_server, portal_port, portal_fallback = start_portal_server(
            state.ip, state.name, state.port, args.portal_port, verbose=args.verbose
        )
        state.portal_port = portal_port

    if args.autostart is not None:
        try:
            autostart.set_enabled(args.autostart == "on", state)
        except OSError as exc:
            print("Could not update autostart: %s" % exc, file=sys.stderr)

    url = "http://127.0.0.1:%d" % state.port
    lan_url = "http://%s:%d/" % (state.ip, state.port)
    has_pass = not hmac.compare_digest(state.auth, auth_hash(""))
    print("\n  " + "=" * 58)
    print("  LanX v%s is running" % VERSION)
    print("  Local UI:          " + url)
    print("  Network URL:       " + lan_url)
    if state.portal_port:
        note = "  (port %d taken, using fallback)" % args.portal_port if portal_fallback else "  (fixed LAN download port)"
        print("  OS Download Portal: http://%s:%d%s" % (state.ip, state.portal_port, note))
    print("  Device: %s   IP: %s   Passcode: %s" %
          (state.name, state.ip, "set" if has_pass else "(none)"))
    print("  Library folder:    %s" % state.library_dir)
    print("  Downloads folder:  %s" % state.downloads_dir)
    print("  Auto-start:        %s" % ("enabled" if autostart.is_enabled() else "disabled"))
    print("  Press Ctrl+C to stop")
    print("  " + "=" * 58 + "\n")

    threads = [
        threading.Thread(target=discovery_sender, args=(state,), daemon=True),
        threading.Thread(target=discovery_receiver, args=(state, sock), daemon=True),
        threading.Thread(target=gossip_loop, args=(state,), daemon=True),
        threading.Thread(target=janitor, args=(state,), daemon=True),
    ]
    if portal_server:
        threads.append(threading.Thread(
            target=portal_server.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True
        ))
    for thread in threads:
        thread.start()

    if not args.no_browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\nStopping LanX...")
    finally:
        if portal_server:
            portal_server.shutdown()
            portal_server.server_close()
        server.shutdown()
        server.server_close()
        sock.close()
        state.save()
    return 0
