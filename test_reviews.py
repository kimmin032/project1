"""가상 고객 후기(reviews.py)와 화면의 후기 말풍선 테스트. 진짜 AI는 부르지 않는다."""

import json
import random
import threading
import time

import pytest

import agent
import generator
import llm_client
import prompts
import reviews
from llm_client import LLMError
from test_agent import GO, no_network  # noqa: F401 (fixture)
from test_agent_view import everything, open_app, run_agent, texts
from test_input_check import FAKE_RESPONSE, GOOD_DESC

COPY = "수제 가죽 카드지갑, 카드 6장 수납. 가볍게 챙겨 보세요."
CUSTOMERS = [("🐭", "짠돌이 대학생"), ("🐱", "바쁜 직장인"), ("🐰", "트렌드 MZ")]
GOOD = {"student": "수제 가죽이라니 눈길이 가네!",
        "worker": "카드 6장 수납이면 한 번 볼게요.",
        "mz": "가볍게 챙기라는 말 완전 끌려"}


def ai_reply(**changes):
    return json.dumps({**GOOD, **changes}, ensure_ascii=False)


@pytest.fixture(autouse=True)
def empty_cache():
    reviews.clear_cache()
    yield
    reviews.clear_cache()


@pytest.fixture
def fake_ai(monkeypatch, no_network):  # noqa: F811
    class Fake:
        reply = ai_reply()

        def __init__(self):
            self.calls = []

        def __call__(self, prompt, system=""):
            self.calls.append((system, prompt))
            if isinstance(self.reply, Exception):
                raise self.reply
            return self.reply

    fake = Fake()
    monkeypatch.setattr(reviews, "ask_llm", fake)
    return fake


def get(copy=COPY):
    return json.loads(reviews.get_reviews(copy))["reviews"]


def lines(items):
    return [item["review"] for item in items]


def prepared():
    return [review for _, _, _, review in reviews.CUSTOMERS]


def assert_shape(items):
    assert [(i["icon"], i["name"]) for i in items] == CUSTOMERS
    for item in items:
        assert set(item) == {"icon", "name", "review", "prepared"}
        assert 0 < len(item["review"]) <= reviews.MAX_REVIEW_LENGTH
        assert "\n" not in item["review"]


def test_returns_json_with_three_customers(fake_ai):
    out = reviews.get_reviews(COPY)

    assert isinstance(out, str)
    items = json.loads(out)["reviews"]
    assert_shape(items)
    assert lines(items) == [GOOD["student"], GOOD["worker"], GOOD["mz"]]
    assert not any(i["prepared"] for i in items)


def test_prompt_contains_copy_customers_and_rules(fake_ai):
    get()

    assert fake_ai.calls == [prompts.build_review_prompt(COPY)]
    text = "".join(fake_ai.calls[0])
    for word in (COPY, "짠돌이 대학생", "바쁜 직장인", "트렌드 MZ", "40자 안팎",
                 "가격", "기능", "지어내지", "비하", "JSON", "student", "worker", "mz"):
        assert word in text


def test_same_copy_calls_ai_once(fake_ai):
    first = reviews.get_reviews(COPY)
    fake_ai.reply = ai_reply(mz="다른 답")

    assert reviews.get_reviews(COPY) == first
    assert reviews.get_reviews("  " + COPY + "\n") == first  # 앞뒤 공백만 다르면 같은 문구
    assert len(fake_ai.calls) == 1


def test_each_copy_is_called_once(fake_ai):
    for copy in (COPY, "다른 문구", COPY, "다른 문구"):
        get(copy)

    assert len(fake_ai.calls) == 2


