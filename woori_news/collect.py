"""구글 뉴스 RSS에서 지정한 날짜(KST)의 기사를 모은다.

사용법: python collect.py 2026-12-17 [2026-12-17] -o raw.json
시작일~종료일(포함)의 KST 기준 기사를 모은다.
"""
import argparse, json, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

KST = timezone(timedelta(hours=9))
RSS = "https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko"


def fetch(query):
    url = RSS.format(q=urllib.parse.quote(query))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (news-digest)"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except Exception as e:  # 네트워크 오류는 재시도
            if attempt == 3:
                print(f"  ! 실패: {query} ({e})", file=sys.stderr)
                return None
            time.sleep(2 ** attempt)


def parse(xml_bytes):
    out = []
    root = ET.fromstring(xml_bytes)
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)].strip()
        pub = it.findtext("pubDate")
        try:
            pub_kst = parsedate_to_datetime(pub).astimezone(KST)
        except Exception:
            continue
        out.append({"title": title, "source": source, "link": (it.findtext("link") or "").strip(),
                    "pub_kst": pub_kst.isoformat()})
    return out


def queries(cfg):
    for q in cfg["woori"]["base"]:
        yield "woori", "base", q
    for q in cfg["woori"]["product"]:
        yield "woori", "product", q
    for q in cfg["woori"]["exec"]:
        yield "woori", "exec", q
    for bank, qs in cfg["competitors"].items():
        for q in qs:
            yield bank, "competitor", q


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("start"); ap.add_argument("end", nargs="?")
    ap.add_argument("-o", "--out", default="raw.json")
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.json")))
    a = ap.parse_args()
    start = date.fromisoformat(a.start); end = date.fromisoformat(a.end or a.start)
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))

    # Google의 after:/before:가 어느 시간대 기준인지 불확실하므로 앞뒤 하루씩 더 조회한 뒤 KST로 거른다.
    windows = []
    d = start - timedelta(days=1)
    while d <= end + timedelta(days=1):
        windows.append(d); d += timedelta(days=1)

    articles, stats = {}, []
    for entity, group, q in queries(cfg):
        for w in windows:
            full = f"{q} after:{w} before:{w + timedelta(days=1)}"
            raw = fetch(full); time.sleep(0.6)
            if raw is None:
                continue
            items = parse(raw)
            stats.append({"entity": entity, "group": group, "query": q, "window": str(w),
                          "returned": len(items), "capped": len(items) >= 100})
            for it in items:
                day = datetime.fromisoformat(it["pub_kst"]).date()
                if not (start <= day <= end):
                    continue
                key = it["link"] or (it["title"] + it["source"])
                rec = articles.setdefault(key, {**it, "hits": []})
                hit = {"entity": entity, "group": group}
                if hit not in rec["hits"]:
                    rec["hits"].append(hit)
        print(f"  {entity}/{group}: {q}", file=sys.stderr)

    data = {"start": str(start), "end": str(end), "collected_at": datetime.now(KST).isoformat(),
            "articles": list(articles.values()), "query_stats": stats}
    Path(a.out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    capped = [s for s in stats if s["capped"]]
    print(f"기사 {len(articles)}건 저장 → {a.out}. 100건 제한에 걸린 조회 {len(capped)}개", file=sys.stderr)


if __name__ == "__main__":
    main()
