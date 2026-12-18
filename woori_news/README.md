# 우리은행 데일리 뉴스 리포트

구글 뉴스 RSS에서 우리은행·경쟁사 기사를 모아 같은 사건끼리 묶고, 이슈별 기사 수만 적은 리포트를 만든다.

1. `collect.py 2026-12-17 -o raw.json` — `config.json`의 키워드로 해당 날짜(KST) 기사 수집
2. `cluster.py raw.json -o clusters.json` — 잡음 제거, 분류 칸 나누기, 비슷한 제목끼리 1차 묶기 (기사 수는 코드로 셈)
3. `labels.json` 작성 — 같은 사건 묶음 합치기, 이슈 이름·분야 붙이기 (AI가 2차 검토)
4. `render.py clusters.json labels.json --history history.csv -o report.html` — 기사 수 합산, 추세 계산, HTML 리포트 생성
