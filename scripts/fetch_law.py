"""국가법령정보센터(law.go.kr)에서 현행 법령 본문을 텍스트로 받아 data/raw/law/에 저장한다.

실행:  python scripts/fetch_law.py 공무원여비규정 국가공무원복무규정

법령 본문은 저작권법 제7조에 따라 저작권 보호 대상이 아니므로 자유롭게 쓸 수 있다.
(별표 서식 이미지 등은 제외하고 조문 텍스트만 저장한다.)
나중에 법령 Open API 승인이 나면 공식 API로 바꾼다.
"""

from __future__ import annotations

import datetime as dt
import html
import re
import sys
from pathlib import Path
from urllib.parse import quote

import requests

OUT = Path(__file__).resolve().parents[1] / "data" / "raw" / "law"
UA = {"User-Agent": "Mozilla/5.0 (regulation-agent study project)", "Referer": "https://www.law.go.kr/"}


def to_text(raw_html: str) -> str:
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", raw_html, flags=re.S)
    t = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    t = re.sub(r"[ \t\xa0]+", " ", t)
    lines = [ln.strip() for ln in t.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def fetch(name: str) -> Path:
    page_url = f"https://www.law.go.kr/법령/{name}"
    page = requests.get(f"https://www.law.go.kr/{quote('법령')}/{quote(name)}", headers=UA, timeout=30).text
    seq = re.search(r"lsiSeq[=:\"' ]+(\d+)", page)
    efyd = re.search(r"efYd = '(\d{8})", page)
    if not seq:
        raise SystemExit(f"{name}: lsiSeq를 찾지 못했습니다 (법령 이름을 띄어쓰기 없이 정확히 입력)")
    data = {"lsiSeq": seq.group(1), "chrClsCd": "010202", "ancYnChk": "0"}
    if efyd:
        data["efYd"] = efyd.group(1)
    body = requests.post("https://www.law.go.kr/LSW/lsInfoR.do", data=data, headers=UA, timeout=30).text
    text = to_text(body)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.txt"
    header = f"# 출처: {page_url} (lsiSeq={seq.group(1)})\n# 수집일: {dt.date.today()}\n\n"
    path.write_text(header + text + "\n", encoding="utf-8")
    print(f"{name}: {len(text):,}자 → {path}")
    return path


if __name__ == "__main__":
    for n in sys.argv[1:] or ["공무원여비규정", "국가공무원복무규정"]:
        fetch(n)
