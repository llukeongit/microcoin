# Microcoin

Microcoin is an independent cryptocurrency protocol experiment based on a
fork of the Duino-Coin server code. The legacy server remains separate from the
experimental peer-to-peer work.

## Hashing

The Microcoin codebase uses **BLAKE2s-256** for its current hashing work.
The experimental P2P header protocol hashes canonical block-header JSON with
BLAKE2s-256.

## Development status

The independent P2P testnet prototype lives in `decentralization/`. It now
includes deterministic header validation, a three-minute target block
interval with a Kolka-v3-style difficulty adjustment, SQLite persistence for
headers and peer addresses, HTTP REST communication, and peer-list gossip.

The configured bootstrap seed is `https://zmserv.pythonanywhere.com`. It must
run the matching Microcoin REST seed/peer API before it can provide discovery.
It is not a trusted consensus authority: peers validate received headers and
select the chain with the greatest cumulative proof-of-work themselves.

The P2P code is still header-only. It has no transaction validation, wallet,
miner integration, balances, reward distribution, or production-grade
consensus protections. It is not connected to the legacy centralized account
server and must not be treated as a live payment network.

See [decentralization/README.md](decentralization/README.md) for setup,
consensus details, REST endpoints, and current limitations.
