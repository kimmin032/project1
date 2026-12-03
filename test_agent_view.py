"""app.py 아래쪽 "에이전트 실행" 영역의 화면 테스트. AI는 가짜이고 네트워크는 막는다."""

from pathlib import Path

import pytest
import streamlit
from streamlit.testing.v1 import AppTest

import agent
import llm_client
from test_agent import GO, answer

APP = str(Path(__file__).parent / "app.py")


@pytest.fixture
def ai(monkeypatch):
    """가짜 AI. replies를 앞에서부터 돌려주고, 다 쓰면 "계속"이라고 답한다."""
    sent = []

    def blocked(*args, **kwargs):
        sent.append(1)
        raise AssertionError("테스트에서 진짜 AI를 부르면 안 된다")

    class Fake:
        replies = []
        calls = 0

        def __call__(self, prompt, system=""):
            self.calls += 1
            return self.replies.pop(0) if self.replies else GO

    fake = Fake()
    fake.replies = []
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setattr(llm_client.requests, "post", blocked)
    monkeypatch.setattr(agent, "ask_llm", fake)
    yield fake
    assert sent == []


def open_app():
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    return at


def run_agent(at, budget=None, impressions=None, max_rounds=None):
    for key, value in (("agent_budget", budget), ("agent_impressions", impressions),
                       ("agent_max_rounds", max_rounds)):
        if value is not None:
            at.number_input(key=key).set_value(value)
    at.button(key="agent_run").click().run()
    assert not at.exception
    return at


def texts(at):
    return "\n".join(element.value for element in at.text)


def everything(at):
    groups = (at.markdown, at.text, at.warning, at.info, at.caption)
    return "\n".join(element.value for group in groups for element in group)


def test_existing_screen_is_kept(ai):
    at = open_app()

    assert [area.label for area in at.text_area] == ["상품 설명"]
    assert "카피 만들기" in [button.label for button in at.button]


def test_inputs_have_defaults_and_limits(ai):
    at = open_app()

    budget = at.number_input(key="agent_budget")
    impressions = at.number_input(key="agent_impressions")
    rounds = at.number_input(key="agent_max_rounds")
    assert (budget.value, impressions.value, rounds.value) == (150000, 2000, 15)
    assert impressions.max == 20000
    assert rounds.max == 30
    assert at.button(key="agent_run").label == "에이전트 실행"
    assert ai.calls == 0


# 최대 라운드만 접는 영역 안에 있다
def test_only_max_rounds_is_folded(ai):
    at = open_app()

    folded = [widget.key for box in at.expander for widget in box.number_input]
    assert folded == ["agent_max_rounds"]


def test_duel_and_review_places_are_reserved(ai):
    text = everything(open_app())

    assert "대결 영역" in text
    assert "후기 말풍선" in text


@pytest.fixture
def charts(monkeypatch):
    """화면에 그린 altair 차트를 순서대로 모은다."""
    drawn = []
    real = streamlit.altair_chart

    def spy(chart, *args, **kwargs):
        drawn.append(chart)
        return real(chart, *args, **kwargs)

    monkeypatch.setattr(streamlit, "altair_chart", spy)
    return drawn


# 라운드가 끝날 때마다 그래프가 갱신된다
def test_chart_updates_every_round(ai, charts):
    run_agent(open_app(), impressions=1000, max_rounds=3)

    assert [sorted(set(c.data["라운드"])) for c in charts[:3]] == [[1], [1, 2], [1, 2, 3]]
    assert sorted(set(charts[2].data["안"])) == ["A안", "B안"]


# 가로축은 라운드 번호(순서형이라 소수 눈금이 없다), 세로축은 클릭률(%)
def test_chart_axes(ai, charts):
    run_agent(open_app(), impressions=1000, max_rounds=12)

    chart = charts[-1]
    encoding = chart.to_dict()["encoding"]
    assert (encoding["x"]["field"], encoding["x"]["type"]) == ("라운드", "ordinal")
    assert encoding["x"]["title"] == "라운드"
    assert (encoding["y"]["field"], encoding["y"]["type"]) == ("클릭률", "quantitative")
    assert encoding["y"]["title"] == "클릭률 (%)"
    assert encoding["color"]["scale"] == {"domain": ["A안", "B안"],
                                          "range": ["#ff6fa5", "#8cc152"]}
    # 라운드 번호는 정수라서 10라운드가 2라운드보다 뒤에 온다
    assert chart.data["라운드"].dtype.kind == "i"
    last = chart.data.iloc[-1]
    assert 0.5 < last["클릭률"] < 5  # 비율이 아니라 % 값


