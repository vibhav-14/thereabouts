import { type ReactNode, useEffect, useRef, useState } from 'react'
import { type Check, checkWords, type Language, type Point, retell, type Retold, retoldVoice, type Stage } from './api'
import { googleMaps, message, ownWords, whatsApp } from './share'

const LANGUAGES: [Language | null, string][] = [
  [null, 'My words'],
  ['kannada', 'Kannada'],
  ['hindi', 'Hindi'],
]
const CODES = { kannada: 'kn', hindi: 'hi' }
const SETTLE_MS = 300 // the arrow keys move the pin many times in a row

interface Props {
  area: string
  text: string
  steps: unknown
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
  const [language, setLanguage] = useState<Language | null>(null)
  const [retold, setRetold] = useState<Retold | null>(null)
  const [clip, setClip] = useState<{ file: File; url: string } | null>(null)
  const [making, setMaking] = useState(false)
  const [copied, setCopied] = useState(false)
  const [problem, setProblem] = useState('')
  const sound = useRef<HTMLAudioElement>(null)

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

  useEffect(() => {
    setRetold(null)
    if (!language) return
    let gone = false
    setProblem('')
    retell(area, steps, added, language).then(
      (next) => gone || setRetold(next),
      (error: Error) => {
        if (gone) return
        setProblem(error.message)
        setLanguage(null)
      },
    )
    return () => {
      gone = true
    }
  }, [language, added])

  // The clip belongs to one translation.
  useEffect(() => {
    setClip(null)
    return () => sound.current?.pause()
  }, [retold])
  useEffect(() => () => URL.revokeObjectURL(clip?.url ?? ''), [clip])

  if (!pin) return <div>{children}</div>
  const way = language ? retold?.text : ownWords(text, added?.english)
  const toSend = way && message(way, pin, { placed: moved !== null, close, radius: stage.radius })

  async function hear() {
    setProblem('')
    try {
      let url = clip?.url
      if (!url) {
        setMaking(true)
        const file = new File([await retoldVoice(retold!)], 'the-way.mp3', { type: 'audio/mpeg' })
        url = URL.createObjectURL(file)
        setClip({ file, url })
      }
      sound.current?.pause()
      sound.current = new Audio(url)
      sound.current.play().catch(() => {}) // a second tap plays it if the browser blocks this one
    } catch (error) {
      setProblem((error as Error).message)
    } finally {
      setMaking(false)
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(toSend!)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      setProblem('Your browser did not allow copying. Use WhatsApp or Google Maps instead.')
    }
  }

  const link = 'cursor-pointer font-semibold whitespace-nowrap text-ink underline underline-offset-4'
  const canShare = clip && navigator.canShare?.({ files: [clip.file] })

  return (
    <div className="arrive">
      <p className="text-3xl leading-tight font-bold">{moved ? 'Pin set by you' : close ? 'It should be here' : 'Somewhere around here'}</p>
      <p className="mt-1 leading-snug text-soft">
        {moved ? (
          <>
            This is the spot you will send.{' '}
            <button type="button" onClick={onPutBack} className={link}>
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
              <button type="button" onClick={() => setAdded(null)} className={link}>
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
                  <button type="button" onClick={() => setAdded(check.add)} className={link}>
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

      <div role="group" aria-label="Send in" className="mt-4 grid grid-cols-3 rounded-md bg-field p-1">
        {LANGUAGES.map(([key, label]) => (
          <button
            key={label}
            type="button"
            aria-pressed={language === key}
            onClick={() => setLanguage(key)}
            className={`h-10 cursor-pointer rounded font-semibold whitespace-nowrap ${language === key ? 'bg-ink text-paper' : 'text-ink'}`}
          >
            {label}
          </button>
        ))}
      </div>
      {language && (
        <div className="mt-3">
          <p lang={CODES[language]} className={`leading-snug ${retold ? '' : 'text-soft'}`}>
            {retold?.text ?? 'Translating…'}
          </p>
          {retold && (
            <div className="mt-1 flex gap-5">
              <button type="button" onClick={hear} disabled={making} className={`${link} py-2`}>
                {making ? 'Making the voice…' : 'Hear it'}
              </button>
              {clip &&
                (canShare ? (
                  <button type="button" onClick={() => navigator.share({ files: [clip.file] }).catch(() => {})} className={`${link} py-2`}>
                    Share voice
                  </button>
                ) : (
                  <a href={clip.url} download={clip.file.name} className={`${link} py-2`}>
                    Download voice
                  </a>
                ))}
            </div>
          )}
        </div>
      )}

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
