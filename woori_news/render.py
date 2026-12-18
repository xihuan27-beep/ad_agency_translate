"""묶음(clusters.json)과 이슈 정리(labels.json)를 받아 리포트를 만든다.

- 기사 수는 여기서 코드로 합산한다 (labels.json에는 어떤 묶음을 합칠지만 적는다).
- history.csv에 이슈별 기사 수를 쌓고, 이를 바탕으로 "N일째"와 전주 대비 증감을 계산한다.

사용법: python render.py clusters.json labels.json --history history.csv -o report.html
"""
import argparse, csv, html, json
from datetime import date, timedelta
from pathlib import Path

CATEGORIES = ["상품·서비스", "경영진", "경영·실적", "리스크", "인사", "기타"]
FOCUS = {"상품·서비스", "경영진"}           # 위에 크게 보여줄 관심 분야
COMPETITORS = ["KB국민은행", "신한은행", "하나은행", "토스뱅크", "카카오뱅크"]
WEEKDAY = "월화수목금토일"


def load_history(path):
    if not path or not Path(path).exists():
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_history(path, rows):
    fields = ["report_date", "entity", "key", "title", "category", "count"]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clusters"); ap.add_argument("labels")
    ap.add_argument("--history"); ap.add_argument("-o", "--out", default="report.html")
    ap.add_argument("--md", help="같은 내용을 마크다운으로도 저장")
    a = ap.parse_args()
    cl = json.loads(Path(a.clusters).read_text(encoding="utf-8"))
    lb = json.loads(Path(a.labels).read_text(encoding="utf-8"))
    by_id = {c["id"]: c for cs in cl["buckets"].values() for c in cs}

    used = set()

    def resolve(item):
        ids = item["clusters"]
        for i in ids:
            if i not in by_id:
                raise SystemExit(f"없는 묶음 id: {i}")
            if i in used:
                raise SystemExit(f"묶음이 두 번 쓰임: {i}")
            used.add(i)
        cs = [by_id[i] for i in ids]
        first = min(cs, key=lambda c: c["first_pub"])
        return {**item, "count": sum(c["count"] for c in cs), "link": first["first_link"],
                "source": first["first_source"],
                "exclusive": item.get("exclusive") or any("단독" in c["flags"] for c in cs)}

    issues = [resolve(i) for i in lb["issues"]]
    basketball = sum(c["count"] for c in cl["buckets"].get("woori:basketball", []))
    for i in lb.get("basketball_extra", []):
        used.add(i); basketball += by_id[i]["count"]
    industry = [resolve(i) for i in lb.get("industry", [])]
    comps = {b: [resolve(i) for i in lb.get("competitors", {}).get(b, [])] for b in COMPETITORS}
    for i in lb.get("drop", []):
        used.add(i)

    # 검토하지 않은 묶음이 있으면 알린다 (우리은행·경쟁사·공통 칸만 검사).
    must = [c["id"] for k, cs in cl["buckets"].items() if k == "woori" or k == "industry" or k.startswith("comp:")
            for c in cs]
    missing = [i for i in must if i not in used]
    if missing:
        raise SystemExit(f"검토되지 않은 묶음 {len(missing)}개: {missing[:10]}")

    report_date = date.fromisoformat(lb["report_date"])
    hist = load_history(a.history)
    hist = [r for r in hist if r["report_date"] != str(report_date)]
    prev_dates = sorted({r["report_date"] for r in hist if r["report_date"] < str(report_date)}, reverse=True)

    def streak(entity, key):
        n = 1
        for d in prev_dates:
            if any(r["entity"] == entity and r["key"] == key for r in hist if r["report_date"] == d):
                n += 1
            else:
                break
        return n

    woori_total = sum(i["count"] for i in issues) + basketball
    lastweek = str(report_date - timedelta(days=7))
    lw_total = sum(int(r["count"]) for r in hist if r["report_date"] == lastweek and r["entity"] == "woori")
    for i in issues:
        i["streak"] = streak("woori", i["key"])
    for b, items in comps.items():
        for i in items:
            i["streak"] = streak(b, i["key"])

    # 기록 갱신
    for i in issues:
        hist.append({"report_date": str(report_date), "entity": "woori", "key": i["key"], "title": i["title"],
                     "category": i["category"], "count": i["count"]})
    if basketball:
        hist.append({"report_date": str(report_date), "entity": "woori", "key": "basketball", "title": "농구단",
                     "category": "농구단", "count": basketball})
    for b, items in comps.items():
        for i in items:
            hist.append({"report_date": str(report_date), "entity": b, "key": i["key"], "title": i["title"],
                         "category": "상품·서비스", "count": i["count"]})
    if a.history:
        save_history(a.history, hist)

    # ---------- 렌더링 ----------
    e = html.escape
    period = lb.get("period_label") or f"{report_date.month}/{report_date.day}({WEEKDAY[report_date.weekday()]})"

    def badge(i):
        parts = []
        if i.get("exclusive"):
            parts.append('<b style="color:#c0392b">★단독</b>')
        if i.get("streak", 1) >= 2:
            parts.append(f'<span style="color:#d35400">{i["streak"]}일째</span>')
        elif lb.get("history_ready", False):
            parts.append('<span style="color:#7f8c8d">신규</span>')
        return " ".join(parts)

    def row(i, big=True):
        size = "15px" if big else "13px"
        return (f'<tr><td style="padding:4px 8px;font-size:{size}">'
                f'<a href="{e(i["link"])}" style="color:#1a1a1a;text-decoration:none">{e(i["title"])}</a> {badge(i)}</td>'
                f'<td style="padding:4px 8px;text-align:right;font-size:{size};white-space:nowrap"><b>{i["count"]}건</b></td></tr>')

    out = ['<div style="font-family:-apple-system,\'Apple SD Gothic Neo\',\'Malgun Gothic\',sans-serif;max-width:680px;color:#1a1a1a">']
    out.append(f'<h2 style="margin:0 0 4px">우리은행 데일리 | {e(period)}</h2>')
    trend = ""
    if lw_total:
        diff = woori_total - lw_total
        trend = f' · 전주 같은 요일 대비 {"+" if diff >= 0 else ""}{diff}건'
    out.append(f'<div style="color:#555;font-size:13px">관련 기사 {woori_total}건 → {len(issues) + (1 if basketball else 0)}개 이슈{trend}</div>')
    out.append('<h3 style="margin:18px 0 6px">3줄 요약</h3><ul style="margin:0;padding-left:20px">')
    out += [f"<li>{e(s)}</li>" for s in lb["summary"]]
    out.append("</ul>")

    def section(cat, big):
        items = sorted([i for i in issues if i["category"] == cat], key=lambda x: (-x["exclusive"], -x["count"]))
        if not items:
            return
        out.append(f'<h3 style="margin:18px 0 4px;border-bottom:2px solid #1a1a1a">[{cat}]</h3><table style="width:100%;border-collapse:collapse">')
        out.extend(row(i, big) for i in items)
        out.append("</table>")

    for cat in CATEGORIES:
        if cat in FOCUS:
            section(cat, True)
    for cat in CATEGORIES:
        if cat not in FOCUS:
            section(cat, False)
    extra = []
    if basketball:
        extra.append(f"농구단 {basketball}건")
    if extra:
        out.append(f'<p style="color:#555;font-size:13px">[농구단] {basketball}건</p>')
    if industry:
        out.append('<h3 style="margin:18px 0 4px;border-bottom:1px solid #999">[은행권 공통]</h3><table style="width:100%;border-collapse:collapse">')
        out.extend(row(i, False) for i in sorted(industry, key=lambda x: -x["count"]))
        out.append("</table>")

    out.append('<h3 style="margin:22px 0 4px;border-bottom:2px solid #1a1a1a">경쟁사 상품·서비스</h3><table style="width:100%;border-collapse:collapse">')
    for b in COMPETITORS:
        items = sorted(comps[b], key=lambda x: -x["count"])
        total = sum(i["count"] for i in items)
        out.append(f'<tr><td colspan=2 style="padding:8px 8px 2px;font-weight:bold">{b} <span style="color:#555;font-weight:normal">({total}건)</span></td></tr>')
        if not items:
            out.append('<tr><td colspan=2 style="padding:2px 8px;color:#999;font-size:13px">관련 기사 없음</td></tr>')
        out.extend(row(i, False) for i in items)
    out.append("</table>")
    if lb.get("notes"):
        out.append('<p style="color:#888;font-size:12px;margin-top:20px">' + "<br>".join(e(n) for n in lb["notes"]) + "</p>")
    out.append("</div>")
    doc = "<!DOCTYPE html><html><head><meta charset='utf-8'><title>우리은행 데일리</title></head><body>" + "\n".join(out) + "</body></html>"
    Path(a.out).write_text(doc, encoding="utf-8")
    print(f"리포트 저장 → {a.out} (우리은행 {woori_total}건, 이슈 {len(issues)}개)")


if __name__ == "__main__":
    main()
