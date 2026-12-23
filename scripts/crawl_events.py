#!/usr/bin/env python3
"""Refresh known 2027 events from their official pages and publish a verified snapshot."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
import fcntl
from html.parser import HTMLParser
import json
import logging
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import mkdtemp
import unicodedata
from urllib.error import URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
YEAR = 2027
MAX_PAGE_SIZE = 6 * 1024 * 1024
USER_AGENT = "ExhibitionSchedule/1.0 (+https://kordfield.com/exhibition/)"
MONTHS = {
    name: number
    for number, names in enumerate((
        "january jan enero", "february feb febrero", "march mar marzo",
        "april apr abril travnja", "may mayo", "june jun junio",
        "july jul julio", "august aug agosto", "september sept sep septiembre",
        "october oct octubre", "november nov noviembre", "december dec diciembre",
    ), 1)
    for name in names.split()
}
MONTH = r"(?:" + "|".join(MONTHS) + r")"
DASH = r"\s*(?:[-–—~]|to)\s*"
FIRST = r"(?P<d1>\d{1,2})"
LAST = r"(?P<d2>\d{1,2})"
Y = r"(?P<y>2027)"
M = rf"(?P<m2>{MONTH})"
MONTH_FIRST = rf"{M} {FIRST}{DASH}{LAST},? {Y}"
DAY_FIRST = rf"{FIRST}{DASH}{LAST} {M},? {Y}"
KOREAN = (
    rf"{Y}년\s+(?P<m2>\d{{1,2}})월\s+{FIRST}일\s*(?:\([^)]*\))?"
    rf"{DASH}{LAST}일"
)
DOTTED = (
    rf"{Y}\.\s*(?P<m1>\d{{1,2}})\.\s*{FIRST}\.{DASH}"
    rf"(?P<m2>\d{{1,2}})\.\s*{LAST}\."
)
ISO = (
    rf"{Y}-(?P<m1>\d{{2}})-{FIRST}{DASH}"
    rf"2027-(?P<m2>\d{{2}})-{LAST}"
)

# Patterns are scoped to a named detail page or its date section.
TEXT_DATES = {
    "SITDEF PERU": rf"SITDEF PERU 2027\s+Del\s+(?P<d1>\d{{1,2}})\s+al\s+(?P<d2>\d{{1,2}})\s+de\s+(?P<m2>{MONTH})\s+(?P<y>2027)",
    "ADAS (Asian Defense & Security Exhibition)": rf"(?P<d1>\d{{1,2}}){DASH}(?P<d2>\d{{1,2}})\s+(?P<m2>{MONTH})\s+(?P<y>2027)\s*,?\s+(?:at\s+)?SMXCITE",
    "MSPO": rf"International Defence Industry Exhibition\s+(?P<d1>\d{{1,2}})\.(?P<m1>\d{{1,2}}){DASH}(?P<d2>\d{{1,2}})\.(?P<m2>\d{{1,2}})\.(?P<y>2027)",
    "AUSA Annual Meeting": rf"(?P<d1>\d{{1,2}}){DASH}(?P<d2>\d{{1,2}})\s+(?P<m2>{MONTH})\s+(?P<y>2027)",
    "AIoT 국제전시회": rf"Show Details\s+Date\s+(?P<m2>{MONTH})\.?\s+(?P<d1>\d{{1,2}})\([^)]*\){DASH}(?P<d2>\d{{1,2}})\([^)]*\),\s+(?P<y>2027)",
    "국제치안산업대전(KPEX)": rf"Korea Police World Expo 2027\)\s+기간\s+(?P<y>2027)\.\s*(?P<m1>\d{{1,2}})\.\s*(?P<d1>\d{{1,2}})\([^)]*\){DASH}(?P<m2>\d{{1,2}})\.\s*(?P<d2>\d{{1,2}})",
    "MilCIS": rf"following dates:\s+(?P<d1>\d{{1,2}}){DASH}(?P<d2>\d{{1,2}})\s+(?P<m2>{MONTH})\s+(?P<y>2027)",
    "I/ITSEC": (
        rf"(?P<y>2027) Planning Schedule for I/ITSEC Staff & Volunteers.{{0,5000}}?"
        rf"{FIRST} (?P<m1>{MONTH}){DASH}{LAST} {M} I/ITSEC Conference OCCC"
    ),
    "서울모빌리티쇼": rf"Seoul Mobility Show 2027\).{{0,40}}?{MONTH_FIRST}, KINTEX",
    "드론쇼코리아": rf"DSK 2027 Event Overview Period {M} {FIRST} \([^)]*\){DASH}{LAST} \([^)]*\), {Y}",
    "MADEX": rf"전시회명 MADEX 2027 \(국제해양방위산업전\)\s+기간\s+{KOREAN}",
    "스마트테크코리아": rf"스마트테크 코리아\s+{FIRST}{DASH}{LAST}, {M}, {Y} COEX",
    "월드스마트시티엑스포": rf"월드스마트시티엑스포.{{0,85}}?{DOTTED} BEXCO",
    "KORMARINE": rf"\(KORMARINE 2027\)\s*\|\s*날짜\s+{KOREAN}",
    "Cybertech Global": rf"Welcome to Cybertech Global TLV {Y}, held from {M} {FIRST}{DASH}{LAST}\.",
    "Enforce Tac": rf"From {MONTH_FIRST} in Nuremberg",
    "XPONENTIAL Europe": rf"From {MONTH_FIRST} Düsseldorf becomes",
    "NAB Show": rf"NAB Show {MONTH_FIRST} Las Vegas Convention Center",
    "IMDEX Asia": rf"{DAY_FIRST}\s*\|?\s*CHANGI EXHIBITION CENTRE",
    "Indo Defence": rf"{DAY_FIRST} Event Date",
    "GEOINT Symposium": rf"GEOINT Symposium 2027\s*\|?\s*{MONTH_FIRST}\s*\|?\s*Kissimmee",
    "XPONENTIAL": rf"Education:\s+{MONTH_FIRST}\s*\|\s*Exhibits:",
    "DEFEA": rf"Homepage {DAY_FIRST} Location Metropolitan Expo",
    "PhilMarine": rf"{DAY_FIRST} HALL \d",
    "Sea-Air-Space": rf"National Harbor, Maryland, {MONTH_FIRST}, to connect",
    "Space Symposium": rf"Space Symposium Lodging {MONTH_FIRST} The Broadmoor",
    "SATELLITE": rf"Join us in D\.C\.\s*\|\s*{MONTH_FIRST} Walter E\.",
    "IACP Annual Conference": rf"Philadelphia, Pennsylvania,\s+{MONTH_FIRST}",
    "Esri User Conference": rf"Dates and location {MONTH_FIRST} San Diego Convention Center",
    "AFAC Conference": rf"{FIRST} (?P<m1>{MONTH}){DASH}{LAST} {M} {Y} Brisbane Convention",
    "한국통신학회 동계종합학술발표회": rf"{ISO} 2027년도 동계종합학술발표회",
    "AI·ICT Convergence Korea": rf"{ISO} AI·ICT Convergence Korea",
    "ICRA": rf"Save the date for ICRA {Y}, {M} {FIRST}(?:st|nd|rd|th){DASH}{LAST}(?:st|nd|rd|th) at Coex",
    "Hannover Messe": rf"Hannover {DAY_FIRST} Discover",
    "UAV Show": rf"{M} {FIRST}, \d{{1,2}} and {LAST}, {Y} Palais",
    "IT²EC": rf"ITEC 2027\s*\| Excel London - {DAY_FIRST}",
    "AUSA Global Force Symposium & Exposition": rf"About Global Force {DAY_FIRST} Huntsville",
    "LANPAC Symposium & Exposition": rf"{DAY_FIRST} Honolulu, HI",
    "LAAD Defence & Security": rf"{MONTH_FIRST} Days \d{{1,2}} to \d{{1,2}}:",
    "KIELCE IFRE-EXPO": rf"will take place at EXPO Kielce from {DAY_FIRST}",
    "AOC International Symposium & Convention": rf"AOC 2027 {MONTH_FIRST} National Harbor",
    "InLEX KOREA (대한민국 국방산업발전대전)": rf"2027 대한민국 국방산업발전대전’ {KOREAN}",
    "K-ICT WEEK IN BUSAN (KIWI)": rf"K-ICT WEEK in BUSAN 2027 일\s*정\s+{Y}\.\s*(?P<m1>\d{{1,2}})\.\s*{FIRST}\.\([^)]*\){DASH}(?P<m2>\d{{1,2}})\.\s*{LAST}\.",
}
FALLBACKS = {
    "SITDEF PERU": (
        "https://izvoz.gov.hr/najave/dogadjanja/152?big=1",
        rf"SITDEF PERU 2027.{{0,100}}?{FIRST}\.{DASH}{LAST}\. {M} {Y}",
    ),
    "AUSA Annual Meeting": (
        "https://www.trade.gov/panamas-upcoming-trade-events",
        rf"AUSA {MONTH_FIRST}",
    ),
    "LANPAC Symposium & Exposition": (
        "https://meetings.ausa.org/lanpac/2027/LANPAC_Reg_Hours_Locations.cfm",
        TEXT_DATES["LANPAC Symposium & Exposition"],
    ),
}


class EventPage(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.fragments = []
        self.structured = []
        self.hidden = None
        self.json_ld = False
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"} and self.hidden is None:
            self.hidden = tag
            self.json_ld = dict(attrs).get("type", "").lower() == "application/ld+json"

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
            self.json_ld = False

    def handle_data(self, data):
        if self.json_ld:
            try:
                self.structured.append(json.loads(data))
            except (ValueError, RecursionError):
                pass
        elif self.hidden is None:
            self.fragments.append(data)


def name_key(name):
    name = unicodedata.normalize("NFKC", name).casefold()
    return re.sub(r"[\W_]", "", re.sub(r"\b2027\b", "", name))


def fetch_page(url):
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
        raise ValueError("HTTP(S) 출처 URL 필요")
    secure_url = urlunsplit(parsed._replace(scheme="https"))
    req = Request(secure_url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    with urlopen(req, timeout=10) as response:
        if urlsplit(response.url).scheme != "https":
            raise ValueError("HTTPS 리디렉션 필요")
        raw = response.read(MAX_PAGE_SIZE + 1)
        charset = response.headers.get_content_charset() or "utf-8"
    if len(raw) > MAX_PAGE_SIZE:
        raise ValueError("페이지 크기 제한 초과")
    return EventPage(raw.decode(charset, errors="replace"))


def schema_events(value):
    if isinstance(value, list):
        for entry in value:
            yield from schema_events(entry)
    elif isinstance(value, dict):
        kinds = value.get("@type", [])
        if isinstance(kinds, str):
            kinds = [kinds]
        if isinstance(kinds, list) and any(
            isinstance(kind, str) and kind.rsplit("/", 1)[-1].endswith("Event")
            for kind in kinds
        ):
            yield value
        for key in ("@graph", "mainEntity", "itemListElement", "item"):
            yield from schema_events(value.get(key))


def structured_dates(page, event_name):
    for value in schema_events(page.structured):
        title = value.get("name")
        if not isinstance(title, str) or name_key(title) != name_key(event_name):
            continue
        status = value.get("eventStatus", "EventScheduled")
        if not isinstance(status, str):
            continue
        status = status.rsplit("/", 1)[-1]
        if status not in {"EventScheduled", "EventRescheduled", "EventMovedOnline"}:
            continue
        try:
            yield date.fromisoformat(value["startDate"][:10]), date.fromisoformat(value["endDate"][:10])
        except (KeyError, ValueError, TypeError):
            continue


def text_dates(page, pattern):
    page_text = " ".join(" ".join(page.fragments).split())
    for match in re.finditer(pattern, page_text, re.IGNORECASE):
        fields = match.groupdict()
        try:
            event_year = int(fields["y"])
            months = [fields.get("m1") or fields["m2"], fields["m2"]]
            start_month, end_month = [
                int(value) if value.isdecimal() else MONTHS[value.lower()]
                for value in months
            ]
            yield (
                date(event_year, start_month, int(fields["d1"])),
                date(event_year, end_month, int(fields["d2"])),
            )
        except ValueError:
            continue


def confirmed_dates(page, name, pattern=None):
    dates = set(structured_dates(page, name))
    if pattern:
        dates.update(text_dates(page, pattern))
    dates = {pair for pair in dates if pair[0].year == YEAR and pair[0] <= pair[1]}
    if len(dates) > 1:
        raise ValueError("공식 페이지 내 복수 일정")
    return next(iter(dates), None)


def crawl(event):
    name, source = event["name"], event["source"]
    fallback = FALLBACKS.get(name)
    primary = (source, TEXT_DATES.get(name))
    sources = [primary, fallback] if fallback and fallback[0] != source else [fallback or primary]
    error = None
    for url, pattern in sources:
        try:
            page = fetch_page(url)
        except (OSError, URLError, ValueError, LookupError) as exc:
            error = str(exc)
            continue
        try:
            dates = confirmed_dates(page, name, pattern)
        except ValueError as exc:
            return None, url, str(exc)
        if dates:
            return dates, url, None
    return None, source, error


def refresh(events, today):
    names = Counter((name_key(event["name"]), event["country"]) for event in events)
    eligible = [
        event for event in events
        if event["source"] and event["status"] not in {"취소", "연기", "잠정"}
        and (not event["end_date"] or event["end_date"] >= today.isoformat())
        and names[name_key(event["name"]), event["country"]] == 1
    ]
    confirmed = changed = 0
    with ThreadPoolExecutor(max_workers=4) as executor:
        for event, (dates, source, error) in zip(eligible, executor.map(crawl, eligible)):
            if error:
                logging.warning("%s: %s", event["name"], error)
            if not dates:
                logging.info("%s: 자동 확인 가능한 일정 없음", event["name"])
                continue
            confirmed += 1
            logging.info("%s: 공식 일정 확인 (%s)", event["name"], source)
            start, end = (day.isoformat() for day in dates)
            original = event["start_date"], event["end_date"]
            if original == (start, end) and event["status"] == "일정 공개":
                continue
            history = f"{today} 자동 확인 ({source}) · {original[0] or '미정'}–{original[1] or '미정'} → {start}–{end}"
            logging.info("%s: %s", event["name"], history)
            event.update(start_date=start, end_date=end, status="일정 공개", source=source,
                         notes=" · ".join(filter(None, (event["notes"], history))))
            changed += 1
    logging.info("대상 %d, 공식 일정 확인 %d, 일정 갱신 %d, 미확인 %d",
                 len(eligible), confirmed, changed, len(eligible) - confirmed)
    if eligible and not confirmed:
        raise SystemExit("공식 일정을 확인한 출처가 없습니다.")
    return changed


def snapshot(state, current, events):
    destination = Path(mkdtemp(prefix="run-", dir=state))
    link = state / ".next"
    try:
        data = destination / "events.json"
        data.write_text(json.dumps(events, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        workbook = destination / "2027_events.xlsx"
        shutil.copy2(current / workbook.name, workbook)
        importer = [sys.executable, str(ROOT / "scripts/update_events.py"), str(data),
                    "--workbook", str(workbook), "--reschedule"]
        subprocess.run([*importer, "--dry-run"], check=True)
        subprocess.run(importer, check=True)
        subprocess.run([
            sys.executable, str(ROOT / "scripts/build_site.py"),
            "--events", str(data),
            "-o", str(destination / "index.html"),
        ], cwd=ROOT, check=True)
        # Nginx must be able to traverse the snapshot. It serves only its index.html.
        destination.chmod(0o755)
        link.unlink(missing_ok=True)
        link.symlink_to(destination.name)
        link.replace(state / "current")
    except (Exception, KeyboardInterrupt):
        link.unlink(missing_ok=True)
        shutil.rmtree(destination)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    state = args.state_dir.resolve()
    with (state / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = state / "current"
        events = json.loads((current / "events.json").read_text(encoding="utf-8"))
        today = datetime.now(ZoneInfo("Asia/Seoul")).date()
        if refresh(events, today) and not args.dry_run:
            snapshot(state, current, events)


if __name__ == "__main__":
    main()
