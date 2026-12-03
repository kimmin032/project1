"""같은 예산과 seed로 세 방식(사람, 에이전트, 50:50)을 돌려 총 이익, 총 클릭 수, 정답 여부를 비교한다.

세 방식은 라운드 수와 라운드당 총 노출(안별 N의 두 배)이 같고, 같은 난수를 쓴다.
- 사람: 모든 노출을 고른 안에 쓰고, 고른 할인을 모든 라운드에 적용한다.
- 에이전트: 우승을 선언할 때까지 agent.iter_rounds대로 진행하고, 남은 라운드는 노출을 우승안에 모두 쓴다.
- 50:50: 끝까지 반씩 나누고, 마지막에 클릭률이 높은 안을 답으로 고른다.
할인은 클릭률에 (1 + 할인/100)을 곱하는 대신 클릭당 이익을 줄인다.
이익 = 클릭 수 × 가격 × (마진 - 할인율). 클릭 하나를 판매 하나로 보는 단순 가정이다.
"""

import random

import agent

HUMAN = "사람"
AGENT = "에이전트"
HALF = "50:50"

PRICE = agent.PRICE
MARGIN = agent.MARGIN


def _draws(seed, rounds, per_side):
    """라운드마다 노출 2 * per_side개의 난수. 앞 절반, 뒤 절반의 순서는 agent.iter_rounds의 A, B와 같다."""
    rng = random.Random(seed)
    return [[rng.random() for _ in range(2 * per_side)] for _ in range(rounds)]


def _count(draws, rate):
    return sum(u < rate for u in draws)


def run_duel(choice, discount, seed=agent.SEED,
             true_rate_a=agent.TRUE_RATE_A, true_rate_b=agent.TRUE_RATE_B,
             impressions_per_round=agent.IMPRESSIONS_PER_ROUND, max_rounds=agent.MAX_ROUNDS,
             budget=agent.BUDGET, round_cost=agent.ROUND_COST, decide=None,
             price=PRICE, margin=MARGIN):
    """{"사람"|"에이전트"|"50:50": {"profit", "clicks", "impressions", "pick", "correct"}} 를 돌려준다.

    choice는 사람이 고른 안("A"|"B"), discount는 할인율(%), price는 가격(원), margin은 마진(%)이다.
    decide는 에이전트의 판단 함수로, 비우면 agent.ai_action이다.
    """
    if choice not in ("A", "B"):
        raise ValueError("안은 A 또는 B여야 합니다.")
    if discount not in agent.DISCOUNT_STEPS:
        raise ValueError("할인율은 허용 단계 중 하나여야 합니다.")
    if price <= 0 or not 0 <= margin <= 100:
        raise ValueError("가격은 0보다 크고, 마진은 0~100%여야 합니다.")
    rounds = min(max_rounds, budget // round_cost)
    if rounds < 1:
        raise ValueError("예산이 한 라운드 비용보다 적습니다.")

    rates = {"A": true_rate_a, "B": true_rate_b}
    best = "B" if true_rate_b > true_rate_a else "A"
    n = impressions_per_round
    draws = _draws(seed, rounds, n)
    total = rounds * 2 * n

    def profit(clicks, applied_discount):
        return clicks * price * (margin - applied_discount) / 100

    def result(earned, clicks, pick):
        return {"profit": earned, "clicks": clicks, "impressions": total,
                "pick": pick, "correct": pick == best}

    human = sum(_count(d, rates[choice] * (1 + discount / 100)) for d in draws)

    half_a = sum(_count(d[:n], true_rate_a) for d in draws)
    half_b = sum(_count(d[n:], true_rate_b) for d in draws)
    half_pick = "B" if half_b > half_a else "A"  # 노출이 같으므로 클릭 수 비교가 클릭률 비교다

    records = list(agent.iter_rounds(seed, true_rate_a, true_rate_b, n, max_rounds,
                                     budget, round_cost, decide=decide,
                                     price=price, margin=margin))
    last = records[-1]
    winner = last["result"]["winner"]
    rest = sum(_count(d, rates[winner]) for d in draws[len(records):])

    # 에이전트의 할인은 라운드마다 다를 수 있으므로 그 라운드에 늘어난 클릭에만 적용한다
    earned, counted = profit(rest, 0), 0
    for record in records:
        so_far = record["clicks_a"] + record["clicks_b"]
        earned += profit(so_far - counted, record["discount"])
        counted = so_far

    return {
        HUMAN: result(profit(human, discount), human, choice),
        AGENT: result(earned, counted + rest, winner),
        HALF: result(profit(half_a + half_b, 0), half_a + half_b, half_pick),
    }
