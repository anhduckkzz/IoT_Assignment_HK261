let websocket;
let reconnectTimer;
let statusTimer;
let controlTimer;
let pendingControl;

const gateway = getWebSocketGateway();
const statusEl = document.getElementById("connection-status");

const CONFIG_ALIASES = {
	wifi_ssid: ["wifi_ssid", "ssid", "WIFI_SSID"],
	wifi_pass: ["wifi_pass", "password", "WIFI_PASS"],
	mqtt_broker: ["mqtt_broker", "mqtt_server", "broker", "CORE_IOT_SERVER"],
	mqtt_port: ["mqtt_port", "port", "CORE_IOT_PORT"],
	sys_token: ["sys_token", "token", "coreIOT_Token", "CORE_IOT_TOKEN"],
};

document.addEventListener("DOMContentLoaded", () => {
	document.querySelectorAll("[data-target]").forEach(button => {
		button.disabled = true;
		button.addEventListener("click", () => {
			const requestId = `${Date.now()}-${Math.random().toString(16).slice(2)}`;
			const command = {type: "set_local_state", target: button.dataset.target, state: button.dataset.state === "true", request_id: requestId};
			if (pendingControl || !sendPayload(command)) return;
			pendingControl = command;
			setControlsEnabled(false);
			document.getElementById("control-result").textContent = "Waiting for firmware acknowledgement…";
			controlTimer = setTimeout(() => finishControl("Timeout: device state is unknown."), 3000);
		});
	});
	const configForm = document.getElementById("configForm");
	if (configForm) {
		configForm.addEventListener("submit", function (event) {
			event.preventDefault();

			const configValues = Object.fromEntries(new FormData(event.target).entries());
			if (configValues.mqtt_port) {
				configValues.mqtt_port = Number(configValues.mqtt_port);
			}

			const payload = {
				type: "setting",
				page: "setting",
				value: configValues,
			};

			if (sendPayload(payload)) {
				alert("Configuration sent. Device will save and restart.");
			} else {
				alert("Disconnected. Configuration was not sent.");
			}
		});
	}

	initWebSocket();
});

function getWebSocketGateway() {
	if (!window.location.host) return null;

	const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
	return `${protocol}//${window.location.host}/ws`;
}

function setConnectionStatus(text, state) {
	if (!statusEl) return;
	statusEl.textContent = text;
	statusEl.className = `status ${state}`;
}

function sendPayload(payload) {
	if (websocket && websocket.readyState === WebSocket.OPEN) {
		websocket.send(JSON.stringify(payload));
		return true;
	}

	return false;
}

function initWebSocket() {
	if (!gateway) {
		setConnectionStatus("Offline (Local Preview)", "disconnected");
		return;
	}

	clearTimeout(reconnectTimer);
	websocket = new WebSocket(gateway);

	websocket.onopen = () => {
		setConnectionStatus("Device Connected", "connected");
		setControlsEnabled(true);
		sendPayload({type: "get_status"});
		clearInterval(statusTimer);
		statusTimer = setInterval(() => sendPayload({type: "get_status"}), 1000);
	};

	websocket.onclose = () => {
		clearInterval(statusTimer);
		finishControl("Disconnected: device state is unknown.");
		setControlsEnabled(false);
		["temperature", "humidity", "light", "state-fan", "state-relay", "state-rgb"].forEach(id => document.getElementById(id).textContent = "Unknown");
		setConnectionStatus("Offline (Test Mode)", "disconnected");
		reconnectTimer = setTimeout(initWebSocket, 3000);
	};

	websocket.onerror = () => {
		setConnectionStatus("Connection Error", "disconnected");
	};

	websocket.onmessage = onMessage;
}

function onMessage(event) {
	try {
		const data = JSON.parse(event.data);
		if (data.type === "local_status") {
			["temperature", "humidity", "light"].forEach(id => document.getElementById(id).textContent = typeof data[id] === "number" ? data[id].toFixed(1) : "Unknown");
			["fan", "relay", "rgb"].forEach(id => document.getElementById(`state-${id}`).textContent = typeof data[id] === "boolean" ? (data[id] ? "On" : "Off") : "Unknown");
		}
		if (data.type === "control_ack" && pendingControl && data.request_id === pendingControl.request_id) {
			const matches = data.ok === true && data.target === pendingControl.target && data.state === pendingControl.state && data.confirmation === "firmware_state_only";
			finishControl(matches ? "Firmware state acknowledged; physical actuation has not been verified." : "Control failed or mismatched acknowledgement; state is unknown.");
		}

		if (data.type === "sys_info" || data.type === "settings" || data.page === "setting") {
			populateForm(data.value || data);
		}
	} catch (error) {
		console.error("[BoardHost] JSON parse error:", error);
	}
}

function setControlsEnabled(enabled) {
	document.querySelectorAll("[data-target]").forEach(button => button.disabled = !enabled);
}

function finishControl(message) {
	clearTimeout(controlTimer);
	pendingControl = null;
	document.getElementById("control-result").textContent = message;
	setControlsEnabled(Boolean(websocket && websocket.readyState === WebSocket.OPEN));
}

function populateForm(source) {
	Object.entries(CONFIG_ALIASES).forEach(([inputId, aliases]) => {
		const input = document.getElementById(inputId);
		if (!input) return;

		for (const alias of aliases) {
			const value = valueAtPath(source, alias);
			if (value !== undefined && value !== null) {
				input.value = value;
				return;
			}
		}
	});
}

function valueAtPath(source, path) {
	if (!source || !path) return undefined;

	return path.split(".").reduce((current, key) => {
		if (current && Object.prototype.hasOwnProperty.call(current, key)) {
			return current[key];
		}
		return undefined;
	}, source);
}
