# IoT_Assignment_HK261

CO3037 course project (HCMUT, HK261): monitoring and control through CoreIOT with the Yolo UNO board (ESP32-S3), HEAR topic.
Devices: DHT20 (temperature, humidity), light sensor, fan, relay, WS2812 RGB LED.

## Structure

| Folder | Content |
|---|---|
| `firmware/` | ESP32-S3 firmware (PlatformIO): sensors, device control, MQTT to CoreIOT, config web page, OTA, TinyML |
| `coreiot/` | CoreIOT setup notes, device simulator, gateway |
| `ml/` | Synthetic data, training and export of the TinyML anomaly detection model |
| `docs/` | Documentation and planned folder tree |

The dashboard in use is the one prepared on CoreIOT. The custom web app (`webapp/`) is not in the repo yet.

## 1. Open the CoreIOT dashboard

The whole team shares one CoreIOT account, and everything is already set up on it.

1. Log in to https://app.coreiot.io with the team account.
2. Open **Dashboards** and select **IoT_Assignment_HEAR Dashboard**. It has 4 value cards, 2 charts, 4 switches (fan, relay, RGB) and an alarm table.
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

## 5. TinyML anomaly detection

A small model (3.5 KB) runs on the board every 5 seconds and sends `anomaly_class`, `anomaly_label` and `anomaly_conf` to CoreIOT.
Retrain and see the results: [ml/README.md](ml/README.md).

```bash
pip install numpy pandas scikit-learn tensorflow
cd ml && python src/generate_data.py && python src/train.py
```

## Notes

- Never commit `coreiot/.env` or tokens. The board's WiFi and token are entered through the config web page, not written in code.
- Both firmware environments build, but the firmware has not been tested on a real board yet: relay, light sensor, config page and OTA.
- The TinyML numbers come from synthetic data. Real data from the board is needed for the final evaluation.

## Documentation

- [Folder tree](docs/folder-structure.md)
