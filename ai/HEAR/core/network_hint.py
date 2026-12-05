"""What the board config portal (http://192.168.4.1) needs from this laptop.

While the laptop is joined to the board's own WiFi (HEAR-Board-Config) it has no home network
any more, so the last real WiFi (SSID + IPv4) is remembered while HEAR runs and served to the portal.
The device token is read from coreiot/.env and only given to the portal origin (see api_server).
"""

from __future__ import annotations

import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from dotenv import dotenv_values

AP_SSID = "HEAR-Board-Config"
AP_PREFIX = "192.168.4."
_ROOT = Path(__file__).resolve().parents[3]


def _wifi_ssid() -> str:
	try:
		if sys.platform == "win32":
			out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True, timeout=5).stdout
			m = re.search(r"^\s*SSID\s*:\s*(.+?)\s*$", out, re.M)
			return m.group(1) if m else ""
		if sys.platform.startswith("linux"):
			out = subprocess.run(["nmcli", "-t", "-f", "active,ssid", "dev", "wifi"], capture_output=True, text=True, timeout=5).stdout
			for line in out.splitlines():
				if line.startswith("yes:"):
					return line[4:]
	except Exception:  # noqa: BLE001
		pass
	return ""


def _wifi_ipv4() -> str:
	"""IPv4 of the WiFi adapter (not WSL, Tailscale or other virtual adapters)."""
	try:
		import psutil

		for name, addrs in psutil.net_if_addrs().items():
			if re.search(r"wi-?fi|wlan|wireless", name, re.I) and "virtual" not in name.lower():
				for a in addrs:
					if a.family == socket.AF_INET and not a.address.startswith("169.254."):
						return a.address
	except Exception:  # noqa: BLE001
		pass
	try:  # fallback: address used to reach a private LAN address
		s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
		s.connect(("10.255.255.255", 1))
		ip = s.getsockname()[0]
		s.close()
		return ip
	except Exception:  # noqa: BLE001
		return ""


class NetworkHint:
	def __init__(self) -> None:
		self.ssid = ""
		self.ip = ""
		self.updated_at = 0.0
		self._stop = threading.Event()

	def start(self) -> None:
		threading.Thread(target=self._run, name="hear-network-hint", daemon=True).start()

	def stop(self) -> None:
		self._stop.set()

	def _run(self) -> None:
		while not self._stop.is_set():
			ssid, ip = _wifi_ssid(), _wifi_ipv4()
			# keep the last real network while the laptop is on the board's config AP
			if ssid and ssid != AP_SSID and ip and not ip.startswith(AP_PREFIX):
				self.ssid, self.ip, self.updated_at = ssid, ip, time.time()
			self._stop.wait(5)

	@staticmethod
	def token() -> str:
		return str(dotenv_values(_ROOT / "coreiot" / ".env").get("COREIOT_TOKEN") or "").strip()

	def hint(self, port: int) -> dict:
		return {
			"ok": bool(self.ip),
			"ssid": self.ssid,
			"ip": self.ip,
			"port": port,
			"token": self.token(),
			"age_s": round(time.time() - self.updated_at) if self.updated_at else None,
		}
