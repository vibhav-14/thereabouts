import { layers, namedFlavor } from '@protomaps/basemaps'
import { addProtocol, type LayerSpecification, type Map as MapLibre, type StyleSpecification } from 'maplibre-gl'

// The streets around Indiranagar are saved in public/map, so that the page does not wait for another service.
// web/save-map.sh made them. Further out, the map comes from OpenFreeMap.
const AREA: [number, number, number, number] = [77.604, 12.9422, 77.6776, 13.0146] // west, south, east, north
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

const [WEST, SOUTH, EAST, NORTH] = AREA

const column = (lon: number, zoom: number) => Math.floor(((lon + 180) / 360) * 2 ** zoom)
const row = (lat: number, zoom: number) =>
  Math.floor(((1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) / 2) * 2 ** zoom)

/** Starts downloading the map around a place before the view gets there. */
export function prepare(lat: number, lon: number, metres: number) {
  const north = metres / 110540
  const east = north / Math.cos((lat * Math.PI) / 180)
  const left = column(Math.max(WEST, lon - east), DEEPEST)
  const right = column(Math.min(EAST, lon + east), DEEPEST)
  const top = row(Math.min(NORTH, lat + north), DEEPEST)
  const bottom = row(Math.max(SOUTH, lat - north), DEEPEST)
  for (let x = left; x <= right; x++) {
    for (let y = top; y <= bottom; y++) piece(`${DEEPEST}/${x}/${y}`).catch(() => {})
  }
}

const PAPER = '#f2f2f0'
const ROAD = '#ffffff'
const SMALL_ROAD = '#e2e2df'
const GREEN = '#e6eae2'
const COLOURS = {
  ...namedFlavor('white'),
  background: PAPER, earth: PAPER, buildings: '#e8e8e3', water: '#c5cccf', pedestrian: '#ededea',
  park_a: GREEN, park_b: GREEN, wood_a: GREEN, wood_b: GREEN, scrub_a: GREEN, scrub_b: GREEN,
  hospital: '#eeeeeb', school: '#eeeeeb', industrial: '#efefec', military: '#efefec', aerodrome: '#efefec', zoo: '#efefec', glacier: '#efefec', sand: '#efefec',
  highway: ROAD, major: ROAD, link: ROAD, minor_a: SMALL_ROAD, minor_b: SMALL_ROAD, minor_service: '#e9e9e6', other: '#e9e9e6',
  bridges_highway: ROAD, bridges_major: ROAD, bridges_link: ROAD, bridges_minor: SMALL_ROAD, bridges_other: '#e9e9e6',
  highway_casing_early: '#d3d3cf', highway_casing_late: '#d3d3cf', major_casing_early: '#d3d3cf', major_casing_late: '#d3d3cf',
  link_casing: '#d3d3cf', bridges_highway_casing: '#d3d3cf', bridges_major_casing: '#d3d3cf', bridges_link_casing: '#d3d3cf',
  minor_casing: PAPER, minor_service_casing: PAPER, bridges_minor_casing: PAPER, bridges_other_casing: PAPER,
  railway: '#cfcfcb', roads_label_minor: '#6b6b68', roads_label_major: '#5c5c59', subplace_label: '#7a7a76',
  roads_label_minor_halo: PAPER, roads_label_major_halo: ROAD, subplace_label_halo: PAPER, city_label_halo: PAPER,
}

const needsIcons = (layer: LayerSpecification) => layer.type === 'symbol' && layer.layout?.['icon-image'] !== undefined

export function savedMap(): StyleSpecification {
  return {
    version: 8,
    glyphs: `${location.origin}/map/fonts/{fontstack}/{range}.pbf`,
    sources: { saved: { type: 'vector', tiles: ['saved://{z}/{x}/{y}'], bounds: AREA, minzoom: 11, maxzoom: DEEPEST } },
    layers: layers('saved', COLOURS, { lang: 'en' }).filter((layer) => !needsIcons(layer)),
  }
}

/** Whether the saved pieces fill the whole view. They reach a little past AREA, more so when zoomed out. */
function covers(view: MapLibre) {
  const seen = view.getBounds()
  const zoom = Math.min(DEEPEST, Math.floor(view.getZoom()))
  return (
    column(seen.getWest(), zoom) >= column(WEST, zoom) && column(seen.getEast(), zoom) <= column(EAST, zoom) &&
    row(seen.getNorth(), zoom) >= row(NORTH, zoom) && row(seen.getSouth(), zoom) <= row(SOUTH, zoom)
  )
}

/** Adds the live map under ours the first time someone looks further out. Ours covers it wherever we have streets. */
export function addLiveMap(view: MapLibre) {
  let asked = false
  async function look() {
    if (asked || covers(view)) return
    asked = true
    try {
      const style: StyleSpecification = await (await fetch(LIVE)).json()
      view.addSource('live', style.sources.openmaptiles)
      for (const layer of style.layers) {
        if (!('source' in layer) || layer.source !== 'openmaptiles' || needsIcons(layer)) continue
        const own = { ...layer, id: `live-${layer.id}`, source: 'live' } as LayerSpecification
        if (own.type === 'symbol') own.layout = { ...own.layout, 'text-font': ['Noto Sans Regular'] } // a font we have saved
        view.addLayer(own, 'earth')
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
