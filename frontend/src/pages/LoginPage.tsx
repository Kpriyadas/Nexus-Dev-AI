import { useState } from 'react'
import type { FormEvent } from 'react'
import { AuthLayout } from '../components/auth/AuthLayout'
import { PasswordField, TextField } from '../components/auth/TextField'
import { useAuth } from '../hooks/useAuth'
import { validateEmail, validatePassword } from './authValidation'
import './Auth.css'

interface FieldErrors {
  email?: string | null
  password?: string | null
}

interface LoginPageProps {
  onSwitchToSignUp: () => void
}

export function LoginPage({ onSwitchToSignUp }: LoginPageProps) {
  const { signIn } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [remember, setRemember] = useState(true)
  const [errors, setErrors] = useState<FieldErrors>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  function runValidation(): FieldErrors {
    return {
      email: validateEmail(email),
      password: validatePassword(password),
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return

    const fieldErrors = runValidation()
    setErrors(fieldErrors)
    setFormError(null)
    setInfo(null)
    if (fieldErrors.email || fieldErrors.password) {
      const firstInvalid = fieldErrors.email ? 'email' : 'password'
      event.currentTarget
        .querySelector<HTMLInputElement>(`input[name="${firstInvalid}"]`)
        ?.focus()
      return
    }

    setSubmitting(true)
    try {
      const result = await signIn(email.trim(), password, remember)
      if (result.notice) setInfo(result.notice)
    } catch (error) {
      setFormError(
        error instanceof Error
          ? error.message
          : 'Something went wrong. Please try again.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      title="Welcome back"
      subtitle="Sign in to continue to your workspace."
      footer={
        <p className="auth-switch">
          New to Nexus Dev AI?{' '}
          <button type="button" onClick={onSwitchToSignUp}>
            Create an account
          </button>
        </p>
      }
    >
      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        {formError && (
          <div className="auth-banner auth-banner-error" role="alert">
            <span aria-hidden="true">⚠</span> {formError}
          </div>
        )}
        {info && (
          <div className="auth-banner auth-banner-info" role="status">
            <span aria-hidden="true">ⓘ</span> {info}
          </div>
        )}

        <TextField
          label="Email"
          name="email"
          type="email"
          value={email}
          onChange={(value) => {
            setEmail(value)
            if (errors.email) setErrors((e) => ({ ...e, email: null }))
          }}
          onBlur={() => setErrors((e) => ({ ...e, email: validateEmail(email) }))}
          autoComplete="email"
          error={errors.email}
          autoFocus
        />

        <PasswordField
          label="Password"
          name="password"
          value={password}
          onChange={(value) => {
            setPassword(value)
            if (errors.password) setErrors((e) => ({ ...e, password: null }))
          }}
          onBlur={() =>
            setErrors((e) => ({ ...e, password: validatePassword(password) }))
          }
          autoComplete="current-password"
          error={errors.password}
        />

        <div className="auth-options">
          <label>
            <input
              type="checkbox"
              className="auth-checkbox"
              checked={remember}
              onChange={(event) => setRemember(event.target.checked)}
            />
            Keep me signed in
          </label>
        </div>

        <button type="submit" className="auth-submit" disabled={submitting}>
          {submitting && <span className="auth-spinner" aria-hidden="true" />}
          {submitting ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </AuthLayout>
  )
}
