# Board portal regression check

Run `node firmware/tests/portal.test.cjs` from the repository root. No npm packages, broker, board, credentials or microphone are required.

The Node VM runs the actual portal JavaScript with a small DOM/WebSocket harness. It checks sensor display, boolean control requests, matching request ID/target/value, rejection of wrong acknowledgements, timeout/disconnect behavior, and absence of credential echo fields in the firmware response source. It is not a browser rendering test or a substitute for firmware/physical testing.

Firmware builds must separately pass `pio run -e yolo_uno -e yolo_uno_v2` and `pio run -e yolo_uno -t buildfs`. The page runs in the existing BOOT/AP configuration mode. A local control ACK confirms shared firmware state only; observe the physical fan/relay/Grove RGB separately. MQTT attributes reconcile on the existing five-second telemetry cycle. Test hardware wiring, fresh sensor samples, browser interaction and recovery before accepting T07 on a real board.

Configuration responses omit WiFi passwords and the device token. Leaving those inputs blank keeps the saved values. The portal is intended for trusted local/AP access; it does not add TLS or authentication.
