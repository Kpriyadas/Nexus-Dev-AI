import type {
  ChatMessage,
  ChatResponse,
  IngestionResult,
  Repository,
} from '../types/chat'

// Dev: same-origin via the Vite proxy (see vite.config.ts).
// Production: set VITE_API_BASE to the deployed backend URL.
const API_BASE = import.meta.env.VITE_API_BASE ?? ''

async function handleResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try {
      const body = (await response.json()) as { detail?: string }
      if (body.detail) detail = body.detail
    } catch {
      // keep default detail
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

export async function fetchRepositories(signal?: AbortSignal): Promise<Repository[]> {
  const response = await fetch(`${API_BASE}/api/repositories`, { signal })
  return handleResponse<Repository[]>(response)
}

export async function createRepository(name: string, path: string): Promise<Repository> {
  const response = await fetch(`${API_BASE}/api/repositories`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, path }),
  })
  return handleResponse<Repository>(response)
}

export async function ingestRepository(repositoryId: string): Promise<IngestionResult> {
  const response = await fetch(
    `${API_BASE}/api/repositories/${repositoryId}/ingest`,
    { method: 'POST' },
  )
  return handleResponse<IngestionResult>(response)
}

export async function sendChatMessage(
  message: string,
  repositoryId: string | null,
): Promise<ChatResponse> {
  const response = await fetch(`${API_BASE}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      ...(repositoryId ? { repository_id: repositoryId } : {}),
    }),
  })
  return handleResponse<ChatResponse>(response)
}

export type { ChatMessage }
