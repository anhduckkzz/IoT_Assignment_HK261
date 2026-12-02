#pragma once
// Cau hinh phan cung va thoi gian cho HERA. Chan lay theo cong Grove cua Yolo UNO,
// khop voi tab "Huong dan cam board" (anh huong dan cam day).

// ----- Cong Grove -> GPIO -----
// Digital (day trang): D9=18, D7=10, D5=8, D3=6
// Analog  (day vang):  A3=4,  A2=3,  A1=2, A0=1
// I2C:                 SDA=11, SCL=12

// Cam bien
#define PIN_I2C_SDA        11   // DHT20, cong I2C
#define PIN_I2C_SCL        12
#define PIN_LIGHT          3    // cam bien anh sang, cong A2 (vang thu 2 tu trai)
#define PIN_MQ2            2    // MQ2, cong A1 (vang thu 3 tu trai)

// Thiet bi dau ra
#define PIN_RGB            18   // LED RGB WS2812, cong D9 (trang ngoai cung ben trai)
#define RGB_PIXELS         4
#define PIN_FAN            8    // quat mini, cong D5 (trang thu 3 tu trai), PWM
#define PIN_RELAY          6    // relay, cong D3 (trang ngoai cung ben phai)
#define RELAY_ACTIVE_LOW   false // relay Grove kich muc cao; doi thanh true neu dung module kich muc thap

#define PIN_BOOT_BUTTON    0    // giu 3 s de xoa cau hinh WiFi/CoreIOT

// ----- Quat (PWM) -----
#define FAN_PWM_BITS       10
#define FAN_PWM_FREQ       20000
#define FAN_PWM_ON         1023 // toc do khi bat (0..1023)

// ----- MQ2 (cong thuc lay tu firmware HERA cu) -----
#define MQ2_VREF           3.3f
#define MQ2_ADC_MAX        4095.0f
#define MQ2_RL_KOHM        1.0f
#define MQ2_CLEAN_AIR      9.83f
#define MQ2_CURVE_A        565.46f
#define MQ2_CURVE_B        -2.203f
#define MQ2_DEFAULT_R0     10.0f
#define MQ2_CALIB_SAMPLES  50

// ----- Thoi gian -----
#define SENSOR_PERIOD_MS        1000
#define TELEMETRY_DEFAULT_MS    5000
#define MQTT_RETRY_MS           5000
#define WIFI_TIMEOUT_MS         15000

// ----- Mac dinh (co the doi tu CoreIOT bang shared attribute) -----
#define GAS_THRESHOLD_DEFAULT   600.0f
#define COREIOT_HOST_DEFAULT    "app.coreiot.io"
#define COREIOT_PORT_DEFAULT    1883

// Diem truy cap khi chua co WiFi: vao 192.168.4.1 de cau hinh
#define AP_SSID   "HERA-Setup"
#define AP_PASS   "hera12345"

#ifndef FW_TITLE
#define FW_TITLE "HERA_FW"
#endif
#ifndef FW_VERSION
#define FW_VERSION "1.0.0"
#endif
