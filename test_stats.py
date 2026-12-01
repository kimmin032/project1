"""두 비율 z-test 테스트. 실행: pytest -v test_stats.py

기댓값은 구현 전에 손으로 계산한 값이다. 손계산은 반올림했으므로 그만큼의 오차를 허용한다.
"""

import pytest

from stats import compare, min_sample_size


def test_10000_impressions_is_significant():
    # A 200/10,000 = 2.0%, B 250/10,000 = 2.5%
    # 합친 클릭률 450/20,000 = 0.0225
    # 표준오차 √(0.0225 × 0.9775 × (1/10,000 + 1/10,000)) ≈ 0.0020973
    # z = 0.005 / 0.0020973 ≈ 2.384, 양측 p ≈ 0.017
    out = compare(10000, 200, 10000, 250, baseline=0.02, mde=0.005)
    assert out["z"] == pytest.approx(2.384, abs=0.001)
    assert out["p_value"] == pytest.approx(0.017, abs=0.001)
    assert out["significant"] is True
    assert out["verdict"] == "아직 모른다"  # p는 낮지만 최소 표본 13,809에 못 미친다


def test_1000_impressions_same_rates_is_not_significant():
    # 클릭률은 위와 같고 노출만 1/10: A 20/1,000, B 25/1,000
    # 표준오차 √(0.0225 × 0.9775 × (1/1,000 + 1/1,000)) ≈ 0.006632
    # z = 0.005 / 0.006632 ≈ 0.754, 양측 p ≈ 0.451
    out = compare(1000, 20, 1000, 25, baseline=0.02, mde=0.005)
    assert out["z"] == pytest.approx(0.754, abs=0.001)
    assert out["p_value"] == pytest.approx(0.451, abs=0.001)
    assert out["significant"] is False
    assert out["verdict"] == "아직 모른다"


def test_min_sample_size_2_percent_to_2_5_percent():
    # 기준 2.0%, 최소 감지 차이 0.5%p, 유의수준 5%(양측), 검정력 80%
    # 1.959964 × √(2 × 0.0225 × 0.9775) ≈ 0.411067
    # 0.841621 × √(0.02 × 0.98 + 0.025 × 0.975) ≈ 0.176490
    # (0.411067 + 0.176490)² / 0.005² ≈ 13,808.9 → 올림 13,809 (안마다)
    assert min_sample_size(0.02, 0.005) == 13809


@pytest.mark.parametrize("clicks_a, clicks_b, expected", [
    (276, 345, "B가 낫다"),  # A 약 2.0%, B 약 2.5%
    (345, 276, "A가 낫다"),  # 위에서 A와 B를 맞바꿈
])
def test_winner_when_sample_is_enough(clicks_a, clicks_b, expected):
    # 안마다 노출 13,809 = 최소 표본 수를 딱 채운 경계값
    out = compare(13809, clicks_a, 13809, clicks_b, baseline=0.02, mde=0.005)
    assert out["significant"] is True
    assert out["verdict"] == expected
