"""텔레그램 봇으로 메시지 보내기."""

from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request


def send(text: str, token: str | None = None, chat_id: str | None = None) -> bool:
    token = token or os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("[telegram] TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 가 없어 콘솔에만 출력합니다.\n" + text)
        return False
    data = urllib.parse.urlencode(
        {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"}
    ).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    with urllib.request.urlopen(req, timeout=15) as r:
        ok = json.load(r).get("ok", False)
    if not ok:
        print("[telegram] 전송 실패", file=sys.stderr)
    return ok


def print_chat_ids(token: str) -> None:
    """봇에게 아무 메시지나 보낸 뒤 실행하면 chat id를 알려준다."""
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates", timeout=15) as r:
        updates = json.load(r).get("result", [])
    seen = set()
    for u in updates:
        chat = (u.get("message") or u.get("channel_post") or {}).get("chat")
        if chat and chat["id"] not in seen:
            seen.add(chat["id"])
            print(chat["id"], chat.get("first_name") or chat.get("title") or "")
    if not seen:
        print("메시지를 찾지 못했어요. 텔레그램에서 봇에게 아무 말이나 보낸 뒤 다시 실행하세요.")


if __name__ == "__main__":
    tok = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not tok:
        sys.exit("사용법: python -m yscape.telegram <봇 토큰>")
    print_chat_ids(tok)
