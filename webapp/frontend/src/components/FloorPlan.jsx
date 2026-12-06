import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Droplets,
  Fan,
  Lightbulb,
  Monitor,
  RefreshCw,
  SunMedium,
  Thermometer,
  WifiOff,
} from 'lucide-react';
import {
  controlDeviceState,
  fetchRuntimeStatus,
  fetchLatestSensorData,
  getDeviceStatus,
  getSensorValue,
  subscribeLatestSensorData,
  sendRpcCommand,
} from '../services/api';

// Timestamp helper for click handlers (kept outside components for react-hooks/purity)
const nowMs = () => Date.now();

const TELEMETRY_STALE_MS = 30_000;
const COMMAND_CONFIRM_TIMEOUT_MS = 8_000;
const DEFAULT_DIMMABLE_ON_PERCENT = 50;
const FAN_ON_PERCENT = 100;

// Devices that exist on the Yolo UNO board (all of them sit on the same board).
// x / y are percentages of the floor plan image.
const markerDefinitions = [
  {
    id: 'lcd',
    name: 'LCD 16x2',
    type: 'display',
    room: 'Living Room',
    x: 33,
    y: 26,
    Icon: Monitor,
  },
  {
    id: 'temperature',
    name: 'Temperature (DHT20)',
    type: 'sensor',
    sensor: 'temperature',
    unit: 'C',
    room: 'Living Room',
    x: 40,
    y: 14,
    Icon: Thermometer,
  },
  {
    id: 'humidity',
    name: 'Humidity (DHT20)',
    type: 'sensor',
    sensor: 'humidity',
    unit: '%',
    room: 'Living Room',
    x: 46,
    y: 14,
    Icon: Droplets,
  },
  {
    id: 'light',
    name: 'Light sensor',
    type: 'sensor',
    sensor: 'light',
    unit: '%',
    room: 'Living Room',
    x: 52,
    y: 14,
    Icon: SunMedium,
  },
  {
    id: 'neo_led',
    name: 'RGB LED',
    type: 'light',
    room: 'Living Room',
    x: 42,
    y: 30,
    target: 'neo_led',
    Icon: Lightbulb,
  },
  {
    id: 'Fan',
    name: 'Mini Fan',
    type: 'fan',
    room: 'Living Room',
    x: 60,
    y: 52,
    target: 'mini_fan',
    Icon: Fan,
  },
];

// ---- LCD 16x2: same pages and wording as firmware/src/LCD_display.cpp ----
const LCD_PAGE_MS = 3000;

const lcdEnvStatus = (t, h, light, cls) => {
  if (t === null || h === null) return 'SENSOR ERR';
  if (cls === 1) return 'FIRE ALERT!';
  if (cls === 2) return 'SENSOR FAULT';
  if (t >= 35 || h >= 85) return 'WARNING!';
  if (t >= 30) return 'HOT';
  if (t < 20) return 'COLD';
  if (h >= 80) return 'HUMID';
  if (light !== null && light < 10) return 'DARK';
  return 'COMFORT';
};

const numOrNull = (value) => {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
};

const buildLcdPages = (telemetry, online) => {
  const t = numOrNull(getSensorValue(telemetry, 'temperature'));
  const h = numOrNull(getSensorValue(telemetry, 'humidity'));
  const light = numOrNull(getSensorValue(telemetry, 'light'));
  const tinyml = telemetry?.sensors?.tinyml ?? {};
  const cls = numOrNull(tinyml.class);
  const conf = numOrNull(tinyml.confidence);
  const fanOn = getDeviceStatus(telemetry, 'mini_fan') === true;
  const rgbOn = getDeviceStatus(telemetry, 'neo_led') === true;
  const net = telemetry?.network ?? {};
  const wifiOk = typeof net.wifi_connected === 'boolean' ? net.wifi_connected : online;
  const cloudOk = typeof net.mqtt_connected === 'boolean' ? net.mqtt_connected : online;

  const env = [
    `T:${t === null ? ' -- ' : t.toFixed(1).padStart(4)}C H:${h === null ? '--' : h.toFixed(0).padStart(2)}%`,
    `L:${light === null ? '---' : light.toFixed(0).padStart(3)}% ${lcdEnvStatus(t, h, light, cls)}`,
  ];
  const devices = [
    `FAN:${fanOn ? 'ON ' : 'OFF'} RGB:${rgbOn ? 'ON' : 'OFF'}`,
    `FanPWR:${String(fanOn ? 100 : 0).padStart(3)}%`,
  ];
  const ai =
    cls === null
      ? ['AI: warming up', 'TinyML on-board']
      : [`AI:${tinyml.label ?? ['normal', 'heat_fire', 'sensor_fault'][cls] ?? 'unknown'}`, `Conf: ${((conf ?? 0) * 100).toFixed(0).padStart(3)}%`];
  const link = [`WiFi:${wifiOk ? 'OK' : '--'} Cloud:${cloudOk ? 'OK' : '--'}`, 'HEAR FW'];

  return [env, devices, ai, link].map(([a, b]) => [a.slice(0, 16).padEnd(16), b.slice(0, 16).padEnd(16)]);
};

