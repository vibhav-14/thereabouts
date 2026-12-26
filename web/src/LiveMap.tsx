import { LngLatBounds, Map as MapLibre, Marker, setWorkerUrl } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { useEffect, useRef } from 'react'
import type { Point, Stage } from './api'
import { addLiveMap, prepare, savedMap } from './tiles'

setWorkerUrl(workerUrl)

const FADE_MS = 550
const MILESTONE = `<svg width="38" height="48" viewBox="0 0 38 48" aria-hidden="true">
  <path d="M4 46V19a15 15 0 0 1 30 0v27z" fill="#fff" stroke="#151c24" stroke-width="3"/>
  <path d="M5.5 21v-2a13.500 13.500 0 0 1 27 0v2z" fill="#f7c600"/>
  <path d="M4 21h30" stroke="#151c24" stroke-width="3"/>
  <circle cx="19" cy="33" r="4.500" fill="#151c24"/></svg>`

interface Dot {
  lat: number
  lon: number
  from: number
  to: number
  now: number
}

interface Props {
  place: string
  dots: Point[]
  stage: Stage | null
  last: Stage | null // where the view will end up once every phrase has been played
  found: boolean
  onLiveMap: () => void
}

const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches

/** Space the panel covers, so that the pin lands in the part of the map people can see. */
function padding() {
  const wide = innerWidth >= 768
  const panel = document.getElementById('panel')?.getBoundingClientRect()
  return wide
    ? { top: 48, right: 48, bottom: 48, left: (panel?.right ?? 0) + 48 }
    : { top: 72, right: 28, bottom: (panel?.height ?? 0) + 28, left: 28 }
}

function around(dots: Point[]) {
  const area = new LngLatBounds()
  for (const [lat, lon] of dots) area.extend([lon, lat])
  return area
}

