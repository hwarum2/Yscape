#!/usr/bin/env bash
# 오라클 클라우드 Ubuntu 서버에서 한 번 실행:  bash setup.sh
set -euo pipefail
REPO=https://github.com/hwarum2/Yscape.git
BRANCH=claude/project-thread-enge79

sudo apt-get update -y
sudo apt-get install -y git python3 tzdata

if [ ! -d "$HOME/Yscape" ]; then
  git clone -b "$BRANCH" "$REPO" "$HOME/Yscape"
fi
cd "$HOME/Yscape" && git pull -q --ff-only

if [ ! -f /etc/yscape.env ]; then
  read -rp "텔레그램 봇 토큰: " TOKEN
  read -rp "텔레그램 chat id: " CHAT
  printf 'TELEGRAM_BOT_TOKEN=%s\nTELEGRAM_CHAT_ID=%s\n' "$TOKEN" "$CHAT" | sudo tee /etc/yscape.env >/dev/null
  sudo chmod 600 /etc/yscape.env
fi

sed "s#/home/ubuntu#$HOME#; s#User=ubuntu#User=$USER#" deploy/yscape.service | sudo tee /etc/systemd/system/yscape.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now yscape
sleep 3
sudo systemctl --no-pager status yscape | head -5
echo "완료! 텔레그램에 '서버가 시작됐어요' 메시지가 왔는지 확인하세요."
