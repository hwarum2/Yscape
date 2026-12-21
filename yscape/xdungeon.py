"""xdungeon.net (비트포비아 던전) 예약 페이지 조회/파싱."""

from __future__ import annotations

import html
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
BASE = "https://xdungeon.net/layout/res/"
USER_AGENT = "Mozilla/5.0 (Yscape personal watcher)"

# 사이트 지점 팝업(location.act.php)에 적힌 "예약 오픈 시간". 매일 같은 시각에 하루치가 새로 열린다.
BRANCHES: dict[str, tuple[int, time]] = {
    "홍대던전": (3, time(13, 0)),
    "던전101": (1, time(14, 0)),
    "홍대던전Ⅲ": (5, time(15, 0)),
    "강남던전": (2, time(16, 0)),
    "강남던전Ⅱ": (4, time(17, 0)),
    "던전루나(강남)": (6, time(18, 0)),
    "던전스텔라(강남)": (9, time(19, 0)),
    "서면던전(부산)": (7, time(20, 0)),
    "서면던전 레드(부산)": (10, time(21, 0)),
}

# 오픈 시각이 지나면 오늘부터 이 일수만큼 뒤 날짜까지 예약 가능 (오늘 포함 7일).
OPEN_DAYS_AHEAD = 6


def _norm(s: str) -> str:
    """비교용: 공백 제거 + 소문자 + 로마숫자 Ⅱ/Ⅲ를 2/3으로."""
    s = s.replace("Ⅱ", "2").replace("Ⅲ", "3").replace("Ⅰ", "1")
    return re.sub(r"\s+", "", s).lower()


def find_branch(name: str) -> str:
    """사용자가 적은 지점 이름을 사이트의 정식 이름으로 바꾼다 ("홍대던전3", "던전루나" 등 허용)."""
    n = _norm(name)
    exact = [b for b in BRANCHES if _norm(b) == n]
    if exact:
        return exact[0]
    partial = [b for b in BRANCHES if _norm(b).startswith(n)]
    if len(partial) == 1:
        return partial[0]
    raise ValueError(f"지점 '{name}'을(를) 찾을 수 없어요. 가능한 지점: {', '.join(BRANCHES)}")


def open_datetime(branch: str, day: date) -> datetime:
    """해당 날짜(KST)에 이 지점의 새 날짜가 열리는 시각."""
    return datetime.combine(day, BRANCHES[branch][1], tzinfo=KST)


def newly_opened_date(day: date) -> date:
    """`day`의 오픈 시각에 새로 열리는 이용 날짜."""
    return day + timedelta(days=OPEN_DAYS_AHEAD)


@dataclass
class Slot:
    time: str  # "19:20"
    available: bool
    url: str | None = None  # 예약하기 페이지 (예약 가능할 때만)


@dataclass
class Theme:
    name: str
    is_open: bool  # False면 "예약 오픈시간이 아닙니다"
    slots: list[Slot] = field(default_factory=list)


def list_url(branch: str, day: date) -> str:
    q = urllib.parse.urlencode({"go": "rev.main", "s_zizum": BRANCHES[branch][0], "rev_days": day.isoformat()})
    return f"{BASE}home.php?{q}"


def fetch_html(url: str, timeout: float = 10) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


_BOX_SPLIT = re.compile(r'<div class="box">')
_TITLE = re.compile(r'<p class="tit">(.*?)</p>', re.S)
_LI = re.compile(r'<li class="([^"]*)">(.*?)</li>', re.S)
_TIME = re.compile(r"(\d{1,2}:\d{2})\s*</a>")
_MAKE_LINK = re.compile(r'<a href="(home\.php\?go=rev\.make&(?:amp;)?crypt_data=[^"]+)"')


def parse_themes(page: str) -> list[Theme]:
    """예약하기 목록 페이지에서 테마별 시간대를 뽑는다."""
    start = page.find('<div class="thm_box">')
    body = page[start:] if start >= 0 else page
    # 주석 안의 옛 링크(theme_num=...)는 무시
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    themes: list[Theme] = []
    for chunk in _BOX_SPLIT.split(body)[1:]:
        m = _TITLE.search(chunk)
        if not m:
            continue
        name = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
        is_open = "예약 오픈시간이 아닙니다" not in chunk
        slots = []
        for cls, inner in _LI.findall(chunk):
            tm = _TIME.search(inner)
            if not tm:
                continue
            link = _MAKE_LINK.search(inner)
            available = "dead" not in cls.split() and link is not None
            url = BASE + html.unescape(link.group(1)) if available else None
            slots.append(Slot(time=tm.group(1).zfill(5), available=available, url=url))
        themes.append(Theme(name=name, is_open=is_open, slots=slots))
    return themes


def find_theme(themes: list[Theme], wanted: str) -> Theme | None:
    w = _norm(wanted)
    for t in themes:
        if _norm(t.name) == w:
            return t
    matches = [t for t in themes if w in _norm(t.name)]
    return matches[0] if len(matches) == 1 else None


def fetch_themes(branch: str, day: date) -> list[Theme]:
    return parse_themes(fetch_html(list_url(branch, day)))
