"""문구 하나를 받아 가상 고객 3명의 한 줄 후기를 만드는 파일.

후기는 화면에 보여 주기만 한다. 클릭 숫자(agent.py, duel.py)에는 쓰지 않는다.
AI 호출은 문구당 한 번이고, 결과는 프로그램이 켜져 있는 동안 저장해 둔다.
키가 없거나 AI 답을 쓸 수 없으면 미리 써 둔 후기를 쓴다.
"""

import json
import re
import threading

from llm_client import LLMKeyError, ask_llm
from prompts import build_review_prompt

# (AI 답의 키, 아이콘, 이름, 미리 써 둔 후기)
CUSTOMERS = (
    ("student", "🐭", "짠돌이 대학생", "용돈 생각하면 한 번 더 따져 보고 고를래!"),
    ("worker", "🐱", "바쁜 직장인", "바빠서 길게는 못 보니 일단 저장해 둘게요."),
    ("mz", "🐰", "트렌드 MZ", "오 이건 한번 눌러 보고 싶은 느낌인데?"),
)

MAX_REVIEW_LENGTH = 50  # "40자 안팎"의 상한. 넘으면 자르지 않고 미리 써 둔 후기로 바꾼다

# 문구에 없으면 후기에도 쓸 수 없는 말 (혜택을 지어낸 것으로 본다)
FACT_WORDS = ("무료", "공짜", "할인", "쿠폰", "증정", "적립", "배송")
INSULTS = ("거지", "바보", "멍청", "한심", "쓰레기", "꼰대", "틀딱", "호구", "찌질")

_NUMBER = re.compile(r"\d+(?:\.\d+)?")

_cache = {}  # {문구: JSON 문자열}
_lock = threading.Lock()  # 화면 여러 개가 동시에 같은 문구를 물어도 한 번만 부른다


def clear_cache():
    _cache.clear()


def _numbers(text):
    return set(_NUMBER.findall(text.replace(",", "")))


def is_valid_review(review, copy):
    """한 줄 후기가 규칙을 지키는지 본다.

    코드로 확인할 수 있는 것(길이, 문구에 없는 숫자·혜택 말, 정해 둔 비하 표현)만 거른다.
    문구에 없는 기능을 말로 지어낸 것까지는 알아내지 못하며, 그 부분은 프롬프트에 맡긴다.
    """
    return (isinstance(review, str)
            and 0 < len(review) <= MAX_REVIEW_LENGTH
            and _numbers(review) <= _numbers(copy)
            and not any(word in review and word not in copy for word in FACT_WORDS)
            and not any(word in review for word in INSULTS))


def _parse(reply):
    """AI 답에서 { } 부분을 읽는다. 읽을 수 없으면 빈 dict."""
    try:
        data = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
    except (AttributeError, TypeError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _as_json(answers, copy):
    """AI 답(dict)을 결과 JSON으로 만든다. 못 쓰는 후기는 그 고객의 미리 써 둔 후기로 채운다."""
    items = []
    for key, icon, name, prepared in CUSTOMERS:
        review = answers.get(key)
        if isinstance(review, str):
            review = " ".join(review.split())  # 한 줄로
        usable = is_valid_review(review, copy)
        items.append({"icon": icon, "name": name,
                      "review": review if usable else prepared, "prepared": not usable})
    return json.dumps({"reviews": items}, ensure_ascii=False)


def get_reviews(copy):
    """가상 고객 3명의 후기를 JSON 문자열로 돌려준다. 예외를 밖으로 내보내지 않는다.

    {"reviews": [{"icon", "name", "review", "prepared": 미리 써 둔 후기인지}, ...3개]}
    """
    copy = str(copy or "").strip()
    if not copy:
        return _as_json({}, copy)

    with _lock:
        if copy in _cache:
            return _cache[copy]
        system, user = build_review_prompt(copy)
        try:
            answers = _parse(ask_llm(user, system=system))
        except LLMKeyError:  # 부르지 못한 것이므로 저장하지 않는다. 키가 생기면 부른다
            return _as_json({}, copy)
        except Exception:  # 불렀다가 실패한 문구는 다시 부르지 않는다
            answers = {}
        _cache[copy] = _as_json(answers, copy)
        return _cache[copy]
