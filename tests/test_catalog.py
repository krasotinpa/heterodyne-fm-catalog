# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import catalog  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class Fixtures(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(catalog.validate_region(FIXTURES / "valid" / "test.json"), [])

    def test_each_invalid_case_is_rejected(self):
        cases = sorted((FIXTURES / "invalid").iterdir())
        self.assertGreater(len(cases), 10)
        for case in cases:
            with self.subTest(case.name):
                self.assertTrue(catalog.validate_region(case / "test.json"))


class Repository(unittest.TestCase):
    def test_region_files_are_valid(self):
        self.assertEqual(catalog.validate_all(), [])

    def test_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            catalog.build(out, "2026-10-28")
            index = json.loads((out / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["revision"], "2026-10-28")
            for r in index["regions"]:
                self.assertEqual(hashlib.sha256((out / r["file"]).read_bytes()).hexdigest(), r["sha256"])
            with zipfile.ZipFile(out / "catalog-2026-10-28.zip") as z:
                self.assertEqual(sorted(z.namelist()), sorted(["index.json"] + [r["file"] for r in index["regions"]]))

    def test_area_archives_cover_every_city_once(self):
        files = {p.name: p for p in catalog.region_files()}
        areas = {p.parent.name for p in files.values() if p.parent != catalog.REGIONS}
        areas.update(catalog.DEFAULT_AREAS.values())
        seen = set()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            catalog.build(out, "2026-10-28")
            for area in areas:
                archives = sorted(out.glob(f"catalog-{catalog.slug(area)}-*.zip"))
                self.assertTrue(archives, area)
                for archive in archives:
                    with zipfile.ZipFile(archive) as z:
                        self.assertIsNone(z.testzip())
                        index = json.loads(z.read("index.json"))
                        self.assertLessEqual(len(index["regions"]), catalog.MAX_REGIONS)
                        self.assertEqual(sorted(z.namelist()), sorted(["index.json"] + [
                            r["file"] for r in index["regions"]]))
                        for r in index["regions"]:
                            name = r["file"]
                            path = files[name]
                            self.assertEqual(catalog.DEFAULT_AREAS.get(path.stem, path.parent.name), area)
                            self.assertNotIn(name, seen)
                            self.assertEqual(z.read(name), path.read_bytes())
                            self.assertEqual(r["sha256"], hashlib.sha256(z.read(name)).hexdigest())
                            seen.add(name)
        self.assertEqual(seen, {p.name for p in files.values()
                                if p.parent != catalog.REGIONS or p.stem in catalog.DEFAULT_AREAS})


if __name__ == "__main__":
    unittest.main()
