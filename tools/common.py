"""What every reader of an official text shares: the namespace, failures, hashes and the JSON we write."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

NS = "https://github.com/cocreiamo/compliance/ns"


class Failure(Exception):
    """Something the reader must fix, not a bug."""


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def verify(path: Path, expected: str) -> bytes:
    """The bytes of a source, if they are the ones source.json names."""
    content = path.read_bytes()
    if (digest := sha256(content)) != expected:
        raise Failure(f"{path.name} has SHA-256 {digest}, but source.json says {expected}")
    return content


def difference(official: list[str], ours: list[str]) -> str:
    at = next((i for i, (a, b) in enumerate(zip(official, ours)) if a != b), min(len(official), len(ours)))
    return f"official {official[max(at - 4, 0):at + 8]} catalog {ours[max(at - 4, 0):at + 8]}"


def write(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"
