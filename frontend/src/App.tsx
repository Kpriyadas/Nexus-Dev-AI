import { useEffect, useRef, useState } from 'react'
import type { Repository } from './types/chat'
import { ChatWindow } from './components/ChatWindow'
import { RepositorySelector } from './components/RepositorySelector'
import { LoginPage } from './pages/LoginPage'
import { SignupPage } from './pages/SignupPage'
import { AuthProvider, useAuth } from './hooks/useAuth'
import './App.css'

type AuthMode = 'login' | 'signup'

function Dashboard() {
  const [selectedRepository, setSelectedRepository] = useState<Repository | null>(null)
  const { session, signOut } = useAuth()

  if (!session) return null
  const displayName =
    session.user.name ?? session.user.email.split('@')[0]

  return (
    <div className="app">
      <header className="app-header app-header-row">
        <div>
          <h1>Nexus Dev AI</h1>
          <p>AI-powered software engineering assistant (RAG)</p>
        </div>
        <div className="user-chip">
          <span className="user-avatar" aria-hidden="true">
            {displayName.charAt(0).toUpperCase()}
          </span>
          <span className="user-name" title={session.user.email}>
            {displayName}
          </span>
          <button type="button" className="sign-out-button" onClick={signOut}>
            Sign out
          </button>
        </div>
      </header>

      <main className="layout">
        <RepositorySelector selected={selectedRepository} onChange={setSelectedRepository} />
        <ChatWindow selectedRepository={selectedRepository} />
      </main>
    </div>
  )
}

/** Brief success splash shown when a session starts (not restored). */
function WelcomeSplash({ name }: { name: string }) {
  return (
    <div className="welcome-splash" role="status">
      <p className="welcome-title">Welcome, {name}</p>
      <p className="welcome-sub">Opening your workspace…</p>
    </div>
  )
}

function AuthGate() {
  const { session } = useAuth()
  const [mode, setMode] = useState<AuthMode>('login')
  const [showSplash, setShowSplash] = useState(false)
  const hadSession = useRef(Boolean(session))

  useEffect(() => {
    if (session && !hadSession.current) {
      setShowSplash(true)
      const timer = window.setTimeout(() => {
        setShowSplash(false)
        hadSession.current = true
      }, 900)
      return () => window.clearTimeout(timer)
    }
    if (!session) {
      hadSession.current = false
      setShowSplash(false)
    }
  }, [session])

  if (showSplash && session) {
    return (
      <WelcomeSplash
        name={session.user.name ?? session.user.email.split('@')[0]}
      />
    )
  }

  if (session) {
    // Keying by identity guarantees a fully fresh dashboard when a
    // different user signs in (no leaked selections or in-memory state).
    return <Dashboard key={`${session.provider}:${session.user.email}`} />
  }

  return mode === 'login' ? (
    <LoginPage onSwitchToSignUp={() => setMode('signup')} />
  ) : (
    <SignupPage onSwitchToLogin={() => setMode('login')} />
  )
}

export default function App() {
  return (
    <AuthProvider>
      <AuthGate />
    </AuthProvider>
  )
}
