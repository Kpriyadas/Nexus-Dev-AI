import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
} from 'react'
import type { ReactNode } from 'react'
import { AuthUnavailableError, loginRequest, registerRequest } from '../services/authApi'
import type { AuthResult, AuthSession } from '../types/auth'

const STORAGE_KEY = 'nexus.auth.session'

function readStoredSession(): AuthSession | null {
  for (const storage of [window.localStorage, window.sessionStorage]) {
    const raw = storage.getItem(STORAGE_KEY)
    if (!raw) continue
    try {
      const parsed = JSON.parse(raw) as AuthSession
      if (parsed && parsed.user?.email) return parsed
    } catch {
      // fall through and clear the corrupted entry below
    }
    storage.removeItem(STORAGE_KEY)
  }
  return null
}

function persistSession(session: AuthSession | null, remember: boolean): void {
  window.localStorage.removeItem(STORAGE_KEY)
  window.sessionStorage.removeItem(STORAGE_KEY)
  if (!session) return
  const payload = JSON.stringify(session)
  if (remember) window.localStorage.setItem(STORAGE_KEY, payload)
  else window.sessionStorage.setItem(STORAGE_KEY, payload)
}

const LOCAL_NOTICE =
  'The backend does not expose authentication yet — continuing with a local preview session.'

interface AuthContextValue {
  session: AuthSession | null
  signIn: (email: string, password: string, remember: boolean) => Promise<AuthResult>
  signUp: (name: string, email: string, password: string) => Promise<AuthResult>
  signOut: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AuthSession | null>(() =>
    readStoredSession(),
  )

  const signIn = useCallback(
    async (email: string, password: string, remember: boolean): Promise<AuthResult> => {
      try {
        const serverSession = await loginRequest(email, password)
        persistSession(serverSession, remember)
        setSession(serverSession)
        return { session: serverSession }
      } catch (error) {
        if (!(error instanceof AuthUnavailableError)) throw error
        const localSession: AuthSession = {
          user: { email },
          token: '',
          provider: 'local',
        }
        persistSession(localSession, remember)
        setSession(localSession)
        return { session: localSession, notice: LOCAL_NOTICE }
      }
    },
    [],
  )

  const signUp = useCallback(
    async (name: string, email: string, password: string): Promise<AuthResult> => {
      try {
        const serverSession = await registerRequest(name, email, password)
        persistSession(serverSession, false)
        setSession(serverSession)
        return { session: serverSession }
      } catch (error) {
        if (!(error instanceof AuthUnavailableError)) throw error
        const localSession: AuthSession = {
          user: name ? { email, name } : { email },
          token: '',
          provider: 'local',
        }
        persistSession(localSession, false)
        setSession(localSession)
        return { session: localSession, notice: LOCAL_NOTICE }
      }
    },
    [],
  )

  const signOut = useCallback(() => {
    persistSession(null, false)
    setSession(null)
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({ session, signIn, signUp, signOut }),
    [session, signIn, signUp, signOut],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used inside an <AuthProvider>')
  }
  return context
}
