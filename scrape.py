"""イープラスのお笑いライブ一覧から「受付中」の公演を集め、静的ページを生成する。
自分用の試作。アクセスは1日1回・数ページ・間隔あきで行う。"""
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE = "https://eplus.jp"
LIST_URL = BASE + "/sf/play/comedy"
UA = "owarai-finder-personal/0.1 (personal use, once a day)"
MAX_PAGES = 12
WAIT_SEC = 4

PREF = r"（([^（）]*?[都道府県])）"
KIND = ("先着", "抽選")


def fetch(url):
    for wait in (0, 10, 30):
        time.sleep(wait)
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=20)
            print(f"  status {r.status_code}, {len(r.text)} chars")
            if r.status_code == 200:
                return r.text
            print(f"  status {r.status_code}: {url}", file=sys.stderr)
        except requests.RequestException as e:
            print(f"  error {e}: {url}", file=sys.stderr)
    return None


def parse_anchor(a):
    parts = [p.strip() for p in a.get_text("|", strip=True).split("|") if p.strip()]
    flat = " ".join(parts)
    d = re.search(r"(\d{4})/\s*(\d{1,2})/(\d{1,2})", flat)
    pref = re.findall(PREF, flat)
    t = re.search(r"開演：(\d{1,2}:\d{2})", flat)
    k = next((x for x in KIND if x in flat), "")
    if not (d and pref):
        return None
    date = f"{int(d[1]):04d}-{int(d[2]):02d}-{int(d[3]):02d}"
    on_sale = "受付中" in flat

    title, venue = "", ""
    vi = next((i for i, p in enumerate(parts) if re.search(PREF, p)), None)
    ki = next((i for i, p in enumerate(parts) if p in KIND), None)
    if vi is not None and ki is not None and vi - ki >= 2:
        title = " ".join(parts[ki + 1 : vi])
        venue = re.sub(PREF, "", parts[vi]).strip()
    else:
        body = re.sub(r"^.*?(先着|抽選)\s*", "", flat, count=1)
        m = re.search(r"^(.*?)" + PREF, body)
        title = (m.group(1) if m else body).strip()

    return {
        "date": date,
        "time": t[1] if t else "",
        "kind": k,
        "title": title,
        "venue": venue,
        "pref": pref[-1],
        "on_sale": on_sale,
        "url": BASE + a["href"] if a["href"].startswith("/") else a["href"],
    }


def parse_page(html):
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for a in soup.select('a[href*="/sf/detail/"]'):
        ev = parse_anchor(a)
        if ev:
            out.append(ev)
    return out


def now_jst():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))


def debug(html):
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.string.strip() if soup.title and soup.title.string else None
    print("  [debug] title:", title)
    print("  [debug] '/sf/detail/' in raw html:", html.count("/sf/detail/"))
    anchors = soup.select('a[href*="/sf/detail/"]')
    print("  [debug] detail anchors:", len(anchors))
    for a in anchors[:3]:
        print("  [debug] anchor:", repr(a.get_text("|", strip=True))[:200], a.get("href"))
    print("  [debug] body head:", re.sub(r"\s+", " ", soup.get_text(" ", strip=True))[:300])


def main():
    today = now_jst().date().isoformat()
    seen, events = set(), []
    for n in range(1, MAX_PAGES + 1):
        url = LIST_URL if n == 1 else f"{LIST_URL}/p{n}"
        print(f"fetch {url}")
        html = fetch(url)
        if html is None:
            print("  skipped (could not fetch)")
            continue
        found = parse_page(html)
        print(f"  parsed {len(found)} events")
        if not found:
            debug(html)
        if n == 1 and found:
            print("  sample:", json.dumps(found[0], ensure_ascii=False))
        if not found:
            break
        for ev in found:
            if ev["url"] not in seen:
                seen.add(ev["url"])
                events.append(ev)
        time.sleep(WAIT_SEC)

    events = [e for e in events if e["on_sale"] and e["date"] >= today]
    events.sort(key=lambda e: (e["date"], e["time"]))
    print(f"on sale from today: {len(events)}")
    if not events:
        print("no events parsed: keeping previous site", file=sys.stderr)
        sys.exit(1)

    jst = now_jst()
    data = {"updated": jst.strftime("%Y-%m-%d %H:%M"), "events": events}
    Path("data").mkdir(exist_ok=True)
    Path("data/events.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    tpl = Path("template.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    Path("site").mkdir(exist_ok=True)
    Path("site/index.html").write_text(tpl.replace("__DATA__", payload), encoding="utf-8")


if __name__ == "__main__":
    main()
