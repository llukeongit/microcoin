"""Bitcoin-compatible SegWit Bech32/Bech32m codec for Microcoin.

The canonical human-readable prefix is lowercase "mc" for checksum
calculation. Addresses are rendered uppercase as "MC1...".
This module encodes/decodes witness programs; it does not manage keys.
"""
from __future__ import annotations

CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
CHARSET_REV = {char: index for index, char in enumerate(CHARSET)}
HRP = "mc"
BECH32_CONST = 1
BECH32M_CONST = 0x2BC830A3


class AddressError(ValueError):
    """Raised when a Microcoin address is malformed or invalid."""


def _polymod(values):
    generators = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    checksum = 1
    for value in values:
        top = checksum >> 25
        checksum = ((checksum & 0x1FFFFFF) << 5) ^ value
        for index, generator in enumerate(generators):
            if (top >> index) & 1:
                checksum ^= generator
    return checksum


def _hrp_expand(hrp):
    return [ord(char) >> 5 for char in hrp] + [0] + [ord(char) & 31 for char in hrp]


def _checksum(hrp, data, constant):
    values = _hrp_expand(hrp) + data
    residue = _polymod(values + [0] * 6) ^ constant
    return [(residue >> (5 * (5 - index))) & 31 for index in range(6)]


def _convertbits(data, from_bits, to_bits, pad):
    accumulator = 0
    bits = 0
    result = []
    max_value = (1 << to_bits) - 1
    max_accumulator = (1 << (from_bits + to_bits - 1)) - 1
    for value in data:
        if value < 0 or value >> from_bits:
            raise AddressError("data value exceeds bit width")
        accumulator = ((accumulator << from_bits) | value) & max_accumulator
        bits += from_bits
        while bits >= to_bits:
            bits -= to_bits
            result.append((accumulator >> bits) & max_value)
    if pad:
        if bits:
            result.append((accumulator << (to_bits - bits)) & max_value)
    elif bits >= from_bits or ((accumulator << (to_bits - bits)) & max_value):
        raise AddressError("invalid bit conversion padding")
    return result


def encode_address(witness_program: bytes, witness_version: int = 0) -> str:
    """Encode a witness program as an uppercase MC1 Bech32/Bech32m address."""
    if not isinstance(witness_program, (bytes, bytearray)):
        raise AddressError("witness program must be bytes")
    if not isinstance(witness_version, int) or isinstance(witness_version, bool) or not 0 <= witness_version <= 16:
        raise AddressError("witness version must be between 0 and 16")
    size = len(witness_program)
    if not 2 <= size <= 40:
        raise AddressError("witness program must be 2..40 bytes")
    if witness_version == 0 and size not in (20, 32):
        raise AddressError("version 0 witness program must be 20 or 32 bytes")
    data = [witness_version] + _convertbits(witness_program, 8, 5, True)
    constant = BECH32_CONST if witness_version == 0 else BECH32M_CONST
    combined = data + _checksum(HRP, data, constant)
    return (HRP + "1" + "".join(CHARSET[value] for value in combined)).upper()


def decode_address(address: str):
    """Decode an MC1 address into (witness_version, witness_program)."""
    if not isinstance(address, str) or not address or len(address) > 90:
        raise AddressError("address length is invalid")
    if address.lower() != address and address.upper() != address:
        raise AddressError("mixed-case address is not allowed")
    value = address.lower()
    separator = value.rfind("1")
    if separator < 1 or separator + 7 > len(value):
        raise AddressError("address separator or checksum is invalid")
    hrp = value[:separator]
    if hrp != HRP:
        raise AddressError("address must use the MC prefix")
    try:
        data = [CHARSET_REV[char] for char in value[separator + 1:]]
    except KeyError as exc:
        raise AddressError("address contains an invalid character") from exc
    if len(data) < 7:
        raise AddressError("address data is too short")
    payload, checksum = data[:-6], data[-6:]
    if not payload:
        raise AddressError("missing witness version")
    version = payload[0]
    if version > 16:
        raise AddressError("invalid witness version")
    residue = _polymod(_hrp_expand(hrp) + payload + checksum)
    expected = BECH32_CONST if version == 0 else BECH32M_CONST
    if residue != expected:
        raise AddressError("address checksum or encoding variant is invalid")
    program = bytes(_convertbits(payload[1:], 5, 8, False))
    if not 2 <= len(program) <= 40:
        raise AddressError("witness program must be 2..40 bytes")
    if version == 0 and len(program) not in (20, 32):
        raise AddressError("version 0 witness program must be 20 or 32 bytes")
    return version, program
