// Dieu khien quat (PWM), relay (digital) va LED RGB WS2812.
#include <Adafruit_NeoPixel.h>

#include "app.h"
#include "config.h"

namespace {
Adafruit_NeoPixel rgb(RGB_PIXELS, PIN_RGB, NEO_GRB + NEO_KHZ800);

void relay_write(bool on) {
    digitalWrite(PIN_RELAY, (on != RELAY_ACTIVE_LOW) ? HIGH : LOW);
}
} // namespace

void hw_write_output(Output o, bool on, uint32_t color) {
    switch (o) {
    case OUT_FAN:
        analogWrite(PIN_FAN, on ? FAN_PWM_ON : 0);
        break;
    case OUT_RELAY:
        relay_write(on);
        break;
    case OUT_RGB:
        for (uint16_t i = 0; i < RGB_PIXELS; i++) {
            rgb.setPixelColor(i, on ? color : 0);
        }
        rgb.show();
        break;
    default:
        break;
    }
}

void actuators_init() {
    pinMode(PIN_RELAY, OUTPUT);
    relay_write(false);

    pinMode(PIN_FAN, OUTPUT);
    analogWriteResolution(PIN_FAN, FAN_PWM_BITS);
    analogWriteFrequency(PIN_FAN, FAN_PWM_FREQ);
    analogWrite(PIN_FAN, 0);

    rgb.begin();
    rgb.setBrightness(80);
    rgb.clear();
    rgb.show();
    Serial.println("[INIT] Quat, relay, LED RGB san sang");
}
