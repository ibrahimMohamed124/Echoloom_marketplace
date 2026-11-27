"""Small, dependency-free Solana address and PDA primitives."""

import hashlib

ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
ALPHABET_INDEX = {character: index for index, character in enumerate(ALPHABET)}
PDA_MARKER = b"ProgramDerivedAddress"
ED25519_P = 2**255 - 19
ED25519_D = (-121665 * pow(121666, ED25519_P - 2, ED25519_P)) % ED25519_P


def b58decode(value: str) -> bytes:
    if not value or any(character not in ALPHABET_INDEX for character in value):
        raise ValueError("Invalid base58 value.")
    number = 0
    for character in value:
        number = number * 58 + ALPHABET_INDEX[character]
    body = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    return b"\0" * (len(value) - len(value.lstrip("1"))) + body


def b58encode(value: bytes) -> str:
    zeros = len(value) - len(value.lstrip(b"\0"))
    number = int.from_bytes(value, "big")
    result = ""
    while number:
        number, remainder = divmod(number, 58)
        result = ALPHABET[remainder] + result
    return "1" * zeros + result


def pubkey_bytes(value: str) -> bytes:
    decoded = b58decode(value)
    if len(decoded) != 32 or b58encode(decoded) != value:
        raise ValueError("Public key must be canonical base58 encoding of 32 bytes.")
    return decoded


def _is_ed25519_point(encoded: bytes) -> bool:
    compressed = int.from_bytes(encoded, "little")
    y = compressed & ((1 << 255) - 1)
    if y >= ED25519_P:
        return False
    y_squared = y * y % ED25519_P
    denominator = (ED25519_D * y_squared + 1) % ED25519_P
    if denominator == 0:
        return False
    x_squared = (y_squared - 1) * pow(denominator, ED25519_P - 2, ED25519_P)
    return pow(x_squared % ED25519_P, (ED25519_P - 1) // 2, ED25519_P) in (0, 1)


def create_program_address(seeds: list[bytes], program_id: str) -> bytes:
    if len(seeds) > 16 or any(len(seed) > 32 for seed in seeds):
        raise ValueError("PDA seed limits exceeded.")
    digest = hashlib.sha256(b"".join(seeds) + pubkey_bytes(program_id) + PDA_MARKER).digest()
    if _is_ed25519_point(digest):
        raise ValueError("PDA candidate is on the Ed25519 curve.")
    return digest


def find_program_address(seeds: list[bytes], program_id: str) -> tuple[str, int]:
    if len(seeds) >= 16:
        raise ValueError("PDA seed limits exceeded.")
    for bump in range(255, -1, -1):
        try:
            address = create_program_address([*seeds, bytes([bump])], program_id)
            return b58encode(address), bump
        except ValueError as exc:
            if str(exc) != "PDA candidate is on the Ed25519 curve.":
                raise
    raise ValueError("Unable to derive a viable program address.")


def associated_token_address(owner: str, mint: str, token_program: str) -> str:
    associated_program = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"
    address, _ = find_program_address(
        [pubkey_bytes(owner), pubkey_bytes(token_program), pubkey_bytes(mint)],
        associated_program,
    )
    return address
