// Runs beside the page: turns the microphone's sound into 16 kHz 16-bit chunks of 100 ms.
class Mic extends AudioWorkletProcessor {
  constructor() {
    super()
    this.step = sampleRate / 16000
    this.sum = 0
    this.count = 0
    this.due = this.step
    this.chunk = new Int16Array(1600)
    this.filled = 0
    this.loudest = 0
  }

  process([input]) {
    for (const sample of input[0] ?? []) {
      this.sum += sample
      this.count++
      this.due--
      if (this.due > 0) continue
      this.due += this.step
      const value = Math.max(-1, Math.min(1, this.sum / this.count))
      this.sum = this.count = 0
      this.loudest = Math.max(this.loudest, Math.abs(value))
      this.chunk[this.filled++] = value * 32767
      if (this.filled === this.chunk.length) {
        this.port.postMessage({ audio: this.chunk.buffer, level: this.loudest }, [this.chunk.buffer])
        this.chunk = new Int16Array(1600)
        this.filled = this.loudest = 0
      }
    }
    return true
  }
}
registerProcessor('mic', Mic)
