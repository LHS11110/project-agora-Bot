# Agora Canvas Bot

[FreLog](https://frelog.p-e.kr) 캔버스에 봇 참여자를 만들고, 봇으로 접속해 객체를 편집하고 채팅하며 통화 채널에 오디오를 송출하는 Python 패키지입니다. 로그인, 객체 편집, 실시간 동기화는 [agora-canvas SDK](https://github.com/LHS11110/project-agora-BE/tree/main/sdk/python)가 맡고, 이 패키지는 그 위에 봇 기능을 더합니다.

## 설치

Python 3.10 이상과 `agora-canvas` 0.2 이상이 필요합니다. 두 패키지 모두 PyPI에 올리지 않았으므로 SDK를 먼저 설치합니다.

```bash
git clone https://github.com/LHS11110/project-agora-BE.git
git clone https://github.com/LHS11110/project-agora-Bot.git
python -m pip install ./project-agora-BE/sdk/python ./project-agora-Bot
```

## 환경 변수

예제는 다음 값을 환경 변수에서 읽습니다. [`.env.example`](.env.example)을 `.env`로 복사해 채운 뒤 `set -a; . ./.env; set +a`로 불러오세요. `.env`와 토큰 파일은 Git에서 제외됩니다.

| 이름 | 용도 |
| --- | --- |
| `AGORA_USER_TOKEN` | 봇을 만들고 관리할 캔버스 관리자의 토큰 |
| `AGORA_BOT_TOKEN` | 봇으로 접속할 때 쓰는 토큰 |
| `AGORA_CANVAS_PASSWORD` | 비밀번호가 있는 캔버스의 비밀번호 |
| `AGORA_URL` | 서버 주소. 기본값 `https://frelog.p-e.kr` |

## 봇 만들기와 접속

캔버스 소유자·관리자 그룹 사용자만 봇을 생성할 수 있습니다. 봇 자체는 다른 봇을 생성할 수 없습니다.

```python
import os
from agora_bot import BotClient

with BotClient(token=os.environ["AGORA_USER_TOKEN"]) as owner:
    with owner.canvas(2053) as canvas:
        created = canvas.create_bot("문서 정리")
        # 전용 계정을 만든 뒤 기존 participant_add API로 초대합니다.
        # 생성 토큰은 이 응답에서만 공개되므로 비밀 저장소에 보관하세요.
        bot_token = created["token"]
        bot_id = created["bot"]["user_id"]

with BotClient.from_bot(bot_token) as bot:
    with bot.canvas(2053) as canvas:
        note = canvas.create({"kind":"note", "text":"자동 작성", "x":.4, "y":.3,
                              "width":.15, "height":.12, "permission":"default"})
        canvas.set_text(note, "변경된 내용")
        print(canvas.items[note])
```

봇은 생성된 캔버스에만 접근할 수 있고, 초대된 초기 그룹의 읽기·쓰기·실행 권한을 따릅니다. 비밀번호가 있는 캔버스에는 봇도 비밀번호가 필요합니다. 서버에는 256비트 비밀값의 SHA-256 해시만 저장하며 일반 계정 로그인은 금지됩니다. 메일은 실제 메일이 아닌 내부 서비스 계정 식별자입니다. 토큰을 객체·채팅·Git에 저장하지 마세요.

```python
owner.bots(2053)                       # 토큰 없는 봇 목록
rotated = owner.rotate_bot(2053, bot_id) # 새 토큰을 한 번 반환, 기존 토큰 폐기
with owner.canvas(2053) as canvas:
    canvas.revoke_bot(bot_id)           # 참여자 제거로 연결 종료 + 자격 증명 폐기
```

직접 `owner.revoke_bot(...)` HTTP 호출만 하면 새 HTTP 인증은 즉시 거부되며 이미 열린 WSS는 최대 60초의 접속 임대가 끝날 때 종료됩니다. 즉시 참여자 제거까지 하려면 `BotSession.revoke_bot()`을 쓰세요. 봇 접속 임대는 SDK가 자동 갱신합니다. 생성자 탈퇴·정지는 새 봇 인증도 차단합니다.

`create_bot(name, token_file="~/.agora/bot.json")`은 토큰을 본인만 읽을 수 있는 새 파일(0600)에 저장하고, `BotClient.from_bot_file(path)`이 그 파일로 접속합니다. 이미 있는 파일은 덮어쓰지 않습니다. 명령줄에서는 [`examples/create_bot.py`](examples/create_bot.py)를 쓸 수 있습니다.

## 채팅에 답하기

명령 처리와 자동 응답은 직접 구현합니다. 채팅 메서드는 SDK에 있으며 봇도 똑같이 사용합니다.

```python
import os
from agora_bot import BotClient

with BotClient.from_bot(os.environ["AGORA_BOT_TOKEN"]) as bot:
    with bot.canvas(2053) as canvas:
        while True:
            event = canvas.next_event(timeout=5)
            if event and event["type"] == "chat" and event.get("text") == "!ping":
                canvas.send_chat("pong", event.get("object_id") or "general")
```

## 통화 채널에 오디오 송출

| 호출 | 동작 |
| --- | --- |
| `call = canvas.join_voice(channel)` | WebRTC 연결 완료까지 대기. 기존 통화가 있으면 퇴장 후 입장 |
| `call.play("tone.mp3")` | 로컬 MP3, WAV 등 Chromium이 디코딩 가능한 파일 송출 시작 |
| `call.stop()`, `call.mute(True)`, `call.mute(False)` | 재생 중지, 음소거, 음소거 해제 |
| `canvas.leave_voice()` | 통화 종료. 캔버스와 채팅 연결은 유지 |

채널은 `canvas.channels`에서 `channelType`이 `voice`인 객체의 ID이며, 기본 채널은 `general`입니다.

통화 송출에는 추가 패키지와 Chromium이 필요합니다. 이 저장소에서 실행합니다.

```sh
python -m pip install '.[voice]'
python -m playwright install chromium
```

설치된 Chrome을 사용할 때는 `join_voice(channel, executable_path="/usr/bin/google-chrome")`도 가능합니다. 각 통화는 별도의 헤드리스 브라우저에서 서버가 제공한 TURN/TLS 중계만 사용합니다. 마이크와 상대방 음성 녹음은 사용하지 않습니다.

`play`는 비동기 재생을 시작하므로 재생 중에는 통화와 세션을 열어 두세요. 새 파일은 이전 파일을 대체합니다. `voice_status`의 `state`가 `ended`이면 재생 완료, `audio_error`이면 파일 오류, `closed`이면 통화 종료입니다. 연결 단절이나 권한 회수 후에는 자동 송출하지 않습니다. 재접속 후 필요할 때 다시 입장하세요. 채팅으로 전달받은 파일 경로를 그대로 재생하지 말고 허용된 파일만 선택하세요.

## 구조

- `agora_bot.BotClient`는 `agora_canvas.AgoraClient`에 봇 로그인과 봇 관리를 더한 클라이언트이고, `canvas()`로 `BotSession`을 엽니다.
- `agora_bot.BotSession`은 `agora_canvas.CanvasSession`에 봇 생성·폐기와 통화를 더한 세션입니다. 연결이 끊기거나 권한이 회수되면 통화도 끝납니다.
- 서버 쪽 봇 API는 [project-agora-BE](https://github.com/LHS11110/project-agora-BE)의 `API_SPEC.md`에 있습니다.

## 테스트

```bash
python -m unittest discover -s tests
# Chrome으로 실제 음성 송출까지 확인 ([voice] 설치 필요)
AGORA_TEST_CHROME=/usr/bin/google-chrome python -m unittest discover -s tests
```

## 라이선스

[MIT 라이선스](LICENSE)로 배포합니다. 함께 설치되는 외부 라이브러리는 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)에 정리했습니다.