const boolLabel = (value) => {
  if (value === true) return 'ON';
  if (value === false) return 'OFF';
  return 'UNKNOWN';
};

const formatNumber = (value) => {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return 'UNKNOWN';
  return Number(value).toFixed(Number.isInteger(Number(value)) ? 0 : 1);
};

const clampPercent = (value) => Math.max(0, Math.min(100, Math.round(value)));

const getDimmablePercent = (telemetry, marker) => {
  if (!marker?.target) return 0;
  if (marker.status === false) return 0;
  const device = telemetry?.devices?.[marker.target] ?? {};
  const speed = Number(device.speed);
  const brightness = Number(device.brightness);

  if (marker.target === 'mini_fan' && Number.isFinite(speed)) {
    return clampPercent((speed / 1023) * 100);
  }
  if (['neo_led', 'ws2812'].includes(marker.target) && Number.isFinite(brightness)) {
    return clampPercent((brightness / 255) * 100);
  }
  if (marker.status === true) {
    return marker.target === 'mini_fan' ? FAN_ON_PERCENT : DEFAULT_DIMMABLE_ON_PERCENT;
  }
  return 0;
};

const toTimeMs = (value) => {
  if (!value) return 0;
  if (typeof value === 'number') return value;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : 0;
};

const buildMarkers = (telemetry) =>
  markerDefinitions.map((definition) => {
    if (definition.type === 'display') {
      return {
        ...definition,
        lcdPages: buildLcdPages(telemetry, true),
      };
    }

    if (definition.type === 'sensor') {
      return {
        ...definition,
        value: getSensorValue(telemetry, definition.sensor),
      };
    }

    return {
      ...definition,
      status: getDeviceStatus(telemetry, definition.target),
    };
  });

const getMarkerLabel = (marker) => {
  if (marker.type === 'display') {
    return (marker.lcdPages?.[0] ?? []).join(' | ').trim();
  }
  if (marker.type === 'sensor') {
    return `${formatNumber(marker.value)} ${marker.unit}`;
  }
  return boolLabel(marker.status);
};

function DeviceMarker({ marker, selected, stale, pending, intensity, onLeftClick, onRightClick }) {
  const isSensor = marker.type === 'sensor';
  const isDisplay = marker.type === 'display';
  const isOn = marker.status === true;
  const isLit = intensity > 0;
  const Icon = marker.Icon;

  const handleContextMenu = (e) => {
    e.preventDefault();
    onRightClick?.();
  };

  return (
    <button
      type="button"
      onClick={onLeftClick}
      onContextMenu={handleContextMenu}
      title={`${marker.name} - ${getMarkerLabel(marker)}`}
      style={{
        ...styles.marker,
        left: `${marker.x}%`,
        top: `${marker.y}%`,
        width: selected ? 'clamp(40px, 8vw, 58px)' : 'clamp(34px, 7vw, 48px)',
        height: selected ? 'clamp(40px, 8vw, 58px)' : 'clamp(34px, 7vw, 48px)',
        border: selected ? '3px solid #DF6D14' : '2px solid white',
        background: isSensor
          ? 'rgba(66, 122, 181, 0.95)'
          : isDisplay
            ? 'rgba(15, 118, 110, 0.96)'
          : isLit
            ? 'rgba(58, 125, 68, 0.96)'
            : isOn
              ? 'rgba(58, 125, 68, 0.96)'
              : 'rgba(107, 114, 128, 0.9)',
        color: isSensor || isDisplay || isOn || isLit ? '#ffffff' : 'white',
        opacity: stale ? 0.65 : 1,
        boxShadow: isOn || isLit
          ? '0 0 28px rgba(58, 125, 68, 0.96), 0 8px 20px rgba(0,0,0,0.35)'
          : '0 8px 20px rgba(0,0,0,0.35)',
      }}
    >
      <Icon size={22} strokeWidth={2.2} />
      {pending && <span style={styles.pendingDot} />}
    </button>
  );
}

