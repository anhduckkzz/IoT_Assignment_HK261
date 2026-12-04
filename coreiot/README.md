# CoreIOT (app.coreiot.io)

CoreIOT configuration for the project. The whole team shares one account on app.coreiot.io, and the components below are already set up on it.

| Component | Name | Role |
|---|---|---|
| Device | `IoT_Assignment_HEAR` | Main device (Yolo UNO ESP32-S3) |
| Device profile | `IoT_Assignment_Profile` | 2 alarm rules (T13), uses the rule chain below |
| Rule chain | `IoT_Assignment_RuleChain` | Stores data; when temperature exceeds `temp_threshold` it sends the RPC `setStateFAN` true (T12), and false again 2 C below the threshold (hysteresis) |
| Dashboard | `IoT_Assignment_HEAR Dashboard` | 4 value cards, 2 charts, 4 switches, alarm table (T11) |

Device shared attributes: `temp_threshold` (35), `auto_mode` (true), `telemetry_interval_ms` (5000), `rgb_color` (#FFFFFF).

Alarms: High temperature (Major, from `temp_threshold`), Low humidity (Warning, below 30 %).

## Device protocol

- Telemetry: `v1/devices/me/telemetry` with `temperature` (°C), `humidity` (%), `light` (% 0..100), plus `anomaly_class`, `anomaly_label` and `anomaly_conf` from the TinyML model
- Downlink RPC: `setStateFAN`, `setStateRELAY`, `setStateRGB` (params true/false), `getState*`
- After a state change the device sends the client attributes `fan_state`, `relay_state` and `rgb_state`

## Run

```bash
cp coreiot/.env.example coreiot/.env   # fill in the access token, do NOT commit .env
pip install paho-mqtt requests

# Simulated device when there is no board (--transport http if port 1883 is blocked)
python coreiot/coreiot_device_sim.py --heat-spike

# Gateway: local broker (firmware) <-> CoreIOT (T08); AI results are sent to the topic hear/ai/result
python coreiot/coreiot_gateway.py --local-host 127.0.0.1 --local-port 1883
```
