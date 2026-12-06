import React, { useState } from 'react';
import { useScadaStore } from '../store/scadaStore';

export const PredictionSettings = () => {
  const sensors = useScadaStore((s) => s.sensors);
  const predictionConfig = useScadaStore((s) => s.predictionConfig);
  const updateSensorSensitivity = useScadaStore((s) => s.updateSensorSensitivity);
  const tunePrediction = useScadaStore((s) => s.tunePrediction);

  const [filterSys, setFilterSys] = useState('');
  const [filterType, setFilterType] = useState('');

  const sensorShortType = (tagId: string) => {
    if (tagId.endsWith('.PTS') || tagId.endsWith('.PTR')) return 'PT';
    if (tagId.endsWith('.FT')) return 'FT';
    if (tagId.endsWith('.PDT')) return 'PDT';
    return '';
  };

  const filteredSensors = sensors.filter((s) => {
    if (filterSys && s.systemId !== filterSys) return false;
    if (filterType && sensorShortType(s.tagId) !== filterType) return false;
    return true;
  });

  const theta = predictionConfig?.sensitivity ?? 2;
  const secondThreshold = predictionConfig?.driftSecondThreshold ?? 2.5;
  const forecastMinimum = predictionConfig?.forecastMinimumMinutes ?? 5;
  
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem', height: '100%' }}>
      <div className="card">
        <div className="panel-header" style={{ marginBottom: '0.4rem' }}>
          <div>
            <h2 className="panel-title">偏移警報與趨勢預警設定</h2>
          </div>
        </div>
        <div style={{ display: 'grid', gap: '.75rem', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))' }}>
          <label>
            全域第一級偏移警報門檻
            <input className="input mono" type="number" min="0.1" step="0.1"
              value={theta}
              onChange={(e) => tunePrediction({ sensitivity: Number(e.target.value) })} />
          </label>
          <label>
            第二級偏移警報門檻
            <input className="input mono" type="number" min="0.1" step="0.1"
              value={secondThreshold}
              onChange={(e) => tunePrediction({ driftSecondThreshold: Number(e.target.value) })} />
          </label>
          <label>
            趨勢最短預估時間（分鐘）
            <select className="select" value={forecastMinimum}
              onChange={(e) => tunePrediction({ forecastMinimumMinutes: Number(e.target.value) })}>
              <option value={5}>5</option>
              <option value={4}>4</option>
            </select>
          </label>
        </div>
      </div>

      {/* Per-sensor N10 overrides */}
      <div className="card" style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '0.65rem', overflow: 'hidden' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
          <h3 style={{ fontSize: '0.92rem', fontWeight: 900 }}>測點偏移警報設定 ({filteredSensors.length} tags)</h3>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <select className="select" value={filterSys} onChange={(e) => setFilterSys(e.target.value)}>
              <option value="">All Systems (PCW01–08)</option>
              {Array.from({ length: 8 }, (_, i) => `PCW0${i + 1}`).map((sys) => <option key={sys} value={sys}>{sys}</option>)}
            </select>
            <select className="select" value={filterType} onChange={(e) => setFilterType(e.target.value)}>
              <option value="">All Types (PT / FT / PDT)</option>
              <option value="PT">PT (160 Pressure)</option>
              <option value="FT">FT (80 Flow)</option>
              <option value="PDT">PDT (80 Differential Pressure)</option>
            </select>
          </div>
        </div>

        <div className="table-wrap" style={{ flex: 1 }}>
          <table>
            <thead>
              <tr>
                <th>Sensor Tag ID</th>
                <th>System / Submain</th>
                <th>Type</th>
                <th>測點第一級門檻</th>
                <th>生效門檻</th>
              </tr>
            </thead>
            <tbody>
              {filteredSensors.map((s) => {
                const customVal = predictionConfig?.sensorSensitivity?.[s.tagId];
                const effective = customVal ?? theta;
                return (
                  <tr key={s.tagId}>
                    <td className="mono" style={{ fontWeight: 700 }}>{s.tagId}</td>
                    <td>{s.systemId} / {s.submainId}</td>
                    <td>{sensorShortType(s.tagId)}</td>
                    <td>
                      <div style={{ display: 'flex', gap: '0.4rem', alignItems: 'center' }}>
                        <input
                          type="number"
                          className="input mono"
                          min="0.5"
                          max="10"
                          step="0.5"
                          value={customVal ?? ''}
                          placeholder="Inherit"
                          onChange={(e) => updateSensorSensitivity(s.tagId, e.target.value ? Number(e.target.value) : null)}
                          style={{ width: '90px' }}
                        />
                        {customVal !== undefined && (
                          <button className="btn danger" style={{ padding: '0.2rem 0.5rem', fontSize: '0.7rem' }} onClick={() => updateSensorSensitivity(s.tagId, null)}>Clear</button>
                        )}
                      </div>
                    </td>
                    <td>
                      <span className={`badge ${customVal !== undefined ? 'warning' : 'neutral'}`}>{effective}</span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
