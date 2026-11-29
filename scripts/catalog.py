#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the catalog and build a release (index.json + ZIP).

    python3 scripts/catalog.py validate [--base origin/main]
    python3 scripts/catalog.py build OUT_DIR REVISION
"""
import argparse
from collections import defaultdict
import csv
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from catalog_schema import (FM_MIN_KHZ, FM_MAX_KHZ, FM_STEP_KHZ, ID_RE, MAX_INDEX_BYTES,
                            MAX_REGIONS, MAX_ZIP_BYTES, is_date, validate_city)
import full_snapshot

ROOT = Path(__file__).resolve().parent.parent
REGIONS = ROOT / "regions"
LEGACY_IDS = ("moskva", "yaroslavl")
CYRILLIC = str.maketrans(dict(zip(
    "абвгдеёжзийклмнопрстуфхцчшщъыьэюяă",
    "a b v g d e yo zh z i y k l m n o p r s t u f kh ts ch sh shch _ y _ e yu ya a".split(),
)))


def validate_region(path):
    return validate_city(path.read_bytes(), path.stem)


def slug(text):
    # ASCII names can be used as app IDs and GitHub release asset names.
    return re.sub("[^a-z0-9]+", "-", text.lower().translate(CYRILLIC).replace("_", "")).strip("-")


def load_areas(path=ROOT / "sources" / "vcfm-areas.tsv"):
    by_code = {}
    ids = set()
    slugs = set()
    with path.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            code, aid, name = row["vcfmCode"], row["areaId"], row["sourceName"]
            if (not code.isascii() or not code.isdigit() or not ID_RE.fullmatch(aid)
                    or not slug(name) or code in by_code or aid in ids or slug(name) in slugs):
                raise ValueError(f"Invalid or colliding VCFM area: {row}")
            by_code[code] = (aid, name)
            ids.add(aid)
            slugs.add(slug(name))
    return by_code


def region_files(regions=REGIONS):
    return sorted(regions.rglob("*.json"))


def region_revision(raw):
    try:
        return json.loads(raw)["revision"]
    except (ValueError, KeyError, TypeError):
        return None


def check_revision_bumped(base):
    """Compare existing changed files only, including edits in the working tree."""
    errors = []
    before = subprocess.check_output(["git", "ls-tree", "-rz", base, "--", "regions"], cwd=ROOT)
    by_id = {}
    for entry in before.split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        path = Path(name.decode())
        if path.suffix == ".json":
            by_id[path.stem] = (path, meta.split()[-1].decode())
    for path in region_files():
        if path.stem not in by_id:
            continue
        old_path, oid = by_id[path.stem]
        raw = path.read_bytes()
        # Equal Git blobs include pure moves. Read history only for changed city content.
        blob = f"blob {len(raw)}\0".encode() + raw
        if hashlib.new("sha1" if len(oid) == 40 else "sha256", blob).hexdigest() != oid:
            old = subprocess.check_output(["git", "show", f"{base}:{old_path.as_posix()}"], cwd=ROOT)
            if region_revision(old) == region_revision(raw):
                errors.append(f"{path.name}: file changed but revision was not changed")
    return errors


def validate_all(base=None, regions=REGIONS):
    errors = []
    files = region_files(regions)
    valid_areas = {area for area, _ in load_areas().values()}
    if not 1 <= len(files) <= full_snapshot.MAX_CITIES:
        errors.append("invalid full catalog city count")
    if len({path.parent for path in files}) > full_snapshot.MAX_AREAS:
        errors.append("too many areas")
    seen = set()
    for path in files:
        if path.parent.parent != regions or path.parent.name not in valid_areas:
            errors.append(f"{path.relative_to(regions)}: expected a registered Latin areaId directory")
        if path.stem in seen:
            errors.append(f"duplicate region id: {path.stem}")
        seen.add(path.stem)
        errors += [f"{path.relative_to(regions)}: {e}" for e in validate_region(path)]
    missing = set(LEGACY_IDS) - seen
    if missing:
        errors.append(f"Missing legacy catalog IDs: {sorted(missing)}")
    if base:
        errors += check_revision_bumped(base)
    return errors


def write_set(out, revision, files, archive_name, loose=False):
    entries = []
    content = {}
    for path in files:
        raw = path.read_bytes()
        data = json.loads(raw)
        entries.append({"id": data["region"]["id"], "name": data["region"]["name"], "file": path.name,
                        "sha256": hashlib.sha256(raw).hexdigest(), "revision": data["revision"]})
        content[path.name] = raw
    index = {"schema": 1, "revision": revision, "regions": entries}
    content["index.json"] = (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode()
    if len(content["index.json"]) > MAX_INDEX_BYTES:
        sys.exit(f"{archive_name}: index.json is larger than {MAX_INDEX_BYTES} bytes")
    archive = out / archive_name
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for name, raw in content.items():
            z.writestr(name, raw)
            if loose:
                (out / name).write_bytes(raw)
    if archive.stat().st_size > MAX_ZIP_BYTES:
        sys.exit(f"{archive_name} is larger than {MAX_ZIP_BYTES} bytes")


def build(out, revision, regions=REGIONS, tag=None):
    if not is_date(revision):
        sys.exit("revision must be a date YYYY-MM-DD")
    errors = validate_all(regions=regions)
    if errors:
        sys.exit("\n".join(errors))
    out.mkdir(parents=True, exist_ok=True)
    files = region_files(regions)
    by_id = {path.stem: path for path in files}
    full_snapshot.build(out, revision, tag or f"v{revision}", files)
    write_set(out, revision, [by_id[rid] for rid in LEGACY_IDS], f"catalog-{revision}.zip", loose=True)
    names = dict(load_areas().values())
    areas = defaultdict(list)
    for path in files:
        city = json.loads(path.read_bytes())["region"]["name"]
        areas[path.parent.name].append((city, path))
    guide = ["# Offline catalog sets", "", "| Area | Cities (first to last) | ZIP |", "|---|---|---|"]
    for area, cities in sorted(areas.items()):
        cities.sort(key=lambda item: (item[0].casefold().replace("ё", "е"), item[1]))
        for start in range(0, len(cities), MAX_REGIONS):
            part = cities[start:start + MAX_REGIONS]
            suffix = f"-{start // MAX_REGIONS + 1}" if len(cities) > MAX_REGIONS else ""
            archive = f"catalog-{area}{suffix}-{revision}.zip"
            write_set(out, revision, [path for _, path in part], archive)
            guide.append(f"| {names[area]} | {part[0][0]} – {part[-1][0]} | [{archive}](./{archive}) |")
    (out / "areas.md").write_text("\n".join(guide) + "\n", encoding="utf-8")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate")
    v.add_argument("--base", help="git ref to compare region revisions with")
    b = sub.add_parser("build")
    b.add_argument("out", type=Path)
    b.add_argument("revision")
    b.add_argument("--tag", help="exact release tag (defaults to vREVISION)")
    verify = sub.add_parser("verify")
    verify.add_argument("pointer", type=Path)
    a = p.parse_args()
    if a.cmd == "verify":
        full_snapshot.verify(a.pointer)
        print("OK")
        return
    if a.cmd == "build":
        build(a.out, a.revision, tag=a.tag)
        return
    errors = validate_all(a.base)
    print("\n".join(errors) if errors else "OK")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        sys.exit(str(error))
