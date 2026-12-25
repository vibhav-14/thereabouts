export type Point = [lat: number, lon: number]
export type Spot = [lat: number, lon: number, share: number]

export interface Start {
  centre: Point
  dots: Point[]
  examples: string[]
}

export interface Stage {
  phrase: string
  known: boolean
  spots: Spot[]
  best: Point | null
  radius: number
}

const OFFLINE = 'Could not reach the server. Check your connection and try again.'

export async function getStart(): Promise<Start> {
  const response = await fetch('/api/start').catch(() => null)
  if (!response?.ok) throw new Error(OFFLINE)
  return response.json()
}

export async function locate(text: string): Promise<Stage[]> {
  const response = await fetch('/api/locate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  }).catch(() => null)
  if (!response) throw new Error(OFFLINE)
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : OFFLINE)
  return body.stages
}
