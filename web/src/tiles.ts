import { layers, namedFlavor } from '@protomaps/basemaps'
import { addProtocol, type LayerSpecification, type LngLat, type Map as MapLibre, type StyleSpecification } from 'maplibre-gl'
import boxes from './saved.json'

// The streets of each area are saved in public/map, so that the page does not wait for another service.
// web/save-map.sh made them. Anywhere else, the map comes from OpenFreeMap.
type Box = [west: number, south: number, east: number, north: number]
const SAVED = Object.entries(boxes) as [string, Box][]
const DEEPEST = 15
const LIVE = 'https://tiles.openfreemap.org/styles/positron'

// The map drops a piece that is still downloading whenever the view moves, and then asks for it again.
// Here every download finishes and is kept, so moving to the pin does not start over.
const TRIES = 3
const TOO_SLOW_MS = 20_000
const kept = new Map<string, Promise<ArrayBuffer>>()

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

function piece(name: string) {
  let found = kept.get(name)
  if (!found) {
    found = download(`/map/pieces/${name}.mvt`)
    kept.set(name, found)
    found.catch(() => kept.delete(name)) // so that it can be asked for again
  }
  return found
}

addProtocol('saved', async ({ url }) => {
  const data = await piece(url.replace('saved://', ''))
  return { data: data.slice(0) } // a copy, because the map takes the original away
})

const savedAround = (lat: number, lon: number) =>
  SAVED.find(([, [west, south, east, north]]) => lon >= west && lon <= east && lat >= south && lat <= north)

const column = (lon: number, zoom: number) => Math.floor(((lon + 180) / 360) * 2 ** zoom)
const row = (lat: number, zoom: number) =>
  Math.floor(((1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) / 2) * 2 ** zoom)

/** Starts downloading the map around a place before the view gets there. */
export function prepare(lat: number, lon: number, metres: number) {
  const area = savedAround(lat, lon)
  if (!area) return
  const [key, [west, south, east, north]] = area
  const up = metres / 110540
  const side = up / Math.cos((lat * Math.PI) / 180)
  const left = column(Math.max(west, lon - side), DEEPEST)
  const right = column(Math.min(east, lon + side), DEEPEST)
  const top = row(Math.min(north, lat + up), DEEPEST)
  const bottom = row(Math.max(south, lat - up), DEEPEST)
  for (let x = left; x <= right; x++) {
    for (let y = top; y <= bottom; y++) piece(`${key}/${DEEPEST}/${x}/${y}`).catch(() => {})
  }
}

const LAND = '#18212b'
const BUILDING = '#1f2a36'
const ROAD = '#465566'
const SMALL_ROAD = '#2f3c4a'
const LANE = '#283440'
const GREEN = '#1a2a2c'
const WATER = '#102c40'
const NAME = '#b4bfca'
const AREA_NAME = '#93a1af'
const COLOURS = {
  ...namedFlavor('black'),
  background: LAND, earth: LAND, buildings: BUILDING, water: WATER, pedestrian: LAND, pier: LANE, runway: LANE,
  park_a: GREEN, park_b: GREEN, wood_a: GREEN, wood_b: GREEN, scrub_a: GREEN, scrub_b: GREEN,
  hospital: LAND, school: LAND, industrial: LAND, military: LAND, aerodrome: LAND, zoo: LAND, glacier: LAND, sand: LAND, beach: LAND,
  highway: ROAD, major: ROAD, link: ROAD, minor_a: SMALL_ROAD, minor_b: SMALL_ROAD, minor_service: LANE, other: LANE,
  bridges_highway: ROAD, bridges_major: ROAD, bridges_link: ROAD, bridges_minor: SMALL_ROAD, bridges_other: LANE,
  tunnel_highway: SMALL_ROAD, tunnel_major: SMALL_ROAD, tunnel_link: SMALL_ROAD, tunnel_minor: LANE, tunnel_other: LANE,
  highway_casing_early: LAND, highway_casing_late: LAND, major_casing_early: LAND, major_casing_late: LAND, link_casing: LAND,
  bridges_highway_casing: LAND, bridges_major_casing: LAND, bridges_link_casing: LAND, bridges_minor_casing: LAND, bridges_other_casing: LAND,
  minor_casing: LAND, minor_service_casing: LAND, railway: '#3b4754', boundaries: '#3b4754',
  roads_label_minor: NAME, roads_label_major: '#d5dce3', subplace_label: AREA_NAME, city_label: NAME,
  roads_label_minor_halo: LAND, roads_label_major_halo: LAND, subplace_label_halo: LAND, city_label_halo: LAND,
}

