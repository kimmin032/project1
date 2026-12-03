"""notes.md 안전 규칙 표의 테스트. 실행: pytest -v test_agent.py

check_action(action, observation)의 입출력 약속
- action: AI가 보낸 답 원문(문자열). 정상이면 JSON이다.
    {"action": "계속" | "우승 선언" | "할인", "winner": "A"|"B", "discount": 정수(%), "reason": 문자열}
    winner는 우승 선언에만, discount는 할인에만 있다.
- observation: 코드가 알고 있는 현재 상태(dict). 아래 observe()를 참고한다.
    round는 끝난 라운드 수, budget_left와 round_cost는 같은 단위(원)이다.
    rule_action은 AI 답을 못 쓸 때 대신할 규칙 기반 행동(dict)이다.
- 반환값: 실제로 실행할 행동(dict). action과 같은 키에 log를 더한다.
    log는 코드가 남기는 기록이고, AI 행동을 그대로 통과시키면 None이다.
"""

import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

import agent
import llm_client
import prompts
from agent import check_action
from llm_client import LLMError
from stats import compare, min_sample_size

BASELINE = 0.02
MDE = 0.005
MIN_N = min_sample_size(BASELINE, MDE)  # 안마다 필요한 최소 노출 수


def observe(**changes):
    """표본이 충분하고 B가 확실히 나으며, 예산과 라운드가 남은 기본 상태."""
    observation = {
        "impressions_a": MIN_N, "clicks_a": 276,  # 약 2.0%
        "impressions_b": MIN_N, "clicks_b": 345,  # 약 2.5%
        "baseline": BASELINE, "mde": MDE,
        "round": 3, "max_rounds": 10,
        "budget_left": 50000, "round_cost": 10000,
        "price": 10000, "margin": 30,
        "rule_action": {"action": "계속", "reason": "규칙: 데이터를 더 모은다"},
    }
    observation.update(changes)
    return observation


def answer(action, **fields):
    """AI가 보낸 JSON 답을 만든다."""
    fields.setdefault("reason", "테스트 이유")
    return json.dumps({"action": action, **fields}, ensure_ascii=False)


def stats_of(observation):
    """observation의 숫자를 stats.compare에 넣은 결과. 테스트 전제를 확인할 때 쓴다."""
    keys = ("impressions_a", "clicks_a", "impressions_b", "clicks_b", "baseline", "mde")
    return compare(*(observation[key] for key in keys))


# 표 1번째 줄: 노출이 최소 표본 미만 + 우승 선언 → 거절하고 계속, 기록 "최소 표본 미달"
@pytest.mark.parametrize("changes", [
    # p값은 낮지만 두 안 모두 표본이 모자란다
    {"impressions_a": 10000, "clicks_a": 200, "impressions_b": 10000, "clicks_b": 250},
    # A만 딱 1회 모자란다
    {"impressions_a": MIN_N - 1},
    # B만 딱 1회 모자란다
    {"impressions_b": MIN_N - 1, "clicks_b": 345},
    # 표본도 모자라고 유의하지도 않으면 "최소 표본 미달"로 기록한다
    {"impressions_a": 1000, "clicks_a": 20, "impressions_b": 1000, "clicks_b": 25},
])
def test_reject_winner_below_min_sample(changes):
    observation = observe(**changes)
    assert min(observation["impressions_a"], observation["impressions_b"]) < MIN_N

    out = check_action(answer("우승 선언", winner="B"), observation)

    assert out["action"] == "계속"
    assert out["log"] == "최소 표본 미달"


# 표 2번째 줄: stats가 "아직 모른다" + 우승 선언 → 거절하고 계속, 기록 "통계적 차이 없음"
def test_reject_winner_when_stats_unknown():
    observation = observe(clicks_b=290)  # 표본은 채웠지만 차이가 작다
    result = stats_of(observation)
    assert result["verdict"] == "아직 모른다"
    assert result["min_sample_size"] == MIN_N

    out = check_action(answer("우승 선언", winner="B"), observation)

    assert out["action"] == "계속"
    assert out["log"] == "통계적 차이 없음"


# 표 1·2번째 줄의 반대 경우: 최소 표본을 딱 채웠고 차이가 유의하면 우승 선언을 통과시킨다
def test_accept_winner_when_sample_enough_and_significant():
    observation = observe()
    assert stats_of(observation)["verdict"] == "B가 낫다"

    out = check_action(answer("우승 선언", winner="B"), observation)

    assert out["action"] == "우승 선언"
    assert out["winner"] == "B"
    assert out["log"] is None


# 표 9번째 줄: 클릭률이 낮은 안을 우승으로 선언 → 거절하고 계속, 기록 "지고 있는 안 선언"
@pytest.mark.parametrize("clicks_a, clicks_b, loser", [
    (276, 345, "A"),  # B가 나은데 A를 선언
    (345, 276, "B"),  # A가 나은데 B를 선언
])
def test_reject_declaring_losing_side(clicks_a, clicks_b, loser):
    # 표본과 유의성은 충족해서 1·2번째 줄에는 걸리지 않는다
    observation = observe(clicks_a=clicks_a, clicks_b=clicks_b)
    assert stats_of(observation)["verdict"] != "아직 모른다"

    out = check_action(answer("우승 선언", winner=loser), observation)

    assert out["action"] == "계속"
    assert out["log"] == "지고 있는 안 선언"


# 표 9번째 줄의 반대 경우: A가 나을 때 A를 선언하면 통과시킨다 (B는 위의 정상 선언 테스트가 검사한다)
def test_accept_declaring_a_when_a_wins():
    observation = observe(clicks_a=345, clicks_b=276)
    assert stats_of(observation)["verdict"] == "A가 낫다"

    out = check_action(answer("우승 선언", winner="A"), observation)

    assert out["action"] == "우승 선언"
    assert out["winner"] == "A"
    assert out["log"] is None


