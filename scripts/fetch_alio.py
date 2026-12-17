"""ALIO(공공기관 경영정보 공개시스템)에서 기관 내부규정 최신본을 받아 data/raw/alio/에 저장하고,
출처를 data/sources.csv에 기록한다.

실행:  python scripts/fetch_alio.py
옵션:  python scripts/fetch_alio.py --org 한국산업단지공단 --titles 여비규정 복무규정

ALIO 내부 API (사이트 화면이 쓰는 주소, 2026-12 확인)
- 목록:   /occasional/findRuleList.json?type=apbaNa&word=<기관명>&pageNo=N
- 상세:   /occasional/findRuleDtl.json?seq=<규정번호>  → bFiles = "파일번호|파일명,..." (개정 순)
- 다운로드: /download/rulefiledown.json?fileNo=<파일번호>
  주의: 일반 첨부용 /download/download.json?fileNo= 로 받으면 전혀 다른 파일이 내려온다 (실제로 겪음).

이용 조건: ALIO 저작권 정책(공공데이터법 제1조·제3조, 영리 포함 자유 이용).
원문 파일은 git에 올리지 않고(data/raw는 .gitignore), 출처 목록만 저장소에 남긴다.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from regulation_agent.ingestion.adapter.hwp import hwp_to_text  # noqa: E402

BASE = "https://www.alio.go.kr"
UA = {"User-Agent": "Mozilla/5.0 (regulation-agent study project)", "Referer": f"{BASE}/occasional/ruleList.do"}
OUT = ROOT / "data" / "raw" / "alio"
SOURCES = ROOT / "data" / "sources.csv"

# 가상 회사의 "출장·복무 도우미"에 필요한 규정 묶음 (같은 기관으로 통일해야 규정끼리 서로 참조가 맞는다)
DEFAULT_ORG = "한국산업단지공단"
DEFAULT_TITLES = ["여비규정", "복무규정", "공무수행을 위한 국외출장 운영지침", "유연근무제 운영 지침", "법인카드 사용지침"]

SIGNATURES = {b"\xd0\xcf\x11\xe0": "hwp", b"PK\x03\x04": "hwpx", b"%PDF": "pdf"}


def list_rules(org: str) -> list[dict]:
    rows, page = [], 1
    while True:
        d = requests.get(f"{BASE}/occasional/findRuleList.json",
                         params={"type": "apbaNa", "word": org, "pageNo": page}, headers=UA, timeout=30).json()["data"]
        rows += [x for x in d["result"] if x["pname"] == org]
        if page >= d["page"]["totalPage"]:
            return rows
        page += 1


def latest_file(seq: str) -> tuple[str, str]:
    d = requests.get(f"{BASE}/occasional/findRuleDtl.json", params={"seq": seq}, headers=UA, timeout=30).json()["data"]
    files = [f.split("|", 1) for f in d["bFiles"].split(",") if "|" in f]
    # 파일번호는 등록 순으로 커지므로 가장 큰 번호가 최신 개정본이다.
    no, name = max(files, key=lambda f: int(f[0]))
    return no, name


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", default=DEFAULT_ORG)
    ap.add_argument("--titles", nargs="+", default=DEFAULT_TITLES)
    args = ap.parse_args()

    rules = {r["title"].strip(): r for r in list_rules(args.org)}
    OUT.mkdir(parents=True, exist_ok=True)
    records = []
    for title in args.titles:
        r = rules.get(title)
        if not r:
            print(f"[건너뜀] {args.org}에 '{title}' 규정이 없습니다.")
            continue
        file_no, file_name = latest_file(r["seq"])
        body = requests.get(f"{BASE}/download/rulefiledown.json", params={"fileNo": file_no}, headers=UA, timeout=60).content
        kind = SIGNATURES.get(body[:4], "unknown")
        safe = re.sub(r"[^\w가-힣]+", "_", title).strip("_")
        path = OUT / f"{safe}.{kind}"
        path.write_bytes(body)

        # 받은 파일이 정말 그 규정인지 확인한다 (파일 이름만 믿지 않는다)
        check = "확인 안 함"
        if kind == "hwp":
            text = hwp_to_text(path)
            path.with_suffix(".txt").write_text(text, encoding="utf-8")
            head = text[:300].replace(" ", "")
            check = "일치" if title.replace(" ", "")[:4] in head else "제목 불일치 - 직접 확인 필요"
        print(f"{title:28s} {kind:5s} {len(body):>8,} bytes  개정 {r['ruleStDa']}  내용 확인: {check}")
        records.append({
            "org": args.org, "title": title, "category": r["insdRuleDivis"], "revised": r["ruleStDa"],
            "file": path.name, "file_name": file_name, "format": kind, "bytes": len(body), "check": check,
            "source": f"{BASE}/occasional/ruleDtl.do?seq={r['seq']}",
            "download": f"{BASE}/download/rulefiledown.json?fileNo={file_no}",
            "license": "ALIO 저작권 정책 (공공데이터법, 영리 포함 자유이용)",
            "collected": str(dt.date.today()),
        })

    with SOURCES.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0].keys()))
        w.writeheader()
        w.writerows(records)
    print(f"\n출처 기록: {SOURCES}")


if __name__ == "__main__":
    main()
