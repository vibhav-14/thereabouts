import { addProtocol, type RequestTransformFunction } from 'maplibre-gl'

// The map drops a piece that is still downloading whenever the view moves, and then asks for it again.
// Here every download finishes and is kept, so moving to the pin does not start over.
const KEEP = 60
const TRIES = 3
const TOO_SLOW_MS = 20_000
const DEEPEST = 14 // the map service has no more detail beyond this zoom
const kept = new Map<string, Promise<ArrayBuffer>>()
let pattern = ''

async function download(url: string): Promise<ArrayBuffer> {
  for (let attempt = 1; ; attempt++) {
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(TOO_SLOW_MS) })
      if (!response.ok) throw new Error(`Map piece: ${response.status}`)
      return await response.arrayBuffer()
    } catch (error) {
      if (attempt === TRIES) throw error
      await new Promise((resolve) => setTimeout(resolve, 500 * attempt))
    }
  }
}

function piece(url: string) {
  let found = kept.get(url)
  if (!found) {
    found = download(url)
    kept.set(url, found)
    found.catch(() => kept.delete(url)) // so that it can be asked for again
    if (kept.size > KEEP) kept.delete(kept.keys().next().value!)
  }
  return found
}

addProtocol('kept', async ({ url }) => {
  const data = await piece(url.replace('kept://', 'https://'))
  return { data: data.slice(0) } // a copy, because the map takes the original away
})

export const keepPieces: RequestTransformFunction = (url, type) => {
  if (type !== 'Tile' || !url.startsWith('https://') || !url.endsWith('.pbf')) return { url }
  pattern = url.replace(/\/\d+\/\d+\/\d+\.pbf$/, '/{z}/{x}/{y}.pbf')
  return { url: url.replace('https://', 'kept://') }
}

/** Starts downloading the map around a place before the view gets there. */
export function prepare(lat: number, lon: number, metres: number) {
  if (!pattern) return
  const count = 2 ** DEEPEST
  const north = metres / 110540
  const east = north / Math.cos((lat * Math.PI) / 180)
  const column = (x: number) => Math.floor(((x + 180) / 360) * count)
  const row = (y: number) => Math.floor(((1 - Math.asinh(Math.tan((y * Math.PI) / 180)) / Math.PI) / 2) * count)
  for (let x = column(lon - east); x <= column(lon + east); x++) {
    for (let y = row(lat + north); y <= row(lat - north); y++) {
      piece(pattern.replace('{z}', `${DEEPEST}`).replace('{x}', `${x}`).replace('{y}', `${y}`)).catch(() => {})
    }
  }
}