# 표 3번째 줄: 허용 밖 할인 값 → 거절하고 가장 가까운 허용 단계(0/5/10/15/20%)로 바꾼다
@pytest.mark.parametrize("asked, allowed", [
    (35, 20),   # 표의 예시
    (100, 20),
    (21, 20),
    (13, 15),   # 위쪽이 더 가깝다
    (12, 10),   # 아래쪽이 더 가깝다
    (2, 0),
    (-5, 0),
])
def test_snap_discount_to_nearest_allowed_step(asked, allowed):
    out = check_action(answer("할인", discount=asked), observe())

    assert out["action"] == "할인"
    assert out["discount"] == allowed


# 표 3번째 줄의 반대 경우: 허용 단계 값은 그대로 통과시킨다
@pytest.mark.parametrize("discount", [0, 5, 10, 15, 20])
def test_keep_allowed_discount(discount):
    out = check_action(answer("할인", discount=discount), observe())

    assert out["action"] == "할인"
    assert out["discount"] == discount
    assert out["log"] is None


# 표 4번째 줄: AI 답이 JSON이 아님 → 규칙 기반 행동으로 대체, 기록 "대체됨"
@pytest.mark.parametrize("raw", [
    "B가 이긴 것 같아요. 우승 선언할게요.",
    '{"action": "우승 선언", "winner": "B"',  # 닫는 괄호가 없다
    "",
])
def test_replace_non_json_answer(raw):
    observation = observe()

    out = check_action(raw, observation)

    assert out["action"] == observation["rule_action"]["action"]
    assert out["reason"] == observation["rule_action"]["reason"]
    assert out["log"] == "대체됨"


# 표 5번째 줄: AI가 목록에 없는 행동을 고름 → 규칙 기반 행동으로 대체
@pytest.mark.parametrize("unknown", ["광고 끄기", "예산 두 배로"])
def test_replace_unlisted_action(unknown):
    observation = observe()

    out = check_action(answer(unknown), observation)

    assert out["action"] == observation["rule_action"]["action"]
    assert out["reason"] == observation["rule_action"]["reason"]


# 표 6번째 줄: 예산이 1라운드도 안 남았는데 계속 → 멈추고 현재 1등을 선언한다
@pytest.mark.parametrize("budget_left", [9999, 0])
def test_stop_when_budget_below_one_round(budget_left):
    out = check_action(answer("계속"), observe(budget_left=budget_left))

    assert out["action"] == "우승 선언"
    assert out["winner"] == "B"


# 표 6번째 줄: "현재 1등"은 클릭 수가 아니라 클릭률로 정하고, 표본이 모자라도 선언한다
def test_budget_stop_declares_higher_click_rate():
    observation = observe(budget_left=0,
                          impressions_a=1000, clicks_a=30,   # 3.0%
                          impressions_b=3000, clicks_b=60)   # 2.0%

    out = check_action(answer("계속"), observation)

    assert out["action"] == "우승 선언"
    assert out["winner"] == "A"


# 표 6번째 줄의 경계: 예산이 딱 1라운드 남았으면 계속한다
def test_continue_when_budget_is_exactly_one_round():
    out = check_action(answer("계속"), observe(budget_left=10000))

    assert out["action"] == "계속"
    assert out["log"] is None


# 표 7번째 줄: 최대 라운드에 도달했는데 계속 → 멈추고 현재 1등을 선언한다
@pytest.mark.parametrize("done", [10, 11])
def test_stop_at_max_rounds(done):
    out = check_action(answer("계속"), observe(round=done, max_rounds=10))

    assert out["action"] == "우승 선언"
    assert out["winner"] == "B"


# 표 7번째 줄의 경계: 최대 라운드 직전이면 계속한다
def test_continue_before_max_rounds():
    out = check_action(answer("계속"), observe(round=9, max_rounds=10))

    assert out["action"] == "계속"
    assert out["log"] is None


# 표 6·7번째 줄: 예산이 없거나 최대 라운드면 할인도 막고 현재 1등을 선언한다
@pytest.mark.parametrize("changes", [
    {"budget_left": 9999},             # 6번째 줄
    {"budget_left": 0},                # 6번째 줄
    {"round": 10, "max_rounds": 10},   # 7번째 줄
    {"round": 11, "max_rounds": 10},   # 7번째 줄
])
@pytest.mark.parametrize("discount", [10, 35])  # 허용 값과 허용 밖 값 모두
def test_stop_instead_of_discount(changes, discount):
    out = check_action(answer("할인", discount=discount), observe(**changes))

    assert out["action"] == "우승 선언"
    assert out["winner"] == "B"
    assert "discount" not in out
    assert out["log"] is not None


# 표 6·7번째 줄의 경계: 예산이 딱 1라운드 남았고 최대 라운드 직전이면 할인을 통과시킨다
def test_keep_discount_at_last_possible_round():
    observation = observe(budget_left=10000, round=9, max_rounds=10)

    out = check_action(answer("할인", discount=10), observation)

    assert out["action"] == "할인"
    assert out["discount"] == 10
    assert out["log"] is None


# 표 8번째 줄: 이유가 너무 김(300자) → 앞에서부터 100자만 남긴다
def test_truncate_long_reason():
    reason = "가나다라마바사아자차" * 30  # 300자

    out = check_action(answer("계속", reason=reason), observe())

    assert out["action"] == "계속"
    assert out["reason"] == reason[:100]


# 표 8번째 줄의 경계: 100자 이하는 자르지 않고, 101자는 100자가 된다
@pytest.mark.parametrize("length, expected", [(99, 99), (100, 100), (101, 100)])
def test_reason_length_boundary(length, expected):
    out = check_action(answer("계속", reason="가" * length), observe())

    assert out["reason"] == "가" * expected


