export const API_BASE: string = import.meta.env.VITE_API_BASE ?? 'http://localhost:8765'

export type Health = {
  status: string
  version: string
}

export async function getHealth(): Promise<Health> {
  const response = await fetch(`${API_BASE}/health`)
  if (!response.ok) {
    throw new Error(`GET /health failed: ${response.status}`)
  }
  return (await response.json()) as Health
}
