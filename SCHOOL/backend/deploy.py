"""Serve the fictional School dashboard with Waitress. Live providers are excluded."""

import argparse
import re
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path

from waitress import serve

from . import create_app
from .internal_remarks import default_remarks_directory


PRIVATE_NETWORKS = tuple(IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def valid_hostname(host):
    return len(host) <= 253 and all(
        re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
        for label in host.split(".")
    )


def deployment_app(host, proxy_host=None, directory=None):
    address = IPv4Address(host)
    if not address.is_loopback and not any(
        address in network for network in PRIVATE_NETWORKS
    ):
        raise ValueError("Choose a loopback address or the server's private IPv4 address.")
    if proxy_host:
        if not address.is_loopback or not valid_hostname(proxy_host):
            raise ValueError("Use a loopback listener and a valid intranet DNS name for the HTTPS proxy.")
    trusted = [proxy_host] if proxy_host else [host]
    if address.is_loopback and not proxy_host:
        trusted.append("localhost")
    # Isolate network test notes from both development databases.
    root = Path(directory) if directory else default_remarks_directory() / "intranet-demo"
    app = create_app({
        "DEBUG": False, "TESTING": False, "TRUSTED_HOSTS": trusted,
        "SESSION_COOKIE_SECURE": bool(proxy_host), "REMARKS_DIR": root,
        "MAX_CONTENT_LENGTH": 4 * 1024 * 1024,
    })
    # Cookie scope ignores TCP ports. Keep local development sessions separate.
    app.config["SESSION_COOKIE_NAME"] = "school_intranet"
    return app


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Loopback or assigned private IPv4 address.")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--proxy-host", help="External DNS name preserved by an HTTPS reverse proxy on this host.")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Use a port between 1 and 65535.")
    try:
        app = deployment_app(args.host, args.proxy_host)
    except ValueError as error:
        parser.error(str(error))
    print(f"School Operations - fictional data only - listening on {args.host}:{args.port}", flush=True)
    serve(app, host=args.host, port=args.port, threads=8, expose_tracebacks=False,
          max_request_body_size=4 * 1024 * 1024, clear_untrusted_proxy_headers=True,
          url_scheme="https" if args.proxy_host else "http")


if __name__ == "__main__":
    main()
