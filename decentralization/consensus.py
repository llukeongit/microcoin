"""Deterministic BLAKE2s-256 header consensus for the Microcoin testnet."""
from __future__ import annotations
import hashlib
import json
from typing import Dict, Iterable, List

NETWORK_ID = "microcoin-testnet-v1"
PROTOCOL_VERSION = 1
TARGET_BLOCK_SECONDS = 180
DEFAULT_DIFFICULTY = 12
MIN_DIFFICULTY = 4
MAX_DIFFICULTY = 20
MAX_CHAIN_LENGTH = 10000
ZERO_HASH = "0" * 64

GENESIS_HEADER = {
    "version": PROTOCOL_VERSION, "network": NETWORK_ID, "height": 0,
    "previous_hash": ZERO_HASH, "timestamp": 0, "difficulty": 0,
    "nonce": 0, "miner": "microcoin-testnet-genesis",
}


class ConsensusError(ValueError):
    """Raised when a peer supplies an invalid header or chain."""


def canonical_header(header: Dict) -> bytes:
    return json.dumps(header, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def header_hash(header: Dict) -> str:
    """Stable block ID over the complete canonical header."""
    return hashlib.blake2s(canonical_header(header), digest_size=32).hexdigest()


def mining_challenge(header: Dict) -> str:
    """Nonce-independent challenge committing to every other header field."""
    template = {key: value for key, value in header.items() if key != "nonce"}
    return hashlib.blake2s(canonical_header(template), digest_size=32).hexdigest()


def proof_hash(header: Dict) -> str:
    """BLAKE2s(challenge || ASCII decimal nonce), DUCO-style."""
    nonce = header.get("nonce")
    if isinstance(nonce, bool) or not isinstance(nonce, int) or nonce < 0:
        raise ConsensusError("nonce must be a non-negative integer")
    return hashlib.blake2s(
        bytes.fromhex(mining_challenge(header)) + str(nonce).encode("ascii"),
        digest_size=32,
    ).hexdigest()


GENESIS_HASH = header_hash(GENESIS_HEADER)


def block_work(difficulty: int) -> int:
    if isinstance(difficulty, bool) or not isinstance(difficulty, int):
        raise ConsensusError("difficulty must be an integer")
    if difficulty < 0 or difficulty > MAX_DIFFICULTY:
        raise ConsensusError("difficulty is outside the permitted range")
    return 1 << difficulty


def next_difficulty(previous: Dict, before_previous: Dict | None) -> int:
    """Kolka-v3-style deterministic adjustment from the last observed block interval."""
    current = previous["difficulty"]
    if previous["height"] < 2 or before_previous is None:
        # Genesis has timestamp zero, so its first child is not a real mining interval.
        return DEFAULT_DIFFICULTY
    elapsed = max(1, previous["timestamp"] - before_previous["timestamp"])
    p = 2.0 - (elapsed / TARGET_BLOCK_SECONDS)
    adjusted = current
    # Preserve Kolka's 1.0..1.1 deadband.
    if p < 1.0 or p > 1.1:
        if p <= 0:
            adjusted = int((current / (abs(p) + 2.0)) * 0.9) + 1
        else:
            adjusted = int(current * p)
    return max(MIN_DIFFICULTY, min(MAX_DIFFICULTY, int(adjusted)))


def validate_header(header: Dict, previous: Dict, before_previous: Dict | None = None) -> str:
    if not isinstance(header, dict):
        raise ConsensusError("header must be an object")
    required = {"version", "network", "height", "previous_hash", "timestamp", "difficulty", "nonce", "miner"}
    if set(header) != required:
        raise ConsensusError("header fields do not match protocol")
    if header["version"] != PROTOCOL_VERSION or header["network"] != NETWORK_ID:
        raise ConsensusError("wrong protocol or network")
    if isinstance(header["height"], bool) or not isinstance(header["height"], int):
        raise ConsensusError("height must be an integer")
    if header["height"] != previous["height"] + 1:
        raise ConsensusError("non-sequential height")
    if header["previous_hash"] != header_hash(previous):
        raise ConsensusError("previous hash does not match")
    if isinstance(header["timestamp"], bool) or not isinstance(header["timestamp"], int):
        raise ConsensusError("timestamp must be an integer")
    if header["timestamp"] <= previous["timestamp"]:
        raise ConsensusError("timestamp must increase")
    expected = next_difficulty(previous, before_previous)
    if isinstance(header["difficulty"], bool) or header["difficulty"] != expected:
        raise ConsensusError("unexpected difficulty; expected %d" % expected)
    if isinstance(header["nonce"], bool) or not isinstance(header["nonce"], int) or header["nonce"] < 0:
        raise ConsensusError("nonce must be a non-negative integer")
    if not isinstance(header["miner"], str) or not header["miner"] or len(header["miner"]) > 64:
        raise ConsensusError("miner tag must be 1..64 characters")
    digest = proof_hash(header)
    target = 1 << (256 - header["difficulty"])
    if int(digest, 16) >= target:
        raise ConsensusError("insufficient proof-of-work")
    return header_hash(header)


class HeaderChain:
    """In-memory validated header chain with cumulative-work selection."""
    def __init__(self) -> None:
        self.headers: List[Dict] = [dict(GENESIS_HEADER)]
        self.hashes: List[str] = [GENESIS_HASH]
        self.cumulative_work = 0

    @property
    def height(self) -> int:
        return len(self.headers) - 1

    @property
    def tip_hash(self) -> str:
        return self.hashes[-1]

    def export(self) -> List[Dict]:
        return [dict(item) for item in self.headers]

    def expected_next_difficulty(self) -> int:
        before = self.headers[-2] if len(self.headers) > 1 else None
        return next_difficulty(self.headers[-1], before)

    def mining_job(self, miner: str, timestamp: int | None = None) -> Dict:
        if not isinstance(miner, str) or not miner or len(miner) > 64:
            raise ConsensusError("miner tag must be 1..64 characters")
        import time
        previous = self.headers[-1]
        job_timestamp = int(time.time()) if timestamp is None else timestamp
        if isinstance(job_timestamp, bool) or not isinstance(job_timestamp, int) or job_timestamp <= previous["timestamp"]:
            raise ConsensusError("job timestamp must be later than the previous block")
        header = {
            "version": PROTOCOL_VERSION, "network": NETWORK_ID,
            "height": previous["height"] + 1, "previous_hash": self.tip_hash,
            "timestamp": job_timestamp, "difficulty": self.expected_next_difficulty(),
            "nonce": 0, "miner": miner,
        }
        return {"job_id": mining_challenge(header), "previous_hash": self.tip_hash,
                "difficulty": header["difficulty"],
                "target": format(1 << (256 - header["difficulty"]), "064x"),
                "header": header}

    def append(self, header: Dict) -> str:
        if self.height >= MAX_CHAIN_LENGTH:
            raise ConsensusError("test chain length limit reached")
        before = self.headers[-2] if len(self.headers) > 1 else None
        digest = validate_header(header, self.headers[-1], before)
        self.headers.append(dict(header))
        self.hashes.append(digest)
        self.cumulative_work += block_work(header["difficulty"])
        return digest

    @classmethod
    def from_headers(cls, headers: Iterable[Dict]) -> "HeaderChain":
        items = list(headers)
        if not items or len(items) > MAX_CHAIN_LENGTH + 1:
            raise ConsensusError("invalid chain length")
        if items[0] != GENESIS_HEADER:
            raise ConsensusError("peer supplied an unknown genesis")
        chain = cls()
        for header in items[1:]:
            chain.append(header)
        return chain

    def adopt_if_heavier(self, candidate: "HeaderChain") -> bool:
        if candidate.cumulative_work <= self.cumulative_work:
            return False
        self.headers = candidate.export()
        self.hashes = list(candidate.hashes)
        self.cumulative_work = candidate.cumulative_work
        return True

    def status(self) -> Dict:
        return {"network": NETWORK_ID, "protocol": PROTOCOL_VERSION,
                "height": self.height, "tip": self.tip_hash,
                "difficulty": self.expected_next_difficulty(),
                "target_block_seconds": TARGET_BLOCK_SECONDS,
                "cumulative_work": str(self.cumulative_work)}
