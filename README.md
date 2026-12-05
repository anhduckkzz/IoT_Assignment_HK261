# IoT_Assignment_HK261

CO3037 course project (HCMUT, HK261): monitoring and control through CoreIOT with the Yolo UNO board (ESP32-S3), HEAR topic.
Devices: DHT20 (temperature, humidity), light sensor, fan, WS2812 RGB LED, 16x2 I2C LCD (4 auto-rotating pages: readings with room status, device states, AI result, WiFi/CoreIOT link).

## LCD (16x2, I2C)

Plug the LCD into an I2C port (shares SDA 11 / SCL 12 with the DHT20). Default address `0x21` (OhStem module); set `LCD_I2C_ADDR` in `firmware/include/.configuration.h` to `0x27` for a generic backpack. Pages rotate every 3 s (`LCD_PAGE_MS`):

| Page | Line 1 | Line 2 |
|---|---|---|
| Environment | `T:27.5C H:62%` | light % and room status: COMFORT, HOT, COLD, HUMID, DARK, WARNING!, FIRE ALERT!, SENSOR FAULT |
| Devices | `FAN:ON RGB:OFF` | fan power % |
| AI | `AI:normal` | TinyML confidence % |
| Link | `WiFi:OK Cloud:OK` | firmware version |

## Structure

| Folder | Content |
|---|---|
| `firmware/` | ESP32-S3 firmware (PlatformIO): sensors, device control, LCD, MQTT to CoreIOT, config web page, OTA, TinyML |
| `coreiot/` | CoreIOT setup notes, device simulator, gateway (T08) |
| `ml/` | Synthetic data, training and export of the TinyML anomaly detection model (runs on the board) |
| `gateway/` | Local MQTT broker for the gateway model, gateway architecture (T08) |
| `ai/` | AI on the gateway: event detector with a trained model (T09), LLM assistant with one free OpenRouter model (N01), HEAR API (no database) |
| `webapp/` | Secondary web dashboard on the gateway: monitoring, control, event log (T10, N06) |
| `voice/` | Voice commands (N02) |
| `tools/latency/` | Latency measurements for the report |
| `docs/` | Documentation and folder tree |

The main dashboard is the one prepared on CoreIOT. The web app in `webapp/` is a secondary dashboard that runs on the gateway PC.

## 1. Open the CoreIOT dashboard

The whole team shares one CoreIOT account, and everything is already set up on it.

1. Log in to https://app.coreiot.io with the team account.
2. Open **Dashboards** and select **IoT_Assignment_HEAR Dashboard**. It has 4 value cards, 2 charts, 3 switches (fan, RGB) and an alarm table.
3. Get the board's access token: **Devices** > `IoT_Assignment_HEAR` > **Copy access token**.

Details of the components and the device protocol: [coreiot/README.md](coreiot/README.md).

## 2. Run without a board (simulation)

```bash
cp coreiot/.env.example coreiot/.env      # fill in COREIOT_TOKEN, never commit .env
pip install paho-mqtt requests

python coreiot/coreiot_device_sim.py --heat-spike     # fake device, add --transport http if port 1883 is blocked
python coreiot/coreiot_gateway.py --local-host 127.0.0.1 --local-port 1883   # gateway: local broker <-> CoreIOT (T08)
```

Open the dashboard (section 1) to watch the data and try the switches.

## 3. Flash the firmware

Install [PlatformIO](https://platformio.org/) (VS Code or CLI), connect the board over USB, then follow the steps below (VS Code buttons are numbered in the picture, CLI commands under it).

![Flashing steps in the PlatformIO sidebar](docs/images/platformio-flash-steps.png)


```bash
cd firmware
pio run -e yolo_uno -t uploadfs      # upload the config web page (data/ folder), first time or after editing data/
pio run -e yolo_uno -t upload        # upload the firmware
pio device monitor -b 115200         # serial log
```

### First-time WiFi and token setup

1. A board with no configuration starts its own WiFi named **HEAR-Board-Config**, password `12345678`.
2. Connect a phone or laptop to it and open http://192.168.4.1.
3. Enter the WiFi name and password, server `app.coreiot.io`, port `1883`, and the device access token. Save.
4. Hold the BOOT button for 3 seconds to switch to station mode and connect to CoreIOT. A short press of BOOT opens the configuration mode again.

## 4. Over-the-air update (OTA, T14)

1. Build a newer version: `pio run -e yolo_uno_v2` (version 1.0.1).
2. On CoreIOT open **OTA updates**, add a package with title `HEAR_FW`, version `1.0.1`, and upload `firmware/.pio/build/yolo_uno_v2/firmware.bin`.
3. Assign the package to the device profile `IoT_Assignment_Profile`. A connected board downloads it, checks the SHA256, flashes it and restarts. Progress is reported in the `fw_state` telemetry.

## 5. Gateway mode with local AI and web dashboard (T08, T09, T10, N01, N02, N06)

In this mode the board connects to a broker on the PC instead of CoreIOT, and the gateway forwards everything to CoreIOT (dashboard, RuleChain, alarms and OTA keep working). Details: [gateway/README.md](gateway/README.md).

1. On the board's config page set the server to the PC's IP address, port `1883`, and the real device access token.
2. Run, each in its own terminal:

```bash
python gateway/broker/broker.py            # local MQTT broker :1883 (skip if Mosquitto runs)
python coreiot/coreiot_gateway.py          # gateway <-> CoreIOT, OTA proxy :8080
cd ai/HEAR && python api_server.py         # gateway AI + LLM assistant + dashboard data, API :3002 (needs OPENROUTER_API_KEY in .env)
cd webapp/frontend && npm install && npm run dev   # secondary web dashboard
```

Without a board: `python ai/ml/replay_telemetry.py` replays mock data with labelled anomalies to the local broker.
The gateway AI combines threshold rules with a trained model (Isolation Forest + robust z-score) and publishes `ai_*` telemetry to CoreIOT through `hear/ai/result`; see [ai/README.md](ai/README.md) and [ai/ml/README.md](ai/ml/README.md).
The project uses no database: CoreIOT keeps the long-term history, the PC keeps recent data in RAM.

## 6. TinyML anomaly detection

A small model (3.5 KB) runs on the board every 5 seconds and sends `anomaly_class`, `anomaly_label` and `anomaly_conf` to CoreIOT.
Retrain and see the results: [ml/README.md](ml/README.md).

```bash
pip install numpy pandas scikit-learn tensorflow
cd ml && python src/generate_data.py && python src/train.py
```

## Notes

- Never commit `coreiot/.env` or tokens. The board's WiFi and token are entered through the config web page, not written in code.
- Both firmware environments build, but the firmware has not been tested on a real board yet: LCD, light sensor, config page and OTA.
- The TinyML numbers come from synthetic data. Real data from the board is needed for the final evaluation.

## Documentation

- [Folder tree](docs/folder-structure.md)
