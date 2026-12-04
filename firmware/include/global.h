#ifndef __GLOBAL_H__
#define __GLOBAL_H__

#include ".configuration.h"

#include "DHT20.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include <Arduino.h>
#include <WiFi.h>

typedef struct {
    float temperature;
    float humidity;
    float light;
} SensorData;

#define FAN_PWM_MAX 1023

extern SemaphoreHandle_t xBinarySemaphoreInternet;

extern SemaphoreHandle_t xWS2812StateSemaphore;
extern SemaphoreHandle_t xRelayStateSemaphore;
extern SemaphoreHandle_t xFanStateSemaphore;

extern SemaphoreHandle_t xDHT20Semaphore;
extern SemaphoreHandle_t xLightSemaphore;

extern String WIFI_SSID;
extern String WIFI_PASS;
extern WiFiClient espClient;

extern DHT20 dht20;

extern String CORE_IOT_TOKEN;
extern String CORE_IOT_SERVER;
extern String CORE_IOT_PORT;

extern boolean isWifiConnected;

extern boolean is_ws2812_on;
extern uint8_t ws2812_brightness;   // 0..255, 0 = off

extern boolean is_relay_on;

extern boolean is_mini_fan_on;
extern int16_t fan_speed;           // 0..FAN_PWM_MAX, 0 = off (PWM duty)

extern SensorData sensorData;

extern volatile int8_t anomaly_class;   // -1 = no result yet, 0..2 as in ml/src/common.py CLASSES
extern volatile float  anomaly_conf;    // confidence 0..1

#endif // __GLOBAL_H__
