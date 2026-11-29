#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh the city catalogs from Victor City's paginated radio directory."""
import argparse
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

import catalog

BASE = "https://vcfm.ru/radio/"
LISTING = BASE + "radio.php"
LEGACY_CITIES = {("77", "Москва"): "moskva", ("76", "Ярославль"): "yaroslavl"}


class ListingTable(HTMLParser):
    """Read visible cell text and source keys only inside the station table."""
    def __init__(self):
        super().__init__()
        self.inside = False
        self.cell = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table" and "sortable" in attrs.get("class", "").split():
            self.inside = True
        if not self.inside:
            return
        if tag == "tr":
            self.cells = []
            self.area = self.tx = self.city = ""
        elif tag == "td":
            self.cell = []
        elif tag == "a":
            href = attrs.get("href", "")
            if href.startswith("oblast.php?oblast="):
                self.area = href.split("=")[-1]
            elif href.startswith("gorod.php?"):
                self.city = parse_qs(urlsplit(href).query).get("gorod", [""])[0]
            elif href.startswith("tx.php?id="):
                self.tx = href.split("=")[-1]

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if not self.inside:
            return
        if tag == "td" and self.cell is not None:
            self.cells.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr":
            self.rows.append((self.cells, self.area, self.city, self.tx))
        elif tag == "table":
            self.inside = False


def fetch_page(page):
    url = LISTING if page == 1 else f"{LISTING}?page={page}"
    with urlopen(url, timeout=30) as response:
        return response.read().decode("utf-8")


def read_listing(fetch=fetch_page):
    cities = defaultdict(list)
    seen = set()
    total = None
    page = 1
    while total is None or len(seen) < total:
        html = fetch(page)
        count = re.search(r'<div class="over">\s*(\d+)\.\.(\d+)/(\d+)\s*</div>', html)
        if not count:
            raise ValueError(f"Page {page}: missing row count")
        start, end, reported = map(int, count.groups())
        table = ListingTable()
        table.feed(html)
        table.close()
        if not table.rows or table.rows[0][0][:7] != ["ст", "МГц", "Станция", "Местная", "Место", "Город", "Область"]:
            raise ValueError(f"Page {page}: unexpected station table")
        if ((total is not None and reported != total) or start != len(seen) + 1
                or not start <= end <= reported or len(table.rows) - 1 != end - start + 1):
            raise ValueError(f"Page {page}: incomplete or inconsistent pagination")
        total = reported
        for cells, area, city, tx in table.rows[1:]:
            if len(cells) < 7 or not tx.isdecimal() or tx in seen:
                raise ValueError(f"Page {page}: missing or duplicate source row {tx!r}")
            seen.add(tx)
            status, mhz, network, local = cells[:4]
            area_name = cells[6]
            if status in ("p", "i", "c"):
                continue
            if status or not mhz:
                raise ValueError(f"Page {page}: unexpected status or missing frequency in row {tx}")
            khz = Decimal(mhz.replace(",", ".")) * 1000
            if not catalog.FM_MIN_KHZ <= khz <= catalog.FM_MAX_KHZ or khz % catalog.FM_STEP_KHZ:
                continue
            if not (area.isdecimal() and area_name and city and (network or local)):
                raise ValueError(f"Page {page}: incomplete active FM row {tx}")
            cities[area, area_name, city].append((network or local, int(khz), tx))
        page += 1
    if not cities:
        raise ValueError("No active FM stations found")
    return cities


def city_file(area, city, area_ids, rid=None):
    if area not in area_ids:
        raise ValueError(f"Unregistered VCFM area {area!r}; add its permanent areaId")
    if not catalog.slug(city):
        raise ValueError(f"Unexpected city name: {city!r}")
    rid = rid or LEGACY_CITIES.get((area, city)) or f"{catalog.slug(city)}-{area}"
    return Path(area_ids[area], f"{rid}.json")


