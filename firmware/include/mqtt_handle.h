#ifndef MQTT_HANDLER_H
#define MQTT_HANDLER_H

#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include "global.h"

void setup_mqtt();
void publish_telemetry(float temp, float hum, float light, float gas);
void publish_states();

void reconnect();
void callback(char* topic, byte* payload, unsigned int length);
void mqtt_task(void *pvParameters);
#endif
