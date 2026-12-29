import type { Landmark, Language, Point } from './api'

/** What a rider needs to see the way. It travels in the link itself, so nobody has to store it. */
export interface Trip {
  area: string
  steps: Steps
  add: Landmark | null
  pin: Point
  radius: number
  placed: boolean // someone put the pin there themselves
  language: Language | null
}

export interface Steps {
  start: Landmark | null
  moves: { turn: string; after: Landmark | null; nth: number | null; metres: number | null }[]
  end: { near: Landmark | null; side: string | null; metres: number | null } | null
}

type Mark = [kind: string | null, name: string | null] | null
type Packed = [
  area: string,
  pin: Point,
  radius: number,
  placed: 0 | 1,
  language: Language | null,
  start: Mark,
  moves: [turn: string, after: Mark, nth: number | null, metres: number | null][],
  end: [near: Mark, side: string | null, metres: number | null] | null,
  add: Mark,
]

const MARKER = '#to='
const pack = (landmark: Landmark | null): Mark => landmark && [landmark.kind, landmark.name]
const unpack = (mark: Mark): Landmark | null => mark && { kind: mark[0], name: mark[1] }

/** Everything comes after the #, which browsers never send to a server. Directions may lead to a home. */
export function tripLink({ area, steps, add, pin, radius, placed, language }: Trip): string {
  const packed: Packed = [
    area,
    pin,
    radius,
    placed ? 1 : 0,
    language,
    pack(steps.start),
    steps.moves.map(({ turn, after, nth, metres }) => [turn, pack(after), nth, metres]),
    steps.end && [pack(steps.end.near), steps.end.side, steps.end.metres],
    pack(add),
  ]
  const bytes = new TextEncoder().encode(JSON.stringify(packed))
  const letters = btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
  return `${location.origin}/${MARKER}${letters}`
}

/** Undefined if the address is not a link to a place, and null if it is one that got damaged. */
export function readTrip(hash: string): Trip | null | undefined {
  if (!hash.startsWith(MARKER)) return undefined
  try {
    const letters = atob(hash.slice(MARKER.length).replace(/-/g, '+').replace(/_/g, '/'))
    const text = new TextDecoder('utf-8', { fatal: true }).decode(Uint8Array.from(letters, (letter) => letter.charCodeAt(0)))
    const [area, pin, radius, placed, language, start, moves, end, add] = JSON.parse(text) as Packed
    const [lat, lon] = pin
    if (typeof area !== 'string' || ![lat, lon, radius].every(Number.isFinite) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return null
    return {
      area,
      pin: [lat, lon],
      radius,
      placed: placed === 1,
      language: language === 'kannada' || language === 'hindi' ? language : null,
      steps: {
        start: unpack(start),
        moves: moves.map(([turn, after, nth, metres]) => ({ turn, after: unpack(after), nth, metres })),
        end: end && { near: unpack(end[0]), side: end[1], metres: end[2] },
      },
      add: unpack(add),
    }
  } catch {
    return null
  }
}
