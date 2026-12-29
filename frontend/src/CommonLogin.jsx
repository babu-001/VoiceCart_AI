import React, { useState } from 'react';
import './CommonLogin.css';

async function readResponse(response) {
  const data = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((issue) => issue.msg).join(' ')
      : data.detail;
    throw new Error(detail || 'The request could not be completed.');
  }
  return data;
}

const EMPTY_FIELDS = {
  fullName: '',
  email: '',
  password: '',
  confirmPassword: '',
};

export default function CommonLogin() {
  const query = new URLSearchParams(window.location.search);
  const [role, setRole] = useState(query.get('mode') === 'admin' ? 'admin' : 'user');
  const [registering, setRegistering] = useState(false);
  const [fields, setFields] = useState(EMPTY_FIELDS);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const changeRole = (selectedRole) => {
    setRole(selectedRole);
    window.history.replaceState(null, '', selectedRole === 'admin' ? '/?mode=admin' : '/');
    setRegistering(false);
    setFields(EMPTY_FIELDS);
    setError('');
    setNotice('');
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');

    if (registering && fields.password !== fields.confirmPassword) {
      setError('Passwords do not match.');
      setBusy(false);
      return;
    }

    const userRegistration = {
      full_name: fields.fullName,
      email: fields.email,
      password: fields.password,
      confirm_password: fields.confirmPassword,
    };
    try {
      if (role === 'user' && registering) {
        await readResponse(await fetch('/api/user/register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(userRegistration),
        }));
        setRegistering(false);
        setFields({
          ...EMPTY_FIELDS,
          email: fields.email,
        });
        setNotice('Account created. Sign in to continue.');
        return;
      }

      if (role === 'admin') {
        await readResponse(await fetch('/api/admin/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: fields.email, password: fields.password }),
        }));
        localStorage.removeItem('voicecart-user-session-id');
        window.location.assign('/admin/dashboard');
      } else {
        const session = await readResponse(await fetch('/api/user/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: fields.email, password: fields.password }),
        }));
        localStorage.setItem('voicecart-user-session-id', session.id);
        window.location.assign('/shop');
      }
    } catch (submitError) {
      setError(submitError.message);
    } finally {
      setBusy(false);
    }
  };

  const updateField = (field) => (event) => {
    setFields((current) => ({ ...current, [field]: event.target.value }));
  };

  return (
    <main className="login-shell">
      <a className="login-brand" href="/">VOICECART<span>AI SHOPPING ASSISTANT</span></a>
      <section className="login-panel" aria-labelledby="login-title">
        <p className="login-eyebrow">WELCOME</p>
        <h1 id="login-title">
          {role === 'user' && registering
            ? 'Create your account'
            : role === 'admin'
              ? 'Sign in to VoiceCart Admin'
              : 'Sign in to VoiceCart'}
        </h1>
        <div className="login-role-options" role="group" aria-label="Choose account type">
          <button
            type="button"
            className={`login-role-option ${role === 'user' ? 'active' : ''}`}
            aria-pressed={role === 'user'}
            onClick={() => changeRole('user')}
          >
            User
          </button>
          <button
            type="button"
            className={`login-role-option ${role === 'admin' ? 'active' : ''}`}
            aria-pressed={role === 'admin'}
            onClick={() => changeRole('admin')}
          >
            Admin
          </button>
        </div>
        <p className="login-description">
          {role === 'user' && registering
            ? 'Create an account to start voice shopping.'
            : role === 'admin'
              ? 'Sign in to manage the VoiceCart product catalog.'
              : 'Sign in to continue to your VoiceCart dashboard.'}
        </p>
        {notice && <p className="login-success" role="status">{notice}</p>}
        {error && <p className="login-error" role="alert">{error}</p>}
        <form className="login-form" onSubmit={handleSubmit}>
          {role === 'user' && registering && (
            <label>
              Full Name
              <input
                autoComplete="name"
                maxLength={150}
                required
                value={fields.fullName}
                onChange={updateField('fullName')}
              />
            </label>
          )}
          {role === 'user' ? (
            <label>
              {registering ? 'Email' : 'Email or username'}
              <input
                type={registering ? 'email' : 'text'}
                autoComplete="email"
                maxLength={254}
                required
                value={fields.email}
                onChange={updateField('email')}
              />
            </label>
          ) : (
            <label>
              Email
              <input
                type="email"
                autoComplete="email"
                maxLength={254}
                required
                value={fields.email}
                onChange={updateField('email')}
              />
            </label>
          )}
          <label>
            Password
            <input
              type="password"
              autoComplete={registering ? 'new-password' : 'current-password'}
              minLength={12}
              maxLength={1024}
              required
              value={fields.password}
              onChange={updateField('password')}
            />
          </label>
          {role === 'user' && registering && (
            <label>
              Confirm Password
              <input
                type="password"
                autoComplete="new-password"
                minLength={12}
                maxLength={1024}
                required
                value={fields.confirmPassword}
                onChange={updateField('confirmPassword')}
              />
            </label>
          )}
          {role === 'user' && registering && (
            <p className="login-hint">
              Passwords must contain at least 12 characters.
            </p>
          )}
          <button className="login-submit" type="submit" disabled={busy}>
            {busy ? 'Please wait…' : role === 'user' && registering ? 'Create Account' : `Sign In as ${role === 'admin' ? 'Admin' : 'User'}`}
          </button>
        </form>
        {role === 'user' && (
          <button
            className="login-mode-toggle"
            type="button"
            onClick={() => {
              setRegistering((current) => !current);
              setFields(EMPTY_FIELDS);
              setError('');
              setNotice('');
            }}
          >
            {registering ? 'Already have an account? Sign In' : 'New here? Create Account'}
          </button>
        )}
      </section>
    </main>
  );
}
