export interface CurrentUser {
  id: string
  email: string
  is_active: boolean
  roles: string[]
  display_name?: string | null
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
}
