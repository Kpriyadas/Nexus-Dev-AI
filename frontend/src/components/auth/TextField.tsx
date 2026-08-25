import { useId, useState } from 'react'

export interface TextFieldProps {
  label: string
  value: string
  onChange: (value: string) => void
  type?: string
  name?: string
  autoComplete?: string
  error?: string | null
  autoFocus?: boolean
  onBlur?: () => void
}

export function TextField({
  label,
  value,
  onChange,
  type = 'text',
  name,
  autoComplete,
  error,
  autoFocus,
  onBlur,
}: TextFieldProps) {
  const id = useId()
  const messageId = `${id}-message`

  return (
    <div className={`auth-field${error ? ' has-error' : ''}`}>
      <input
        id={id}
        name={name}
        type={type}
        className="auth-input"
        placeholder=" "
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onBlur={onBlur}
        autoComplete={autoComplete}
        autoFocus={autoFocus}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? messageId : undefined}
      />
      <label htmlFor={id} className="auth-label">
        {label}
      </label>
      {error && (
        <p className="auth-field-message" id={messageId} role="alert">
          {error}
        </p>
      )}
    </div>
  )
}

interface EyeIconProps {
  off?: boolean
}

function EyeIcon({ off }: EyeIconProps) {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z" />
      <circle cx="12" cy="12" r="3" />
      {off && <line x1="4" y1="4" x2="20" y2="20" />}
    </svg>
  )
}

type PasswordFieldProps = Omit<TextFieldProps, 'type'>

export function PasswordField(props: PasswordFieldProps) {
  const [visible, setVisible] = useState(false)

  return (
    <div className="auth-password-wrap">
      <TextField {...props} type={visible ? 'text' : 'password'} />
      <button
        type="button"
        className="auth-password-toggle"
        onClick={() => setVisible((current) => !current)}
        aria-label={visible ? 'Hide password' : 'Show password'}
        aria-pressed={visible}
      >
        <EyeIcon off={visible} />
      </button>
    </div>
  )
}
