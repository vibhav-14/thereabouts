import { useCallback, useEffect, useRef, useState } from 'react'
import type { Heard } from './api'

export type MicState = 'off' | 'starting' | 'listening' | 'finishing'

interface Handlers {
  onText: (text: string) => void
  onHeard: (landmarks: Heard[]) => void
  onDone: (text: string) => void
  onProblem: (message: string) => void
  onLevel: (level: number) => void
}

interface Session {
  socket?: WebSocket
  quiet: () => void
}

const LOST = 'The connection dropped. Try again, or type the directions.'

function explain(error: unknown) {
  const name = error instanceof DOMException ? error.name : ''
  if (name === 'NotAllowedError') return 'The microphone is blocked. Allow it in your browser, or type the directions.'
  if (name === 'NotFoundError') return 'No microphone found. You can type the directions instead.'
  return 'The microphone did not start. You can type the directions instead.'
}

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

      const socket = new WebSocket(`${location.origin.replace(/^http/, 'ws')}/api/listen?${new URLSearchParams({ area })}`)
      mine.socket = socket
      const waiting: ArrayBuffer[] = []       // what is said before the connection opens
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

      const node = new AudioWorkletNode(context, 'mic')
      node.port.onmessage = ({ data }) => {
        latest.current.onLevel(data.level)
        if (socket.readyState === WebSocket.OPEN) socket.send(data.audio)
        else if (socket.readyState === WebSocket.CONNECTING) waiting.push(data.audio)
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

  return { state, start, stop, cancel: end }
}
