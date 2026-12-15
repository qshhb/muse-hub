export type Features = Partial<Record<'secret_dispatch' | 'yolo' | 'external_mcp' | 'webhook', boolean>>

export interface UserOut {
  features?: Features
  id: number
  username: string
  role: 'admin' | 'member'
}
export interface LoginData {
  access_token: string
  token_type: string
  user: UserOut
}
