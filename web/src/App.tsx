import { type FormEvent, useEffect, useRef, useState } from 'react'
import { answer, getStart, type Heard, locate, openTrip, type Point, type Question, type Reply, spoken, type Stage, type Start, type Way } from './api'
import { LINK } from './Languages'
import { readTrip, type Steps, type Trip } from './link'
import { LiveMap } from './LiveMap'
import { understand } from './reply'
import { Result } from './Result'
import { Ride } from './Ride'
import { LONGEST } from './note'
import { googleMaps } from './share'
import { useMic } from './useMic'

const STEP_MS = 1100
const BARS = 32
const PAUSE_MS = 700 // "nahi" may still become "nahi pata"

const NOTHING: Heard[] = []
const CLOSE = 150 // metres. The same as SURE_CIRCLE in server.py
const DAMAGED = 'This link is damaged. Ask for it again, or find a place yourself.'

const CREDITS = [
  ['OpenStreetMap', 'https://www.openstreetmap.org/copyright'],
  ['Protomaps', 'https://protomaps.com'],
  ['OpenMapTiles', 'https://openmaptiles.org'],
  ['OpenFreeMap', 'https://openfreemap.org'],
]

const named = ({ area, areas }: Start) => areas.find(({ key }) => key === area)?.name ?? ''

