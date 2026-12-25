import { type FormEvent, useEffect, useRef, useState } from 'react'
import { getStart, locate, type Stage, type Start } from './api'
import { LiveMap } from './LiveMap'

const STEP_MS = 1100

export function App() {
  const [start, setStart] = useState<Start | null>(null)
  const [text, setText] = useState('')
  const [stages, setStages] = useState<Stage[]>([])
  const [shown, setShown] = useState(0)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const box = useRef<HTMLTextAreaElement>(null)

  const load = () => {
    setProblem('')
    getStart().then(setStart, (error: Error) => setProblem(error.message))
  }
  useEffect(load, [])

  // Play the phrases back one at a time, so people can see each one shrink the doubt.
  useEffect(() => {
    if (shown === 0 || shown >= stages.length) return
    const timer = setTimeout(() => setShown(shown + 1), STEP_MS)
    return () => clearTimeout(timer)
  }, [shown, stages])

  const found = stages.length > 0 && shown === stages.length
  const stage = stages[shown - 1] ?? null

  async function find(said: string) {
    setText(said)
    setProblem('')
    setBusy(true)
    try {
      const result = await locate(said)
      setStages(result)
      setShown(1)
    } catch (error) {
      setProblem((error as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (text.trim().length >= 3 && !busy) find(text.trim())
    else box.current?.focus()
  }

  function again() {
    setStages([])
    setShown(0)
    requestAnimationFrame(() => box.current?.focus())
  }

  return (
    <main className="relative h-dvh overflow-clip font-sans">
      {start && <LiveMap centre={start.centre} dots={start.dots} stage={stage} found={found} />}

      <header className="absolute left-3 top-[max(0.75rem,env(safe-area-inset-top))] rounded-t-2xl rounded-b-sm border-2 border-ink bg-signal px-3.5 pt-2 pb-1 md:left-6 md:top-6">
        <h1 className="text-xl leading-none font-bold">Thereabouts</h1>
        <p className="text-sm font-medium">Indiranagar, Bengaluru</p>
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
              placeholder="Toit se left, phir bank ke baad right…"
              className="mt-2 block w-full resize-none rounded-md border-2 border-line bg-field px-3 py-2 text-base placeholder:text-soft focus:border-ink focus:outline-none"
            />
            <button
              disabled={busy || !start}
              className="mt-2 h-12 w-full cursor-pointer rounded-md border-2 border-ink bg-signal text-lg font-bold whitespace-nowrap hover:bg-signal-deep active:translate-y-px disabled:cursor-default disabled:border-line disabled:bg-field disabled:text-soft"
            >
              {busy ? 'Finding…' : 'Find the place'}
            </button>
            {problem && (
              <p role="alert" className="mt-2 font-medium text-stop">
                {problem}{' '}
                {!start && (
                  <button type="button" onClick={load} className="cursor-pointer whitespace-nowrap underline">
                    Try again
                  </button>
                )}
              </p>
            )}
            {start && (
              <div className="mt-3">
                <p className="text-sm font-medium text-soft">New to the area? Try one of these</p>
                <ul className="divide-y divide-line">
                  {start.examples.map((said) => (
                    <li key={said}>
                      <button
                        type="button"
                        disabled={busy}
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
                  {!step.known && <span className="block text-sm font-normal">not on our map, so not used</span>}
                </li>
              ))}
            </ol>
            <div aria-live="polite" className="mt-4">
              {found && stage?.best && (
                <div className="arrive">
                  <p className="text-2xl leading-tight font-bold">
                    {stage.radius <= 150 ? 'It should be here' : 'Somewhere around here'}
                  </p>
                  <p className="mt-1 leading-snug text-soft">
                    {stage.radius <= 150
                      ? `Most likely within ${stage.radius} m of the pin.`
                      : `Still unsure: most likely within ${stage.radius} m of the pin. Add another landmark or turn to narrow it down.`}
                  </p>
                  <a
                    href={`https://www.google.com/maps/search/?api=1&query=${stage.best[0]},${stage.best[1]}`}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-3 flex h-12 items-center justify-center rounded-md border-2 border-ink bg-signal text-lg font-bold whitespace-nowrap hover:bg-signal-deep active:translate-y-px"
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
