# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared schema-1 catalog limits and validation."""
import datetime
import json
import re

MAX_REGION_BYTES = 64 * 1024
MAX_STATIONS = 500
MAX_NAME = 80
MAX_REGIONS = 100
MAX_INDEX_BYTES = 32 * 1024
MAX_ZIP_BYTES = 8 * 1024 * 1024
FM_MIN_KHZ, FM_MAX_KHZ, FM_STEP_KHZ = 87500, 108000, 100  # same rule as the app's isSelectableFrequency

ID_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def is_date(s):
    try:
        return bool(DATE_RE.fullmatch(s)) and bool(datetime.date.fromisoformat(s))
    except (TypeError, ValueError):
        return False


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def check_name(name, what, errors):
    if not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME:
        errors.append(f"{what}: name must be a non-blank string of at most {MAX_NAME} characters")


def validate_city(raw, expected_id):
    """Return a list of error strings for one region file."""
    errors = []
    if len(raw) > MAX_REGION_BYTES:
        errors.append(f"file is larger than {MAX_REGION_BYTES} bytes")
    if b"\r" in raw or not raw.endswith(b"\n"):
        errors.append("file must use LF line endings and end with a newline")
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError as e:
        return errors + [f"not valid UTF-8 JSON: {e}"]
    if not isinstance(data, dict) or data.get("schema") != 1 or not is_int(data.get("schema")):
        return errors + ["unknown schema (expected 1)"]
    if not is_date(data.get("revision")):
        errors.append("revision must be a date YYYY-MM-DD")
    region = data.get("region")
    rid = region.get("id") if isinstance(region, dict) else None
    if not isinstance(rid, str) or not ID_RE.fullmatch(rid):
        return errors + ["region.id must be lowercase latin letters, digits and hyphens"]
    if rid != expected_id:
        errors.append(f"region.id '{rid}' must match the file name '{expected_id}'")
    check_name(region.get("name"), "region", errors)
    source = data.get("source")
    if not (isinstance(source, dict) and all(isinstance(source.get(k), str) and source[k] for k in ("text", "url"))):
        errors.append("source must have non-empty text and url")
    stations = data.get("stations")
    if not isinstance(stations, list) or not stations:
        return errors + ["stations must be a non-empty list"]
    if len(stations) > MAX_STATIONS:
        errors.append(f"more than {MAX_STATIONS} stations")
    seen = set()
    for i, s in enumerate(stations):
        where = f"station #{i + 1}"
        if not isinstance(s, dict):
            errors.append(f"{where}: must be an object")
            continue
        sid = s.get("id")
        if not isinstance(sid, str) or not ID_RE.fullmatch(sid) or not sid.startswith(rid + "-"):
            errors.append(f"{where}: id must be lowercase, start with '{rid}-' and use only letters, digits and hyphens")
        elif sid in seen:
            errors.append(f"{where}: duplicate id '{sid}'")
        else:
            seen.add(sid)
        check_name(s.get("name"), where, errors)
        f = s.get("frequencyKhz")
        if s.get("band") != "FM":
            errors.append(f"{where}: band must be FM")
        if not is_int(f) or not FM_MIN_KHZ <= f <= FM_MAX_KHZ or (f - FM_MIN_KHZ) % FM_STEP_KHZ:
            errors.append(f"{where}: frequencyKhz {f!r} is not an FM frequency "
                          f"({FM_MIN_KHZ}..{FM_MAX_KHZ} kHz, step {FM_STEP_KHZ})")
    return errors
