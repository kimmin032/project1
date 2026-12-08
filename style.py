"""화면 꾸밈(2000년대 캐릭터 팬사이트 느낌)만 모아 둔 파일. 기능은 여기에 없다.

- HTML에는 고정 문구와 그림만 넣는다. AI가 쓴 글은 app.py에서 st.write/st.markdown으로만 출력한다.
- 그림은 images/ 폴더에서 읽는다. images/는 GitHub에 올리지 않으므로, 파일이 없거나 못 읽으면
  오류 없이 이모지로 대신 보여 준다.
"""

import base64
import io
from functools import lru_cache
from pathlib import Path

IMAGE_DIR = Path(__file__).parent / "images"
_EXTENSIONS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}

# 그림 이름 → 그림이 없을 때 대신 쓰는 이모지. 바꾸고 싶으면 여기만 고치면 된다.
EMOJI = {
    "chiicawa": "🐭",
    "hachi": "🐱",
    "woosagi": "🐰",
    "kani": "🌸",
    "laco": "🦦",
    "poong": "🐵",
    "sisa": "🦁",
    "bam": "🌰",
    # 곰 그림 (images/deco/)
    "deco/kuma_face": "🐻",
    "deco/kori_face": "🐻‍❄️",
    "deco/tori_blush": "🐥",
    "deco/kuma_laugh": "😄",
    "deco/tori_sweat": "🐥",
    "deco/kuma_nightcap": "😴",
}
DEFAULT_EMOJI = "🎀"


def _shrink(data: bytes, mime: str, max_px: int) -> bytes:
    """그림이 max_px보다 크면 줄여서 화면으로 보내는 양을 아낀다. 못 줄이면 원본 그대로."""
    try:
        from PIL import Image  # streamlit이 함께 설치하는 패키지

        img = Image.open(io.BytesIO(data))
        if max(img.size) <= max_px:
            return data
        img.thumbnail((max_px, max_px))
        out = io.BytesIO()
        if mime == "image/png":
            img.save(out, "PNG", optimize=True)
        else:
            img.convert("RGB").save(out, "JPEG", quality=88)
        return out.getvalue()
    except Exception:
        return data


@lru_cache(maxsize=None)
def _encode(path: str, mime: str, max_px: int = 0) -> str:
    """그림 파일을 읽어 <img src>에 바로 넣을 수 있는 data URI로 바꾼다. (성공한 것만 기억해 둔다)"""
    with open(path, "rb") as f:
        data = f.read()
    if max_px:
        data = _shrink(data, mime, max_px)
    return "data:{};base64,{}".format(mime, base64.b64encode(data).decode("ascii"))


def _image_uri(name: str, max_px: int = 0):
    """images/<name>.png|jpg 의 data URI. 파일이 없거나 못 읽으면 None.

    lion.jpg.jpg 처럼 확장자가 겹쳐 저장된 파일도 찾는다.
    """
    for ext, mime in _EXTENSIONS.items():
        for filename in (name + ext, name + ext + ext):
            path = IMAGE_DIR / filename
            try:
                if path.is_file():
                    return _encode(str(path), mime, max_px)
            except Exception:  # 못 읽는 그림 때문에 화면 전체가 죽으면 안 된다
                continue
    return None


def icon(name: str, size: int = 48) -> str:
    """제목 옆에 붙이는 작은 아이콘."""
    uri = _image_uri(name, size * 3)
    if uri:
        return '<img class="cute-icon" src="{}" style="width:{}px;height:{}px" alt="">'.format(uri, size, size)
    return '<span class="cute-icon-emoji" style="font-size:{}px">{}</span>'.format(
        int(size * 0.85), EMOJI.get(name, DEFAULT_EMOJI))


