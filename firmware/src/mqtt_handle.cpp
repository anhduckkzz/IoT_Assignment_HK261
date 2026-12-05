#include "mqtt_handle.h"
#include "anomaly_detector.h"
#include "neo_display.h"
#include "ota.h"

const char *TOPIC_TELEMETRY	   = "v1/devices/me/telemetry";
const char *TOPIC_RPC_REQUEST  = "v1/devices/me/rpc/request/+";
const char *TOPIC_RPC_RESPONSE = "v1/devices/me/rpc/response/";
const char *TOPIC_ATTRIBUTES   = "v1/devices/me/attributes";

WiFiClient	 espClient;
PubSubClient client(espClient);

// RPC methods used by the CoreIOT dashboard switches
// (setStateXXX / getStateXXX, same convention as LAB 1)
static bool getState(const String &name) {
	bool v = false;
	if (name == "FAN" && xSemaphoreTake(xFanStateSemaphore, portMAX_DELAY) == pdTRUE) {
		v = is_mini_fan_on;
		xSemaphoreGive(xFanStateSemaphore);
	}
	else if (name == "RELAY" && xSemaphoreTake(xRelayStateSemaphore, portMAX_DELAY) == pdTRUE) {
		v = is_relay_on;
		xSemaphoreGive(xRelayStateSemaphore);
	}
	else if (name == "RGB" && xSemaphoreTake(xWS2812StateSemaphore, portMAX_DELAY) == pdTRUE) {
		v = is_ws2812_on;
		xSemaphoreGive(xWS2812StateSemaphore);
	}
	return v;
}

// Only change the shared state; digital_manager applies it to the pins
static void setState(const String &name, bool on) {
	if (name == "FAN" && xSemaphoreTake(xFanStateSemaphore, portMAX_DELAY) == pdTRUE) {
		fan_speed	   = on ? FAN_PWM_MAX : 0;
		is_mini_fan_on = on;
		xSemaphoreGive(xFanStateSemaphore);
	}
	else if (name == "RELAY" && xSemaphoreTake(xRelayStateSemaphore, portMAX_DELAY) == pdTRUE) {
		is_relay_on = on;
		xSemaphoreGive(xRelayStateSemaphore);
	}
	else if (name == "RGB" && xSemaphoreTake(xWS2812StateSemaphore, portMAX_DELAY) == pdTRUE) {
		is_ws2812_on = on;
		xSemaphoreGive(xWS2812StateSemaphore);
	}
}

// Client attributes, so the dashboard switches show the real state
void publish_states() {
	if (!client.connected())
		return;

	StaticJsonDocument<128> doc;
	doc["fan_state"]   = getState("FAN");
	doc["relay_state"] = getState("RELAY");
	doc["rgb_state"]   = getState("RGB");

	String payload;
	serializeJson(doc, payload);
	client.publish(TOPIC_ATTRIBUTES, payload.c_str());
}

void callback(char *topic, byte *payload, unsigned int length) {
	String message = "";
	for (unsigned int i = 0; i < length; i++) {
		message += (char)payload[i];
	}

	Serial.println("[MQTT] Received message from topic: " + String(topic));

	JsonDocument doc;
	DeserializationError error = deserializeJson(doc, message);

	if (error) {
		Serial.println("[MQTT] Error JSON!");
		return;
	}

	// Shared attributes (firmware assigned to the device) are not RPC
	if (!String(topic).startsWith("v1/devices/me/rpc/request/")) {
		ota_on_attributes(doc);
		return;
	}

	String method = doc["method"].as<String>();

	// request id is the last part of the topic (".../request/1" -> "1")
	String topicStr	 = String(topic);
	String requestId = topicStr.substring(topicStr.lastIndexOf('/') + 1);

	String name;
	bool   isSet = method.startsWith("setState");
	bool   isGet = method.startsWith("getState");
	if (isSet || isGet) {
		name = method.substring(8);
	}

	if (name != "FAN" && name != "RELAY" && name != "RGB") {
		Serial.println("[MQTT] Unknown method: " + method);
		return;
	}

	if (isSet) {
		if (!doc["params"].is<bool>()) {
			Serial.println("[MQTT] params is not bool!");
			return;
		}
		setState(name, doc["params"].as<bool>());
	}

	// Reply so the switch widget knows the command succeeded
	String responseTopic = String(TOPIC_RPC_RESPONSE) + requestId;
	client.publish(responseTopic.c_str(), getState(name) ? "true" : "false");

	if (isSet) {
		publish_states();
	}
}

