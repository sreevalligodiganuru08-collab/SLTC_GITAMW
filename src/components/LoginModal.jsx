import { useMemo, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { ArrowUpRight, Eye, EyeOff, X } from 'lucide-react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { portalApi } from '../lib/portalApi.js'

const initialForm = {
  full_name: '',
  username: '',
  email: '',
  password: '',
  password_confirm: '',
  role: 'student',
  lead_invite_code: '',
}

function passwordScore(password) {
  return [
    password.length >= 8,
    /[A-Z]/.test(password) && /[a-z]/.test(password),
    /\d/.test(password),
    /[^A-Za-z0-9]/.test(password),
  ].filter(Boolean).length
}

function PasswordField({ label, value, onChange, visible, onToggle, autoComplete }) {
  return (
    <label className="portal-password-field">
      {label}
      <span className="portal-password-control">
        <input
          type={visible ? 'text' : 'password'}
          required
          minLength={8}
          value={value}
          onChange={onChange}
          autoComplete={autoComplete}
          placeholder={label === 'Confirm password' ? 'Re-enter your password' : 'At least 8 characters'}
        />
        <button
          type="button"
          className="password-visibility"
          onClick={onToggle}
          aria-label={visible ? 'Hide password' : 'Show password'}
        >
          {visible ? <EyeOff size={16} /> : <Eye size={16} />}
        </button>
      </span>
    </label>
  )
}

export default function LoginModal({ onClose, onAuthenticated }) {
  const [mode, setMode] = useState('login')
  const [form, setForm] = useState(initialForm)
  const [visiblePassword, setVisiblePassword] = useState(false)
  const [visibleConfirmation, setVisibleConfirmation] = useState(false)
  const [visibleInviteCode, setVisibleInviteCode] = useState(false)
  const [statusMessage, setStatusMessage] = useState('')
  const [errorMessage, setErrorMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const strength = useMemo(() => passwordScore(form.password), [form.password])

  const update = (key) => (event) => {
    setForm((current) => ({ ...current, [key]: event.target.value }))
    setErrorMessage('')
    setStatusMessage('')
  }

  const changeMode = (nextMode) => {
    setMode(nextMode)
    setErrorMessage('')
    setStatusMessage('')
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setBusy(true)
    setErrorMessage('')
    setStatusMessage('')
    try {
      if (mode === 'forgot') {
        await portalApi('/api/auth/password-reset/', {
          method: 'POST',
          body: JSON.stringify({ email: form.email }),
        })
        setStatusMessage('If an active Student or Lead account uses that email, a password reset link will be sent.')
      } else if (mode === 'register') {
        if (form.password !== form.password_confirm) {
          throw new Error('Your passwords do not match.')
        }
        await portalApi('/api/auth/register/', {
          method: 'POST',
          body: JSON.stringify(form),
        })
        setStatusMessage('Your account is ready. Sign in to continue.')
        setMode('login')
        setForm((current) => ({ ...initialForm, username: current.username, email: current.email, role: current.role }))
      } else {
        const result = await portalApi('/api/auth/login/', {
          method: 'POST',
          body: JSON.stringify({
            username: form.username,
            email: form.email,
            password: form.password,
            role: form.role,
          }),
        })
        onAuthenticated(result.user)
      }
    } catch (error) {
      setErrorMessage(error.message || 'We could not complete that request.')
    } finally {
      setBusy(false)
    }
  }

  const registerMode = mode === 'register'
  const forgotMode = mode === 'forgot'

  return (
    <motion.div
      className="modal-backdrop"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      onMouseDown={onClose}
    >
      <motion.div
        className="login-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="login-modal-title"
        initial={{ opacity: 0, y: 24, scale: 0.96 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: 18, scale: 0.97 }}
        transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <button className="modal-close" onClick={onClose} aria-label="Close member portal">
          <X size={18} />
        </button>

        <div className="login-brand-pill">
          <img src="/assets/sltc-symbol.png" alt="SLTC" className="login-mark" />
        </div>
        <span className="eyebrow">SLTC MEMBER PORTAL</span>
        <h2 id="login-modal-title">
          {forgotMode ? 'Reset your password.' : registerMode ? 'Join the community.' : 'Sign in to your space.'}
        </h2>
        <p className="muted">
          {forgotMode
            ? 'Enter your account email and we will send a secure reset link if it matches an active Student or Lead account.'
            : registerMode
            ? 'Create your account to learn, build, and grow with SLTC.'
            : 'Select your community role to continue.'}
        </p>

        {!forgotMode && <div className="role-switch" role="tablist" aria-label="Portal role">
          {['student', 'lead'].map((role) => (
            <button
              key={role}
              type="button"
              role="tab"
              aria-selected={form.role === role}
              className={form.role === role ? 'selected' : ''}
              onClick={() => {
                setForm((current) => ({ ...current, role }))
                setErrorMessage('')
                setStatusMessage('')
              }}
            >
              {role === 'student' ? 'Student' : 'Lead'}
            </button>
          ))}
        </div>}

        <AnimatePresence mode="wait" initial={false}>
          <motion.form
            key={mode}
            onSubmit={handleSubmit}
            className="portal-auth-form"
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.18 }}
          >
            {forgotMode ? (
              <label>
                Email address
                <input
                  type="email"
                  required
                  autoComplete="email"
                  value={form.email}
                  onChange={update('email')}
                  placeholder="name@example.com"
                />
              </label>
            ) : registerMode && (
              <label>
                Full name
                <input
                  type="text"
                  required
                  maxLength={160}
                  autoComplete="name"
                  value={form.full_name}
                  onChange={update('full_name')}
                  placeholder="Your full name"
                />
              </label>
            )}
            {!forgotMode && (
              <>
              <label>
              Username
              <input
                type="text"
                required
                minLength={3}
                maxLength={30}
                pattern="[A-Za-z0-9._\-]+"
                autoComplete="username"
                value={form.username}
                onChange={update('username')}
                placeholder="Your SLTC username"
              />
            </label>
            <label>
              Email address
              <input
                type="email"
                required
                autoComplete="email"
                value={form.email}
                onChange={update('email')}
                placeholder="name@example.com"
              />
            </label>
              </>
            )}
            {!forgotMode && <PasswordField
              label="Password"
              value={form.password}
              onChange={update('password')}
              visible={visiblePassword}
              onToggle={() => setVisiblePassword((visible) => !visible)}
              autoComplete={registerMode ? 'new-password' : 'current-password'}
            />}
            {registerMode && (
              <>
                <div className="password-strength" aria-live="polite">
                  <span className={`strength-meter strength-${strength}`} />
                  <small>
                    {form.password.length === 0
                      ? 'Use 8+ characters with a mix of letters, numbers, and symbols.'
                      : ['Needs strengthening', 'Fair strength', 'Good strength', 'Strong password', 'Strong password'][strength]}
                  </small>
                </div>
                <PasswordField
                  label="Confirm password"
                  value={form.password_confirm}
                  onChange={update('password_confirm')}
                  visible={visibleConfirmation}
                  onToggle={() => setVisibleConfirmation((visible) => !visible)}
                  autoComplete="new-password"
                />
                {form.role === 'lead' && (
                  <label>
                    Lead invitation code
                    <span className="portal-password-control">
                      <input
                        type={visibleInviteCode ? 'text' : 'password'}
                        required
                        autoComplete="off"
                        value={form.lead_invite_code}
                        onChange={update('lead_invite_code')}
                        placeholder="Provided by an SLTC administrator"
                      />
                      <button
                        type="button"
                        className="password-visibility"
                        onClick={() => setVisibleInviteCode((visible) => !visible)}
                        aria-label={visibleInviteCode ? 'Hide invitation code' : 'Show invitation code'}
                      >
                        {visibleInviteCode ? <EyeOff size={16} /> : <Eye size={16} />}
                      </button>
                    </span>
                    <small className="portal-field-hint">
                      Lead access is verified by the SLTC server.
                    </small>
                  </label>
                )}
              </>
            )}
            {!forgotMode && !registerMode && <p className="portal-auth-switch portal-forgot-link">
              <button type="button" onClick={() => changeMode('forgot')}>Forgot password?</button>
            </p>}
            <button type="submit" className="button button-primary login-submit" disabled={busy}>
              {busy ? 'Please wait…' : forgotMode ? 'Send reset link' : registerMode ? 'Create account' : `Continue as ${form.role === 'student' ? 'Student' : 'Lead'}`}
              {!busy && <ArrowUpRight size={17} />}
            </button>
            <p className="portal-auth-switch">
              {forgotMode ? 'Remember your password?' : registerMode ? 'Already a member?' : 'New to SLTC?'}{' '}
              <button type="button" onClick={() => changeMode(forgotMode ? 'login' : registerMode ? 'login' : 'register')}>
                {forgotMode || registerMode ? 'Sign in' : 'Register'}
              </button>
            </p>
          </motion.form>
        </AnimatePresence>

        <div className="portal-form-message" aria-live="polite">
          {errorMessage && <p className="portal-error">{errorMessage}</p>}
          {statusMessage && <p className="portal-success">{statusMessage}</p>}
        </div>
      </motion.div>
    </motion.div>
  )
}

