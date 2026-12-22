import argparse
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from yscape import watch, xdungeon
from yscape.xdungeon import KST

FIX = Path(__file__).parent / "fixtures"
OPEN_PAGE = (FIX / "hongdae_2026-12-27.html").read_text(encoding="utf-8")
CLOSED_PAGE = (FIX / "hongdae_2026-12-28.html").read_text(encoding="utf-8")


def args(**kw):
    base = dict(dry_run=True, lookahead=70, late_grace=10, lead=0, interval=0, max_wait=5)
    base.update(kw)
    return argparse.Namespace(**base)


class ParseTest(unittest.TestCase):
    def test_open_page(self):
        themes = xdungeon.parse_themes(OPEN_PAGE)
        self.assertEqual(len(themes), 4)
        t = themes[0]
        self.assertEqual(t.name, "사라진 보물 : 대저택의 비밀")
        self.assertTrue(t.is_open)
        self.assertEqual(t.slots[0].time, "10:00")
        self.assertTrue(t.slots[0].available)
        self.assertIn("crypt_data=", t.slots[0].url)
        self.assertNotIn("theme_num=", t.slots[0].url)
        dead = [s for s in t.slots if s.time == "12:40"][0]
        self.assertFalse(dead.available)
        self.assertIsNone(dead.url)

    def test_closed_page(self):
        themes = xdungeon.parse_themes(CLOSED_PAGE)
        self.assertEqual(len(themes), 4)
        self.assertTrue(all(not t.is_open and not t.slots for t in themes))

    def test_find_branch_aliases(self):
        self.assertEqual(xdungeon.find_branch("홍대던전3"), "홍대던전Ⅲ")
        self.assertEqual(xdungeon.find_branch("던전루나"), "던전루나(강남)")
        self.assertEqual(xdungeon.find_branch("서면던전 레드"), "서면던전 레드(부산)")
        with self.assertRaises(ValueError):
            xdungeon.find_branch("없는지점")

    def test_open_window(self):
        # 12/21 13:00에 홍대던전은 12/27이 새로 열린다 (사이트에서 확인한 동작)
        self.assertEqual(xdungeon.newly_opened_date(date(2026, 12, 21)), date(2026, 12, 27))


class MessageTest(unittest.TestCase):
    def target(self, **kw):
        base = dict(branch="홍대던전", theme="사라진 보물", dates={date(2026, 12, 27)}, weekdays=set(), times=[])
        base.update(kw)
        return watch.Target(**base)

    def test_available_times(self):
        themes = xdungeon.parse_themes(OPEN_PAGE)
        msg = watch.build_message(self.target(times=["11:20", "12:40"]), date(2026, 12, 27), themes, True)
        self.assertIn("11:20 예약하기", msg)
        self.assertNotIn("12:40 예약하기", msg)

    def test_all_full(self):
        themes = xdungeon.parse_themes(OPEN_PAGE)
        msg = watch.build_message(self.target(times=["12:40"]), date(2026, 12, 27), themes, True)
        self.assertIn("마감", msg)
        self.assertIsNone(watch.build_message(self.target(times=["12:40"]), date(2026, 12, 27), themes, False))

    def test_not_open_yet(self):
        themes = xdungeon.parse_themes(CLOSED_PAGE)
        self.assertIsNone(watch.build_message(self.target(), date(2026, 12, 28), themes, True))

    def test_unknown_theme(self):
        themes = xdungeon.parse_themes(OPEN_PAGE)
        msg = watch.build_message(self.target(theme="없는테마"), date(2026, 12, 27), themes, True)
        self.assertIn("찾지 못했어요", msg)


