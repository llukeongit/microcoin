# Microcoin

Microcoin is an independent cryptocurrency protocol experiment based on a
fork of the Duino-Coin server code. The legacy server remains separate from the
experimental peer-to-peer work.

## Experimental P2P node

The `decentralization/` directory contains a header-only testnet prototype
using BLAKE2s-256, three-minute target block intervals, Kolka-style difficulty
adjustment, SQLite persistence, HTTP REST, gossip, and nonce-based mining jobs.
It includes an MC-prefixed Bitcoin-style Bech32/Bech32m witness-address codec.

The branch also includes CI, a non-root Docker image, a loopback-only Compose
deployment, a systemd unit, and a TLS reverse-proxy example.

**This is not a production payment network.** It does not implement
transactions, balances, private keys, signing, scripts, rewards, or spend
validation. Its consensus and P2P security still need substantial design,
testing, and independent review. The configured seed
(`https://zmserv.pythonanywhere.com`) must run the matching Microcoin peer API
before it can bootstrap nodes.

See [decentralization/README.md](decentralization/README.md) for runbooks,
API details, tests, and the remaining production blockers.
