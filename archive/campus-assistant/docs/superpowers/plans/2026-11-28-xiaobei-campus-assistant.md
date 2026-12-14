# Archived：小北校园生活助理 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the approved “小北” ESP32-S3 voice assistant, cloud gateway, campus knowledge base and deployment assets.

**Architecture:** A FastAPI service on the existing Ubuntu server terminates device WebSocket audio, orchestrates DeepSeek ASR/chat/TTS, retrieves a local fictional campus knowledge base and streams 24 kHz PCM back. ESP-IDF firmware streams button-held microphone PCM to the service and plays returned PCM through I2S.

**Tech Stack:** Python 3.11+, FastAPI, Uvicorn, httpx, Pydantic, pytest, SQLite; ESP-IDF 5.x, C, esp_websocket_client, esp_http_client, I2S standard driver.

**Spec:** `docs/superpowers/specs/2026-11-28-xiaobei-campus-assistant-design.md`

## Global Constraints

- Never store provider API keys in firmware, Git, logs or test fixtures.
- Keep conversation context in memory only and clear after 30 minutes idle.
- Use DeepSeek ASR/chat/TTS for one dedicated API key.
- Use 16 kHz mono s16le input and 24 kHz mono s16le output.
- Do not modify QQ Agent, SnowLuma or ports 3210/5099/6081.
- Campus data is fictional and must not include real institution names, phone numbers or addresses.
- Every new runtime behavior must have a failing test before implementation.

---

### Task 1: Backend foundation, settings, authentication and rate limits

**Files:**
- Create: `server/pyproject.toml`
- Create: `server/app/config.py`
- Create: `server/app/security.py`
- Create: `server/tests/test_security.py`

**Interfaces:**
- Consumes: environment variables `XIAOBEI_DEVICE_TOKEN`, `DEEPSEEK_API_KEY`.
- Produces: `Settings.from_env() -> Settings`; `verify_device_token(expected, supplied) -> bool`; `RateLimiter.allow(key, now) -> bool`.

- [ ] Write failing tests for valid/invalid Bearer tokens, 5/minute limits and daily limits.
- [ ] Run `uv run pytest tests/test_security.py -v` and verify failures.
- [ ] Implement hashed constant-time token comparison and in-memory sliding-window limits.
- [ ] Run the test file and verify all tests pass.

### Task 2: Knowledge base and retrieval

**Files:**
- Create: `server/app/knowledge.py`
- Create: `server/data/knowledge.json`
- Create: `server/tests/test_knowledge.py`

**Interfaces:**
- Consumes: JSON entries with `id`, `category`, `title`, `questions`, `answer`, `effective_from`, `effective_to`, `updated_at`, `source_note`.
- Produces: `KnowledgeBase.from_file(path)`; `search(query, top_k=3) -> list[KnowledgeHit]`.

- [ ] Write failing tests for library, canteen, synonym, out-of-corpus and 90% fixed-query success.
- [ ] Run `uv run pytest tests/test_knowledge.py -v` and verify failures.
- [ ] Add 60 fictional campus entries and deterministic keyword plus character-bigram scoring.
- [ ] Run all knowledge tests and verify pass.

### Task 3: DeepSeek and weather integrations

**Files:**
- Create: `server/app/deepseek.py`
- Create: `server/app/weather.py`
- Create: `server/app/conversation.py`
- Create: `server/tests/test_conversation.py`

**Interfaces:**
- Consumes: ASR WAV bytes, user text, session history and knowledge hits.
- Produces: `DeepSeekClient.transcribe(wav) -> str`; `.reply(...) -> str`; `.synthesize(text) -> AsyncIterator[bytes]`; `WeatherClient.current() -> str`; `ConversationService.answer(text, history) -> ConversationAnswer`.

- [ ] Write failing tests proving weather/time injection, knowledge-grounding prompt, 6-turn memory and no history persistence.
- [ ] Run tests and verify failures.
- [ ] Implement typed HTTP clients with timeouts and one retry for non-4xx transient failures.
- [ ] Run tests and verify pass.

### Task 4: Device WebSocket protocol and FastAPI app

**Files:**
- Create: `server/app/protocol.py`
- Create: `server/app/session.py`
- Create: `server/app/main.py`
- Create: `server/tests/test_protocol.py`
- Create: `server/tests/test_websocket.py`

**Interfaces:**
- Consumes: authenticated WebSocket, text events and s16le audio frames.
- Produces: ordered `ready/state/asr_final/response_text/audio_start/<binary>/audio_end/error` events; `/healthz`, `/readyz`, `/v1/device/session`.

- [ ] Write failing protocol tests for hello, start/end ordering, 0.5–15 second bounds, bad token, unknown event and audio stream order.
- [ ] Run tests and verify failures.
- [ ] Implement the state machine and WebSocket endpoint using dependency-injected services.
- [ ] Run tests and verify pass.

### Task 5: ESP32-S3 board, audio and button foundation

**Files:**
- Create: `firmware/CMakeLists.txt`
- Create: `firmware/sdkconfig.defaults`
- Create: `firmware/main/CMakeLists.txt`
- Create: `firmware/main/app_main.c`
- Create: `firmware/main/board.h`
- Create: `firmware/main/board.c`
- Create: `firmware/main/audio.h`
- Create: `firmware/main/audio.c`

**Interfaces:**
- Consumes: GPIO pins from the PRD and USB serial configuration.
- Produces: `board_init()`; `audio_rx_start(callback)`; `audio_tx_write(pcm, len)`; LED state API; debounced button events.

- [ ] Add host-side configuration tests that parse the pin map and reject forbidden pins.
- [ ] Run tests and verify failure for missing configuration.
- [ ] Implement board and I2S drivers with 1 second bounded recording queue.
- [ ] Run configuration tests and an ESP-IDF configure/build if the toolchain is available.

### Task 6: Firmware Wi-Fi, WebSocket and voice state machine

**Files:**
- Create: `firmware/main/provisioning.c/.h`
- Create: `firmware/main/wifi_manager.c/.h`
- Create: `firmware/main/ws_client.c/.h`
- Create: `firmware/main/voice_session.c/.h`
- Modify: `firmware/main/app_main.c`

**Interfaces:**
- Consumes: NVS settings `wifi_ssid`, `wifi_password`, `server_url`, `device_id`, `device_token`.
- Produces: reconnect/backoff, button-held streaming, reply playback, cancel on new press and explicit LED states.

- [ ] Add host tests for the state transition table and JSON event validation.
- [ ] Run tests and verify failures.
- [ ] Implement the state machine and ESP-IDF clients.
- [ ] Build firmware if ESP-IDF is available; otherwise run source-level checks and report the missing toolchain precisely.

### Task 7: Deployment, documentation and end-to-end verification

**Files:**
- Create: `.gitignore`
- Create: `README.md`
- Create: `deploy/Caddyfile`
- Create: `deploy/xiaobei.service`
- Create: `deploy/xiaobei.env.example`
- Create: `deploy/install.sh`
- Create: `server/scripts/smoke_ws.py`

- [ ] Run backend tests and verify zero failures.
- [ ] Run simulated WebSocket flow and verify event ordering and synthetic PCM output.
- [ ] Scan repository for secrets and forbidden real campus data.
- [ ] Verify README contains hardware, architecture, objectives, structure, completed work, prohibitions, parameters and version history with failed approaches.
- [ ] Attempt ESP-IDF build and record the exact result.
