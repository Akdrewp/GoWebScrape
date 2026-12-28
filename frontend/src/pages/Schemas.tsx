import { FormEvent, useEffect, useState } from "react";
import { api, SchemaDef } from "../api/client";

interface FieldRow {
  name: string;
  type: "string" | "number" | "integer" | "boolean" | "array";
  required: boolean;
  description: string;
}

function buildJsonSchema(title: string, fields: FieldRow[]): Record<string, unknown> {
  const properties: Record<string, Record<string, unknown>> = {};
  const required: string[] = [];
  for (const f of fields) {
    if (!f.name.trim()) continue;
    properties[f.name.trim()] =
      f.type === "array"
        ? { type: "array", items: { type: "string" }, description: f.description || undefined }
        : { type: f.type, description: f.description || undefined };
    if (f.required) required.push(f.name.trim());
  }
  return { title: title || "TargetSchema", type: "object", properties, required };
}

export default function Schemas() {
  const [schemas, setSchemas] = useState<SchemaDef[]>([]);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [rawMode, setRawMode] = useState(false);
  const [rawJson, setRawJson] = useState("");
  const [fields, setFields] = useState<FieldRow[]>([
    { name: "title", type: "string", required: true, description: "Main title" },
  ]);
  const [error, setError] = useState<string | null>(null);

  const load = async () => setSchemas(await api.listSchemas());
  useEffect(() => {
    load().catch((e) => setError(String(e)));
  }, []);

  const toggleRaw = () => {
    if (!rawMode) {
      setRawJson(JSON.stringify(buildJsonSchema(name, fields), null, 2));
    }
    setRawMode(!rawMode);
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const json_schema = rawMode ? JSON.parse(rawJson) : buildJsonSchema(name, fields);
      await api.createSchema({ name, description: description || null, json_schema });
      setName("");
      setDescription("");
      await load();
    } catch (err) {
      setError(String(err));
    }
  };

  return (
    <div>
      <h1>Schemas</h1>
      {error && <div className="error">{error}</div>}

      <form className="card" onSubmit={handleSubmit}>
        <div className="row">
          <div>
            <label>Schema Name</label>
            <input value={name} onChange={(e) => setName(e.target.value)} required placeholder="e.g. ProductCatalog" />
          </div>
          <div>
            <label>Description (optional)</label>
            <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What this schema represents" />
          </div>
          <div style={{ flex: 0 }}>
            <button type="button" onClick={toggleRaw}>
              {rawMode ? "Visual Builder" : "Raw JSON"}
            </button>
          </div>
        </div>

        {rawMode ? (
          <div style={{ marginBottom: 12 }}>
            <label>JSON Schema</label>
            <textarea rows={10} value={rawJson} onChange={(e) => setRawJson(e.target.value)} />
          </div>
        ) : (
          <div style={{ marginBottom: 12 }}>
            <label>Fields</label>
            {fields.map((f, idx) => (
              <div className="row" key={idx}>
                <input
                  placeholder="Field name"
                  value={f.name}
                  onChange={(e) => {
                    const next = [...fields];
                    next[idx] = { ...f, name: e.target.value };
                    setFields(next);
                  }}
                />
                <select
                  value={f.type}
                  onChange={(e) => {
                    const next = [...fields];
                    next[idx] = { ...f, type: e.target.value as FieldRow["type"] };
                    setFields(next);
                  }}
                >
                  <option value="string">string</option>
                  <option value="number">number</option>
                  <option value="integer">integer</option>
                  <option value="boolean">boolean</option>
                  <option value="array">array (strings)</option>
                </select>
                <input
                  placeholder="Clarifying description (optional)"
                  value={f.description}
                  onChange={(e) => {
                    const next = [...fields];
                    next[idx] = { ...f, description: e.target.value };
                    setFields(next);
                  }}
                />
                <label style={{ flex: 0, display: "flex", alignItems: "center", gap: 4, margin: 0 }}>
                  <input
                    type="checkbox"
                    style={{ width: "auto" }}
                    checked={f.required}
                    onChange={(e) => {
                      const next = [...fields];
                      next[idx] = { ...f, required: e.target.checked };
                      setFields(next);
                    }}
                  />
                  Req
                </label>
                <button
                  type="button"
                  className="danger"
                  style={{ flex: 0 }}
                  onClick={() => setFields(fields.filter((_, i) => i !== idx))}
                >
                  ×
                </button>
              </div>
            ))}
            <button
              type="button"
              onClick={() =>
                setFields([...fields, { name: "", type: "string", required: false, description: "" }])
              }
            >
              + Add Field
            </button>
          </div>
        )}

        <button className="primary" type="submit">
          Save Schema
        </button>
      </form>

      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Description</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {schemas.map((s) => (
            <tr key={s.id}>
              <td>{s.name}</td>
              <td className="muted">{s.description || "—"}</td>
              <td>
                <button className="danger" onClick={() => api.deleteSchema(s.id).then(load)}>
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
