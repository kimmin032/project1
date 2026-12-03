"""seed 10개로 규칙 기반 에이전트와 50:50을 돌려 정답률, 평균 총 이익, 평균 총 클릭(참고)을 표로 출력한다.

실행: python evaluate.py  (AI를 부르지 않는다)
"""

import agent
import duel

SEEDS = tuple(range(1, 11))
STRATEGIES = (duel.AGENT, duel.HALF)


def evaluate(seeds=SEEDS):
    """{방식: {"accuracy": 정답 비율(0~1), "profit": 평균 총 이익, "clicks": 평균 총 클릭}}."""
    # 사람의 선택은 여기서 쓰지 않으므로 아무 값("B", 0%)이나 넣는다
    runs = [duel.run_duel("B", 0, seed=seed, decide=agent.rule_agent) for seed in seeds]
    keys = (("accuracy", "correct"), ("profit", "profit"), ("clicks", "clicks"))
    return {name: {out: sum(r[name][key] for r in runs) / len(runs) for out, key in keys}
            for name in STRATEGIES}


def main():
    summary = evaluate()
    print(f"seed {SEEDS[0]}~{SEEDS[-1]} ({len(SEEDS)}개), 예산 {agent.BUDGET:,}원, "
          f"라운드당 안별 노출 {agent.IMPRESSIONS_PER_ROUND:,}회, 최대 {agent.MAX_ROUNDS}라운드")
    print(f"실제 클릭률 A {agent.TRUE_RATE_A:.1%}, B {agent.TRUE_RATE_B:.1%} (정답: B). "
          "에이전트는 규칙 기반이다.")
    print(f"이익 = 클릭 수 × 가격 {duel.PRICE:,}원 × (마진 {duel.MARGIN}% - 할인율). "
          "비교 기준은 평균 총 이익이다.\n")
    print("| 방식 | 정답률 | 평균 총 이익 | 평균 총 클릭(참고) |")
    print("|---|---|---|---|")
    for name, row in summary.items():
        print(f"| {name} | {row['accuracy']:.0%} | {row['profit']:,.0f}원 | {row['clicks']:,.1f} |")


if __name__ == "__main__":
    main()
