#!/usr/bin/env python3
"""Prepare a local review catalog from verified release bytes. Never modifies registry.json."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import urllib.parse
import zipfile
from datetime import datetime, timezone
from pathlib import Path

LIVE = Path(__file__).resolve().parents[1] / "registry.json"
MAX_ARCHIVE = 64 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def semver(raw):
    require(isinstance(raw, str) and re.fullmatch(r"\d+\.\d+\.\d+", raw), "Use a stable x.y.z version")
    return tuple(map(int, raw.split(".")))


def checked_entry(old, entry, directory):
    pid, version = entry["id"], entry["version"]
    require(old["id"] == pid and re.fullmatch(r"[a-z0-9][a-z0-9_.-]{1,63}", pid), "ID mismatch")
    require(old["source_namespace"] == entry["source_namespace"], f"{pid}: namespace changed")
    require(semver(version) > semver(old["version"]), f"{pid}: version must advance")
    filename = f"{pid}-v{version}.rmplugin"
    base = old["download_url"].split("/releases/download/")[0]
    parts = urllib.parse.urlsplit(base)
    require(parts.scheme == "https" and parts.netloc == "github.com"
            and re.fullmatch(r"/[\w.-]+/[\w.-]+", parts.path), f"{pid}: untrusted release base")
    require(entry["download_url"] == f"{base}/releases/download/v{version}/{filename}",
            f"{pid}: incorrect release URL")
    require(entry["repository"] == old["repository"], f"{pid}: unexpected repository")
    package = directory / filename
    require(package.is_file() and not package.is_symlink() and package.stat().st_size <= MAX_ARCHIVE,
            f"{pid}: missing or unsafe archive")
    require(hashlib.sha256(package.read_bytes()).hexdigest() == entry["sha256"], f"{pid}: SHA-256 mismatch")
    with zipfile.ZipFile(package) as archive:
        names = set()
        size = 0
        for info in archive.infolist():
            name = info.filename
            size += info.file_size
            require(size <= MAX_ARCHIVE and not name.startswith("/") and "\\" not in name
                    and ".." not in Path(name).parts and ":" not in name
                    and name.casefold() not in names and not stat.S_ISLNK(info.external_attr >> 16),
                    f"{pid}: unsafe archive member")
            names.add(name.casefold())
        require(archive.testzip() is None, f"{pid}: damaged archive")
        manifest = json.loads(archive.read("manifest.json"))
    for key in ("id", "version", "name", "source_namespace", "default_privacy", "description",
                "disclaimer", "icon", "platforms", "ui_views", "author", "consumption_mode"):
        require(entry.get(key) == manifest.get(key) and entry.get(key), f"{pid}: mismatched {key}")
    require(manifest.get("schema_version") == 2, f"{pid}: expected manifest v2")
    require(manifest["consumption_mode"] in {"live_state", "hybrid", "narrative"}, f"{pid}: invalid mode")
    for key, low, high in (("max_body_chars", 512, 262144), ("rate_cap_per_sync", 10, 10000)):
        value = manifest[key]
        require(type(value) is int and low <= value <= high, f"{pid}: bad {key}")
    if manifest["consumption_mode"] != "narrative":
        ttl = manifest.get("default_ttl_hours")
        require(type(ttl) is int and 1 <= ttl <= 2160, f"{pid}: missing TTL")
    candidate = {**old, **entry}
    for key in ("schema_version", "max_body_chars", "rate_cap_per_sync", "default_ttl_hours"):
        if key in entry:
            require(entry[key] == manifest.get(key), f"{pid}: inconsistent {key}")
        candidate.pop(key, None)
        if manifest.get(key) is not None:
            candidate[key] = manifest[key]
    return candidate


def prepare(indexes, destination, *, live=LIVE, timestamp=None):
    require(destination.resolve() != live.resolve() and not destination.is_symlink(), "Refusing to edit live catalog")
    catalog = json.loads(live.read_text(encoding="utf-8"))
    old = {p["id"]: p for p in catalog["plugins"]}
    require(len(old) == len(catalog["plugins"]), "Duplicate ID in current catalog")
    changed = {}
    for index in indexes:
        items = json.loads(index.read_text(encoding="utf-8"))
        for entry in items if isinstance(items, list) else [items]:
            pid = entry["id"]
            require(pid in old and pid not in changed, f"Unknown or duplicate ID: {pid}")
            changed[pid] = checked_entry(old[pid], entry, index.parent)
    require(changed, "Missing release entries")
    catalog["plugins"] = [changed.get(pid, item) for pid, item in old.items()]
    catalog["updated_at"] = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return changed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("indexes", type=Path, nargs="+")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    for key, record in prepare(args.indexes, args.output).items():
        print(key, record["version"], record["consumption_mode"], record["sha256"])
    print("Offline checks only. Verify published HTTPS assets and hashes before promoting this catalog.")
