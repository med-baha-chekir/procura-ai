import type { AuthUser, TokenResponse } from '@/types/auth';

const API_URL = '/api';
const TOKEN_KEY = 'procura_token';

/** Événement émis quand le backend refuse le jeton (401) : l'app revient à l'écran de connexion. */
export const AUTH_EXPIRED_EVENT = 'procura:auth-expired';

// --- Stockage du jeton ---

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

/**
 * `fetch` authentifié : ajoute `Authorization: Bearer <jeton>` si un jeton est stocké.
 * Sur une réponse 401, efface le jeton et prévient l'application (retour à la connexion).
 */
export async function authFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const token = getToken();
  const headers: Record<string, string> = { ...(init.headers as Record<string, string> | undefined) };
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(url, { ...init, headers });

  if (res.status === 401 && token) {
    clearToken();
    window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
  }
  return res;
}

// --- Appels d'authentification ---

async function errorMessage(res: Response, fallback: string): Promise<string> {
  const body = (await res.json().catch(() => null)) as { detail?: unknown } | null;
  const detail = body?.detail;
  if (typeof detail === 'string') return detail;
  // Erreurs de validation FastAPI (422) : liste de { msg, loc }.
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string; loc?: unknown[] };
    const field = first.loc?.[first.loc.length - 1];
    if (field === 'email') return 'Adresse email invalide.';
    if (field === 'password') return 'Le mot de passe doit contenir au moins 8 caractères.';
    return first.msg ?? fallback;
  }
  return fallback;
}

export async function login(email: string, password: string): Promise<AuthUser> {
  const res = await fetch(`${API_URL}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) throw new Error(await errorMessage(res, 'Connexion impossible.'));

  const data = (await res.json()) as TokenResponse;
  setToken(data.access_token);
  return data.user;
}

export async function register(email: string, password: string, fullName: string): Promise<void> {
  const res = await fetch(`${API_URL}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password, full_name: fullName || undefined }),
  });
  if (!res.ok) throw new Error(await errorMessage(res, "Inscription impossible."));
}

/** Retourne l'utilisateur du jeton stocké, ou null si aucun jeton / jeton refusé. */
export async function fetchCurrentUser(): Promise<AuthUser | null> {
  if (!getToken()) return null;
  const res = await authFetch(`${API_URL}/auth/me`);
  if (!res.ok) return null;
  return (await res.json()) as AuthUser;
}
