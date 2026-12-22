# 오라클 클라우드 무료 서버에 올리기

GitHub 예약 실행은 제시간에 시작되지 않는 경우가 많아서, 항상 켜져 있는 오라클 클라우드 무료 서버에서 돌려요.
한 번만 설정하면 되고 30분 정도 걸려요. 서버에 들어오는 포트는 열 필요가 없어요.

## 1. 오라클 클라우드 가입

1. https://www.oracle.com/kr/cloud/free/ 에서 **무료로 시작하기**
2. 홈 리전은 **South Korea Central (Seoul)** 또는 **South Korea North (Chuncheon)**. 나중에 바꿀 수 없어요.
3. 카드 인증이 있지만 Always Free 자원만 쓰면 요금이 나가지 않아요.

## 2. 서버(인스턴스) 만들기

1. 콘솔 메뉴 → **컴퓨트 → 인스턴스 → 인스턴스 생성**
2. 이미지: **Canonical Ubuntu 24.04**
3. 셰이프: **VM.Standard.E2.1.Micro** ("Always Free 적격" 표시가 있는 것)
   - Ampere(ARM) A1도 무료지만 서울은 자리가 없다고 나올 때가 많아요. E2.1.Micro로 충분해요.
4. SSH 키: **프라이빗 키 저장**을 눌러 `.key` 파일을 받아 두세요. (잃어버리면 접속할 수 없어요)
5. **생성** → 1~2분 뒤 상태가 "실행 중"이 되면 **공용 IP 주소**를 복사해요.

## 3. 서버 접속 (윈도우 PowerShell)

```powershell
ssh -i "C:\Users\내이름\Downloads\ssh-key-2026-12-22.key" ubuntu@공용IP
```

처음 접속할 때 `yes` 를 입력해요. 키 권한 오류가 나면 키 파일을 `C:\Users\내이름\.ssh\` 로 옮긴 뒤 다시 시도해요.

## 4. 설치 (서버에서 한 줄)

```bash
curl -fsSL https://raw.githubusercontent.com/hwarum2/Yscape/claude/project-thread-enge79/deploy/setup.sh -o setup.sh && bash setup.sh
```

봇 토큰과 chat id를 물어보면 GitHub 비밀값에 넣었던 것과 같은 값을 붙여넣어요.
값은 서버의 `/etc/yscape.env` 에만 저장되고 저장소에는 올라가지 않아요.
끝나면 텔레그램에 **"🟢 Yscape 서버가 시작됐어요"** 가 와요. `/list` 를 보내면 바로 답해요.

## 이후 관리

- 감시 목록은 지금처럼 GitHub에서 `targets.toml` 을 고치면 돼요. 서버가 10분마다 가져가요.
- 코드가 바뀌어도 서버가 10분 안에 가져가서 스스로 재시작해요. (2026-12-22 이전에 설치했다면 `sudo systemctl restart yscape` 를 한 번만 실행해 주세요.)
- 오픈 시각이 지난 날짜는 /list 와 감시 대상에서 자동으로 빠져요. 요일로 적은 대상은 계속 남아요.
- 상태 보기: `sudo systemctl status yscape`
- 로그 보기: `journalctl -u yscape -f`
- 재시작: `sudo systemctl restart yscape`
- 서버가 재부팅돼도 자동으로 다시 켜져요.
