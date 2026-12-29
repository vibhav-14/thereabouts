import { useCallback, useEffect, useRef, useState } from 'react'
import type { Heard } from './api'
import { type Note, openNote, SAMPLE_RATE } from './note'

export type MicState = 'off' | 'starting' | 'listening' | 'hearing' | 'finishing'

interface Handlers {
  onText: (text: string) => void
  onHeard: (landmarks: Heard[]) => void
  onDone: (text: string) => void
  onProblem: (message: string) => void
  onLevel: (level: number) => void
  onCut: () => void // a recording was too long, and only its beginning is used
}

interface Session {
  socket?: WebSocket
  quiet: () => void
}

const CHUNK = SAMPLE_RATE / 10 // samples, like the microphone sends
const SPEED = 8 // times faster than it was spoken. Saaras writes the same words
const UNREADABLE = 'Could not open this file. Try another one, or type the directions.'
const LOST = 'The connection dropped. Try again, or type the directions.'

function explain(error: unknown) {
  const name = error instanceof DOMException ? error.name : ''
  if (name === 'NotAllowedError') return 'The microphone is blocked. Allow it in your browser, or type the directions.'
  if (name === 'NotFoundError') return 'No microphone found. You can type the directions instead.'
  return 'The microphone did not start. You can type the directions instead.'
}

const pause = (ms: number) => new Promise((done) => setTimeout(done, ms))

export function useMic(area: string, handlers: Handlers) {
  const [state, setState] = useState<MicState>('off')
  const latest = useRef(handlers)
  latest.current = handlers
  const session = useRef<Session>(null)

  const end = useCallback(() => {
    const now = session.current
    session.current = null
    now?.quiet()
    now?.socket?.close()
    setState('off')
  }, [])

  useEffect(() => end, [end])

  /** Sends sound to the server, and passes on the words that come back. */
  function connect(mine: Session) {
    const socket = new WebSocket(`${location.origin.replace(/^http/, 'ws')}/api/listen?${new URLSearchParams({ area })}`)
    mine.socket = socket
    const waiting: ArrayBuffer[] = [] // what is said before the connection opens
    socket.onopen = () => waiting.splice(0).forEach((audio) => socket.send(audio))
    socket.onmessage = ({ data }) => {
      if (session.current !== mine) return
      const reply = JSON.parse(data)
      if (reply.problem) {
        end()
        latest.current.onProblem(reply.problem)
      } else if (reply.done) {
        end()
        latest.current.onDone(reply.text)
      } else {
        latest.current.onText(reply.text)
        if (reply.heard?.length) latest.current.onHeard(reply.heard)
      }
    }
    socket.onclose = () => {
      if (session.current !== mine) return
      end()
      latest.current.onProblem(LOST)
    }
    return (audio: ArrayBuffer) => {
      if (socket.readyState === WebSocket.OPEN) socket.send(audio)
      else if (socket.readyState === WebSocket.CONNECTING) waiting.push(audio)
    }
  }

  async function start() {
    if (session.current) return
    let stream: MediaStream | undefined
    let context: AudioContext | undefined
    const mine: Session = {
      quiet() {
        stream?.getTracks().forEach((track) => track.stop())
        if (context && context.state !== 'closed') context.close()
        latest.current.onLevel(0)
      },
    }
    session.current = mine
    setState('starting')
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      })
      context = new AudioContext()
      await context.audioWorklet.addModule('/mic.js')
      if (session.current !== mine) return mine.quiet()     // stopped while the browser was asking

      const send = connect(mine)
      const node = new AudioWorkletNode(context, 'mic')
      node.port.onmessage = ({ data }) => {
        latest.current.onLevel(data.level)
        send(data.audio)
      }
      context.createMediaStreamSource(stream).connect(node)
      setState('listening')
    } catch (error) {
      mine.quiet()
      if (session.current !== mine) return
      end()
      latest.current.onProblem(explain(error))
    }
  }

  function stop() {
    const now = session.current
    if (now?.socket?.readyState !== WebSocket.OPEN) return end()
    now.quiet()
    now.socket.send('stop')
    setState('finishing')
  }

  /** Hears a recording in the same way as the microphone. */
  async function play(file: File) {
    if (session.current) return
    const mine: Session = { quiet: () => latest.current.onLevel(0) }
    session.current = mine
    setState('starting')
    let note: Note
    try {
      note = await openNote(file)
    } catch {
      if (session.current !== mine) return
      end()
      return latest.current.onProblem(UNREADABLE)
    }
    if (session.current !== mine) return
    if (note.cut) latest.current.onCut()
    const send = connect(mine)
    setState('hearing')
    const began = performance.now()
    for (let at = 0; at < note.sound.length; at += CHUNK) {
      // By the clock, because browsers slow down the timers of a page that nobody is looking at.
      const early = at / SAMPLE_RATE / SPEED - (performance.now() - began) / 1000
      if (early > 0) await pause(early * 1000)
      if (session.current !== mine) return
      const chunk = note.sound.slice(at, at + CHUNK)
      latest.current.onLevel(chunk.reduce((loudest, value) => Math.max(loudest, Math.abs(value)), 0) / 32767)
      send(chunk.buffer)
    }
    while (mine.socket?.readyState === WebSocket.CONNECTING) await pause(50)
    if (session.current === mine) stop()
  }

  return { state, start, play, stop, cancel: end }
}
