#ifndef __LCD_DISPLAY_H__
#define __LCD_DISPLAY_H__

#include "global.h"

// 16x2 I2C character LCD (PCF8574 backpack) on the shared I2C bus with the DHT20.
// Pages rotate automatically; see LCD_display.cpp for what each page shows.
void LCD_display(void *pvParameters);

#endif // __LCD_DISPLAY_H__
