"""텔레그램 명령 처리. 짧은 간격으로 실행되어 쌓인 명령에 답한다.

    /list (또는 "목록")  감시 중인 대상과 오픈 시각
    /help                명령 안내
"""

from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from . import telegram, watch
from .xdungeon import KST

HELP = "명령어\n/list 감시 중인 목록과 오픈 시각\n/help 이 안내"


def api(token: str, method: str, **params) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.load(r)


def reply_for(text: str, targets_path: Path) -> str | None:
    cmd = text.strip().split()[0].split("@")[0].lower() if text.strip() else ""
    if cmd in ("/list", "/목록", "목록", "리스트"):
        now = datetime.now(KST)
        return watch.describe_targets(watch.load_targets(targets_path, now), now)
    if cmd in ("/help", "/start", "도움말"):
        return HELP
    return None


def main() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 가 필요해요.")
        return 0
    targets_path = Path(sys.argv[1] if len(sys.argv) > 1 else "targets.toml")
    updates = api(token, "getUpdates", timeout=0).get("result", [])
    last = None
    for u in updates:
        last = u["update_id"]
        msg = u.get("message") or {}
        if str(msg.get("chat", {}).get("id")) != str(chat_id):
            continue  # 내 채팅이 아닌 메시지는 무시
        answer = reply_for(msg.get("text", ""), targets_path)
        if answer:
            telegram.send(answer, token, chat_id)
    if last is not None:
        api(token, "getUpdates", offset=last + 1, timeout=0)  # 처리한 메시지 확인 처리
    print(f"처리한 메시지 {len(updates)}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
