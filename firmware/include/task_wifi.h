#ifndef __TASK_WIFI_H__
#define __TASK_WIFI_H__

#include "global.h"
#include <WiFi.h>

bool wifiHasCredentials();
bool startAP();
bool stopAP();
bool startSTA(uint32_t timeoutMs = WIFI_CONNECT_TIMEOUT_MS);
bool Wifi_reconnect(uint32_t timeoutMs = WIFI_CONNECT_TIMEOUT_MS);

// Started when the saved Wi-Fi was not reachable at boot: while the config AP is up and nobody
// is connected to it, look for the saved network every 30 s and restart as soon as it is back.
void wifi_recovery_task(void *pvParameters);

#endif
