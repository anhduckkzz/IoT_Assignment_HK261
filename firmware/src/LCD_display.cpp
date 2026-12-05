#include "LCD_display.h"
#include "anomaly_detector.h"
#include <PubSubClient.h>
#include <Wire.h>

extern PubSubClient client;

// ---- Minimal HD44780 driver over a PCF8574 I2C backpack (4-bit mode) ----
// Backpack pin map (same as the common LiquidCrystal_I2C): P0=RS P1=RW P2=EN P3=BL P4..P7=D4..D7
static constexpr uint8_t LCD_RS = 0x01;
static constexpr uint8_t LCD_EN = 0x04;
static constexpr uint8_t LCD_BL = 0x08;

static void lcd_write_raw(uint8_t v) {
	Wire.beginTransmission(LCD_I2C_ADDR);
	Wire.write(v | LCD_BL);
	Wire.endTransmission();
}

static void lcd_pulse(uint8_t v) {
	lcd_write_raw(v | LCD_EN);
	delayMicroseconds(1);
	lcd_write_raw(v & ~LCD_EN);
	delayMicroseconds(50);
}

static void lcd_send4(uint8_t nibble, uint8_t rs) {
	lcd_pulse((nibble << 4) | rs);
}

static void lcd_send(uint8_t value, uint8_t rs) {
	lcd_send4(value >> 4, rs);
	lcd_send4(value & 0x0F, rs);
}

static void lcd_init() {
	delay(50);
	lcd_write_raw(0);
	lcd_send4(0x03, 0); delay(5);
	lcd_send4(0x03, 0); delayMicroseconds(150);
	lcd_send4(0x03, 0);
	lcd_send4(0x02, 0);			// 4-bit mode
	lcd_send(0x28, 0);			// 2 lines, 5x8 font
	lcd_send(0x0C, 0);			// display on, cursor off
	lcd_send(0x06, 0);			// entry mode: increment
	lcd_send(0x01, 0);			// clear
	delay(2);
}

static void lcd_print2(const char *l0, const char *l1) {
	const char *lines[2] = {l0, l1};
	for (int row = 0; row < 2; row++) {
		char buf[17];
		snprintf(buf, sizeof(buf), "%-16.16s", lines[row]);
		lcd_send(0x80 | (row ? 0x40 : 0x00), 0);
		for (int i = 0; i < 16; i++) {
			lcd_send((uint8_t)buf[i], LCD_RS);
		}
	}
}

// ---- Pages ----
enum LcdPage { PAGE_ENV = 0, PAGE_DEVICES, PAGE_AI, PAGE_LINK, PAGE_COUNT };

// Room status from the 3 readings, so the LCD says more than raw numbers
static const char *env_status(float t, float h, float light) {
	if (isnan(t) || isnan(h))	 return "SENSOR ERR";
	if (anomaly_class == ANOMALY_HEAT_FIRE) return "FIRE ALERT!";
	if (anomaly_class == ANOMALY_SENSOR_FAULT) return "SENSOR FAULT";
	if (t >= 35 || h >= 85)		 return "WARNING!";
	if (t >= 30)				 return "HOT";
	if (t < 20)					 return "COLD";
	if (h >= 80)				 return "HUMID";
	if (light < 10)				 return "DARK";
	return "COMFORT";
}

static void render(LcdPage page) {
	char l0[24], l1[24];

	float t = NAN, h = NAN, light = 0;
	if (xSemaphoreTake(xDHT20Semaphore, pdMS_TO_TICKS(20)) == pdTRUE) {
		t = sensorData.temperature;
		h = sensorData.humidity;
		xSemaphoreGive(xDHT20Semaphore);
	}
	if (xSemaphoreTake(xLightSemaphore, pdMS_TO_TICKS(20)) == pdTRUE) {
		light = sensorData.light;
		xSemaphoreGive(xLightSemaphore);
	}

	switch (page) {
	case PAGE_ENV:
		snprintf(l0, sizeof(l0), "T:%4.1fC H:%2.0f%%", t, h);
		snprintf(l1, sizeof(l1), "L:%3.0f%% %s", light, env_status(t, h, light));
		break;
	case PAGE_DEVICES:
		snprintf(l0, sizeof(l0), "FAN:%s RGB:%s", is_mini_fan_on ? "ON " : "OFF", is_ws2812_on ? "ON" : "OFF");
		snprintf(l1, sizeof(l1), "FanPWR:%3d%%", (int)(abs(fan_speed) * 100 / FAN_PWM_MAX));
		break;
	case PAGE_AI:
		if (anomaly_class < 0) {
			snprintf(l0, sizeof(l0), "AI: warming up");
			snprintf(l1, sizeof(l1), "TinyML on-board");
		}
		else {
			snprintf(l0, sizeof(l0), "AI:%s", anomaly_label(anomaly_class));
			snprintf(l1, sizeof(l1), "Conf: %3.0f%%", anomaly_conf * 100.0f);
		}
		break;
	default:
		snprintf(l0, sizeof(l0), "WiFi:%s Cloud:%s", WiFi.status() == WL_CONNECTED ? "OK" : "--", client.connected() ? "OK" : "--");
		snprintf(l1, sizeof(l1), "HEAR FW %s", FW_VERSION);
		break;
	}
	// The I2C bus is shared with the DHT20, so hold its mutex while writing
	if (xSemaphoreTake(xDHT20Semaphore, pdMS_TO_TICKS(100)) == pdTRUE) {
		lcd_print2(l0, l1);
		xSemaphoreGive(xDHT20Semaphore);
	}
}

void LCD_display(void *pvParameters) {
	Serial.println("[INIT] LCD task created successfully");

	if (xSemaphoreTake(xDHT20Semaphore, portMAX_DELAY) == pdTRUE) {
		lcd_init();
		lcd_print2("HEAR", "Starting...");
		xSemaphoreGive(xDHT20Semaphore);
	}

	LcdPage page = PAGE_ENV;
	while (1) {
		render(page);
		page = (LcdPage)((page + 1) % PAGE_COUNT);
		vTaskDelay(pdMS_TO_TICKS(LCD_PAGE_MS));
	}
}
