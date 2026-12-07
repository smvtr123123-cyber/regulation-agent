"""규정 텍스트를 '조항' 단위 청크로 자른다 (2주차 RAG의 검색 단위).

왜 조항 단위인가?
- 규정 질문의 정답은 거의 항상 "제N조"에 있다. 글자 수로 자르면 조항이 중간에 끊기거나 두 조항이 섞여
  근거 조항 번호를 정확히 인용할 수 없다.
- 각 청크 앞에 "[규정명 제N조(제목)]" 머리말을 붙여, 청크만 따로 떼어 봐도 출처를 알 수 있게 한다.

처리 규칙
- 앞부분(제목·개정 이력)은 버린다. "제N장"은 장 정보로만 기록한다.
- "부칙"은 대부분 시행일이라 이번 버전에서는 뺀다.
- "[별표N]" "[별지 …]"는 각각 별도 청크로 만든다 (금액표가 여기 있다).
- 너무 긴 조항(MAX_CHARS 초과)은 항(①②…) 경계에서 나누고, 머리말에 "(계속)"을 붙인다.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

MAX_CHARS = 1200
ARTICLE = re.compile(r"^(제\s*(\d+)\s*조(?:\s*의\s*(\d+))?)\s*[\(（]([^)）]{1,40})[\)）]")
CHAPTER = re.compile(r"^제\s*\d+\s*장\s*\S")
APPENDIX = re.compile(r"^[\[〔]\s*(별표|별지)[^\]〕]*[\]〕]")  # [별표1] 과 〔별표5〕 두 표기 모두
SUPPLEMENT = re.compile(r"^부\s*칙")
PARAGRAPH = re.compile(r"(?=[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮])")


@dataclass
class Chunk:
    id: str
    doc: str
    kind: str  # article(조항) | appendix(별표) | form(별지 서식: 빈 양식이라 검색에서 제외 가능)
    article: str  # 제16조, 제3조의2, 별표1 ...
    title: str
    chapter: str
    text: str  # 머리말 포함, 임베딩·LLM에 그대로 넣는 글


def _norm_article(no: str, sub: str | None) -> str:
    return f"제{no}조" + (f"의{sub}" if sub else "")


def _split_long(head: str, body: str) -> list[str]:
    if len(body) <= MAX_CHARS:
        return [body]
    parts, cur = [], ""
    for piece in PARAGRAPH.split(body):
        if cur and len(cur) + len(piece) > MAX_CHARS:
            parts.append(cur)
            cur = ""
        cur += piece
    parts.append(cur)
    return parts


def chunk_text(doc: str, text: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    chapter = ""
    cur: dict | None = None  # 지금 모으고 있는 조항/별표
    mode = "preamble"

    def flush() -> None:
        if not cur or not cur["lines"]:
            return
        body = "\n".join(cur["lines"]).strip()
        label = f"{cur['article']}({cur['title']})" if cur["kind"] == "article" else cur["title"]
        pieces = _split_long(label, body) if cur["kind"] == "article" else [body]
        for i, piece in enumerate(pieces):
            head = f"[{doc} {label}{' (계속)' if i else ''}]"
            if cur["chapter"]:
                head += f" {cur['chapter']}"
            chunks.append(Chunk(
                id=f"{doc}:{cur['article']}" + (f"#{i + 1}" if len(pieces) > 1 else ""),
                doc=doc, kind=cur["kind"], article=cur["article"], title=cur["title"],
                chapter=cur["chapter"], text=f"{head}\n{piece.strip()}",
            ))

    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if APPENDIX.match(s):
            flush()
            mode = "appendix"
            m_app = APPENDIX.match(s)
            num = re.sub(r"\s+", "", m_app.group(0).strip("[]〔〕"))
            cur = {"kind": "form" if m_app.group(1) == "별지" else "appendix", "article": num, "title": num, "chapter": "", "lines": [s]}
            continue
        if SUPPLEMENT.match(s) and mode != "appendix":
            flush()
            cur, mode = None, "supplement"
            continue
        if mode == "supplement":
            continue
        if CHAPTER.match(s) and len(s) < 30 and mode != "appendix":
            flush()
            cur = None
            chapter = re.sub(r"\s+", " ", s)
            chapter = re.sub(r"(제\s*\d+\s*장)\s*", r"\1 ", chapter)
            mode = "main"
            continue
        m = ARTICLE.match(s)
        if m and mode != "appendix":
            flush()
            mode = "main"
            cur = {"kind": "article", "article": _norm_article(m.group(2), m.group(3)),
                   "title": m.group(4).strip(), "chapter": chapter, "lines": [s]}
            continue
        if cur is not None:
            cur["lines"].append(s)
    flush()
    return chunks


def chunk_dir(raw_dir: Path, out_path: Path) -> list[Chunk]:
    all_chunks: list[Chunk] = []
    for txt in sorted(raw_dir.glob("*.txt")):
        doc = txt.stem.replace("_", " ")
        all_chunks += chunk_text(doc, txt.read_text(encoding="utf-8"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for c in all_chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
    return all_chunks
