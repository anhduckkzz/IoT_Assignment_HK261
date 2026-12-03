#include "neo_display.h"

Adafruit_NeoPixel WS2812(WS2812_NUMBER, WS2812_PIN, NEO_GRB + NEO_KHZ800);

static boolean ws2812StateLocal = false;
static uint8_t ws2812RedLocal = 0;
static uint8_t ws2812GreenLocal = 64;
static uint8_t ws2812BlueLocal = 255;

static void render_ws2812_state() {
    if (ws2812StateLocal) {
        WS2812.setBrightness(ws2812_brightness > 0 ? ws2812_brightness : 1);
        WS2812.fill(WS2812.Color(ws2812RedLocal, ws2812GreenLocal, ws2812BlueLocal));
    }
    else {
        WS2812.clear();
    }

    WS2812.show();
}

void ws2812_set(bool on) {
    ws2812StateLocal = on;

    render_ws2812_state();

    if (IS_DEBUG_MODE || IS_SHOW_NEO_STATUS) {
        Serial.printf("[WS2812] %s brightness=%u color=%s\n",
                      on ? "ON" : "OFF",
                      ws2812_brightness,
                      ws2812_get_color_hex().c_str());
    }
}

void ws2812_set_color(int red, int green, int blue) {
    ws2812RedLocal = constrain(red, 0, 255);
    ws2812GreenLocal = constrain(green, 0, 255);
    ws2812BlueLocal = constrain(blue, 0, 255);

    render_ws2812_state();
}

void ws2812_set_brightness(uint8_t brightness) {
    ws2812_brightness = brightness;

    render_ws2812_state();
}

String ws2812_get_color_hex() {
    char buffer[8];
    snprintf(buffer, sizeof(buffer), "#%02X%02X%02X", ws2812RedLocal, ws2812GreenLocal, ws2812BlueLocal);
    return String(buffer);
}

void setup_neo_display() {
    Serial.println("[INIT] WS2812 initialized");

    WS2812.begin();
    WS2812.setBrightness(ws2812_brightness);
    WS2812.show();
}
