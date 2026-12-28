import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api, Connection, ExtractionRun, Extractor } from "../api/client";

export default function ConnectionDetail() {
  const { id } = useParams<{ id: string }>();
  const [conn, setConn] = useState<Connection | null>(null);
  const [runs, setRuns] = useState<ExtractionRun[]>([]);
  const [extractor, setExtractor] = useState<Extractor | null>(null);
  const [selectedA, setSelectedA] = useState<string>("");
  const [selectedB, setSelectedB] = useState<string>("");
  const [intervalSec, setIntervalSec] = useState<string>("");
  const [enabled, setEnabled] = useState<boolean>(true);
  const [savingSchedule, setSavingSchedule] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    if (!id) return;
    const [c, r] = await Promise.all([api.getConnection(id), api.listRuns(id)]);
    setConn(c);
    setIntervalSec(c.schedule_interval_seconds ? String(c.schedule_interval_seconds) : "");
    setEnabled(c.enabled);
    setRuns(r);
    if (r[0] && !selectedA) setSelectedA(r[0].id);
    if (r[1] && !selectedB) setSelectedB(r[1].id);
    try {
      setExtractor(await api.getExtractor(id));
    } catch {
      setExtractor(null);
    }
  };

  useEffect(() => {
    load().catch((e) => setError(String(e)));
  }, [id]);

  const handleRun = async (force: boolean) => {
    if (!id) return;
    setRunning(true);
    setError(null);
    try {
      const latest = await api.runConnection(id, force);
      setSelectedA(latest.id);
      await load();
    } catch (e) {
      setError(String(e));
    } finally {
      setRunning(false);
    }
  };

  const handleSaveSchedule = async () => {
    if (!id) return;
    setSavingSchedule(true);
    setError(null);
    try {
      const updated = await api.updateConnection(id, {
        schedule_interval_seconds: intervalSec ? Number(intervalSec) : null,
        enabled,
      });
      setConn(updated);
    } catch (e) {
      setError(String(e));
    } finally {
      setSavingSchedule(false);
    }
  };

  const runA = runs.find((r) => r.id === selectedA);
  const runB = runs.find((r) => r.id === selectedB);

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <h1 style={{ margin: 0 }}>{conn ? conn.name : "Connection"}</h1>
        <div className="actions">
          <button className="primary" disabled={running} onClick={() => handleRun(false)}>
            {running ? "Running..." : "Run Now"}
          </button>
          <button disabled={running} onClick={() => handleRun(true)}>
            Force Run
          </button>
        </div>
      </div>

      {error && <div className="error">{error}</div>}

      <div className="card">
        <div className="row" style={{ marginBottom: 0 }}>
          <div>
            <label>Auto-run every (seconds, blank = manual)</label>
            <input
              type="number"
              min={5}
              value={intervalSec}
              onChange={(e) => setIntervalSec(e.target.value)}
              placeholder="e.g. 60"
            />
          </div>
          <label style={{ flex: 0, display: "flex", alignItems: "center", gap: 6, margin: "0 0 8px" }}>
            <input
              type="checkbox"
              style={{ width: "auto" }}
              checked={enabled}
              onChange={(e) => setEnabled(e.target.checked)}
            />
            Enabled
          </label>
          <div style={{ flex: 0 }}>
            <button className="primary" disabled={savingSchedule} onClick={handleSaveSchedule}>
              {savingSchedule ? "Saving..." : "Save Schedule"}
            </button>
          </div>
        </div>
      </div>

      <h2>Run History</h2>
      <table>
        <thead>
          <tr>
            <th>Time</th>
            <th>Status</th>
            <th>LLM Called</th>
            <th>Duration</th>
            <th>Compare</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.id}>
              <td>{new Date(r.created_at).toLocaleString()}</td>
              <td>
                <span className={`badge ${r.status}`}>{r.status}</span>
              </td>
              <td>{r.llm_called ? "Yes" : "No (0 LLM)"}</td>
              <td className="muted">{r.duration_ms}ms</td>
              <td className="actions">
                <button onClick={() => setSelectedA(r.id)}>Left</button>
                <button onClick={() => setSelectedB(r.id)}>Right</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {(runA || runB) && (
        <>
          <h2>Snapshot Comparison</h2>
          <div className="grid-2">
            <div className="card">
              <div className="muted" style={{ marginBottom: 8 }}>
                Left: {runA ? `${runA.status} (${new Date(runA.created_at).toLocaleTimeString()})` : "None"}
              </div>
              <pre>
                {runA?.error_message || JSON.stringify(runA?.structured_output ?? null, null, 2)}
              </pre>
            </div>
            <div className="card">
              <div className="muted" style={{ marginBottom: 8 }}>
                Right: {runB ? `${runB.status} (${new Date(runB.created_at).toLocaleTimeString()})` : "None"}
              </div>
              <pre>
                {runB?.error_message || JSON.stringify(runB?.structured_output ?? null, null, 2)}
              </pre>
            </div>
          </div>
        </>
      )}

      {extractor && (
        <>
          <h2>Active Generated Extractor (v{extractor.version})</h2>
          <div className="card">
            <pre>{extractor.code}</pre>
          </div>
        </>
      )}
    </div>
  );
}
