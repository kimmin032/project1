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

import pytest

import agent
from agent import check_action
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
