"""대결(duel.py)과 평가(evaluate.py)의 테스트. 진짜 AI는 부르지 않는다."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import agent
import duel
import evaluate
from test_agent import GO, answer, no_network, scripted_ai  # noqa: F401 (fixture)

PROJECT_DIR = Path(__file__).parent
NAMES = ["사람", "에이전트", "50:50"]
SMALL = {"impressions_per_round": 1000, "max_rounds": 4, "budget": 100000, "round_cost": 10000}


def run(choice="A", discount=0, **changes):
    return duel.run_duel(choice, discount, **{**SMALL, "decide": agent.rule_agent, **changes})


# 규칙 기반 에이전트는 AI를 부르지 않고, 안전 규칙을 거친 결과를 돌려준다
def test_rule_agent_does_not_call_ai(scripted_ai):
    rounds = list(agent.iter_rounds(impressions_per_round=1000, max_rounds=3,
                                    decide=agent.rule_agent))

    assert scripted_ai.calls == 0
    assert [r["result"]["log"] for r in rounds[:2]] == [None, None]
    assert rounds[-1]["result"]["action"] == "우승 선언"
    assert rounds[-1]["result"]["log"] == "최대 라운드 도달"


# 같은 예산이면 세 방식의 총 노출이 같다. 라운드 수는 예산과 최대 라운드 중 작은 쪽이다
@pytest.mark.parametrize("budget, rounds", [(100000, 4), (35000, 3), (10000, 1)])
def test_same_total_impressions(budget, rounds):
    out = run(budget=budget)

    assert list(out) == NAMES
    assert {r["impressions"] for r in out.values()} == {rounds * 2000}
    for r in out.values():
        assert 0 <= r["clicks"] <= r["impressions"]
        assert r["pick"] in ("A", "B")
        assert r["correct"] == (r["pick"] == "B")


# 에이전트가 일찍 선언해도 남은 라운드를 우승안에 써서 총 노출이 같다
def test_agent_spends_rest_on_winner(scripted_ai):
    scripted_ai.replies = [answer("우승 선언", winner="B")]
    settings = {"impressions_per_round": 100000, "max_rounds": 3,
                "budget": 100000, "round_cost": 10000}

    out = duel.run_duel("B", 0, **settings)

    assert scripted_ai.calls == 1
    assert out["에이전트"]["pick"] == "B"
    assert out["에이전트"]["impressions"] == out["사람"]["impressions"] == 600000
    # 1라운드는 50:50, 2·3라운드는 B에만: 전체 클릭률은 약 (2.0 + 2.5 * 5) / 6
    assert out["에이전트"]["clicks"] / 600000 == pytest.approx(0.02417, abs=0.001)


def test_human_uses_one_side_and_discount():
    big = {"impressions_per_round": 100000, "max_rounds": 2}

    plain_a, plain_b = run("A", 0, **big)["사람"], run("B", 0, **big)["사람"]
    boosted = run("A", 20, **big)["사람"]

    assert plain_a["clicks"] / 400000 == pytest.approx(0.02, abs=0.001)
    assert plain_b["clicks"] / 400000 == pytest.approx(0.025, abs=0.001)
    assert boosted["clicks"] / 400000 == pytest.approx(0.024, abs=0.001)
    assert (plain_a["pick"], plain_a["correct"]) == ("A", False)
    assert (plain_b["pick"], plain_b["correct"]) == ("B", True)


# 50:50은 에이전트와 같은 데이터를 보고, 사람의 선택에 영향받지 않는다
def test_fifty_fifty_uses_same_data():
    last = list(agent.iter_rounds(impressions_per_round=1000, max_rounds=4,
                                  budget=100000, decide=agent.rule_agent))[-1]
    assert last["round"] == 4

    out = run("A", 0)

    assert out["50:50"]["clicks"] == last["clicks_a"] + last["clicks_b"]
    assert out["50:50"] == run("B", 20)["50:50"]


def test_duel_is_reproducible_and_seeded():
    assert run(seed=3) == run(seed=3)
    assert run(seed=3) != run(seed=4)


@pytest.mark.parametrize("changes", [{"choice": "C"}, {"discount": 35}, {"budget": 9999},
                                     {"price": 0}, {"margin": -1}, {"margin": 101}])
def test_duel_rejects_bad_input(changes):
    with pytest.raises(ValueError):
        run(**changes)


# seed 10개, 규칙 기반 에이전트와 50:50. AI를 부르지 않는다
def test_evaluate_summary(scripted_ai):
    summary = evaluate.evaluate()

    assert scripted_ai.calls == 0
    assert evaluate.SEEDS == tuple(range(1, 11))
    assert list(summary) == ["에이전트", "50:50"]
    runs = [duel.run_duel("B", 0, seed=s, decide=agent.rule_agent) for s in evaluate.SEEDS]
    for name, row in summary.items():
        assert row["accuracy"] == sum(r[name]["correct"] for r in runs) / 10
        assert row["clicks"] == sum(r[name]["clicks"] for r in runs) / 10
        assert row["profit"] == pytest.approx(sum(r[name]["profit"] for r in runs) / 10)


def test_evaluate_script_prints_table():
    env = {**os.environ, "OPENROUTER_API_KEY": "", "PYTHONIOENCODING": "utf-8"}

    done = subprocess.run([sys.executable, "evaluate.py"], cwd=PROJECT_DIR, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=60)

    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    header = next(l for l in lines if l.startswith("|") and "정답률" in l)
    assert header.index("평균 총 이익") < header.index("평균 총 클릭")
    assert "10,000원" in done.stdout and "30%" in done.stdout
    for name in ("에이전트", "50:50"):
        row = next(l for l in lines if l.startswith("| " + name))
        assert "%" in row


# ── 이익 = 클릭 수 × 가격 × (마진 - 할인율) ──

# 가격 10,000원, 마진 30%가 기본값이다
@pytest.mark.parametrize("discount, per_click", [(0, 3000), (5, 2500), (20, 1000)])
def test_human_profit(discount, per_click):
    human = run("B", discount)["사람"]

    assert human["profit"] == human["clicks"] * per_click


def test_price_and_margin_change_profit():
    out = run("A", 10, price=20000, margin=50)

    assert out["사람"]["profit"] == out["사람"]["clicks"] * 8000
    assert out["50:50"]["profit"] == out["50:50"]["clicks"] * 10000
    assert out["에이전트"]["profit"] == out["에이전트"]["clicks"] * 10000  # 규칙 기반은 할인하지 않는다


# 대결에 넣은 가격과 마진을 에이전트도 본다
def test_agent_sees_duel_price_and_margin():
    seen = set()

    def decide(observation):
        seen.add((observation["price"], observation["margin"]))
        return agent.rule_agent(observation)

    run(price=20000, margin=50, decide=decide)

    assert seen == {(20000, 50)}


# 할인이 마진보다 크면 팔수록 손해다
def test_discount_above_margin_loses_money():
    human = run("B", 20, margin=15)["사람"]

    assert human["profit"] == human["clicks"] * -500


# 에이전트의 할인은 적용한 라운드의 클릭에만 비용이 든다
def test_agent_profit_charges_discount_per_round(scripted_ai):
    replies = [answer("할인", discount=20)]
    scripted_ai.replies = list(replies)
    records = list(agent.iter_rounds(impressions_per_round=1000, max_rounds=3, budget=100000))
    assert [r["discount"] for r in records] == [0, 20, 0]
    clicks = [r["clicks_a"] + r["clicks_b"] for r in records]
    discounted = clicks[1] - clicks[0]
    scripted_ai.replies = list(replies)

    out = duel.run_duel("B", 0, impressions_per_round=1000, max_rounds=3, budget=100000)

    assert out["에이전트"]["clicks"] == clicks[-1]
    assert out["에이전트"]["profit"] == clicks[-1] * 3000 - discounted * 2000