function LightGlow({ marker, stale }) {
  if (marker.type !== 'light' || marker.status !== true || stale) return null;

  return (
    <div
      style={{
        ...styles.glow,
        left: `${marker.x}%`,
        top: `${marker.y}%`,
        width: 'clamp(120px, 34vw, 220px)',
        height: 'clamp(120px, 34vw, 220px)',
      }}
    />
  );
}

function LcdPreview({ telemetry, online }) {
  const [page, setPage] = useState(0);
  const pages = useMemo(() => buildLcdPages(telemetry, online), [telemetry, online]);

  useEffect(() => {
    const timer = window.setInterval(() => setPage((p) => (p + 1) % 4), LCD_PAGE_MS);
    return () => window.clearInterval(timer);
  }, []);

  const [line0, line1] = pages[page];
  return (
    <div style={styles.lcdBox}>
      <div style={styles.lcdScreen}>
        <div>{line0}</div>
        <div>{line1}</div>
      </div>
      <div style={styles.lcdDots}>
        {pages.map((_, i) => (
          <span key={i} style={{ ...styles.lcdDot, opacity: i === page ? 1 : 0.25 }} />
        ))}
      </div>
      <p style={{ ...styles.muted, fontSize: 12, marginTop: 8 }}>
        Preview of the board LCD, rebuilt from live telemetry. Pages rotate every {LCD_PAGE_MS / 1000}s:
        environment, devices, AI, link.
      </p>
    </div>
  );
}

function Notice({ tone = 'info', children }) {
  if (!children) return null;
  return (
    <div
      style={{
        ...styles.notice,
        borderColor: tone === 'error' ? '#DF6D14' : '#3A7D44',
        background: tone === 'error' ? '#FED7AA' : '#E8F5E9',
        color: tone === 'error' ? '#DF6D14' : '#3A7D44',
      }}
    >
      <AlertTriangle size={18} />
      <span>{children}</span>
    </div>
  );
}

