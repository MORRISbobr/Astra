import voices from './voices.json' with { type: 'json' }
import type { Clip } from './coach.ts'

export const narrators = voices
export const voiceFor = (id: string | null) => voices.find((v) => v.id === id) ?? voices[0]
export const recording = (id: string, key: Clip) => voiceFor(id).id + '-' + key
