from __future__ import annotations

import hashlib


def recpart_to_gid(recpart: str) -> int:
    """Stable positive int from RECPart (SHA-256 → uint53).

    53 bits keeps the value exactly representable in Excel float cells.
    """
    text = recpart.strip()
    if not text:
        raise ValueError("Empty RECPart")
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") & ((1 << 53) - 1)


def assert_no_gid_collisions(recpart_to_id: dict[str, int]) -> None:
    inverse: dict[int, str] = {}
    for recpart, gid in recpart_to_id.items():
        prev = inverse.get(gid)
        if prev is not None and prev != recpart:
            raise ValueError(f"gid hash collision: {prev!r} and {recpart!r} → {gid}")
        inverse[gid] = recpart
