#include <TensorFlowLite_ESP32.h>

#include "anomaly_detector.h"
#include "anomaly_model.h"

#include "tensorflow/lite/micro/micro_error_reporter.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/schema/schema_generated.h"

#include <math.h>

// Must match ml/src/common.py
static constexpr int WINDOW			   = 12;	// 12 samples x 5 s = 1 minute
static constexpr int SAMPLE_PERIOD_MS = 5000;
static constexpr int ARENA_BYTES	   = 4096;
static constexpr int NUM_CLASSES	   = 3;

static const char *const LABELS[] = {"normal", "heat_fire", "sensor_fault"};

static float buf_temp[WINDOW], buf_hum[WINDOW], buf_light[WINDOW];
static int	 buf_count = 0;

alignas(16) static uint8_t tensor_arena[ARENA_BYTES];

const char *anomaly_label(int8_t cls) {
	return (cls >= 0 && cls < NUM_CLASSES) ? LABELS[cls] : "unknown";
}

static void push_sample(float t, float h, float l) {
	if (buf_count == WINDOW) {
		for (int i = 1; i < WINDOW; i++) {
			buf_temp[i - 1]	 = buf_temp[i];
			buf_hum[i - 1]	 = buf_hum[i];
			buf_light[i - 1] = buf_light[i];
		}
		buf_count = WINDOW - 1;
	}
	buf_temp[buf_count]	 = t;
	buf_hum[buf_count]	 = h;
	buf_light[buf_count] = l;
	buf_count++;
}

static float std_pop(const float *x, int n) {
	float m = 0;
	for (int i = 0; i < n; i++)
		m += x[i];
	m /= n;
	float v = 0;
	for (int i = 0; i < n; i++)
		v += (x[i] - m) * (x[i] - m);
	return sqrtf(v / n);
}

// Compute the 6 features, identical to window_features() in ml/src/common.py
static void compute_features(float *f) {
	const int last = WINDOW - 1;
	f[0] = buf_temp[last];
	f[1] = buf_hum[last];
	f[2] = buf_light[last];
	f[3] = buf_temp[last] - buf_temp[0];
	f[4] = std_pop(buf_temp, WINDOW);
	f[5] = std_pop(buf_hum, WINDOW);
}

static float clean(float v) {
	return isnan(v) ? 0.0f : v;	// DHT20 read error -> 0, same as the sensor_fault class during training
}

void anomaly_detector(void *pvParameters) {
	static tflite::MicroErrorReporter error_reporter;
	const tflite::Model *model = tflite::GetModel(g_anomaly_model);
	if (model->version() != TFLITE_SCHEMA_VERSION) {
		Serial.println("[ANOMALY] Model schema version mismatch, task stopped");
		vTaskDelete(NULL);
		return;
	}

	static tflite::MicroMutableOpResolver<2> resolver;
	resolver.AddFullyConnected();
	resolver.AddSoftmax();

	static tflite::MicroInterpreter interpreter(model, resolver, tensor_arena, ARENA_BYTES, &error_reporter);
	if (interpreter.AllocateTensors() != kTfLiteOk) {
		Serial.println("[ANOMALY] AllocateTensors failed, task stopped");
		vTaskDelete(NULL);
		return;
	}
	TfLiteTensor *input	 = interpreter.input(0);
	TfLiteTensor *output = interpreter.output(0);
	Serial.printf("[ANOMALY] Model ready, arena used %u bytes\n", (unsigned)interpreter.arena_used_bytes());

	while (1) {
		float t = 0, h = 0, l = 0;
		if (xSemaphoreTake(xDHT20Semaphore, pdMS_TO_TICKS(50)) == pdTRUE) {
			t = clean(sensorData.temperature);
			h = clean(sensorData.humidity);
			xSemaphoreGive(xDHT20Semaphore);
		}
		if (xSemaphoreTake(xLightSemaphore, pdMS_TO_TICKS(50)) == pdTRUE) {
			l = clean(sensorData.light);
			xSemaphoreGive(xLightSemaphore);
		}
		push_sample(t, h, l);

		if (buf_count == WINDOW) {
			float f[kAnomalyFeatureCount];
			compute_features(f);
			for (int i = 0; i < kAnomalyFeatureCount; i++) {
				const float z = (f[i] - kAnomalyFeatMean[i]) / kAnomalyFeatStd[i];
				int q		  = (int)lroundf(z / input->params.scale) + input->params.zero_point;
				input->data.int8[i] = (int8_t)constrain(q, -128, 127);
			}

			if (interpreter.Invoke() == kTfLiteOk) {
				int	  best	   = 0;
				float best_p = -1;
				for (int c = 0; c < NUM_CLASSES; c++) {
					const float p = (output->data.int8[c] - output->params.zero_point) * output->params.scale;
					if (p > best_p) {
						best_p = p;
						best   = c;
					}
				}
				anomaly_class = (int8_t)best;
				anomaly_conf  = best_p;
				Serial.printf("[ANOMALY] %s (%.0f%%)\n", anomaly_label(anomaly_class), best_p * 100.0f);
			} else {
				Serial.println("[ANOMALY] Invoke failed");
			}
		}

		vTaskDelay(pdMS_TO_TICKS(SAMPLE_PERIOD_MS));
	}
}
