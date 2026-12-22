import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { loadPyodide } from 'pyodide'
import makeEngine from '../vendor/wasm32/signal_spiel.mjs'
import { boot, storage, play } from '../portable/runtime.mjs'
import { sources, root } from '../tools/sources.mjs'
import { lesson, choice, feedback, recap, matchesHint, targetFor } from '../frontend/src/coach.ts'
import phrases from '../frontend/src/phrases.json' with { type: 'json' }
import { narrators, recording, voiceFor } from '../frontend/src/speech.ts'

const handle = await boot({ loadPyodide, makeEngine, sources })
const fixed = 'a'.repeat(32)
const path = 'games/' + fixed
const record = (seed, policy = 'planner') => JSON.stringify([String(seed), policy, []])

const approved = { text: 'A', model: 'test', input: 101, output: 1, ms: 10 }
const advise = (state, save) => ({
  ...state,
  advice: handle(path + '/advice', { revision: state.revision }, save, approved).data,
})

test('WASM replays and validates a real letter for every partner decision', () => {
  const { data: result } = handle('example')
  assert.equal(result.frames.length, Math.floor(result.turns / 2))
  for (const { action, prompt } of result.frames) {
    assert.equal(action.llm.state, 'chosen')
    assert.ok(prompt.labels.includes(action.llm.label))
    assert.ok(action.llm.candidates.length >= 2)
    assert.equal(action.llm.candidates['ABC'.indexOf(action.llm.label)], action.uid)
  }
  const study = handle('study').data
  assert.ok(study.games > 0 && study.choices === study.partner_turns)
  assert.equal(study.paired, undefined)
})

test('The worker can use a model response once, never a client-provided label or an AI bypass', async () => {
  const save = record('3093010791453025411')
  const move = { uid: 15, revision: 0 }
  const requests = []
  const model = {
    choose: async (prompt) => {
      requests.push(prompt)
      return { ...approved, text: 'B' }
    },
  }
  const advice = await play(handle, model, path + '/advice', { revision: 0 }, save)
  assert.equal(advice.data.uid, 13)
  assert.deepEqual(advice.data.prompt, requests[0])
  assert.equal(advice.save, undefined)
  const result = await play(handle, model, path + '/move', move, save)
  assert.equal(result.data.events[1].uid, 9)
  assert.equal(result.data.revision, 2)
  assert.equal(result.data.inference.state, 'chosen')
  assert.equal(requests.length, 2)
  assert.notDeepEqual(requests[0], requests[1])
  for (const secret of [
    'baseline',
    'candidates',
    'labels',
    'seed',
    'prompt',
    'actual',
    'reasoning',
  ])
    assert.ok(!JSON.stringify(result.data).includes(secret))
  assert.equal((await play(handle, model, path + '/move', move, result.save)).status, 409)
  for (const param of [{ llm: false }, { llm: true }, { text: 'A' }, { candidates: [0] }]) {
    assert.equal(
      (await play(handle, model, path + '/move', { ...move, ...param }, save)).status,
      422,
    )
  }
  assert.equal(requests.length, 2)
  assert.deepEqual(handle(path, null, result.save).data, result.data)
})

test('No decision or state change on failure, even if the request times out', async () => {
  const save = record('3093010791453025411')
  for (const choose of [
    async () => {
      throw Error('offline')
    },
    async () => ({ error: 'timeout' }),
    async () => ({ text: 'D' }),
    async () => null,
  ]) {
    const rejected = await play(handle, { choose }, path + '/move', { uid: 15, revision: 0 }, save)
    assert.equal(rejected.status, 503)
    assert.equal(rejected.save, undefined)
    assert.equal(rejected.data, undefined)
    assert.equal(handle(path, null, save).data.revision, 0)
  }
})

test('An absent or corrupted model cannot activate the local inference path', async () => {
  const { localModel, verify } = await import('../portable/inference.mjs')
  await assert.rejects(verify(new Blob(['bad'])), /weights/)
  const model = localModel({ builtin: false })
  const config = await model.configure('llm/load', { file: new Blob(['bad']) })
  assert.equal(config.loaded, false)
  assert.equal(config.available, false)
  assert.equal(config.error, 'weights')
  assert.equal((await model.choose({})).error, 'unavailable')
})