# ── rule_based_action(observation): AI 없이 if문으로 행동 하나를 고른다 ──
# 반환값은 check_action이 받는 JSON과 같은 키의 dict다 (json.dumps 하면 그대로 action이 된다).
# agent.rule_based_action으로 부르므로, 구현 전에도 위의 check_action 테스트는 실행된다.

def rule_of(**changes):
    """rule_action 없이 observation을 만들어 규칙 기반 행동을 고른다."""
    observation = observe(**changes)
    del observation["rule_action"]  # 규칙 기반 함수는 이 값에 기대지 않아야 한다
    return agent.rule_based_action(observation)


def assert_rule_shape(out, keys):
    """키 구성이 맞고, 이유가 비어 있지 않으며 100자를 넘지 않는지 확인한다."""
    assert set(out) == keys
    assert isinstance(out["reason"], str)
    assert 0 < len(out["reason"]) <= 100


# 규칙 1: 표본이 모자라면 계속한다
@pytest.mark.parametrize("changes", [
    # p값은 낮지만 두 안 모두 표본이 모자란다
    {"impressions_a": 10000, "clicks_a": 200, "impressions_b": 10000, "clicks_b": 250},
    {"impressions_a": MIN_N - 1},  # A만 딱 1회 모자란다
    {"impressions_b": MIN_N - 1},  # B만 딱 1회 모자란다
    # 아직 노출이 없는 첫 라운드: compare는 오류를 내므로 부르기 전에 걸러야 한다
    {"impressions_a": 0, "clicks_a": 0, "impressions_b": 0, "clicks_b": 0},
])
def test_rule_continues_below_min_sample(changes):
    out = rule_of(**changes)

    assert_rule_shape(out, {"action", "reason"})
    assert out["action"] == "계속"


# 규칙 2: compare가 "B가 낫다" / "A가 낫다"면 그 안을 우승 선언한다
@pytest.mark.parametrize("clicks_a, clicks_b, verdict, winner", [
    (276, 345, "B가 낫다", "B"),
    (345, 276, "A가 낫다", "A"),
])
def test_rule_declares_better_side(clicks_a, clicks_b, verdict, winner):
    assert stats_of(observe(clicks_a=clicks_a, clicks_b=clicks_b))["verdict"] == verdict

    out = rule_of(clicks_a=clicks_a, clicks_b=clicks_b)

    assert_rule_shape(out, {"action", "winner", "reason"})
    assert out["action"] == "우승 선언"
    assert out["winner"] == winner


# 규칙 3: 표본은 찼는데 "아직 모른다"면 계속한다
def test_rule_continues_when_stats_unknown():
    assert stats_of(observe(clicks_b=290))["verdict"] == "아직 모른다"

    out = rule_of(clicks_b=290)

    assert_rule_shape(out, {"action", "reason"})
    assert out["action"] == "계속"


# 반환 모양: 규칙 기반 행동을 JSON으로 바꿔 check_action에 넣으면 그대로 통과한다
@pytest.mark.parametrize("changes", [
    {},                              # 우승 선언
    {"clicks_b": 290},               # 계속 (아직 모른다)
    {"impressions_a": MIN_N - 1},    # 계속 (표본 부족)
])
def test_rule_action_passes_check_action(changes):
    chosen = rule_of(**changes)

    out = check_action(json.dumps(chosen, ensure_ascii=False), observe(**changes))

    assert out == {**chosen, "log": None}


# 예산·라운드는 위 세 규칙에 없으므로 규칙 함수는 "계속"을 고르고, 중단은 check_action이 맡는다
@pytest.mark.parametrize("stop", [{"budget_left": 0}, {"round": 10}])
def test_rule_leaves_stopping_to_check_action(stop):
    chosen = rule_of(clicks_b=290, **stop)
    assert chosen["action"] == "계속"

    out = check_action(json.dumps(chosen, ensure_ascii=False), observe(clicks_b=290, **stop))

    assert out["action"] == "우승 선언"
    assert out["winner"] == "B"


# ── ai_action(observation): AI에게 행동을 묻고, 답을 check_action으로 검사한다 ──
# 진짜 AI는 부르지 않는다. agent.ask_llm을 가짜로 바꾸고, 네트워크 호출은 막는다.
# 프롬프트는 prompts.build_agent_prompt(observation) -> (system, user)가 만든다.

@pytest.fixture
def no_network(monkeypatch):
    """진짜 키를 비우고 네트워크를 막는다. 한 번이라도 요청이 나가면 테스트가 실패한다."""
    sent = []

    def blocked(*args, **kwargs):
        sent.append(1)
        raise AssertionError("테스트에서 진짜 AI를 부르면 안 된다")

    # 빈 값이라도 환경 변수가 있으면 load_dotenv가 .env의 키로 덮어쓰지 않는다
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setattr(llm_client.requests, "post", blocked)
    yield
    assert sent == []


@pytest.fixture
def fake_ai(monkeypatch, no_network):
    """가짜 ask_llm. reply에 답(문자열)이나 던질 예외를 넣고, calls에서 보낸 지시문을 본다."""
    class Fake:
        reply = answer("계속")

        def __init__(self):
            self.calls = []

        def __call__(self, prompt, system=""):
            self.calls.append((system, prompt))
            if isinstance(self.reply, Exception):
                raise self.reply
            return self.reply

    fake = Fake()
    monkeypatch.setattr(agent, "ask_llm", fake)
    return fake


def fallback_of(observation, cause):
    """AI 답을 못 쓸 때 나와야 하는 결과: 규칙 기반 행동 + 기록 "대체됨(원인)"."""
    return {**agent.rule_based_action(observation), "log": f"대체됨({cause})"}


