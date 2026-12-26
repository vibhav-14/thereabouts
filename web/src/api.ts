export type Point = [lat: number, lon: number]
export type Spot = [lat: number, lon: number, share: number]

export interface Area {
  key: string
  name: string
}

export interface Start {
  area: string
  areas: Area[]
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

// A kind alone is any temple, with a name it is that temple, and a name alone is a street.
interface Landmark {
  kind: string | null
  name: string | null
}

export interface Question extends Landmark {
  hindi: string
  english: string
}

export interface Reply extends Landmark {
  yes: boolean | null
}

/** How to walk to the pin. The line is empty when the answer is too unsure to draw one. */
export interface Way {
  line: Point[]
  landmarks: { phrase: number; name: string; at: Point }[]
}

/** A landmark noticed while someone is still speaking. One without a name is a kind, such as every temple. */
export interface Heard {
  name: string | null
  at: Point[]
}

export interface Found {
  stages: Stage[]
  way: Way
  steps: unknown // only handed back to the server with each reply
  question: Question | null
}

const OFFLINE = 'Could not reach the server. Check your connection and try again.'

export async function getStart(area: string): Promise<Start> {
  const response = await fetch(`/api/start?${new URLSearchParams({ area })}`).catch(() => null)
  if (!response?.ok) throw new Error(OFFLINE)
  return response.json()
}

export const locate = (area: string, text: string) => post<Found>('/api/locate', { area, text })

export const answer = (area: string, steps: unknown, replies: Reply[]) =>
  post<{ stage: Stage; way: Way; question: Question | null }>('/api/answer', { area, steps, replies })

/** The question read aloud, or null if it cannot be. The text and buttons still work without it. */
export async function spoken(area: string, { kind, name }: Question): Promise<Blob | null> {
  const response = await send('/api/say', { area, kind, name })
  return response?.ok ? response.blob().catch(() => null) : null
}

const send = (url: string, data: unknown) =>
  fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  }).catch(() => null)

async function post<T>(url: string, data: unknown): Promise<T> {
  const response = await send(url, data)
  if (!response) throw new Error(OFFLINE)
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : OFFLINE)
  return body
}
