"""한글(HWP 5.0) 문서에서 본문 텍스트를 뽑는다.

HWP 5.0 파일 구조 (한컴 공개 문서 기준)
- 파일 전체는 MS의 OLE 복합 문서(여러 '스트림'을 담은 작은 파일 시스템)다.
- FileHeader 스트림 36번째 바이트의 비트로 압축 여부(bit0)와 배포용 문서 여부(bit2)를 알 수 있다.
- 본문은 BodyText/Section0, Section1 ... 스트림에 있고, 압축돼 있으면 zlib(raw deflate)로 풀어야 한다.
- 스트림 안은 '레코드'의 연속이다. 레코드 헤더 4바이트 = 태그(10비트) + 레벨(10비트) + 크기(12비트).
- 문단 글자는 HWPTAG_PARA_TEXT(태그 67) 레코드에 UTF-16LE로 들어 있다.
  글자 코드가 32 미만이면 '제어 문자'로, 표·그림·각주 같은 개체 자리를 나타낸다 (대부분 8글자 크기).

표 안의 글자도 PARA_TEXT 레코드로 들어 있으므로 함께 뽑힌다 (표 모양은 사라지고 한 줄씩 나온다).
"""

from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path

import olefile

HWPTAG_PARA_TEXT = 67
# 8글자(16바이트)를 차지하는 확장·인라인 제어 문자. 9(탭)만 글자로 바꾸고 나머지는 건너뛴다.
EXTENDED_CTRL = {1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23}


class HwpError(Exception):
    pass


def _para_text(data: bytes) -> str:
    out: list[str] = []
    i = 0
    n = len(data) // 2
    while i < n:
        code = struct.unpack_from("<H", data, i * 2)[0]
        if code >= 32:
            out.append(chr(code))
            i += 1
        elif code in EXTENDED_CTRL:
            if code == 9:
                out.append("\t")
            i += 8
        else:
            if code in (10, 13):  # 줄바꿈, 문단 끝
                out.append("\n")
            i += 1
    return "".join(out)




HWPTAG_CTRL_HEADER = 71
HWPTAG_LIST_HEADER = 72
HWPTAG_TABLE = 77
CTRL_TABLE = b" lbt"  # 'tbl ' 을 리틀엔디언으로 저장한 값


class _Table:
    """표 하나. 셀 위치(행·열)와 병합 칸 수를 읽어 마크다운 표로 되살린다."""

    def __init__(self, level: int):
        self.level = level  # 표 컨트롤의 레벨. 이보다 깊은 레코드는 모두 이 표 안에 있다.
        self.rows = self.cols = 0
        self.cells: dict[tuple[int, int], tuple[int, int, list[str]]] = {}
        self.cur: list[str] | None = None

    def start_cell(self, data: bytes) -> None:
        # LIST_HEADER: 문단 수(2) + 속성(4) + ?(2) 다음에 열, 행, 열 병합, 행 병합 (각 2바이트)
        col, row, cspan, rspan = struct.unpack_from("<HHHH", data, 8)
        self.cur = []
        self.cells[(row, col)] = (max(rspan, 1), max(cspan, 1), self.cur)

    def render(self, nested: bool = False) -> str:
        """마크다운 표로 만든다. 표 안의 표(nested)는 '칸 / 칸' 형태의 줄 글로 만든다."""
        if not self.cells:
            return ""
        rows = max(self.rows, max(r + s for (r, _), (s, _, _) in self.cells.items()))
        cols = max(self.cols, max(c + s for (_, c), (_, s, _) in self.cells.items()))
        grid = [[""] * cols for _ in range(rows)]
        notes: list[str] = []
        for (r, c), (rs, cs, texts) in self.cells.items():
            text = "\n".join(t.replace("|", "/") for t in texts).strip()
            # 표 너비 전체를 차지하는 긴 '비고' 칸은 표 아래 문단으로 뺀다 (병합 칸마다 반복되지 않게)
            if cols > 2 and cs >= cols - 1 and len(text) > 60:
                notes.append(text)
                continue
            # 병합 칸: 짧은 값(머리글 등)은 모든 칸에 채워 행 하나만 봐도 뜻이 통하게, 긴 값은 첫 칸에만
            fill = len(text) <= 20
            for rr in range(r, min(r + rs, rows)):
                for cc in range(c, min(c + cs, cols)):
                    if fill or (rr == r and cc == c):
                        grid[rr][cc] = text
        lines: list[list[str]] = []
        for row in grid:
            parts = [cell.split("\n") for cell in row]
            multi = [len(p) for p in parts if len(p) > 1]
            # 여러 줄 칸이 2개 이상이고 줄 수가 모두 같을 때만 행으로 펼친다 (한 칸만 여러 줄이면 그냥 이어 붙임)
            counts = set(multi) if len(multi) >= 2 else set()
            if len(counts) == 1:
                # 한 칸 안에 여러 줄을 쌓아 행을 흉내 낸 표 (예: '임원/1급/2급 이하' 와 '30,000/25,000/25,000')
                # → 줄 수가 같으면 실제 행으로 펼친다. 줄이 하나뿐인 칸은 반복한다.
                n = counts.pop()
                for k in range(n):
                    lines.append([p[k] if len(p) == n else " ".join(p) for p in parts])
            else:
                lines.append([" ".join(p) for p in parts])
        lines = [[re.sub(r"\s+", " ", c).strip() for c in row] for row in lines if any(c.strip() for c in row)]
        if nested:
            body = "\n".join(" / ".join(c for c in row if c) for row in lines)
        else:
            md = ["| " + " | ".join(row) + " |" for row in lines]
            md.insert(1, "|" + "---|" * cols)
            body = "\n".join(md)
        return "\n".join([body, *notes]) if notes else body


