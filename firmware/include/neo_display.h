#ifndef __NEO_DISPLAY__
#define __NEO_DISPLAY__

#include <Adafruit_NeoPixel.h>
#include <Arduino.h>
#include <global.h>

void setup_neo_display();
void ws2812_set(bool on);
void ws2812_set_color(int red, int green, int blue);
void ws2812_set_brightness(uint8_t brightness);
String ws2812_get_color_hex();

#endif