class ScheduleTest(unittest.TestCase):
    def test_waits_then_notifies_when_open(self):
        t = watch.Target("홍대던전", "사라진 보물", set(), {6}, [])  # 일요일 (12/27)
        pages = [CLOSED_PAGE, CLOSED_PAGE, OPEN_PAGE]
        now = datetime(2026, 12, 21, 12, 59, 59, tzinfo=KST)
        sent = []
        with mock.patch.object(xdungeon, "fetch_html", side_effect=lambda url, **_: pages.pop(0)), \
             mock.patch.object(watch, "notify", side_effect=lambda text, a: sent.append(text)), \
             mock.patch.object(watch, "datetime") as dt, mock.patch.object(watch._time, "sleep"):
            dt.now.return_value = now
            watch.run_scheduled([t], now, args())
        self.assertEqual(len(sent), 1)  # 1초 전 시작이라 준비 알림은 건너뜀
        self.assertIn("예약 가능", sent[0])
        self.assertEqual(pages, [])

    def test_reminders_before_open(self):
        t = watch.Target("홍대던전", "사라진 보물", set(), {6}, ["11:20"])
        clock = [datetime(2026, 12, 21, 12, 17, tzinfo=KST)]
        sent = []

        def fake_sleep(sec):
            clock[0] += timedelta(seconds=sec)

        with mock.patch.object(xdungeon, "fetch_html", return_value=OPEN_PAGE), \
             mock.patch.object(watch, "notify", side_effect=lambda text, a: sent.append((clock[0], text))), \
             mock.patch.object(watch, "datetime") as dt, mock.patch.object(watch._time, "sleep", side_effect=fake_sleep):
            dt.now.side_effect = lambda tz=None: clock[0]
            watch.run_scheduled([t], clock[0], args(lead=20, interval=1.5))
        self.assertEqual([c.strftime("%H:%M:%S") for c, _ in sent], ["12:55:00", "12:59:00", "12:59:40"])
        self.assertIn("5분 전", sent[0][1])
        self.assertIn("1분 전", sent[1][1])
        self.assertIn("11:20 예약하기", sent[2][1])

    def test_done_set_prevents_double_alert(self):
        t = watch.Target("홍대던전", "사라진 보물", set(), {6}, [])
        now = datetime(2026, 12, 21, 13, 0, 30, tzinfo=KST)
        sent, done = [], set()
        with mock.patch.object(xdungeon, "fetch_html", return_value=OPEN_PAGE), \
             mock.patch.object(watch, "notify", side_effect=lambda text, a: sent.append(text)), \
             mock.patch.object(watch, "datetime") as dt, mock.patch.object(watch._time, "sleep"):
            dt.now.return_value = now
            watch.run_scheduled([t], now, args(), done)
            watch.run_scheduled([t], now + timedelta(minutes=1), args(), done)
        self.assertEqual(len(sent), 1)

    def test_skips_other_branches_and_days(self):
        t = watch.Target("홍대던전", "사라진 보물", set(), {5}, [])  # 토요일 아님
        now = datetime(2026, 12, 21, 12, 30, tzinfo=KST)
        with mock.patch.object(xdungeon, "fetch_html") as fh:
            watch.run_scheduled([t], now, args())
            fh.assert_not_called()
        t2 = watch.Target("강남던전", "x", set(), {6}, [])  # 16:00 오픈, 70분 밖
        with mock.patch.object(xdungeon, "fetch_html") as fh:
            watch.run_scheduled([t2], now, args())
            fh.assert_not_called()

    def test_load_targets(self):
        p = FIX / "targets_sample.toml"
        p.write_text('[[target]]\nbranch="홍대던전3"\ntheme="경성"\nweekdays=["토요일","sun"]\ntimes=["9:00"]\n'
                     '[[target]]\nbranch="홍대던전"\ntheme="a"\ndates=["2026-12-28"]\nenabled=false\n', encoding="utf-8")
        try:
            ts = watch.load_targets(p)
        finally:
            p.unlink()
        self.assertEqual(len(ts), 1)
        self.assertEqual(ts[0].branch, "홍대던전Ⅲ")
        self.assertEqual(ts[0].weekdays, {5, 6})
        self.assertEqual(ts[0].times, ["09:00"])


if __name__ == "__main__":
    unittest.main()


class DescribeTest(unittest.TestCase):
    def test_describe(self):
        now = datetime(2026, 12, 21, 17, 30, tzinfo=KST)
        ts = [watch.Target("강남던전", "강남목욕탕", {date(2026, 12, 31), date(2026, 12, 22)}, set(), ["18:40"]),
              watch.Target("홍대던전", "날씨의 신", set(), {5}, [])]
        text = watch.describe_targets(ts, now)
        self.assertIn("12/31(목) → 12/25(금) 16:00 오픈", text)
        self.assertIn("12/22(화) → 이미 열림", text)
        self.assertIn("다음: 1/2(토) (12/27(일) 13:00 오픈)", text)
        # 홍대 오픈(13:00) 전이면 12/27은 아직 안 열림
        early = datetime(2026, 12, 21, 12, 0, tzinfo=KST)
        self.assertEqual(watch.first_unopened_date("홍대던전", early), date(2026, 12, 27))

    def test_bot_commands(self):
        from yscape import bot
        p = FIX / "targets_cmd.toml"
        p.write_text('[[target]]\nbranch="강남던전"\ntheme="강남목욕탕"\ndates=["2026-12-31"]\n', encoding="utf-8")
        try:
            self.assertIn("감시 중인 대상 1개", bot.reply_for("/list@yscape_bot", p))
            self.assertIn("감시 중인 대상 1개", bot.reply_for("목록", p))
            self.assertIn("/list", bot.reply_for("/help", p))
            self.assertIsNone(bot.reply_for("안녕", p))
        finally:
            p.unlink()


class PruneTest(unittest.TestCase):
    def test_prune_past_openings(self):
        ts = [watch.Target("강남던전", "강남목욕탕", {date(2026, 12, 31)}, set(), ["18:40"]),
              watch.Target("강남던전", "강남목욕탕", {date(2026, 12, 28)}, set(), []),
              watch.Target("던전스텔라", "x", {date(2026, 12, 27)}, set(), []),
              watch.Target("홍대던전", "y", {date(2026, 12, 26)}, {5}, [])]
        ts[2].branch = "던전스텔라(강남)"
        now = datetime(2026, 12, 22, 16, 10, tzinfo=KST)  # 12/28 오픈(16:00) 10분 뒤
        kept = watch.prune(ts, now)
        self.assertEqual([(t.theme, sorted(t.dates)) for t in kept],
                         [("강남목욕탕", [date(2026, 12, 31)]), ("강남목욕탕", [date(2026, 12, 28)]), ("y", [])])
        later = datetime(2026, 12, 22, 16, 20, tzinfo=KST)
        self.assertEqual(len(watch.prune(ts, later)), 2)  # 12/28 대상도 빠지고, 요일 대상은 남음