function DevicePanel({
  marker,
  telemetry,
  stale,
  runtimeAvailable,
  pendingCommand,
  onToggle,
  onSliderChange,
  onChangeIntensity,
}) {
  const [sliderValue, setSliderValue] = useState(0);

  useEffect(() => {
    setSliderValue(getDimmablePercent(telemetry, marker));
  }, [marker, telemetry]);
  
  if (!telemetry) {
    return (
      <div style={styles.panel}>
        <h3 style={styles.panelTitle}>Digital Twin Offline</h3>
        <p style={styles.muted}>No telemetry has been received from MQTT.</p>
      </div>
    );
  }

  if (!marker) {
    return (
      <div style={styles.panel}>
        <h3 style={styles.panelTitle}>Smart Home Twin</h3>
        <p style={styles.muted}>Select a live marker to inspect MQTT state.</p>
      </div>
    );
  }

  const isControllable = marker.target;
  // Board actuators are on/off only (setStateRGB / setStateFAN)
  const isDimmable = false;
  const mode = telemetry.mode || 'unknown';
  const controlDisabled = stale || !runtimeAvailable;
  const pendingThisMarker = pendingCommand?.id === marker.id;

  const handleSliderChange = (e) => {
    const newValue = parseInt(e.target.value);
    setSliderValue(newValue);
    onSliderChange?.(marker.id, newValue);
  };

  const handleSliderRelease = () => {
    const intensityPercent = sliderValue;

    // If setting intensity to 0%, turn off the device
    if (intensityPercent === 0 && marker.status === true) {
      onToggle(marker);
      return;
    }

    if (!onChangeIntensity) return;

    let rpcMethod = '';
    let pwmValue = 0;

    if (marker.target === 'main_led') {
      // main_led không hỗ trợ brightness, chỉ on/off
      return;
    } else if (marker.target === 'neo_led') {
      rpcMethod = 'setStripBrightness';
      pwmValue = Math.round((intensityPercent / 100) * 255);
    } else if (marker.target === 'ws2812') {
      rpcMethod = 'setWS2812Brightness';
      pwmValue = Math.round((intensityPercent / 100) * 255);
    } else if (marker.target === 'mini_fan') {
      rpcMethod = 'setFanSpeed';
      pwmValue = Math.round((intensityPercent / 100) * 1023);
    }

    if (rpcMethod) {
      onChangeIntensity(marker.target, intensityPercent, pwmValue, rpcMethod);
    }
  };

  const Icon = marker.Icon;
  const isLit = isDimmable && sliderValue > 0;

  return (
    <div style={styles.panel}>
      <div style={styles.panelHeader}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              width: 40,
              height: 40,
              borderRadius: 8,
              background: isLit ? 'rgba(255, 193, 7, 0.15)' : 'rgba(203, 213, 225, 0.3)',
              transition: 'all 200ms ease',
            }}
          >
            <Icon
              size={22}
              strokeWidth={2}
              style={{
                color: isLit ? '#ffc107' : '#64748b',
                transition: 'all 200ms ease',
                filter: isLit ? 'drop-shadow(0 0 8px rgba(255, 193, 7, 0.6))' : 'none',
              }}
            />
          </div>
          <div>
            <h3 style={styles.panelTitle}>{marker.name}</h3>
            <p style={styles.muted}>{marker.room}</p>
          </div>
        </div>
        <span style={styles.modeBadge}>{mode.toUpperCase()}</span>
      </div>

      <p style={styles.row}>
        <b>Type:</b> {marker.type}
      </p>
      <p style={styles.row}>
        <b>Updated:</b>{' '}
        {telemetry.updatedAt ? new Date(telemetry.updatedAt).toLocaleTimeString() : 'unknown'}
      </p>

      {marker.type === 'display' && <LcdPreview telemetry={telemetry} online={!stale} />}

      {isControllable && isDimmable ? (
        <div style={styles.sliderContainer}>
          <div style={styles.sliderHeader}>
            <span style={styles.sliderValue}>{sliderValue}%</span>
          </div>
          <input
            type="range"
            min="0"
            max="100"
            value={sliderValue}
            disabled={controlDisabled}
            onChange={handleSliderChange}
            onMouseUp={handleSliderRelease}
            onTouchEnd={handleSliderRelease}
            style={{
              ...styles.slider,
              background: `linear-gradient(to right, #3A7D44 ${sliderValue}%, #cbd5e1 ${sliderValue}%)`,
            }}
          />
        </div>
      ) : isControllable ? (
        <button
          type="button"
          style={{
            ...styles.primaryButton,
            opacity: controlDisabled || pendingThisMarker ? 0.55 : 1,
          }}
          onClick={() => onToggle(marker)}
          disabled={controlDisabled || pendingThisMarker}
        >
          {pendingThisMarker ? (
            <RefreshCw size={16} style={styles.spinIcon} />
          ) : (
            null
          )}
          Set {marker.status === true ? 'OFF' : 'ON'}
        </button>
      ) : null}
    </div>
  );
}

