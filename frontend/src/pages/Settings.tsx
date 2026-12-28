import { FormEvent, useEffect, useState } from "react";
import { api, LLMProvider } from "../api/client";

export default function Settings() {
  const [providers, setProviders] = useState<LLMProvider[]>([]);
  const [name, setName] = useState("");
  const [providerType, setProviderType] = useState<LLMProvider["provider_type"]>("ollama");
  const [modelName, setModelName] = useState("qwen2.5:7b");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [isDefault, setIsDefault] = useState(true);
  const [testMsg, setTestMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => setProviders(await api.listProviders());
  useEffect(() => {
    load().catch((e) => setError(String(e)));
  }, []);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.createProvider({
        name,
        provider_type: providerType,
        model_name: modelName,
        base_url: baseUrl || null,
        api_key: apiKey || null,
        temperature: 0,
        timeout_seconds: 120,
        is_default: isDefault,
      });
      setName("");
      setBaseUrl("");
      setApiKey("");
      await load();
    } catch (err) {
      setError(String(err));
    }
  };

  const handleTest = async (id: string) => {
    setTestMsg("Testing...");
    setError(null);
    try {
      const res = await api.testProvider(id);
      setTestMsg(`OK: ${res.reply}`);
    } catch (err) {
      setTestMsg(null);
      setError(String(err));
    }
  };

  return (
    <div>
      <h1>LLM Providers</h1>
      {error && <div className="error">{error}</div>}
      {testMsg && <div className="card">{testMsg}</div>}

      <form className="card" onSubmit={handleSubmit}>
        <div className="row">
          <div>
            <label>Name</label>
            <input value={name} onChange={(e) => setName(e.target.value)} required placeholder="e.g. Local Ollama" />
          </div>
          <div>
            <label>Provider</label>
            <select
              value={providerType}
              onChange={(e) => setProviderType(e.target.value as LLMProvider["provider_type"])}
            >
              <option value="ollama">ollama</option>
              <option value="openai">openai</option>
              <option value="anthropic">anthropic</option>
              <option value="google_genai">google_genai</option>
              <option value="openai_compatible">openai_compatible</option>
            </select>
          </div>
          <div>
            <label>Model Name</label>
            <input value={modelName} onChange={(e) => setModelName(e.target.value)} required placeholder="qwen2.5:7b" />
          </div>
        </div>
        <div className="row">
          <div>
            <label>Base URL (optional)</label>
            <input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="http://127.0.0.1:11434" />
          </div>
          <div>
            <label>API Key (optional)</label>
            <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="sk-..." />
          </div>
          <label style={{ flex: 0, display: "flex", alignItems: "center", gap: 6, margin: "0 0 8px" }}>
            <input
              type="checkbox"
              style={{ width: "auto" }}
              checked={isDefault}
              onChange={(e) => setIsDefault(e.target.checked)}
            />
            Default
          </label>
        </div>
        <button className="primary" type="submit">
          Save Provider
        </button>
      </form>

      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Provider</th>
            <th>Model</th>
            <th>Default</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {providers.map((p) => (
            <tr key={p.id}>
              <td>{p.name}</td>
              <td>{p.provider_type}</td>
              <td>{p.model_name}</td>
              <td>{p.is_default ? "Yes" : "No"}</td>
              <td className="actions">
                <button onClick={() => handleTest(p.id)}>Test</button>
                <button className="danger" onClick={() => api.deleteProvider(p.id).then(load)}>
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
