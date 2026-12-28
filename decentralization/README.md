# Microcoin peer-to-peer testnet prototype

This package is the first isolated step toward decentralization. It is **not**
connected to the legacy Server.py account database and does not move balances,
accept payments, or operate a production cryptocurrency network.

## What exists

- A separate microcoin-testnet-v1 network identifier.
- Deterministic BLAKE2s-256 block-header serialization and hashing.
- A fixed-difficulty proof-of-work header rule for controlled testnet experiments.
- Header-link validation, a fixed genesis, and cumulative-work chain selection.
- A small HTTP peer API for status, peer lists, header exchange, and chain announcements.
- Request-size limits and peer URL validation.
- Unit tests for core validation behavior.

## Run two local peers

From the repository root:

    python -m decentralization.node --host 127.0.0.1 --port 18444

In another terminal:

    python -m decentralization.node --host 127.0.0.1 --port 18445 --peer http://127.0.0.1:18444

Inspect a peer:

    curl http://127.0.0.1:18444/v1/status
    curl http://127.0.0.1:18444/v1/headers

Run the tests:

    python -m unittest discover -s tests -v

## Current limitations

This is a header-only protocol prototype. It deliberately has no transaction
relay, wallet, account balances, coin issuance, reward distribution, persistent
chain database, peer authentication, TLS policy, difficulty retargeting, or
Sybil-resistant peer discovery. The HTTP peer API is suitable only for isolated
development experiments.

The current difficulty is fixed at 12 bits to make testnet proof-of-work cheap.
That setting is not suitable for a public network. Cumulative work is only
meaningful after the consensus and difficulty rules are fully specified.

Do not connect this prototype to the legacy centralized server or treat its
headers as proof of production consensus. The next design stage must specify
signed transactions, deterministic state transitions, persistent storage,
reorg handling, peer trust limits, and a complete adversarial consensus model
before any production integration.