/** The live map in our colours, so that its edge with ours hardly shows. */
function atNight(layer: LayerSpecification): LayerSpecification {
  const about = 'source-layer' in layer ? (layer['source-layer'] ?? '') : ''
  if (layer.type === 'symbol') return { ...layer, paint: { 'text-color': about === 'place' ? AREA_NAME : NAME, 'text-halo-color': LAND, 'text-halo-width': 1 } }
  if (layer.type === 'fill') {
    const colour = { water: WATER, building: BUILDING, park: GREEN, landcover: GREEN }[about] ?? LAND
    return { ...layer, paint: { 'fill-color': colour } }
  }
  if (layer.type === 'line') {
    const width = layer.paint?.['line-width']
    const colour = about === 'waterway' ? WATER : layer.id.includes('casing') ? LAND : /motorway|major/.test(layer.id) ? ROAD : SMALL_ROAD
    return { ...layer, paint: { 'line-color': colour, ...(width !== undefined && { 'line-width': width }) } }
  }
  return layer
}

const needsIcons = (layer: LayerSpecification) => layer.type === 'symbol' && layer.layout?.['icon-image'] !== undefined

export function savedMap(centre: LngLat): StyleSpecification {
  const [key, bounds] = savedAround(centre.lat, centre.lng) ?? ['', [0, 0, 0, 0] as Box] // without one, only the live map shows
  return {
    version: 8,
    glyphs: `${location.origin}/map/fonts/{fontstack}/{range}.pbf`,
    sources: { saved: { type: 'vector', tiles: [`saved://${key}/{z}/{x}/{y}`], bounds, minzoom: 11, maxzoom: DEEPEST } },
    layers: layers('saved', COLOURS, { lang: 'en' }).filter((layer) => !needsIcons(layer)),
  }
}

/** Whether the saved pieces fill the whole view. They reach a little past the box, more so when zoomed out. */
function covers(view: MapLibre, [west, south, east, north]: Box) {
  const seen = view.getBounds()
  const zoom = Math.min(DEEPEST, Math.floor(view.getZoom()))
  return (
    column(seen.getWest(), zoom) >= column(west, zoom) && column(seen.getEast(), zoom) <= column(east, zoom) &&
    row(seen.getNorth(), zoom) >= row(north, zoom) && row(seen.getSouth(), zoom) <= row(south, zoom)
  )
}

/** Adds the live map under ours the first time someone looks further out. Ours covers it wherever we have streets. */
export function addLiveMap(view: MapLibre, centre: LngLat, onAdded: () => void) {
  const box = savedAround(centre.lat, centre.lng)?.[1]
  let asked = false
  async function look() {
    if (asked || (box && covers(view, box))) return
    asked = true
    try {
      const style: StyleSpecification = await (await fetch(LIVE)).json()
      view.addSource('live', style.sources.openmaptiles)
      onAdded()
      for (const layer of style.layers) {
        if (!('source' in layer) || layer.source !== 'openmaptiles' || needsIcons(layer)) continue
        const own = { ...layer, id: `live-${layer.id}`, source: 'live' } as LayerSpecification
        if (own.type === 'symbol') own.layout = { ...own.layout, 'text-font': ['Noto Sans Regular'] } // a font we have saved
        view.addLayer(atNight(own), 'earth')
      }
    } catch {
      asked = false // our own streets still work, so try again when the view next moves
    }
  }
  view.once('load', () => {
    look()
    view.on('moveend', look)
  })
}