def sticker(name: str, size: int = 100) -> str:
    """상자 모서리에 스티커처럼 걸쳐 붙이는 그림. 상자(position: relative)를 기준으로 자리를 잡는다."""
    uri = _image_uri(name, size * 3)
    if uri:
        return '<img class="cute-sticker" src="{}" style="width:{}px;height:{}px" alt="">'.format(uri, size, size)
    return '<span class="cute-sticker cute-sticker-emoji" style="font-size:{}px">{}</span>'.format(
        int(size * 0.8), EMOJI.get(name, DEFAULT_EMOJI))


def band(text: str, color: str, icon_name: str = None, sticker_name: str = None) -> str:
    """상자 위쪽 제목 띠. color는 "pink" 또는 "green". text는 고정 문구만 넣는다."""
    return '<div class="cute-band {}{}">{}<span>{}</span>{}</div>'.format(
        color,
        " has-sticker" if sticker_name else "",
        icon(icon_name) if icon_name else "",
        text,
        sticker(sticker_name) if sticker_name else "",
    )


def ribbon_divider() -> str:
    """점선 + 가운데 곰 구분선."""
    return '<div class="cute-ribbon"><span>🐻</span></div>'


def banner_html() -> str:
    """맨 위 배너. 가로를 꽉 채우고 높이는 고정(위아래를 조금 자름). 제목과 안내는 그림 아래 띠에 둔다."""
    uri = _image_uri("header_bear") or _image_uri("banner")  # banner는 새 그림이 없을 때의 예비
    if uri:
        picture = '<img class="cute-banner-img" src="{}" alt="">'.format(uri)
    else:
        picture = '<div class="cute-banner-fallback">🐻</div>'
    return (
        '<div class="cute-banner">{}<div class="cute-banner-title">'
        "<h1>A/B 테스트 마케팅 에이전트</h1>"
        "<p>상품 설명과 타깃을 고르면 A안·B안 문구를 만들어 드려요 ♡</p>"
        "</div></div>"
        '<div class="cute-faces">{}</div>'
        '<div class="cute-notice">화면 장식용 캐릭터 그림(리락쿠마 © SAN-X)은 과제용이며 수익 목적이 없다.</div>'
    ).format(picture, icon("deco/kuma_face", 120))


# 화면 양옆 여백의 장식 그림: (그림 이름, 모양). 위에서 아래로 쌓는다.
DECO_LEFT = (("star", "deco-plain"), ("lion", "deco-photo tilt-left"), ("trio", "deco-photo tilt-right"))
DECO_RIGHT = (("gab", "deco-plain deco-tall"),)
DECO_MAX_PX = {"gab": 720}  # 크게 보여 주는 그림은 원본 크기까지 보낸다. 나머지는 400px로 줄인다.


def deco_html(left=DECO_LEFT, right=DECO_RIGHT) -> str:
    """양옆 여백에 고정해 두는 장식. 그림이 하나도 없으면 빈 글자를 돌려준다. (없는 그림은 그냥 건너뜀)

    화면이 좁으면 CSS가 통째로 숨긴다.
    """
    def side(css_class, items):
        imgs = []
        for name, shape in items:
            uri = _image_uri(name, DECO_MAX_PX.get(name, 400))
            if uri:
                imgs.append('<img class="{}" src="{}" alt="">'.format(shape, uri))
        return '<div class="deco-side {}">{}</div>'.format(css_class, "".join(imgs)) if imgs else ""

    return side("deco-left", left) + side("deco-right", right)


def empty_html() -> str:
    return waiting_html("왼쪽에 상품 정보를 넣고 버튼을 눌러 주세요")


def waiting_html(text: str) -> str:
    """실행 전 빈 화면: 잠옷 모자를 쓴 곰 + 안내. text는 고정 문구만 넣는다."""
    return '<div class="cute-empty">{}<br>{}</div>'.format(icon("deco/kuma_nightcap", 90), text)


def result_face_html(unknown: bool) -> str:
    """결과 카드의 얼굴: 우승이면 웃는 곰, 아직 모름이면 땀 흘리는 병아리."""
    name = "deco/tori_sweat" if unknown else "deco/kuma_laugh"
    return '<div class="cute-faces">{}</div>'.format(icon(name, 108))


