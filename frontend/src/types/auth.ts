export interface AuthUser {
  email: string
  name?: string
}

export interface AuthSession {
  user: AuthUser
  /** Bearer token issued by the backend; empty for local preview sessions. */
  token: string
  provider: 'server' | 'local'
}

export interface AuthResult {
  session: AuthSession
  /**
   * Set when sign-in succeeded through a fallback path (e.g. the backend
   * does not expose auth endpoints yet). UIs should surface it as info.
   */
  notice?: string
}
