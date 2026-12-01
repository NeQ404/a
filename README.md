# 스팀 가격 Discord 알림

저장된 `collected.json`을 Discord 웹후크 메시지로 표시합니다. Python 3.10 이상과 표준 라이브러리만 사용합니다.

## 실행

저장소 루트에 `.env`를 직접 만들고 `DISCORD_WEBHOOK_URL`에 웹후크 주소를 설정하세요. 비밀 주소를 커밋하거나 공유하지 마세요. `.env`가 없을 때만 같은 이름의 환경 변수를 읽습니다.

```powershell
# 미리보기: 실제 전송 없음
python -X utf8 discord_bot.py
# 승인 후 전송
python -X utf8 discord_bot.py --send
# 네트워크 전송 없는 테스트
python -X utf8 -m unittest test_discord_bot -v
```

PowerShell에서는 `./run-discord.ps1`로 미리보기, `./run-discord.ps1 -Send`로 전송할 수 있습니다.

## 메시지와 데이터

- 제목, 항목별 이름·원화 가격·할인율·원문 링크, 출처를 표시합니다.
- 항목 5개 고정 제한은 없습니다. Discord의 필드 수와 글자 수 제한에 맞춰 여러 메시지로 나눕니다.
- 오류나 응답 불확실 시 재전송하지 않고 나머지 메시지도 중단합니다. 전체 명령을 다시 실행하면 앞서 전송된 메시지가 중복될 수 있습니다.
- `license`가 있으면 데이터 가공 사실과 라이선스 이름·링크를 표시합니다. `null`이면 출처만 표시합니다.
- 실제 채널에서 전체 항목이 보이는지 확인해야 화면 검증이 완료됩니다.

포함된 데이터는 **2026-12-01 한국 스팀 상점에서 수집한 5건의 스냅샷**입니다. 최신 가격이나 한국 역대 최저가를 보장하지 않습니다. 프로그램은 수집처에 다시 요청하지 않습니다.

입력 구조는 `title`, `source_name`, `source_url`, `license`, `items`이며, 각 항목은 `title`, `detail`, `url`을 포함합니다. 원화 가격에 라이선스를 임의로 부여하지 않았습니다.

`prompts/02_DISCORD_BOT.md`는 최초 구현 요청입니다. 이후 항목 수 제한 제거와 양식 변경을 반영한 현재 동작은 이 문서를 따릅니다.

기존 웹사이트 파일은 `docs/`에 있습니다. 이 작업에는 예약 실행이나 GitHub Actions를 추가하지 않았습니다.
