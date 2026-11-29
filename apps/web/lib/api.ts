import type { components } from './openapi';

export type NodeType = components['schemas']['Node']['type'];
export type FlowNode = components['schemas']['Node'];
export type FlowEdge = components['schemas']['Edge'];
export type Graph = Required<components['schemas']['Graph']>;
export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
export type RunStatus = 'queued' | 'running' | 'waiting_approval' | 'succeeded' | 'failed' | 'cancelled' | 'unknown';

export interface Version {
  id: string;
  number: number;
  revision: number;
  published_at: string;
  archived_at: string | null;
}

export interface WorkflowSummary {
  id: string;
  name: string;
  description: string;
  version: number | null;
  updated_at: string;
  node_count: number;
}

export interface Workflow {
  id: string;
  name: string;
  description: string;
  revision: number;
  draft: Graph;
  versions: Version[];
}

export interface RunSummary {
  id: string;
  name: string;
  version: number;
  workflow_id: string;
  status: RunStatus;
  created_at: string;
  finished_at: string | null;
  error_code: string | null;
  origin_id: string | null;
}

export interface Review {
  payload: Json;
  message: string;
  effects: { node_id: string; connector: string; destination: string; method: string }[];
}

export interface Approval {
  id: string;
  run_id?: string;
  name?: string;
  node_id: string;
  expires_at: string;
  status?: string;
  payload_hash: string;
  review: Review;
}

export interface RunDetail extends RunSummary {
  event_seq: number;
  version_id: string;
  input: Json;
  result: Json;
  cancel_requested: boolean;
  attempts: { node_id: string; attempt: number; status: string; output: Json; error_code: string | null }[];
  approvals: Approval[];
  artifacts: { node_id: string; attempt: number; sha256: string }[];
  effects: { node_id: string; status: 'sending' | 'succeeded' | 'unknown'; idempotency_key: string; reconciled_at: string | null }[];
  progress: RunProgress | null;
}

export interface RunProgress { node_id: string; attempt?: number; tokens: number; text: string }

export interface RunEvent {
  seq: number;
  type: string;
  node_id: string | null;
  attempt: number | null;
  data: { [key: string]: Json };
  created_at: string;
}

export interface Connector { name: string; destination: string; method: string }
export interface Credential { id: string; name: string; connector: string }
export interface ModelHealth { available: boolean; models: { name: string; quantization: string | null }[] }

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string, readonly details?: unknown) {
    super(message);
  }
}

export async function api<T>(path: string, options: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  const { method = 'GET', body, signal } = options;
  const response = await fetch(`/api/v1${path}`, {
    method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    cache: 'no-store', signal,
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(response.status, payload?.code ?? 'CONNECTION_ERROR',
      payload?.message ?? 'No se pudo conectar con AgentFlow. Verificá que el servicio esté iniciado.', payload?.details);
  }
  return payload as T;
}

export function storyDate(date: string) {
  return new Intl.DateTimeFormat('es-AR', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(date));
}

export const statusText: Record<RunStatus, string> = {
  queued: 'En cola', running: 'En ejecución', waiting_approval: 'Requiere aprobación',
  succeeded: 'Completada', failed: 'Fallida', cancelled: 'Cancelada', unknown: 'Por reconciliar',
};

export function isActive(status: RunStatus) {
  return status === 'queued' || status === 'running' || status === 'waiting_approval';
}

export const errorText: Record<string, string> = {
  APPROVAL_REJECTED: 'La revisión se rechazó.',
  APPROVAL_EXPIRED: 'La revisión venció antes de que se resolviera.',
  APPROVAL_REQUIRED: 'El contenido o destino ya no coincide con la aprobación vigente.',
  MODEL_UNAVAILABLE: 'Ollama no está disponible. Verificá que esté iniciado.',
  MODEL_NOT_INSTALLED: 'El modelo configurado no está instalado en Ollama.',
  MODEL_TIMEOUT: 'El modelo superó su tiempo máximo de respuesta.',
  MODEL_SCHEMA_MISMATCH: 'La respuesta del modelo no cumple el esquema JSON configurado.',
  MODEL_INPUT_TOO_LARGE: 'La entrada y el prompt exceden el contexto configurado.',
  EFFECT_UNCONFIRMED: 'El destino pudo haber recibido la acción. Verificá el resultado antes de repetirla.',
  INVALID_NODE_VALUE: 'Revisá la ruta, las referencias o el tamaño del valor.',
  RUN_TIME_LIMIT: 'La ejecución agotó su tiempo máximo.',
  CONNECTOR_ADDRESS_BLOCKED: 'El conector resolvió una dirección no permitida.',
  EFFECT_NOT_DELIVERED: 'El operador confirmó que el destino no recibió la acción. Podés reejecutarla.',
  VERSION_ARCHIVED: 'La versión está archivada y no admite nuevas ejecuciones.',
  CREDENTIAL_NOT_FOUND: 'La credencial del conector ya no existe.',
};
