import { type ReactNode, useEffect, useState } from 'react'
import { type Check, checkWords, type Point, type Stage } from './api'
import { Languages, LINK, useRetold } from './Languages'
import { type Steps, tripLink } from './link'
import { googleMaps, message, ownWords, whatsApp } from './share'

const SETTLE_MS = 300 // the arrow keys move the pin many times in a row

interface Props {
  area: string
  text: string
  steps: Steps
  stage: Stage
  understood: Stage[]
  moved: Point | null
  onPutBack: () => void
  children: ReactNode
}

/** The place, whether the words are clear enough, and sending it. */
export function Result({ area, text, steps, stage, understood, moved, onPutBack, children }: Props) {
  const [check, setCheck] = useState<Check | null>(null)
  const [added, setAdded] = useState<Check['add']>(null)
  const [copied, setCopied] = useState(false)
  const told = useRetold(area, steps, added, null)
  const { language, retold, clip, problem, setProblem } = told

  const pin = moved ?? stage.best
  const close = stage.radius <= 150

  useEffect(() => {
    setCheck(null)
    setAdded(null)
    // A landmark near a rough guess would only make a wrong pin look right.
    if (!pin || !(moved || close)) return
    let gone = false
    const timer = setTimeout(() => checkWords(area, steps, pin).then((next) => gone || setCheck(next)), moved ? SETTLE_MS : 0)
    return () => {
      gone = true
      clearTimeout(timer)
    }
  }, [stage, moved])

  if (!pin) return <div>{children}</div>
  const way = language ? retold?.text : ownWords(text, added?.english)
  const link = tripLink({ area, steps, add: added && { kind: added.kind, name: added.name }, pin, radius: stage.radius, placed: moved !== null, language })
  const toSend = way && message(way, pin, link, { placed: moved !== null, close, radius: stage.radius })

  async function copy() {
    try {
      await navigator.clipboard.writeText(toSend!)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      setProblem('Your browser did not allow copying. Use WhatsApp or Google Maps instead.')
    }
  }

  const canShare = clip && navigator.canShare?.({ files: [clip.file] })

  return (
    <div className="arrive">
      <p className="text-3xl leading-tight font-bold">{moved ? 'Pin set by you' : close ? 'It should be here' : 'Somewhere around here'}</p>
      <p className="mt-1 leading-snug text-soft">
        {moved ? (
          <>
            This is the spot you will send.{' '}
            <button type="button" onClick={onPutBack} className={LINK}>
              Put it back
            </button>
          </>
        ) : (
          close
            ? `Most likely within ${stage.radius} m. Not exact? Drag the pin to your gate.`
            : `Still unsure: within about ${stage.radius} m. Drag the pin to the right spot, or add a landmark to your directions.`
        )}
      </p>

      {check && (
        <div className="arrive mt-3 border-l-2 border-line pl-3 leading-snug">
          {check.clear ? (
            <p>Your words are clear: they lead to one place on our map.</p>
          ) : added ? (
            <p>
              Added: {added.english}.{' '}
              <button type="button" onClick={() => setAdded(null)} className={LINK}>
                Remove
              </button>
            </p>
          ) : (
            <p>
              {check.places > 1
                ? `They could get lost: on our map, your words fit ${check.places > 5 ? 'many' : check.places} places.`
                : 'They could get lost: your words alone may not bring them here.'}{' '}
              {check.add ? (
                <>
                  Say it is <span className="font-semibold">{check.add.english}</span>?{' '}
                  <button type="button" onClick={() => setAdded(check.add)} className={LINK}>
                    Add it
                  </button>
                </>
              ) : (
                'Ask them to call when they are close.'
              )}
            </p>
          )}
        </div>
      )}

      <Languages label="Send in" original="My words" told={told}>
        {clip &&
          (canShare ? (
            <button type="button" onClick={() => navigator.share({ files: [clip.file] }).catch(() => {})} className={`${LINK} py-2`}>
              Share voice
            </button>
          ) : (
            <a href={clip.url} download={clip.file.name} className={`${LINK} py-2`}>
              Download voice
            </a>
          ))}
      </Languages>

      {toSend ? (
        <a href={whatsApp(toSend)} target="_blank" rel="noreferrer" className="button button-main mt-3 h-14 w-full text-xl">
          Send on WhatsApp
        </a>
      ) : (
        <button type="button" disabled className="button button-main mt-3 h-14 w-full text-xl">
          Send on WhatsApp
        </button>
      )}
      <div className="mt-2 grid grid-cols-2 gap-2">
        <a href={googleMaps(pin)} target="_blank" rel="noreferrer" className="button button-plain h-12">
          Google Maps
        </a>
        <button type="button" onClick={copy} disabled={!toSend} className="button button-plain h-12">
          <span aria-live="polite">{copied ? 'Copied' : 'Copy'}</span>
        </button>
      </div>
      {problem && (
        <p role="alert" className="mt-3 font-semibold text-stop">
          {problem}
        </p>
      )}
      <ol aria-label="What we understood" className="mt-4 leading-snug">
        {understood.map((step, i) => (
          <li key={i} className="inline">
            {i > 0 && <span className="text-soft">, then </span>}
            <span className={step.known ? '' : 'line-through decoration-stop decoration-2'}>
              {i > 0 ? step.phrase.charAt(0).toLowerCase() + step.phrase.slice(1) : step.phrase}
            </span>
            {!step.known && <span className="font-semibold text-stop"> (not on our map)</span>}
          </li>
        ))}
      </ol>
      {children}
    </div>
  )
}
