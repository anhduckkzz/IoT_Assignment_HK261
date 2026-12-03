#include "ota.h"

#include <HTTPClient.h>
#include <PubSubClient.h>
#include <Preferences.h>
#include <Update.h>
#include <WiFiClientSecure.h>
#if ESP_ARDUINO_VERSION_MAJOR >= 3
#include <SHA2Builder.h>
#else
#include "mbedtls/sha256.h"
#endif

extern PubSubClient client;

// OTA protocol of ThingsBoard / CoreIOT:
//  - the package is assigned to the device (or its profile) on the server;
//  - the server pushes shared attributes fw_title, fw_version, fw_size, fw_checksum, fw_checksum_algorithm;
//  - the device downloads  /api/v1/<token>/firmware?title=..&version=..  and reports fw_state telemetry.

static const char *TOPIC_TELEMETRY_OTA	= "v1/devices/me/telemetry";
static const char *TOPIC_ATTR_REQUEST	= "v1/devices/me/attributes/request/1";
static const char *SHARED_KEYS			= "fw_title,fw_version,fw_size,fw_checksum,fw_checksum_algorithm";

static bool	  s_pending = false;
static String s_title, s_version, s_checksum, s_algorithm;
static size_t s_size = 0;

static void report(const char *state, const char *error = NULL) {
	StaticJsonDocument<192> doc;
	doc["fw_state"] = state;
	if (error != NULL) {
		doc["fw_error"] = error;
	}
	String payload;
	serializeJson(doc, payload);
	client.publish(TOPIC_TELEMETRY_OTA, payload.c_str());
	Serial.printf("[OTA] %s %s\n", state, error ? error : "");
}

static String toHex(const uint8_t *data, size_t len) {
	static const char *hex = "0123456789abcdef";
	String out;
	for (size_t i = 0; i < len; i++) {
		out += hex[data[i] >> 4];
		out += hex[data[i] & 0x0F];
	}
	return out;
}

void ota_on_connect() {
	// Running firmware
	StaticJsonDocument<128> doc;
	doc["current_fw_title"]	  = FW_TITLE;
	doc["current_fw_version"] = FW_VERSION;
	String payload;
	serializeJson(doc, payload);
	client.publish(TOPIC_TELEMETRY_OTA, payload.c_str());

	// Just rebooted after an update?
	Preferences prefs;
	prefs.begin("ota", false);
	String target = prefs.getString("target", "");
	if (target.length() > 0) {
		if (target == FW_VERSION) {
			report("UPDATED");
		}
		else {
			report("FAILED", "Version after reboot does not match the package");
		}
		prefs.remove("target");
	}
	prefs.end();

	// Ask for the shared attributes assigned to this device
	StaticJsonDocument<128> req;
	req["sharedKeys"] = SHARED_KEYS;
	String reqPayload;
	serializeJson(req, reqPayload);
	client.publish(TOPIC_ATTR_REQUEST, reqPayload.c_str());
}

void ota_on_attributes(JsonDocument &doc) {
	// Response to the request: {"shared": {...}}, update pushed by the server: {...}
	JsonVariant attrs = doc.as<JsonVariant>();
	if (doc["shared"].is<JsonObject>()) {
		attrs = doc["shared"];
	}

	if (!attrs["fw_title"].is<const char *>() || !attrs["fw_version"].is<const char *>()) {
		return;
	}

	const String title	 = attrs["fw_title"].as<String>();
	const String version = attrs["fw_version"].as<String>();

	if (title == FW_TITLE && version == FW_VERSION) {
		Serial.println("[OTA] Already running " + version);
		return;
	}

	s_title		= title;
	s_version	= version;
	s_size		= attrs["fw_size"] | 0;
	s_checksum	= attrs["fw_checksum"] | "";
	s_algorithm = attrs["fw_checksum_algorithm"] | "SHA256";
	s_pending	= true;

	Serial.printf("[OTA] New firmware offered: %s %s (%u bytes)\n", title.c_str(), version.c_str(), (unsigned)s_size);
}

static bool download_and_install(String &error) {
	// Hostname -> HTTPS (CoreIOT cloud), IP address -> plain HTTP on the ThingsBoard port 8080
	const bool isIp = CORE_IOT_SERVER.length() > 0 && isDigit(CORE_IOT_SERVER[CORE_IOT_SERVER.length() - 1]);

	String url = (isIp ? "http://" + CORE_IOT_SERVER + ":8080" : "https://" + CORE_IOT_SERVER);
	url += "/api/v1/" + CORE_IOT_TOKEN + "/firmware?title=" + s_title + "&version=" + s_version;

	WiFiClientSecure secure;
	WiFiClient		 plain;
	HTTPClient		 http;

	if (isIp) {
		http.begin(plain, url);
	}
	else {
		secure.setInsecure();
		http.begin(secure, url);
	}
	http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);

	const int code = http.GET();
	if (code != HTTP_CODE_OK) {
		error = "HTTP " + String(code);
		http.end();
		return false;
	}

	const size_t total = http.getSize();
	if (total == 0 || (s_size > 0 && total != s_size)) {
		error = "Wrong firmware size";
		http.end();
		return false;
	}

	if (!Update.begin(total)) {
		error = "Not enough space for the update";
		http.end();
		return false;
	}

#if ESP_ARDUINO_VERSION_MAJOR >= 3
	SHA256Builder sha;
	sha.begin();
#else
	mbedtls_sha256_context sha;
	mbedtls_sha256_init(&sha);
	mbedtls_sha256_starts(&sha, 0);
#endif

	WiFiClient *stream = http.getStreamPtr();
	uint8_t		buf[1024];
	size_t		written = 0;
	uint32_t	lastData = millis();

	while (written < total) {
		const size_t avail = stream->available();
		if (avail == 0) {
			if (millis() - lastData > 15000) {
				break;
			}
			vTaskDelay(pdMS_TO_TICKS(5));
			continue;
		}
		const size_t n = stream->readBytes(buf, min(avail, sizeof(buf)));
		if (Update.write(buf, n) != n) {
			break;
		}
#if ESP_ARDUINO_VERSION_MAJOR >= 3
		sha.add(buf, n);
#else
		mbedtls_sha256_update(&sha, buf, n);
#endif
		written += n;
		lastData = millis();
	}
	http.end();

	uint8_t hash[32];
#if ESP_ARDUINO_VERSION_MAJOR >= 3
	sha.calculate();
	sha.getBytes(hash);
#else
	mbedtls_sha256_finish(&sha, hash);
	mbedtls_sha256_free(&sha);
#endif

	if (written != total) {
		Update.abort();
		error = "Download interrupted";
		return false;
	}

	if (s_checksum.length() > 0 && s_algorithm.equalsIgnoreCase("SHA256") &&
		!s_checksum.equalsIgnoreCase(toHex(hash, sizeof(hash)))) {
		Update.abort();
		error = "Checksum mismatch";
		return false;
	}

	report("VERIFIED");
	report("UPDATING");

	if (!Update.end(true)) {
		error = "Update.end failed";
		return false;
	}
	return true;
}

void ota_loop() {
	if (!s_pending || !client.connected()) {
		return;
	}
	s_pending = false;

	report("DOWNLOADING");

	String error;
	if (!download_and_install(error)) {
		report("FAILED", error.c_str());
		return;
	}

	Preferences prefs;
	prefs.begin("ota", false);
	prefs.putString("target", s_version);
	prefs.end();

	report("DOWNLOADED");
	client.loop();
	delay(500);
	ESP.restart();
}
