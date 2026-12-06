import React from 'react';
import { Monitor } from 'lucide-react';
import { getDeviceStatus, getSensorValue } from '../../services/api';

// Mirror of the board's 16x2 I2C LCD (firmware/src/LCD_display.cpp).
// The board rotates 4 pages every few seconds; here all 4 are shown at once,
// built with the same text layout, from the telemetry HEAR receives.

const LCD_COLS = 16;
const FAN_PWM_MAX = 1023;

const toNumber = (value) => {
  if (value === null || value === undefined || value === '') return NaN;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : NaN;
};

// printf("%<width>.<decimals>f"), with "--" when there is no value
const fmt = (value, width, decimals) => {
  const text = Number.isFinite(value) ? value.toFixed(decimals) : '--';
  return text.padStart(width, ' ');
};

const line = (text) => text.slice(0, LCD_COLS).padEnd(LCD_COLS, ' ');

// Same rules as env_status() on the board
const envStatus = (t, h, light, anomalyClass) => {
  if (!Number.isFinite(t) || !Number.isFinite(h)) return 'SENSOR ERR';
  if (anomalyClass === 1) return 'FIRE ALERT!';
  if (anomalyClass === 2) return 'SENSOR FAULT';
  if (t >= 35 || h >= 85) return 'WARNING!';
  if (t >= 30) return 'HOT';
  if (t < 20) return 'COLD';
  if (h >= 80) return 'HUMID';
  if (Number.isFinite(light) && light < 10) return 'DARK';
  return 'COMFORT';
};

const onOff = (state, padded) => {
  if (state === true) return padded ? 'ON ' : 'ON';
  if (state === false) return 'OFF';
  return '-- ';
};

const buildPages = (data) => {
  const t = toNumber(getSensorValue(data, 'temperature'));
  const h = toNumber(getSensorValue(data, 'humidity'));
  const light = toNumber(getSensorValue(data, 'light'));
  const tinyml = data?.sensors?.tinyml ?? {};
  const anomalyClass = toNumber(tinyml.class);
  const anomalyConf = toNumber(tinyml.confidence);
  const fan = getDeviceStatus(data, 'mini_fan');
  const rgb = getDeviceStatus(data, 'neo_led');

  // The firmware does not publish fan_speed: on/off maps to 100%/0% as on the board
  const fanSpeed = toNumber(data?.devices?.mini_fan?.speed);
  const fanPercent = Number.isFinite(fanSpeed)
    ? Math.trunc((Math.abs(fanSpeed) * 100) / FAN_PWM_MAX)
    : fan === true ? 100 : fan === false ? 0 : NaN;

  const fresh = data?.freshness?.data_fresh !== false && Boolean(data);
  const link = fresh ? 'OK' : '--';
  const fwVersion = data?.metadata?.fw_version || '?';

  return [
    {
      id: 'env',
      title: 'Environment',
      rows: [
        `T:${fmt(t, 4, 1)}C H:${fmt(h, 2, 0)}%`,
        `L:${fmt(light, 3, 0)}% ${envStatus(t, h, light, anomalyClass)}`,
      ],
    },
    {
      id: 'devices',
      title: 'Devices',
      rows: [
        `FAN:${onOff(fan, true)} RGB:${onOff(rgb, false)}`,
        `FanPWR:${fmt(fanPercent, 3, 0)}%`,
      ],
    },
    {
      id: 'ai',
      title: 'TinyML',
      rows: Number.isFinite(anomalyClass)
        ? [`AI:${tinyml.label || 'unknown'}`, `Conf: ${fmt(anomalyConf <= 1 ? anomalyConf * 100 : anomalyConf, 3, 0)}%`]
        : ['AI: warming up', 'TinyML on-board'],
    },
    {
      id: 'link',
      title: 'Link',
      rows: [`WiFi:${link} Cloud:${link}`, `HEAR FW ${fwVersion}`],
    },
  ];
};

const LcdMirror = ({ data }) => {
  const pages = buildPages(data);
  const fresh = data?.freshness?.data_fresh !== false && Boolean(data);

  return (
    <div className="mb-4 rounded-xl border border-gray-50 bg-white p-4 shadow-sm sm:p-5">
      <div className="mb-3 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Monitor size={18} className="text-[#3A7D44]" />
          <h5 className="font-semibold text-textMain">Board LCD</h5>
        </div>
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${fresh ? 'bg-[#E8F5E9] text-[#3A7D44]' : 'bg-gray-100 text-gray-500'}`}>
          {fresh ? 'Live · all 4 pages' : 'No current data'}
        </span>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 2xl:grid-cols-4">
        {pages.map((page) => (
          <div key={page.id}>
            <p className="mb-1 text-[11px] font-medium uppercase tracking-wide text-textMuted">{page.title}</p>
            <div className="rounded-md border-4 border-[#1F3B24] bg-[#1F3B24] shadow-inner">
              <pre
                aria-label={`${page.title} LCD page`}
                className={`m-0 overflow-hidden rounded-sm px-2 py-1.5 font-mono text-[13px] leading-5 ${fresh ? 'bg-[#9BC53D] text-[#10240F]' : 'bg-[#7A8F4E] text-[#2C3A22]'}`}
              >
                {page.rows.map(line).join('\n')}
              </pre>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};

export default LcdMirror;
