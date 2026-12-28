# Microcoin peer-to-peer testnet prototype

This is an isolated header-chain testnet prototype. It is not connected to the
legacy Server.py account database and does not implement wallet balances,
payments, transaction relay, or production coin issuance.

## Consensus and mining jobs

- Network: microcoin-testnet-v1
- Block ID: BLAKE2s-256 over the complete canonical sorted-key JSON header.
- Proof of work: BLAKE2s-256 over the 32-byte job challenge followed by the
  nonce encoded as ASCII decimal digits.
- The challenge hashes the canonical header template without nonce. It commits
  to previous block hash, height, timestamp, difficulty, network, protocol,
  and miner tag.
- Target block interval: 180 seconds (3 minutes).
- Difficulty: deterministic Kolka-v3-style adjustment from observed block
  intervals, independently validated by every peer.
- Chain selection: greatest cumulative proof-of-work.
- Difficulty bounds: 4..20 bits; first block starts at 12 bits.

### Get a mining job

    curl 'http://127.0.0.1:18444/v1/mining/job?miner=my-worker'

The JSON response includes job_id, previous_hash, difficulty, target, and a
complete header template with nonce set to zero. A miner loops over nonce
values and calculates:

    digest = hashlib.blake2s(
        bytes.fromhex(job["job_id"]) + str(nonce).encode("ascii"),
        digest_size=32,
    ).hexdigest()
    if int(digest, 16) < (1 << (256 - job["difficulty"])):
        # submit the header template with this nonce

Submit a found header:

    curl -X POST http://127.0.0.1:18444/v1/mining/submit \
      -H 'Content-Type: application/json' \
      -d '{"header": {"...": "complete header template with found nonce"}}'

The node validates the current tip, expected difficulty, and proof before
persisting and announcing the block. Jobs become stale when another block is
accepted; request a fresh job after a stale-job rejection. This is job
generation and submission, not a packaged miner or pool.

## Address format

Addresses use Bitcoin SegWit-style Bech32/Bech32m encoding with the Microcoin
human-readable prefix `MC`. Displayed addresses therefore begin with `MC1`
and are uppercase (Bech32 requires one consistent case). Witness version 0
uses Bech32; later witness versions use Bech32m. The codec is in
`decentralization/address.py` and provides `encode_address(program, version)`
and `decode_address(address)`. It validates the prefix, checksum, witness
version, and program length. It does not generate keys, derive public keys,
or implement transaction scripts or spending.

## Storage and peer discovery

SQLite stores the validated header chain and known peer URLs. The default file
is microcoin-node.sqlite3; override it with --database.

Peers exchange REST JSON over HTTP(S). Gossip shares known peer URLs and
validated header chains. The configured bootstrap seed is
https://zmserv.pythonanywhere.com; it is a peer-discovery entry point, not a
trusted consensus authority. Each node verifies headers itself.

## Run a node

    python -m decentralization.node --host 0.0.0.0 --port 18444

Inspect status and peers:

    curl http://127.0.0.1:18444/v1/status
    curl http://127.0.0.1:18444/v1/peers
    curl http://127.0.0.1:18444/v1/headers

Run tests:

    python -m unittest discover -s tests -v

## Current scope and cautions

This remains an experimental, header-only testnet. It has no transaction
validation, wallet, reward logic, chain-state database, retarget averaging
window, median-time-past rule, timestamp future bound, peer authentication,
or production-grade abuse protections. SQLite persists headers and peer
addresses only. The seed service must expose this same REST protocol before
it can bootstrap peers. Do not treat this prototype as a live payment network.
