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
ALLOWED_MODES = frozenset({"live_state", "hybrid", "narrative"})
ACTIVE_CORE_NAMESPACES = frozenset(
    {"browser", "clipboard", "window", "ai_chat", "voice", "vault", "notes.manual"}
)
CANONICAL_NEW_FIELDS = (
    "id",
    "name",
    "version",
    "author",
    "description",
    "disclaimer",
    "source_namespace",
    "icon",
    "default_privacy",
    "ui_views",
    "platforms",
    "repository",
    "download_url",
    "sha256",
    "consumption_mode",
    "schema_version",
    "max_body_chars",
    "rate_cap_per_sync",
    "default_ttl_hours",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def semver(raw):
    require(isinstance(raw, str) and re.fullmatch(r"\d+\.\d+\.\d+", raw), "Use a stable x.y.z version")
    return tuple(map(int, raw.split(".")))


def _trusted_github_base(url, label):
    require(isinstance(url, str), f"{label}: invalid URL")
    base = url.rstrip("/")
    parts = urllib.parse.urlsplit(base)
    require(
        parts.scheme == "https"
        and parts.netloc == "github.com"
        and not parts.query
        and not parts.fragment
        and re.fullmatch(r"/[\w.-]+/[\w.-]+", parts.path),
        f"{label}: untrusted release base",
    )
    return base


def _release_base_from_download_url(download_url, pid):
    require(isinstance(download_url, str) and "/releases/download/" in download_url, f"{pid}: incorrect release URL")
    return _trusted_github_base(download_url.split("/releases/download/")[0], pid)


def _validate_archive_and_manifest(pid, version, entry, directory):
    filename = f"{pid}-v{version}.rmplugin"
    package = directory / filename
    require(
        package.is_file() and not package.is_symlink() and package.stat().st_size <= MAX_ARCHIVE,
        f"{pid}: missing or unsafe archive",
    )
    require(
        isinstance(entry.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]),
        f"{pid}: invalid SHA-256",
    )
    require(hashlib.sha256(package.read_bytes()).hexdigest() == entry["sha256"], f"{pid}: SHA-256 mismatch")
    with zipfile.ZipFile(package) as archive:
        names = set()
        size = 0
        for info in archive.infolist():
            name = info.filename
            size += info.file_size
            require(
                size <= MAX_ARCHIVE
                and not name.startswith("/")
                and "\\" not in name
                and ".." not in Path(name).parts
                and ":" not in name
                and name.casefold() not in names
                and not stat.S_ISLNK(info.external_attr >> 16),
                f"{pid}: unsafe archive member",
            )
            names.add(name.casefold())
        require(archive.testzip() is None, f"{pid}: damaged archive")
        manifest = json.loads(archive.read("manifest.json"))
    for key in (
        "id",
        "version",
        "name",
        "source_namespace",
        "default_privacy",
        "description",
        "disclaimer",
        "icon",
        "platforms",
        "ui_views",
        "author",
        "consumption_mode",
    ):
        require(entry.get(key) == manifest.get(key) and entry.get(key), f"{pid}: mismatched {key}")
    require(manifest.get("schema_version") == 2, f"{pid}: expected manifest v2")
    require(
        manifest["source_namespace"] not in ACTIVE_CORE_NAMESPACES,
        f"{pid}: conflicts with active core namespace '{manifest['source_namespace']}'",
    )
    require(manifest["consumption_mode"] in ALLOWED_MODES, f"{pid}: invalid mode")
    for key, low, high in (("max_body_chars", 512, 2 * 1024 * 1024), ("rate_cap_per_sync", 10, 10000)):
        value = manifest[key]
        require(type(value) is int and low <= value <= high, f"{pid}: bad {key}")
    if manifest["consumption_mode"] != "narrative":
        ttl = manifest.get("default_ttl_hours")
        require(type(ttl) is int and 1 <= ttl <= 2160, f"{pid}: missing TTL")
    for key in ("schema_version", "max_body_chars", "rate_cap_per_sync", "default_ttl_hours"):
        if key in entry:
            require(entry[key] == manifest.get(key), f"{pid}: inconsistent {key}")
    return manifest


def checked_entry(old, entry, directory):
    pid, version = entry["id"], entry["version"]
    require(old["id"] == pid and re.fullmatch(r"[a-z0-9][a-z0-9_.-]{1,63}", pid), "ID mismatch")
    require(old["source_namespace"] == entry["source_namespace"], f"{pid}: namespace changed")
    require(semver(version) > semver(old["version"]), f"{pid}: version must advance")
    filename = f"{pid}-v{version}.rmplugin"
    base = _release_base_from_download_url(old["download_url"], pid)
    require(
        entry["download_url"] == f"{base}/releases/download/v{version}/{filename}",
        f"{pid}: incorrect release URL",
    )
    require(entry["repository"] == old["repository"], f"{pid}: unexpected repository")
    manifest = _validate_archive_and_manifest(pid, version, entry, directory)
    candidate = {**old, **entry}
    for key in ("schema_version", "max_body_chars", "rate_cap_per_sync", "default_ttl_hours"):
        candidate.pop(key, None)
        if manifest.get(key) is not None:
            candidate[key] = manifest[key]
    return candidate


