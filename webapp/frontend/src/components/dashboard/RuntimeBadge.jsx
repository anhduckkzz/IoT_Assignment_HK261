import React, { useEffect, useState } from 'react';
import { fetchRuntimeStatus } from '../../services/api';

// REAL = telemetry comes from the board (CoreIOT), SIM = simulator / replay.
const RuntimeBadge = () => {
  const [status, setStatus] = useState(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const data = await fetchRuntimeStatus();
        if (alive) setStatus(data);
      } catch {
        if (alive) setStatus(null);
      }
    };
    load();
    const timer = setInterval(load, 5000);
    return () => { alive = false; clearInterval(timer); };
  }, []);

  if (!status) {
    return <span className="rounded-full bg-gray-100 px-3 py-1 text-xs font-medium text-gray-500">HEAR offline</span>;
  }
  const isReal = status.mode === 'real';
  const waiting = isReal && !status.last_seen_at;
  const source = status.data_source ?? {};
  const title = [`Mode setting: ${source.setting ?? '-'}`, source.reason ? `Reason: ${source.reason}` : ''].filter(Boolean).join('\n');

  return (
    <span
      title={title}
      className={`rounded-full px-3 py-1 text-xs font-semibold ${waiting ? 'bg-red-100 text-red-700' : isReal ? 'bg-green-100 text-green-700' : 'bg-amber-100 text-amber-700'}`}
    >
      {waiting ? 'REAL, waiting for board' : isReal ? 'REAL board' : 'SIM data'}
    </span>
  );
};

export default RuntimeBadge;
