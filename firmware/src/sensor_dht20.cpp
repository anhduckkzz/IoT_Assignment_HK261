#include "sensor_dht20.h"

void setup_sensor_dht20() {
	Serial.println("[INIT] DHT20 Reader task created successfully");

	if (xDHT20Semaphore == NULL) {
		Serial.println("[ERROR] DHT20 Reader: mutex is not initialized");
	}
}

void sensor_dht20(void *pvParameters) {
	setup_sensor_dht20();

	TickType_t		 lastWake = xTaskGetTickCount();
	const TickType_t period	  = pdMS_TO_TICKS(1000);

	while (1) {
		vTaskDelayUntil(&lastWake, period);

		float humid	 = NAN;
		float temp	 = NAN;
		int	  status = DHT20_ERROR_CONNECT;

		// I2C transaction: keep lock as short as possible
		if (xSemaphoreTake(xDHT20Semaphore, pdMS_TO_TICKS(50)) == pdTRUE) {
			status = dht20.read();
			if (status == DHT20_OK) {
				humid = dht20.getHumidity();
				temp  = dht20.getTemperature();
			}
			xSemaphoreGive(xDHT20Semaphore);
		}

		// A failed read keeps the last good sample instead of publishing 0 C / 0 %
		const bool ok = status == DHT20_OK && !isnan(humid) && !isnan(temp);

		// Update shared latest data
		if (ok && xSemaphoreTake(xDHT20Semaphore, pdMS_TO_TICKS(10)) == pdTRUE) {
			sensorData.humidity	   = humid;
			sensorData.temperature = temp;
			xSemaphoreGive(xDHT20Semaphore);
		}

		if (IS_DEBUG_MODE || IS_SHOW_DHT20_STATUS) {
			if (ok) {
				Serial.printf("[DHT20] Humidity: %.2f %%, Temperature: %.2f C\n", humid, temp);
			}
			else {
				Serial.printf("[DHT20] Failed to read data from DHT20 sensor (status %d)\n", status);
			}
		}
	}
}