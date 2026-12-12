import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from prepare_catalog import prepare


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name).resolve()
        self.live = self.folder / "registry.json"
        self.output = self.folder / "candidate.json"
        self.index = self.folder / "entry.json"
        base = "https://github.com/example/demo"
        self.descriptor = {
            "id": "fixture", "name": "Demo", "source_namespace": "docs.example", "version": "0.2.0",
            "default_privacy": "local_only", "description": "A fixture", "disclaimer": "Synthetic",
            "repository": base, "icon": "doc", "platforms": ["darwin"], "ui_views": ["raw_stream"],
            "author": "Example", "consumption_mode": "narrative", "schema_version": 2,
            "max_body_chars": 32768, "rate_cap_per_sync": 30,
        }
        self.old = {**self.descriptor, "version": "0.1.0",
                    "download_url": base + "/releases/download/v0.1.0/fixture-v0.1.0.rmplugin"}
        self.live.write_text(json.dumps({"plugins": [self.old, {"id": "retained"}]}))
        self.archive = self.folder / "fixture-v0.2.0.rmplugin"
        self.write_archive()
        self.entry = {**self.descriptor,
                      "download_url": base + "/releases/download/v0.2.0/fixture-v0.2.0.rmplugin",
                      "sha256": hashlib.sha256(self.archive.read_bytes()).hexdigest()}
        self.index.write_text(json.dumps(self.entry))

    def write_archive(self, unsafe=False):
        with zipfile.ZipFile(self.archive, "w") as bundle:
            bundle.writestr("manifest.json", json.dumps(self.descriptor))
            if unsafe:
                bundle.writestr("../secret", "forbidden")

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

    def test_path_traversal_is_rejected_even_with_matching_hash(self):
        self.write_archive(unsafe=True)
        self.index.write_text(json.dumps({**self.entry, "sha256": hashlib.sha256(self.archive.read_bytes()).hexdigest()}))
        with self.assertRaises(ValueError):
            prepare([self.index], self.output, live=self.live)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
