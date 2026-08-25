import { useId } from 'react'
import type { ReactNode } from 'react'

function LogoMark() {
  const gradientId = useId()
  return (
    <svg
      width="34"
      height="34"
      viewBox="0 0 34 34"
      fill="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradientId} x1="4" y1="4" x2="30" y2="30">
          <stop offset="0" stopColor="#22d3ee" />
          <stop offset="1" stopColor="#6366f1" />
        </linearGradient>
      </defs>
      <path
        d="M17 3 29.5 10.25v13.5L17 31 4.5 23.75v-13.5L17 3Z"
        stroke={`url(#${gradientId})`}
        strokeWidth="2"
        strokeLinejoin="round"
      />
      <circle cx="17" cy="12" r="2.4" fill={`url(#${gradientId})`} />
      <circle cx="11.5" cy="21" r="2.4" fill={`url(#${gradientId})`} />
      <circle cx="22.5" cy="21" r="2.4" fill={`url(#${gradientId})`} />
      <path
        d="M17 14.4 12.4 18.9m4.6-4.5 4.6 4.5m-8 .1h6.8"
        stroke={`url(#${gradientId})`}
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  )
}

interface AuthLayoutProps {
  title: string
  subtitle: string
  children: ReactNode
  /** Bottom-of-card content, typically the switch-to-other-mode link. */
  footer: ReactNode
}

const FEATURES = [
  { badge: '01', text: 'RAG answers with file + line source references' },
  { badge: '02', text: 'Repository ingestion & architecture digests' },
  { badge: '03', text: 'Deterministic data / API flow tracing' },
]

export function AuthLayout({ title, subtitle, children, footer }: AuthLayoutProps) {
  return (
    <div className="auth-shell">
      <aside className="auth-brand">
        <div className="auth-brand-glow" aria-hidden="true" />
        <div className="auth-logo">
          <LogoMark />
          <span className="auth-wordmark">
            Nexus <span>Dev AI</span>
          </span>
        </div>
        <div className="auth-brand-hero">
          <h2>Your codebase, answered on sight.</h2>
          <p>
            An AI engineering assistant that indexes your repositories and
            replies with citable source references — never guesses.
          </p>
          <ul className="auth-feature-list">
            {FEATURES.map((feature) => (
              <li key={feature.badge}>
                <span className="auth-feature-badge">{feature.badge}</span>
                {feature.text}
              </li>
            ))}
          </ul>
        </div>
        <div className="auth-brand-footer">NEXUS-DEV-AI · v0.1</div>
      </aside>

      <main className="auth-main">
        <section className="auth-card" aria-labelledby="auth-title">
          <h1 id="auth-title">{title}</h1>
          <p className="auth-subtitle">{subtitle}</p>
          {children}
          {footer}
        </section>
      </main>
    </div>
  )
}