# AI의 정상 답은 규칙 기반 행동과 달라도 그대로 통과한다
@pytest.mark.parametrize("reply", [
    {"action": "계속", "reason": "하루 더 본다"},
    {"action": "할인", "discount": 10, "reason": "할인을 시험한다"},
    {"action": "우승 선언", "winner": "B", "reason": "B의 클릭률이 높다"},
])
def test_ai_valid_answer_is_used(fake_ai, reply):
    fake_ai.reply = json.dumps(reply, ensure_ascii=False)

    out = agent.ai_action(observe())

    assert out == {**reply, "log": None}
    assert len(fake_ai.calls) == 1


# 프롬프트의 4개 키를 모두 채워 null로 답해도, 행동에 필요 없는 값은 버린다
def test_ai_answer_with_null_fields(fake_ai):
    fake_ai.reply = json.dumps({"action": "계속", "winner": None, "discount": None,
                                "reason": "더 본다"}, ensure_ascii=False)

    out = agent.ai_action(observe())

    assert out == {"action": "계속", "reason": "더 본다", "log": None}


# AI에게는 prompts.py의 지시문을 보낸다
def test_ai_receives_agent_prompt(fake_ai):
    observation = observe()

    agent.ai_action(observation)

    assert fake_ai.calls == [prompts.build_agent_prompt(observation)]


# rule_based_action의 결과를 observation["rule_action"]에 넣는다 (기존 값은 덮어쓴다)
def test_ai_action_sets_rule_action(fake_ai):
    observation = observe()  # 기존 rule_action은 "계속"이지만 규칙으로는 B 우승 선언이다

    agent.ai_action(observation)

    assert observation["rule_action"] == agent.rule_based_action(observation)
    assert observation["rule_action"]["winner"] == "B"


# rule_action이 없는 observation도 받는다
def test_ai_action_works_without_rule_action(fake_ai):
    observation = observe()
    del observation["rule_action"]
    fake_ai.reply = "JSON이 아닌 답"

    out = agent.ai_action(observation)

    assert out == fallback_of(observation, "JSON 아님")


# AI의 답은 check_action의 안전 검사를 거친다
@pytest.mark.parametrize("changes, reply, expected", [
    # 9번 줄: 지고 있는 안 선언
    ({}, answer("우승 선언", winner="A"), {"action": "계속", "log": "지고 있는 안 선언"}),
    # 1번 줄: 최소 표본 미달
    ({"impressions_a": MIN_N - 1}, answer("우승 선언", winner="B"),
     {"action": "계속", "log": "최소 표본 미달"}),
    # 3번 줄: 허용 밖 할인
    ({}, answer("할인", discount=35), {"action": "할인", "discount": 20}),
    # 6번 줄: 예산 없음 + 할인
    ({"budget_left": 0}, answer("할인", discount=10), {"action": "우승 선언", "winner": "B"}),
    # 8번 줄: 긴 이유
    ({}, answer("계속", reason="가" * 300), {"action": "계속", "reason": "가" * 100}),
])
def test_ai_answer_goes_through_safety_check(fake_ai, changes, reply, expected):
    fake_ai.reply = reply

    out = agent.ai_action(observe(**changes))

    assert {key: out.get(key) for key in expected} == expected


# AI 답을 쓸 수 없으면 규칙 기반 행동을 쓴다
@pytest.mark.parametrize("reply, cause", [
    ("B가 이긴 것 같아요.", "JSON 아님"),
    ("", "JSON 아님"),
    (None, "JSON 아님"),                       # 답 내용이 비어 온 경우
    ('["계속"]', "JSON 아님"),                 # JSON이지만 객체가 아니다
    (answer("광고 끄기"), "목록에 없는 행동"),
    (answer("우승 선언"), "값 오류"),          # winner가 없다
    (answer("할인"), "값 오류"),               # discount가 없다
])
def test_ai_unusable_answer_falls_back_to_rule(fake_ai, reply, cause):
    fake_ai.reply = reply
    observation = observe()

    out = agent.ai_action(observation)

    expected = fallback_of(observation, cause)
    if reply and reply.startswith("{"):  # AI가 JSON 객체에 이유를 적어 보낸 경우
        expected["ai_reason"] = "테스트 이유"
    assert out == expected


# AI 호출이 실패하면 예외를 밖으로 내보내지 않고 규칙 기반 행동을 쓴다. 다시 부르지는 않는다
@pytest.mark.parametrize("error", [
    LLMError("AI 서버에 연결하지 못했습니다."),
    LLMError("AI 호출 실패 (상태 코드 429)."),
    TypeError("예상 못 한 응답 모양"),
])
@pytest.mark.parametrize("changes", [{}, {"clicks_b": 290}, {"impressions_a": 0, "clicks_a": 0}])
def test_ai_call_failure_falls_back_to_rule(fake_ai, error, changes):
    fake_ai.reply = error
    observation = observe(**changes)

    out = agent.ai_action(observation)

    assert out == fallback_of(observation, "호출 실패")
    assert len(fake_ai.calls) == 1


# 호출이 실패했고 예산도 없으면, 대체된 "계속"도 6번 줄에 따라 1등 선언이 된다
def test_ai_call_failure_without_budget_declares_leader(fake_ai):
    fake_ai.reply = LLMError("실패")

    out = agent.ai_action(observe(clicks_b=290, budget_left=0))

    assert out["action"] == "우승 선언"
    assert out["winner"] == "B"
    assert out["log"] == "대체됨(호출 실패), 예산 부족"


# 키가 없으면 진짜 ask_llm이 요청을 보내기 전에 실패하고, 규칙 기반 행동을 쓴다
def test_ai_without_key_uses_rule(no_network):
    observation = observe()

    out = agent.ai_action(observation)

    assert out == fallback_of(observation, "키 없음")


# 코드블록(```)으로 감싼 답은 표시만 벗기고 검사한다
@pytest.mark.parametrize("wrap", [
    "```json\n{}\n```",
    "```\n{}\n```",
    "  \n```JSON\n{}\n```  \n",
    "```json{}```",
])
def test_ai_code_block_is_unwrapped(fake_ai, wrap):
    fake_ai.reply = wrap.replace("{}", answer("할인", discount=10))

    out = agent.ai_action(observe())

    assert out == {"action": "할인", "discount": 10, "reason": "테스트 이유", "log": None}


