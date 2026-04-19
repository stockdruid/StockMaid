# Maid — Desktop AI Companion

Live2D/VRM 데스크탑 어시스턴트. Electron 프론트 + FastAPI(Python) 백엔드.
Gemini/Claude/Ollama LLM, GPT-SoVITS TTS, Whisper STT, 화면/웹캠/활동/미디어 감시, 뽀모도로 타이머 포함.

스파이 패밀리의 "아냐" 페르소나로 기본 세팅되어 있음. 페르소나 YAML만 갈아끼우면 다른 캐릭터로 돌릴 수 있음.

## 구성

```
backend/       FastAPI + WebSocket + STT/LLM/TTS 파이프라인
  llm/         Gemini / Claude / Ollama 클라이언트
  stt/         faster-whisper + VAD
  tts/         GPT-SoVITS HTTP client
  watchers/    activity / media / screen / camera
  persona/     캐릭터 YAML (default=아냐)
  tools/       music, timer, OS tools
frontend/      Electron (main + renderer)
  renderer/    Live2D/VRM 렌더러, 채팅, 오버레이
  assets/      (Live2D/VRM 모델/아이콘은 upload 제외)
config/        config.example.yaml — 본인 것 복사해서 config.yaml 로
backend.spec   PyInstaller (onedir) 백엔드 패키징
```

## 포함되지 않은 것 (라이센스/개인정보)

- `frontend/assets/live2d/` Live2D 모델 (별도 라이센스)
- `frontend/assets/vrm/` VRM 모델 (별도 라이센스)
- `frontend/assets/icon.ico` 앱 아이콘
- `config/config.yaml` — `config.example.yaml` 참고해서 직접 작성
- `.env` — `.env.example` 참고
- TTS 참조 음원 (`prompt_text`, `ref_audio_path`)

모델과 아이콘은 본인이 구한 걸로 대체해야 함.

## 설치

### 요구사항
- Windows 10/11 (`cv2.CAP_DSHOW`, `winsdk` 사용)
- Python 3.12 + CUDA (Whisper GPU 추론)
- Node.js 18+
- GPT-SoVITS 서버 (TTS 쓰려면, `http://127.0.0.1:9880`)
- Ollama (로컬 LLM 쓰려면) — Gemini/Claude API만 써도 됨

### 백엔드

```bash
cd Maid
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env          # API 키 채우기
cp config/config.example.yaml config/config.yaml
```

### 프론트엔드

```bash
cd frontend
npm install
```

### 본인 에셋 넣기
- `frontend/assets/icon.ico` 아이콘
- `frontend/assets/live2d/<YOUR_MODEL>/...` Live2D (또는 `assets/vrm/...`)
- `config/config.yaml` 에서 `live2d.model_path`, `tts.ref_audio_path`, `tools.music.folder` 경로 수정

## 실행

### 개발 모드

```bash
# 터미널 1 — 백엔드
.venv\Scripts\activate
python -m backend.main

# 터미널 2 — 프론트
cd frontend
npm start
```

### 패키징 (Windows)

```bash
build_backend.bat                       # PyInstaller onedir → dist/maid_backend/
cd frontend && npx electron-builder     # → dist-app/win-unpacked/Maid.exe
```

## 기능

- 대화 — 음성/텍스트 입력, 음성/텍스트 응답
- 화면 감시 — N초마다 스크린샷 → Gemini Vision 반응
- 웹캠 감시 — 활동(예: "공부") 지정 시 딴짓하면 잔소리
- 미디어 감시 — 재생 중인 곡/앱 변경 감지
- 활동 감시 — 포그라운드 창 전환 감지
- 뽀모도로 — 설정 창에서 시작, 채팅창 위 오버레이에 남은 시간 표시
- 툴 콜 — 음악 재생, 타이머 설정

## 라이센스

MIT (코드만). Live2D/VRM 모델·음원·아이콘은 각 원저작자 라이센스.
