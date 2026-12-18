# 외부 라이브러리

이 저장소와 배포 파일에는 외부 코드를 포함하지 않습니다. 아래 패키지는 `pip`가 따로 설치하며 각자의 라이선스를 따릅니다.

| 패키지 | 쓰는 곳 | 라이선스 |
| --- | --- | --- |
| [agora-canvas](https://github.com/LHS11110/project-agora-BE/tree/main/sdk/python) | 로그인, 객체, 실시간 동기화 | MIT |
| [httpx](https://github.com/encode/httpx) | agora-canvas의 HTTPS 요청 | BSD-3-Clause |
| [websockets](https://github.com/python-websockets/websockets) | agora-canvas의 WSS 연결 | BSD-3-Clause |
| [playwright](https://github.com/microsoft/playwright-python) | 선택 설치(`[voice]`), 통화 송출 | Apache-2.0 |

`playwright install chromium`이 내려받는 Chromium도 포함하지 않으며 Chromium의 라이선스를 따릅니다.
