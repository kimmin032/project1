"""app.py 아래쪽의 "에이전트 실행" 영역. 실험 진행은 agent.py가 맡고, 여기는 화면만 그린다.

AI가 쓴 글(reason)은 HTML·마크다운으로 해석되지 않도록 st.text로만 출력한다.
"""

import altair as alt
import pandas as pd
import streamlit as st

import agent
from stats import compare
from style import band, ribbon_divider, slot_html

SIDES = (("A안", "a"), ("B안", "b"))
LINE_COLORS = ["#ff6fa5", "#8cc152"]  # A안 분홍, B안 연두
FORCED_LOGS = ("예산 부족", "최대 라운드 도달")  # agent.check_action이 강제 선언에 남기는 기록


def _rate(record, side):
    return record["clicks_" + side] / record["impressions_" + side]


def _rate_chart(rounds):
    """누적 클릭률 꺾은선. st.line_chart는 가로축이 연속 숫자라 소수 눈금이 나올 수 있어서,
    라운드를 순서형 축으로 직접 지정한다.
    """
    data = pd.DataFrame([{"라운드": r["round"], "안": name, "클릭률": _rate(r, side) * 100}
                         for r in rounds for name, side in SIDES])
    return alt.Chart(data).mark_line(point=True).encode(
        x=alt.X("라운드:O", title="라운드", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("클릭률:Q", title="클릭률 (%)"),
        color=alt.Color("안:N", title=None,
                        scale=alt.Scale(domain=[name for name, _ in SIDES], range=LINE_COLORS)),
        tooltip=["라운드:O", "안:N", alt.Tooltip("클릭률:Q", format=".2f")],
    )


def _draw_progress(rounds):
    """최신 라운드의 A/B 표, 누적 클릭률 그래프, 라운드별 결정 기록."""
    last = rounds[-1]
    st.markdown("**{}라운드까지의 누적 결과**".format(last["round"]))
    st.table(pd.DataFrame(
        [{"노출": "{:,}".format(last["impressions_" + side]),
          "클릭": "{:,}".format(last["clicks_" + side]),
          "클릭률": "{:.2%}".format(_rate(last, side))} for _, side in SIDES],
        index=[name for name, _ in SIDES]))

    st.caption("누적 클릭률")
    st.altair_chart(_rate_chart(rounds), use_container_width=True)

    with st.container():
        st.markdown(band("결정 기록", "green", "kani"), unsafe_allow_html=True)
        for record in rounds:
            _draw_decision(record)


def _draw_decision(record):
    result = record["result"]
    seen = " · ".join(
        "{} {:.2%} ({:,}/{:,})".format(name, _rate(record, side),
                                       record["clicks_" + side], record["impressions_" + side])
        for name, side in SIDES)
    lines = [
        "봤다: {} · 적용 할인 {}%".format(seen, record["discount"]),
        "골랐다: " + agent.action_label(result),
        "이유: " + result["reason"],
    ]
    if result["log"]:
        lines.append("log: " + result["log"])
    if result.get("ai_reason"):
        lines.append("AI의 원래 이유: " + result["ai_reason"])
    st.markdown("**{}라운드**".format(record["round"]))
    st.text("\n".join(lines))


def _draw_card(rounds):
    """우승안, 할인율, 근거. 마지막 라운드가 우승 선언일 때만 부른다."""
    last = rounds[-1]
    result = last["result"]
    stats = compare(last["impressions_a"], last["clicks_a"],
                    last["impressions_b"], last["clicks_b"], agent.BASELINE, agent.MDE)
    needed = stats["min_sample_size"]
    enough = min(last["impressions_a"], last["impressions_b"]) >= needed
    forced = any(word in (result["log"] or "") for word in FORCED_LOGS)

    with st.container():
        st.markdown(band("최종 결과", "pink", "hachi"), unsafe_allow_html=True)
        if forced:
            if stats["verdict"] == agent.UNKNOWN:
                st.warning("예산이나 라운드 제한으로 끝났습니다. 통계적으로 확인된 우승이 아니라 현재 1등입니다.")
            else:
                st.warning("예산이나 라운드 제한으로 멈추고 현재 1등을 선언했습니다.")

        lines = ["우승안: {}안".format(result["winner"]), "할인율: {}%".format(last["discount"])]
        discounted = ["{}라운드 {}%".format(r["round"], r["discount"]) for r in rounds if r["discount"]]
        if discounted:
            lines.append("할인한 라운드: " + ", ".join(discounted))
        st.text("\n".join(lines))

        st.markdown("**근거**")
        st.text("\n".join([
            "클릭률: A안 {:.2%} · B안 {:.2%}".format(_rate(last, "a"), _rate(last, "b")),
            "최소 표본: 안마다 {:,}회 {}".format(needed, "충족" if enough else "미달"),
            "통계 판정: {} (p값 {:.4f})".format(stats["verdict"], stats["p_value"]),
            "마지막 이유: " + result["reason"],
        ]))
        st.caption("라운드마다 반복해서 판정하므로, 없는 차이를 있다고 할 위험이 5%보다 클 수 있습니다.")


def _draw_all(data, running=False):
    rounds = data["rounds"]
    if not rounds:
        return
    if not running and not data["done"]:
        st.warning("실행이 중단됨: 아래는 중단되기 전까지의 기록입니다.")
    if any("대체됨(키 없음)" in (r["result"]["log"] or "") for r in rounds):
        st.info("AI 키가 없어 규칙 기반으로 진행했습니다.")
    _draw_progress(rounds)
    if data["done"]:
        _draw_card(rounds)


def render():
    st.markdown(band("에이전트 실행", "pink", "laco"), unsafe_allow_html=True)
    st.caption("가짜 데이터로 A/B 테스트를 라운드마다 진행합니다. 위에서 만든 문구와는 연결되지 않습니다.")

    with st.container(key="agent_inputs"):
        col_budget, col_shown = st.columns(2)
        with col_budget:
            budget = st.number_input("예산 (원)", min_value=0, value=agent.BUDGET,
                                     step=agent.ROUND_COST, key="agent_budget")
        with col_shown:
            impressions = st.number_input("라운드당 노출 (안별)", min_value=100, max_value=20000,
                                          value=agent.IMPRESSIONS_PER_ROUND, step=100,
                                          key="agent_impressions")
        st.caption("라운드 비용은 {:,}원으로 고정입니다.".format(agent.ROUND_COST))
        with st.expander("세부 설정", expanded=False):
            max_rounds = st.number_input("최대 라운드", min_value=1, max_value=30,
                                         value=agent.MAX_ROUNDS, step=1, key="agent_max_rounds")
        clicked = st.button("에이전트 실행", type="primary", key="agent_run")

    with st.container(key="agent_duel"):
        st.markdown(slot_html("대결 영역"), unsafe_allow_html=True)

    # key는 라운드마다 다시 그리는 부분의 바깥에 한 번만 붙인다 (같은 key를 두 번 만들면 오류)
    with st.container(key="agent_result"):
        area = st.empty()
    if clicked:
        if budget < agent.ROUND_COST:
            st.session_state.pop("agent_data", None)
            st.warning("예산이 한 라운드 비용 {:,}원보다 적어 실행할 수 없습니다.".format(agent.ROUND_COST))
        else:
            # 라운드마다 session_state에 쌓아 두면, 도중에 끊겨도 기록이 남는다
            data = st.session_state["agent_data"] = {"rounds": [], "done": False}
            with st.spinner("에이전트가 실험을 진행하는 중... (다른 버튼을 누르면 중단됩니다)"):
                for record in agent.iter_rounds(impressions_per_round=int(impressions),
                                                max_rounds=int(max_rounds), budget=int(budget)):
                    data["rounds"].append(record)
                    with area.container():
                        _draw_all(data, running=True)
            data["done"] = True

    data = st.session_state.get("agent_data")
    if data:
        with area.container():
            _draw_all(data)

    with st.container(key="agent_review"):
        st.markdown(slot_html("후기 말풍선"), unsafe_allow_html=True)
    st.markdown(ribbon_divider(), unsafe_allow_html=True)
