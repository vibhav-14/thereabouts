export const SAMPLE_RATE = 16000
export const LONGEST = 45 // seconds. The same as in server.py
const LARGEST = 10_000_000 // bytes. Opening hours of sound would freeze a phone

export interface Note {
  sound: Int16Array<ArrayBuffer> // one channel, 16 kHz
  cut: boolean // there was more than we can use
}

/** Opens a recording, such as a WhatsApp voice note, in any format that the browser can play. */
export async function openNote(file: File): Promise<Note> {
  if (file.size > LARGEST) throw new Error('too large')
  const audio = await new OfflineAudioContext(1, 1, SAMPLE_RATE).decodeAudioData(await file.arrayBuffer())
  const sides = Array.from({ length: audio.numberOfChannels }, (_, i) => audio.getChannelData(i))
  const sound = new Int16Array(Math.min(audio.length, LONGEST * SAMPLE_RATE))
  for (let i = 0; i < sound.length; i++) {
    const value = sides.reduce((sum, side) => sum + side[i], 0) / sides.length
    sound[i] = Math.max(-1, Math.min(1, value)) * 32767
  }
  return { sound, cut: audio.length > sound.length }
}