def _iter_records(stream: bytes):
    pos = 0
    while pos + 4 <= len(stream):
        header = struct.unpack_from("<I", stream, pos)[0]
        pos += 4
        tag, level, size = header & 0x3FF, (header >> 10) & 0x3FF, (header >> 20) & 0xFFF
        if size == 0xFFF:
            size = struct.unpack_from("<I", stream, pos)[0]
            pos += 4
        yield tag, level, stream[pos : pos + size]
        pos += size


def _section_text(stream: bytes) -> list[str]:
    out: list[str] = []
    stack: list[_Table] = []

    def emit(text: str) -> None:
        if stack and stack[-1].cur is not None:
            stack[-1].cur.append(text)  # 표 안(중첩 표 포함)의 글자는 셀에 모은다
        else:
            out.append(text)

    for tag, level, data in _iter_records(stream):
        while stack and level <= stack[-1].level:  # 표 밖으로 나왔으면 표를 완성해 내보낸다
            table = stack.pop()
            md = table.render(nested=bool(stack))
            if md:
                emit(md)
        if tag == HWPTAG_CTRL_HEADER and data[:4] == CTRL_TABLE:
            stack.append(_Table(level))
        elif tag == HWPTAG_TABLE and stack:
            stack[-1].rows, stack[-1].cols = struct.unpack_from("<HH", data, 4)
        elif tag == HWPTAG_LIST_HEADER and stack and level == stack[-1].level + 1:
            stack[-1].start_cell(data)
        elif tag == HWPTAG_PARA_TEXT:
            t = _para_text(data).strip()
            if t:
                emit(t)
    while stack:
        table = stack.pop()
        md = table.render(nested=bool(stack))
        if md:
            emit(md)
    return out


def hwp_to_text(path: str | Path) -> str:
    path = Path(path)
    if not olefile.isOleFile(str(path)):
        raise HwpError(f"{path.name}: HWP 5.0(OLE) 형식이 아닙니다. HWPX라면 별도 처리가 필요합니다.")
    with olefile.OleFileIO(str(path)) as ole:
        flags = struct.unpack_from("<I", ole.openstream("FileHeader").read(), 36)[0]
        compressed = bool(flags & 0x1)
        if flags & 0x4:
            raise HwpError(f"{path.name}: 배포용(보안) 문서라 본문이 암호화돼 있습니다.")
        sections = sorted(
            (e for e in ole.listdir() if e[0] == "BodyText"),
            key=lambda e: int(e[1].removeprefix("Section")),
        )
        paras: list[str] = []
        for entry in sections:
            raw = ole.openstream(entry).read()
            if compressed:
                raw = zlib.decompress(raw, -15)
            paras.extend(_section_text(raw))
    return "\n".join(paras)