def test_table_shows_cumulative_rates(ai):
    at = run_agent(open_app(), impressions=1000, max_rounds=3)

    table = at.table[0].value
    last = list(agent.iter_rounds(impressions_per_round=1000, max_rounds=3))[-1]
    for name, side in (("A안", "a"), ("B안", "b")):
        row = table.loc[name]
        assert row["노출"] == "3,000"
        assert row["클릭"] == f"{last['clicks_' + side]:,}"
        assert row["클릭률"] == f"{last['clicks_' + side] / 3000:.2%}"


# 라운드마다 봤다 → 골랐다 → 이유, 코드가 바꿨으면 log
def test_decision_log(ai):
    ai.replies = [answer("할인", discount=35, reason="세게 할인"),
                  answer("계속", reason="더 본다")]

    at = run_agent(open_app(), impressions=1000, max_rounds=3)

    entries = [e.value for e in at.text if e.value.startswith("봤다:")]
    assert len(entries) == 3
    first, second = entries[0], entries[1]
    assert first.index("봤다:") < first.index("골랐다:") < first.index("이유:") < first.index("log:")
    assert "골랐다: 할인 20%" in first
    assert "log: 허용 밖 할인" in first
    assert "AI의 원래 이유: 세게 할인" in first
    assert "골랐다: 계속" in second and "이유: 더 본다" in second
    assert "log:" not in second
    assert "적용 할인 20%" in second


# AI가 쓴 글은 마크다운이나 HTML로 해석되는 곳에 넣지 않는다
def test_ai_reason_is_plain_text_only(ai):
    ai.replies = [answer("계속", reason="<b>x</b> [링크](http://example.com)")]

    at = run_agent(open_app(), impressions=1000, max_rounds=1)

    assert "[링크](http://example.com)" in texts(at)
    assert all("example.com" not in element.value for element in at.markdown)


def test_result_card_for_confirmed_winner(ai):
    ai.replies = [answer("할인", discount=10),
                  answer("우승 선언", winner="B", reason="B가 높다")]

    at = run_agent(open_app(), impressions=20000, max_rounds=5)

    text = texts(at)
    assert "우승안: B안" in text
    assert "할인율: 10%" in text
    assert "할인한 라운드: 2라운드 10%" in text
    for word in ("클릭률", "최소 표본", "충족", "p값", "B가 낫다", "B가 높다"):
        assert word in text
    assert not any("현재 1등" in w.value for w in at.warning)


# 제한에 걸려 끝나면 확인된 우승이 아니라고 알린다
def test_result_card_for_forced_winner(ai):
    at = run_agent(open_app(), impressions=1000, max_rounds=2)

    assert "우승안:" in texts(at)
    assert "할인율: 0%" in texts(at)
    assert "미달" in texts(at)
    assert any("확인된 우승이 아니라 현재 1등" in w.value for w in at.warning)


def test_budget_below_one_round_does_not_run(ai):
    at = run_agent(open_app(), budget=5000)

    assert ai.calls == 0
    assert any("10,000원" in w.value for w in at.warning)
    assert "우승안:" not in texts(at)


# 화면이 다시 그려져도 결과가 남고, AI를 다시 부르지 않는다
def test_result_survives_rerun(ai):
    at = run_agent(open_app(), impressions=1000, max_rounds=2)
    before, calls = texts(at), ai.calls

    at.run()

    assert texts(at) == before
    assert ai.calls == calls


def test_interrupted_run_is_marked(ai):
    records = list(agent.iter_rounds(impressions_per_round=1000, max_rounds=2))
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["agent_data"] = {"rounds": records[:1], "done": False}

    at.run()

    assert not at.exception
    assert any("중단됨" in w.value for w in at.warning)
    assert "봤다:" in texts(at)
    assert "우승안:" not in texts(at)


def test_without_key_runs_by_rule(ai, monkeypatch):
    monkeypatch.setattr(agent, "ask_llm", llm_client.ask_llm)

    at = run_agent(open_app())

    assert "우승안: B안" in texts(at)
    assert any("규칙 기반" in i.value for i in at.info)
