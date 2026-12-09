#ifndef __CONFIGURATION_H__
#define __CONFIGURATION_H__

// clang-format off

// ===============================================================
//            Configuration Header File for MP-AI-252
// ===============================================================

// ----- General Settings -----
// Mode Settings
#define IS_DEBUG_MODE               false
#define IS_MONITOR_MODE             false
#define IS_SHOW_DHT20_STATUS        false
#define IS_SHOW_DIGITAL_STATUS      false
#define IS_SHOW_ANALOG_STATUS       false

#define IS_SHOW_NEO_STATUS          false
#define IS_SHOW_PAYLOAD             false
#define IS_SHOW_SENSOR_LOG          false

// Time Delays (in milliseconds)
#define LED_BLINKY_DELAY_MS         1000
#define NEO_DISPLAY_DELAY_MS        1000
#define TEMP_HUMI_DELAY_MS          1000
#define MAIN_SERVER_DELAY_MS        1000
#define TINY_ML_DELAY_MS            5000
#define POLL_FROM_SERVER_DELAY_MS   1000
#define CORE_IOT_DELAY_MS           10000

#define LED_READER_DELAY_MS         1000
#define HUMID_READER_DELAY_MS       1000

#define LONG_PRESS_MS               3000
#define DEBOUNCE_MS                 50

#define ANALOG_READ_DELAY_MS        10
#define ANALOG_DEBOUNCE_MS          80

#define WIFI_CONNECT_TIMEOUT_MS     10000
#define WIFI_RETRY_INTERVAL_MS      5000
#define MQTT_RETRY_INTERVAL_MS      5000
#define SENSOR_LOG_DELAY_MS         2000
// ----- END General Settings -----



// ----- Board default ports mapping -----
// Digital Grove Ports
#define DIGITAL_PORT_1_PIN          18      // D9
#define DIGITAL_PORT_2_PIN          10      // D7
#define DIGITAL_PORT_3_PIN          8       // D5
#define DIGITAL_PORT_4_PIN          6       // D3

#define DIGITAL_PORT_1_SUB_PIN      21      // D10
#define DIGITAL_PORT_2_SUB_PIN      17      // D8
#define DIGITAL_PORT_3_SUB_PIN      9       // D6
#define DIGITAL_PORT_4_SUB_PIN      7       // D4

// Analog Grove Ports
#define ANALOG_PORT_1_PIN           4       // A3
#define ANALOG_PORT_2_PIN           3       // A2
#define ANALOG_PORT_3_PIN           2       // A1
#define ANALOG_PORT_4_PIN           1       // A0

// I2C Pins
#define I2C_SDA_PIN                 11      // A4
#define I2C_SCL_PIN                 12      // A5
// ----- END Board default ports mapping -----



// ----- GPIO Pins Definitions -----
// Buttons
#define BOOT_BTN_PIN                    0

// Grove's port devices
#define WS2812_PIN                  DIGITAL_PORT_1_PIN
// #define PIR_SENSOR_PIN              DIGITAL_PORT_2_PIN
#define MINI_FAN_PIN                DIGITAL_PORT_3_PIN

// 16x2 LCD (I2C backpack). OhStem LCD module = 0x21, generic PCF8574 backpack = 0x27
#define LCD_I2C_ADDR                0x21
#define LCD_PAGE_MS                 3000

// Default MQTT broker: the laptop gateway as seen from its Windows Mobile Hotspot (always 192.168.137.1)
#define DEFAULT_MQTT_HOST           "192.168.137.1"

#define ANALOG_GPIO_PIN             ANALOG_PORT_1_PIN
#define LIGHT_SENSOR_PIN            ANALOG_PORT_2_PIN
#define SOIL_MOISTURE_PIN           ANALOG_PORT_4_PIN

// GPIO ports
#define LED_PIN                     48

#define NEO_LED_PIN                 45
#define NEO_LED_NUMBER              8

#define WS2812_NUMBER               4
// ----- END GPIO Pins Definitions -----



// ----- Sensor & Device Constants -----
#define V_REF                      3.3f
// ----- END Sensor & Device Constants -----


// Fan PWM (LEDC) settings
// #define FAN_PWM_CHANNEL             MINI_FAN_PIN
#define FAN_PWM_FREQ                25000   // 25 kHz
#define FAN_PWM_RESOLUTION          12       // 8-bit -> 0..4096



// ----- Thresholds & Constants -----
#define ANALOG_LEVEL_0_MAX          900
#define ANALOG_LEVEL_1_MAX          1900
#define ANALOG_LEVEL_2_MAX          3000
// ----- END Thresholds & Constants -----



// ----- Firmware version (OTA via CoreIOT) -----
// FW_TITLE must match the "Title" of the OTA package uploaded to CoreIOT.
// Raise FW_VERSION for every new build (see env yolo_uno_v2 in platformio.ini).
#ifndef FW_TITLE
#define FW_TITLE                    "HEAR_FW"
#endif
#ifndef FW_VERSION
#define FW_VERSION                  "1.0.0"
#endif

// clang-format on

#endif // __CONFIGURATION_H__