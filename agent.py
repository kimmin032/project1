"""AI나 규칙으로 행동을 고르고, notes.md의 안전 규칙 표로 검사하는 파일.

observation의 구성은 test_agent.py의 설명과 observe()를 참고한다.
python agent.py로 실행하면 가짜 데이터로 run_loop()를 돌린다.
"""

import json
import math
import random
import re

from llm_client import LLMKeyError, ask_llm
from prompts import build_agent_prompt
from stats import A_WINS, B_WINS, UNKNOWN, compare, min_sample_size

CONTINUE = "계속"
DECLARE = "우승 선언"
DISCOUNT = "할인"

DISCOUNT_STEPS = (0, 5, 10, 15, 20)
MAX_REASON_LENGTH = 100
REPLACED = "대체됨"

# run_loop의 기본값
SEED = 42
TRUE_RATE_A = 0.02
TRUE_RATE_B = 0.025
BASELINE = 0.02
MDE = 0.005
IMPRESSIONS_PER_ROUND = 2000  # 한 라운드에 안마다 더하는 노출 수
MAX_ROUNDS = 15
ROUND_COST = 10000  # 원
BUDGET = MAX_ROUNDS * ROUND_COST
PRICE = 10000  # 원
MARGIN = 30    # %. 할인율과 같은 단위로 두어 계산에 소수 오차가 생기지 않게 한다

# 답 전체가 ``` 또는 ```json 코드블록 하나로 감싸진 경우
_CODE_BLOCK = re.compile(r"\A\s*```(?:json)?(.*)```\s*\Z", re.DOTALL | re.IGNORECASE)


