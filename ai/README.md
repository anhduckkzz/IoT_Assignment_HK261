# AI on the gateway (T09) and LLM assistant (N01)

Runs on the gateway PC next to the local MQTT broker. Reads the board's telemetry from the broker, detects events, controls the devices over RPC and answers chat/voice requests. No database: recent data is kept in RAM, CoreIOT keeps the long-term history.

| File | Role |
|---|---|
| `HEAR/api_server.py` | HTTP API on port 3002 for the web dashboard, voice and tests |
| `HEAR/assistant.py` | LLM assistant (N01): **one model, three tools**, no agent framework |
| `HEAR/tts.py` | Text-to-speech of replies (N02) |
| `HEAR/services/event_detector.py` | Gateway AI (T09): threshold rules + trained model |
| `HEAR/services/ml_features.py`, `ml_model.py`, `models/anomaly_iforest.joblib` | Trained anomaly model (Isolation Forest + robust z-score), see [ml/README.md](ml/README.md) |
| `HEAR/services/ai_result_publisher.py` | Publishes the AI result on `hear/ai/result` (forwarded to CoreIOT as `ai_*`) and to the event log |
| `HEAR/core/mqtt_manager.py` | MQTT client: telemetry, client attributes, RPC |
| `HEAR/domain/devices/` | The 2 actuators and their RPC: `setStateFAN`, `setStateRGB` |
| `HEAR/telemetry/history.py` | 24 h telemetry history in RAM |
| `HEAR/dashboard_api.py` | Data for the web dashboard: telemetry, live stream, event log, chat history |
| `HEAR/tests/test_hear.py` | Tests (no broker, no network) |
| `ml/` | Mock data, training/evaluation, CoreIOT export, replay for demos |

## LLM assistant (N01)

The old multi-agent stack (orchestrator, router, LangGraph, LiteLLM, memory, web search) was removed. `assistant.py` sends the message to **one free OpenRouter model** with three tools and runs at most 3 tool rounds:

| Tool | Does |
|---|---|
| `set_device(devices, on)` | turn `fan` / `rgb` on or off (one or several) |
| `get_status()` | temperature, humidity, light, device states, gateway AI result, on-board TinyML result |
| `get_history(minutes)` | min / max / average of the sensors over the last minutes |

- Model: `nvidia/nemotron-3.5-super-vl:free`; if it is rate-limited or fails, `nvidia/nemotron-3.5-lightning:free`. Both free, both support tool calling. Change with `OPENROUTER_MODEL` / `OPENROUTER_FALLBACK_MODEL` in `.env`.
- If a control or live-data question is answered without a tool call, the request is repeated with `tool_choice=required`, so the assistant never claims "turned on" or quotes numbers without checking.
- Memory: last 6 exchanges per chat session, in RAM.

Checked with the real models (OpenRouter, Dec 2026) against the replay device: 8/8 requests correct, 3–5 s per reply ("bật quạt", "tắt đèn với quạt", "nhiệt độ bây giờ", "mấy phút vừa rồi nhiệt độ cao nhất", "có gì bất thường không", "bật/tắt hết", greeting); every on/off reached the device as `setState*`. Free models have rate limits; the fallback model covers short bursts.

## Gateway AI (T09)

Threshold rules (temperature > 35 °C, humidity < 30 %, informational: humid, cool, dark) plus the trained model, which catches sudden changes inside the limits, a stuck DHT20, light that does not fit the time of day and flickering light. Result: `status`, `score`, `event`, `message`, published on `hear/ai/result` when it changes and every 10 s. Details and numbers: [ml/README.md](ml/README.md).

## Run and test (for the team)

```powershell
pip install -r ai\requirements.txt
copy ai\.env.example .env          # repository root; put OPENROUTER_API_KEY=... (free key from openrouter.ai)
```

1. Start a local MQTT broker (`python gateway\broker\broker.py`, or Mosquitto on port 1883).
2. No board? Replay data: `python ai\ml\replay_telemetry.py`
3. Start the API: `cd ai\HEAR` then `python api_server.py` (prints the assistant model on start).
4. Try the assistant:

```powershell
curl.exe -s -X POST http://localhost:3002/api/assistant/message -H "Content-Type: application/json" -d "{\"text\":\"bật quạt giúp mình\"}"
```

or use the chat box of the web dashboard (`webapp/`), or `python voice\voice_control.py --text "tắt đèn"`.

5. Tests: `cd ai\HEAR` then `python tests\test_hear.py` (6 tests).

## Real or sim: automatic

HEAR picks the data source by itself (`MODE=auto`, the default):

```
Yolo UNO --MQTT--> broker on the laptop --> HEAR :3002 --> web :5173
                        |  ^
                        v  |  RPC (fan, RGB) back to the board
                   gateway <--> CoreIOT (history, dashboard, rule chain, OTA)
```

- Board connected to the laptop (config portal 192.168.4.1: MQTT server = laptop IP, port 1883, token = device token) with `HEAR: broker` and `HEAR: gateway` running: mode **real**, badge "REAL board".
- No board data for 30 s: mode **sim**, badge "SIM data". `replay_telemetry.py` is used if running (it marks its data `simulated`), otherwise HEAR generates its own values. It switches back to real when the board is seen again.
- `MODE=real` never generates values, `MODE=sim` treats everything as sim.

Standard workflow: run the `HEAR: start web` task (plus `HEAR: gateway` for CoreIOT), open http://localhost:5173, check the badge, then watch telemetry and charts. Commands from the web or the assistant go to the board over MQTT.
