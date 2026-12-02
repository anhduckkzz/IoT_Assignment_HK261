// Doc DHT20 (I2C), MQ2 va cam bien anh sang (ADC) moi giay.
// Khi mat ket noi CoreIOT ma auto_mode bat, tu bat quat khi gas vuot nguong
// (du phong cho RuleChain T12 chay tren cloud).
#include <DHT20.h>
#include <Wire.h>
#include <math.h>

#include "app.h"
#include "config.h"

namespace {
DHT20 dht20(&Wire);
float mq2_r0 = MQ2_DEFAULT_R0;

float adc_to_volt(int raw) { return constrain(raw, 0, (int)MQ2_ADC_MAX) * MQ2_VREF / MQ2_ADC_MAX; }

float mq2_rs(int raw) {
    const float v = adc_to_volt(raw);
    if (v <= 0.01f) return -1.0f;
    return (5.0f * MQ2_RL_KOHM / v) - MQ2_RL_KOHM; // module MQ2 cap 5 V, chia ap ve 3.3 V
}

void mq2_calibrate() {
    float sum = 0;
    int n = 0;
    for (int i = 0; i < MQ2_CALIB_SAMPLES; i++) {
        const float rs = mq2_rs(analogRead(PIN_MQ2));
        if (rs > 0) { sum += rs; n++; }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
    mq2_r0 = n ? (sum / n) / MQ2_CLEAN_AIR : MQ2_DEFAULT_R0;
    Serial.printf("[MQ2] R0 = %.3f kOhm (%d mau)\n", mq2_r0, n);
}

float mq2_ppm() {
    const float rs = mq2_rs(analogRead(PIN_MQ2));
    if (rs <= 0 || mq2_r0 <= 0) return 0;
    return max(0.0f, MQ2_CURVE_A * powf(rs / mq2_r0, MQ2_CURVE_B));
}

float light_percent() {
    uint32_t sum = 0;
    for (int i = 0; i < 8; i++) sum += analogRead(PIN_LIGHT);
    return (sum / 8.0f) * 100.0f / MQ2_ADC_MAX;
}
} // namespace

void sensors_task(void*) {
    Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
    dht20.begin();
    analogReadResolution(12);
    analogSetAttenuation(ADC_11db);
    pinMode(PIN_MQ2, INPUT);
    pinMode(PIN_LIGHT, INPUT);
    if (!dht20.isConnected()) Serial.println("[DHT20] Khong thay cam bien, kiem tra day I2C");
    mq2_calibrate(); // nen de MQ2 o khong khi sach khi khoi dong

    TickType_t wake = xTaskGetTickCount();
    for (;;) {
        SensorData d = sensors_get();
        if (dht20.read() == DHT20_OK) {
            d.temperature = dht20.getTemperature();
            d.humidity = dht20.getHumidity();
        }
        d.gas = mq2_ppm();
        d.light = light_percent();
        d.updated_ms = millis();
        sensors_set(d);

        // Du phong khi offline: RuleChain tren CoreIOT khong chay duoc
        if (!coreiot_connected() && auto_mode()) {
            const float th = gas_threshold();
            const bool fan = output_get(OUT_FAN);
            if (!fan && d.gas > th) output_set(OUT_FAN, true);
            else if (fan && d.gas < th - 100) output_set(OUT_FAN, false);
        }
        vTaskDelayUntil(&wake, pdMS_TO_TICKS(SENSOR_PERIOD_MS));
    }
}