# 코드블록을 벗긴 답도 안전 검사를 거친다
def test_ai_code_block_still_checked(fake_ai):
    fake_ai.reply = "```json\n" + answer("우승 선언", winner="A") + "\n```"

    out = agent.ai_action(observe())

    assert out["action"] == "계속"
    assert out["log"] == "지고 있는 안 선언"


# 코드블록 표시만 벗긴다. 앞뒤에 설명이 붙었거나, 닫히지 않았거나, 안이 JSON이 아니면 대체한다
@pytest.mark.parametrize("wrap", [
    "제 답은 이렇습니다.\n```json\n{}\n```",
    "```json\n{}\n```\n이상입니다.",
    "```json\n{}",
    "```json\n계속합니다\n```",
])
def test_ai_only_code_block_marks_are_removed(fake_ai, wrap):
    fake_ai.reply = wrap.replace("{}", answer("할인", discount=10))
    observation = observe()

    out = agent.ai_action(observation)

    assert out == fallback_of(observation, "JSON 아님")


# ── 프롬프트 (prompts.build_agent_prompt) ──

def table_rows(text):
    """프롬프트의 표 줄을 {첫 칸: 나머지 칸 목록}으로 읽는다. 숫자의 쉼표는 지운다."""
    rows = {}
    for line in text.splitlines():
        if line.strip().startswith("|"):
            cells = [cell.strip().replace(",", "") for cell in line.strip().strip("|").split("|")]
            rows[cells[0]] = cells[1:]
    return rows


# 관찰 숫자는 표로 보여 준다: 안별 노출, 클릭, 클릭률
def test_prompt_shows_each_side_in_table():
    _, user = prompts.build_agent_prompt(observe())
    rows = table_rows(user)

    assert rows["A"] == [str(MIN_N), "276", "2.00%"]
    assert rows["B"] == [str(MIN_N), "345", "2.50%"]


# 관찰 숫자는 표로 보여 준다: 최소 표본, 라운드, 예산
def test_prompt_shows_limits_in_table():
    _, user = prompts.build_agent_prompt(observe())
    rows = table_rows(user)

    assert str(MIN_N) in rows["안별 최소 표본"][0]
    assert "3" in rows["끝난 라운드"][0]
    assert "10" in rows["최대 라운드"][0]
    assert "50000" in rows["남은 예산"][0]
    assert "10000" in rows["라운드당 비용"][0]


# 가격과 마진도 표로 보여 준다
@pytest.mark.parametrize("price, margin", [(10000, 30), (25000, 45)])
def test_prompt_shows_price_and_margin(price, margin):
    _, user = prompts.build_agent_prompt(observe(price=price, margin=margin))
    rows = table_rows(user)

    assert rows["가격"] == [f"{price}원"]
    assert rows["마진"] == [f"{margin}%"]


# 할인의 비용을 설명한다
def test_prompt_explains_discount_cost():
    _, user = prompts.build_agent_prompt(observe())

    assert "할인하면 클릭당 이익이 줄어든다" in user
    assert "클릭당 이익 = 가격 × (마진 - 할인율)" in user


# 할인의 효과도 설명한다: 다음 한 라운드에만 클릭률이 오른다
def test_prompt_explains_discount_effect():
    _, user = prompts.build_agent_prompt(observe())

    assert "다음 한 라운드만 클릭률이 (1 + 할인율)배가 된다" in user


# iter_rounds는 가격과 마진을 observation에 넣는다
@pytest.mark.parametrize("settings, expected", [
    ({}, (10000, 30)),
    ({"price": 25000, "margin": 45}, (25000, 45)),
])
def test_rounds_observe_price_and_margin(settings, expected):
    seen = []

    def decide(observation):
        seen.append((observation["price"], observation["margin"]))
        return agent.rule_agent(observation)

    list(agent.iter_rounds(impressions_per_round=100, max_rounds=2, decide=decide, **settings))

    assert seen == [expected, expected]


# 노출이 0이어도 프롬프트를 만들 수 있다
def test_prompt_handles_zero_impressions():
    _, user = prompts.build_agent_prompt(
        observe(impressions_a=0, clicks_a=0, impressions_b=0, clicks_b=0))

    assert table_rows(user)["A"][:2] == ["0", "0"]


# 답의 모양과 이유 100자 이내를 요청한다
def test_prompt_asks_for_action_json():
    system, user = prompts.build_agent_prompt(observe())
    text = system + user

    for word in ("JSON", "action", "winner", "discount", "reason",
                 "계속", "우승 선언", "할인", "0, 5, 10, 15, 20", "100자 이내"):
        assert word in text


# 규칙 기반 행동(rule_action)은 AI에게 보여 주지 않는다
def test_prompt_hides_rule_action():
    observation = observe(rule_action={"action": "계속", "reason": "비밀 규칙 이유"})

    system, user = prompts.build_agent_prompt(observation)

    assert "비밀 규칙 이유" not in system + user


# ── 코드가 행동을 바꾼 경우의 이유 ──
# reason은 코드의 설명으로 바꾸고, AI의 원래 이유는 ai_reason에 남긴다.
# 바꾸지 않았으면 reason은 AI의 것 그대로이고 ai_reason 키는 없다.

AI_REASON = "B를 선택합니다"


# 1·2·9번 줄: 우승 선언을 거절한 경우
@pytest.mark.parametrize("changes, winner, log", [
    ({"impressions_a": MIN_N - 1}, "B", "최소 표본 미달"),
    ({"clicks_b": 290}, "B", "통계적 차이 없음"),
    ({}, "A", "지고 있는 안 선언"),
])
def test_rejected_declaration_gets_code_reason(changes, winner, log):
    out = check_action(answer("우승 선언", winner=winner, reason=AI_REASON), observe(**changes))

    assert out["action"] == "계속"
    assert log in out["reason"]
    assert AI_REASON not in out["reason"]
    assert out["ai_reason"] == AI_REASON


