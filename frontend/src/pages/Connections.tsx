import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, Connection, LLMProvider, Resource, SchemaDef } from "../api/client";

export default function Connections() {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [resources, setResources] = useState<Resource[]>([]);
  const [schemas, setSchemas] = useState<SchemaDef[]>([]);
  const [providers, setProviders] = useState<LLMProvider[]>([]);

  const [name, setName] = useState("");
  const [resourceId, setResourceId] = useState("");
  const [schemaId, setSchemaId] = useState("");
  const [providerId, setProviderId] = useState("");
  const [mode, setMode] = useState<"extractor" | "llm">("extractor");
  const [intervalSec, setIntervalSec] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    const [c, r, s, p] = await Promise.all([
      api.listConnections(),
      api.listResources(),
      api.listSchemas(),
      api.listProviders(),
    ]);
    setConnections(c);
    setResources(r);
    setSchemas(s);
    setProviders(p);
    if (!resourceId && r[0]) setResourceId(r[0].id);
    if (!schemaId && s[0]) setSchemaId(s[0].id);
  };

  useEffect(() => {
    load().catch((e) => setError(String(e)));
  }, []);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.createConnection({
        name,
        resource_id: resourceId,
        schema_id: schemaId,
        llm_provider_id: providerId || null,
        mode,
        schedule_interval_seconds: intervalSec ? Number(intervalSec) : null,
        enabled: true,
      });
      setName("");
      setIntervalSec("");
      await load();
    } catch (err) {
      setError(String(err));
    }
  };

  return (
    <div>
      <h1>Connections</h1>
      {error && <div className="error">{error}</div>}

      <form className="card" onSubmit={handleSubmit}>
        <div className="row">
          <div>
            <label>Connection Name</label>
            <input value={name} onChange={(e) => setName(e.target.value)} required placeholder="e.g. Store Monitor" />
          </div>
          <div>
            <label>Resource</label>
            <select value={resourceId} onChange={(e) => setResourceId(e.target.value)} required>
              {resources.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label>Target Schema</label>
            <select value={schemaId} onChange={(e) => setSchemaId(e.target.value)} required>
              {schemas.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="row">
          <div>
            <label>LLM Provider (optional, uses default)</label>
            <select value={providerId} onChange={(e) => setProviderId(e.target.value)}>
              <option value="">Default Provider</option>
              {providers.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.model_name})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label>Mode</label>
            <select value={mode} onChange={(e) => setMode(e.target.value as "extractor" | "llm")}>
              <option value="extractor">extractor (cached script + self-heal)</option>
              <option value="llm">llm (direct parse every change)</option>
            </select>
          </div>
          <div>
            <label>Poll Interval (seconds, blank = manual)</label>
            <input
              type="number"
              min={10}
              value={intervalSec}
              onChange={(e) => setIntervalSec(e.target.value)}
              placeholder="e.g. 300"
            />
          </div>
        </div>
        <button className="primary" type="submit">
          Create Connection
        </button>
      </form>

      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Mode</th>
            <th>Schedule</th>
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
              <td className="actions">
                <Link to={`/connections/${c.id}`}>
                  <button>View</button>
                </Link>
                <button className="danger" onClick={() => api.deleteConnection(c.id).then(load)}>
                  Delete
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
