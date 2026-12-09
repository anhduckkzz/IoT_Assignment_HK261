#include "main.h"

void setup() {
	system_init();

	Serial.println("\n======= System initializing... =======\n");

	const bool configReady = check_info_File(false);
	bool	   networkReady = false;

	if (configReady) {
		networkReady = Wifi_reconnect(WIFI_CONNECT_TIMEOUT_MS);
		if (!networkReady) {
			Serial.println("[INIT] WiFi connection failed. Config portal remains available.");
			startAP();
			Webserver_reconnect();
			// e.g. the laptop hotspot was off at boot: come back by itself when it returns
			xTaskCreate(wifi_recovery_task, "WiFi recovery", 4096, NULL, PRIO_INPUT, NULL);
		}
	}

	xTaskCreate(Task_Toogle_BOOT, "BOOT", 4096, NULL, PRIO_INPUT, NULL);

	xTaskCreate(digital_manager, "Digital IO", 4096, NULL, PRIO_INPUT, NULL);
	xTaskCreate(analog_manager,  "Analog IO",  4096, NULL, PRIO_INPUT, NULL);
	xTaskCreate(LCD_display,     "LCD",        4096, NULL, PRIO_INPUT, NULL);
	xTaskCreate(sensor_dht20,    "DHT20",      4096, NULL, PRIO_SENSOR, NULL);
	xTaskCreate(anomaly_detector, "Anomaly",   6144, NULL, PRIO_INPUT, NULL);

	if (configReady && networkReady) {
		xTaskCreate(mqtt_task, "MQTT Handler", 6144, NULL, PRIO_NET, NULL);
	}
	else {
		Serial.println("[INIT] MQTT task skipped until board configuration is saved.");
	}

	Serial.println("\n===== System initialization completed. =====\n");
}

void loop() {
}

void semaphore_init() {
	xDHT20Semaphore = xSemaphoreCreateMutex();
	xLightSemaphore = xSemaphoreCreateMutex();

	xWS2812StateSemaphore = xSemaphoreCreateMutex();
	xFanStateSemaphore	  = xSemaphoreCreateMutex();

	xBinarySemaphoreInternet = xSemaphoreCreateBinary();
}

void system_init() {
	semaphore_init();

	Serial.begin(115200);

	Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);

	delay(1000); // Wait for Serial to be ready
}