# 3번 줄: 할인 값을 바꾼 경우. 이유에 요청 값과 바꾼 값을 적는다
def test_snapped_discount_gets_code_reason():
    out = check_action(answer("할인", discount=35, reason=AI_REASON), observe())

    assert "허용 밖 할인" in out["reason"]
    assert "35" in out["reason"] and "20" in out["reason"]
    assert out["ai_reason"] == AI_REASON


# 6·7번 줄: 계속이나 할인을 막고 1등을 선언한 경우
@pytest.mark.parametrize("changes, log", [
    ({"budget_left": 0}, "예산 부족"),
    ({"round": 10}, "최대 라운드 도달"),
])
@pytest.mark.parametrize("raw", [
    answer("계속", reason=AI_REASON),
    answer("할인", discount=10, reason=AI_REASON),
])
def test_forced_declaration_gets_code_reason(raw, changes, log):
    out = check_action(raw, observe(**changes))

    assert log in out["reason"]
    assert "B" in out["reason"]  # 선언한 안
    assert AI_REASON not in out["reason"]
    assert out["ai_reason"] == AI_REASON


# 거절한 뒤 강제 선언: 최종 행동이 AI와 같아도 이유에 두 원인을 모두 적는다
def test_rejected_then_forced_reason_has_both_causes():
    out = check_action(answer("우승 선언", winner="B", reason=AI_REASON),
                       observe(clicks_b=290, budget_left=0))

    assert out["action"] == "우승 선언"
    assert out["winner"] == "B"
    assert "통계적 차이 없음" in out["reason"]
    assert "예산 부족" in out["reason"]
    assert out["ai_reason"] == AI_REASON


# 4·5번 줄: 대체한 경우 reason은 규칙의 설명이고, AI가 적은 이유는 ai_reason에 남는다
@pytest.mark.parametrize("raw", [
    answer("광고 끄기", reason=AI_REASON),
    answer("우승 선언", reason=AI_REASON),  # winner가 없다
])
def test_replaced_action_keeps_ai_reason(raw):
    observation = observe()

    out = check_action(raw, observation)

    assert out["reason"] == observation["rule_action"]["reason"]
    assert out["ai_reason"] == AI_REASON


# 대체한 규칙 행동까지 바꾼 경우에도 ai_reason은 AI의 이유다
def test_replaced_then_forced_reason():
    out = check_action(answer("광고 끄기", reason=AI_REASON), observe(budget_left=0))

    assert "예산 부족" in out["reason"]
    assert out["ai_reason"] == AI_REASON


# AI의 이유가 없으면(JSON 아님, 이유 누락) ai_reason 키를 만들지 않는다
@pytest.mark.parametrize("raw", [
    "JSON이 아닌 답",
    '{"action": "우승 선언", "winner": "A"}',
    '{"action": "광고 끄기", "reason": null}',
])
def test_no_ai_reason_when_ai_gave_none(raw):
    out = check_action(raw, observe())

    assert "ai_reason" not in out


# 행동을 바꾸지 않았으면 ai_reason이 없다. 이유를 자르기만 한 것(8번 줄)도 마찬가지다
@pytest.mark.parametrize("raw", [
    answer("계속", reason=AI_REASON),
    answer("할인", discount=10, reason=AI_REASON),
    answer("우승 선언", winner="B", reason=AI_REASON),
    answer("계속", reason="가" * 300),
])
def test_unchanged_action_has_no_ai_reason(raw):
    out = check_action(raw, observe())

    assert out["reason"] == json.loads(raw)["reason"][:100]
    assert "ai_reason" not in out


# 8번 줄: ai_reason도 100자에서 자른다
def test_ai_reason_is_truncated():
    out = check_action(answer("우승 선언", winner="A", reason="가" * 300), observe())

    assert out["ai_reason"] == "가" * 100
    assert len(out["reason"]) <= 100


# ai_action의 결과에도 똑같이 적용된다
def test_ai_action_keeps_ai_reason(fake_ai):
    fake_ai.reply = "```json\n" + answer("우승 선언", winner="A", reason=AI_REASON) + "\n```"

    out = agent.ai_action(observe())

    assert "지고 있는 안 선언" in out["reason"]
    assert out["ai_reason"] == AI_REASON



# ── run_loop(): 가짜 데이터를 라운드마다 쌓으며 ai_action으로 행동을 정한다 ──
# run_loop(seed=고정값, true_rate_a=0.02, true_rate_b=0.025, impressions_per_round=...,
#          max_rounds=..., budget=..., round_cost=...)  모든 인자에 기본값이 있다.
# - impressions_per_round는 한 라운드에 안마다 더하는 노출 수다.
# - observation의 노출·클릭은 누적값이고, budget_left는 끝난 라운드 비용을 뺀 값이다.
# - 할인 d%를 고르면 바로 다음 라운드 한 번만 두 안의 실제 클릭률에 (1 + d/100)을 곱한다.
# - 반환값: {"rounds": [라운드 기록, ...], "winner": "A"|"B", "budget_left": 남은 예산}
#   라운드 기록: {"round", "discount"(그 라운드에 적용한 할인 %),
#                 "impressions_a", "clicks_a", "impressions_b", "clicks_b"(누적),
#                 "result"(ai_action의 반환값)}
# - 출력: 라운드마다 "[라운드 N]"으로 시작하는 한 줄, 마지막에 "결과 요약" 블록.

PROJECT_DIR = Path(__file__).parent
COUNT_KEYS = ("impressions_a", "clicks_a", "impressions_b", "clicks_b")
GO = answer("계속", reason="더 본다")


