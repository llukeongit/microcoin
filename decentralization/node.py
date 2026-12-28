"""HTTP REST transport, peer gossip, and SQLite-backed Microcoin testnet node."""
from __future__ import annotations
import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen

from .consensus import HeaderChain, NETWORK_ID, PROTOCOL_VERSION, ConsensusError
from .storage import NodeStorage

MAX_REQUEST_BYTES = 2 * 1024 * 1024
PEER_TIMEOUT = 5
DEFAULT_SEED = "https://zmserv.pythonanywhere.com"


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
    def __init__(self, host="127.0.0.1", port=18444, peers=None,
                 seed=DEFAULT_SEED, database="microcoin-node.sqlite3"):
        self.host, self.port = host, int(port)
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
            self.peers.add(normalize_peer(peer))
        for peer in peers or []:
            self.add_peer(peer)
        if seed:
            self.add_peer(seed)

    def add_peer(self, peer: str) -> str:
        normalized = normalize_peer(peer)
        with self.lock:
            self.peers.add(normalized)
            self.storage.add_peer(normalized, int(time.time()))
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
        return json.loads(raw.decode("utf-8"))

    def gossip_once(self):
        discovered = set()
        changed_any = False
        for peer in self.peer_list():
            try:
                peer_payload = self._request_json(peer + "/v1/peers")
                for candidate in peer_payload.get("peers", []):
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
        added = False
        for peer in discovered:
            if peer not in self.peer_list():
                self.add_peer(peer)
                added = True
        if added or changed_any:
            self.announce()
        return changed_any, len(discovered)

    def announce(self):
        payload = {"network": NETWORK_ID, "protocol": PROTOCOL_VERSION,
                   "peers": self.peer_list(), "headers": self.export_headers()}
        for peer in self.peer_list():
            try:
                self._request_json(peer + "/v1/gossip", payload)
            except (OSError, URLError, ValueError, KeyError, TypeError):
                continue

    def handler(self):
        node = self
        class Handler(BaseHTTPRequestHandler):
            server_version = "MicrocoinTestnet/0.3"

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
                parsed = urlparse(self.path)
                path = parsed.path
                if path == "/v1/status":
                    self._send(200, node.snapshot())
                elif path == "/v1/peers":
                    self._send(200, {"peers": node.peer_list()})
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
                        for candidate in body.get("peers", [])[:64]:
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
        print("Microcoin testnet peer listening on %s:%s" % (self.host, self.port))
        print("Network: %s | target: %ss | seed: %s" %
              (NETWORK_ID, self.chain.status()["target_block_seconds"], DEFAULT_SEED))
        try:
            self.httpd.serve_forever()
        finally:
            self.httpd.server_close()
            self.storage.close()

    def start_gossip_loop(self, interval=15):
        def loop():
            while True:
                self.gossip_once()
                time.sleep(interval)
        thread = threading.Thread(target=loop, daemon=True)
        thread.start()
        return thread


def main():
    parser = argparse.ArgumentParser(description="Microcoin header-only testnet peer")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18444)
    parser.add_argument("--peer", action="append", default=[])
    parser.add_argument("--seed", default=DEFAULT_SEED)
    parser.add_argument("--database", default="microcoin-node.sqlite3")
    parser.add_argument("--gossip-interval", type=int, default=15)
    args = parser.parse_args()
    node = MicrocoinNode(args.host, args.port, args.peer, args.seed, args.database)
    node.start_gossip_loop(max(5, args.gossip_interval))
    node.serve_forever()


if __name__ == "__main__":
    main()
