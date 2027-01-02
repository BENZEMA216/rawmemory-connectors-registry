import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from prepare_catalog import prepare
from validate_registry import validate_catalog

REPO_ROOT = Path(__file__).resolve().parents[1]


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name).resolve()
        self.live = self.folder / "registry.json"
        self.output = self.folder / "candidate.json"
        self.index = self.folder / "entry.json"
        base = "https://github.com/example/demo"
        self.base = base
        self.descriptor = {
            "id": "fixture", "name": "Demo", "source_namespace": "docs.example", "version": "0.2.0",
            "default_privacy": "local_only", "description": "A fixture", "disclaimer": "Synthetic",
            "repository": base, "icon": "doc", "platforms": ["darwin"], "ui_views": ["raw_stream"],
            "author": "Example", "consumption_mode": "narrative", "schema_version": 2,
            "max_body_chars": 32768, "rate_cap_per_sync": 30,
        }
        self.old = {**self.descriptor, "version": "0.1.0",
                    "download_url": base + "/releases/download/v0.1.0/fixture-v0.1.0.rmplugin"}
        self.live.write_text(json.dumps({"schema_version": 1, "plugins": [self.old, {"id": "retained"}]}))
        self.archive = self.folder / "fixture-v0.2.0.rmplugin"
        self.write_archive()
        self.entry = {**self.descriptor,
                      "download_url": base + "/releases/download/v0.2.0/fixture-v0.2.0.rmplugin",
                      "sha256": hashlib.sha256(self.archive.read_bytes()).hexdigest()}
        self.index.write_text(json.dumps(self.entry))

    def write_archive(self, unsafe=False, archive_path=None, manifest=None):
        target = archive_path or self.archive
        payload = manifest if manifest is not None else self.descriptor
        with zipfile.ZipFile(target, "w") as bundle:
            bundle.writestr("manifest.json", json.dumps(payload))
            if unsafe:
                bundle.writestr("../secret", "forbidden")

    def _make_new_plugin(self, pid, namespace, *, version="0.3.0", repo_base=None, monorepo=True, schema_version=2):
        base = repo_base or self.base
        manifest = {
            "id": pid,
            "name": f"Plugin {pid}",
            "source_namespace": namespace,
            "version": version,
            "default_privacy": "local_only",
            "description": f"Description for {pid}",
            "disclaimer": "Synthetic community plugin",
            "repository": base,
            "homepage": f"{base}/tree/main/plugins/{pid}" if monorepo else base,
            "icon": "plug",
            "platforms": ["darwin", "linux"],
            "ui_views": ["raw_stream"],
            "author": "Example",
            "consumption_mode": "hybrid",
            "default_ttl_hours": 336,
            "schema_version": schema_version,
            "max_body_chars": 65536,
            "rate_cap_per_sync": 500,
        }
        archive = self.folder / f"{pid}-v{version}.rmplugin"
        self.write_archive(archive_path=archive, manifest=manifest)
        entry = {
            "id": pid,
            "name": manifest["name"],
            "version": version,
            "author": manifest["author"],
            "description": manifest["description"],
            "disclaimer": manifest["disclaimer"],
            "source_namespace": namespace,
            "icon": manifest["icon"],
            "default_privacy": manifest["default_privacy"],
            "ui_views": manifest["ui_views"],
            "platforms": manifest["platforms"],
            "repository": manifest["homepage"],
            "download_url": f"{base}/releases/download/v{version}/{pid}-v{version}.rmplugin",
            "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
            "consumption_mode": manifest["consumption_mode"],
            "schema_version": manifest["schema_version"],
            "max_body_chars": manifest["max_body_chars"],
            "rate_cap_per_sync": manifest["rate_cap_per_sync"],
            "default_ttl_hours": manifest["default_ttl_hours"],
        }
        return entry

    def test_advance_only_exact_versions_without_touching_live(self):
        original = self.live.read_bytes()
        prepare([self.index], self.output, live=self.live)
        rows = json.loads(self.output.read_text())["plugins"]
        self.assertEqual(rows, [self.entry, {"id": "retained"}])
        self.assertEqual(original, self.live.read_bytes())
        with self.assertRaises(ValueError):
            prepare([self.index], self.live, live=self.live)
        with self.assertRaises(ValueError):
            prepare([self.index, self.index], self.output, live=self.live)

    def test_mismatch_is_rejected_before_any_write(self):
        for key, val in (("sha256", "0" * 64), ("download_url", "https://example.invalid/a.rmplugin"),
                         ("source_namespace", "docs.change"), ("version", "0.1.0"), ("name", "Changed"),
                         ("max_body_chars", 50000), ("id", "unknown")):
            self.index.write_text(json.dumps({**self.entry, key: val}))
            with self.subTest(key=key), self.assertRaises(ValueError):
                prepare([self.index], self.output, live=self.live)
            self.assertFalse(self.output.exists())

    def test_long_note_limits_match_the_v2_host_and_sdk(self):
        for size in (512, 262145, 2097152):
            with self.subTest(size=size):
                manifest = dict(self.descriptor, max_body_chars=size)
                self.write_archive(manifest=manifest)
                entry = dict(self.entry, max_body_chars=size,
                             sha256=hashlib.sha256(self.archive.read_bytes()).hexdigest())
                self.index.write_text(json.dumps(entry))
                self.assertEqual(len(validate_catalog({"schema_version": 1, "plugins": [entry]})), 1)
                changed = prepare([self.index], self.output, live=self.live)
                self.assertEqual(changed["fixture"]["max_body_chars"], size)

    def test_body_limits_reject_invalid_manifest_and_catalog_values(self):
        for size in (511, 2097153, 2097152.0, "2097152", True, None):
            with self.subTest(size=size):
                self.write_archive(manifest=dict(self.descriptor, max_body_chars=size))
                entry = dict(self.entry, max_body_chars=size,
                             sha256=hashlib.sha256(self.archive.read_bytes()).hexdigest())
                self.index.write_text(json.dumps(entry))
                with self.assertRaisesRegex(ValueError, "max_body_chars"):
                    prepare([self.index], self.output, live=self.live)
                self.assertFalse(self.output.exists())
                with self.assertRaisesRegex(ValueError, "max_body_chars"):
                    validate_catalog({"schema_version": 1, "plugins": [entry]})

    def test_path_traversal_is_rejected_even_with_matching_hash(self):
        self.write_archive(unsafe=True)
        self.index.write_text(json.dumps({**self.entry, "sha256": hashlib.sha256(self.archive.read_bytes()).hexdigest()}))
        with self.assertRaises(ValueError):
            prepare([self.index], self.output, live=self.live)
        self.assertFalse(self.output.exists())

    def test_allow_new_admits_trusted_v2_and_blocks_namespace_collisions(self):
        lark_im = self._make_new_plugin("rawmemory-connector-lark-im", "im.lark")
        linear = self._make_new_plugin("rawmemory-connector-linear", "dev.linear")
        batch_index = self.folder / "batch.json"
        batch_index.write_text(json.dumps([self.entry, linear, lark_im]))

        # Default allow_new=False still fails closed on unknown IDs
        with self.assertRaises(ValueError):
            prepare([batch_index], self.output, live=self.live)
        self.assertFalse(self.output.exists())

        # Explicit allow_new=True admits both new plugins from trusted base in deterministic order
        updated = prepare([batch_index], self.output, live=self.live, allow_new=True)
        self.assertEqual(set(updated), {"fixture", "rawmemory-connector-lark-im", "rawmemory-connector-linear"})
        candidate = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(
            [p["id"] for p in candidate["plugins"]],
            ["fixture", "retained", "rawmemory-connector-lark-im", "rawmemory-connector-linear"],
        )

        # Namespace collision (e.g., legacy lark vs lark-im both claiming im.lark) MUST be rejected
        dup_ns = self._make_new_plugin("rawmemory-connector-lark", "im.lark")
        collide_index = self.folder / "collide.json"
        collide_index.write_text(json.dumps([lark_im, dup_ns]))
        out_collide = self.folder / "collide-out.json"
        with self.assertRaisesRegex(ValueError, "Duplicate source_namespace 'im.lark'"):
            prepare([collide_index], out_collide, live=self.live, allow_new=True)
        self.assertFalse(out_collide.exists())

        # Untrusted release repo MUST be rejected unless explicitly trusted
        untrusted = self._make_new_plugin(
            "rawmemory-connector-untrusted",
            "docs.untrusted",
            repo_base="https://github.com/evil/other-repo",
        )
        untrusted_index = self.folder / "untrusted.json"
        untrusted_index.write_text(json.dumps([untrusted]))
        out_untrusted = self.folder / "untrusted-out.json"
        with self.assertRaisesRegex(ValueError, "untrusted release base"):
            prepare([untrusted_index], out_untrusted, live=self.live, allow_new=True)
        self.assertFalse(out_untrusted.exists())

        # Legacy schema_version=1 plugin MUST be rejected
        legacy = self._make_new_plugin("rawmemory-connector-legacy", "docs.legacy", schema_version=1)
        legacy_index = self.folder / "legacy.json"
        legacy_index.write_text(json.dumps([legacy]))
        out_legacy = self.folder / "legacy-out.json"
        with self.assertRaisesRegex(ValueError, "expected manifest v2"):
            prepare([legacy_index], out_legacy, live=self.live, allow_new=True)
        self.assertFalse(out_legacy.exists())

    def test_validate_registry_live_and_guards(self):
        live_catalog = json.loads((REPO_ROOT / "registry.json").read_text(encoding="utf-8"))
        lines = validate_catalog(live_catalog, verify_remote=False)
        self.assertEqual(len(lines), len(live_catalog["plugins"]))

        # Duplicate source_namespace in catalog is rejected
        dup_ns = json.loads(json.dumps(live_catalog))
        clone = dict(dup_ns["plugins"][0], id="rawmemory-connector-wechat-dup")
        dup_ns["plugins"].append(clone)
        with self.assertRaisesRegex(ValueError, "duplicate source_namespace"):
            validate_catalog(dup_ns, verify_remote=False)

        # Active core namespace collision is rejected
        core_ns = json.loads(json.dumps(live_catalog))
        core_ns["plugins"][0]["source_namespace"] = "browser"
        with self.assertRaisesRegex(ValueError, "active core namespace"):
            validate_catalog(core_ns, verify_remote=False)

        # Missing default_ttl_hours for hybrid plugin is rejected
        bad_ttl = json.loads(json.dumps(live_catalog))
        github_entry = next(p for p in bad_ttl["plugins"] if p["id"] == "rawmemory-connector-github")
        github_entry.pop("default_ttl_hours", None)
        with self.assertRaisesRegex(ValueError, "default_ttl_hours"):
            validate_catalog(bad_ttl, verify_remote=False)


if __name__ == "__main__":
    unittest.main()
