import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import {
  AUTH_EXPIRED_EVENT,
  authFetch,
  clearToken,
  fetchCurrentUser,
  getToken,
  login,
  register,
  setToken,
} from './authService';

function jsonResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
  } as unknown as Response;
}

describe('authService', () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    localStorage.clear();
    fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  describe('authFetch', () => {
    it("ajoute l'en-tête Authorization quand un jeton est stocké", async () => {
      setToken('abc.def.ghi');
      fetchMock.mockResolvedValue(jsonResponse(200, {}));

      await authFetch('/api/tenders/', { headers: { 'Content-Type': 'application/json' } });

      const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
      expect(init.headers).toEqual({
        'Content-Type': 'application/json',
        Authorization: 'Bearer abc.def.ghi',
      });
    });

    it("n'ajoute pas d'en-tête Authorization sans jeton", async () => {
      fetchMock.mockResolvedValue(jsonResponse(200, {}));

      await authFetch('/api/tenders/');

      const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
      expect(init.headers).toEqual({});
    });

    it('efface le jeton et émet un événement sur une réponse 401', async () => {
      setToken('expire');
      fetchMock.mockResolvedValue(jsonResponse(401, { detail: 'Jeton invalide ou expiré.' }));
      const listener = vi.fn();
      window.addEventListener(AUTH_EXPIRED_EVENT, listener);

      const res = await authFetch('/api/tenders/');

      expect(res.status).toBe(401);
      expect(getToken()).toBeNull();
      expect(listener).toHaveBeenCalledTimes(1);
      window.removeEventListener(AUTH_EXPIRED_EVENT, listener);
    });
  });

  describe('login', () => {
    it("stocke le jeton et retourne l'utilisateur", async () => {
      const user = { id: '1', email: 'a@example.com', full_name: 'A' };
      fetchMock.mockResolvedValue(
        jsonResponse(200, { access_token: 'tok', token_type: 'bearer', expires_in: 3600, user }),
      );

      const result = await login('a@example.com', 'motdepasse123');

      expect(result).toEqual(user);
      expect(getToken()).toBe('tok');
      const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
      expect(url).toBe('/api/auth/login');
      expect(JSON.parse(init.body as string)).toEqual({ email: 'a@example.com', password: 'motdepasse123' });
    });

    it('lève le message du backend sur un 401', async () => {
      fetchMock.mockResolvedValue(jsonResponse(401, { detail: 'Email ou mot de passe incorrect.' }));

      await expect(login('a@example.com', 'faux')).rejects.toThrow('Email ou mot de passe incorrect.');
      expect(getToken()).toBeNull();
    });
  });

  describe('register', () => {
    it('traduit une erreur de validation sur le mot de passe', async () => {
      fetchMock.mockResolvedValue(
        jsonResponse(422, { detail: [{ loc: ['body', 'password'], msg: 'too short' }] }),
      );

      await expect(register('a@example.com', 'court', '')).rejects.toThrow(
        'Le mot de passe doit contenir au moins 8 caractères.',
      );
    });

    it("lève le message du backend quand l'email existe déjà", async () => {
      fetchMock.mockResolvedValue(jsonResponse(409, { detail: 'Un compte existe déjà avec cet email.' }));

      await expect(register('a@example.com', 'motdepasse123', 'A')).rejects.toThrow(
        'Un compte existe déjà avec cet email.',
      );
    });
  });

  describe('fetchCurrentUser', () => {
    it("retourne null sans appeler l'API quand aucun jeton n'est stocké", async () => {
      clearToken();
      expect(await fetchCurrentUser()).toBeNull();
      expect(fetchMock).not.toHaveBeenCalled();
    });

    it("retourne l'utilisateur quand le jeton est valide", async () => {
      setToken('tok');
      const user = { id: '1', email: 'a@example.com', full_name: null };
      fetchMock.mockResolvedValue(jsonResponse(200, user));

      expect(await fetchCurrentUser()).toEqual(user);
    });
  });
});
