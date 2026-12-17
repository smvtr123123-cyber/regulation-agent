"""인수 테스트 단계 정의에서 함께 쓰는 작은 도구."""

import json
import re


def won(text) -> int:
    """'224,000' / '224000' → 224000"""
    return int(str(text).replace(",", ""))


def kv_args(text: str) -> dict:
    """시나리오 문장의 인자 표기 'grade="1급", nights=2, official_car=true' → dict"""
    out = {}
    for k, v in re.findall(r'([a-z_]+)=("[^"]*"|[A-Za-z0-9_.]+)', text):
        out[k] = json.loads(v) if v.startswith('"') or v in ("true", "false") else (float(v) if "." in v else int(v))
    return out
