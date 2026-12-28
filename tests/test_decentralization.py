import hashlib
import tempfile
import unittest
from pathlib import Path
from decentralization.consensus import DEFAULT_DIFFICULTY, GENESIS_HEADER, HeaderChain, ConsensusError, header_hash, mining_challenge, proof_hash
from decentralization.node import MicrocoinNode, normalize_peer
from decentralization.address import AddressError, decode_address, encode_address


def mine_header(previous, timestamp, difficulty, miner="test-miner"):
    header = {"version": 1, "network": "microcoin-testnet-v1",
              "height": previous["height"] + 1, "previous_hash": header_hash(previous),
              "timestamp": timestamp, "difficulty": difficulty, "nonce": 0, "miner": miner}
    target = 1 << (256 - difficulty)
    while int(proof_hash(header), 16) >= target:
        header["nonce"] += 1
    return header


class ConsensusTests(unittest.TestCase):
    def test_genesis_is_deterministic(self):
        self.assertEqual(HeaderChain().tip_hash, HeaderChain().tip_hash)
        self.assertEqual(HeaderChain().height, 0)

    def test_first_block_uses_default_difficulty(self):
        chain = HeaderChain()
        chain.append(mine_header(GENESIS_HEADER, 180, DEFAULT_DIFFICULTY))
        self.assertEqual(chain.height, 1)

    def test_three_minute_interval_keeps_difficulty(self):
        chain = HeaderChain()
        chain.append(mine_header(GENESIS_HEADER, 180, DEFAULT_DIFFICULTY))
        self.assertEqual(chain.expected_next_difficulty(), DEFAULT_DIFFICULTY)

    def test_slow_block_reduces_difficulty(self):
        chain = HeaderChain()
        chain.append(mine_header(GENESIS_HEADER, 180, DEFAULT_DIFFICULTY))
        chain.append(mine_header(chain.headers[-1], 540, chain.expected_next_difficulty()))
        self.assertLess(chain.expected_next_difficulty(), DEFAULT_DIFFICULTY)

    def test_fast_block_increases_difficulty(self):
        chain = HeaderChain()
        chain.append(mine_header(GENESIS_HEADER, 180, DEFAULT_DIFFICULTY))
        chain.append(mine_header(chain.headers[-1], 330, chain.expected_next_difficulty()))
        self.assertGreater(chain.expected_next_difficulty(), DEFAULT_DIFFICULTY)

    def test_job_challenge_commits_to_header_template(self):
        chain = HeaderChain()
        job = chain.mining_job("worker-1", timestamp=180)
        self.assertEqual(job["previous_hash"], chain.tip_hash)
        self.assertEqual(job["job_id"], mining_challenge(job["header"]))
        self.assertNotEqual(job["job_id"], mining_challenge(dict(job["header"], miner="worker-2")))

    def test_proof_is_challenge_plus_ascii_nonce(self):
        header = HeaderChain().mining_job("worker-1", timestamp=180)["header"]
        expected = hashlib.blake2s(bytes.fromhex(mining_challenge(header)) + b"0", digest_size=32).hexdigest()
        self.assertEqual(proof_hash(header), expected)

    def test_invalid_previous_hash_is_rejected(self):
        chain = HeaderChain()
        header = mine_header(GENESIS_HEADER, 180, DEFAULT_DIFFICULTY)
        header["previous_hash"] = "f" * 64
        with self.assertRaises(ConsensusError):
            chain.append(header)

    def test_chain_import_requires_known_genesis(self):
        with self.assertRaises(ConsensusError):
            HeaderChain.from_headers([{"height": 0}])


class NodeTests(unittest.TestCase):
    def test_peer_url_validation(self):
        self.assertEqual(normalize_peer("http://127.0.0.1:18444/"), "http://127.0.0.1:18444")
        with self.assertRaises(ValueError):
            normalize_peer("file:///etc/passwd")
        with self.assertRaises(ValueError):
            normalize_peer("https://user:pass@example.com")

    def test_storage_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "node.sqlite3")
            node = MicrocoinNode(host="127.0.0.1", port=18444, seed=None, database=database)
            header = mine_header(node.chain.headers[-1], 180, DEFAULT_DIFFICULTY)
            node.submit_mined_header(header)
            node.add_peer("https://peer.example")
            node.storage.close()
            restarted = MicrocoinNode(host="127.0.0.1", port=18444, seed=None, database=database)
            try:
                self.assertEqual(restarted.chain.height, 1)
                self.assertIn("https://peer.example", restarted.peer_list())
            finally:
                restarted.storage.close()

    def test_advertised_peer_endpoint_is_published(self):
        with tempfile.TemporaryDirectory() as directory:
            node = MicrocoinNode(seed=None, database=str(Path(directory) / "node.sqlite3"),
                                 advertise_url="https://node.example")
            try:
                self.assertNotIn("https://node.example", node.peer_list())
                self.assertIn("https://node.example", node.peer_list(include_self=True))
            finally:
                node.storage.close()

    def test_stale_mining_header_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            node = MicrocoinNode(seed=None, database=str(Path(directory) / "node.sqlite3"))
            try:
                job = node.get_mining_job("worker-a")
                header = mine_header(node.chain.headers[-1], job["header"]["timestamp"],
                                     job["difficulty"], "worker-a")
                node.submit_mined_header(header)
                with self.assertRaises(ConsensusError):
                    node.submit_mined_header(header)
            finally:
                node.storage.close()


class AddressTests(unittest.TestCase):
    def test_address_round_trip_v0_key_hash(self):
        program = bytes(range(20))
        address = encode_address(program, 0)
        self.assertTrue(address.startswith("MC1"))
        self.assertEqual(address, address.upper())
        self.assertEqual(decode_address(address), (0, program))

    def test_address_round_trip_v1_program(self):
        program = bytes(range(32))
        address = encode_address(program, 1)
        self.assertTrue(address.startswith("MC1"))
        self.assertEqual(decode_address(address.lower()), (1, program))

    def test_address_rejects_wrong_prefix_and_checksum(self):
        address = encode_address(bytes(range(20)), 0)
        with self.assertRaises(AddressError):
            decode_address("BC" + address[2:])
        replacement = ("Q" if address[-1] != "Q" else "P")
        with self.assertRaises(AddressError):
            decode_address(address[:-1] + replacement)

    def test_address_rejects_mixed_case(self):
        address = encode_address(bytes(range(20)), 0)
        mixed = address[:3].lower() + address[3:]
        with self.assertRaises(AddressError):
            decode_address(mixed)

    def test_address_rejects_invalid_witness_program_length(self):
        with self.assertRaises(AddressError):
            encode_address(b"short", 0)


if __name__ == "__main__":
    unittest.main()
