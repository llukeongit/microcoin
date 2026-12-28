# Microcoin peer-to-peer testnet

This repository directory contains an experimental header-chain testnet node.
It is **not a production payment network**: there are no transactions, balances,
wallet keys, signatures, scripts, issuance rules, or spend validation.

## Protocol prototype

- Network ID: `microcoin-testnet-v1`
- Block ID: BLAKE2s-256 over canonical sorted-key JSON header bytes.
- Mining proof: BLAKE2s-256 over the 32-byte nonce-independent challenge plus
  the nonce as ASCII decimal digits.
- Target interval: 180 seconds.
- Difficulty: deterministic Kolka-v3-style adjustment based on observed block
  intervals, validated by each peer.
- Chain selection: greatest cumulative proof-of-work.
- Current difficulty bounds: 4..20 bits.

Mining job endpoint:

    curl 'http://127.0.0.1:18444/v1/mining/job?miner=my-worker'

Submit a completed header:

    curl -X POST http://127.0.0.1:18444/v1/mining/submit \
      -H 'Content-Type: application/json' \
      -d '{"header": {"...": "complete header template with found nonce"}}'

Jobs are tied to the current tip and become stale when another block is
accepted. The node validates proof-of-work and consensus fields before storing.

## Addresses

The codec in `address.py` uses Bitcoin SegWit Bech32/Bech32m with the
human-readable prefix `mc`, displayed as uppercase `MC1...`. It implements
witness-program encoding and decoding only. It does **not** create keys,
derive public keys, define output scripts, sign transactions, or establish
that an address can receive or spend coins. Do not use generated addresses
for funds.

## Node API

- `GET /healthz` — process health check.
- `GET /v1/status` — chain status.
- `GET /v1/peers` — known peers.
- `GET /v1/headers` — current header chain.
- `GET /v1/mining/job?miner=...` — mining job.
- `POST /v1/mining/submit` — submit a solved header.
- `POST /v1/peers` — add a peer.
- `POST /v1/headers` and `POST /v1/gossip` — exchange headers and peers.

The HTTP API is intended to sit behind a TLS reverse proxy. The Docker Compose
example binds its port to loopback by default. Do not expose the plain HTTP
listener directly to the public internet.

## Run locally

    python -m decentralization.node --host 127.0.0.1 --port 18444

Configuration can be supplied through CLI arguments or environment variables:
`MICROCOIN_HOST`, `MICROCOIN_PORT`, `MICROCOIN_DATABASE`,
`MICROCOIN_SEED`, `MICROCOIN_GOSSIP_INTERVAL`, and
`MICROCOIN_ADVERTISE_URL`. Set the advertised URL to this node's externally
reachable HTTPS origin so peers can discover and contact it. Leave it empty for
local-only nodes. The Docker Compose port is loopback-only by default; configure
a public reverse proxy and DNS before setting an advertised URL.

## Container deployment

    cp .env.example .env
    # Edit .env and verify the seed endpoint is a Microcoin peer.
    docker compose up -d --build
    docker compose logs -f microcoin-node

Persistent SQLite data is stored in the `microcoin-data` volume. The container
runs as a non-root user, drops Linux capabilities, uses a read-only root
filesystem, and publishes only to `127.0.0.1:18444`. Put Caddy or another
maintained TLS reverse proxy in front if remote access is needed. Example
configuration: `deploy/Caddyfile.example`.

## Linux systemd deployment

Install the repository under `/opt/microcoin`, create a dedicated `microcoin`
system user, install the unit from `deploy/microcoin-node.service`, then run:

    sudo systemctl daemon-reload
    sudo systemctl enable --now microcoin-node
    sudo systemctl status microcoin-node

Adjust the unit's paths and seed URL for the host. Keep the SQLite directory
writable only by the service account.

## Validation

Run:

    python -m compileall -q decentralization tests
    python -m unittest discover -s tests -v

GitHub Actions runs these checks on pushes and pull requests for Python 3.11,
3.12, and 3.13.

## Important limitations before any real deployment

This is operational scaffolding for a development/test network, not a
production-ready blockchain. In particular it still lacks:

- transaction format, validation, mempool, fees, and replay protection;
- private-key generation/storage, signing, wallet recovery, and script rules;
- block rewards, issuance schedule, and transaction state database;
- median-time-past, bounded future timestamps, and a robust retarget window;
- peer identity/authentication, Sybil resistance, peer scoring, and robust
  abuse/rate controls;
- bounded/incremental header synchronization and scalable chain storage;
- protocol/version upgrade rules, independent security review, fuzzing,
  interoperability vectors, and disaster-recovery procedures.

The seed URL is only a bootstrap hint. It must run the same protocol and is not
a trusted consensus authority. Do not use this prototype to store keys or
handle funds. The consensus rules are not frozen; changing them after a live
network starts would require an explicit protocol upgrade plan.
