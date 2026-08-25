import { useState } from 'react'
import type { FormEvent } from 'react'
import { AuthLayout } from '../components/auth/AuthLayout'
import { PasswordField, TextField } from '../components/auth/TextField'
import { useAuth } from '../hooks/useAuth'
import {
  validateEmail,
  validateName,
  validatePassword,
} from './authValidation'
import './Auth.css'

interface FieldErrors {
  name?: string | null
  email?: string | null
  password?: string | null
  confirm?: string | null
}

interface SignupPageProps {
  onSwitchToLogin: () => void
}

export function SignupPage({ onSwitchToLogin }: SignupPageProps) {
  const { signUp } = useAuth()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [errors, setErrors] = useState<FieldErrors>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  function runValidation(): FieldErrors {
    const fieldErrors: FieldErrors = {
      name: validateName(name),
      email: validateEmail(email),
      password: validatePassword(password),
    }
    if (!fieldErrors.password && confirm !== password) {
      fieldErrors.confirm = 'Passwords do not match.'
    }
    return fieldErrors
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return

    const fieldErrors = runValidation()
    setErrors(fieldErrors)
    setFormError(null)
    setInfo(null)
    const firstInvalid = (
      ['name', 'email', 'password', 'confirm'] as const
    ).find((field) => fieldErrors[field])
    if (firstInvalid) {
      event.currentTarget
        .querySelector<HTMLInputElement>(`input[name="${firstInvalid}"]`)
        ?.focus()
      return
    }

    setSubmitting(true)
    try {
      const result = await signUp(name.trim(), email.trim(), password)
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
      title="Create your account"
      subtitle="Start asking your repositories real questions."
      footer={
        <p className="auth-switch">
          Already have an account?{' '}
          <button type="button" onClick={onSwitchToLogin}>
            Sign in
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
          label="Name"
          name="name"
          value={name}
          onChange={(value) => {
            setName(value)
            if (errors.name) setErrors((e) => ({ ...e, name: null }))
          }}
          onBlur={() => setErrors((e) => ({ ...e, name: validateName(name) }))}
          autoComplete="name"
          error={errors.name}
          autoFocus
        />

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
        />

        <PasswordField
          label="Password"
          name="password"
          value={password}
          onChange={(value) => {
            setPassword(value)
            if (errors.password) setErrors((e) => ({ ...e, password: null }))
            if (errors.confirm) setErrors((e) => ({ ...e, confirm: null }))
          }}
          onBlur={() =>
            setErrors((e) => ({ ...e, password: validatePassword(password) }))
          }
          autoComplete="new-password"
          error={errors.password}
        />

        <PasswordField
          label="Confirm password"
          name="confirm"
          value={confirm}
          onChange={(value) => {
            setConfirm(value)
            if (errors.confirm) setErrors((e) => ({ ...e, confirm: null }))
          }}
          onBlur={() =>
            setErrors((e) =>
              confirm !== password && confirm
                ? { ...e, confirm: 'Passwords do not match.' }
                : { ...e, confirm: null },
            )
          }
          autoComplete="new-password"
          error={errors.confirm}
        />

        <button type="submit" className="auth-submit" disabled={submitting}>
          {submitting && <span className="auth-spinner" aria-hidden="true" />}
          {submitting ? 'Creating account…' : 'Create account'}
        </button>
      </form>
    </AuthLayout>
  )
}
