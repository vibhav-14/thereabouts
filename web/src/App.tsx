import { type FormEvent, useEffect, useRef, useState } from 'react'
import { answer, getStart, locate, type Question, type Reply, spoken, type Stage, type Start } from './api'
import { LiveMap } from './LiveMap'
import { understand } from './reply'
import { useMic } from './useMic'

const STEP_MS = 1100
const PAUSE_MS = 700 // "nahi" may still become "nahi pata"

const named = ({ area, areas }: Start) => areas.find(({ key }) => key === area)?.name ?? ''

export function App() {
  const [start, setStart] = useState<Start | null>(null)
  const [area, setArea] = useState('')
  const [text, setText] = useState('')
  const [stages, setStages] = useState<Stage[]>([])
  const [shown, setShown] = useState(0)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [steps, setSteps] = useState<unknown>(null)
  const [question, setQuestion] = useState<Question | null>(null)
  const [replies, setReplies] = useState<Reply[]>([])
  const [heard, setHeard] = useState('')
  const voice = useRef<HTMLAudioElement>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const speak = useRef<HTMLButtonElement>(null)

  const mic = useMic(area, {
    onText: question ? setHeard : setText,
    onDone: (said) => {
      if (question) return replyAloud(said)
      if (said.length >= 3) find(said)
      else setProblem('Nothing heard. Try again a little closer to the microphone.')
    },
    onProblem: setProblem,
    onLevel: (level) => speak.current?.style.setProperty('--level', String(Math.min(1, level * 2))),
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
  useEffect(() => load(new URLSearchParams(location.search).get('area') ?? ''), [])

  function moveTo(area: string) {
    history.replaceState(null, '', `?${new URLSearchParams({ area })}`) // so that the link can be shared
    setText('')
    setQuestion(null)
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
    if (mic.state === 'listening') return mic.stop()
    voice.current?.pause()
    if (question) setHeard('')
    else setText('')
    setProblem('')
    mic.start()
  }

  async function find(text: string) {
    const said = text.slice(0, 400)
    setText(said)
    setProblem('')
    setBusy(true)
    try {
      const result = await locate(area, said)
      setStages(result.stages)
      setSteps(result.steps)
      setQuestion(result.question)
      setReplies([])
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
    if (text.trim().length >= 3 && !busy) find(text.trim())
    else box.current?.focus()
  }

  function again() {
    mic.cancel()
    setQuestion(null)
    setProblem('')
    setStages([])
    setShown(0)
    requestAnimationFrame(() => box.current?.focus())
  }

  const micButton = (
    <button
      ref={speak}
      type="button"
      onClick={talk}
      disabled={busy || !ready || mic.state === 'starting' || mic.state === 'finishing'}
      className={`flex h-14 cursor-pointer items-center justify-center gap-2 rounded-md border-2 border-ink text-lg font-bold whitespace-nowrap active:translate-y-px disabled:cursor-default disabled:border-line disabled:bg-field disabled:text-soft ${mic.state === 'listening' ? 'speaking bg-ink text-paper' : 'bg-signal hover:bg-signal-deep'}`}
    >
      <svg width="20" height="20" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
        {mic.state === 'listening' ? (
          <rect x="4" y="4" width="12" height="12" rx="1.5" />
        ) : (
          <path d="M10 1a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3M4 9v1a6 6 0 0 0 5 5.900V19h2v-3.100A6 6 0 0 0 16 10V9h-2v1a4 4 0 0 1-8 0V9z" />
        )}
      </svg>
      {{ off: question ? 'Say it' : 'Speak', starting: 'Starting…', listening: 'Done', finishing: 'Finishing…' }[mic.state]}
    </button>
  )

  return (
    <main className="relative h-dvh overflow-clip font-sans">
      {start && <LiveMap place={named(start)} dots={start.dots} stage={stage} last={stages.at(-1) ?? null} found={found} />}

      <header className="absolute left-3 top-[max(0.75rem,env(safe-area-inset-top))] rounded-t-2xl rounded-b-sm border-2 border-ink bg-signal px-3.5 pt-2 pb-1 md:left-6 md:top-6">
        <h1 className="text-xl leading-none font-bold">Thereabouts</h1>
        <div className="relative">
          <select
            aria-label="Area"
            value={area}
            onChange={(event) => moveTo(event.target.value)}
            disabled={!start || busy || talking || (!ready && !problem)}
            className="block h-8 cursor-pointer appearance-none rounded-sm bg-transparent pr-6 text-base font-medium disabled:cursor-default disabled:opacity-100 md:text-sm"
          >
            {start ? (
              start.areas.map(({ key, name }) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))
            ) : (
              <option value={area}>Finding the map…</option>
            )}
          </select>
          <svg
            width="12"
            height="8"
            viewBox="0 0 12 8"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            aria-hidden="true"
            className="pointer-events-none absolute top-3 right-1"
          >
            <path d="M1 1.5l5 5 5-5" />
          </svg>
        </div>
      </header>

      <section
        id="panel"
        aria-label="Directions"
        className="absolute inset-x-0 bottom-0 max-h-[70dvh] overflow-y-auto border-t-2 border-ink bg-paper px-4 pt-4 pb-[max(1rem,env(safe-area-inset-bottom))] md:inset-x-auto md:bottom-6 md:left-6 md:max-h-[calc(100dvh-8rem)] md:w-96 md:rounded-lg md:border-2 md:p-5"
      >
        {stages.length === 0 ? (
          <form onSubmit={submit}>
            <label htmlFor="said" className="block text-lg leading-snug font-semibold">
              Explain the way, like you would on a call
            </label>
            <textarea
              id="said"
              ref={box}
              value={text}
              onChange={(event) => setText(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) submit(event)
              }}
              maxLength={400}
              rows={2}
              readOnly={talking}
              placeholder={talking ? 'Listening…' : 'Metro se left, phir bank ke baad right…'}
              className="mt-2 block w-full resize-none rounded-md border-2 border-line bg-field px-3 py-2 text-base placeholder:text-soft focus:border-ink focus:outline-none"
            />
            <div className="mt-2 grid grid-cols-2 gap-2">
              {micButton}
              <button
                disabled={busy || !ready || talking}
                className="h-14 cursor-pointer rounded-md border-2 border-ink bg-paper text-lg font-bold whitespace-nowrap hover:bg-field active:translate-y-px disabled:cursor-default disabled:border-line disabled:bg-field disabled:text-soft"
              >
                {busy ? 'Finding…' : 'Find the place'}
              </button>
            </div>
            {problem && (
              <p role="alert" className="mt-2 font-medium text-stop">
                {problem}{' '}
                {!ready && (
                  <button type="button" onClick={() => load(area)} className="cursor-pointer whitespace-nowrap underline">
                    Try again
                  </button>
                )}
              </p>
            )}
            {ready && (
              <div className="mt-3">
                <p className="text-sm font-medium text-soft">New to the area? Try one of these</p>
                <ul className="divide-y divide-line">
                  {start.examples.map((said) => (
                    <li key={said}>
                      <button
                        type="button"
                        disabled={busy || talking}
                        onClick={() => find(said)}
                        className="w-full cursor-pointer py-2.5 text-left leading-snug underline-offset-4 hover:underline disabled:cursor-default"
                      >
                        {said}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </form>
        ) : (
          <div>
            <p className="leading-snug text-soft">{text}</p>
            <ol aria-label="What we understood" className="mt-3 flex flex-wrap gap-2">
              {stages.slice(0, shown).map((step, i) => (
                <li
                  key={i}
                  className={`arrive rounded-md border-2 border-ink px-2.5 py-1 leading-snug font-semibold ${i === shown - 1 && !found ? 'bg-signal' : 'bg-paper'}`}
                >
                  {step.phrase}
                  {!step.known && <span className="block text-sm font-normal">not on our map</span>}
                </li>
              ))}
            </ol>
            {found && question && (
              <div className="arrive mt-4" key={question.english}>
                <p lang="hi" className="text-xl leading-tight font-bold">
                  {question.hindi}
                </p>
                <p className="mt-1 leading-snug text-soft">
                  {question.english}{' '}
                  <button
                    type="button"
                    onClick={() => voice.current?.play().catch(() => {})}
                    disabled={talking}
                    className="cursor-pointer py-1 font-medium whitespace-nowrap text-ink underline underline-offset-4 disabled:text-soft"
                  >
                    Hear it
                  </button>
                </p>
                <div className="mt-2 grid grid-cols-3 gap-2">
                  {([['Yes', true], ['No', false], ['Not sure', null]] as const).map(([label, yes]) => (
                    <button
                      key={label}
                      type="button"
                      disabled={busy || talking}
                      onClick={() => reply(yes)}
                      className="h-12 cursor-pointer rounded-md border-2 border-ink bg-paper font-bold whitespace-nowrap hover:bg-field active:translate-y-px disabled:cursor-default disabled:border-line disabled:text-soft"
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <div className="mt-2 grid">{micButton}</div>
                {talking && <p className="mt-1 leading-snug text-soft">{heard || 'Say haan, nahi or pata nahi'}</p>}
              </div>
            )}
            {problem && (
              <p role="alert" className="mt-2 font-medium text-stop">
                {problem}
              </p>
            )}
            <div aria-live="polite" className="mt-4">
              {found && stage?.best && (
                <div className="arrive">
                  <p className={`${question ? 'text-lg' : 'text-2xl'} leading-tight font-bold`}>
                    {stage.radius <= 150 ? 'It should be here' : 'Somewhere around here'}
                  </p>
                  <p className="mt-1 leading-snug text-soft">
                    {stage.radius <= 150
                      ? `Most likely within ${stage.radius} m of the pin.`
                      : `Still unsure: most likely within ${stage.radius} m of the pin. ${question ? 'Your answer can help.' : 'Add another landmark or turn to narrow it down.'}`}
                  </p>
                  <a
                    href={`https://www.google.com/maps/search/?api=1&query=${stage.best[0]},${stage.best[1]}`}
                    target="_blank"
                    rel="noreferrer"
                    className={`mt-3 flex h-12 items-center justify-center rounded-md border-2 border-ink text-lg font-bold whitespace-nowrap active:translate-y-px ${question ? 'bg-paper hover:bg-field' : 'bg-signal hover:bg-signal-deep'}`}
                  >
                    Open in Google Maps
                  </a>
                </div>
              )}
            </div>
            <button
              type="button"
              onClick={again}
              className="mt-2 h-11 w-full cursor-pointer rounded-md font-semibold whitespace-nowrap underline underline-offset-4 hover:bg-field"
            >
              Change the directions
            </button>
          </div>
        )}
        <p className="mt-3 text-xs text-soft">
          Map ©{' '}
          <a className="underline" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">
            OpenStreetMap contributors
          </a>
          ,{' '}
          <a className="underline" href="https://protomaps.com" target="_blank" rel="noreferrer">
            Protomaps
          </a>
          ,{' '}
          <a className="underline" href="https://openmaptiles.org" target="_blank" rel="noreferrer">
            OpenMapTiles
          </a>
          ,{' '}
          <a className="underline" href="https://openfreemap.org" target="_blank" rel="noreferrer">
            OpenFreeMap
          </a>
        </p>
      </section>
    </main>
  )
}
