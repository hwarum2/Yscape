"""예약 오픈 시각에 맞춰 원하는 테마를 감시하고 텔레그램으로 알려준다.

캡차 입력과 입금은 사람이 직접 한다. 이 도구는 열리는 순간을 잡아 바로 예약 링크를 보내 주는 역할만 한다.

사용 예:
    python -m yscape.watch               # 앞으로 70분 안에 열리는 대상이 있으면 기다렸다가 감시
    python -m yscape.watch --now         # 지금 바로 한 번 확인 (이미 열린 날짜의 빈자리 확인용)
    python -m yscape.watch --dry-run     # 텔레그램 대신 콘솔 출력
"""

from __future__ import annotations

import argparse
import html
import sys
import time as _time
import tomllib
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from . import telegram, xdungeon
from .xdungeon import KST

WEEKDAYS = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6,
            "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
WEEKDAY_KO = "월화수목금토일"


@dataclass
class Target:
    branch: str
    theme: str
    dates: set[date]
    weekdays: set[int]
    times: list[str]  # 비어 있으면 모든 시간

    def wants(self, day: date) -> bool:
        return day in self.dates or day.weekday() in self.weekdays

    def label(self) -> str:
        return f"{self.branch} · {self.theme}"


def parse_weekday(w) -> int:
    key = str(w).strip().lower()
    for k in (key, key[:3], key[:1]):  # "토요일" -> "토", "saturday" -> "sat"
        if k in WEEKDAYS:
            return WEEKDAYS[k]
    raise ValueError(f"요일 '{w}'을(를) 알 수 없어요 (예: 토, 일, sat)")


PRUNE_GRACE = timedelta(minutes=15)


def prune(targets: list[Target], now: datetime) -> list[Target]:
    """오픈 시각이 이미 지난 날짜는 빼고, 남은 날짜가 없는 대상은 목록에서 없앤다 (요일 대상은 유지)."""
    kept = []
    for t in targets:
        dates = {d for d in t.dates if open_at_for(t.branch, d) + PRUNE_GRACE > now}
        if dates or t.weekdays:
            kept.append(Target(t.branch, t.theme, dates, t.weekdays, t.times))
    return kept