export function PasswordResetPage() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [complete, setComplete] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmation, setShowConfirmation] = useState(false)

  const submit = async (event) => {
    event.preventDefault()
    setError('')
    if (password !== confirmation) {
      setError('Your passwords do not match.')
      return
    }
    setBusy(true)
    try {
      await portalApi('/api/auth/password-reset/confirm/', {
        method: 'POST',
        body: JSON.stringify({ uid: searchParams.get('uid'), token: searchParams.get('token'), new_password: password }),
      })
      setComplete(true)
    } catch (resetError) {
      setError(resetError.message || 'This password reset link is invalid or expired.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop password-reset-backdrop">
      <motion.div className="login-modal" role="main" aria-labelledby="password-reset-title" initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }}>
        <div className="login-brand-pill"><img src="/assets/sltc-symbol.png" alt="SLTC" className="login-mark" /></div>
        <span className="eyebrow">SLTC MEMBER PORTAL</span>
        <h2 id="password-reset-title">{complete ? 'Password updated.' : 'Choose a new password.'}</h2>
        {complete ? (
          <>
            <p className="muted">Your password has been reset. Sign in with your new password.</p>
            <button type="button" className="button button-primary login-submit" onClick={() => navigate('/', { replace: true, state: { requireLogin: true } })}>Return to sign in</button>
          </>
        ) : (
          <form onSubmit={submit} className="portal-auth-form">
            <PasswordField label="New password" value={password} onChange={(event) => setPassword(event.target.value)} visible={showPassword} onToggle={() => setShowPassword((visible) => !visible)} autoComplete="new-password" />
            <PasswordField label="Confirm password" value={confirmation} onChange={(event) => setConfirmation(event.target.value)} visible={showConfirmation} onToggle={() => setShowConfirmation((visible) => !visible)} autoComplete="new-password" />
            <button type="submit" className="button button-primary login-submit" disabled={busy}>{busy ? 'Please wait…' : 'Reset password'}<ArrowUpRight size={17} /></button>
            {error && <p className="portal-error" role="alert">{error}</p>}
          </form>
        )}
      </motion.div>
    </div>
  )
}
