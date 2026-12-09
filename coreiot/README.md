# CoreIOT (app.coreiot.io)

CoreIOT configuration for the project. The whole team shares one account on app.coreiot.io, and the components below are already set up on it.

| Component | Name | Role |
|---|---|---|
| Device | `IoT_Assignment_HEAR` | Main device (Yolo UNO ESP32-S3) |
| Device profile | `IoT_Assignment_Profile` | 3 alarm rules (T13), OTA package `HEAR_FW 1.0.1` assigned (T14) |
| Rule chain | `Root Rule Chain` | Starts with a Device Profile node (evaluates the alarm rules), saves data, forwards telemetry to the two rule chains below |
| Rule chain | `IoT_Assignment_RuleChain` | Only when `auto_mode` is true: when temperature exceeds `temp_threshold` it sends the RPC `setStateFAN` true (T12), and false again 2 C below the threshold (hysteresis) |
| Rule chain | `HEAR Auto Light` | When `light` is below 10 % and the RGB LED is off, it sends the RPC `setStateRGB` true and sets the server attribute `auto_light_lit`. When `light` rises above 50 % and the LED was turned on by this rule, it sends `setStateRGB` false (an LED turned on by hand stays on). Active only if `auto_light` is true (file `HEAR_auto_light_rule_chain.json`) |
| Dashboard | `IoT_Assignment_HEAR Dashboard` | Header, 4 value cards, 2 charts, 4 switches (fan, RGB, auto fan, auto light), 4 AI cards, alarm table (T11) |
| Notification rule | `HEAR - Cảnh báo cảm biến (T13)` | Web + email to tenant administrators when an alarm is created, changes severity or is cleared |

Device shared attributes: `temp_threshold` (35), `auto_mode` (true, enables the fan rule), `auto_light` (true, enables the light rule), `telemetry_interval_ms` (5000), `rgb_color` (#FFFFFF).

Alarms: High temperature (Major, above `temp_threshold`, cleared at or below it), Low humidity (Warning, below 30 %), AI anomaly (Major, `ai_score >= 0.8`, cleared below 0.4).

### Gateway AI results (T09)

The AI on the PC (`ai/HEAR`, see [ai/README.md](../ai/README.md)) publishes JSON on the local topic `hear/ai/result`; `coreiot_gateway.py` forwards it as telemetry:

| Key | Meaning |
|---|---|
| `ai_status` | `normal`, `warning`, `critical` |
| `ai_event` | `high_temperature`, `ml_anomaly`, `low_humidity`, `normal`, ... |
| `ai_score` | anomaly score 0..1 |
| `ai_ml_score` | score of the trained gateway model 0..1 ([ai/ml/README.md](../ai/ml/README.md)) |
| `ai_message`, `ai_detail` | description (Vietnamese) |

To show them on the dashboard: Dashboard > Edit > Add widget > Cards > Value card, device `IoT_Assignment_HEAR`, key `ai_status` (repeat for `ai_event`, `ai_score`, `ai_message`). Optional alarm: Device profiles > `IoT_Assignment_Profile` > Alarm rules > add "AI anomaly" (Major) when `ai_score >= 0.8`, cleared when `ai_score < 0.4`.

### Alert notifications (T13)

Alarms only show on the dashboard. To receive notifications (web/email), on the CoreIOT tenant account:

1. Notification center > Recipients > Add: "Platform users", group "Tenant administrators" (or an email address).
2. Notification center > Templates > Add, type **Alarm**, channel **Web** (+ **Email** if the account can send mail), e.g. `${alarmType}: ${alarmSeverity} on ${alarmOriginatorName}`.
3. Notification center > Rules > Add, trigger **Alarm**, filter on device profile `IoT_Assignment_Profile`, severities Critical/Major/Warning, with the template and recipients above.
4. Test: `python coreiot/coreiot_device_sim.py --heat-spike` (or warm the DHT20); the bell on CoreIOT shows "High temperature".

### Gateway model (T08)

The board can connect to CoreIOT directly, or through the gateway on the PC (recommended so that T08, T09 and T10 count). See [gateway/README.md](../gateway/README.md).

## Device protocol

- Telemetry: `v1/devices/me/telemetry` with `temperature` (°C), `humidity` (%), `light` (% 0..100), plus `anomaly_class`, `anomaly_label` and `anomaly_conf` from the TinyML model
- Downlink RPC: `setStateFAN`, `setStateRGB` (params true/false), `getState*`
- After a state change the device sends the client attributes `fan_state` and `rgb_state`

## Run

```bash
cp coreiot/.env.example coreiot/.env   # fill in the access token, do NOT commit .env
pip install paho-mqtt requests

# Simulated device when there is no board (--transport http if port 1883 is blocked)
python coreiot/coreiot_device_sim.py --heat-spike

# Gateway: local broker (board) <-> CoreIOT (T08), with the OTA download proxy on port 8080;
# AI results come from the topic hear/ai/result
python gateway/broker/broker.py          # skip if Mosquitto already runs on port 1883
python coreiot/coreiot_gateway.py --local-host 127.0.0.1 --local-port 1883

# Try the gateway without a board: replay mock data (with labelled anomalies) to the local broker
python ai/ml/replay_telemetry.py
```

## Import dashboard and auto-light rule chain

Files in this folder, import them on a new CoreIOT account (see section 4 of the [root README](../README.md); replace the `deviceId` in the dashboard JSON with your device id first):

- `IoT_Assignment_HEAR_dashboard.json`: Dashboards > Add dashboard > Import dashboard.
- `HEAR_auto_light_rule_chain.json`: Rule chains > Add rule chain > Import. Then in Root Rule Chain add a `rule chain` node pointing to `HEAR Auto Light` and connect `Message Type Switch` to it with the `Post telemetry` relation.
  When `light` is below 10 (same as `LIGHT_MIN_PERCENT`) and `rgb_state` is not true, it sends RPC `setStateRGB` = true to the board. Change `THRESHOLD` in the filter node to adjust.

Also create the shared attribute `auto_light` = true on the device, otherwise the rule chain never fires. The dashboard switch "Auto light" writes this attribute.
