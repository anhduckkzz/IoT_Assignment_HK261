// Trang thai dung chung + luu cau hinh vao flash.
#include <Preferences.h>

#include "app.h"
#include "config.h"

namespace {
SemaphoreHandle_t mtx;
SensorData sensor_data;
bool outputs[OUT_COUNT] = {};
bool dirty = true;
uint32_t rgb_color = 0xFFFFFF;
float gas_th = GAS_THRESHOLD_DEFAULT;
bool auto_on = true;
uint32_t tel_ms = TELEMETRY_DEFAULT_MS;

struct Lock {
    Lock() { xSemaphoreTake(mtx, portMAX_DELAY); }
    ~Lock() { xSemaphoreGive(mtx); }
};

const char* kNames[OUT_COUNT] = {"FAN", "RELAY", "RGB"};
} // namespace

// Ham phan cung, dinh nghia trong actuators.cpp
void hw_write_output(Output o, bool on, uint32_t rgb);

void app_init() { mtx = xSemaphoreCreateMutex(); }

SensorData sensors_get() { Lock l; return sensor_data; }
void sensors_set(const SensorData& d) { Lock l; sensor_data = d; }

bool output_set(Output o, bool on) {
    if (o >= OUT_COUNT) return false;
    uint32_t color;
    {
        Lock l;
        if (outputs[o] == on) return true;
        outputs[o] = on;
        dirty = true;
        color = rgb_color;
    }
    hw_write_output(o, on, color);
    Serial.printf("[OUT] %s -> %s\n", kNames[o], on ? "ON" : "OFF");
    return true;
}

bool output_get(Output o) { Lock l; return o < OUT_COUNT && outputs[o]; }
const char* output_name(Output o) { return o < OUT_COUNT ? kNames[o] : "?"; }

bool output_from_name(const String& n, Output& o) {
    for (uint8_t i = 0; i < OUT_COUNT; i++) {
        if (n.equalsIgnoreCase(kNames[i])) { o = static_cast<Output>(i); return true; }
    }
    return false;
}

bool outputs_take_dirty() { Lock l; bool d = dirty; dirty = false; return d; }

void rgb_set_color(uint32_t rgb) {
    bool on;
    { Lock l; rgb_color = rgb & 0xFFFFFF; on = outputs[OUT_RGB]; }
    if (on) hw_write_output(OUT_RGB, true, rgb);
}
uint32_t rgb_get_color() { Lock l; return rgb_color; }

float gas_threshold() { Lock l; return gas_th; }
void set_gas_threshold(float v) { Lock l; if (v > 0) gas_th = v; }
bool auto_mode() { Lock l; return auto_on; }
void set_auto_mode(bool v) { Lock l; auto_on = v; }
uint32_t telemetry_interval_ms() { Lock l; return tel_ms; }
void set_telemetry_interval_ms(uint32_t v) { Lock l; tel_ms = constrain(v, 1000u, 60000u); }

// ----- Cau hinh trong flash -----
DeviceConfig config_load() {
    Preferences p;
    DeviceConfig c;
    p.begin("hera", true);
    c.wifi_ssid = p.getString("ssid", "");
    c.wifi_pass = p.getString("pass", "");
    c.coreiot_host = p.getString("host", COREIOT_HOST_DEFAULT);
    c.coreiot_port = p.getUShort("port", COREIOT_PORT_DEFAULT);
    c.coreiot_token = p.getString("token", "");
    p.end();
    return c;
}

void config_save(const DeviceConfig& c) {
    Preferences p;
    p.begin("hera", false);
    p.putString("ssid", c.wifi_ssid);
    p.putString("pass", c.wifi_pass);
    p.putString("host", c.coreiot_host);
    p.putUShort("port", c.coreiot_port);
    p.putString("token", c.coreiot_token);
    p.end();
}

void config_clear() {
    Preferences p;
    p.begin("hera", false);
    p.clear();
    p.end();
}