def _parse(raw):
    """JSON 객체면 dict, 아니면 None."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _is_usable(action):
    """목록에 있는 행동이고, 그 행동에 필요한 값이 제대로 들어 있는지 본다."""
    name = action.get("action")
    if name == CONTINUE:
        return True
    if name == DECLARE:
        return action.get("winner") in ("A", "B")
    if name == DISCOUNT:
        value = action.get("discount")
        if isinstance(value, float):
            return math.isfinite(value)
        return isinstance(value, int) and not isinstance(value, bool)
    return False


def _leader(observation):
    """클릭률이 더 높은 안. 노출이 0이면 클릭률 0으로 보고, 동률이면 A."""
    rate_a, rate_b = (
        observation["clicks_" + side] / observation["impressions_" + side]
        if observation["impressions_" + side] else 0
        for side in ("a", "b")
    )
    return "B" if rate_b > rate_a else "A"


def _rejection(winner, observation):
    """우승 선언을 거절할 이유. 통과면 None. 표의 1번, 2번, 9번 줄 순서로 검사한다."""
    baseline, mde = observation["baseline"], observation["mde"]
    shown = (observation["impressions_a"], observation["impressions_b"])
    if min(shown) < min_sample_size(baseline, mde):
        return "최소 표본 미달"

    verdict = compare(shown[0], observation["clicks_a"], shown[1], observation["clicks_b"],
                      baseline, mde)["verdict"]
    if verdict == UNKNOWN:
        return "통계적 차이 없음"
    if winner != ("A" if verdict == A_WINS else "B"):
        return "지고 있는 안 선언"
    return None


def rule_based_action(observation):
    """AI 없이 행동 하나를 고른다. check_action이 받는 JSON과 같은 키의 dict를 돌려준다.

    예산과 최대 라운드는 보지 않는다. 중단은 check_action의 6번, 7번 줄이 맡는다.
    """
    baseline, mde = observation["baseline"], observation["mde"]
    shown = (observation["impressions_a"], observation["impressions_b"])

    # compare는 노출이 0이면 오류를 내므로 표본 부족을 먼저 확인한다
    if min(shown) < min_sample_size(baseline, mde):
        return {"action": CONTINUE, "reason": "규칙: 최소 표본이 모자라 데이터를 더 모은다"}

    verdict = compare(shown[0], observation["clicks_a"], shown[1], observation["clicks_b"],
                      baseline, mde)["verdict"]
    if verdict == B_WINS:
        return {"action": DECLARE, "winner": "B", "reason": "규칙: 표본을 채웠고 B가 낫다"}
    if verdict == A_WINS:
        return {"action": DECLARE, "winner": "A", "reason": "규칙: 표본을 채웠고 A가 낫다"}
    return {"action": CONTINUE, "reason": "규칙: 표본은 찼지만 아직 모른다"}


# 안전 규칙 (번호는 notes.md 표의 줄 번호)
#  1번 줄: 노출이 최소 표본 미만인데 우승 선언 → 거절하고 계속, 기록 "최소 표본 미달"
#  2번 줄: stats가 "아직 모른다"인데 우승 선언 → 거절하고 계속, 기록 "통계적 차이 없음"
#  3번 줄: 허용 밖 할인 값 → 가장 가까운 허용 단계(0/5/10/15/20%)로 바꿈
#  4번 줄: AI 답이 JSON이 아님 → 규칙 기반 행동으로 대체, 기록 "대체됨"
#  5번 줄: AI가 목록에 없는 행동 → 규칙 기반 행동으로 대체
#  6번 줄: 예산이 1라운드도 안 남았는데 계속 또는 할인 → 멈추고 현재 1등 선언
#  7번 줄: 최대 라운드에 도달했는데 계속 또는 할인 → 멈추고 현재 1등 선언
#  8번 줄: 이유가 너무 김 → 100자에서 자름
#  9번 줄: 클릭률이 낮은 안을 우승 선언 → 거절하고 계속, 기록 "지고 있는 안 선언"
def check_action(action, observation):
    """AI의 답(문자열)을 검사해서 실제로 실행할 행동(dict)을 돌려준다. log는 통과면 None.

    코드가 행동을 바꾸면 reason은 코드(또는 대신 쓴 규칙)의 설명이 되고,
    AI가 적은 이유가 있으면 ai_reason에 남는다. 바꾸지 않았으면 ai_reason 키는 없다.
    """
    logs = []
    explanations = []  # 코드가 행동을 바꾼 설명

    # 4번, 5번 줄 (필요한 값이 빠졌거나 틀린 답도 같이 대체한다)
    chosen = _parse(action)
    ai_reason = str(chosen.get("reason") or "") if chosen else ""
    if chosen is None or not _is_usable(chosen):
        chosen = observation["rule_action"]
        logs.append(REPLACED)

    name = chosen["action"]
    out = {"action": name, "reason": str(chosen.get("reason") or "")}

    if name == DECLARE:
        # 1번, 2번, 9번 줄
        rejected = _rejection(chosen["winner"], observation)
        if rejected:
            out["action"] = CONTINUE
            logs.append(rejected)
            explanations.append(f"{rejected}: 우승 선언을 거절함")
        else:
            out["winner"] = chosen["winner"]
    elif name == DISCOUNT:
        # 3번 줄
        out["discount"] = min(DISCOUNT_STEPS, key=lambda step: abs(step - chosen["discount"]))
        if out["discount"] != chosen["discount"]:
            logs.append("허용 밖 할인")
            explanations.append(f"허용 밖 할인: {chosen['discount']}%를 {out['discount']}%로 바꿈")

    # 6번, 7번 줄: 할인이거나, 거절·대체되어 "계속"이 된 경우에도 더 진행할 수 없으면 멈춘다.
    # 강제 선언이므로 1번, 2번, 9번 줄의 검사는 하지 않는다.
    if out["action"] in (CONTINUE, DISCOUNT):
        stop = None
        if observation["budget_left"] < observation["round_cost"]:
            stop = "예산 부족"
        elif observation["round"] >= observation["max_rounds"]:
            stop = "최대 라운드 도달"
        if stop:
            out["action"] = DECLARE
            out.pop("discount", None)
            out["winner"] = _leader(observation)
            logs.append(stop)
            explanations.append(f"{stop}: 멈추고 현재 1등 {out['winner']}를 선언함")

    # 행동을 바꿨으면 이유도 바꾼다. 대체만 한 경우에는 규칙의 설명이 그대로 남는다.
    if explanations:
        out["reason"] = ", ".join(explanations)
    if logs and ai_reason:
        out["ai_reason"] = ai_reason[:MAX_REASON_LENGTH]

    # 8번 줄
    out["reason"] = out["reason"][:MAX_REASON_LENGTH]
    out["log"] = ", ".join(logs) or None
    return out


def _unusable_cause(reply):
    """AI 답을 쓸 수 없는 원인. 쓸 수 있으면 None."""
    data = _parse(reply)
    if data is None:
        return "JSON 아님"
    if data.get("action") not in (CONTINUE, DECLARE, DISCOUNT):
        return "목록에 없는 행동"
    if not _is_usable(data):
        return "값 오류"
    return None


def ai_action(observation):
    """AI에게 행동을 묻고 check_action으로 검사한 결과를 돌려준다. 예외를 밖으로 내보내지 않는다.

    observation["rule_action"]에는 규칙 기반 행동을 써넣는다.
    AI 답을 쓸 수 없으면 그 행동을 쓰고, 기록을 "대체됨(원인)"으로 남긴다.
    """
    observation["rule_action"] = rule_based_action(observation)
    system, user = build_agent_prompt(observation)

    reply, cause = "", None
    try:
        reply = ask_llm(user, system=system)
    except LLMKeyError:
        cause = "키 없음"
    except Exception:  # 어떤 이유로 실패해도 규칙 기반 행동으로 계속한다
        cause = "호출 실패"

    if isinstance(reply, str):
        block = _CODE_BLOCK.match(reply)
        if block:  # 코드블록 표시만 벗긴다
            reply = block.group(1)
    cause = cause or _unusable_cause(reply)

    result = check_action(reply, observation)
    if cause:
        result["log"] = result["log"].replace(REPLACED, f"{REPLACED}({cause})", 1)
    return result


def _clicks(rng, impressions, rate):
    """노출마다 rate의 확률로 클릭이 생긴다고 보고 클릭 수를 만든다."""
    return sum(rng.random() < rate for _ in range(impressions))


def _round_line(record):
    """라운드 하나의 누적 숫자, 행동, 이유, 기록을 한 줄로 만든다."""
    result = record["result"]
    return (f"[라운드 {record['round']}] "
            f"A 노출 {record['impressions_a']:,} 클릭 {record['clicks_a']:,} | "
            f"B 노출 {record['impressions_b']:,} 클릭 {record['clicks_b']:,} | "
            f"적용 할인 {record['discount']}% | "
            f"행동: {action_label(result)} | "
            f"reason: {' '.join(result['reason'].split())} | "
            f"log: {result['log'] or '없음'}")


def _print_summary(totals, rounds_run, winner, budget_left):
    print("\n결과 요약")
    print(f"우승: {winner or '없음'}")
    print(f"진행 라운드: {rounds_run}")
    for name, side in (("A", "a"), ("B", "b")):
        shown, clicks = totals["impressions_" + side], totals["clicks_" + side]
        rate = f"{clicks / shown:.2%}" if shown else "-"
        print(f"{name}안: 노출 {shown:,}, 클릭 {clicks:,}, 클릭률 {rate}")
    print(f"남은 예산: {budget_left:,}원")


def rule_agent(observation):
    """AI를 부르지 않는 에이전트. 규칙 기반 행동을 안전 규칙으로 검사한 결과를 돌려준다."""
    observation["rule_action"] = rule_based_action(observation)
    return check_action(json.dumps(observation["rule_action"], ensure_ascii=False), observation)


def iter_rounds(seed=SEED, true_rate_a=TRUE_RATE_A, true_rate_b=TRUE_RATE_B,
                impressions_per_round=IMPRESSIONS_PER_ROUND, max_rounds=MAX_ROUNDS,
                budget=BUDGET, round_cost=ROUND_COST, decide=None, price=PRICE, margin=MARGIN):
    """가짜 데이터를 라운드마다 쌓으며 ai_action으로 행동을 정하고, 라운드 기록을 하나씩 넘겨준다.

    우승 선언이 나오면 멈춘다. 아무것도 출력하지 않는다. decide를 주면 ai_action 대신 쓴다.
    price(원)와 margin(%)은 판단에 쓰도록 observation에 넣는다.
    할인 d%를 고르면 바로 다음 라운드 한 번만 두 안의 실제 클릭률에 (1 + d/100)을 곱한다.
    """
    rng = random.Random(seed)
    totals = {"impressions_a": 0, "clicks_a": 0, "impressions_b": 0, "clicks_b": 0}
    number, discount, budget_left = 0, 0, budget

    while number < max_rounds and budget_left >= round_cost:
        number += 1
        for side, rate in (("a", true_rate_a), ("b", true_rate_b)):
            totals["impressions_" + side] += impressions_per_round
            totals["clicks_" + side] += _clicks(rng, impressions_per_round,
                                                rate * (1 + discount / 100))
        budget_left -= round_cost

        observation = {
            **totals,
            "baseline": BASELINE, "mde": MDE,
            "round": number, "max_rounds": max_rounds,
            "budget_left": budget_left, "round_cost": round_cost,
            "price": price, "margin": margin,
        }
        observation["rule_action"] = rule_based_action(observation)
        result = (decide or ai_action)(observation)

        yield {"round": number, "discount": discount, **totals, "result": result}

        if "winner" in result:
            return
        discount = result.get("discount", 0)


def action_label(result):
    """행동을 "우승 선언 B", "할인 10%"처럼 한 덩어리 글자로 만든다."""
    if result["action"] == DECLARE:
        return f"{DECLARE} {result['winner']}"
    if result["action"] == DISCOUNT:
        return f"{DISCOUNT} {result['discount']}%"
    return result["action"]


def run_loop(seed=SEED, true_rate_a=TRUE_RATE_A, true_rate_b=TRUE_RATE_B,
             impressions_per_round=IMPRESSIONS_PER_ROUND, max_rounds=MAX_ROUNDS,
             budget=BUDGET, round_cost=ROUND_COST):
    """iter_rounds를 끝까지 돌리며 라운드마다 한 줄씩, 마지막에 결과 요약을 출력한다.

    반환값은 {"rounds": 라운드 기록 목록, "winner": "A"|"B"|None, "budget_left": 남은 예산}.
    winner가 None인 것은 한 라운드도 돌 수 없었던 경우뿐이다.
    """
    rounds = []
    for record in iter_rounds(seed, true_rate_a, true_rate_b, impressions_per_round,
                              max_rounds, budget, round_cost):
        rounds.append(record)
        print(_round_line(record), flush=True)

    totals = rounds[-1] if rounds else dict.fromkeys(
        ("impressions_a", "clicks_a", "impressions_b", "clicks_b"), 0)
    winner = rounds[-1]["result"].get("winner") if rounds else None
    budget_left = budget - round_cost * len(rounds)
    _print_summary(totals, len(rounds), winner, budget_left)
    return {"rounds": rounds, "winner": winner, "budget_left": budget_left}


if __name__ == "__main__":
    run_loop()
