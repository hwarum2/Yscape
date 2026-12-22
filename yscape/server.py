"""항상 켜져 있는 서버(오라클 클라우드 등)에서 돌리는 상주 프로그램.

- 1분마다 곧 열리는 감시 대상을 확인해서 5분 전/1분 전 준비 알림과 오픈 알림을 보낸다.
- 텔레그램 명령(/list, /help)에 바로 답한다.
- 10분마다 git pull 로 targets.toml 변경을 가져온다.

    python -m yscape.server
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from datetime import date, datetime
from pathlib import Path

from . import bot, telegram, watch
from .xdungeon import KST

ROOT = Path(__file__).resolve().parent.parent


def bot_loop(token: str, chat_id: str, targets_path: Path) -> None:
    """텔레그램 롱폴링: 명령이 오면 바로 답한다."""
    offset = None
    while True:
        try:
            params = {"timeout": 50}
            if offset is not None:
                params["offset"] = offset
            for u in bot.api(token, "getUpdates", **params).get("result", []):
                offset = u["update_id"] + 1
                msg = u.get("message") or {}
                if str(msg.get("chat", {}).get("id")) != str(chat_id):
                    continue
                answer = bot.reply_for(msg.get("text", ""), targets_path)
                if answer:
                    telegram.send(answer, token, chat_id)
        except Exception:
            traceback.print_exc()
            time.sleep(10)


def _git(*a: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True)


def git_pull() -> bool:
    """최신 코드/목록을 가져온다. 파이썬 코드가 바뀌었으면 True."""
    if not (ROOT / ".git").exists():
        return False
    before = _git("rev-parse", "HEAD").stdout.strip()
    r = _git("pull", "-q", "--ff-only")
    if r.returncode != 0:
        print("[git pull 실패]", r.stderr.strip(), flush=True)
        return False
    after = _git("rev-parse", "HEAD").stdout.strip()
    if before == after:
        return False
    changed = _git("diff", "--name-only", before, after).stdout.split()
    return any(f.startswith("yscape/") and f.endswith(".py") for f in changed)


def restart(done: set) -> None:
    """새 코드로 자기 자신을 다시 실행한다 (systemd 입장에서는 같은 프로세스)."""
    print("[코드 변경] 새 버전으로 재시작합니다.", flush=True)
    os.environ["YSCAPE_DONE"] = json.dumps([[b, d.isoformat()] for b, d in done])
    os.execv(sys.executable, [sys.executable, "-u", "-m", "yscape.server", *sys.argv[1:]])


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--targets", default=str(ROOT / "targets.toml"), type=Path)
    a = p.parse_args()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        sys.exit("TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID 환경변수가 필요해요.")

    threading.Thread(target=bot_loop, args=(token, chat_id, a.targets), daemon=True).start()
    args = argparse.Namespace(dry_run=False, lookahead=7, late_grace=10, lead=20, interval=1.5, max_wait=600)
    done: set = set()
    last_pull = 0.0
    restarted = os.environ.pop("YSCAPE_DONE", None)
    if restarted is not None:  # 자동 업데이트 재시작: 처리한 오픈 기록을 이어받고 시작 메시지는 생략
        done.update((b, date.fromisoformat(d)) for b, d in json.loads(restarted))
    else:
        try:
            telegram.send("🟢 Yscape 서버가 시작됐어요. /list 로 감시 목록을 볼 수 있어요.", token, chat_id)
        except Exception:
            traceback.print_exc()
    while True:
        try:
            if time.time() - last_pull > 600:
                last_pull = time.time()
                if git_pull():
                    restart(done)
            now = datetime.now(KST)
            targets = watch.load_targets(a.targets, now)
            watch.run_scheduled(targets, now, args, done)
        except SystemExit as e:  # targets.toml 설정 오류
            print(e, flush=True)
        except Exception:
            traceback.print_exc()
        time.sleep(60)


if __name__ == "__main__":
    sys.exit(main())