def test_simultaneous_requests_call_ai_once(monkeypatch, no_network):  # noqa: F811
    calls = []

    def slow(prompt, system=""):
        calls.append(prompt)
        time.sleep(0.05)
        return ai_reply()

    monkeypatch.setattr(reviews, "ask_llm", slow)
    threads = [threading.Thread(target=get) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(calls) == 1


# 키가 없으면 진짜 ask_llm이 요청 전에 실패하고, 미리 써 둔 후기를 쓴다
def test_without_key_uses_prepared_reviews(no_network):  # noqa: F811
    items = get()

    assert_shape(items)
    assert lines(items) == prepared()
    assert all(i["prepared"] for i in items)


# 키가 없을 때는 부른 것이 아니므로 저장하지 않는다. 키가 생기면 AI를 부른다
def test_missing_key_is_not_cached(fake_ai):
    fake_ai.reply = llm_client.LLMKeyError("키 없음")
    assert lines(get()) == prepared()

    fake_ai.reply = ai_reply()

    assert lines(get())[0] == GOOD["student"]


# 호출했는데 실패하거나 못 쓰는 답이면 미리 써 둔 후기를 저장해 다시 부르지 않는다
@pytest.mark.parametrize("reply", [
    LLMError("실패"), TypeError("예상 못 한 오류"), None, "", "죄송합니다", "[1, 2, 3]", "{깨짐}",
])
def test_failed_call_uses_prepared_and_is_not_retried(fake_ai, reply):
    fake_ai.reply = reply

    assert lines(get()) == prepared()
    assert lines(get()) == prepared()
    assert len(fake_ai.calls) == 1


def test_code_block_reply_is_read(fake_ai):
    fake_ai.reply = "```json\n" + ai_reply() + "\n```"

    assert lines(get())[0] == GOOD["student"]


# 규칙을 어긴 후기만 그 고객의 미리 써 둔 후기로 바꾼다
@pytest.mark.parametrize("bad", [
    None, 3, "", "   ",
    "가" * 51,                      # 너무 김
    "9,900원이면 바로 산다",         # 문구에 없는 숫자(가격)
    "카드 12장도 들어가겠네",        # 문구에 없는 숫자(기능)
    "무료배송이면 좋겠다",           # 문구에 없는 혜택
    "할인까지 해 주다니 좋다",
    "이거 안 사면 바보지",           # 비하 표현
])
def test_rule_breaking_review_is_replaced(fake_ai, bad):
    fake_ai.reply = ai_reply(worker=bad)

    items = get()

    assert lines(items) == [GOOD["student"], prepared()[1], GOOD["mz"]]
    assert [i["prepared"] for i in items] == [False, True, False]


@pytest.mark.parametrize("copy, review", [
    ("지금 20% 할인, 9,900원", "9900원에 20% 할인이면 볼 만해"),  # 문구에 있는 사실은 써도 된다
    (COPY, "가" * 50),
])
def test_allowed_review_is_kept(fake_ai, copy, review):
    fake_ai.reply = ai_reply(student=review)

    assert lines(get(copy))[0] == review


def test_multiline_review_becomes_one_line(fake_ai):
    fake_ai.reply = ai_reply(student="눈길이 가네\n\n한 번 볼래")

    assert lines(get())[0] == "눈길이 가네 한 번 볼래"


@pytest.mark.parametrize("copy", ["", "   ", None])
def test_empty_copy_does_not_call_ai(fake_ai, copy):
    assert lines(get(copy)) == prepared()
    assert fake_ai.calls == []


def test_prepared_reviews_follow_rules():
    for review in prepared():
        assert reviews.is_valid_review(review, "")


# 후기는 클릭 숫자를 바꾸지 않는다
def test_reviews_do_not_change_clicks(fake_ai):
    settings = {"impressions_per_round": 500, "max_rounds": 3, "decide": agent.rule_agent}
    before = list(agent.iter_rounds(**settings))
    state = random.getstate()

    get()

    assert random.getstate() == state
    assert list(agent.iter_rounds(**settings)) == before


# ── 화면 ──

@pytest.fixture
def screen_ai(monkeypatch, no_network):  # noqa: F811
    """문구 생성, 후기, 에이전트의 AI를 모두 가짜로 바꾼다."""
    calls = []

    def fake_reviews(prompt, system=""):
        calls.append(prompt)
        side = "A" if "A 문구" in prompt else "B"
        return json.dumps({k: f"{side}안 {k} 후기" for k in GOOD}, ensure_ascii=False)

    monkeypatch.setattr(generator, "ask_llm", lambda prompt, system="": FAKE_RESPONSE)
    monkeypatch.setattr(reviews, "ask_llm", fake_reviews)
    monkeypatch.setattr(agent, "ask_llm", lambda prompt, system="": GO)
    return calls


def make_copies(at):
    at.text_area[0].set_value(GOOD_DESC)
    next(b for b in at.button if b.label == "카피 만들기").click().run()
    assert not at.exception
    return at


def test_screen_waits_for_copy(screen_ai):
    at = open_app()

    assert "후기 말풍선" in everything(at)
    assert "카피를 만들면" in everything(at)
    assert screen_ai == []


def test_screen_shows_three_bubbles_per_side(screen_ai):
    at = make_copies(open_app())

    shown = [t.value for t in at.text if t.value.endswith("후기")]
    assert shown == [f"{side}안 {k} 후기" for side in "AB" for k in GOOD]
    headers = [m.value for m in at.markdown]
    for icon, name in CUSTOMERS:
        assert sum(f"{icon} {name}" in h for h in headers) == 2
    assert len(screen_ai) == 2
    assert "카피를 만들면" not in everything(at)


def test_screen_rerun_does_not_call_again(screen_ai):
    at = make_copies(open_app())

    at.run()
    make_copies(at)  # 같은 문구가 다시 만들어져도 부르지 않는다

    assert len(screen_ai) == 2


# AI가 쓴 후기는 HTML·마크다운으로 해석되지 않게 st.text로만 보여 준다
def test_screen_does_not_render_review_as_markup(screen_ai, monkeypatch):
    evil = "<b>**굵게**</b>"
    monkeypatch.setattr(reviews, "ask_llm",
                        lambda prompt, system="": ai_reply(student=evil))

    at = make_copies(open_app())

    assert evil in texts(at)
    assert not any(evil in m.value for m in at.markdown)


def test_screen_without_key_says_prepared(screen_ai, monkeypatch):
    def no_key(prompt, system=""):
        raise llm_client.LLMKeyError("키 없음")

    monkeypatch.setattr(reviews, "ask_llm", no_key)

    at = make_copies(open_app())

    shown = texts(at)
    assert all(shown.count(review) == 2 for review in prepared())
    assert "미리 써 둔 후기" in everything(at)


def test_screen_reviews_do_not_change_agent_numbers(screen_ai):
    plain = run_agent(open_app(), impressions=500, max_rounds=3).table[0].value

    with_reviews = run_agent(make_copies(open_app()), impressions=500, max_rounds=3).table[0].value

    assert with_reviews.equals(plain)
