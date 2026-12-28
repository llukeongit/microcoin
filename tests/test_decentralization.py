import unittest
from decentralization.consensus import DEFAULT_DIFFICULTY, GENESIS_HEADER, HeaderChain, ConsensusError, header_hash
from decentralization.node import normalize_peer


def mine_header(previous, timestamp, miner="test-miner"):
    header = {
        "version": 1, "network": "microcoin-testnet-v1",
        "height": previous["height"] + 1,
        "previous_hash": header_hash(previous), "timestamp": timestamp,
        "difficulty": DEFAULT_DIFFICULTY, "nonce": 0, "miner": miner,
    }
    target = 1 << (256 - DEFAULT_DIFFICULTY)
    while int(header_hash(header), 16) >= target:
        header["nonce"] += 1
    return header


class ConsensusTests(unittest.TestCase):
    def test_genesis_is_deterministic(self):
        self.assertEqual(HeaderChain().tip_hash, HeaderChain().tip_hash)
        self.assertEqual(HeaderChain().height, 0)

    def test_valid_header_appends(self):
        chain = HeaderChain()
        chain.append(mine_header(GENESIS_HEADER, 1))
        self.assertEqual(chain.height, 1)

    def test_invalid_previous_hash_is_rejected(self):
        chain = HeaderChain()
        header = mine_header(GENESIS_HEADER, 1)
        header["previous_hash"] = "f" * 64
        with self.assertRaises(ConsensusError):
            chain.append(header)

    def test_chain_import_requires_known_genesis(self):
        with self.assertRaises(ConsensusError):
            HeaderChain.from_headers([{"height": 0}])

    def test_peer_url_validation(self):
        self.assertEqual(normalize_peer("http://127.0.0.1:18444/"), "http://127.0.0.1:18444")
        with self.assertRaises(ValueError):
            normalize_peer("file:///etc/passwd")


if __name__ == "__main__":
    unittest.main()
