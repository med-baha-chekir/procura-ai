import { useState } from 'react';
import type { FormEvent } from 'react';
import { Building2 } from 'lucide-react';
import { useAuth } from '@/context/AuthContext';

type Mode = 'login' | 'register';

export default function Login() {
  const { login, register } = useAuth();
  const [mode, setMode] = useState<Mode>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const isRegister = mode === 'register';

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (isRegister && password.length < 8) {
      setError('Le mot de passe doit contenir au moins 8 caractères.');
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      if (isRegister) await register(email.trim(), password, fullName.trim());
      else await login(email.trim(), password);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Une erreur est survenue.');
    } finally {
      setSubmitting(false);
    }
  };

  const switchMode = () => {
    setMode(isRegister ? 'login' : 'register');
    setError(null);
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-background px-4">
      <div className="w-[400px] max-w-full bg-surface rounded-lg shadow-overlay px-8 pt-8 pb-6">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-10 h-10 rounded-md bg-primary-dark text-white flex items-center justify-center">
            <Building2 size={20} />
          </div>
          <div>
            <h1 className="text-lg font-bold text-primary-dark leading-6">Procura AI</h1>
            <p className="text-xs text-on-surface-variant">Gestion des appels d'offres</p>
          </div>
        </div>

        <h2 className="text-base font-bold text-on-surface mb-4">
          {isRegister ? 'Créer un compte' : 'Connexion'}
        </h2>

        <form onSubmit={handleSubmit} noValidate>
          {isRegister && (
            <div className="field">
              <label htmlFor="auth-fullname">Nom complet</label>
              <input
                id="auth-fullname"
                type="text"
                autoComplete="name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>
          )}

          <div className="field">
            <label htmlFor="auth-email">Email</label>
            <input
              id="auth-email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoFocus
            />
          </div>

          <div className="field">
            <label htmlFor="auth-password">Mot de passe</label>
            <input
              id="auth-password"
              type="password"
              autoComplete={isRegister ? 'new-password' : 'current-password'}
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          {error && <p role="alert" className="text-danger text-sm mb-3">{error}</p>}

          <button
            type="submit"
            className="btn btn--primary w-full justify-center"
            disabled={submitting || !email || !password}
          >
            {submitting ? 'Veuillez patienter…' : isRegister ? "S'inscrire" : 'Se connecter'}
          </button>
        </form>

        <p className="text-sm text-on-surface-variant mt-4 text-center">
          {isRegister ? 'Déjà un compte ?' : 'Pas encore de compte ?'}{' '}
          <button type="button" className="link-btn" onClick={switchMode}>
            {isRegister ? 'Se connecter' : 'Créer un compte'}
          </button>
        </p>
      </div>
    </div>
  );
}