def resolve_paths(cities, old_files, area_ids):
    # VCFM's city key is its query string. If it changes, transmitter IDs in
    # existing station IDs can identify the same locality at its new source key.
    by_source = {}
    by_tx = defaultdict(set)
    for path, data in old_files.items():
        if not is_vcfm(path, data):
            continue
        query = parse_qs(urlsplit(data["source"]["url"]).query)
        if "obl" in query and "gorod" in query:
            source_key = query["obl"][0], query["gorod"][0]
            if source_key in by_source:
                raise ValueError(f"Ambiguous city source {source_key}")
            by_source[source_key] = path
        for station in data["stations"]:
            prefix = f"{path.stem}-{catalog.slug(station['name'])}-"
            tx = station["id"].removeprefix(prefix)
            if tx.isdigit() and tx != station["id"]:
                by_tx[tx].add(path)

    current = {(area, city) for area, _, city in cities}
    orphaned = {path for key, path in by_source.items() if key not in current}
    used_ids = set()
    used_sources = set()
    resolved = {}
    for key, rows in cities.items():
        area, _, city = key
        previous = by_source.get((area, city))
        if previous is None:
            matches = {path for _, _, tx in rows for path in by_tx[tx]}
            if len(matches) > 1 or matches - orphaned:
                raise ValueError(f"Ambiguous city {key}: transmitter IDs refer to {matches}")
            if matches:
                previous, = matches
            elif any(old_files[path]["region"]["name"] == city or path.parent.name == area_ids.get(area)
                     for path in orphaned):
                # No durable source key links the additions to the removals.
                # A maintainer can update the source URL on the existing ID first.
                raise ValueError(f"Cannot identify new city {key} while old cities disappear; "
                                 "reconcile the changed source keys before importing")
        dest = city_file(area, city, area_ids, previous.stem if previous else None)
        if (dest in old_files and dest != previous) or dest.stem in used_ids:
            raise ValueError(f"City ID collision at {dest}")
        if previous is not None:
            if previous in used_sources:
                raise ValueError(f"Multiple source cities match {previous}")
            used_sources.add(previous)
        used_ids.add(dest.stem)
        resolved[key] = dest, previous
    return resolved


def make_region(path, area, city, rows, old, revision):
    rid = path.stem
    previous = old.get("stations", [])
    by_pair = {(s["name"], s["frequencyKhz"]): s["id"] for s in previous}
    by_name = {s["name"]: s["id"] for s in previous}
    old_counts = Counter(s["name"] for s in previous)
    # Multiple source transmitters may carry the same station on the same city frequency.
    frequencies = {}
    for name, khz, tx in sorted(rows, key=lambda row: int(row[2])):
        frequencies.setdefault((name, khz), tx)
    new_counts = Counter(name for name, _ in frequencies)
    stations = []
    for name, khz in sorted(frequencies, key=lambda pair: (pair[1], pair[0])):
        sid = by_pair.get((name, khz))
        if sid is None and old_counts[name] == new_counts[name] == 1:
            sid = by_name[name]
        if sid is None:
            sid = f"{rid}-{catalog.slug(name)}-{frequencies[name, khz]}"
        stations.append({"id": sid, "name": name, "band": "FM", "frequencyKhz": khz})
    source = {"text": "vcfm.ru", "url": BASE + "gorod.php?" + urlencode({"gorod": city, "obl": area})}
    label = "Населённый пункт не указан" if city == "unid" else city
    data = {"schema": 1, "revision": old.get("revision", revision), "region": {"id": rid, "name": label},
            "source": source, "stations": stations}
    if data != old:
        data["revision"] = revision
    return data


def refresh(cities, directory, revision):
    # Verify the entire candidate set before replacing any checked-in data.
    old_files = {p.relative_to(directory): json.loads(p.read_bytes()) for p in directory.rglob("*.json")}
    area_ids = {code: aid for code, (aid, _) in catalog.load_areas().items()}
    paths = resolve_paths(cities, old_files, area_ids)
    changed = set()
    with TemporaryDirectory(dir=directory.parent) as tmp:
        stage = Path(tmp) / "regions"
        shutil.copytree(directory, stage)
        for key, rows in cities.items():
            area, _, city = key
            path, previous = paths[key]
            old = old_files[previous] if previous is not None else {}
            data = make_region(path, area, city, rows, old, revision)
            if data == old and previous == path:
                continue
            target = stage / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode())
            changed.add(path)
        destinations = {dest for dest, _ in paths.values()}
        removed = [path for path, data in old_files.items() if path not in destinations and is_vcfm(path, data)]
        for path in removed:
            (stage / path).unlink()
        catalog.build(Path(tmp) / "dist", revision, regions=stage)
        for path in changed:
            (directory / path).parent.mkdir(parents=True, exist_ok=True)
            (stage / path).replace(directory / path)
        for path in removed:
            (directory / path).unlink()
    return len(changed), len(removed)


def is_vcfm(path, data):
    url = data["source"]["url"]
    return (path.stem in LEGACY_CITIES.values() and url == "https://vcfm.ru/"
            or url.startswith(BASE + "gorod.php?"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default=date.today().isoformat(), help="date for changed files (YYYY-MM-DD)")
    args = parser.parse_args()
    if not catalog.is_date(args.revision):
        parser.error("revision must be a date YYYY-MM-DD")
    try:
        cities = read_listing()
        changed, removed = refresh(cities, catalog.REGIONS, args.revision)
    except (OSError, ValueError, ArithmeticError) as error:
        sys.exit(str(error))
    print(f"{len(cities)} cities, {sum(map(len, cities.values()))} stations. Updated {changed}, removed {removed}.")


if __name__ == "__main__":
    main()