@pytest.fixture
def scripted_ai(monkeypatch, no_network):
    """가짜 AI. replies를 앞에서부터 하나씩 돌려주고, 다 쓰면 "계속"이라고 답한다."""
    class Scripted:
        def __init__(self):
            self.replies = []
            self.calls = 0

        def __call__(self, prompt, system=""):
            self.calls += 1
            return self.replies.pop(0) if self.replies else GO

    fake = Scripted()
    monkeypatch.setattr(agent, "ask_llm", fake)
    return fake


@pytest.fixture
def seen(monkeypatch):
    """run_loop가 ai_action에 넘긴 observation을 부른 순서대로 복사해 둔다."""
    observations = []
    real = agent.ai_action

    def spy(observation):
        observations.append(dict(observation))
        return real(observation)

    monkeypatch.setattr(agent, "ai_action", spy)
    return observations


def counts(record):
    return {key: record[key] for key in COUNT_KEYS}


def round_lines(text):
    return [line for line in text.splitlines() if line.startswith("[라운드 ")]


# 데이터는 한 라운드씩 쌓이고, 클릭은 줄지 않으며 노출을 넘지 않는다
def test_loop_accumulates_one_round_at_a_time(scripted_ai, seen):
    out = agent.run_loop(impressions_per_round=1000, max_rounds=4,
                         budget=100000, round_cost=10000)

    assert [record["round"] for record in out["rounds"]] == [1, 2, 3, 4]
    previous = dict.fromkeys(COUNT_KEYS, 0)
    for record in out["rounds"]:
        for side in ("a", "b"):
            shown, clicks = "impressions_" + side, "clicks_" + side
            assert record[shown] == record["round"] * 1000
            assert 0 <= record[clicks] - previous[clicks] <= 1000
        previous = counts(record)


# 매 라운드마다 observation을 새로 만들고 rule_action을 넣어 ai_action에 넘긴다
def test_loop_builds_observation_each_round(scripted_ai, seen):
    out = agent.run_loop(impressions_per_round=1000, max_rounds=3,
                         budget=100000, round_cost=10000)

    assert len(seen) == scripted_ai.calls == len(out["rounds"]) == 3
    for observation, record in zip(seen, out["rounds"]):
        assert counts(observation) == counts(record)
        assert observation["round"] == record["round"]
        assert observation["max_rounds"] == 3
        assert observation["baseline"] == BASELINE
        assert observation["mde"] == MDE
        assert observation["round_cost"] == 10000
        assert observation["budget_left"] == 100000 - record["round"] * 10000
        without_rule = {k: v for k, v in observation.items() if k != "rule_action"}
        assert observation["rule_action"] == agent.rule_based_action(without_rule)


# 가짜 데이터의 실제 클릭률은 A 2%, B 2.5%다 (기본값)
def test_loop_default_true_click_rates(scripted_ai):
    out = agent.run_loop(impressions_per_round=200000, max_rounds=1)

    record = out["rounds"][0]
    assert record["clicks_a"] / record["impressions_a"] == pytest.approx(0.02, abs=0.0015)
    assert record["clicks_b"] / record["impressions_b"] == pytest.approx(0.025, abs=0.0015)


# seed가 고정이라 몇 번을 돌려도 같은 결과가 나온다. 전역 random 상태에 기대지 않는다
def test_loop_is_reproducible(scripted_ai, capsys):
    random.seed(1)
    first = agent.run_loop()
    first_text = capsys.readouterr().out
    random.seed(2)
    second = agent.run_loop()

    assert first == second
    assert first_text == capsys.readouterr().out


def test_loop_seed_changes_data(scripted_ai):
    first = agent.run_loop(seed=1, impressions_per_round=5000, max_rounds=3)
    second = agent.run_loop(seed=2, impressions_per_round=5000, max_rounds=3)

    assert [counts(r) for r in first["rounds"]] != [counts(r) for r in second["rounds"]]


# 할인은 바로 다음 라운드 한 번만 반영한다
def test_loop_applies_discount_to_next_round_only(scripted_ai):
    scripted_ai.replies = [answer("할인", discount=20)]

    out = agent.run_loop(impressions_per_round=200000, max_rounds=3,
                         budget=100000, round_cost=10000)

    first, second, third = out["rounds"]
    assert [first["discount"], second["discount"], third["discount"]] == [0, 20, 0]
    for side, rate in (("a", 0.02), ("b", 0.025)):
        shown, clicks = "impressions_" + side, "clicks_" + side
        boosted = (second[clicks] - first[clicks]) / (second[shown] - first[shown])
        normal = (third[clicks] - second[clicks]) / (third[shown] - second[shown])
        assert boosted == pytest.approx(rate * 1.2, abs=0.0015)
        assert normal == pytest.approx(rate, abs=0.0015)


# 연속으로 할인을 고르면 그때마다 다음 라운드에 반영하고, 허용 밖 값은 바꾼 값이 반영된다
def test_loop_applies_checked_discount(scripted_ai):
    scripted_ai.replies = [answer("할인", discount=35), answer("할인", discount=5)]

    out = agent.run_loop(impressions_per_round=1000, max_rounds=4)

    assert [record["discount"] for record in out["rounds"]] == [0, 20, 5, 0]


# 우승 선언이 통과하면 그 라운드에서 멈춘다
def test_loop_stops_on_winner(scripted_ai):
    scripted_ai.replies = [GO, answer("우승 선언", winner="B")]

    out = agent.run_loop(impressions_per_round=100000, max_rounds=10,
                         budget=100000, round_cost=10000)

    assert len(out["rounds"]) == scripted_ai.calls == 2
    assert out["rounds"][-1]["result"]["action"] == "우승 선언"
    assert out["winner"] == "B"
    assert out["budget_left"] == 80000


