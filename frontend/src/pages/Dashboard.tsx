import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, Connection } from "../api/client";

export default function Dashboard() {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [runningId, setRunningId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      setConnections(await api.listConnections());
    } catch (e) {
      setError(String(e));
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleRun = async (id: string) => {
    setRunningId(id);
    setError(null);
    try {
      await api.runConnection(id);
      await load();
    } catch (e) {
      setError(String(e));
    } finally {
      setRunningId(null);
    }
  };

  return (
    <div>
      <h1>Dashboard</h1>
      {error && <div className="error">{error}</div>}
      {connections.length === 0 ? (
        <div className="card muted">
          No connections yet. Add an LLM Provider, Schema, Resource, and Connection to get started.
        </div>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Connection</th>
              <th>Mode</th>
              <th>Schedule</th>
              <th>Last Checked</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {connections.map((c) => (
              <tr key={c.id}>
                <td>
                  <Link to={`/connections/${c.id}`} style={{ fontWeight: 500 }}>
                    {c.name}
                  </Link>
                </td>
                <td>
                  <span className="badge">{c.mode}</span>
                </td>
                <td>{c.schedule_interval_seconds ? `Every ${c.schedule_interval_seconds}s` : "Manual"}</td>
                <td className="muted">
                  {c.last_checked_at ? new Date(c.last_checked_at).toLocaleString() : "Never"}
                </td>
                <td className="actions">
                  <button
                    className="primary"
                    disabled={runningId === c.id}
                    onClick={() => handleRun(c.id)}
                  >
                    {runningId === c.id ? "Running..." : "Run Now"}
                  </button>
                  <Link to={`/connections/${c.id}`}>
                    <button>History</button>
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
