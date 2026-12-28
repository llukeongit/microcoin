"""HTTP peer transport for the Microcoin header-only testnet prototype."""
from __future__ import annotations
import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .consensus import HeaderChain, NETWORK_ID, PROTOCOL_VERSION

MAX_REQUEST_BYTES = 2 * 1024 * 1024
PEER_TIMEOUT = 5


def normalize_peer(value: str) -> str:
    parsed = urlparse(value.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("peer must be an http(s) URL with a hostname")
    if parsed.username or parsed.password:
        raise ValueError("peer URLs must not contain credentials")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("peer URL must contain only scheme, host and optional port")
    return value.strip().rstrip("/")


class MicrocoinNode:
    """A testnet peer that exchanges validated headers, not payments."""
    def __init__(self, host="127.0.0.1", port=18444, peers=None):
        self.host = host
        self.port = int(port)
        self.chain = HeaderChain()
        self.peers = set()
        self.lock = threading.RLock()
        self.httpd = None
        for peer in peers or []:
            self.add_peer(peer)

    def add_peer(self, peer: str) -> str:
        normalized = normalize_peer(peer)
        with self.lock:
            self.peers.add(normalized)
        return normalized

    def snapshot(self):
        with self.lock:
            return self.chain.status()

    def export_headers(self):
        with self.lock:
            return self.chain.export()

    def peer_list(self):
        with self.lock:
            return sorted(self.peers)

    def receive_headers(self, headers):
        candidate = HeaderChain.from_headers(headers)
        with self.lock:
            changed = self.chain.adopt_if_heavier(candidate)
            return changed, self.chain.status()

    def _request_json(self, url, payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(url, data=data, headers=headers)
        with urlopen(request, timeout=PEER_TIMEOUT) as response:
            raw = response.read(MAX_REQUEST_BYTES + 1)
        if len(raw) > MAX_REQUEST_BYTES:
            raise ValueError("peer response exceeds size limit")
        return json.loads(raw.decode("utf-8"))

    def sync_once(self):
        changed_any = False
        for peer in self.peer_list():
            try:
                payload = self._request_json(peer + "/v1/headers")
                if payload.get("network") != NETWORK_ID:
                    continue
                changed, _ = self.receive_headers(payload.get("headers"))
                changed_any = changed_any or changed
            except (OSError, URLError, ValueError, KeyError, TypeError):
                continue
        if changed_any:
            self.announce_headers()
        return changed_any

    def announce_headers(self):
        payload = {"network": NETWORK_ID, "protocol": PROTOCOL_VERSION, "headers": self.export_headers()}
        for peer in self.peer_list():
            try:
                self._request_json(peer + "/v1/headers", payload)
            except (OSError, URLError, ValueError, KeyError, TypeError):
                continue

    def handler(self):
        node = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "MicrocoinTestnet/0.1"

            def _send(self, status, payload):
                raw = json.dumps(payload, sort_keys=True).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(raw)

            def _body(self):
                length = int(self.headers.get("Content-Length", "0"))
                if length < 0 or length > MAX_REQUEST_BYTES:
                    raise ValueError("request body too large")
                return json.loads(self.rfile.read(length).decode("utf-8"))

            def do_GET(self):
                path = urlparse(self.path).path
                if path == "/v1/status":
                    self._send(200, node.snapshot())
                elif path == "/v1/peers":
                    self._send(200, {"peers": node.peer_list()})
                elif path == "/v1/headers":
                    self._send(200, {"network": NETWORK_ID, "protocol": PROTOCOL_VERSION,
                                     "headers": node.export_headers()})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                path = urlparse(self.path).path
                try:
                    body = self._body()
                    if path == "/v1/peers":
                        peer = node.add_peer(body["peer"])
                        self._send(200, {"added": peer})
                    elif path == "/v1/headers":
                        if body.get("network") != NETWORK_ID or body.get("protocol") != PROTOCOL_VERSION:
                            raise ValueError("wrong network or protocol")
                        changed, status = node.receive_headers(body.get("headers"))
                        self._send(200, {"accepted": True, "chain_changed": changed, "status": status})
                    else:
                        self._send(404, {"error": "not found"})
                except (ValueError, KeyError, TypeError) as exc:
                    self._send(400, {"error": str(exc)})

            def log_message(self, fmt, *args):
                return

        return Handler

    def serve_forever(self):
        self.httpd = ThreadingHTTPServer((self.host, self.port), self.handler())
        self.httpd.daemon_threads = True
        print("Microcoin testnet peer listening on %s:%s" % (self.host, self.port))
        print("Network: %s | protocol: %s" % (NETWORK_ID, PROTOCOL_VERSION))
        try:
            self.httpd.serve_forever()
        finally:
            self.httpd.server_close()

    def start_sync_loop(self, interval=15):
        def loop():
            while True:
                self.sync_once()
                time.sleep(interval)
        thread = threading.Thread(target=loop, daemon=True)
        thread.start()
        return thread


def main():
    parser = argparse.ArgumentParser(description="Microcoin header-only testnet peer")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18444)
    parser.add_argument("--peer", action="append", default=[])
    parser.add_argument("--sync-interval", type=int, default=15)
    args = parser.parse_args()
    node = MicrocoinNode(args.host, args.port, args.peer)
    if args.peer:
        node.start_sync_loop(max(5, args.sync_interval))
    node.serve_forever()


if __name__ == "__main__":
    main()
