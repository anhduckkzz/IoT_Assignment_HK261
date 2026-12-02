#pragma once
#include <Arduino.h>

// ----- Du lieu dung chung giua cac task (moi ham deu co khoa mutex ben trong) -----
struct SensorData {
    float temperature = NAN;
    float humidity    = NAN;
    float gas         = NAN; // ppm
    float light       = NAN; // % (0 toi, 100 sang)
    uint32_t updated_ms = 0;
};

enum Output : uint8_t { OUT_FAN = 0, OUT_RELAY, OUT_RGB, OUT_COUNT };

struct DeviceConfig {
    String wifi_ssid, wifi_pass;
    String coreiot_host = "app.coreiot.io";
    uint16_t coreiot_port = 1883;
    String coreiot_token;
};

void app_init();
SensorData sensors_get();
void sensors_set(const SensorData& d);

// Dieu khien dau ra; tra ve true neu ok. Danh dau "can bao len CoreIOT".
bool output_set(Output o, bool on);
bool output_get(Output o);
const char* output_name(Output o);       // "FAN", "RELAY", "RGB"
bool output_from_name(const String& n, Output& o);
bool outputs_take_dirty();               // true neu co thay doi chua bao len cloud
void rgb_set_color(uint32_t rgb);        // 0xRRGGBB
uint32_t rgb_get_color();

// Tham so tu CoreIOT
float gas_threshold();
void set_gas_threshold(float v);
bool auto_mode();
void set_auto_mode(bool v);
uint32_t telemetry_interval_ms();
void set_telemetry_interval_ms(uint32_t v);

// Cau hinh luu trong flash (Preferences)
DeviceConfig config_load();
void config_save(const DeviceConfig& c);
void config_clear();

// Cac module
void actuators_init();
void sensors_task(void*);
void wifi_begin(const DeviceConfig& c);
void wifi_loop();
bool wifi_is_ap();
void web_begin();
void web_loop();
void coreiot_task(void*);
bool coreiot_connected();
const char* ota_state();
