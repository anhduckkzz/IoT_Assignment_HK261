# IoT_Assignment_HK261

CO3037 IoT course project (HCMUT, HK261). HEAR: a room monitoring and control system built on the Yolo UNO board (ESP32-S3) and the CoreIOT platform (https://app.coreiot.io).

Team: Tran Anh Duc, An Loc, Khanh Vy.

## Contents

1. [Overview](#1-overview)
2. [Repository layout](#2-repository-layout)
3. [Requirements](#3-requirements)
4. [Open the CoreIOT dashboard](#4-open-the-coreiot-dashboard)
5. [Connect the board to CoreIOT through the web portal](#5-connect-the-board-to-coreiot-through-the-web-portal)
6. [Flash the firmware](#6-flash-the-firmware)
7. [Run without a board (simulation)](#7-run-without-a-board-simulation)
8. [Gateway mode with local AI and web app](#8-gateway-mode-with-local-ai-and-web-app)
9. [Over-the-air update (OTA)](#9-over-the-air-update-ota)
10. [TinyML anomaly detection](#10-tinyml-anomaly-detection)
11. [LCD reference](#11-lcd-reference)
12. [Troubleshooting](#12-troubleshooting)
13. [Security notes](#13-security-notes)

## 1. Overview

Hardware: DHT20 (temperature, humidity), light sensor, fan, WS2812 RGB LED, 16x2 I2C LCD.

The board can connect to CoreIOT directly, or through a gateway running on a PC:

```
Board --MQTT--> local broker (PC :1883) --> coreiot_gateway.py --> CoreIOT (dashboard, rule chains, alarms, OTA)
                       |
                       +--> HEAR API (:3002, AI) --> web app (:5173)
```

The main dashboard is the one on CoreIOT. The web app in `webapp/` is a secondary dashboard that runs on the gateway PC.

## 2. Repository layout

| Folder | Content |
|---|---|
| `firmware/` | ESP32-S3 firmware (PlatformIO): sensors, device control, LCD, MQTT, config web page, OTA, TinyML |
| `coreiot/` | CoreIOT setup, dashboard and rule chain exports, device simulator, gateway (T08) |
| `gateway/` | Local MQTT broker and gateway architecture |
| `ai/` | Gateway AI: event detector with a trained model (T09), LLM assistant (N01), HEAR API |
| `webapp/` | Secondary web dashboard: monitoring, control, event log, floor plan (T10, N06) |
| `ml/` | Training and export of the TinyML model that runs on the board |
| `voice/` | Voice commands (N02) |
| `tools/latency/` | Latency measurements for the report |
| `docs/` | Documentation and folder tree |

## 3. Requirements

| Tool | Used for |
|---|---|
| PlatformIO (VS Code extension or CLI) | Build and flash the firmware |
| Python 3.10 or newer | Gateway, simulator, AI, training |
| Node.js 18 or newer | Web app |
| A 2.4 GHz WiFi network | The ESP32 does not support 5 GHz |

Python packages: `pip install -r ai/requirements.txt` (gateway and AI), or `pip install paho-mqtt requests` for the simulator only.

## 4. Open the CoreIOT dashboard

1. Open https://app.coreiot.io and log in with the team account.
2. In the left menu select **Dashboards**, then **IoT_Assignment_HEAR Dashboard**.
3. The dashboard contains value cards (temperature, humidity, light), charts, the alarm table, and four switches:

| Switch | Function |
|---|---|
| Fan | Turn the fan on or off (RPC `setStateFAN`) |
| RGB light | Turn the RGB LED on or off (RPC `setStateRGB`) |
| Auto fan | Enable the temperature rule chain (shared attribute `auto_mode`) |
| Auto light | Enable the darkness rule chain (shared attribute `auto_light`) |

4. Data appears only while the board (or the simulator) is online. Check **Devices** > `IoT_Assignment_HEAR`: the status must be Active.

### Set up a new CoreIOT account

Use this when the dashboard does not exist yet (for example, after switching accounts).

1. **Devices** > Add device: name `IoT_Assignment_HEAR`. Open the device and choose **Copy access token**. This token is the board's credential.
2. **Dashboards** > Add dashboard > **Import dashboard**, select `coreiot/IoT_Assignment_HEAR_dashboard.json`. Before importing, replace every `deviceId` value in the file with the id of your device (shown in the device details).
3. **Rule chains** > Add rule chain > **Import**, select `coreiot/HEAR_auto_light_rule_chain.json`. Then open **Root Rule Chain**, add a `rule chain` node that points to `HEAR Auto Light`, and connect `Message Type Switch` to it with the relation `Post telemetry`. Save.
4. Set the shared attributes on the device: `auto_mode` = true, `auto_light` = true, `temp_threshold` = 35.

The auto light rule turns the RGB LED on when `light` is below 10 (percent) and the LED is off. Change `THRESHOLD` in the filter node of the rule chain to adjust it.

Component details and the device protocol: [coreiot/README.md](coreiot/README.md).

## 5. Connect the board to CoreIOT through the web portal

The board stores its WiFi and CoreIOT settings through a configuration page served by the board itself. Nothing is written in the source code.

1. Power the board. If it has no configuration, it opens its own WiFi network:
   - Name: `HEAR-Board-Config`
   - Password: `12345678`
2. A short press of the BOOT button also opens this configuration mode at any time.
3. Connect a phone or laptop to `HEAR-Board-Config` and open http://192.168.4.1.
4. Fill in the form:

| Field | Direct to CoreIOT | Through the gateway PC |
|---|---|---|
| WiFi name and password | Your 2.4 GHz network | Same network as the PC |
| Server | `app.coreiot.io` | IP address of the PC |
| Port | `1883` | `1883` |
| Token | Device access token | Device access token |

5. Save, then hold the BOOT button for 3 seconds. The board switches to station mode and connects. The LCD link page shows `WiFi:OK Cloud:OK` when it works.

### Using a Windows Mobile Hotspot

Use this when the laboratory or home network blocks MQTT, or when the board and PC must share a network.

1. On the laptop open Settings > Network and Internet > **Mobile hotspot**. Set the network band to **2.4 GHz**, note the network name and password, and turn the hotspot on.
2. The laptop address on the hotspot is normally `192.168.137.1`. Confirm it with `ipconfig` (adapter "Local Area Connection* ...").
3. In the board portal set the WiFi to the hotspot name and password, and the server to `192.168.137.1` (gateway mode) or `app.coreiot.io` (direct mode).
4. In gateway mode start the broker and the gateway (section 8) before the board connects.
5. If the board does not join, verify the band is 2.4 GHz and that the hotspot has at least one other device connected to it after the board.

## 6. Flash the firmware

Connect the board over USB. In VS Code the PlatformIO buttons are numbered in the picture below; the CLI equivalents follow.

![PlatformIO flashing steps](docs/images/platformio-flash-steps.png)

```bash
cd firmware
pio run -e yolo_uno -t uploadfs      # upload the config web page (data/ folder); first time or after editing data/
pio run -e yolo_uno -t upload        # upload the firmware
pio device monitor -b 115200         # serial log
```

## 7. Run without a board (simulation)

```bash
cp coreiot/.env.example coreiot/.env      # set COREIOT_TOKEN; never commit .env
pip install paho-mqtt requests

python coreiot/coreiot_device_sim.py --heat-spike     # add --transport http if port 1883 is blocked
```

Open the CoreIOT dashboard (section 4) to watch the data and try the switches.

## 8. Gateway mode with local AI and web app

In this mode the board talks to a broker on the PC and the gateway forwards everything to CoreIOT, so the dashboard, rule chains, alarms and OTA keep working. Details: [gateway/README.md](gateway/README.md).

1. Set the board server to the PC address (section 5) and make sure `coreiot/.env` contains the device token.
2. Run each command in its own terminal, from the repository root:

```bash
python gateway/broker/broker.py                       # local MQTT broker on :1883 (skip if Mosquitto is running)
python coreiot/coreiot_gateway.py                     # gateway to CoreIOT, OTA proxy on :8080
cd ai/HEAR && python api_server.py                    # AI and dashboard data, API on :3002
cd webapp/frontend && npm install && npm run dev      # web app on http://localhost:5173
```

The LLM assistant needs `OPENROUTER_API_KEY` in the root `.env`. Without it the rest of the system still works.

To test without a board: `python ai/ml/replay_telemetry.py` replays mock data with labelled anomalies to the local broker.

### Web app

Open http://localhost:5173. The home page shows live sensor values, the AI analysis, quick controls (fan, RGB), the event log, and a floor plan with the current devices (DHT20, light sensor, RGB LED, fan, LCD preview). See [webapp/README.md](webapp/README.md).

The system uses no database. CoreIOT keeps the long-term history and the PC keeps recent data in memory. Gateway AI: [ai/README.md](ai/README.md).

## 9. Over-the-air update (OTA)

1. Build a newer version: `pio run -e yolo_uno_v2` (version 1.0.1).
2. On CoreIOT open **OTA updates**, add a package with title `HEAR_FW`, version `1.0.1`, and upload `firmware/.pio/build/yolo_uno_v2/firmware.bin`.
3. Assign the package to the device profile `IoT_Assignment_Profile`. A connected board downloads it, verifies the SHA256, flashes it and restarts. Progress is reported in the `fw_state` telemetry.

OTA packages belong to an account. After changing accounts, upload the package again.

## 10. TinyML anomaly detection

A 3.5 KB model runs on the board every 5 seconds and sends `anomaly_class`, `anomaly_label` and `anomaly_conf` to CoreIOT. To retrain, see [ml/README.md](ml/README.md):

```bash
pip install numpy pandas scikit-learn tensorflow
cd ml && python src/generate_data.py && python src/train.py
```

The gateway AI (Isolation Forest with a robust z-score and threshold rules) is described in [ai/ml/README.md](ai/ml/README.md).

## 11. LCD reference

The LCD uses an I2C port and shares SDA 11 and SCL 12 with the DHT20. The default address is `0x21` (OhStem module). For a generic backpack set `LCD_I2C_ADDR` to `0x27` in `firmware/include/.configuration.h`. Pages rotate every 3 seconds (`LCD_PAGE_MS`).

| Page | Line 1 | Line 2 |
|---|---|---|
| Environment | `T:27.5C H:62%` | Light percent and room status (COMFORT, HOT, COLD, HUMID, DARK, WARNING!, FIRE ALERT!, SENSOR FAULT) |
| Devices | `FAN:ON RGB:OFF` | Fan power percent |
| AI | `AI:normal` | TinyML confidence percent |
| Link | `WiFi:OK Cloud:OK` | Firmware version |

## 12. Troubleshooting

| Symptom | Check |
|---|---|
| Board does not join WiFi | The network must be 2.4 GHz. Re-enter the credentials in the portal (BOOT short press, then http://192.168.4.1). |
| Device stays Inactive on CoreIOT | Token must match the device. After changing accounts, paste the new token in the portal. |
| Dashboard widgets show no data | The `deviceId` inside the imported dashboard must be the id of the current device. |
| Switches have no effect | The board must be online. In gateway mode the gateway must be running and use the current token. |
| Auto light does not trigger | `auto_light` must be true, the rule chain must be linked from Root Rule Chain, and `light` must be below the threshold. |
| Port 1883 refused | Another broker is running (Mosquitto), or the firewall blocks the port. Skip `broker.py` or allow the port. |
| Web app shows no data | `api_server.py` must run on :3002 and the broker must receive telemetry. |
| `pio` cannot find the board | Use a USB data cable and check the COM port in Device Manager. |

## 13. Security notes

- Never commit `coreiot/.env`, the root `.env`, access tokens or API keys. Both files are listed in `.gitignore`.
- Share the device token only with team members. If it leaks, regenerate it on CoreIOT and update the board portal and `coreiot/.env`.
- The default configuration portal password (`12345678`) is for lab use only.

Status: both firmware environments build. LCD, light sensor, config page and OTA still need full testing on the real board. The TinyML figures come from synthetic data and must be re-evaluated with data from the board.

Further documentation: [folder tree](docs/folder-structure.md).