def load_targets(path: Path, now: datetime | None = None) -> list[Target]:
    """targets.toml 읽기. now를 주면 이미 오픈이 끝난 날짜는 자동으로 뺀다."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    targets = []
    for i, t in enumerate(data.get("target", []), 1):
        if t.get("enabled", True) is False:
            continue
        try:
            branch = xdungeon.find_branch(t["branch"])
            dates = {date.fromisoformat(str(d)) for d in t.get("dates", [])}
            weekdays = {parse_weekday(w) for w in t.get("weekdays", [])}
            times = [str(x).zfill(5) for x in t.get("times", [])]
        except (KeyError, ValueError) as e:
            raise SystemExit(f"targets.toml {i}번째 대상 설정 오류: {e}")
        if not dates and not weekdays:
            raise SystemExit(f"targets.toml {i}번째 대상: dates 또는 weekdays 중 하나는 적어야 해요.")
        targets.append(Target(branch, t["theme"], dates, weekdays, times))
    return prune(targets, now) if now is not None else targets


def fmt_day(d: date) -> str:
    return f"{d.month}/{d.day}({WEEKDAY_KO[d.weekday()]})"


def first_unopened_date(branch: str, now: datetime) -> date:
    """아직 예약이 열리지 않은 가장 이른 이용 날짜."""
    today = now.date()
    opened_today = now >= xdungeon.open_datetime(branch, today)
    return today + timedelta(days=xdungeon.OPEN_DAYS_AHEAD + (1 if opened_today else 0))


def open_at_for(branch: str, day: date) -> datetime:
    """이용 날짜 `day`의 예약이 열리는 시각."""
    return xdungeon.open_datetime(branch, day - timedelta(days=xdungeon.OPEN_DAYS_AHEAD))


def fmt_open(dt: datetime) -> str:
    return f"{fmt_day(dt.date())} {dt:%H:%M}"


def describe_targets(targets: list[Target], now: datetime) -> str:
    if not targets:
        return "📋 감시 중인 대상이 없어요. targets.toml에 추가해 주세요."
    lines = [f"📋 감시 중인 대상 {len(targets)}개"]
    for t in targets:
        times = ", ".join(t.times) if t.times else "전체 시간"
        first = first_unopened_date(t.branch, now)
        lines.append(f"\n<b>{html.escape(t.label())}</b> · {html.escape(times)}")
        for d in sorted(t.dates):
            if d < now.date():
                state = "지난 날짜"
            elif d < first:
                state = "이미 열림 (빈자리 확인은 Actions에서 now 실행)"
            else:
                state = f"{fmt_open(open_at_for(t.branch, d))} 오픈"
            lines.append(f"• {fmt_day(d)} → {state}")
        if t.weekdays:
            days = "·".join(WEEKDAY_KO[w] for w in sorted(t.weekdays))
            nxt = next(first + timedelta(days=i) for i in range(7) if (first + timedelta(days=i)).weekday() in t.weekdays)
            lines.append(f"• 매주 {days} → 다음: {fmt_day(nxt)} ({fmt_open(open_at_for(t.branch, nxt))} 오픈)")
    return "\n".join(lines)


def build_message(target: Target, day: date, themes: list[xdungeon.Theme], opened_now: bool) -> str | None:
    """대상에 맞는 결과 메시지. 알릴 게 없으면 None."""
    head = f"<b>{html.escape(target.label())}</b> · {fmt_day(day)}"
    theme = xdungeon.find_theme(themes, target.theme)
    if theme is None:
        names = ", ".join(t.name for t in themes) or "(없음)"
        return f"⚠️ {head}\n테마 '{html.escape(target.theme)}'를 찾지 못했어요.\n이 지점 테마: {html.escape(names)}"
    if not theme.is_open:
        return None
    wanted = [s for s in theme.slots if not target.times or s.time in target.times]
    free = [s for s in wanted if s.available]
    if free:
        lines = [f"🔓 {head} 예약 가능!" if opened_now else f"✅ {head} 빈자리 있어요"]
        lines += [f'👉 <a href="{html.escape(s.url or "")}">{s.time} 예약하기</a>' for s in free]
        lines.append("'예약채우기' 북마크 → 캡차 5자리 → 예약하기 → <b>10분 안에 입금</b>해야 확정돼요.")
        return "\n".join(lines)
    if opened_now:
        want = ", ".join(target.times) if target.times else "전체"
        return f"😢 {head} 열렸지만 원하는 시간({want})이 이미 마감됐어요."
    return None


def sleep_until(when: datetime, label: str = "") -> None:
    wait = (when - datetime.now(KST)).total_seconds()
    if wait > 0:
        if label:
            print(f"{label} ({wait:.0f}초)", flush=True)
        _time.sleep(wait)


REMINDERS = (5, 1)  # 오픈 몇 분 전에 준비 알림을 보낼지


def send_reminders(open_at: datetime, branch: str, day: date, wanted: list[Target], args) -> None:
    """오픈 5분 전, 1분 전에 준비 알림. 이미 지난 시각은 건너뛴다."""
    what = "\n".join(
        f"• {html.escape(t.theme)} {', '.join(t.times) if t.times else '전체 시간'}" for t in wanted
    )
    for m in REMINDERS:
        at = open_at - timedelta(minutes=m)
        if datetime.now(KST) >= at:
            continue
        sleep_until(at, f"[{branch}] {m}분 전 알림 대기")
        notify(f"⏰ <b>{branch}</b> {fmt_day(day)} 예약 오픈 {m}분 전이에요 ({open_at:%H:%M})\n{what}\n"
               "휴대폰 들고 대기해 주세요!", args)


def poll_until_open(branch: str, day: date, open_at: datetime, max_wait: float, interval: float,
                    lead: float) -> list[xdungeon.Theme] | None:
    """오픈 직전부터 페이지를 반복 조회해서 열리면 테마 목록을 돌려준다."""
    sleep_until(open_at - timedelta(seconds=lead), f"[{branch}] {open_at:%H:%M} 오픈 대기")
    deadline = open_at + timedelta(seconds=max_wait)
    tries = 0
    while datetime.now(KST) < deadline:
        tries += 1
        try:
            themes = xdungeon.fetch_themes(branch, day)
            if themes and any(t.is_open for t in themes):
                print(f"[{branch}] {fmt_day(day)} 오픈 확인 ({tries}회째, {datetime.now(KST):%H:%M:%S})", flush=True)
                return themes
        except Exception as e:  # 네트워크 일시 오류는 계속 재시도
            print(f"[{branch}] 조회 오류: {e}", file=sys.stderr, flush=True)
        _time.sleep(interval)
    return None


def run_scheduled(targets: list[Target], now: datetime, args, done: set | None = None) -> int:
    """곧(또는 방금) 열리는 지점만 골라 오픈 순간을 감시한다.

    done: 이미 처리한 (지점, 날짜). 서버처럼 계속 도는 경우 같은 오픈을 두 번 알리지 않게 한다.
    """
    today = now.date()
    by_branch: dict[str, list[Target]] = defaultdict(list)
    for t in targets:
        by_branch[t.branch].append(t)

    jobs = []
    for branch, ts in by_branch.items():
        open_at = xdungeon.open_datetime(branch, today)
        day = xdungeon.newly_opened_date(today)
        if not (now - timedelta(minutes=args.late_grace) <= open_at <= now + timedelta(minutes=args.lookahead)):
            continue
        wanted = [t for t in ts if t.wants(day)]
        if wanted and (done is None or (branch, day) not in done):
            jobs.append((open_at, branch, day, wanted))

    if not jobs:
        print("곧 열리는 감시 대상이 없어요.")
        return 0

    for open_at, branch, day, wanted in sorted(jobs):
        if done is not None:
            done.add((branch, day))
        send_reminders(open_at, branch, day, wanted, args)
        themes = poll_until_open(branch, day, open_at, args.max_wait, args.interval, args.lead)
        if themes is None:
            notify(f"⚠️ {branch} {fmt_day(day)} 오픈 시각이 지나도 예약이 열리지 않았어요. 사이트를 직접 확인해 주세요.\n"
                   f"{xdungeon.list_url(branch, day)}", args)
            continue
        for t in wanted:
            msg = build_message(t, day, themes, opened_now=True)
            if msg:
                notify(msg, args)
    return 0


def run_now(targets: list[Target], now: datetime, args) -> int:
    """지금 예약 가능한 기간 안의 대상 날짜를 모두 한 번씩 확인한다."""
    today = now.date()
    cache: dict[tuple[str, date], list[xdungeon.Theme]] = {}
    found = 0
    for t in targets:
        days = [today + timedelta(days=i) for i in range(xdungeon.OPEN_DAYS_AHEAD + 1)]
        for day in (d for d in days if t.wants(d)):
            key = (t.branch, day)
            if key not in cache:
                cache[key] = xdungeon.fetch_themes(t.branch, day)
            msg = build_message(t, day, cache[key], opened_now=False)
            if msg:
                found += 1
                notify(msg, args)
    if not found:
        print("지금 알릴 빈자리가 없어요.")
    return 0


def notify(text: str, args) -> None:
    if args.dry_run:
        print("----- 알림 -----\n" + text)
    else:
        telegram.send(text)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="xdungeon 예약 오픈 감시 + 텔레그램 알림")
    p.add_argument("--targets", default="targets.toml", type=Path)
    p.add_argument("--now", action="store_true", help="지금 바로 한 번 확인")
    p.add_argument("--list", action="store_true", help="감시 목록을 텔레그램으로 보내기")
    p.add_argument("--test", action="store_true", help="텔레그램 연결 테스트 메시지 보내기")
    p.add_argument("--dry-run", action="store_true", help="텔레그램 대신 콘솔 출력")
    p.add_argument("--lookahead", type=float, default=70, help="몇 분 뒤 오픈까지 기다릴지 (기본 70)")
    p.add_argument("--late-grace", type=float, default=10, help="이미 지난 오픈도 몇 분까지 확인할지 (기본 10)")
    p.add_argument("--lead", type=float, default=20, help="오픈 몇 초 전부터 조회할지 (기본 20)")
    p.add_argument("--interval", type=float, default=1.5, help="조회 간격 초 (기본 1.5)")
    p.add_argument("--max-wait", type=float, default=600, help="오픈 후 몇 초까지 기다릴지 (기본 600)")
    args = p.parse_args(argv)

    targets = load_targets(args.targets, datetime.now(KST))
    if args.list:
        notify("✏️ 감시 목록이 바뀌었어요\n\n" + describe_targets(targets, datetime.now(KST)), args)
        return 0
    if args.test:
        notify("✅ Yscape 텔레그램 연결 완료!\n\n" + describe_targets(targets, datetime.now(KST)), args)
        return 0
    if not targets:
        print("targets.toml에 감시 대상이 없어요.")
        return 0
    now = datetime.now(KST)
    return run_now(targets, now, args) if args.now else run_scheduled(targets, now, args)


if __name__ == "__main__":
    sys.exit(main())
