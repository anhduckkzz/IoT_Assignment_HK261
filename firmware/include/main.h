#ifndef __MAIN_H__
#define __MAIN_H__

// ===== RTOS task priorities (higher number = higher priority) =====
#define PRIO_SENSOR 4
#define PRIO_INPUT  3
#define PRIO_NET    2

#include "global.h"

#include <Arduino.h>
#include <ESPAsyncWebServer.h>

#include "sensor_dht20.h"
#include "neo_display.h"
#include "digital_manager.h"
#include "LCD_display.h"
#include "analog_manager.h"
#include "anomaly_detector.h"
#include "mqtt_handle.h"
#include "task_check_info.h"
#include "task_toogle_boot.h"
#include "task_webserver.h"
#include "task_wifi.h"

void system_init();
void semaphore_init();

#endif // __MAIN_H__
