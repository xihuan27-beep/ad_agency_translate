"""수집한 기사를 비슷한 제목끼리 1차로 묶는다. 기사 수는 여기서 코드로 센다.

사용법: python cluster.py raw.json -o clusters.json
이름 붙이기, 분야 분류, 잘못 묶인 것 바로잡기는 이 결과를 보고 2차로 한다.
"""
import argparse, json, re
from datetime import datetime
from pathlib import Path

BANKS = {
    "woori": ["우리은행"],
    "KB국민은행": ["국민은행"],
    "신한은행": ["신한은행"],
    "하나은행": ["하나은행"],
    "토스뱅크": ["토스뱅크"],
    "카카오뱅크": ["카카오뱅크", "카뱅"],
}
TAGS = ["단독", "기획", "인터뷰", "르포", "심층"]
BASKETBALL = re.compile(r"농구|WKBL|여자프로농구|득점|리바운드|어시스트|쿼터|감독|선수|트레이드|시즌|연승|연패|웜업터뷰|\d{2,3}-\d{2,3}|꺾고")
WOORI_IN_TITLE = re.compile(r"우리은행|우리금융|우리WON|정진완|임종룡|우리[·ㆍ,]")
NOISE = re.compile(r"환율 ?(?:마감|출발|개장|상승 ?마감|하락 ?마감|급등|급락)|고시 ?환율|원[·\-/]?달러 ?환율|외환시장|매매기준율|금리 ?비교|부고|\[인사\]|인사 ?단신|모음|오늘의 ?(?:금리|환율)|증시 ?마감|코스피"
                   r"|^\[[^\]]*(?:브리핑|소식|오늘의|NOW|금융픽|e금융|금융家|풍향계|오늘 뭐했니)[^\]]*\]|^\[은행\]"
                   r"|퀴즈 ?정답")
STRIP_WORDS = re.compile(r"우리은행|국민은행|KB국민|신한은행|하나은행|토스뱅크|카카오뱅크|우리금융|은행|금융")


def norm(title):
    t = re.sub(r"[\[【<〈(（][^\]】>〉)）]{0,12}[\]】>〉)）]", " ", title)
    t = STRIP_WORDS.sub(" ", t)
    t = re.sub(r"[^0-9A-Za-z가-힣]", "", t)
    return t.lower()


def bigrams(s):
    return {s[i:i + 2] for i in range(len(s) - 1)} or {s}


def jaccard(a, b):
    return len(a & b) / max(1, len(a | b))


def entities_in_title(title):
    return [e for e, names in BANKS.items() if any(n in title for n in names)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("raw"); ap.add_argument("-o", "--out", default="clusters.json")
    ap.add_argument("--threshold", type=float, default=0.33)
    a = ap.parse_args()
    data = json.loads(Path(a.raw).read_text(encoding="utf-8"))

    # 기사마다 어느 묶음 칸(bucket)에 들어갈지 정한다.
    buckets = {}
    for art in data["articles"]:
        title = art["title"]
        hit_entities = {h["entity"] for h in art["hits"]}
        hit_groups = {h["group"] for h in art["hits"]}
        named = entities_in_title(title)
        art["flags"] = [t for t in TAGS if f"[{t}]" in title or f"<{t}>" in title or f"【{t}】" in title]
        woori_title = bool(WOORI_IN_TITLE.search(title))
        others = [e for e in named if e != "woori"]
        art["exec"] = "exec" in hit_groups
        if NOISE.search(title):
            bucket = "noise"                  # 환율 시황·금리 비교표·단신 모음: 리포트에서 뺌
        elif woori_title:
            if BASKETBALL.search(title):
                bucket = "woori:basketball"
            elif others:
                bucket = "industry"           # 은행권 공통: 한 번만 센다
            else:
                bucket = "woori"
        elif "woori" in hit_entities and BASKETBALL.search(title):
            bucket = "woori:basketball"
        elif len(others) >= 2:
            bucket = "industry"
        elif len(others) == 1:
            bucket = f"comp:{others[0]}"
        elif "woori" in hit_entities:
            bucket = "woori:related"          # 본문에만 우리은행이 나옴: 2차 검토에서 같은 사건이면 합침
        else:
            bucket = "noise"                  # 경쟁사 검색에 걸렸지만 제목에 은행명이 없음
        buckets.setdefault(bucket, []).append(art)

    out = {"start": data["start"], "end": data["end"], "total_articles": len(data["articles"]),
           "query_stats": data["query_stats"], "buckets": {}}
    for bucket, arts in buckets.items():
        arts.sort(key=lambda x: x["pub_kst"])
        sigs = [bigrams(norm(x["title"])) for x in arts]
        parent = list(range(len(arts)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]; i = parent[i]
            return i

        # 대표 기사(묶음의 첫 기사)와 비교하는 방식: 연쇄적으로 엉뚱한 기사가 딸려 들어오는 것을 막는다.
        leaders = []
        for i in range(len(arts)):
            if bucket in ("noise", "woori:basketball"):
                parent[i] = 0; continue
            best, best_sim = None, 0.0
            for l in leaders:
                sim = max(jaccard(sigs[i], sigs[m]) for m in l[1][:5])
                if sim > best_sim:
                    best, best_sim = l, sim
            if best is not None and best_sim >= a.threshold:
                parent[i] = best[0]; best[1].append(i)
            else:
                leaders.append((i, [i]))
        groups = {}
        for i, art in enumerate(arts):
            groups.setdefault(find(i), []).append(art)
        clusters = []
        for g in groups.values():
            first = g[0]
            clusters.append({
                "count": len(g),
                "first_title": first["title"], "first_source": first["source"],
                "first_link": first["link"], "first_pub": first["pub_kst"],
                "flags": sorted({f for x in g for f in x["flags"]}),
                "exec": any(x.get("exec") for x in g),
                "titles": [f'{x["pub_kst"][11:16]} {x["source"]} | {x["title"]}' for x in g],
            })
        clusters.sort(key=lambda c: -c["count"])
        for n, c in enumerate(clusters):
            c["id"] = f"{bucket}#{n}"
        out["buckets"][bucket] = clusters

    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for b, cs in out["buckets"].items():
        print(f"{b}: 기사 {sum(c['count'] for c in cs)}건 → 묶음 {len(cs)}개")


if __name__ == "__main__":
    main()
