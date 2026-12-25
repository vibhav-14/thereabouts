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

export interface Question {
  kind: string
  hindi: string
  english: string
}

export interface Reply {
  kind: string
  yes: boolean | null
}

export interface Found {
  stages: Stage[]
  steps: unknown // only handed back to the server with each reply
  question: Question | null
}

const OFFLINE = 'Could not reach the server. Check your connection and try again.'

export async function getStart(): Promise<Start> {
  const response = await fetch('/api/start').catch(() => null)
  if (!response?.ok) throw new Error(OFFLINE)
  return response.json()
}

export const locate = (text: string) => post<Found>('/api/locate', { text })

export const answer = (steps: unknown, replies: Reply[]) =>
  post<{ stage: Stage; question: Question | null }>('/api/answer', { steps, replies })

export const spoken = (question: Question) => `/api/say?kind=${question.kind}`

async function post<T>(url: string, data: unknown): Promise<T> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  }).catch(() => null)
  if (!response) throw new Error(OFFLINE)
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : OFFLINE)
  return body
}
