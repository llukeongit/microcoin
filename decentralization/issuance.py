"""Microcoin testnet issuance policy.

Amounts are integer satoshis (100,000,000 units per MC). This module defines
subsidy arithmetic only; a full block/UTXO validator must enforce it when
constructing and validating coinbase transactions.
"""
SATOSHIS_PER_MC = 100_000_000
INITIAL_SUBSIDY = 50 * SATOSHIS_PER_MC
HALVING_INTERVAL = 210_000
MINIMUM_SUBSIDY = 1 * SATOSHIS_PER_MC


def block_subsidy(height: int) -> int:
    """Return the block subsidy in satoshis for a non-genesis block height.

    The subsidy halves every 210,000 blocks, but never falls below 1 MC.
    """
    if isinstance(height, bool) or not isinstance(height, int) or height < 1:
        raise ValueError("height must be a positive integer")
    halvings = height // HALVING_INTERVAL
    if halvings >= 64:
        return MINIMUM_SUBSIDY
    return max(MINIMUM_SUBSIDY, INITIAL_SUBSIDY >> halvings)