def checked_new_entry(entry, directory, trusted_bases):
    pid = entry.get("id")
    version = entry.get("version")
    require(isinstance(pid, str) and re.fullmatch(r"[a-z0-9][a-z0-9_.-]{1,63}", pid), f"Invalid ID: {pid}")
    semver(version)
    filename = f"{pid}-v{version}.rmplugin"
    base = _release_base_from_download_url(entry.get("download_url"), pid)
    require(base in trusted_bases, f"{pid}: untrusted release base '{base}'")
    require(
        entry["download_url"] == f"{base}/releases/download/v{version}/{filename}",
        f"{pid}: incorrect release URL",
    )
    manifest = _validate_archive_and_manifest(pid, version, entry, directory)
    manifest_repo = str(manifest.get("repository") or "").rstrip("/")
    require(manifest_repo == base, f"{pid}: manifest repository mismatch")
    repo_url = str(entry.get("repository") or "").rstrip("/")
    allowed_repos = {base, f"{base}/tree/main/plugins/{pid}"}
    require(repo_url in allowed_repos, f"{pid}: unexpected repository '{repo_url}'")
    if repo_url != base and manifest.get("homepage"):
        require(str(manifest["homepage"]).rstrip("/") == repo_url, f"{pid}: homepage/repository mismatch")

    merged = dict(entry)
    for key in ("schema_version", "max_body_chars", "rate_cap_per_sync", "default_ttl_hours"):
        merged.pop(key, None)
        if manifest.get(key) is not None:
            merged[key] = manifest[key]
    candidate = {}
    for key in CANONICAL_NEW_FIELDS:
        if key in merged and merged[key] is not None:
            candidate[key] = merged[key]
    return candidate


def prepare(indexes, destination, *, live=LIVE, timestamp=None, allow_new=False, trusted_repos=None):
    require(destination.resolve() != live.resolve() and not destination.is_symlink(), "Refusing to edit live catalog")
    catalog = json.loads(live.read_text(encoding="utf-8"))
    old = {p["id"]: p for p in catalog["plugins"]}
    require(len(old) == len(catalog["plugins"]), "Duplicate ID in current catalog")

    trusted_bases = {
        _release_base_from_download_url(item["download_url"], pid)
        for pid, item in old.items()
        if item.get("download_url")
    }
    for repo in trusted_repos or ():
        trusted_bases.add(_trusted_github_base(repo, "trusted_repo"))

    changed = {}
    added = {}
    for index in indexes:
        items = json.loads(index.read_text(encoding="utf-8"))
        for entry in items if isinstance(items, list) else [items]:
            pid = entry["id"]
            if pid in old:
                require(pid not in changed, f"Unknown or duplicate ID: {pid}")
                changed[pid] = checked_entry(old[pid], entry, index.parent)
            else:
                require(allow_new and pid not in added, f"Unknown or duplicate ID: {pid}")
                added[pid] = checked_new_entry(entry, index.parent, trusted_bases)

    all_updates = {**changed, **added}
    require(all_updates, "Missing release entries")
    final_plugins = [changed.get(pid, item) for pid, item in old.items()] + [
        added[pid] for pid in sorted(added)
    ]

    seen_namespaces = {}
    for item in final_plugins:
        ns = str(item.get("source_namespace") or "").strip()
        if not ns:
            continue
        require(
            ns not in seen_namespaces,
            f"Duplicate source_namespace '{ns}': {seen_namespaces.get(ns)} and {item.get('id')}",
        )
        seen_namespaces[ns] = item.get("id")

    catalog["plugins"] = final_plugins
    catalog["updated_at"] = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return all_updates


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("indexes", type=Path, nargs="+")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--live", type=Path, default=LIVE)
    parser.add_argument(
        "--allow-new",
        action="store_true",
        help="Allow admitting new schema_version=2 plugins from trusted release repositories",
    )
    parser.add_argument(
        "--trusted-repo",
        action="append",
        default=[],
        help="Additional trusted https://github.com/<owner>/<repo> base for --allow-new",
    )
    args = parser.parse_args()
    for key, record in prepare(
        args.indexes,
        args.output,
        live=args.live,
        allow_new=args.allow_new,
        trusted_repos=args.trusted_repo,
    ).items():
        print(key, record["version"], record["consumption_mode"], record["sha256"])
    print("Offline checks only. Verify published HTTPS assets and hashes before promoting this catalog.")
