"""사내 규정 도우미 — Streamlit 채팅 화면 (입력 채널).

실행: uv run streamlit run app/streamlit_app.py
- LangGraph 에이전트(conversation/application/graph_agent.py)를 쓰고, 브라우저 탭마다 대화방(thread_id)을 따로 둔다 → 이어지는 질문 가능.
- 답변 아래에 '에이전트가 쓴 도구와 결과'를 펼쳐 볼 수 있게 해서, 왜 그 답이 나왔는지 확인할 수 있다.
"""

from __future__ import annotations

import csv
import json
import uuid

import requests
import streamlit as st

from ..conversation.application import graph_agent
from ..shared.config import CHAT_MODEL as MODEL
from ..shared.config import OLLAMA, SOURCES

TOOL_LABEL = {"calculate_travel_expense": "🧮 여비 계산기", "search_regulation": "🔎 규정 검색"}
EXAMPLES = [
    "부산으로 2박 3일 출장, KTX 왕복 12만원, 호텔 1박 9만원이면 여비 얼마야?",
    "시내에서 3시간 외근하는데 공용차 타면 출장비는?",
    "법인카드 쓰고 영수증은 언제까지 내야 해?",
    "출장 다녀와서 여비 정산은 며칠 안에 해야 돼?",
]

@st.cache_data(ttl=30)
def ollama_ok() -> bool:
    try:
        names = [m["name"] for m in requests.get(f"{OLLAMA}/api/tags", timeout=3).json()["models"]]
        return any(n.startswith(MODEL) for n in names) and any(n.startswith("bge-m3") for n in names)
    except requests.RequestException:
        return False


@st.cache_data
def sources() -> list[dict]:
    with open(SOURCES, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def new_chat() -> None:
    st.session_state.thread = uuid.uuid4().hex
    st.session_state.history = []


def show_steps(steps: list[dict], seconds: float) -> None:
    if not steps:
        st.caption(f"도구 사용 없음 · {seconds:.1f}초")
        return
    names = " → ".join(TOOL_LABEL.get(s["tool"], s["tool"]) for s in steps)
    with st.expander(f"에이전트가 쓴 도구: {names} · {seconds:.1f}초"):
        for s in steps:
            st.markdown(f"**{TOOL_LABEL.get(s['tool'], s['tool'])}**")
            st.code(json.dumps(s["args"], ensure_ascii=False, indent=1), language="json")
            st.text(s["result"][:2500])


def main() -> None:
    st.set_page_config(page_title="사내 규정 도우미", page_icon="📘", layout="centered")
    if "thread" not in st.session_state:
        new_chat()

    # ── 사이드바 ─────────────────────────────────────────────
    with st.sidebar:
        st.header("📘 사내 규정 도우미")
        st.caption("한국산업단지공단 공개 규정(ALIO) 기반 학습용 데모입니다. 실제 지급액은 담당 부서에 확인하세요.")
        if ollama_ok():
            st.success(f"모델 준비됨 · {MODEL} (내 PC)")
        else:
            st.error("Ollama가 꺼져 있거나 모델이 없습니다. Ollama를 실행해 주세요.")
        st.button("🧹 새 대화", on_click=new_chat, use_container_width=True)
        st.subheader("검색 대상 규정")
        for r in sources():
            st.markdown(f"- [{r['title']}]({r['source']}) · {r['revised']}")
        st.caption("출처: ALIO 공공기관 내부규정 (공공데이터법, 자유이용)")

    # ── 대화 ────────────────────────────────────────────────
    st.title("출장·복무 규정 도우미")
    st.caption("여비 금액은 계산기 도구로, 규정 내용은 조항 검색으로 답하고 근거 조항을 밝힙니다. 앞 대화를 기억합니다.")

    for turn in st.session_state.history:
        with st.chat_message(turn["role"]):
            st.markdown(turn["content"])
            if turn["role"] == "assistant":
                show_steps(turn["steps"], turn["seconds"])

    if not st.session_state.history and "pending" not in st.session_state:
        st.write("예시 질문")
        cols = st.columns(2)
        for i, ex in enumerate(EXAMPLES):
            if cols[i % 2].button(ex, key=f"ex{i}", use_container_width=True):
                st.session_state.pending = ex
                st.rerun()

    question = st.chat_input("규정이나 출장비를 물어보세요") or st.session_state.pop("pending", None)
    if question:
        st.session_state.history.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            with st.spinner("규정을 확인하는 중…"):
                try:
                    r = graph_agent.run(question, thread_id=st.session_state.thread)
                    answer, steps, secs = r.answer, [s.__dict__ for s in r.steps], r.seconds
                except Exception as e:  # Ollama 꺼짐, 검색 색인 잠금(다른 프로그램이 사용 중) 등
                    answer, steps, secs = f"⚠️ 처리 중 오류가 났습니다: {e}", [], 0.0
            st.markdown(answer)
            show_steps(steps, secs)
        st.session_state.history.append({"role": "assistant", "content": answer, "steps": steps, "seconds": secs})
