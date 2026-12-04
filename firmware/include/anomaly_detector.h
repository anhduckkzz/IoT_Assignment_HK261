#ifndef __ANOMALY_DETECTOR_H__
#define __ANOMALY_DETECTOR_H__

#include "global.h"
#include <Arduino.h>

// Model output classes (matches ml/src/common.py: CLASSES)
enum AnomalyClass : int8_t {
	ANOMALY_NORMAL		  = 0,
	ANOMALY_HEAT_FIRE	  = 1,
	ANOMALY_SENSOR_FAULT  = 2,
};

const char *anomaly_label(int8_t cls);
void anomaly_detector(void *pvParameters);

#endif // __ANOMALY_DETECTOR_H__
