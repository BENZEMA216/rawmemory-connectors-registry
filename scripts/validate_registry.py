#!/usr/bin/env python3
"""Validate a Raw Memory community registry catalog (schema, namespaces, v2 contract, optional HTTPS SHA-256)."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

DEFAULT_CATALOG = Path(__file__).resolve().parents[1] / "registry.json"
ALLOWED_MODES = frozenset({"live_state", "hybrid", "narrative"})
ACTIVE_CORE_NAMESPACES = frozenset(
    {"browser", "clipboard", "window", "ai_chat", "voice", "vault", "notes.manual"}
)
REQUIRED_FIELDS = (
    "name",
    "version",
    "author",
    "description",
    "disclaimer",
    "source_namespace",
    "repository",
    "download_url",
    "sha256",
)


def validate_catalog(data: Dict[str, Any], *, verify_remote: bool = False, timeout_s: float = 30.0) -> List[str]:
    if data.get("schema_version") != 1:
        raise ValueError("schema_version must be 1")
    plugins = data.get("plugins")
    if not isinstance(plugins, list) or not plugins:
        raise ValueError("plugins must be a non-empty array")

    seen_ids = set()
    seen_namespaces: Dict[str, str] = {}
    summaries: List[str] = []

    for p in plugins:
        if not isinstance(p, dict):
            raise ValueError("Each plugin entry must be an object")
        pid = str(p.get("id") or "")
        if not re.match(r"^[a-z0-9][a-z0-9._-]{1,63}$", pid):
            raise ValueError(f"Invalid id: {pid}")
        if pid in seen_ids:
            raise ValueError(f"Duplicate plugin id: {pid}")
        seen_ids.add(pid)

        for req in REQUIRED_FIELDS:
            if not str(p.get(req) or "").strip():
                raise ValueError(f"{pid}: missing required field '{req}'")

        version = str(p["version"]).strip()
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise ValueError(f"{pid}: invalid semver '{version}'")

        ns = str(p["source_namespace"]).strip()
        if ns in ACTIVE_CORE_NAMESPACES:
            raise ValueError(f"{pid}: conflicts with active core namespace '{ns}'")
        if ns in seen_namespaces:
            raise ValueError(f"{pid}: duplicate source_namespace '{ns}' (already claimed by {seen_namespaces[ns]})")
        seen_namespaces[ns] = pid

        sha = str(p["sha256"]).strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError(f"{pid}: invalid sha256 '{sha}'")

        url = str(p["download_url"]).strip()
        if not (url.startswith("https://") and url.endswith((".rmplugin", ".zip"))):
            raise ValueError(f"{pid}: invalid download_url '{url}'")

        ver_tuple = tuple(int(part) for part in version.split("."))
        if p.get("schema_version") == 2 or ver_tuple >= (0, 2, 0):
            if p.get("schema_version") != 2:
                raise ValueError(f"{pid}: v0.2+ entry must declare schema_version=2")
            mode = str(p.get("consumption_mode") or "").strip()
            if mode not in ALLOWED_MODES:
                raise ValueError(f"{pid}: invalid consumption_mode '{mode}'")
            for key, low, high in (("max_body_chars", 512, 2 * 1024 * 1024), ("rate_cap_per_sync", 10, 10000)):
                value = p.get(key)
                if type(value) is not int or not low <= value <= high:
                    raise ValueError(f"{pid}: invalid {key} '{value}'")
            if mode != "narrative":
                ttl = p.get("default_ttl_hours")
                if type(ttl) is not int or not 1 <= ttl <= 2160:
                    raise ValueError(f"{pid}: consumption_mode '{mode}' requires integer default_ttl_hours in [1, 2160]")

        if verify_remote:
            req_obj = urllib.request.Request(url, headers={"User-Agent": "RawMemory-Registry-CI/1.0"})
            with urllib.request.urlopen(req_obj, timeout=timeout_s) as resp:
                raw = resp.read()
            actual = hashlib.sha256(raw).hexdigest()
            if actual != sha:
                raise ValueError(f"{pid}: sha256 mismatch (expected {sha}, actual {actual})")
            summaries.append(f"OK: {pid} v{version} ({ns}, {len(raw)} bytes, sha256 verified)")
        else:
            summaries.append(f"OK (offline): {pid} v{version} ({ns}, sha256={sha[:16]}...)")

    return summaries


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument(
        "--verify-remote",
        action="store_true",
        help="Download every HTTPS asset and verify exact SHA-256 match",
    )
    args = parser.parse_args()
    data = json.loads(args.catalog.read_text(encoding="utf-8"))
    try:
        for line in validate_catalog(data, verify_remote=args.verify_remote):
            print(line)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