def empty_reviews_html() -> str:
    """아직 카피가 없을 때 후기 말풍선 자리에 보여 주는 안내."""
    return waiting_html("후기 말풍선<br>위에서 카피를 만들면 A안·B안 후기가 여기에 보여요")


CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Bagel+Fat+One&family=Hi+Melody&display=swap');

:root {
  --accent: #a9682f; --accent-light: #e9cba7; --line: #c99a6b;
  --soft: #f6e8d0; --accent-dark: #7a4a22;
  --cream: #fff8e1; --brown: #5c3d2e;
}

/* 배경: 크림색. 곰 패턴은 아래 _background_css()가 덧씌운다 */
.stApp { background-color: #fefbc3; }
[data-testid="stHeader"] { background: transparent; }

/* 글씨: 본문은 Hi Melody, 제목은 Bagel Fat One. (아이콘 글꼴은 건드리지 않는다) */
.stApp, .stApp p, .stApp label, .stApp li, .stApp textarea, .stApp input, .stApp button,
.stApp summary p, .stApp [data-baseweb="select"] div {
  font-family: 'Hi Melody', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif;
}
.stApp p, .stApp label, .stApp li, .stApp textarea { font-size: 1.55rem; color: var(--brown); }
.stApp [data-testid="stCaptionContainer"] p { font-size: 1.35rem; }
.stApp input, .stApp [data-baseweb="select"] div { font-size: 1.55rem; }
.stApp [data-baseweb="input"], .stApp [data-baseweb="select"] > div { min-height: 3.1rem; }
.stApp [data-testid="stTable"] th, .stApp [data-testid="stTable"] td { font-size: 1.35rem; }
.stApp h1, .stApp h2, .stApp h3, .cute-band, .stApp summary p {
  font-weight: 400; font-family: 'Bagel Fat One', 'Malgun Gothic', sans-serif;
}

/* 하늘색 구름 틀(테두리 자리) 안에 크림색 큰 박스 */
.block-container {
  max-width: 1200px; margin-top: 1rem; padding: 1.2rem 1.4rem 2rem;
  border: 26px solid transparent; border-radius: 42px;
  background:
    linear-gradient(#fdf3d6, #fdf3d6) padding-box,
    radial-gradient(circle at 30px 22px, #fff 13px, transparent 14px) 0 0 / 110px 64px border-box,
    radial-gradient(circle at 47px 17px, #fff 16px, transparent 17px) 0 0 / 110px 64px border-box,
    radial-gradient(circle at 64px 23px, #fff 12px, transparent 13px) 0 0 / 110px 64px border-box,
    radial-gradient(circle at 92px 52px, #fff 8px, transparent 9px) 0 0 / 110px 64px border-box,
    linear-gradient(#a9dcf7, #a9dcf7) border-box;
}

/* 배너: 가로 꽉 차게, 제목은 그림 아래 */
.cute-banner { border: 3px solid var(--accent-light); border-radius: 14px; background: #fff; overflow: hidden; }
.cute-banner-img { display: block; width: 100%; height: 260px; object-fit: cover; object-position: center 25%; }
.cute-banner-fallback { padding: 1rem; font-size: 3rem; text-align: center; background: var(--soft); }
.cute-banner-title { text-align: center; padding: .5rem 1rem .8rem; background: var(--cream); border-top: 3px dotted var(--accent-light); }
.cute-banner-title h1 {
  margin: 0; padding: 0; font-size: 2.35rem; letter-spacing: -.02em; color: var(--accent);
  text-shadow: 2px 2px 0 #fff, -2px -2px 0 #fff, 2px -2px 0 #fff, -2px 2px 0 #fff, 0 3px 0 var(--accent-light);
}
.stApp .cute-notice { box-sizing: border-box; max-width: 100%; margin-top: .4rem; padding: 0 .5rem; text-align: center; overflow-wrap: anywhere; font-size: 1.2rem; color: var(--brown); }
[data-testid="stElementContainer"]:has(.cute-notice), [data-testid="stElementContainer"]:has(.cute-notice) div { width: 100% !important; max-width: 100%; }
.cute-banner-title p { margin: .1rem 0 0; color: var(--brown); font-size: 1.55rem; }

/* 리본 구분선 */
.cute-ribbon { display: flex; align-items: center; gap: .6rem; margin: .8rem 0; }
.cute-ribbon::before, .cute-ribbon::after { content: ""; flex: 1; border-top: 3px dotted #d9a877; }
.cute-ribbon span { font-size: 1.5rem; }

/* 상자: 크림 바탕, 얇은 테두리, 둥근 모서리 (입력 패널 · A안 · B안) */
.st-key-menu, .st-key-box_a, .st-key-box_b {
  position: relative; background: #fffbea; border: 1px solid #d6b44c; border-radius: 14px;
  padding: 0 0 14px; margin-top: 12px;
}
/* 가로 여백은 안쪽 요소가 갖는다. (제목 띠는 첫 요소라 여백 없이 상자 폭에 꼭 맞는다) */
.st-key-menu > [data-testid="stElementContainer"]:not(:first-child),
.st-key-box_a > [data-testid="stElementContainer"]:not(:first-child),
.st-key-box_b > [data-testid="stElementContainer"]:not(:first-child) { padding: 0 14px; }
.st-key-menu [data-testid="stElementContainer"], .st-key-menu [data-testid="stMarkdown"], .st-key-menu [data-testid="stMarkdownContainer"],
.st-key-box_a [data-testid="stElementContainer"], .st-key-box_a [data-testid="stMarkdown"], .st-key-box_a [data-testid="stMarkdownContainer"],
.st-key-box_b [data-testid="stElementContainer"], .st-key-box_b [data-testid="stMarkdown"], .st-key-box_b [data-testid="stMarkdownContainer"] { overflow: visible; }

/* 제목 띠: 연노랑 바탕, 얇은 테두리, 오른쪽 끝에 곰. A안·B안은 글씨색으로 구분 */
.cute-band {
  display: flex; align-items: center; gap: .6rem; box-sizing: border-box; min-height: 62px; margin: 0 0 .5rem; padding: .3rem .9rem;
  font-size: 1.65rem; background: #fff1a8; border: 1px solid #d6b44c; border-radius: 9px;
}
.cute-band::after { content: "🐻"; margin-left: auto; }
.cute-band.has-sticker { padding-right: 112px; } /* 오른쪽 스티커(100px) 자리 */
.cute-band.pink { color: #8a4b17; }
.cute-band.green { color: #1d5fa8; }

/* 그 밖의 섹션(제목 띠로 시작하는 묶음): 크림 상자. 배치가 틀어지지 않게 여백은 그림자로 바깥에 그린다 */
[data-testid="stVerticalBlock"]:not(.st-key-menu):not(.st-key-box_a):not(.st-key-box_b):has(> [data-testid="stElementContainer"]:first-child .cute-band) {
  background: #fffbea; border-radius: 6px; box-shadow: 0 0 0 10px #fffbea, 0 0 0 11px #d6b44c;
  margin-top: 12px; margin-bottom: 16px;
}
/* 상자 안의 상자(결정 기록 · 최종 결과 등)는 테두리를 좁게 */
[data-testid="stVerticalBlock"] [data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"]:first-child .cute-band):not(.st-key-menu):not(.st-key-box_a):not(.st-key-box_b):not(.st-key-agent_duel):not(.st-key-agent_review) {
  box-shadow: 0 0 0 5px #fffbea, 0 0 0 6px #d6b44c;
}
[data-testid="stExpander"] [data-testid="stVerticalBlock"] { box-shadow: none !important; }

/* 탭: 연노랑 바탕의 파란 밑줄 링크 */
.stTabs [data-baseweb="tab-list"] { gap: .6rem; flex-wrap: wrap; }
.stTabs [data-baseweb="tab"] {
  height: auto; padding: .35rem 1rem; background: #fff6bf; border: 1px solid #d6b44c; border-radius: 10px 10px 0 0;
}
.stTabs [data-baseweb="tab"] p { font-family: 'Bagel Fat One', sans-serif; font-size: 1.25rem; color: #1a56c4; text-decoration: underline; }
.stTabs [data-baseweb="tab"]:hover p { color: #c0392b; }
.stTabs [data-baseweb="tab"][aria-selected="true"] { background: #ffe66b; border-width: 2px; }
.stTabs [data-baseweb="tab"][aria-selected="true"] p { color: #0b2f7a; text-decoration-thickness: 3px; }
.stTabs [data-baseweb="tab-highlight"] { display: none; }
.stTabs [data-baseweb="tab-panel"] { padding: 1.4rem 12px 0; } /* 좌우 12px은 섹션 상자 테두리 자리 */

.cute-icon { object-fit: contain; flex: none; }
.cute-icon-emoji { line-height: 1; flex: none; }

/* 스티커: 상자 오른쪽 위 모서리에 살짝 걸쳐 붙인다 */
.cute-sticker { position: absolute; top: -50px; right: 6px; transform: rotate(8deg); z-index: 5; pointer-events: none; object-fit: contain; }
.cute-sticker-emoji { line-height: 1; }

/* 입력 위젯 */
.st-key-menu [data-baseweb="textarea"], .st-key-menu [data-baseweb="select"] > div {
  background: #fff; border: 2px solid #d9b38c !important; border-radius: 10px;
}
.st-key-menu button, .stButton button {
  width: 100%; font-family: 'Bagel Fat One', sans-serif; font-size: 1.4rem; color: #4a2c14;
  background: linear-gradient(#f3d9b5, #d3a06a); border: 2px solid var(--accent-dark); border-radius: 999px;
}
.st-key-menu button:hover, .stButton button:hover {
  background: linear-gradient(#f8e6cb, #dcae7b); color: #4a2c14; border-color: var(--accent-dark);
}

/* 접는 영역(세부 설정 · 채널 버전 · CTR 가설)도 같은 상자 스타일 */
[data-testid="stExpander"] details {
  background: var(--cream); border: 5px double var(--line); border-radius: 14px; overflow: hidden;
}
[data-testid="stExpander"] summary { background: var(--soft); }
[data-testid="stExpander"] summary:hover { background: #fbf1de; }
[data-testid="stExpander"] summary p { color: var(--accent-dark); font-size: 1.4rem; }
[data-testid="stExpander"] .cute-band { margin: 0 0 .5rem; border-radius: 9px; }
[data-testid="stExpander"] .cute-band.has-sticker { padding-right: .9rem; }

/* 양옆 여백의 장식 그림: 화면에 고정(스크롤해도 제자리), 가운데 내용 밖에만 놓는다. 좁으면 숨김 */
:root {
  --deco-w: clamp(140px, calc(50vw - 616px - 20px), 260px);
  --deco-w-right: clamp(150px, calc(50vw - 610px - 10px), 420px); /* gab은 여백을 거의 다 채울 만큼 크게 */
}
.deco-side { display: none; }
.cute-faces { display: flex; justify-content: center; gap: 14px; margin: .5rem 0 .2rem; }
@media (min-width: 1560px) and (min-height: 650px) {
  .deco-side {
    display: flex; flex-direction: column; align-items: center; gap: 16px;
    position: fixed; top: 4.5rem; z-index: 0; pointer-events: none;
  }
  .deco-left { right: calc(50% + 616px); width: min(var(--deco-w), 170px); }
  .deco-right { left: calc(50% + 610px); width: var(--deco-w-right); }
  .deco-side img { display: block; width: 100%; height: auto; box-sizing: border-box; }
  .deco-plain { filter: drop-shadow(2px 3px 0 rgba(150, 100, 60, .35)); }
  .deco-tall { max-height: 88vh; object-fit: contain; object-position: top; }
  /* 사진 카드: 흰 테두리를 살짝 */
  .deco-photo { border: 7px solid #fff; border-radius: 6px; box-shadow: 0 3px 8px rgba(100, 60, 30, .28); }
  .tilt-left { transform: rotate(-2deg); }
  .tilt-right { transform: rotate(2deg); }
}

/* 결과가 없을 때 안내 */
.cute-empty {
  background: var(--cream); border: 3px dashed #d9a877; border-radius: 14px; padding: 2rem 1rem;
  text-align: center; font-family: 'Bagel Fat One', sans-serif; font-size: 1.5rem; color: var(--accent);
}

/* 에이전트 실행 영역 */
.st-key-agent_result [data-testid="stText"] {
  white-space: pre-wrap; overflow-wrap: anywhere; font-size: 1.3rem; color: var(--brown);
  font-family: 'Hi Melody', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif;
  background: #fff; border: 2px solid #d9b38c; border-radius: 10px; padding: .6rem .8rem;
}
/* 후기 말풍선: 둥근 상자 + 왼쪽 아래 꼬리 */
[class*="st-key-bubble_"] {
  position: relative; background: #fff; border: 3px solid var(--accent-light); border-radius: 18px;
  padding: .6rem 1rem; margin-bottom: 14px;
}
[class*="st-key-bubble_b_"] { border-color: var(--soft); }
[class*="st-key-bubble_"]::after {
  content: ""; position: absolute; left: 26px; bottom: -10px; width: 14px; height: 14px; background: #fff;
  border-right: 3px solid var(--accent-light); border-bottom: 3px solid var(--accent-light); transform: rotate(45deg);
}
[class*="st-key-bubble_b_"]::after { border-color: var(--soft); }
[class*="st-key-bubble_"] [data-testid="stText"] {
  white-space: pre-wrap; overflow-wrap: anywhere; font-size: 1.4rem; color: var(--brown);
  font-family: 'Hi Melody', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif;
}
</style>
"""


def _background_css() -> str:
    """images/bg_bear 그림을 바탕에 반복해서 까는 CSS. 그림이 없으면 크림색 단색으로 보인다."""
    uri = _image_uri("bg_bear", 900)
    if not uri:
        return ""
    return (
        "<style>.stApp { background-image: url(%s);"
        " background-size: 900px auto; background-repeat: repeat; }</style>" % uri
    )


CSS += _background_css()


def _band_face_css() -> str:
    """제목 띠 오른쪽 끝의 🐻를 작은 얼굴 그림으로 바꾼다. 그림이 없으면 🐻 그대로."""
    rules = []
    for color, name in (("pink", "kuma_laugh"), ("green", "kori_face")):
        uri = _image_uri("deco/" + name, 96)
        if uri:
            rules.append(
                '.cute-band.%s::after { content: ""; flex: none; width: 48px; height: 48px;'
                " background: url(%s) center / contain no-repeat; }" % (color, uri))
    return "<style>{}</style>".format("".join(rules)) if rules else ""


CSS += _band_face_css()


def _corner_css() -> str:
    """섹션 상자의 오른쪽 아래 안쪽 모서리에 작은 그림을 하나씩 넣는다. 그림이 없으면 건너뛴다."""
    block = '[data-testid="stVerticalBlock"]'
    band_first = ':has(> [data-testid="stElementContainer"]:first-child .cute-band%s)'
    unnamed = '.stTabs ' + block + ':not([class*="st-key-"])' + band_first
    corners = (
        (unnamed % ".pink", "kori_flower"),  # 에이전트 실행 · 최종 결과
        (unnamed % ".green", "kori_tori"),  # 결정 기록
        (".st-key-agent_duel", "kuma_thumbsup"),
        (".st-key-agent_review" + band_first % "", "kori_strawberry"),
        (".st-key-menu", "kuma_latte"),
        (".st-key-box_a", "tori_3d"),
        (".st-key-box_b", "chairoi_stand"),
    )
    rules = []
    for selector, name in corners:
        uri = _image_uri("deco/" + name, 210)
        if uri:
            rules.append(
                '%s { position: relative; padding-bottom: 76px; }'
                '%s::after { content: ""; position: absolute; right: 6px; bottom: 4px; width: 70px; height: 70px;'
                " pointer-events: none; background: url(%s) center / contain no-repeat; }" % (selector, selector, uri))
    return "<style>{}</style>".format("".join(rules)) if rules else ""


CSS += _corner_css()


def _folder_tab_css() -> str:
    """탭을 폴더 모양(가로 120px)으로. 선택한 탭은 갈색, 나머지는 크림색. 그림이 없으면 노란 탭 그대로."""
    brown, cream = _image_uri("folder_brown"), _image_uri("folder_cream")
    if not (brown and cream):
        return ""
    # 그림의 투명 여백이 잘리도록 133.6px로 깔고 왼쪽·위로 당긴다. 이름은 곰 입 아래에 둔다.
    return (
        "<style>"
        '.stTabs [data-baseweb="tab-list"] { justify-content: center; gap: 12px; height: auto; }'
        '.stTabs [data-baseweb="tab"] { width: 120px; height: 100px !important; padding: 0 0 5px; border: 0;'
        " border-radius: 0; align-items: flex-end; justify-content: center;"
        " background: url(%s) -6.8px -16.8px / 133.6px 133.6px no-repeat; }"
        '.stTabs [data-baseweb="tab"][aria-selected="true"] { border: 0; background: url(%s) -6.8px -16.8px / 133.6px 133.6px no-repeat; }'
        '.stTabs [data-baseweb="tab"] p, .stTabs [data-baseweb="tab"]:hover p, .stTabs [data-baseweb="tab"][aria-selected="true"] p {'
        " margin: 0; font-size: .95rem; line-height: 1.15; color: #3f2412; text-decoration: none; white-space: nowrap; }"
        '.stTabs [data-baseweb="tab"]:hover { transform: translateY(-3px); }'
        '.stTabs [data-baseweb="tab-border"] { display: none; }'
        "</style>" % (cream, brown)
    )


CSS += _folder_tab_css()


def _review_css() -> str:
    """후기 말풍선: 이름 앞 이모지 자리에 그림(32px)을 덮어 보여 주고, 후기 글(st.text)에 귀여운 글씨체를 쓴다.

    이모지 글자와 페르소나 데이터는 그대로다. 그림이 없으면 이모지가 보인다.
    """
    # st.text는 안쪽 요소에 고정폭 글꼴이 따로 걸려 있어서 안쪽까지 물려준다
    rules = ['.stApp [data-testid="stText"] * { font-family: inherit !important; font-size: inherit !important; }']
    # 말풍선 번호 순서 = reviews.CUSTOMERS 순서 (짠돌이 대학생, 바쁜 직장인, 트렌드 MZ)
    for number, name in enumerate(("kori_strawberry", "kuma_latte", "chairoi_face")):
        uri = _image_uri("deco/" + name, 96)
        if uri:
            selector = ", ".join(
                '.st-key-bubble_%s_%d [data-testid="stMarkdownContainer"] p' % (side, number) for side in "ab")
            before = ", ".join(part + "::before" for part in selector.split(", "))
            rules.append(
                "%s { position: relative; }"
                '%s { content: ""; position: absolute; left: 0; top: 50%%; transform: translateY(-50%%);'
                " width: 34px; height: 32px; background: #fff url(%s) center / contain no-repeat; }"
                % (selector, before, uri))
    return "<style>{}</style>".format("".join(rules))


CSS += _review_css()
