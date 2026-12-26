import type { Point } from './api'

export const googleMaps = ([lat, lon]: Point) => `https://www.google.com/maps/search/?api=1&query=${lat},${lon}`

/** What the other person gets. It says how sure the pin is, because they cannot see the circle. */
export const message = (said: string, pin: Point, radius: number, close: boolean) =>
  [
    `The way: "${said.trim()}"`,
    `Pin: ${googleMaps(pin)}`,
    close ? `Likely within ${radius} m of the pin.` : `The pin is only a rough guess, within about ${radius} m. Call if you get lost.`,
  ].join('\n')

/** WhatsApp opens with the message written. The person still picks the chat and presses send. */
export const whatsApp = (message: string) => `https://wa.me/?text=${encodeURIComponent(message)}`