export function App() {
  const [start, setStart] = useState<Start | null>(null)
  const [area, setArea] = useState('')
  const [text, setText] = useState('')
  const [stages, setStages] = useState<Stage[]>([])
  const [shown, setShown] = useState(0)
  const [way, setWay] = useState<Way | null>(null)
  const [noticed, setNoticed] = useState<Heard[]>([]) // landmarks lit up while speaking
  const [moved, setMoved] = useState<Point | null>(null) // where someone dragged the pin
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [steps, setSteps] = useState<Steps | null>(null)
  const [question, setQuestion] = useState<Question | null>(null)
  const [replies, setReplies] = useState<Reply[]>([])
  const [heard, setHeard] = useState('')
  const voice = useRef<HTMLAudioElement>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const file = useRef<HTMLInputElement>(null)
  const [note, setNote] = useState<'none' | 'whole' | 'cut'>('none') // a voice note, or only its beginning
  const bars = useRef<HTMLDivElement>(null)
  const levels = useRef<number[]>(Array(BARS).fill(0))
  const [live, setLive] = useState(false)
  const [answered, setAnswered] = useState(0) // stages that came from an answer, not from the directions

  // Someone who was sent a link sees the way straight away.
  const [trip, setTrip] = useState(() => readTrip(location.hash) ?? null)
  const [phrases, setPhrases] = useState<string[]>([])
  const sure = trip !== null && !trip.placed && trip.radius <= CLOSE

  const mic = useMic(area, {
    onText: question ? setHeard : setText,
    onDone: (said) => {
      if (question) return replyAloud(said)
      if (said.length >= 3) find(said)
      else setProblem(note === 'none' ? 'Nothing heard. Try again a little closer to the microphone.' : 'No words heard in this voice note. Try another one.')
    },
    onProblem: setProblem,
    onCut: () => setNote('cut'),
    onHeard: (landmarks) => {
      if (!question) setNoticed((before) => [...before, ...landmarks])
    },
    onLevel: (now) => {
      levels.current = [...levels.current.slice(1), Math.min(1, now * 2)]
      levels.current.forEach((level, i) => (bars.current?.children[i] as HTMLElement)?.style.setProperty('--level', String(level)))
    },
  })
  const talking = mic.state !== 'off'
  const ready = start !== null && start.area === area
  // The question may load after someone starts to answer. The mic must not hear it: it ends in "hai", a yes.
  const quiet = useRef(false)
  quiet.current = talking || busy

  function load(area: string) {
    setProblem('')
    setArea(area)
    getStart(area).then(
      (next) => {
        setStart(next)
        setArea(next.area) // the server picks one if the link has none, or one that we do not cover
      },
      (error: Error) => setProblem(error.message),
    )
  }
  useEffect(() => {
    load(trip?.area ?? new URLSearchParams(location.search).get('area') ?? '')
    if (trip) open(trip)
    else if (readTrip(location.hash) === null) damaged()
  }, [])

  function damaged() {
    history.replaceState(null, '', location.pathname + location.search)
    setTrip(null)
    setStages([])
    setShown(0)
    setMoved(null)
    setProblem(DAMAGED)
  }

  async function open(trip: Trip) {
    const show = (way: Way | null) => {
      setWay(way)
      setMoved(trip.placed ? trip.pin : null)
      setStages([{ phrase: '', known: true, spots: [], best: trip.pin, radius: trip.radius }])
      setShown(1)
    }
    try {
      const opened = await openTrip(trip, sure)
      if (!opened) return damaged()
      setPhrases(opened.phrases)
      show(opened.way)
    } catch (error) {
      setProblem((error as Error).message) // the pin is in the link, so it still shows
      show(null)
    }
  }

  function moveTo(area: string) {
    history.replaceState(null, '', `?${new URLSearchParams({ area })}`) // so that the link can be shared
    setText('')
    setQuestion(null)
    setMoved(null)
    setStages([])
    setShown(0)
    load(area)
  }

  // Play the phrases back one at a time, so people can see each one shrink the doubt.
  useEffect(() => {
    if (shown === 0 || shown >= stages.length) return
    const timer = setTimeout(() => setShown(shown + 1), STEP_MS)
    return () => clearTimeout(timer)
  }, [shown, stages])

  const found = stages.length > 0 && shown === stages.length
  const stage = stages[shown - 1] ?? null

  // Read the question aloud. If the browser blocks the sound, the text and buttons still work.
  useEffect(() => {
    if (!found || !question) return
    let url = ''
    let gone = false
    spoken(area, question).then((sound) => {
      if (!sound || gone) return
      url = URL.createObjectURL(sound)
      voice.current = new Audio(url)
      if (!quiet.current) voice.current.play().catch(() => {})
    })
    return () => {
      gone = true
      voice.current?.pause()
      voice.current = null
      URL.revokeObjectURL(url)
    }
  }, [found, question])

  // Someone who says "haan" should not also have to press Done.
  useEffect(() => {
    const meant = understand(heard)
    if (!question || mic.state !== 'listening' || meant === undefined) return
    const timer = setTimeout(() => {
      mic.cancel()
      reply(meant)
    }, PAUSE_MS)
    return () => clearTimeout(timer)
  }, [heard])

  function replyAloud(said: string) {
    const meant = understand(said)
    if (meant === undefined) setProblem('Did not catch that. Tap an answer instead.')
    else reply(meant)
  }

  async function reply(yes: boolean | null) {
    if (!question || busy) return
    voice.current?.pause()
    setProblem('')
    setBusy(true)
    const all = [...replies, { kind: question.kind, name: question.name, yes }]
    try {
      const next = await answer(area, steps, all)
      setReplies(all)
      if (yes !== null) {
        setStages([...stages, next.stage])
        setWay(next.way)
        setAnswered(answered + 1)
        setShown(stages.length + 1)
      }
      setQuestion(next.question)
    } catch (error) {
      setProblem((error as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function talk() {
    voice.current?.pause()
    if (question) setHeard('')
    else {
      setText('')
      setNote('none')
    }
    setNoticed([])
    levels.current.fill(0)
    setProblem('')
    mic.start()
  }

  function hearNote(recording: File) {
    setText('')
    setNote('whole')
    setNoticed([])
    levels.current.fill(0)
    setProblem('')
    mic.play(recording)
  }

  async function find(text: string) {
    const said = text.slice(0, 400)
    setText(said)
    setProblem('')
    setBusy(true)
    try {
      const result = await locate(area, said)
      setStages(result.stages)
      setWay(result.way)
      setSteps(result.steps)
      setMoved(null)
      setQuestion(result.question)
      setReplies([])
      setAnswered(0)
      setShown(1)
    } catch (error) {
      setProblem((error as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (talking) return
    setNoticed([])
    setNote('none')
    if (text.trim().length >= 3 && !busy) find(text.trim())
    else box.current?.focus()
  }

  function again() {
    mic.cancel()
    setQuestion(null)
    setMoved(null)
    setProblem('')
    setStages([])
    setShown(0)
    requestAnimationFrame(() => box.current?.focus())
  }

  const said = question ? heard : text
  const waiting = busy && stages.length === 0
  const likely = stage?.spots.length ?? 0

  const micButton = (label: string) => (
    <button type="button" onClick={talk} disabled={busy || !ready || talking} className="button button-main h-16 w-full text-xl">
      <svg width="22" height="22" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
        <path d="M10 1a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3M4 9v1a6 6 0 0 0 5 5.9V19h2v-3.1A6 6 0 0 0 16 10V9h-2v1a4 4 0 0 1-8 0V9z" />
      </svg>
      {label}
    </button>
  )

  const shortened = note === 'cut' && stages.length > 0 && (
    <p className="mt-3 leading-snug text-soft">Only the first {LONGEST} seconds of the voice note were used.</p>
  )
  const trouble = problem && (
    <p role="alert" className="mt-3 font-semibold text-stop">
      {problem}{' '}
      {!ready && (
        <button type="button" onClick={() => load(area)} className="cursor-pointer whitespace-nowrap underline underline-offset-4">
          Try again
        </button>
      )}
    </p>
  )

  function panel() {
    if (trip) {
      return (
        <>
          <Ride trip={trip} phrases={phrases} close={trip.radius <= CLOSE} />
          {trouble}
        </>
      )
    }
    if (talking || waiting) {
      return (
        <div>
          <p lang="hi" className={`min-h-[2lh] text-2xl leading-tight font-semibold ${said ? '' : 'text-soft'}`}>
            {said || (question ? 'Say haan, nahi or pata nahi' : note === 'none' ? 'Listening…' : 'Hearing the voice note…')}
          </p>
          <div ref={bars} className="mt-4 flex h-8 items-center justify-between" aria-hidden="true">
            {levels.current.map((_, i) => (
              <span key={i} className="level h-full w-1 rounded-full bg-ink" />
            ))}
          </div>
          <button type="button" onClick={() => mic.stop()} disabled={mic.state !== 'listening'} className="button button-main mt-4 h-14 w-full text-lg">
            {waiting || mic.state === 'finishing' ? 'Finding the place…' : mic.state === 'starting' ? 'Starting…' : mic.state === 'hearing' ? 'Hearing it…' : 'Done'}
          </button>
        </div>
      )
    }
    if (stages.length === 0) {
      return (
        <form onSubmit={submit}>
          <h2 className="text-2xl leading-tight font-bold text-balance">Say the way to your place, then send the pin</h2>
          <div className="mt-4">{micButton('Speak')}</div>
          <div className="mt-3 flex items-end gap-2">
            <textarea
              id="said"
              aria-label="Or type the directions"
              ref={box}
              value={text}
              onChange={(event) => setText(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) submit(event)
              }}
              maxLength={400}
              rows={1}
              placeholder="Or type: Metro se left…"
              className="field-sizing-content block max-h-32 min-h-12 min-w-0 flex-1 resize-none rounded-md bg-field px-3 py-3 text-base leading-6 placeholder:text-soft"
            />
            <button disabled={!ready} className="button button-plain h-12 px-5">
              Find
            </button>
          </div>
          <input
            ref={file}
            type="file"
            accept="audio/*,.ogg,.opus,.m4a"
            hidden
            onChange={({ target }) => {
              if (target.files?.[0]) hearNote(target.files[0])
              target.value = '' // so that the same file can be picked again
            }}
          />
          <p className="mt-2 text-soft">
            Got a voice note?{' '}
            <button type="button" disabled={busy || !ready || talking} onClick={() => file.current?.click()} className={`${LINK} py-2`}>
              Add it
            </button>
          </p>
          {trouble}
          {ready && (
            <div className="mt-4">
              <p className="text-sm text-soft">New to the area? Try an example</p>
              <ul className="mt-1 divide-y divide-line">
                {start.examples.map((example) => (
                  <li key={example}>
                    <button
                      type="button"
                      onClick={() => {
                        setNoticed([])
                        setNote('none')
                        find(example)
                      }}
                      className="block w-full cursor-pointer truncate py-3 text-left font-medium underline-offset-4 hover:underline"
                    >
                      {example}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </form>
      )
    }
    if (!found && stage) {
      return (
        <div>
          <p key={shown} className="arrive text-2xl leading-tight font-bold">
            {stage.phrase}
          </p>
          <p className="mt-1 text-soft tabular-nums">
            {stage.known ? `${likely.toLocaleString('en-IN')} likely ${likely === 1 ? 'spot' : 'spots'} left` : 'Not on our map'}
          </p>
        </div>
      )
    }
    if (question) {
      return (
        <div className="arrive" key={question.english}>
          <p lang="hi" className="text-2xl leading-tight font-bold text-balance">
            {question.hindi}
          </p>
          <p className="mt-1 leading-snug text-soft">
            {question.english}{' '}
            <button
              type="button"
              onClick={() => voice.current?.play().catch(() => {})}
              className="cursor-pointer py-1 font-semibold whitespace-nowrap text-ink underline underline-offset-4"
            >
              Hear it
            </button>
          </p>
          <div className="mt-4 grid grid-cols-3 gap-2">
            {([['Yes', true], ['No', false], ['Not sure', null]] as const).map(([label, yes]) => (
              <button key={label} type="button" disabled={busy} onClick={() => reply(yes)} className="button button-plain h-16 text-lg">
                {label}
              </button>
            ))}
          </div>
          <div className="mt-2">{micButton('Say it')}</div>
          {shortened}
          {trouble}
          <div className="mt-3 flex flex-wrap items-center justify-between gap-x-4">{mapsLink('py-2 font-semibold underline underline-offset-4')}{changeButton}</div>
        </div>
      )
    }
    return stage && steps && (
      <Result
        area={area}
        text={text}
        steps={steps}
        stage={stage}
        understood={stages.slice(0, stages.length - answered)}
        moved={moved}
        onPutBack={() => setMoved(null)}
      >
        {shortened}
        {trouble}
        <div className="mt-1">{changeButton}</div>
      </Result>
    )
  }

  const mapsLink = (look: string) =>
    stage?.best && (
      <a href={googleMaps(stage.best)} target="_blank" rel="noreferrer" className={look}>
        Open in Google Maps
      </a>
    )
  const changeButton = (
    <button type="button" onClick={again} className="cursor-pointer py-2.5 font-semibold whitespace-nowrap underline underline-offset-4">
      Change the directions
    </button>
  )

  return (
    <main className="relative h-dvh overflow-clip font-sans">
      {start && (
        <LiveMap
          place={named(start)}
          dots={start.dots}
          stage={stage}
          last={stages.at(-1) ?? null}
          found={found}
          way={way}
          shown={trip ? Infinity : shown}
          noticed={stages.length === 0 && (talking || busy) ? noticed : NOTHING}
          movable={found && !question && !trip}
          moved={moved}
          onMove={setMoved}
          onLiveMap={() => setLive(true)}
        />
      )}

      <header className="absolute inset-x-0 top-0 flex items-center justify-between gap-3 bg-night px-4 pt-[env(safe-area-inset-top)] text-moon md:right-auto md:left-6 md:w-96 md:px-0">
        <h1 className="flex items-center gap-2 text-xl font-bold">
          <svg width="18" height="22" viewBox="0 0 38 48" aria-hidden="true">
            <path d="M4 46V19a15 15 0 0 1 30 0v27z" className="fill-moon" />
            <path d="M4 21v-2a15 15 0 0 1 30 0v2z" className="fill-signal" />
          </svg>
          Thereabouts
        </h1>
        <div className="relative min-w-0">
          <select
            aria-label="Area"
            value={area}
            onChange={(event) => moveTo(event.target.value)}
            disabled={!start || busy || talking || trip !== null || (!ready && !problem)}
            className={`block h-12 max-w-full cursor-pointer appearance-none truncate rounded-md bg-night ${trip ? '' : 'pr-6'} text-right text-base disabled:cursor-default disabled:opacity-100`}
          >
            {start ? (
              start.areas.map(({ key, name }) => (
                <option key={key} value={key}>
                  {name.split(',')[0]}
                </option>
              ))
            ) : (
              <option value={area}>Finding the map…</option>
            )}
          </select>
          <svg width="12" height="8" viewBox="0 0 12 8" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true" className={`pointer-events-none absolute top-5 right-1 ${trip ? 'hidden' : ''}`}>
            <path d="M1 1.5l5 5 5-5" />
          </svg>
        </div>
      </header>

      <section
        id="panel"
        aria-label="Directions"
        aria-live="polite"
        className="absolute inset-x-0 bottom-0 max-h-[70dvh] overflow-y-auto border-t border-line bg-paper px-4 pt-5 pb-[max(0.75rem,env(safe-area-inset-bottom))] md:inset-x-auto md:bottom-6 md:left-6 md:max-h-[calc(100dvh-6rem)] md:w-96 md:rounded-lg md:border md:px-5"
      >
        {panel()}
        <p className="mt-2 text-xs whitespace-nowrap text-soft">
          ©{' '}
          {CREDITS.slice(0, live ? 4 : 2).map(([name, link], i) => (
            <span key={name}>
              {i > 0 && ', '}
              <a className="underline" href={link} target="_blank" rel="noreferrer">
                {name}
              </a>
            </span>
          ))}
        </p>
      </section>
    </main>
  )
}