export default function FloorPlan() {
  const [telemetry, setTelemetry] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [notice, setNotice] = useState('');
  const [noticeTone, setNoticeTone] = useState('info');
  const [pendingCommand, setPendingCommand] = useState(null);
  const [now, setNow] = useState(0);
  const [runtimeError, setRuntimeError] = useState('');
  const [deviceIntensity, setDeviceIntensity] = useState({});
  const pendingCommandRef = useRef(null);

  const setPending = useCallback((value) => {
    pendingCommandRef.current = value;
    setPendingCommand(value);
  }, []);

  const handleTelemetry = useCallback((next) => {
    setTelemetry(next);
    setNotice('');
    const current = pendingCommandRef.current;
    if (!current) return;

    const marker = buildMarkers(next).find((item) => item.id === current.id);
    if (marker && marker.status === current.expectedState) {
      setPending(null);
      setNotice(`${marker.name} confirmed ${boolLabel(marker.status)} from telemetry.`);
      setNoticeTone('info');
    }
  }, [setPending]);

  useEffect(() => {
    let cancelled = false;
    let unsubscribe = null;

    const load = async () => {
      try {
        const latest = await fetchLatestSensorData();
        if (!cancelled) {
          handleTelemetry(latest);
        }
      } catch (error) {
        if (!cancelled) {
          setNotice(error.message || 'Unable to receive MQTT telemetry.');
          setNoticeTone('error');
        }
      }

      try {
        unsubscribe = subscribeLatestSensorData({
          onData: (next) => {
            handleTelemetry(next);
          },
          onError: () => {
            setNotice('Telemetry stream disconnected. Waiting for MQTT data.');
            setNoticeTone('error');
          },
        });
      } catch (error) {
        setNotice(error.message || 'Unable to open telemetry stream.');
        setNoticeTone('error');
      }
    };

    load();

    return () => {
      cancelled = true;
      unsubscribe?.();
    };
  }, [handleTelemetry]);

  useEffect(() => {
    const interval = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(interval);
  }, []);

  useEffect(() => {
    let cancelled = false;

    const checkRuntime = async () => {
      try {
        await fetchRuntimeStatus();
        if (!cancelled) setRuntimeError('');
      } catch (error) {
        if (!cancelled) {
          setRuntimeError(
            `${error.message || 'HEAR dashboard API is unavailable'} Start backend\\HEAR\\api_server.py for MQTT controls and assistant commands.`,
          );
        }
      }
    };

    checkRuntime();
    const interval = window.setInterval(checkRuntime, 10000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, []);

  const markers = useMemo(() => buildMarkers(telemetry), [telemetry]);
  const selectedMarker = useMemo(
    () => markers.find((marker) => marker.id === selectedId),
    [markers, selectedId],
  );
  const updatedAtMs = toTimeMs(telemetry?.updatedAt || telemetry?.last_seen_at);
  const stale = !telemetry || !updatedAtMs || now - updatedAtMs > TELEMETRY_STALE_MS;

  const toggleDevice = async (marker) => {
    if (runtimeError) {
      setNotice(runtimeError);
      setNoticeTone('error');
      return;
    }

    const expectedState = marker.status !== true;
    const pending = {
      id: marker.id,
      expectedState,
      startedAt: nowMs(),
    };
    setPending(pending);
    setNotice(`Sending MQTT command for ${marker.name}...`);
    setNoticeTone('info');

    window.setTimeout(() => {
      const current = pendingCommandRef.current;
      if (current?.id !== pending.id || current?.startedAt !== pending.startedAt) return;
      setPending(null);
      setNotice('MQTT command was sent, but telemetry did not confirm the requested state.');
      setNoticeTone('error');
    }, COMMAND_CONFIRM_TIMEOUT_MS);

    try {
      await controlDeviceState(marker.target, expectedState);
    } catch (error) {
      setPending(null);
      setNotice(error.message || `Failed to control ${marker.name}.`);
      setNoticeTone('error');
    }
  };

  const handleIntensityChange = async (deviceId, percentValue, pwmValue, rpcMethod) => {
    if (!rpcMethod) return;
    try {
      await sendRpcCommand(rpcMethod, pwmValue);
      setNotice(`${deviceId} intensity set to ${percentValue}%.`);
      setNoticeTone('info');
    } catch (error) {
      setNotice(error.message || `Failed to adjust ${deviceId} intensity.`);
      setNoticeTone('error');
    }
  };

  const visibleNotice = stale
    ? 'Telemetry is stale or unavailable. Controls are disabled until MQTT data resumes.'
    : runtimeError || notice;
  const visibleNoticeTone = stale || runtimeError ? 'error' : noticeTone;

  return (
    <>
      <style>{`
        input[type="range"] {
          appearance: none !important;
          -webkit-appearance: none !important;
          -moz-appearance: none !important;
        }
        input[type="range"]::-webkit-slider-thumb {
          appearance: none !important;
          -webkit-appearance: none !important;
          width: 18px !important;
          height: 18px !important;
          border-radius: 50% !important;
          background-color: #3A7D44 !important;
          cursor: pointer !important;
          border: none !important;
          box-shadow: 0 2px 4px rgba(0,0,0,0.2) !important;
        }
        input[type="range"]::-moz-range-thumb {
          width: 18px !important;
          height: 18px !important;
          border-radius: 50% !important;
          background-color: #3A7D44 !important;
          cursor: pointer !important;
          border: none !important;
          box-shadow: 0 2px 4px rgba(0,0,0,0.2) !important;
        }
      `}</style>
      <div className={`grid min-h-screen w-full gap-4 bg-background p-3 sm:p-4 lg:gap-5 lg:p-6 ${selectedMarker ? 'grid-cols-1 lg:grid-cols-[minmax(0,1fr)_250px]' : 'grid-cols-1'}`}>
      <div className="min-w-0">
        <Notice tone={visibleNoticeTone}>{visibleNotice}</Notice>

        <div className="relative mx-auto w-full max-w-[1100px] overflow-hidden rounded-lg bg-white shadow-[0_14px_44px_rgba(15,23,42,0.16)] lg:shadow-[0_20px_60px_rgba(15,23,42,0.18)]">
          <img
            src="/floor plan.png"
            alt="Smart home floor plan"
            style={styles.floorImage}
            draggable={false}
            onError={(event) => {
              event.currentTarget.src = '/floorplan.png';
            }}
          />

          {telemetry &&
            markers.map((marker) => (
              <LightGlow key={`glow-${marker.id}`} marker={marker} stale={stale} />
            ))}

          {telemetry &&
            markers.map((marker) => (
              <DeviceMarker
                key={marker.id}
                marker={marker}
                selected={marker.id === selectedMarker?.id}
                stale={stale}
                pending={pendingCommand?.id === marker.id}
                intensity={deviceIntensity[marker.id] ?? 0}
                onLeftClick={() =>
                  marker.target
                    ? toggleDevice(marker)
                    : setSelectedId(selectedId === marker.id ? null : marker.id)
                }
                onRightClick={() => setSelectedId(selectedId === marker.id ? null : marker.id)}
              />
            ))}

          {!telemetry && (
            <div style={styles.noDataOverlay}>
              <WifiOff size={34} />
              <span>No MQTT telemetry</span>
            </div>
          )}
        </div>
      </div>

      {selectedMarker && (
        <DevicePanel
          marker={selectedMarker}
          telemetry={telemetry}
          stale={stale}
          runtimeAvailable={!runtimeError}
          pendingCommand={pendingCommand}
          onToggle={toggleDevice}
          onSliderChange={(deviceId, value) => setDeviceIntensity(prev => ({ ...prev, [deviceId]: value }))}
          onChangeIntensity={handleIntensityChange}
        />
      )}
    </div>
    </>
  );
}

const styles = {
  page: {
    width: '100%',
    minHeight: '100vh',
    background: '#F8F5E9',
    display: 'grid',
    gridTemplateColumns: 'minmax(640px, 1fr) 340px',
    gap: 20,
    padding: 24,
    boxSizing: 'border-box',
    fontFamily: 'system-ui, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif',
  },
  mainColumn: {
    minWidth: 0,
  },
  floorWrapper: {
    position: 'relative',
    width: '100%',
    maxWidth: 1100,
    margin: '0 auto',
    background: 'white',
    borderRadius: 8,
    overflow: 'hidden',
    boxShadow: '0 20px 60px rgba(15, 23, 42, 0.18)',
  },
  floorImage: {
    width: '100%',
    display: 'block',
    userSelect: 'none',
  },
  marker: {
    position: 'absolute',
    transform: 'translate(-50%, -50%)',
    borderRadius: '999px',
    cursor: 'pointer',
    zIndex: 5,
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    transition: 'all 160ms ease',
  },
  pendingDot: {
    position: 'absolute',
    right: 2,
    top: 2,
    width: 11,
    height: 11,
    borderRadius: '999px',
    background: '#3A7D44',
    border: '2px solid white',
  },
  glow: {
    position: 'absolute',
    transform: 'translate(-50%, -50%)',
    width: 220,
    height: 220,
    borderRadius: '999px',
    background:
      'radial-gradient(circle, rgba(223,109,20,0.55) 0%, rgba(223,109,20,0.22) 35%, rgba(223,109,20,0) 70%)',
    pointerEvents: 'none',
    zIndex: 2,
  },
  panel: {
    background: 'white',
    borderRadius: 8,
    padding: 18,
    boxShadow: '0 20px 60px rgba(15, 23, 42, 0.14)',
    alignSelf: 'start',
  },
  panelHeader: {
    display: 'flex',
    justifyContent: 'space-between',
    gap: 12,
    alignItems: 'flex-start',
    marginBottom: 12,
  },
  panelTitle: {
    margin: '0 0 4px',
    fontSize: 20,
  },
  muted: {
    color: '#64748b',
    lineHeight: 1.5,
    margin: 0,
  },
  row: {
    margin: '8px 0',
    color: '#334155',
  },
  modeBadge: {
    borderRadius: 999,
    padding: '5px 9px',
    background: '#E8F5E9',
    color: '#3A7D44',
    fontSize: 12,
    fontWeight: 800,
  },
  primaryButton: {
    width: '100%',
    marginTop: 12,
    padding: '11px 12px',
    border: 'none',
    borderRadius: 8,
    background: '#3A7D44',
    color: 'white',
    fontWeight: 700,
    cursor: 'pointer',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
  },
  secondaryButton: {
    padding: '10px 12px',
    border: 'none',
    borderRadius: 8,
    background: '#0f172a',
    color: 'white',
    fontWeight: 700,
    cursor: 'pointer',
  },
  notice: {
    display: 'flex',
    alignItems: 'center',
    gap: 8,
    border: '1px solid',
    borderRadius: 8,
    padding: '10px 12px',
    marginBottom: 12,
    fontSize: 14,
  },
  statusBar: {
    display: 'flex',
    alignItems: 'center',
    flexWrap: 'wrap',
    gap: 10,
    marginBottom: 12,
  },
  statusItem: {
    display: 'inline-flex',
    alignItems: 'center',
    gap: 6,
    padding: '7px 10px',
    borderRadius: 8,
    background: 'white',
    color: '#334155',
    fontSize: 13,
    boxShadow: '0 6px 16px rgba(15, 23, 42, 0.08)',
  },
  noDataOverlay: {
    position: 'absolute',
    inset: 0,
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 10,
    background: 'rgba(248, 250, 252, 0.88)',
    color: '#334155',
    fontWeight: 800,
    zIndex: 10,
  },
  lcdBox: {
    marginTop: 12,
  },
  lcdScreen: {
    background: '#9bc53d',
    color: '#1f2d0a',
    fontFamily: "'Courier New', Consolas, monospace",
    fontSize: 17,
    lineHeight: 1.5,
    letterSpacing: 1,
    whiteSpace: 'pre',
    padding: '10px 12px',
    borderRadius: 6,
    border: '4px solid #334155',
    boxShadow: 'inset 0 0 12px rgba(0,0,0,0.25)',
    overflow: 'hidden',
  },
  lcdDots: {
    display: 'flex',
    gap: 6,
    justifyContent: 'center',
    marginTop: 8,
  },
  lcdDot: {
    width: 8,
    height: 8,
    borderRadius: 999,
    background: '#334155',
  },
  spinIcon: {
    animation: 'spin 1s linear infinite',
  },
  sliderContainer: {
    marginTop: 12,
    padding: '12px',
    borderRadius: 8,
    background: '#f1f5f9',
    border: '1px solid #e2e8f0',
  },
  sliderHeader: {
    display: 'flex',
    justifyContent: 'flex-end',
    alignItems: 'center',
    marginBottom: 8,
  },
  sliderLabel: {
    fontSize: 12,
    fontWeight: 700,
    color: '#334155',
    textTransform: 'uppercase',
    letterSpacing: '0.5px',
  },
  sliderValue: {
    fontSize: 13,
    fontWeight: 700,
    color: '#3A7D44',
  },
  slider: {
    width: '100%',
    height: 6,
    borderRadius: 4,
    border: 'none',
    outline: 'none',
    cursor: 'pointer',
    appearance: 'none',
    WebkitAppearance: 'none',
  },
};
