# Firmware binaries (OTA packages)

| File | Build env | FW_VERSION | Use |
|---|---|---|---|
| HEAR_FW_1.0.0.bin | `yolo_uno` | 1.0.0 | OTA package "HEAR_FW 1.0.0" |
| HEAR_FW_1.0.1.bin | `yolo_uno_v2` | 1.0.1 | OTA package "HEAR_FW 1.0.1" |

Rebuild: `pio run -e yolo_uno` / `pio run -e yolo_uno_v2`, output `.pio/build/<env>/firmware.bin`.

These files were rebuilt on 08/12/2026 from the current source (they include `wifi_recovery_task`).
The packages uploaded to CoreIOT (used in the OTA tests, Table 4.1) were built before that change and
differ only by this task. Upload either file in CoreIOT > OTA updates (title `HEAR_FW`, checksum SHA-256).