test('Coach cannot tell apart two hidden hands with the same observations', () => {
  const a = handle(path, null, record(244)).data
  const b = handle(path, null, record(3394)).data
  assert.deepEqual(a, b)
  assert.deepEqual(lesson(advise(a, record(244))), lesson(advise(b, record(3394))))
  assert.equal(a.seed, undefined)
  assert.equal(a.revealed, undefined)
})
for (const policy of ['planner', 'manual', 'rules']) {
  test('Every human turn has a legal cue and Russian narration with ' + policy, () => {
    let save = record(900002, policy)
    let { data: g } = handle(path, null, save)
    let total = 0
    while (!g.over) {
      g = advise(g, save)
      const lessonData = lesson(g)
      assert.equal(lessonData.clips.length, 3)
      assert.ok(lessonData.step.length > 12 && lessonData.why.length > 8)
      for (const key of lessonData.clips) assert.ok(phrases[key])
      const target = targetFor(g)
      const uid = g.advice.uid
      assert.equal(choice(g, target), null)
      assert.ok(g.legal.includes(uid))
      assert.ok(target.index >= 0 && target.index <= 4)
      if (uid >= 10) assert.ok(matchesHint(g.other[target.index], uid))
      else assert.equal(target.index, uid % 5)
      assert.equal(
        g.events.some((e) => 'reason' in e || 'confidence' in e),
        false,
      )
      const turn = g.revision
      const next = handle(path + '/move', { uid, revision: turn }, save, approved)
      assert.ok(next.data.revision > turn)
      assert.equal(handle(path + '/move', { uid, revision: turn }, next.save).status, 409)
      if (!total) assert.deepEqual(handle(path, null, next.save).data, next.data)
      ;({ data: g, save } = next)
      assert.ok(++total < 51)
    }
    assert.equal(recap(g.events).moves, total)
    assert.equal(lesson(g).clips.length, 2)
    assert.ok(lesson(g).clips.every((k) => phrases[k]))
    const exported = handle(path + '/export', null, save).data
    assert.equal(exported.score, g.score)
    const audit = handle(path + '/analysis', null, save).data
    assert.equal(audit.turns, g.revision)
    assert.equal(audit.score, g.score)
  })
}
test('Feedback distinguishes a critical five, a repeated clue and a scored card', () => {
  const view = (event) => ({ events: [{ actor: 0, turn: 5, ...event }], clues: 3, lives: 2 })
  assert.equal(feedback(view({ uid: 3, shown: 9, wasCritical: true })), 'dropFive')
  assert.equal(feedback(view({ uid: 14, touched: [0], eliminated: 0 })), 'hintRepeated')
  assert.equal(feedback(view({ uid: 6, scored: true, shown: 9 })), 'hit5')
  assert.equal(
    feedback(view({ uid: 6, scored: false, shown: 8, wasCritical: true })),
    'criticalMiss',
  )
  assert.equal(feedback(view({ uid: 5, scored: false, shown: 4, wasSpent: true })), 'missOld')
})
test('Reject seed injection, stale revisions, illegal moves and unfinished exports', () => {
  assert.equal(handle('games', { policy: 'planner', seed: 123 }).status, 422)
  assert.equal(handle(path).status, 404)
  const secret = record(87)
  for (const uid of [-1, 0, true, '10', 20])
    assert.equal(handle(path + '/move', { uid, revision: 0 }, secret).status, 422)
  assert.equal(handle(path + '/move', { uid: 10, revision: 1 }, secret).status, 409)
  for (const route of ['/analysis', '/export'])
    assert.equal(handle(path + route, null, secret).status, 409)
})
test('The memory fallback guards against concurrent rewrites', async () => {
  const db = storage(() => {
    throw Error('Storage disabled')
  })
  assert.equal(await db.persistent, false)
  assert.equal(await db.put(fixed, undefined, 'start'), true)
  assert.equal(await db.put(fixed, 'start', 'one'), true)
  assert.equal(await db.put(fixed, 'start', 'two'), false)
  assert.equal(await db.get(fixed), 'one')
})
test('Voice library includes every action and nonempty MP3 audio', () => {
  for (let uid = 0; uid < 20; uid++) {
    assert.ok(phrases['move' + uid])
    assert.ok(phrases['again' + uid])
  }
  assert.ok(narrators.length >= 2)
  assert.equal(voiceFor('missing').id, narrators[0].id)
  assert.equal(new Set(narrators.map((v) => v.id)).size, narrators.length)
  for (const [key, line] of Object.entries(phrases)) {
    assert.match(line, /[А-Яа-яЁё]/u)
    for (const voice of narrators) {
      const filename = join(root, 'frontend/public/voice', recording(voice.id, key) + '.mp3')
      assert.ok(statSync(filename).size > 5000)
      assert.equal(readFileSync(filename)[0], 255)
    }
  }
})

