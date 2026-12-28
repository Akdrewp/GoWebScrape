import { FormEvent, useEffect, useState } from "react";
import { api, Resource } from "../api/client";

export default function Resources() {
  const [resources, setResources] = useState<Resource[]>([]);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [httpMethod, setHttpMethod] = useState("GET");
  const [headerKey, setHeaderKey] = useState("");
  const [headerVal, setHeaderVal] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = async () => setResources(await api.listResources());
  useEffect(() => {
    load().catch((e) => setError(String(e)));
  }, []);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const headers: Record<string, string> = {};
      if (headerKey.trim()) headers[headerKey.trim()] = headerVal;
      await api.createResource({ name, url, http_method: httpMethod, headers });
      setName("");
      setUrl("");
      setHeaderKey("");
      setHeaderVal("");
      await load();
    } catch (err) {
      setError(String(err));
    }
  };

  return (
    <div>
      <h1>Resources</h1>
      {error && <div className="error">{error}</div>}

      <form className="card" onSubmit={handleSubmit}>
        <div className="row">
          <div>
            <label>Name</label>
            <input value={name} onChange={(e) => setName(e.target.value)} required placeholder="e.g. BBC News RSS" />
          </div>
          <div style={{ flex: 2 }}>
            <label>URL</label>
            <input value={url} onChange={(e) => setUrl(e.target.value)} required placeholder="https://..." />
          </div>
          <div style={{ flex: 0.5 }}>
            <label>Method</label>
            <select value={httpMethod} onChange={(e) => setHttpMethod(e.target.value)}>
              <option value="GET">GET</option>
              <option value="POST">POST</option>
            </select>
          </div>
        </div>
        <div className="row">
          <div>
            <label>Optional Auth Header Name</label>
            <input value={headerKey} onChange={(e) => setHeaderKey(e.target.value)} placeholder="e.g. Authorization" />
          </div>
          <div>
            <label>Optional Header Value</label>
            <input
              type="password"
              value={headerVal}
              onChange={(e) => setHeaderVal(e.target.value)}
              placeholder="Bearer ..."
            />
          </div>
        </div>
        <button className="primary" type="submit">
          Add Resource
        </button>
      </form>

      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>URL</th>
            <th>Method</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {resources.map((r) => (
            <tr key={r.id}>
              <td>{r.name}</td>
              <td className="muted">{r.url}</td>
              <td>{r.http_method}</td>
              <td>
                <button className="danger" onClick={() => api.deleteResource(r.id).then(load)}>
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
