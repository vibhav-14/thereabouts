import { type ReactNode, useEffect, useRef, useState } from 'react'
import { type Landmark, type Language, retell, type Retold, retoldVoice } from './api'

const NAMES: [Language, string][] = [
  ['kannada', 'Kannada'],
  ['hindi', 'Hindi'],
]
const CODES = { kannada: 'kn', hindi: 'hi' }

export const LINK = 'cursor-pointer font-semibold whitespace-nowrap text-ink underline underline-offset-4'

/** The directions in the chosen language, with a voice clip. No language means the original words. */
export function useRetold(area: string, steps: unknown, added: Landmark | null, first: Language | null) {
  const [language, setLanguage] = useState(first)
  const [retold, setRetold] = useState<Retold | null>(null)
  const [clip, setClip] = useState<{ file: File; url: string } | null>(null)
  const [making, setMaking] = useState(false)
  const [problem, setProblem] = useState('')
  const sound = useRef<HTMLAudioElement>(null)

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

  return { language, setLanguage, retold, clip, making, hear, problem, setProblem }
}

interface Props {
  label: string
  original: string // what the button for no language says
  told: ReturnType<typeof useRetold>
  children?: ReactNode // beside "Hear it"
}

export function Languages({ label, original, told, children }: Props) {
  const { language, setLanguage, retold, making, hear } = told
  return (
    <>
      <div role="group" aria-label={label} className="mt-4 grid grid-cols-3 rounded-md bg-field p-1">
        {[[null, original] as const, ...NAMES].map(([key, name]) => (
          <button
            key={name}
            type="button"
            aria-pressed={language === key}
            onClick={() => setLanguage(key)}
            className={`h-10 cursor-pointer rounded font-semibold whitespace-nowrap ${language === key ? 'bg-ink text-paper' : 'text-ink'}`}
          >
            {name}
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
              <button type="button" onClick={hear} disabled={making} className={`${LINK} py-2`}>
                {making ? 'Making the voice…' : 'Hear it'}
              </button>
              {children}
            </div>
          )}
        </div>
      )}
    </>
  )
}
