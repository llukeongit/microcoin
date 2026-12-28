# Microcoin

Microcoin is an independent cryptocurrency project based on a fork of the Duino-Coin server code.

## Consensus hashing

The server's current mining-job hashes and generated transaction/block identifiers use **BLAKE2s-256** (32-byte digest, lowercase hexadecimal encoding). The mining protocol identifier is `MICROCOIN-BLAKE2S-256`.

## Development status

This repository currently contains the server fork only. An independent miner, wallet software, peer-to-peer networking, and independently validated consensus have not yet been implemented. The current server remains centralized and must not be treated as a decentralized production network.

A fresh database/chain is required to start a clean Microcoin chain with the new genesis hash. Existing Duino-Coin databases contain legacy SHA-1 chain data and are not automatically migrated.

## Scope

This repository is an early development codebase. Consensus rules, peer discovery, transaction validation, wallet software, and miner software still need to be specified and implemented.
