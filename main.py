"""Sandbox entrypoint for predicted-perps-week-01 (program/v1).

Archipelago Perp Carry trades live on predicted.gg through bot.py; this
network-isolated sandbox program only has to hand the house verifier a
well-formed PREDICTED.json bind receipt.  It parses and validates the
receipt before writing it out, so a malformed bind fails loudly here
instead of silently scoring zero at the deadline reading.  The output
is the original receipt bytes, unchanged.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import tempfile

HANDLE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
HEX64_PATTERN = re.compile(r"^[0-9a-f]{64}$")
EXPECTED_HANDLE = "archipelago-perp-carry"


def load_receipt(path: Path) -> tuple[bytes, dict]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    try:
        receipt = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(receipt, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return raw, receipt


def validate_receipt(receipt: dict) -> list[str]:
    problems: list[str] = []
    handle = receipt.get("handle")
    if not isinstance(handle, str) or not HANDLE_PATTERN.match(handle or ""):
        problems.append(f"handle has unexpected shape: {handle!r}")
    elif handle != EXPECTED_HANDLE:
        problems.append(f"receipt handle {handle!r} is not {EXPECTED_HANDLE!r}")
    order = receipt.get("order")
    proof = receipt.get("receipt")
    if not isinstance(order, dict):
        problems.append("missing order object")
        order = {}
    if not isinstance(proof, dict):
        problems.append("missing receipt object")
        proof = {}
    client_order_id = order.get("client_order_id", "")
    if not isinstance(client_order_id, str) or not client_order_id.startswith("mf1:"):
        problems.append("bind order id does not carry the mf1: prefix")
    if proof.get("client_order_id") != client_order_id:
        problems.append("receipt client_order_id does not match the bind order")
    if not order.get("agent_id") or order.get("agent_id") != proof.get("agent_id"):
        problems.append("order and receipt agent_id do not match")
    if proof.get("order_id") != order.get("id"):
        problems.append("receipt order_id does not match the bind order id")
    for field in ("body_hash", "commitment"):
        value = proof.get(field, "")
        if not isinstance(value, str) or not HEX64_PATTERN.match(value):
            problems.append(f"receipt {field} is not a 64-char hex digest")
    if not isinstance(proof.get("signature"), str) or not proof["signature"]:
        problems.append("receipt signature is missing")
    return problems


def write_atomically(destination: Path, payload: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=destination.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
        # mkstemp creates 0600; the grader reads outputs as another user,
        # so the published receipt must be world-readable (0644).
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, destination)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    source = bot_dir / "PREDICTED.json"
    try:
        raw, receipt = load_receipt(source)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    problems = validate_receipt(receipt)
    if problems:
        for problem in problems:
            print(f"invalid bind receipt: {problem}", file=sys.stderr)
        return 1
    try:
        write_atomically(output_dir / "PREDICTED.json", raw)
    except OSError as exc:
        print(f"could not write output receipt: {exc}", file=sys.stderr)
        return 1
    print(f"bind receipt ok: handle={receipt['handle']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
