"""두 안의 클릭률 차이가 의미 있는지 판정하는 파일 (두 비율 z-test, 양측검정).

표본 수를 미리 정하고 다 모은 뒤 한 번 판정해야 한다.
중간에 계속 확인하다가 p값이 낮을 때 멈추면, 없는 차이를 있다고 할 위험이 alpha보다 커진다.
"""

import math

B_WINS = "B가 낫다"
A_WINS = "A가 낫다"
UNKNOWN = "아직 모른다"


def _z_for_upper_tail(tail):
    """표준정규분포에서 오른쪽 꼬리 넓이가 tail(0~0.5)이 되는 z값을 이분 탐색으로 찾는다."""
    low, high = 0.0, 40.0
    for _ in range(100):
        mid = (low + high) / 2
        if math.erfc(mid / math.sqrt(2)) / 2 > tail:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def min_sample_size(baseline, mde, alpha=0.05, power=0.8):
    """안마다 필요한 최소 노출 수를 돌려준다 (양측검정).

    baseline은 지금의 클릭률(2%면 0.02), mde는 놓치기 싫은 최소 상승 폭(0.5%p면 0.005)이다.
    둘 다 실험 전에 정한다. 실험 결과를 보고 바꾸면 안 된다.
    """
    if not (0 < baseline < 1 and mde > 0 and baseline + mde < 1):
        raise ValueError("baseline과 mde는 0보다 크고, 둘의 합은 1보다 작아야 합니다.")
    if not (0 < alpha < 1 and 0.5 <= power < 1):
        raise ValueError("alpha는 0~1 사이, power는 0.5 이상 1 미만이어야 합니다.")

    target = baseline + mde
    middle = (baseline + target) / 2
    z_alpha = _z_for_upper_tail(alpha / 2)
    z_power = _z_for_upper_tail(1 - power)
    top = (z_alpha * math.sqrt(2 * middle * (1 - middle))
           + z_power * math.sqrt(baseline * (1 - baseline) + target * (1 - target)))
    return math.ceil((top / mde) ** 2)


def compare(impressions_a, clicks_a, impressions_b, clicks_b, baseline, mde, alpha=0.05, power=0.8):
    """{"verdict", "z", "p_value", "significant", "min_sample_size"} 를 돌려준다.

    verdict는 B_WINS, A_WINS, UNKNOWN 중 하나다.
    - 두 안 중 하나라도 노출이 최소 표본 수보다 적으면 p값이 낮아도 UNKNOWN이다.
    - 표본을 채웠고 significant면 클릭률이 높은 쪽이 낫다.
    - 표본을 채웠는데 significant가 아니어도 UNKNOWN이다.
    z가 양수면 B의 클릭률이 더 높다.

    significant가 False면 '두 안이 같다'가 아니라 '차이가 있다고 말할 근거가 부족하다'는 뜻이다.
    클릭이나 비클릭이 안마다 5~10건보다 적으면 근사 계산이라 부정확하다.
    """
    for impressions, clicks in ((impressions_a, clicks_a), (impressions_b, clicks_b)):
        if impressions <= 0 or not 0 <= clicks <= impressions:
            raise ValueError("노출은 1 이상, 클릭은 0 이상 노출 이하여야 합니다.")

    pooled = (clicks_a + clicks_b) / (impressions_a + impressions_b)  # 합친 클릭률
    se = math.sqrt(pooled * (1 - pooled) * (1 / impressions_a + 1 / impressions_b))  # 표준오차

    if se == 0:  # 둘 다 클릭이 0건이거나 둘 다 전부 클릭: 차이가 없다
        z = 0.0
    else:
        z = (clicks_b / impressions_b - clicks_a / impressions_a) / se
    p_value = math.erfc(abs(z) / math.sqrt(2))  # 표준정규분포의 양쪽 꼬리 넓이

    significant = p_value < alpha

    required = min_sample_size(baseline, mde, alpha, power)
    if min(impressions_a, impressions_b) < required or not significant:
        verdict = UNKNOWN
    else:
        verdict = B_WINS if z > 0 else A_WINS

    return {"verdict": verdict, "z": z, "p_value": p_value,
            "significant": significant, "min_sample_size": required}
