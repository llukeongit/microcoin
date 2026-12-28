"""Small, deterministic header-chain prototype for the Microcoin testnet."""
from __future__ import annotations
import hashlib
import json
from typing import Dict, Iterable, List

NETWORK_ID = "microcoin-testnet-v1"
PROTOCOL_VERSION = 1
DEFAULT_DIFFICULTY = 12
MAX_DIFFICULTY = 20
MAX_CHAIN_LENGTH = 10000
ZERO_HASH = "0" * 64

GENESIS_HEADER = {
    "version": PROTOCOL_VERSION,
    "network": NETWORK_ID,
    "height": 0,
    "previous_hash": ZERO_HASH,
    "timestamp": 0,
    "difficulty": 0,
    "nonce": 0,
    "miner": "microcoin-testnet-genesis",
}


class ConsensusError(ValueError):
    """Raised when a peer supplies an invalid header or chain."""


def canonical_header(header: Dict) -> bytes:
    return json.dumps(header, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def header_hash(header: Dict) -> str:
    return hashlib.blake2s(canonical_header(header), digest_size=32).hexdigest()


GENESIS_HASH = header_hash(GENESIS_HEADER)


def block_work(difficulty: int) -> int:
    if isinstance(difficulty, bool) or not isinstance(difficulty, int):
        raise ConsensusError("difficulty must be an integer")
    if difficulty < 0 or difficulty > MAX_DIFFICULTY:
        raise ConsensusError("difficulty is outside the permitted range")
    return 1 << difficulty


def validate_header(header: Dict, previous: Dict) -> str:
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
    if header["difficulty"] != DEFAULT_DIFFICULTY:
        raise ConsensusError("unexpected testnet difficulty")
    if isinstance(header["nonce"], bool) or not isinstance(header["nonce"], int) or header["nonce"] < 0:
        raise ConsensusError("nonce must be a non-negative integer")
    if not isinstance(header["miner"], str) or not header["miner"] or len(header["miner"]) > 64:
        raise ConsensusError("miner tag must be 1..64 characters")
    digest = header_hash(header)
    target = 1 << (256 - header["difficulty"])
    if int(digest, 16) >= target:
        raise ConsensusError("insufficient proof-of-work")
    return digest


class HeaderChain:
    """In-memory testnet header chain with cumulative-work selection."""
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

    def append(self, header: Dict) -> str:
        if self.height >= MAX_CHAIN_LENGTH:
            raise ConsensusError("test chain length limit reached")
        digest = validate_header(header, self.headers[-1])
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
        return {
            "network": NETWORK_ID,
            "protocol": PROTOCOL_VERSION,
            "height": self.height,
            "tip": self.tip_hash,
            "cumulative_work": str(self.cumulative_work),
        }
