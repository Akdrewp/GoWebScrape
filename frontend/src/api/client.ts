const API_BASE = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000/api/v1";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`${res.status}: ${body}`);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export interface LLMProvider {
  id: string;
  name: string;
  provider_type: "ollama" | "openai" | "anthropic" | "google_genai" | "openai_compatible";
  model_name: string;
  base_url?: string | null;
  api_key?: string | null;
  temperature: number;
  timeout_seconds: number;
  is_default: boolean;
}

export interface SchemaDef {
  id: string;
  name: string;
  description?: string | null;
  json_schema: Record<string, unknown>;
}

export interface Resource {
  id: string;
  name: string;
  url: string;
  http_method: string;
  headers: Record<string, string>;
}

export interface Connection {
  id: string;
  name: string;
  resource_id: string;
  schema_id: string;
  llm_provider_id?: string | null;
  mode: "extractor" | "llm";
  schedule_interval_seconds?: number | null;
  enabled: boolean;
  last_hash?: string | null;
  last_checked_at?: string | null;
}

export interface ExtractionRun {
  id: string;
  connection_id: string;
  status: "unchanged" | "success" | "healed" | "failed";
  mode_used: "extractor" | "llm";
  content_hash: string;
  structured_output?: Record<string, unknown> | null;
  error_message?: string | null;
  duration_ms: number;
  llm_called: boolean;
  created_at: string;
}

export interface Extractor {
  id: string;
  connection_id: string;
  version: number;
  code: string;
  is_active: boolean;
  created_at: string;
}

export const api = {
  // LLM Providers
  listProviders: () => request<LLMProvider[]>("/llm-providers"),
  createProvider: (data: Omit<LLMProvider, "id">) =>
    request<LLMProvider>("/llm-providers", { method: "POST", body: JSON.stringify(data) }),
  deleteProvider: (id: string) => request<void>(`/llm-providers/${id}`, { method: "DELETE" }),
  testProvider: (id: string) => request<{ ok: boolean; reply: string }>(`/llm-providers/${id}/test`, { method: "POST" }),

  // Schemas
  listSchemas: () => request<SchemaDef[]>("/schemas"),
  createSchema: (data: Omit<SchemaDef, "id">) =>
    request<SchemaDef>("/schemas", { method: "POST", body: JSON.stringify(data) }),
  deleteSchema: (id: string) => request<void>(`/schemas/${id}`, { method: "DELETE" }),

  // Resources
  listResources: () => request<Resource[]>("/resources"),
  createResource: (data: Omit<Resource, "id">) =>
    request<Resource>("/resources", { method: "POST", body: JSON.stringify(data) }),
  deleteResource: (id: string) => request<void>(`/resources/${id}`, { method: "DELETE" }),

  // Connections & Execution
  listConnections: () => request<Connection[]>("/connections"),
  getConnection: (id: string) => request<Connection>(`/connections/${id}`),
  createConnection: (data: Omit<Connection, "id" | "last_hash" | "last_checked_at">) =>
    request<Connection>("/connections", { method: "POST", body: JSON.stringify(data) }),
  updateConnection: (id: string, data: Partial<Omit<Connection, "id">>) =>
    request<Connection>(`/connections/${id}`, { method: "PUT", body: JSON.stringify(data) }),
  deleteConnection: (id: string) => request<void>(`/connections/${id}`, { method: "DELETE" }),
  runConnection: (id: string, force = false) =>
    request<ExtractionRun>(`/connections/${id}/run?force=${force}`, { method: "POST" }),
  listRuns: (id: string) => request<ExtractionRun[]>(`/connections/${id}/runs`),
  getExtractor: (id: string) => request<Extractor>(`/connections/${id}/extractor`),
};
