"""규정 지식 도메인: 인용 파싱·검증 (BC-2, I-07)."""

from regulation_agent.knowledge.domain.model import Hit, article_ids_in_text, invalid_citations, parse_citations

TOOL_TEXT = "[여비규정 제16조(국내여비)] 일비는 …\n\n[여비규정 별표1] 국내 여비 지급표 …\n\n[복무규정 제21조의2(병가)] …"


def test_parse_citations_dedup_and_normalize():
    ans = "…입니다.\n근거: [여비규정 제 16 조], [여비규정 별표 1], [여비규정 제16조]"
    assert parse_citations(ans) == ["여비규정:제16조", "여비규정:별표1"]


def test_article_ids_in_tool_text():
    assert article_ids_in_text(TOOL_TEXT) == {"여비규정:제16조", "여비규정:별표1", "복무규정:제21조의2"}


def test_invalid_citations_with_ids_and_hits():
    cites = ["여비규정:제16조", "여비규정:제99조"]
    assert invalid_citations(cites, article_ids_in_text(TOOL_TEXT)) == ["여비규정:제99조"]
    hits = [Hit("여비규정:제16조#1", 1.0, "", "여비규정", "제16조", "국내여비")]  # 긴 조항 조각 번호는 무시
    assert invalid_citations(cites, hits) == ["여비규정:제99조"]
