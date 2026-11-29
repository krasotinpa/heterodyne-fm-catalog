# SPDX-License-Identifier: GPL-3.0-or-later
"""Build reproducible full snapshots and verify the same files Android receives."""
import hashlib
import io
import json
import re
import zipfile

from catalog_schema import ID_RE, MAX_REGION_BYTES, MAX_ZIP_BYTES, is_date, is_int, validate_city

MAX_POINTER_BYTES = 4 * 1024
MAX_DIRECTORY_BYTES = 2 * 1024 * 1024
MAX_EXPANDED_BYTES = 16 * 1024 * 1024
MAX_AREAS = 256
MAX_CITIES = 8192


def compact(data):
    return (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def build(out, revision, tag, files, method=zipfile.ZIP_DEFLATED):
    rows = []
    members = {}
    check(0 < len(files) <= MAX_CITIES, "Invalid city count")
    expanded = 0
    for path in sorted(files, key=lambda p: p.stem):
        raw = path.read_bytes()
        expanded += len(raw)
        check(expanded <= MAX_EXPANDED_BYTES, "Expanded ZIP exceeds limit")
        data = json.loads(raw)
        area = path.parent.name
        name = f"regions/{area}/{path.name}"
        rows.append(dict(id=path.stem, name=data["region"]["name"], areaId=area, file=name,
                         revision=data["revision"], sha256=sha(raw)))
        members[name] = raw
    members["directory.json"] = compact(dict(schema=2, revision=revision,
                                            areas=sorted({r["areaId"] for r in rows}), regions=rows))
    check(len(members["directory.json"]) <= MAX_DIRECTORY_BYTES, "Directory exceeds limit")
    check(expanded + len(members["directory.json"]) <= MAX_EXPANDED_BYTES, "Expanded ZIP exceeds limit")
    filename = f"catalog-full-{revision}.zip"
    with zipfile.ZipFile(out / filename, "w") as archive:
        for name, raw in sorted(members.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, raw, compress_type=method)
    raw = (out / filename).read_bytes()
    pointer = out / "catalog-full.json"
    pointer.write_bytes(compact(dict(schema=2, revision=revision, tag=tag, file=filename,
                                    size=len(raw), sha256=sha(raw))))
    verify(pointer)


def read_limited(stream, limit):
    raw = stream.read(limit + 1)
    check(len(raw) <= limit, f"File exceeds {limit} bytes")
    return raw


def schema2(raw):
    data = json.loads(raw.decode("utf-8"))
    check(isinstance(data, dict) and is_int(data.get("schema")) and data["schema"] == 2,
          "Expected a schema-2 object")
    return data


def verify(pointer):
    with pointer.open("rb") as stream:
        p = schema2(read_limited(stream, MAX_POINTER_BYTES))
    date = p.get("revision")
    check(is_date(date), "Invalid pointer revision")
    check(isinstance(p.get("tag"), str) and re.fullmatch(
        rf"v{date}(?:-(?:[2-9]|[1-9][0-9]+))?", p["tag"]), "Tag does not match revision")
    check(p.get("file") == f"catalog-full-{date}.zip", "Invalid ZIP filename")
    size = p.get("size")
    check(is_int(size) and 0 < size <= MAX_ZIP_BYTES, "Invalid ZIP size")
    with (pointer.parent / p["file"]).open("rb") as stream:
        raw = read_limited(stream, size)
    check(len(raw) == size and sha(raw) == p.get("sha256"), "ZIP size or SHA-256 mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        infos = archive.infolist()
        names = set(archive.namelist())
        check(len(names) == len(infos) <= MAX_CITIES + 1 and "directory.json" in names,
              "Missing directory or invalid ZIP entry count or duplicate path")
        check(all(i.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for i in infos),
              "Unsupported ZIP compression")
        check(sum(i.file_size for i in infos) <= MAX_EXPANDED_BYTES, "Expanded ZIP exceeds limit")
        with archive.open("directory.json") as stream:
            directory_raw = read_limited(stream, MAX_DIRECTORY_BYTES)
        directory = schema2(directory_raw)
        check(directory.get("revision") == date, "Directory revision mismatch")
        areas = directory.get("areas")
        check(isinstance(areas, list) and 0 < len(areas) <= MAX_AREAS and
              all(isinstance(a, str) and ID_RE.fullmatch(a) for a in areas) and
              len(set(areas)) == len(areas), "Invalid or duplicate area ID")
        rows = directory.get("regions")
        check(isinstance(rows, list) and 0 < len(rows) <= MAX_CITIES, "Invalid city count")
        ids = set()
        used_areas = set()
        names.remove("directory.json")
        expanded = len(directory_raw)
        for row in rows:
            check(isinstance(row, dict), "Invalid city record")
            rid, area, name = row.get("id"), row.get("areaId"), row.get("file")
            check(isinstance(rid, str) and ID_RE.fullmatch(rid) and rid not in ids,
                  f"Invalid or duplicate city ID {rid}")
            check(area in areas and name == f"regions/{area}/{rid}.json" and name in names,
                  f"Unknown area or missing city file for {rid}")
            ids.add(rid)
            used_areas.add(area)
            names.remove(name)
            with archive.open(name) as stream:
                city_raw = read_limited(stream, MAX_REGION_BYTES)
            expanded += len(city_raw)
            check(expanded <= MAX_EXPANDED_BYTES, "Expanded ZIP exceeds limit")
            check(sha(city_raw) == row.get("sha256"), f"{name}: SHA-256 mismatch")
            errors = validate_city(city_raw, rid)
            check(not errors, f"{name}: {', '.join(errors)}")
            city = json.loads(city_raw)
            check(row.get("revision") == city["revision"] and row.get("name") == city["region"]["name"],
                  f"{name}: directory metadata mismatch")
        check(not names and used_areas == set(areas), "Unreferenced files or areas")
    return directory
