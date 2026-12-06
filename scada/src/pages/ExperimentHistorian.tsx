import { useEffect, useState } from 'react';
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

interface Reading {
  minute: number;
  decisionMinute?: number;
  pressure: number;
  drift: string;
  forecast: number | null;
  direction: string;
  reason: string;
}

interface Experiment {
  id: string;
  profile: string;
  tag: string;
  kind: string;
  expected: string;
  duration: number;
  hi: number;
  lo: number;
  crossing: number | null;
  rows: Reading[];
}

interface Archive {
  sha256: string;
  experiments: Experiment[];
}

export function ExperimentHistorian() {
  const initial = new URLSearchParams(window.location.search).get('case') ?? '';
  const [archive, setArchive] = useState<Archive | null>(null);
  const [selected, setSelected] = useState(initial);
  const [error, setError] = useState('');

  useEffect(() => {
    fetch('/experiment-archive.json')
      .then(response => {
        if (!response.ok) throw new Error(`Archive query failed: ${response.status}`);
        return response.json();
      })
      .then(setArchive)
      .catch((reason: Error) => setError(reason.message));
  }, []);

  if (error) return <p role="alert">{error}</p>;
  if (!archive) return <p>Loading experiment archive…</p>;
  const item = archive.experiments.find(c => `${c.id}/${c.profile}` === selected) ?? archive.experiments[0];
  if (!item) return <p role="alert">Experiment not found: {selected}</p>;
  const end = item.crossing ?? item.duration;
  const inEvent = (r: Reading) => r.minute >= 0 && (r.decisionMinute ?? r.minute) < end;
  const first = item.rows.find(r => inEvent(r) && r.direction === item.expected && r.forecast !== null);
  const rows = item.rows.filter(r => r.minute >= -10 && r.minute <= Math.max(item.duration, end) + 8)
    .map(r => ({ ...r, driftMarker: inEvent(r) && r.drift === item.expected ? r.pressure : null }));
  const eventRows = item.rows.filter(r => inEvent(r) && (r.drift || r.forecast !== null)).slice(0, 5);
  const hits = eventRows.length ? eventRows : item.rows.filter(inEvent).slice(0, 5);

  return <div style={{ display: 'grid', gap: '.65rem' }}>
    <div className="card">
      <h2 className="panel-title">Historian Trend / Experiment Archive</h2>
      <p>Read-only controlled dataset · {new Set(archive.experiments.map((item) => item.tag)).size} pressure transmitters · {archive.experiments.length} experiments</p>
      <label htmlFor="experiment-case">Experiment </label>
      <select id="experiment-case" className="select mono" value={`${item.id}/${item.profile}`}
        onChange={event => setSelected(event.target.value)}>
        {archive.experiments.map(c => <option key={`${c.id}/${c.profile}`} value={`${c.id}/${c.profile}`}>
          {c.id.startsWith(c.tag) ? c.id : `${c.tag} / ${c.id} / ${c.profile}`}
        </option>)}
      </select>
      <p className="mono">Source CSV SHA-256: {archive.sha256}</p>
    </div>
    <div id="experiment-trend-chart" className="card">
      <h3>{item.tag} · {item.id.startsWith(item.tag) ? item.id.slice(item.tag.length + 1) : item.id} · {item.expected} · {item.duration} min</h3>
      <p>HI {item.hi.toFixed(2)} bar · LO {item.lo.toFixed(2)} bar · First crossing: {item.crossing === null ? 'none' : `+${item.crossing} min`}
        {' · '}First matching trend: {first ? `+${first.decisionMinute ?? first.minute} min / TTL ${first.forecast == null ? "—" : Math.round(first.forecast)} min` : 'none'}</p>
      <div style={{ width: '100%', height: 290 }}>
        <ResponsiveContainer>
          <LineChart data={rows} margin={{ top: 16, right: 32, left: 28, bottom: 22 }}>
            <CartesianGrid strokeDasharray="3 4" />
            <XAxis dataKey="minute" type="number" domain={['dataMin', 'dataMax']}
              label={{ value: 'Event minute', position: 'insideBottom', offset: -12 }}/>
            <YAxis domain={[Math.min(item.lo,...rows.map(r=>r.pressure))-.02,
                            Math.max(item.hi,...rows.map(r=>r.pressure))+.02]}
              tickFormatter={v => Number(v).toFixed(2)} label={{ value: 'Pressure (bar)', angle: -90, position: 'insideLeft' }} />
            <Tooltip /><Legend verticalAlign="top" />
            <ReferenceLine y={item.hi} stroke="#a52e2e" strokeDasharray="5 4" label="HI" />
            <ReferenceLine y={item.lo} stroke="#8e5521" strokeDasharray="5 4" label="LO" />
            <ReferenceLine x={0} stroke="#515f70" strokeDasharray="4 4" />
            {item.crossing !== null && <ReferenceLine x={item.crossing} stroke="#743891" strokeDasharray="4 3" />}
            {first && <ReferenceLine x={first.minute} stroke="#146e59" strokeDasharray="4 3" />}
            <Line dataKey="pressure" name="Pressure transmitter" type="linear" stroke="#1a4c79" strokeWidth={2.4} dot={false} isAnimationActive={false} />
            <Line dataKey="driftMarker" name="Matching drift" stroke="#a52e2e" strokeWidth={0}
              dot={{ r: 3.1, fill: '#a52e2e', strokeWidth: 0 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
    <div className="card">
      <h3>Minute inference audit</h3>
      <div className="table-wrap"><table><thead><tr>
        <th>Event min</th><th>Pressure (bar)</th><th>Drift</th><th>Trend target</th><th>TTL (min)</th><th>Reason</th>
      </tr></thead><tbody>{hits.map(r => <tr key={r.minute}>
        <td>{r.minute}</td><td>{r.pressure.toFixed(5)}</td><td>{r.drift || '—'}</td>
        <td>{r.forecast === null ? '—' : r.direction}</td><td>{r.forecast == null ? '—' : Math.round(r.forecast)}</td><td>{r.reason}</td>
      </tr>)}</tbody></table></div>
    </div>
  </div>;
}
