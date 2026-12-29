import type { Point } from './api'

export const googleMaps = ([lat, lon]: Point) => `https://www.google.com/maps/search/?api=1&query=${lat},${lon}`

/** Opens the route from where the person is now. */
export const startThere = ([lat, lon]: Point) => `https://www.google.com/maps/dir/?api=1&destination=${lat},${lon}`

export interface Sure {
  placed: boolean // someone put the pin there themselves
  close: boolean
  radius: number
}

/** What the other person gets. It says how sure the pin is, because they cannot see the circle. */
export const message = (way: string, pin: Point, link: string, { placed, close, radius }: Sure) =>
  [
    way,
    `See the way: ${link}`,
    `Pin: ${googleMaps(pin)}`,
    placed
      ? 'I placed this pin myself.'
      : close
        ? `Likely within ${radius} m of the pin.`
        : `The pin is only a rough guess, within about ${radius} m. Call if you get lost.`,
  ].join('\n')

/** Their own words, with the landmark they added at the end. */
export const ownWords = (said: string, added?: string) => `The way: "${said.trim()}"${added ? `\nIt is ${added}.` : ''}`

/** WhatsApp opens with the message written. The person still picks the chat and presses send. */
export const whatsApp = (message: string) => `https://wa.me/?text=${encodeURIComponent(message)}`
