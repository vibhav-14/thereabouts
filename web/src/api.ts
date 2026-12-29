import type { Steps, Trip } from './link'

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
export interface Landmark {
  kind: string | null
  name: string | null
}

export interface Question extends Landmark {
  hindi: string
  english: string
}

/** What a rider's link shows. Null if the link is damaged. */
export async function openTrip({ area, steps, add, pin }: Trip, sure: boolean): Promise<{ phrases: string[]; way: Way } | null> {
  const response = await send('/api/open', { area, steps, add, pin, sure })
  if (response?.status === 422) return null
  if (!response) throw new Error(OFFLINE)
  if (!response.ok) throw new Error(await reason(response))
  return response.json()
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
  steps: Steps // handed back to the server with each reply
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

/** Whether the words alone lead to the pin. "places" is how many places they fit on our map. */
export interface Check {
  clear: boolean
  places: number
  add: (Landmark & { english: string }) | null
}

/** Null if it cannot be checked. The pin can still be sent. */
export async function checkWords(area: string, steps: unknown, pin: Point): Promise<Check | null> {
  const response = await send('/api/clear', { area, steps, pin })
  return response?.ok ? response.json().catch(() => null) : null
}

export type Language = 'kannada' | 'hindi'

export interface Retold {
  language: Language
  text: string
  ticket: string // proves to the server that it wrote the text, when we ask for the voice
}

export const retell = async (area: string, steps: unknown, add: Landmark | null, language: Language): Promise<Retold> => ({
  language,
  ...(await post<{ text: string; ticket: string }>('/api/retell', { area, steps, language, add: add && { kind: add.kind, name: add.name } })),
})

export async function retoldVoice(retold: Retold): Promise<Blob> {
  const response = await send('/api/retell/voice', retold)
  if (!response) throw new Error(OFFLINE)
  if (!response.ok) throw new Error(await reason(response))
  return response.blob()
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
  if (!response.ok) throw new Error(await reason(response))
  return response.json().catch(() => null)
}

/** What the server says went wrong, such as having no credits left today. */
async function reason(response: Response): Promise<string> {
  const body = await response.json().catch(() => null)
  return typeof body?.detail === 'string' ? body.detail : OFFLINE
}
