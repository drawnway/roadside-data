#!/usr/bin/env python3
"""Refuses a rules file the app would not read in full.

    check_restrictions.py [RULES] [--published FILE] [--expiring FILE]

The app leaves out a zone it cannot read and says nothing, so every zone is held to the
same limits here, and to a few more: an unknown field is taken for a typing mistake.

With --published, no zone of that file may be missing. With --expiring, the zones whose
rule runs out within 30 days are written to FILE as a list, and nothing is written when
there is none.
"""

import argparse
import json
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

DEFAULT_RULES = Path(__file__).resolve().parent.parent / "restrictions" / "rules.json"
MAX_BYTES = 2 * 1024 * 1024
MAX_ZONES = 500
MAX_POLYGON_POINTS = 500
MAX_WINDOWS = 32
MAX_SUSPENSIONS = 64
MAX_HOLIDAYS = 400
MAX_ID_CHARS = 80
MAX_NAME_CHARS = 120
WARN_AHEAD = timedelta(days=30)
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
REQUIRED = {
    "id", "name", "country", "source", "valid_from", "valid_until", "utc_offset_min",
    "polygon", "windows", "digits", "suspended", "holidays",
}  # fmt: skip
OPTIONAL = {"precision", "note", "vehicles"}
VEHICLES = {"car", "motorcycle", "scooter", "truck"}


class Invalid(ValueError):
    pass


def need(condition: object, message: str) -> None:
    if not condition:
        raise Invalid(message)


def is_int(value: object, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


def day(value: object) -> date:
    need(isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value), f"bad date {value!r}")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise Invalid(f"bad date {value!r}") from error


def entries(zone: dict, key: str, limit: int) -> list:
    value = zone[key]
    need(isinstance(value, list) and len(value) <= limit, f"{key}: a list of at most {limit}")
    return value


def check_polygon(zone: dict) -> None:
    points = entries(zone, "polygon", MAX_POLYGON_POINTS)
    need(len(points) >= 3, "polygon: at least 3 points")
    for point in points:
        need(
            isinstance(point, list)
            and len(point) == 2
            and all(type(part) in (int, float) for part in point)
            and -90 <= point[0] <= 90
            and -180 <= point[1] <= 180,
            f"polygon: bad point {point!r}, expected [lat, lon]",
        )
    longitudes = [point[1] for point in points]
    need(max(longitudes) - min(longitudes) <= 180, "polygon: crossing the 180th meridian")


def check_zone(zone: object) -> None:
    need(isinstance(zone, dict), "not an object")
    need(not (missing := REQUIRED - zone.keys()), f"missing {sorted(missing)}")
    need(not (unknown := zone.keys() - REQUIRED - OPTIONAL), f"unknown {sorted(unknown)}")
    text = ("id", "name", "country", "source")
    need(all(isinstance(zone[key], str) for key in text), f"{text} must be text")
    need(0 < len(zone["id"]) <= MAX_ID_CHARS, f"id: 1 to {MAX_ID_CHARS} characters")
    need(0 < len(zone["name"].strip()) <= MAX_NAME_CHARS, "name: empty or too long")
    need(re.fullmatch(r"[A-Z]{2}", zone["country"]), "country: ISO 3166-1 alpha-2")
    need(zone["source"].startswith("https://"), "source: an https address")
    need(zone.get("precision", "exact") in ("exact", "coarse"), "precision: exact or coarse")
    need(is_int(zone["utc_offset_min"], -720, 840), "utc_offset_min: -720 to 840")
    need(day(zone["valid_from"]) <= day(zone["valid_until"]), "valid_until is before valid_from")
    if "vehicles" in zone:
        kinds = zone["vehicles"]
        need(
            isinstance(kinds, list) and kinds and all(isinstance(kind, str) for kind in kinds) and set(kinds) <= VEHICLES,
            f"vehicles: at least one of {sorted(VEHICLES)}",
        )
    check_polygon(zone)

    windows = entries(zone, "windows", MAX_WINDOWS)
    need(windows, "windows: at least one")
    for window in windows:
        need(
            isinstance(window, dict)
            and window.keys() == {"weekday", "start_min", "end_min"}
            and window["weekday"] in WEEKDAYS
            and is_int(window["start_min"], 0, 1439)
            and is_int(window["end_min"], 0, 1440)
            and window["start_min"] != window["end_min"],
            f"bad window {window!r}",
        )

    digits = zone["digits"]
    need(isinstance(digits, dict) and digits.keys() <= set(WEEKDAYS), "digits: keys are mon..sun")
    need(
        all(isinstance(v, list) and all(is_int(d, 0, 9) for d in v) for v in digits.values()),
        "digits: lists of 0 to 9",
    )
    # A window on a day with no digits restricts nobody, so one of the two is wrong.
    days = {window["weekday"] for window in windows}
    need(days == {key for key, value in digits.items() if value}, "windows and digits disagree")

    for period in entries(zone, "suspended", MAX_SUSPENSIONS):
        need(
            isinstance(period, dict) and period.keys() == {"from", "until"},
            f"bad suspension {period!r}",
        )
        need(day(period["from"]) <= day(period["until"]), f"suspension ends early {period!r}")
    for holiday in entries(zone, "holidays", MAX_HOLIDAYS):
        day(holiday)


def check(rules: object, today: date) -> list[str]:
    if not isinstance(rules, dict) or not isinstance(rules.get("zones"), list):
        return ["not a rules file"]
    problems = []
    if rules.keys() != {"version", "updated", "zones"}:
        problems.append("the file holds version, updated and zones, nothing else")
    if rules.get("version") != 1:
        problems.append("version must be 1")
    try:
        need(day(rules.get("updated")) <= today + timedelta(days=1), "updated is in the future")
    except Invalid as error:
        problems.append(str(error))
    if len(rules["zones"]) > MAX_ZONES:
        problems.append(f"more than {MAX_ZONES} zones")
    seen = set()
    for index, zone in enumerate(rules["zones"]):
        name = zone.get("id", index) if isinstance(zone, dict) else index
        try:
            check_zone(zone)
            need(zone["id"] not in seen, "id used twice")
            seen.add(zone["id"])
        except Invalid as error:
            problems.append(f"zone {name}: {error}")
    return problems


def ids(rules: dict) -> set[str]:
    return {zone["id"] for zone in rules["zones"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("rules", nargs="?", type=Path, default=DEFAULT_RULES)
    parser.add_argument("--published", type=Path)
    parser.add_argument("--expiring", type=Path)
    args = parser.parse_args()
    today = datetime.now(UTC).date()
    text = args.rules.read_bytes()
    rules = json.loads(text)
    problems = check(rules, today)
    if len(text) > MAX_BYTES:
        problems.append(f"file is larger than {MAX_BYTES} bytes")
    if args.published and not problems:
        published = json.loads(args.published.read_text(encoding="utf-8"))
        problems += [f"zone {name} was dropped" for name in sorted(ids(published) - ids(rules))]
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if problems:
        return 1
    if args.expiring:
        soon = [
            f"- `{zone['id']}`: valid until {zone['valid_until']}, source {zone['source']}"
            for zone in rules["zones"]
            if day(zone["valid_until"]) <= today + WARN_AHEAD
        ]
        if soon:
            args.expiring.write_text("\n".join(soon) + "\n", encoding="utf-8")
    print(f"{len(rules['zones'])} zones are fine")
    return 0


if __name__ == "__main__":
    sys.exit(main())
