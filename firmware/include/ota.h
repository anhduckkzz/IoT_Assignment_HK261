#ifndef __OTA_H__
#define __OTA_H__

#include <Arduino.h>
#include <ArduinoJson.h>
#include "global.h"

// Called when a message arrives on v1/devices/me/attributes(/response/+)
void ota_on_attributes(JsonDocument &doc);

// Called after every (re)connection: report running version, ask for shared attributes
void ota_on_connect();

// Called from the MQTT task loop: downloads and installs a pending update
void ota_loop();

#endif
