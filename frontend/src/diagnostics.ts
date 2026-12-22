import phrases from './phrases.json' with { type: 'json' }
import { clipURL, initialize } from './platform'
import { request } from './model'
import type { Game, Hint, Study } from './model'
import { lesson } from './coach'
import { narrators, recording } from './speech'
import type { Clip } from './coach'

// Diagnostic entry point for packaged apps. No synthetic user interaction or microphone.
export async function selfTest() {
  try {
    await initialize()
    const sample = await request<{ turns: number; frames: { action: { llm?: object } }[] }>('example')
    if (!sample.turns || !sample.frames.length || sample.frames.some((f) => !f.action.llm))
      throw Error('LLM replay failed')
    const study = await request<Study>('study')
    if (!study.choices || study.choices !== study.partner_turns) throw Error('Benchmark unavailable')
    const config = await request<{ mode: string }>('llm')
    let count = 0
    if (config.mode === 'file' && location.protocol === 'file:' && location.search === '?self-test=1') {
      console.info('File build: replay and audio check only. Select the GGUF to test live turns.')
    } else {
      const info = await request<{ loaded: boolean }>('llm/load', {})
      console.info('Model: ' + JSON.stringify(info))
      if (!info.loaded) throw Error('Local model failed to load')
      let state = await request<Game>('games', { policy: 'planner' })
      const path = 'games/' + state.id
      if (state.temporary) throw Error('IndexedDB unavailable')
      while (!state.over) {
        if (state.revision >= 100 || state.seed || state.revealed) throw Error('Invalid public state')
        const advice = await request<Hint>(path + '/advice', { revision: state.revision })
        if (
          advice.llm?.state !== 'chosen' ||
          !advice.llm.input ||
          advice.llm.output !== 1 ||
          !state.legal.includes(advice.uid) ||
          advice.revision !== state.revision
        )
          throw Error('Invalid coach choice')
        if (lesson({ ...state, advice }).clips.some((k) => !phrases[k])) throw Error('Missing clip')
        state = await request<Game>(path + '/move', { uid: advice.uid, revision: state.revision })
        if (!state.over && (state.inference?.state !== 'chosen' || state.events.some((e) => e.llm)))
          throw Error('Invalid model trace')
        count++
      }
      const restored = await request<Game>(path)
      const partner = restored.events.filter((e) => e.actor === 1)
      if (
        !partner.length ||
        partner.some(
          (e) =>
            !e.llm?.input ||
            e.llm.output !== 1 ||
            e.llm.candidates.length < 2 ||
            e.llm.candidates['ABC'.indexOf(e.llm.label)] !== e.uid,
        )
      )
        throw Error('Incomplete model evidence')
      const result = await request<{ score: number }>(path + '/analysis')
      if (restored.score !== state.score || result.score !== state.score || !restored.over)
        throw Error('Persistence failed')
      console.info(
        'Score ' + state.score + ', LLM turns ' + partner.length + ', coach recommendations ' + count,
      )
    }
    const ctx = new OfflineAudioContext(1, 48000, 48000)
    for (const voice of narrators) {
      for (const k of Object.keys(phrases)) {
        const key = recording(voice.id, k as Clip)
        const buffer = await ctx.decodeAudioData(await (await fetch(clipURL(key))).arrayBuffer())
        const pcm = buffer.getChannelData(0)
        if (
          buffer.duration < 0.5 ||
          !pcm.some((x) => Math.abs(x) > 0.08) ||
          pcm.some((x) => !Number.isFinite(x) || Math.abs(x) >= 1)
        )
          throw Error('Bad clip ' + key)
      }
    }
    console.info(
      'Verified lessons ' + count + ', clips ' + Object.keys(phrases).length * narrators.length,
    )
    console.info('ASTRA_TEST_OK')
  } catch (e) {
    console.error('ASTRA_TEST_FAIL ' + String(e))
  }
}