test('The trainer varies repeated tips and warns about low-odds endgames', () => {
  const g = advise(handle(path, null, record(244)).data, record(244))
  const uid = g.advice.uid
  const repeat = {
    ...g,
    revision: 2,
    events: [
      { actor: 0, turn: 1, uid, touched: [], eliminated: 2 },
      { actor: 1, uid: 5, turn: 2, touched: [] },
    ],
  }
  assert.equal(lesson(repeat).clips[1], 'again' + uid)
  const risky = {
    ...g,
    turnsLeft: 2,
    revision: 68,
    advice: { uid: 5, reason: 'risk', confidence: 0.38 },
  }
  risky.hand[0].play = 0.38
  assert.equal(lesson(risky).clips[2], 'riskLow')
  assert.equal(lesson({ ...risky, turnsLeft: null, lives: 2 }).clips[2], 'riskLastTwo')
})

test('Cooperative difficulties are ordered, distinct, and compatible with saved games', async () => {
  const { levels } = await import('../frontend/src/model.ts')
  assert.deepEqual(
    Object.values(levels).map((x) => x.name),
    ['Лёгкая', 'Средняя', 'Сложная'],
  )
  assert.deepEqual(
    Object.values(levels).map((x) => x.target),
    [12, 16, 20],
  )
  const profile = JSON.parse(readFileSync(join(root, 'reports/difficulty/summary.json'), 'utf8'))
  assert.deepEqual(Object.keys(levels), Object.values(profile.levels))
  for (const [level, id] of Object.entries(profile.levels)) {
    assert.equal(profile.targets[level], levels[id].target)
    const result = handle(path, null, record(9876, id))
    assert.equal(result.data.policy, id)
  }
})
test('Coach uses natural playback only, independent of old speed preferences', () => {
  const code = readFileSync(join(root, 'frontend/src/Narrator.tsx'), 'utf8')
  assert.doesNotMatch(code, /playbackRate|speechTempo|[sS]peed|скорость/i)
})

test('An imported local pack must include the exact script and only embedded sound', async () => {
  const { unpack, audioBytes } = await import('../frontend/src/voicePack.ts')
  const clip = readFileSync(
    join(root, 'frontend/public/voice', recording(narrators[0].id, 'move15') + '.mp3'),
  )
  const sample = clip.toString('base64')
  const data = {
    name: 'Мой голос',
    format: 'astra-voice-1',
    clips: Object.fromEntries(Object.entries(phrases).map(([k, s]) => [k, [s, sample]])),
  }
  const parsed = unpack(JSON.stringify(data))
  assert.deepEqual(Buffer.from(audioBytes(parsed, 'welcome')), clip)
  data.clips.welcome[0] = 'Другая запись'
  assert.throws(() => unpack(JSON.stringify(data)))
  data.clips.welcome = [phrases.welcome, 'https://example.com/']
  assert.throws(() => unpack(JSON.stringify(data)))
  delete data.clips.welcome
  assert.throws(() => unpack(JSON.stringify(data)))
  assert.throws(() => unpack('null'))
})
