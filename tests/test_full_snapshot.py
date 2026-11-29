# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import catalog
import full_snapshot as full

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "full"
DATE = "2026-11-29"
ZIP = f"catalog-full-{DATE}.zip"
CONTROL_SHA = "1b63102dd323657dd8a32310b1b83014595217b283b0ad8ac13f9e8bd466ef14"


class FullFixtures(unittest.TestCase):
    def test_control_archive_and_rebuild(self):
        control = FIXTURES / "control"
        pointer = control / "catalog-full.json"
        self.assertEqual(json.loads(pointer.read_bytes())["sha256"], CONTROL_SHA)
        self.assertEqual((control / ZIP).stat().st_size, 11455)
        rows = full.verify(pointer)["regions"]
        self.assertEqual([r["id"] for r in rows], ["moskva", "yaroslavl"])
        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(control / ZIP) as archive:
            out = Path(tmp)
            files = []
            for r in rows:
                path = out / r["file"]
                path.parent.mkdir(parents=True)
                path.write_bytes(archive.read(r["file"]))
                files.append(path)
            cities = [json.loads(p.read_bytes()) for p in files]
            self.assertEqual(sum(len(c["stations"]) for c in cities), 75)
            self.assertIn({"id": "moskva-radio-moskvy-1503", "name": "Радио Москвы", "band": "FM",
                           "frequencyKhz": 105300}, cities[0]["stations"])
            full.build(out, DATE, "v" + DATE, files, zipfile.ZIP_STORED)
            self.assertEqual((out / ZIP).read_bytes(), (control / ZIP).read_bytes())
            self.assertEqual((out / pointer.name).read_bytes(), pointer.read_bytes())

    def test_place_spellings_and_station_counts(self):
        places = FIXTURES / "places"
        rows = full.verify(places / "catalog-full.json")["regions"]
        with zipfile.ZipFile(places / ZIP) as z:
            result = {r["id"]: (r["areaId"], r["name"], len(json.loads(z.read(r["file"]))["stations"]))
                      for r in rows}
        self.assertEqual(result, {
            "pugachev-65": ("saratovskaya", "Пугачев", 1),
            "pugachyov-65": ("saratovskaya", "Пугачёв", 6),
            "krasnogvardeyskoe-1": ("adygeya", "Красногвардейское", 1),
            "krasnogvardeyskoe-29": ("stavropolskiy", "Красногвардейское", 3),
            "unid-5": ("dagestan", "Населённый пункт не указан", 1),
            "unid-26": ("krasnoyarskiy", "Населённый пункт не указан", 1),
        })

    def test_shared_negative_examples(self):
        for case in (FIXTURES / "invalid").iterdir():
            with self.subTest(case=case.name), self.assertRaises(ValueError):
                full.verify(case / "catalog-full.json")

    def test_truncated_and_changed_zip_fail_before_unpacking(self):
        control = FIXTURES / "control"
        raw = (control / ZIP).read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            shutil.copy(control / "catalog-full.json", out)
            for changed in [raw[:-1], raw[:-1] + bytes([raw[-1] ^ 1])]:
                (out / ZIP).write_bytes(changed)
                with self.assertRaisesRegex(ValueError, "ZIP size or SHA-256 mismatch"):
                    full.verify(out / "catalog-full.json")

    def test_exact_tag_filename_and_limits(self):
        control = FIXTURES / "control"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            shutil.copy(control / ZIP, out)
            path = out / "catalog-full.json"
            fields = json.loads((control / path.name).read_bytes())
            path.write_bytes(full.compact(dict(fields, tag=f"v{DATE}-2")))
            self.assertEqual(full.verify(path)["revision"], DATE)
            for changes in [dict(schema=1), dict(tag="v2026-11-28"), dict(file="../archive.zip"),
                            dict(size=True), dict(revision="2026-11-28", tag="v2026-11-28")]:
                path.write_bytes(full.compact(dict(fields, **changes)))
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    full.verify(path)
            shutil.copy(control / path.name, path)
            for name in ["MAX_POINTER_BYTES", "MAX_ZIP_BYTES", "MAX_DIRECTORY_BYTES",
                         "MAX_EXPANDED_BYTES", "MAX_REGION_BYTES", "MAX_AREAS", "MAX_CITIES"]:
                with self.subTest(limit=name), patch.object(full, name, 1), self.assertRaises(ValueError):
                    full.verify(path)

    def test_rehashed_extra_file_and_revision_mismatch(self):
        control = FIXTURES / "control"
        fields = json.loads((control / "catalog-full.json").read_bytes())
        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(control / ZIP) as source:
            out = Path(tmp)
            for change in ("extra file", "wrong path", "city revision", "directory revision", "schema"):
                with zipfile.ZipFile(out / ZIP, "w") as z:
                    for name in source.namelist():
                        raw = source.read(name)
                        if name == "directory.json":
                            d = json.loads(raw)
                            if change == "wrong path":
                                d["regions"][0]["file"] = "regions/other/moskva.json"
                            elif change == "city revision":
                                d["regions"][0]["revision"] = "2000-01-01"
                            elif change == "directory revision":
                                d["revision"] = "2000-01-01"
                            elif change == "schema":
                                d["schema"] = 1
                            raw = full.compact(d)
                        z.writestr(name, raw)
                    if change == "extra file":
                        z.writestr("extra.json", b"{}")
                raw = (out / ZIP).read_bytes()
                pointer = out / "catalog-full.json"
                pointer.write_bytes(full.compact(dict(fields, size=len(raw), sha256=full.sha(raw))))
                with self.subTest(change=change), self.assertRaises(ValueError):
                    full.verify(pointer)


