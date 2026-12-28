# Microcoin peer-to-peer testnet prototype

This is an isolated header-chain testnet prototype. It is not connected to the
legacy Server.py account database and does not implement wallet balances,
payments, transaction relay, or production coin issuance.

## Consensus parameters

- Network: `microcoin-testnet-v1`
- Header digest: BLAKE2s-256 over canonical sorted-key JSON.
- Target block interval: **180 seconds (3 minutes)**.
- Difficulty: deterministic Kolka-v3-style adjustment from the previous
  observed block interval. Every peer independently validates the expected value.
- Chain selection: greatest cumulative proof-of-work.
- Difficulty bounds: 4..20 bits; first block starts at 12 bits.

The adjustment adapts Kolka's share-time proportional idea to block intervals,
including its 1.0..1.1 no-adjustment band. It is a consensus adaptation, not a
byte-for-byte reuse of pool-side miner difficulty code.

## Storage and peer discovery

SQLite stores the validated header chain and known peer URLs. The default file
is `microcoin-node.sqlite3`; override it with `--database`.

Peers exchange REST JSON over HTTP(S). Gossip shares known peer URLs and
validated header chains. The configured bootstrap seed is
`https://zmserv.pythonanywhere.com`; it is a peer-discovery entry point, not
a trusted consensus authority. Each node verifies headers itself.

## Run a node

```sh
python -m decentralization.node --host 0.0.0.0 --port 18444
```

Add another peer:

```sh
python -m decentralization.node --host 0.0.0.0 --port 18445 --peer http://127.0.0.1:18444
```

Inspect node status and peers:

```sh
curl http://127.0.0.1:18444/v1/status
curl http://127.0.0.1:18444/v1/peers
curl http://127.0.0.1:18444/v1/headers
```

Run tests:

```sh
python -m unittest discover -s tests -v
```

## Current scope and cautions

This remains an experimental, header-only testnet. It has no transaction
validation, wallet, mining client, reward logic, chain-state database,
retarget averaging window, median-time-past rule, timestamp future bound,
peer identity/authentication, or production-grade abuse protections.
SQLite currently persists headers and peer addresses only. The seed service
must expose this same REST protocol before it can bootstrap peers. Do not treat
this prototype as a live payment network.
