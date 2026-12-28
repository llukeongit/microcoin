"""HTTP REST transport, peer gossip, and SQLite-backed Microcoin testnet node."""
from __future__ import annotations
import argparse
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen

from .consensus import HeaderChain, NETWORK_ID, PROTOCOL_VERSION, ConsensusError
from .storage import NodeStorage

MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_PEERS = 256
PEER_TIMEOUT = 5
DEFAULT_SEED = "https://zmserv.pythonanywhere.com"


def normalize_peer(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("peer must be a URL string")
    parsed = urlparse(value.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("peer must be an http(s) URL with a hostname")
    if parsed.username or parsed.password:
        raise ValueError("peer URLs must not contain credentials")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("peer URL must contain only scheme, host and optional port")
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError("peer port is invalid")
    return value.strip().rstrip("/")


class MicrocoinNode:
    def __init__(self, host="127.0.0.1", port=18444, peers=None,
                 seed=DEFAULT_SEED, database="microcoin-node.sqlite3", advertise_url=None):
        self.host, self.port = host, int(port)
        self.advertise_url = normalize_peer(advertise_url) if advertise_url else None
        self.storage = NodeStorage(database)
        self.chain = HeaderChain()
        stored = self.storage.load_headers()
        if stored:
            self.chain = HeaderChain.from_headers(stored)
        else:
            self.storage.save_headers(self.chain)
        self.peers = set()
        self.lock = threading.RLock()
        self.httpd = None
        for peer in self.storage.load_peers():
            normalized = normalize_peer(peer)
            if len(self.peers) < MAX_PEERS:
                self.peers.add(normalized)
        for peer in peers or []:
            self.add_peer(peer)
        if seed:
            self.add_peer(seed)

    def add_peer(self, peer: str) -> str:
        normalized = normalize_peer(peer)
        with self.lock:
            if normalized not in self.peers and len(self.peers) >= MAX_PEERS:
                raise ValueError("peer limit reached")
            self.peers.add(normalized)
            self.storage.add_peer(normalized, int(time.time()))
        return normalized

    def snapshot(self):
        with self.lock:
            return self.chain.status()

    def export_headers(self):
        with self.lock:
            return self.chain.export()

    def peer_list(self, include_self=False):
        with self.lock:
            peers = set(self.peers)
            if include_self and self.advertise_url:
                peers.add(self.advertise_url)
            return sorted(peers)

    def get_mining_job(self, miner):
        with self.lock:
            return self.chain.mining_job(miner)

    def submit_mined_header(self, header):
        with self.lock:
            digest = self.chain.append(header)
            self.storage.save_headers(self.chain)
            return {"accepted": True, "hash": digest, "status": self.chain.status()}

    def receive_headers(self, headers):
        candidate = HeaderChain.from_headers(headers)
        with self.lock:
            changed = self.chain.adopt_if_heavier(candidate)
            if changed:
                self.storage.save_headers(self.chain)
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
        result = json.loads(raw.decode("utf-8"))
        if not isinstance(result, dict):
            raise ValueError("peer response must be a JSON object")
        return result

    def gossip_once(self):
        discovered = set()
        changed_any = False
        for peer in self.peer_list():
            try:
                peer_payload = self._request_json(peer + "/v1/peers")
                for candidate in peer_payload.get("peers", [])[:64]:
                    try:
                        discovered.add(normalize_peer(candidate))
                    except (ValueError, TypeError):
                        continue
                status = self._request_json(peer + "/v1/status")
                if status.get("network") != NETWORK_ID:
                    continue
                payload = self._request_json(peer + "/v1/headers")
                if payload.get("network") != NETWORK_ID or payload.get("protocol") != PROTOCOL_VERSION:
                    continue
                changed, _ = self.receive_headers(payload.get("headers"))
                changed_any = changed_any or changed
            except (OSError, URLError, ValueError, KeyError, TypeError):
                continue
        own = "http://%s:%s" % (self.host, self.port)
        discovered.discard(own)
        if self.advertise_url:
            discovered.discard(self.advertise_url)
        added = False
        for peer in discovered:
            if peer not in self.peer_list() and len(self.peer_list()) < MAX_PEERS:
                try:
                    self.add_peer(peer)
                    added = True
                except ValueError:
                    continue
        if added or changed_any:
            self.announce()
        return changed_any, len(discovered)

    def announce(self):
        payload = {"network": NETWORK_ID, "protocol": PROTOCOL_VERSION,
                   "peers": self.peer_list(include_self=True), "headers": self.export_headers()}
        for peer in self.peer_list():
            try:
                self._request_json(peer + "/v1/gossip", payload)
            except (OSError, URLError, ValueError, KeyError, TypeError):
                continue

    def handler(self):
        node = self
        class Handler(BaseHTTPRequestHandler):
            server_version = "MicrocoinNode/1"

            def _send(self, status, payload):
                raw = json.dumps(payload, sort_keys=True).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(raw)

            def _body(self):
                if self.headers.get("Transfer-Encoding"):
                    raise ValueError("transfer-encoded request bodies are not supported")
                raw_length = self.headers.get("Content-Length")
                if raw_length is None or not raw_length.isdigit():
                    raise ValueError("a valid Content-Length header is required")
                length = int(raw_length)
                if length <= 0 or length > MAX_REQUEST_BYTES:
                    raise ValueError("request body size is invalid")
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ValueError("incomplete request body")
                body = json.loads(raw.decode("utf-8"))
                if not isinstance(body, dict):
                    raise ValueError("request JSON must be an object")
                return body

            def do_GET(self):
                parsed = urlparse(self.path)
                path = parsed.path
                if path == "/healthz":
                    self._send(200, {"ok": True, "network": NETWORK_ID})
                elif path == "/v1/status":
                    self._send(200, node.snapshot())
                elif path == "/v1/peers":
                    self._send(200, {"peers": node.peer_list(include_self=True)})
                elif path == "/v1/headers":
                    self._send(200, {"network": NETWORK_ID, "protocol": PROTOCOL_VERSION,
                                     "headers": node.export_headers()})
                elif path == "/v1/mining/job":
                    miner = parse_qs(parsed.query).get("miner", [""])[0]
                    try:
                        self._send(200, node.get_mining_job(miner))
                    except ConsensusError as exc:
                        self._send(400, {"error": str(exc)})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                path = urlparse(self.path).path
                try:
                    body = self._body()
                    if path == "/v1/peers":
                        peer = node.add_peer(body["peer"])
                        self._send(200, {"added": peer})
                    elif path == "/v1/mining/submit":
                        self._send(200, node.submit_mined_header(body.get("header")))
                    elif path == "/v1/headers":
                        if body.get("network") != NETWORK_ID or body.get("protocol") != PROTOCOL_VERSION:
                            raise ValueError("wrong network or protocol")
                        changed, status = node.receive_headers(body.get("headers"))
                        self._send(200, {"accepted": True, "chain_changed": changed, "status": status})
                    elif path == "/v1/gossip":
                        if body.get("network") != NETWORK_ID or body.get("protocol") != PROTOCOL_VERSION:
                            raise ValueError("wrong network or protocol")
                        candidates = body.get("peers", [])
                        if not isinstance(candidates, list):
                            raise ValueError("peers must be a list")
                        for candidate in candidates[:64]:
                            try:
                                node.add_peer(candidate)
                            except (ValueError, TypeError):
                                continue
                        changed, status = node.receive_headers(body.get("headers"))
                        self._send(200, {"accepted": True, "chain_changed": changed,
                                         "known_peers": len(node.peer_list()), "status": status})
                    else:
                        self._send(404, {"error": "not found"})
                except (ValueError, KeyError, TypeError, ConsensusError) as exc:
                    self._send(400, {"error": str(exc)})

            def log_message(self, fmt, *args):
                return
        return Handler

    def serve_forever(self):
        self.httpd = ThreadingHTTPServer((self.host, self.port), self.handler())
        self.httpd.daemon_threads = True
        self.httpd.request_queue_size = 64
        print("Microcoin node listening on %s:%s" % (self.host, self.port), flush=True)
        try:
            self.httpd.serve_forever(poll_interval=0.5)
        finally:
            self.httpd.server_close()
            self.storage.close()

    def start_gossip_loop(self, interval=15):
        stop = threading.Event()
        def loop():
            while not stop.is_set():
                self.gossip_once()
                stop.wait(interval)
        thread = threading.Thread(target=loop, name="microcoin-gossip", daemon=True)
        thread.start()
        return thread


def main():
    parser = argparse.ArgumentParser(description="Microcoin header-only testnet peer")
    parser.add_argument("--host", default=os.environ.get("MICROCOIN_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MICROCOIN_PORT", "18444")))
    parser.add_argument("--peer", action="append", default=[])
    parser.add_argument("--seed", default=os.environ.get("MICROCOIN_SEED", DEFAULT_SEED))
    parser.add_argument("--advertise", default=os.environ.get("MICROCOIN_ADVERTISE_URL", ""))
    parser.add_argument("--database", default=os.environ.get("MICROCOIN_DATABASE", "microcoin-node.sqlite3"))
    parser.add_argument("--gossip-interval", type=int, default=int(os.environ.get("MICROCOIN_GOSSIP_INTERVAL", "15")))
    args = parser.parse_args()
    if args.port < 1 or args.port > 65535:
        parser.error("--port must be between 1 and 65535")
    if args.gossip_interval < 5:
        parser.error("--gossip-interval must be at least 5 seconds")
    node = MicrocoinNode(args.host, args.port, args.peer, args.seed, args.database, args.advertise or None)
    node.start_gossip_loop(args.gossip_interval)
    node.serve_forever()


if __name__ == "__main__":
    main()
