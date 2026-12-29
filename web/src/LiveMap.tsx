import { LngLatBounds, Map as MapLibre, Marker, setWorkerUrl } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { useEffect, useRef } from 'react'
import type { Heard, Point, Stage, Way } from './api'
import { addLiveMap, prepare, savedMap } from './tiles'

setWorkerUrl(workerUrl)

const FADE_MS = 550
const WALK_MS = 1000 // for the line to reach the pin. The same as .at-end in index.css
const BESIDE = 90 // metres. Lights this close to a landmark someone names light up with it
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
  way: Way | null
  shown: number
  noticed: Heard[] // while someone is still speaking
  movable: boolean // the pin can be dragged
  moved: Point | null // where someone put it
  onMove: (to: Point) => void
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

/** Metres, which is near enough at the size of a neighbourhood. */
function apart([a, b]: Point, [c, d]: Point) {
  return Math.hypot((a - c) * 110540, (b - d) * 111320 * Math.cos((a * Math.PI) / 180))
}

interface Label {
  name: string | null
  at: Point
}

export function LiveMap({ place, dots, stage, last, found, way, shown, noticed, movable, moved, onMove, onLiveMap }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibre>(null)
  const all = useRef(new Map<string, Dot>())
  const circle = useRef<{ at: Point; radius: number } | null>(null)
  const line = useRef<{ points: Point[]; began: number }>({ points: [], began: 0 })
  const labels = useRef<Label[]>([])
  const whole = useRef<Point[]>(null) // the dots the view already fits, if it does
  const change = useRef<() => void>(() => {})
  const pin = useRef<Marker>(null)
  const move = useRef(onMove)
  move.current = onMove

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
    const [lamp, bright, signal, night, moon] = ['lamp', 'lamp-bright', 'signal', 'night', 'moon'].map(colour)
    const font = `600 14px ${getComputedStyle(document.documentElement).getPropertyValue('--font-sans')}`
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

      const { points, began: left } = line.current
      const walked = reduced() || points.length < 2 ? 1 : Math.min(1, (performance.now() - left) / WALK_MS)
      lit.hidden = !circle.current || walked < 1
      if (circle.current && walked === 1) {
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
      if (points.length > 1) drawWay(points.map(([lat, lon]) => view.project([lon, lat])), 1 - (1 - walked) ** 2)
      drawLabels(w, h)
      if (t < 1 || walked < 1) ask()
    }

    function drawWay(at: { x: number; y: number }[], share: number) {
      const lengths = at.slice(1).map((p, i) => Math.hypot(p.x - at[i].x, p.y - at[i].y))
      let left = share * lengths.reduce((a, b) => a + b, 0)
      pen.beginPath()
      pen.moveTo(at[0].x, at[0].y)
      for (let i = 0; i < lengths.length && left > 0; i++) {
        const part = Math.min(1, left / (lengths[i] || 1))
        pen.lineTo(at[i].x + (at[i + 1].x - at[i].x) * part, at[i].y + (at[i + 1].y - at[i].y) * part)
        left -= lengths[i]
      }
      pen.lineJoin = pen.lineCap = 'round'
      for (const [width, colour] of [[9, night], [5, signal]] as const) {
        pen.lineWidth = width
        pen.strokeStyle = colour
        pen.stroke()
      }
      pen.beginPath()
      pen.arc(at[0].x, at[0].y, 6, 0, Math.PI * 2)
      pen.fillStyle = night
      pen.fill()
      pen.lineWidth = 4
      pen.stroke()
    }

    /** Names beside their landmarks. One that would cover the pin or another name is left out, but keeps its dot. */
    function drawLabels(w: number, h: number) {
      const edge = padding()
      const taken: number[][] = []
      if (pin.current) {
        const { x, y } = view.project(pin.current.getLngLat())
        taken.push([x - 19, y - 48, x + 19, y])
      }
      const spots = labels.current.map(({ name, at }) => ({ name, ...view.project([at[1], at[0]]) }))
      for (const { x, y } of spots) {
        pen.beginPath()
        pen.arc(x, y, 5, 0, Math.PI * 2)
        pen.fillStyle = moon
        pen.fill()
        pen.lineWidth = 2
        pen.strokeStyle = night
        pen.stroke()
      }
      const corners = line.current.points.map(([lat, lon]) => view.project([lon, lat]))
      const walk = corners.flatMap((p, i) => {
        const next = corners[i + 1] ?? p
        return [0, 0.25, 0.5, 0.75].map((t) => ({ x: p.x + (next.x - p.x) * t, y: p.y + (next.y - p.y) * t }))
      })
      pen.font = font
      pen.textBaseline = 'middle'
      for (const { name, x, y } of spots) {
        if (!name) continue
        const wide = pen.measureText(name).width + 16
        const free = [[x + 10, y - 13], [x - 10 - wide, y - 13], [x - wide / 2, y + 10], [x - wide / 2, y - 36]].filter(
          ([left, top]) =>
            left > 4 && top > 52 && left + wide < w - 4 && top + 26 < h - (innerWidth < 768 ? edge.bottom - 28 : 4) &&
            !(innerWidth >= 768 && left < edge.left - 48 && top + 26 > (document.getElementById('panel')?.offsetTop ?? h)) &&
            taken.every(([l, t, r, b]) => left > r || left + wide < l || top > b || top + 26 < t),
        )
        if (!free.length) continue
        const [left, top] = free.find(([l, t]) => !walk.some((p) => p.x > l - 4 && p.x < l + wide + 4 && p.y > t - 4 && p.y < t + 30)) ?? free[0]
        taken.push([left, top, left + wide, top + 26])
        pen.beginPath()
        pen.roundRect(left, top, wide, 26, 6)
        pen.fillStyle = night
        pen.fill()
        pen.fillStyle = moon
        pen.fillText(name, left + 8, top + 14)
      }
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
    if (!last?.best || last.radius > 500) return
    const furthest = Math.max(0, ...(way?.line ?? []).map((at) => apart(at, last.best!)))
    if (furthest < 700) prepare(...last.best, Math.max(2 * last.radius, 240, furthest))
  }, [last, way])

  useEffect(() => {
    labels.current = stage
      ? (way?.landmarks ?? []).filter(({ phrase }) => phrase < shown)
      : noticed.flatMap(({ name, at }) => (name && at.length < 4 ? [{ name, at: at[0] }] : []))
    change.current()
  }, [stage, way, shown, noticed])

  useEffect(() => {
    // Fade by score instead of hiding, because a later phrase can bring a dot back.
    const wanted = new Map<string, [number, number, number]>()
    if (stage) {
      const top = stage.spots[0]?.[2] || 1
      for (const [lat, lon, share] of stage.spots) wanted.set(`${lat},${lon}`, [lat, lon, Math.sqrt(share / top)])
    } else {
      const heard = noticed.flatMap(({ name, at }) => at.map((place) => ({ place, light: name ? 1 : 0.62 })))
      for (const [lat, lon] of dots) {
        const near = heard.filter(({ place }) => apart(place, [lat, lon]) < BESIDE).map(({ light }) => light)
        wanted.set(`${lat},${lon}`, [lat, lon, heard.length ? Math.max(0.1, ...near) : 0.3])
      }
    }
    for (const [key, dot] of all.current) {
      dot.from = dot.now
      dot.to = wanted.get(key)?.[2] ?? 0
    }
    for (const [key, [lat, lon, to]] of wanted) {
      if (!all.current.has(key)) all.current.set(key, { lat, lon, from: 0, to, now: 0 })
    }
    circle.current = found && stage?.best ? { at: stage.best, radius: stage.radius } : null
    const points = found ? (way?.line ?? []) : []
    if (points !== line.current.points) line.current = { points, began: performance.now() }
    change.current()

    const view = map.current
    if (!view) return
    const animate = !reduced()
    if (!stage) {
      // Not easeTo: it would keep the padding, and fitBounds below would then add it a second time.
      if (whole.current !== dots) view.fitBounds(around(dots), { padding: padding(), animate })
      whole.current = dots
      return
    }
    if (!found || !stage.best) return
    whole.current = null
    const [lat, lon] = stage.best
    const north = Math.max(stage.radius, 120) / 110540
    const east = north / Math.cos((lat * Math.PI) / 180)
    const seen = new LngLatBounds([lon - east, lat - north], [lon + east, lat + north])
    for (const [lat, lon] of points) seen.extend([lon, lat])
    view.fitBounds(seen, {
      padding: padding(),
      maxZoom: 17,
      duration: 900,
      animate,
    })
    const element = document.createElement('div')
    element.className = points.length > 1 ? 'milestone at-end' : 'milestone'
    element.innerHTML = MILESTONE
    const marker = new Marker({ element, anchor: 'bottom' }).setLngLat([lon, lat]).addTo(view)
    pin.current = marker
    const tell = () => {
      const { lat, lng } = marker.getLngLat()
      move.current([Number(lat.toFixed(6)), Number(lng.toFixed(6))])
    }
    marker.on('drag', change.current)
    marker.on('dragend', tell)
    element.addEventListener('keydown', (event) => {
      const [x, y] = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key] ?? [0, 0]
      if ((!x && !y) || !marker.isDraggable()) return
      event.preventDefault()
      event.stopPropagation() // or the map moves too
      const at = view.project(marker.getLngLat())
      marker.setLngLat(view.unproject([at.x + 6 * x, at.y + 6 * y]))
      tell()
    })
    return () => {
      marker.remove()
      pin.current = null
    }
  }, [stage, found, dots, way, noticed])

  useEffect(() => {
    const marker = pin.current
    if (!marker || !stage?.best) return
    const element = marker.getElement()
    marker.setDraggable(movable)
    element.classList.toggle('movable', movable)
    element.tabIndex = movable ? 0 : -1
    element.setAttribute('role', movable ? 'button' : 'img')
    element.setAttribute('aria-label', movable ? 'Pin. Move it with the arrow keys' : 'Pin')
    // The circle and the line are about our guess, not about a pin that someone placed.
    marker.setLngLat([(moved ?? stage.best)[1], (moved ?? stage.best)[0]])
    circle.current = moved ? null : { at: stage.best, radius: stage.radius }
    const points = moved ? [] : (way?.line ?? [])
    if (points.length !== line.current.points.length) line.current = { points, began: 0 }
    change.current()
  }, [stage, found, dots, way, noticed, movable, moved])

  return (
    <div className="absolute inset-0" role="region" aria-label={`Map of ${place}, with a dot on every place it could be`}>
      <div ref={box} className="h-full w-full" />
    </div>
  )
}