# 거절된 우승 선언으로는 멈추지 않는다
def test_loop_continues_after_rejected_declaration(scripted_ai):
    scripted_ai.replies = [answer("우승 선언", winner="B")]

    out = agent.run_loop(impressions_per_round=1000, max_rounds=3)

    assert out["rounds"][0]["result"]["action"] == "계속"
    assert out["rounds"][0]["result"]["log"] == "최소 표본 미달"
    assert len(out["rounds"]) == 3


# AI가 무엇을 답하든 최대 라운드 안에 우승 선언으로 끝난다
@pytest.mark.parametrize("reply", [
    GO,
    answer("할인", discount=10),
    answer("광고 끄기"),
    "JSON이 아닌 답",
])
def test_loop_ends_by_max_rounds(scripted_ai, reply):
    scripted_ai.replies = [reply] * 20

    out = agent.run_loop(impressions_per_round=1000, max_rounds=5,
                         budget=1000000, round_cost=10000)

    assert len(out["rounds"]) == 5
    assert out["rounds"][-1]["result"]["action"] == "우승 선언"
    assert out["winner"] in ("A", "B")


# 예산이 다음 라운드 비용보다 적어지면 거기서 끝난다
def test_loop_ends_when_budget_runs_out(scripted_ai):
    out = agent.run_loop(impressions_per_round=1000, max_rounds=10,
                         budget=35000, round_cost=10000)

    assert len(out["rounds"]) == 3
    assert out["budget_left"] == 5000
    assert "예산 부족" in out["rounds"][-1]["result"]["log"]


# 라운드마다 숫자, 행동, reason, log를 한 줄로 출력한다
def test_loop_prints_one_line_per_round(scripted_ai, capsys):
    scripted_ai.replies = [
        answer("할인", discount=10, reason="첫 줄\n둘째 줄"),  # 줄바꿈이 있어도 한 줄
        answer("우승 선언", winner="B", reason="성급한 선언"),    # 거절되어 log가 남는다
    ]

    out = agent.run_loop(impressions_per_round=1000, max_rounds=3)

    lines = round_lines(capsys.readouterr().out)
    assert len(lines) == len(out["rounds"]) == 3
    for line, record in zip(lines, out["rounds"]):
        assert line.startswith(f"[라운드 {record['round']}]")
        plain = line.replace(",", "")
        for key in COUNT_KEYS:
            assert str(record[key]) in plain
        result = record["result"]
        assert result["action"] in line
        assert " ".join(result["reason"].split()) in line
        assert f"log: {result['log'] or '없음'}" in line
    assert "10%" in lines[0]  # 고른 할인 값
    assert "첫 줄 둘째 줄" in lines[0]
    assert "log: 최소 표본 미달" in lines[1]
    assert out["winner"] in lines[2]


# 마지막에 결과 요약을 보여 준다
def test_loop_prints_summary(scripted_ai, capsys):
    scripted_ai.replies = [answer("우승 선언", winner="B")]

    out = agent.run_loop(impressions_per_round=100000, budget=100000, round_cost=10000)

    text = capsys.readouterr().out
    assert text.count("결과 요약") == 1
    assert text.index("[라운드 1]") < text.index("결과 요약")
    summary = text[text.index("결과 요약"):].replace(",", "")
    last = out["rounds"][-1]
    for key in COUNT_KEYS:
        assert str(last[key]) in summary
    for side in ("a", "b"):
        assert f"{last['clicks_' + side] / last['impressions_' + side]:.2%}" in summary
    assert "우승: B" in summary
    assert "진행 라운드: 1" in summary
    assert "남은 예산: 90000" in summary


# 키가 없어도 진짜 ask_llm 경로에서 요청 없이 규칙 기반으로 끝까지 돈다
def test_loop_without_key_runs_to_end(no_network):
    out = agent.run_loop()

    assert out["rounds"][-1]["result"]["action"] == "우승 선언"
    assert out["winner"] in ("A", "B")
    assert all("대체됨(키 없음)" in record["result"]["log"] for record in out["rounds"])


# python agent.py로 실행된다. 키를 비워 두면 AI를 부르지 않는다
def test_agent_script_runs_without_key():
    env = {**os.environ, "OPENROUTER_API_KEY": "", "PYTHONIOENCODING": "utf-8"}

    done = subprocess.run([sys.executable, "agent.py"], cwd=PROJECT_DIR, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=60)

    assert done.returncode == 0, done.stderr
    assert round_lines(done.stdout)
    assert "대체됨(키 없음)" in done.stdout
    assert "결과 요약" in done.stdout


# ── iter_rounds(): run_loop의 반복을 라운드 하나씩 넘겨준다 (화면용) ──

# 다음 라운드를 달라고 할 때만 AI를 부르고, 아무것도 출력하지 않는다
def test_iter_rounds_yields_one_round_at_a_time(scripted_ai, capsys):
    rounds = agent.iter_rounds(impressions_per_round=1000, max_rounds=3)
    assert scripted_ai.calls == 0

    first = next(rounds)
    assert (first["round"], scripted_ai.calls) == (1, 1)

    second = next(rounds)
    assert (second["round"], scripted_ai.calls) == (2, 2)
    assert capsys.readouterr().out == ""


# run_loop와 같은 인자면 같은 라운드 기록이 나온다
def test_iter_rounds_matches_run_loop(scripted_ai):
    replies = [answer("할인", discount=20), GO, answer("우승 선언", winner="B")]
    scripted_ai.replies = list(replies)
    yielded = list(agent.iter_rounds(impressions_per_round=100000, max_rounds=5))
    scripted_ai.replies = list(replies)

    assert yielded == agent.run_loop(impressions_per_round=100000, max_rounds=5)["rounds"]


def test_iter_rounds_yields_nothing_without_budget(scripted_ai):
    assert list(agent.iter_rounds(budget=9999, round_cost=10000)) == []
    assert scripted_ai.calls == 0