export function LiveMap({ place, dots, stage, last, found, onLiveMap }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibre>(null)
  const all = useRef(new Map<string, Dot>())
  const circle = useRef<{ at: Point; radius: number } | null>(null)
  const change = useRef<() => void>(() => {})

  useEffect(() => {
    const view = new MapLibre({
      container: box.current!,
      style: savedMap(around(dots).getCenter()),
      center: around(dots).getCenter(), // for when the panel leaves no room to fit the dots
      zoom: 14,
      bounds: around(dots), // straight away, so that no other view is downloaded first
      fitBoundsOptions: { padding: padding() },
      minZoom: 11,
      maxPitch: 0,
      dragRotate: false,
      attributionControl: false, // credited in the panel, where it never covers anything
    })
    view.touchZoomRotate.disableRotation()
    map.current = view
    addLiveMap(view, around(dots).getCenter(), onLiveMap)

    // Inside the map's own layers, so that the pin is drawn on top of the dots.
    const lit = document.createElement('div')
    lit.className = 'lit'
    lit.hidden = true
    view.getCanvasContainer().append(lit)
    const canvas = document.createElement('canvas')
    canvas.className = 'pointer-events-none absolute top-0 left-0'
    view.getCanvasContainer().append(canvas)
    const pen = canvas.getContext('2d')!
    const colour = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(`--color-${name}`)
    const [lamp, bright, signal] = [colour('lamp'), colour('lamp-bright'), colour('signal')]
    let began = 0
    let frame = 0

    function draw() {
      frame = 0
      const { clientWidth: w, clientHeight: h } = view.getContainer()
      const scale = devicePixelRatio
      if (canvas.style.width !== `${w}px` || canvas.style.height !== `${h}px`) {
        canvas.width = w * scale
        canvas.height = h * scale
        canvas.style.width = `${w}px`
        canvas.style.height = `${h}px`
      }
      pen.setTransform(scale, 0, 0, scale, 0, 0)
      pen.clearRect(0, 0, w, h)

      lit.hidden = !circle.current
      if (circle.current) {
        const { at, radius } = circle.current
        const middle = view.project([at[1], at[0]])
        const edge = view.project([at[1], at[0] + radius / 110540])
        const reach = Math.abs(middle.y - edge.y)
        lit.style.width = lit.style.height = `${2 * reach}px`
        lit.style.transform = `translate(${middle.x - reach}px, ${middle.y - reach}px)`
        pen.beginPath()
        pen.arc(middle.x, middle.y, reach, 0, Math.PI * 2)
        pen.lineWidth = 2.5
        pen.strokeStyle = signal
        pen.stroke()
      }

      const t = reduced() ? 1 : Math.min(1, (performance.now() - began) / FADE_MS)
      const eased = 1 - (1 - t) ** 3
      const zoom = Math.max(0.8, Math.min(1.7, 2 ** ((view.getZoom() - 14) / 2)))
      for (const [key, dot] of all.current) {
        dot.now = dot.from + (dot.to - dot.from) * eased
        if (t === 1 && dot.to === 0) {
          all.current.delete(key)
          continue
        }
        const p = view.project([dot.lon, dot.lat])
        if (p.x < -9 || p.y < -9 || p.x > w + 9 || p.y > h + 9) continue
        pen.globalAlpha = Math.min(1, dot.now * 2.2)
        pen.fillStyle = dot.now > 0.6 ? bright : lamp
        pen.beginPath()
        pen.arc(p.x, p.y, (0.9 + 3.4 * dot.now) * zoom, 0, Math.PI * 2)
        pen.fill()
      }
      pen.globalAlpha = 1
      if (t < 1) ask()
    }
    function ask() {
      frame ||= requestAnimationFrame(draw)
    }
    change.current = () => {
      began = performance.now()
      ask()
    }
    view.on('move', ask)
    view.on('resize', ask)
    ask()
    return () => {
      cancelAnimationFrame(frame)
      view.remove()
    }
  }, [dots])

  useEffect(() => {
    if (last?.best && last.radius <= 500) prepare(...last.best, 2 * Math.max(last.radius, 120))
  }, [last])

  useEffect(() => {
    // Fade by score instead of hiding, because a later phrase can bring a dot back.
    const wanted = new Map<string, [number, number, number]>()
    if (stage) {
      const top = stage.spots[0]?.[2] || 1
      for (const [lat, lon, share] of stage.spots) wanted.set(`${lat},${lon}`, [lat, lon, Math.sqrt(share / top)])
    } else {
      for (const [lat, lon] of dots) wanted.set(`${lat},${lon}`, [lat, lon, 0.3])
    }
    for (const [key, dot] of all.current) {
      dot.from = dot.now
      dot.to = wanted.get(key)?.[2] ?? 0
    }
    for (const [key, [lat, lon, to]] of wanted) {
      if (!all.current.has(key)) all.current.set(key, { lat, lon, from: 0, to, now: 0 })
    }
    circle.current = found && stage?.best ? { at: stage.best, radius: stage.radius } : null
    change.current()

    const view = map.current
    if (!view) return
    const animate = !reduced()
    if (!stage) {
      // Not easeTo: it would keep the padding, and fitBounds below would then add it a second time.
      view.fitBounds(around(dots), { padding: padding(), animate })
      return
    }
    if (!found || !stage.best) return
    const [lat, lon] = stage.best
    const north = Math.max(stage.radius, 120) / 110540
    const east = north / Math.cos((lat * Math.PI) / 180)
    view.fitBounds(new LngLatBounds([lon - east, lat - north], [lon + east, lat + north]), {
      padding: padding(),
      maxZoom: 17,
      duration: 900,
      animate,
    })
    const element = document.createElement('div')
    element.className = 'milestone'
    element.innerHTML = MILESTONE
    const pin = new Marker({ element, anchor: 'bottom' }).setLngLat([lon, lat]).addTo(view)
    return () => {
      pin.remove()
    }
  }, [stage, found, dots])

  return (
    <div className="absolute inset-0" role="img" aria-label={`Map of ${place}, with a dot on every place it could be`}>
      <div ref={box} className="h-full w-full" />
    </div>
  )
}
