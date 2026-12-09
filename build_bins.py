"""Re-publish the council's bin collection feed with alerts added.

The Greater Cambridge waste calendar feed has no alerts, and iPhone Calendar
won't let you add alerts to events in a subscribed calendar. This reads the
council's feed, keeps just the date and bin type of each collection, adds an
alert the evening before, and writes docs/bins.ics for GitHub Pages.

The feed URL contains the property's UPRN, so it is read from the
BIN_FEED_URL environment variable (a repository secret) rather than kept
in this public repo. Addresses and the council's own IDs are left out of
the published file for the same reason.

    BIN_FEED_URL=https://... python build_bins.py
    python build_bins.py --from-file council.ics   # test with a saved copy
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

# --- Settings -------------------------------------------------------------
ALERT_DAYS_BEFORE = 1          # 1 = the evening before collection day
ALERT_TIME = time(19, 0)       # local time the alert fires
ALERT_PREFIX = "Bins out tonight: "
CALENDAR_NAME = "Bins"
# --------------------------------------------------------------------------

TZ = ZoneInfo("Europe/London")
OUT = Path(__file__).parent / "docs" / "bins.ics"


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "bin-calendar/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8-sig")


def unfold(text: str) -> list[str]:
    """Split an iCalendar file into logical lines (RFC 5545 3.1)."""
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        elif raw:
            lines.append(raw)
    return lines


def split_prop(line: str) -> tuple[str, dict[str, str], str]:
    """'DTSTART;TZID=Europe/London:2026...' -> ('DTSTART', {'TZID': ...}, '2026...')."""
    # The value starts at the first colon that isn't inside a quoted parameter.
    in_quotes = False
    for i, ch in enumerate(line):
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == ":" and not in_quotes:
            head, value = line[:i], line[i + 1:]
            break
    else:
        return line.upper(), {}, ""
    name, *params = head.split(";")
    parsed = {}
    for p in params:
        k, _, v = p.partition("=")
        parsed[k.upper()] = v.strip('"')
    return name.upper(), parsed, value


def parse_start(params: dict[str, str], value: str) -> tuple[bool, datetime | date]:
    """Return (all_day, start). Timed starts come back as aware datetimes."""
    value = value.strip()
    if params.get("VALUE", "").upper() == "DATE" or len(value) == 8:
        return True, datetime.strptime(value[:8], "%Y%m%d").date()
    if value.endswith("Z"):
        return False, datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    dt = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    tzid = params.get("TZID")
    try:
        zone = ZoneInfo(tzid) if tzid else TZ   # floating times: treat as UK time
    except Exception:
        zone = TZ
    return False, dt.replace(tzinfo=zone)


def duration(td: timedelta) -> str:
    """timedelta -> iCalendar duration, e.g. -PT5H or -P1DT2H30M."""
    sign = "-" if td < timedelta(0) else ""
    secs = abs(int(td.total_seconds()))
    days, secs = divmod(secs, 86400)
    hours, secs = divmod(secs, 3600)
    mins, secs = divmod(secs, 60)
    out = f"{sign}P"
    if days:
        out += f"{days}D"
    if hours or mins or secs or not days:
        out += "T"
        if hours:
            out += f"{hours}H"
        if mins:
            out += f"{mins}M"
        if secs or not (hours or mins):
            out += f"{secs}S"
    return out


def alarm_trigger(all_day: bool, start: datetime | date) -> str:
    """Offset from the event start to ALERT_TIME, ALERT_DAYS_BEFORE days earlier."""
    if all_day:
        # Calendar apps treat an all-day event as starting at local midnight.
        target = datetime.combine(start - timedelta(days=ALERT_DAYS_BEFORE), ALERT_TIME)
        return duration(target - datetime.combine(start, time(0)))
    local = start.astimezone(TZ)
    target = datetime.combine(local.date() - timedelta(days=ALERT_DAYS_BEFORE), ALERT_TIME, TZ)
    # Subtract in UTC: Python ignores the offset when both sides share a zone,
    # which would put the alert an hour out when the clocks change in between.
    return duration(target.astimezone(timezone.utc) - start.astimezone(timezone.utc))


def fold(line: str) -> str:
    """Fold a content line at 75 octets (RFC 5545 3.1)."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def build(feed: str) -> tuple[str, int]:
    events = []
    current: dict | None = None
    depth = 0  # nesting inside the VEVENT (e.g. the council's own VALARMs)
    for line in unfold(feed):
        name, params, value = split_prop(line)
        if name == "BEGIN" and value.upper() == "VEVENT":
            current, depth = {}, 0
        elif current is None:
            continue
        elif name == "BEGIN":
            depth += 1
        elif name == "END" and value.upper() != "VEVENT":
            depth -= 1
        elif name == "END":
            if "DTSTART" in current:
                events.append(current)
            current = None
        elif depth == 0 and name in ("UID", "SUMMARY", "DTSTART", "DTEND"):
            current[name] = (params, value, line)

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//milton-a-calendar//bins//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{CALENDAR_NAME}",
        "X-WR-TIMEZONE:Europe/London",
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
        "X-PUBLISHED-TTL:PT12H",
    ]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    seen = set()
    for ev in sorted(events, key=lambda e: e["DTSTART"][1][:15]):
        start_params, start_value, start_line = ev["DTSTART"]
        all_day, start = parse_start(start_params, start_value)
        summary = ev.get("SUMMARY", ({}, "Bin collection", ""))[1] or "Bin collection"
        # Stable UID that doesn't expose the council's (which may include the UPRN).
        source_id = ev["UID"][1] if "UID" in ev else f"{start_value}|{summary}"
        uid = hashlib.sha1(source_id.encode()).hexdigest()[:16] + "@bins"
        if uid in seen:
            continue
        seen.add(uid)

        lines += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}"]
        if all_day:
            # Always label dates as all-day, and make them one day long.
            lines += [f"DTSTART;VALUE=DATE:{start:%Y%m%d}",
                      f"DTEND;VALUE=DATE:{(start + timedelta(days=1)):%Y%m%d}"]
        else:
            lines.append(start_line)
            if "DTEND" in ev:
                lines.append(ev["DTEND"][2])
        lines += [
            f"SUMMARY:{summary}",
            "TRANSP:TRANSPARENT",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"TRIGGER;RELATED=START:{alarm_trigger(all_day, start)}",
            f"DESCRIPTION:{ALERT_PREFIX}{summary}",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "".join(fold(l) + "\r\n" for l in lines), len(seen)


def without_stamps(ics: str) -> str:
    return "\n".join(l for l in ics.splitlines() if not l.startswith("DTSTAMP:"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-file", help="read the council feed from a saved file")
    args = ap.parse_args()

    if args.from_file:
        feed = Path(args.from_file).read_text(encoding="utf-8-sig")
    else:
        url = os.environ.get("BIN_FEED_URL", "").strip()
        if not url:
            print("BIN_FEED_URL is not set. Add it as a repository secret "
                  "(Settings > Secrets and variables > Actions).", file=sys.stderr)
            return 1
        try:
            feed = fetch(url)
        except Exception as exc:  # leave the published calendar as it was
            print(f"Couldn't read the council feed: {exc}", file=sys.stderr)
            return 1

    ics, count = build(feed)
    if count == 0:
        print("The council feed had no collections in it; leaving bins.ics alone.",
              file=sys.stderr)
        return 1

    if OUT.exists() and without_stamps(OUT.read_text()) == without_stamps(ics):
        print(f"{count} collections, no changes.")
        return 0
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_bytes(ics.encode("utf-8"))
    print(f"Wrote {count} collections to {OUT.relative_to(Path(__file__).parent)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