void reconnect() {
	while (!client.connected()) {
		Serial.print("[MQTT] Attempting to connect to Broker ");
		Serial.print(CORE_IOT_SERVER);
		Serial.print(":");
		Serial.print(CORE_IOT_PORT);
		Serial.println(" ...");

		String clientId = "ESP32_HEAR-";
		clientId += String(random(0xffff), HEX);

		// CoreIOT access token = MQTT username, no password
		if (client.connect(clientId.c_str(), CORE_IOT_TOKEN.c_str(), NULL)) {
			Serial.println(" Success !");
			client.subscribe(TOPIC_RPC_REQUEST);
			client.subscribe(TOPIC_ATTRIBUTES);
			client.subscribe("v1/devices/me/attributes/response/+");
			publish_states();
			ota_on_connect();
		}
		else {
			Serial.print("[MQTT] Failed, state = ");
			Serial.println(client.state());
			Serial.println(" Try again after 5s ...");
			delay(MQTT_RETRY_INTERVAL_MS);
		}
	}
}

void setup_mqtt() {
	Serial.println("[INIT] CoreIOT task created successfully.");
	client.setBufferSize(2048);
	client.setServer(CORE_IOT_SERVER.c_str(), CORE_IOT_PORT.toInt());
	client.setCallback(callback);
}

void publish_telemetry(float temp, float hum, float light) {
	if (!client.connected())
		return;

	StaticJsonDocument<320> doc;
	doc["temperature"] = temp;
	doc["humidity"]	   = hum;
	doc["light"]	   = light;
	if (anomaly_class >= 0) {
		doc["anomaly_class"] = (int)anomaly_class;
		doc["anomaly_label"] = anomaly_label(anomaly_class);
		doc["anomaly_conf"]	 = anomaly_conf;
	}

	String payload;
	serializeJson(doc, payload);
	client.publish(TOPIC_TELEMETRY, payload.c_str());

	if (IS_SHOW_PAYLOAD) {
		Serial.println("[MQTT] Send: " + payload);
	}
}

void mqtt_task(void *pvParameters) {
	Serial.println("[Task] Starting MQTT Task...");
	setup_mqtt();

	unsigned long		lastTelemetry = 0;
	const unsigned long INTERVAL	  = 5000;

	while (1) {
		if (!client.connected() && WiFi.status() == WL_CONNECTED) {
			reconnect();
		}

		client.loop();
		ota_loop();

		unsigned long now = millis();
		if (now - lastTelemetry >= INTERVAL) {
			lastTelemetry = now;

			float temp	= 0.0;
			float hum	= 0.0;
			float light = 0.0;

			if (xSemaphoreTake(xDHT20Semaphore, pdMS_TO_TICKS(10)) == pdTRUE) {
				temp = sensorData.temperature;
				hum	 = sensorData.humidity;
				xSemaphoreGive(xDHT20Semaphore);
			}

			if (xSemaphoreTake(xLightSemaphore, pdMS_TO_TICKS(10)) == pdTRUE) {
				light = sensorData.light;
				xSemaphoreGive(xLightSemaphore);
			}

			publish_telemetry(temp, hum, light);
			// Periodic firmware readback also reconciles on-board web controls.
			// Keep all PubSubClient calls on this task, not AsyncWebServer callbacks.
			publish_states();
		}

		vTaskDelay(pdMS_TO_TICKS(10));
	}
}
