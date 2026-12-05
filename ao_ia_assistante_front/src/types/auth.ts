export interface AuthUser {
  id: string;
  email: string;
  full_name: string | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
  user: AuthUser;
}
