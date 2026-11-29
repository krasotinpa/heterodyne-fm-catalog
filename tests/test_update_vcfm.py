# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import update_vcfm as vcfm


def row(tx, status="", frequency="93,60", station="Бизнес FM", local=""):
    return (f"<tr><td>{status}</td><td>{frequency}</td><td>{station}</td><td>{local}</td><td></td>"
            f"<td><a href='gorod.php?gorod=Ярославль&amp;obl=76'>Яр.</a></td>"
            f"<td><a href='oblast.php?oblast=76'>Ярославская</a></td>"
            f"<td><a href='tx.php?id={tx}'>⇒</a></td></tr>")


def page(start, end, total, rows):
    columns = ["ст", "МГц", "Станция", "Местная", "Место", "Город", "Область"]
    header = "".join(f"<td>{title}</td>" for title in columns)
    return (f'<div class="over">{start}..{end}/{total}</div><table class="sortable"><tr>{header}</tr>'
            + "".join(rows) + "</table>")


class Listing(unittest.TestCase):
    def test_pagination_status_band_step_and_local_name(self):
        pages = {
            1: page(1, 4, 8, [row(1), row(2, "p"), row(3, "i"), row(4, "c")]),
            2: page(5, 8, 8, [row(5, frequency="70,19"), row(6, frequency="90,05"),
                                row(7, frequency="108,0", station="", local="A &amp; B"),
                                row(8, frequency="87,5")]),
        }
        cities = vcfm.read_listing(pages.__getitem__)
        self.assertEqual(cities, {("76", "Ярославская", "Ярославль"): [
            ("Бизнес FM", 93600, "1"), ("A & B", 108000, "7"), ("Бизнес FM", 87500, "8")]})

    def test_incomplete_repeated_or_changed_pages_fail(self):
        first = page(1, 1, 2, [row(1)])
        for second in (first, page(2, 2, 2, []), page(2, 2, 3, [row(2)]), page(2, 2, 2, [row(1)])):
            with self.subTest(second=second), self.assertRaises(ValueError):
                vcfm.read_listing({1: first, 2: second}.__getitem__)


class Update(unittest.TestCase):
    def test_repeated_update_moves_replacements_and_removals(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "regions"
            directory.mkdir()
            key = ("76", "Ярославская", "Ярославль")
            other = ("76", "Ярославская", "Рыбинск")
            rows = {key: [("Первая", 90100, "1"), ("Вторая", 90300, "2")], other: [("Маяк", 95000, "3")]}
            moscow = ("77", "Москва", "Москва")
            rows[moscow] = [("Москва FM", 92000, "5")]
            self.assertEqual(vcfm.refresh(rows, directory, "2026-01-01"), (3, 0))
            path = directory / "yaroslavskaya/yaroslavl.json"
            initial = path.read_bytes()
            self.assertEqual(vcfm.refresh(rows, directory, "2026-01-02"), (0, 0))
            self.assertEqual(path.read_bytes(), initial)
            old = json.loads(initial)["stations"]
            # A changed source row, a duplicate transmitter and a new brand on the old frequency.
            update = {key: [("Первая", 90200, "8"), ("Первая", 90200, "9"), ("Третья", 90300, "2")]}
            update[moscow] = rows[moscow]
            self.assertEqual(vcfm.refresh(update, directory, "2026-01-03"), (1, 1))
            data = json.loads(path.read_bytes())
            self.assertEqual(data["revision"], "2026-01-03")
            first, second = data["stations"]
            self.assertEqual(first["id"], old[0]["id"])
            self.assertNotEqual(second["id"], old[1]["id"])
            self.assertFalse((directory / "yaroslavskaya/rybinsk-76.json").exists())

    def test_invalid_candidate_preserves_originals(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "regions"
            directory.mkdir()
            key = ("77", "Москва", "Москва")
            other = ("76", "Ярославская", "Ярославль")
            vcfm.refresh({key: [("Маяк", 90100, "1")], other: [("FM", 90100, "2")]}, directory, "2026-01-01")
            path = directory / "moskva/moskva.json"
            original = path.read_bytes()
            with self.assertRaises(SystemExit):
                vcfm.refresh({key: [("Маяк", 10101, "1")], other: [("FM", 90100, "2")]}, directory, "2026-01-02")
            self.assertEqual(original, path.read_bytes())

    def test_source_rename_and_area_correction_keep_city_and_station_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            regions = Path(tmp) / "regions"
            regions.mkdir()
            rows = {("77", "Москва", "Москва"): [("А", 90100, "11")],
                    ("76", "Ярославская", "Ярославль"): [("Б", 90200, "22")]}
            old_key = ("76", "Ярославская", "Первый")
            rows[old_key] = [("В", 90300, "33")]
            vcfm.refresh(rows, regions, "2026-01-01")
            old_path = regions / "yaroslavskaya/pervyy-76.json"
            before = json.loads(old_path.read_bytes())
            rows["16", "Изменённая подпись VCFM", "Новый"] = rows.pop(old_key)
            self.assertEqual(vcfm.refresh(rows, regions, "2026-01-02"), (1, 1))
            new_path = regions / "tatarstan/pervyy-76.json"
            after = json.loads(new_path.read_bytes())
            self.assertEqual(after["region"], {"id": before["region"]["id"], "name": "Новый"})
            self.assertEqual(before["stations"], after["stations"])
            self.assertFalse(old_path.exists())
            self.assertEqual(vcfm.refresh(rows, regions, "2026-01-03"), (0, 0))
            rows["16", "Татарстан", "Ещё один"] = [("В", 90300, "33")]
            with self.assertRaisesRegex(ValueError, "Ambiguous city"):
                vcfm.refresh(rows, regions, "2026-01-04")
            self.assertEqual(json.loads(new_path.read_bytes()), after)
