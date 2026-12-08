"""app.py의 에이전트 실험·대결 탭과 문구 후기 영역. 실험 진행은 agent.py가 맡고, 여기는 화면만 그린다.

AI가 쓴 글(reason)은 HTML·마크다운으로 해석되지 않도록 st.text로만 출력한다.
"""

import json

import altair as alt
import pandas as pd
import streamlit as st

import agent
import duel
import reviews
from stats import compare
from style import band, empty_reviews_html, result_face_html, waiting_html

SIDES = (("A안", "a"), ("B안", "b"))
LINE_COLORS = ["#6b3a14", "#6ec1ea"]  # A안 진갈색, B안 하늘색
DUEL_COLORS = ["#e3a23c", "#6b3a14", "#6ec1ea"]  # 사람, 에이전트, 50:50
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
        st.markdown(band("결정 기록", "green"), unsafe_allow_html=True)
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
        st.markdown(band("최종 결과", "pink"), unsafe_allow_html=True)
        st.markdown(result_face_html(stats["verdict"] == agent.UNKNOWN), unsafe_allow_html=True)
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


def _duel_chart(result):
    data = pd.DataFrame([{"방식": name, "총 이익": row["profit"], "총 클릭": row["clicks"]}
                         for name, row in result.items()])
    return alt.Chart(data).mark_bar().encode(
        x=alt.X("방식:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("총 이익:Q", title="총 이익 (원)"),
        color=alt.Color("방식:N", legend=None,
                        scale=alt.Scale(domain=list(result), range=DUEL_COLORS)),
        tooltip=["방식:N", alt.Tooltip("총 이익:Q", format=",.0f"), "총 클릭:Q"],
    )


def _draw_duel_result(data):
    result = data["result"]
    st.caption(data["conditions"])
    st.altair_chart(_duel_chart(result), use_container_width=True)
    st.table(pd.DataFrame(
        [{"고른 안": row["pick"] + "안", "총 이익": "{:,.0f}원".format(row["profit"]),
          "총 클릭(참고)": "{:,}".format(row["clicks"]),
          "총 노출": "{:,}".format(row["impressions"]),
          "정답(B)": "정답" if row["correct"] else "오답"} for row in result.values()],
        index=list(result)))
    st.markdown("**정답 공개: 실제로는 B가 더 좋았다**")


def _render_duel(budget, impressions, max_rounds, price, margin):
    """사람이 고른 안·할인과 에이전트, 50:50을 같은 예산과 seed로 비교한다. 입력값은 에이전트 실험 탭의 것을 쓴다."""
    st.markdown(band("대결 영역", "green"), unsafe_allow_html=True)
    st.caption("에이전트 실험 탭의 예산·노출·최대 라운드와 같은 seed({})로 세 방식을 비교합니다.".format(agent.SEED))
    col_side, col_discount = st.columns(2)
    with col_side:
        choice = st.radio("내가 고를 안", ["A", "B"], format_func="{}안".format,
                          horizontal=True, key="duel_choice")
    with col_discount:
        discount = st.selectbox("내가 고를 할인율", agent.DISCOUNT_STEPS,
                                format_func="{}%".format, key="duel_discount")
    st.caption("이익 = 클릭 수 × 가격 × (마진 - 할인율). 클릭 하나를 판매 하나로 보는 단순 가정입니다.")
    st.caption("에이전트는 우승을 선언하면 남은 노출을 모두 우승안에 씁니다.")

    if st.button("대결 시작", key="duel_run"):
        st.session_state.pop("duel_data", None)
        if budget < agent.ROUND_COST:
            st.warning("예산이 한 라운드 비용 {:,}원보다 적어 실행할 수 없습니다.".format(agent.ROUND_COST))
        else:
            with st.spinner("대결을 진행하는 중..."):
                result = duel.run_duel(choice, discount, impressions_per_round=int(impressions),
                                       max_rounds=int(max_rounds), budget=int(budget),
                                       price=int(price), margin=int(margin))
            st.session_state["duel_data"] = {
                "result": result,
                "conditions": ("결과 조건: 내 선택 {}안·할인 {}%, 예산 {:,}원, 안별 노출 {:,}회, "
                               "최대 {}라운드, 가격 {:,}원, 마진 {}%").format(
                    choice, discount, int(budget), int(impressions), int(max_rounds),
                    int(price), int(margin)),
            }

    if "duel_data" in st.session_state:
        _draw_duel_result(st.session_state["duel_data"])
    else:
        st.markdown(waiting_html("대결 시작 버튼을 눌러 주세요"), unsafe_allow_html=True)


def _render_reviews():
    """위에서 만든 A안·B안 문구의 가상 고객 후기를 말풍선으로 보여 준다. 클릭 숫자에는 쓰지 않는다."""
    result = (st.session_state.get("output") or {}).get("result")
    if not result:
        st.markdown(empty_reviews_html(), unsafe_allow_html=True)
        return

    st.markdown(band("후기 말풍선", "pink"), unsafe_allow_html=True)
    st.caption("가상 고객의 후기입니다. 실제 고객 반응이 아니며 클릭 숫자에 반영되지 않습니다.")
    with st.spinner("가상 고객의 후기를 받는 중..."):
        sides = [(name, json.loads(reviews.get_reviews(result[key]["copy"]))["reviews"])
                 for name, key in SIDES]
    if any(item["prepared"] for _, items in sides for item in items):
        st.caption("일부 또는 전부는 AI 답 대신 미리 써 둔 후기입니다.")

    for column, (name, items), (_, key) in zip(st.columns(2), sides, SIDES):
        with column:
            st.markdown("**{} 후기**".format(name))
            for number, item in enumerate(items):
                with st.container(key="bubble_{}_{}".format(key, number)):
                    st.markdown("**{} {}**".format(item["icon"], item["name"]))
                    st.text(item["review"])


def render(tab_agent, tab_duel, tab_review):
    with tab_agent:
        st.markdown(band("에이전트 실행", "pink"), unsafe_allow_html=True)
        st.caption("가짜 데이터로 A/B 테스트를 라운드마다 진행합니다. 문구 생성기 탭의 문구와는 연결되지 않습니다.")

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
                price = st.number_input("가격 (원)", min_value=100, value=duel.PRICE, step=1000,
                                        key="agent_price")
                margin = st.number_input("마진 (%)", min_value=0, max_value=100, value=duel.MARGIN,
                                         step=1, key="agent_margin")
                st.caption("가격과 마진은 AI의 판단과 대결의 이익 계산에 씁니다.")
            clicked = st.button("에이전트 실행", type="primary", key="agent_run")

    with tab_duel:
        with st.container(key="agent_duel"):
            _render_duel(budget, impressions, max_rounds, price, margin)

    with tab_agent:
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
                                                    max_rounds=int(max_rounds), budget=int(budget),
                                                    price=int(price), margin=int(margin)):
                        data["rounds"].append(record)
                        with area.container():
                            _draw_all(data, running=True)
                data["done"] = True

        data = st.session_state.get("agent_data")
        if data:
            with area.container():
                _draw_all(data)
        else:
            area.markdown(waiting_html("에이전트 실행 버튼을 눌러 주세요"), unsafe_allow_html=True)

    with tab_review:
        with st.container(key="agent_review"):
            _render_reviews()
