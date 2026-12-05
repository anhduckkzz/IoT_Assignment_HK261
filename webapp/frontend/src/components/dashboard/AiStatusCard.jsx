import React, { useEffect, useState } from 'react';
import { BrainCircuit } from 'lucide-react';
import { fetchAiLatest } from '../../services/api';

// Gateway AI result (T09): threshold rules + trained anomaly model (Isolation
// Forest + robust z-score). Same data the gateway publishes to hear/ai/result
// and CoreIOT shows as ai_status / ai_event / ai_score / ai_ml_score / ai_message.
const POLL_MS = 5000;

const STYLES = {
  critical: { label: 'Critical', badge: 'bg-[#FFCDD2] text-[#C62828]', bar: 'bg-[#C62828]' },
  warning: { label: 'Warning', badge: 'bg-[#FED7AA] text-[#DF6D14]', bar: 'bg-[#DF6D14]' },
  normal: { label: 'Normal', badge: 'bg-[#E8F5E9] text-[#3A7D44]', bar: 'bg-[#3A7D44]' },
  unknown: { label: 'No data', badge: 'bg-gray-100 text-gray-500', bar: 'bg-gray-300' },
};

const AiStatusCard = () => {
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const data = await fetchAiLatest();
        if (!active) return;
        setResult(data);
        setError('');
      } catch (err) {
        if (active) {
          setResult(null);
          setError(err.message || 'HEAR AI is not reachable');
        }
      }
    };
    load();
    const timer = window.setInterval(load, POLL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const style = STYLES[result?.status] || STYLES.unknown;
  const score = result?.score === null || result?.score === undefined ? NaN : Number(result.score);
  const percent = Number.isFinite(score) ? Math.round(Math.max(0, Math.min(1, score)) * 100) : 0;
  const details = Array.isArray(result?.details) ? result.details : [];
  const updated = result?.ts ? new Date(result.ts).toLocaleTimeString('vi-VN') : null;
  const ml = result?.ml || {};
  const mlScore = ml.score === null || ml.score === undefined ? NaN : Number(ml.score);
  const mlText = !ml.available
    ? 'Model: not loaded (rules + z-score)'
    : ml.warming_up
      ? 'Model: collecting the first minute of data...'
      : `Model score ${Number.isFinite(mlScore) ? mlScore.toFixed(2) : '--'} (forest ${Number(ml.if_score).toFixed(2)}, z ${Number(ml.z_score).toFixed(2)})${ml.flagged ? ' · anomaly' : ''}`;
  // On-board TinyML (firmware): normal / heat_fire / sensor_fault with confidence 0..1
  const tinyml = result?.tinyml;
  const tinymlConf = Number(tinyml?.confidence);
  const tinymlText = tinyml?.label
    ? `On-board TinyML: ${tinyml.label}${Number.isFinite(tinymlConf) ? ` (${Math.round((tinymlConf <= 1 ? tinymlConf * 100 : tinymlConf))}%)` : ''}`
    : null;

  return (
    <div className="mb-4 rounded-xl border border-gray-50 bg-white p-4 shadow-sm sm:p-5">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div className="flex items-center gap-2 text-textMuted">
          <BrainCircuit size={18} />
          <span className="text-sm font-medium">Gateway AI analysis</span>
        </div>
        <span className={`rounded-full px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider ${style.badge}`}>
          {style.label}
        </span>
      </div>
      {error ? (
        <p className="text-sm text-red-600">{error}</p>
      ) : (
        <>
          <p className="text-base font-semibold text-textMain">{result?.message || 'Waiting for sensor data...'}</p>
          {details.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-xs text-textMuted">
              {details.map((item) => <li key={item}>{item}</li>)}
            </ul>
          )}
          <div className="mt-3 flex items-center gap-3">
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-gray-100">
              <div className={`h-full ${style.bar} transition-all`} style={{ width: `${percent}%` }} />
            </div>
            <span className="w-28 text-right text-xs text-textMuted">
              Score {Number.isFinite(score) ? score.toFixed(2) : '--'}
            </span>
          </div>
          <p className="mt-2 text-[11px] text-textMuted">{mlText}</p>
          {tinymlText && <p className="text-[11px] text-textMuted">{tinymlText}</p>}
          {updated && <p className="text-[11px] text-textMuted">Event: {result?.event} · updated {updated}</p>}
        </>
      )}
    </div>
  );
};

export default AiStatusCard;
