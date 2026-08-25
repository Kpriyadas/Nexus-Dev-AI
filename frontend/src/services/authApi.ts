import type { AuthSession } from '../types/auth'

// Dev: same-origin via the Vite proxy (see vite.config.ts).
// Production: set VITE_API_BASE to the deployed backend URL.
const API_BASE = import.meta.env.VITE_API_BASE ?? ''

/**
 * Raised when the backend does not expose auth endpoints yet. Callers use
 * it to fall back to a clearly-labelled local preview session instead of
 * blocking the whole application behind an unavailable service.
 */
export class AuthUnavailableError extends Error {
  constructor() {
    super('Authentication service is not available')
    this.name = 'AuthUnavailableError'
  }
}

interface AuthApiBody {
  access_token?: string
  token_type?: string
  user?: { email?: string; name?: string }
  email?: string
  name?: string
}

async function parseAuthResponse(
  response: Response,
  fallbackEmail: string,
): Promise<AuthSession> {
  if (!response.ok) {
    if (
      response.status === 404 ||
      response.status === 405 ||
      response.status === 501
    ) {
      throw new AuthUnavailableError()
    }
    let detail = `Authentication failed (${response.status})`
    try {
      const body = (await response.json()) as { detail?: string }
      if (body.detail) detail = body.detail
    } catch {
      // keep default detail
    }
    throw new Error(detail)
  }

  const body = (await response.json()) as AuthApiBody
  const email = body.user?.email ?? body.email ?? fallbackEmail
  const name = body.user?.name ?? body.name
  return {
    user: { email, ...(name ? { name } : {}) },
    token: body.access_token ?? '',
    provider: 'server',
  }
}

async function postAuth(
  path: string,
  payload: Record<string, string>,
  fallbackEmail: string,
): Promise<AuthSession> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  } catch {
    throw new AuthUnavailableError()
  }
  return parseAuthResponse(response, fallbackEmail)
}

export async function loginRequest(
  email: string,
  password: string,
): Promise<AuthSession> {
  return postAuth('/api/auth/login', { email, password }, email)
}

export async function registerRequest(
  name: string,
  email: string,
  password: string,
): Promise<AuthSession> {
  return postAuth('/api/auth/register', { name, email, password }, email)
}
