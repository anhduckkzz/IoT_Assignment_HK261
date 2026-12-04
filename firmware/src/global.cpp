#include "global.h"

DHT20 dht20;

// Filled in by the config portal (BOOT button -> AP mode), saved in flash
String WIFI_SSID = "";
String WIFI_PASS = "";

String CORE_IOT_TOKEN  = "";
String CORE_IOT_SERVER = "app.coreiot.io";
String CORE_IOT_PORT   = "1883";

boolean isWifiConnected = false;

boolean is_ws2812_on	= false;
uint8_t ws2812_brightness	= 10;   // default brightness (0..255)

boolean is_mini_fan_on	= false;
int16_t fan_speed		= 0;        // default fan speed PWM duty (0..1023)

boolean is_relay_on		= false;

SensorData sensorData;

volatile int8_t anomaly_class = -1;
volatile float  anomaly_conf  = 0.0f;

SemaphoreHandle_t xDHT20Semaphore           = NULL;
SemaphoreHandle_t xLightSemaphore           = NULL;

SemaphoreHandle_t xBinarySemaphoreInternet  = NULL;

SemaphoreHandle_t xWS2812StateSemaphore	    = NULL;

SemaphoreHandle_t xRelayStateSemaphore		= NULL;
SemaphoreHandle_t xFanStateSemaphore		= NULL;