class Production(unittest.TestCase):
    def test_release_sets_share_exact_city_bytes_and_include_every_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            catalog.build(out, DATE, tag=f"v{DATE}-2")
            pointer = out / "catalog-full.json"
            self.assertEqual(json.loads(pointer.read_bytes())["tag"], f"v{DATE}-2")
            directory = full.verify(pointer)
            paths = {p.stem: p for p in catalog.region_files()}
            self.assertEqual(set(directory["areas"]), {p.parent.name for p in paths.values()})
            self.assertEqual({r["id"] for r in directory["regions"]}, set(paths))
            legacy = json.loads((out / "index.json").read_bytes())
            self.assertEqual([r["id"] for r in legacy["regions"]], list(catalog.LEGACY_IDS))
            self.assertEqual(legacy["schema"], 1)
            with zipfile.ZipFile(out / ZIP) as z, zipfile.ZipFile(out / f"catalog-{DATE}.zip") as old:
                for r in directory["regions"]:
                    self.assertEqual(z.read(r["file"]), paths[r["id"]].read_bytes())
                for r in legacy["regions"]:
                    raw = paths[r["id"]].read_bytes()
                    self.assertEqual((out / r["file"]).read_bytes(), raw)
                    self.assertEqual(old.read(r["file"]), raw)
                    self.assertEqual(r["sha256"], hashlib.sha256(raw).hexdigest())
            # All numbered area ZIPs, including Yakutia parts 2 and 3, address full-directory IDs.
            for part in out.glob(f"catalog-yakutiya-*-{DATE}.zip"):
                with zipfile.ZipFile(part) as z:
                    for r in json.loads(z.read("index.json"))["regions"]:
                        self.assertEqual(paths[r["id"]].parent.name, "yakutiya")

    def test_source_folder_and_area_collisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = next(catalog.REGIONS.glob("moskva/*.json"))
            dest = root / "Москва" / data.name
            dest.parent.mkdir()
            shutil.copy(data, dest)
            self.assertTrue(catalog.validate_all(regions=root))
            for suffix in ["2\tone\tБ", "2\ttwo\tА", "1\ttwo\tБ", "2\tобласть\tБ"]:
                table = root / "areas.tsv"
                table.write_text("vcfmCode\tareaId\tsourceName\n1\tone\tА\n" + suffix + "\n")
                with self.subTest(row=suffix), self.assertRaises(ValueError):
                    catalog.load_areas(table)
