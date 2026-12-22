import { useEffect, useRef, useState } from 'react'
import {
  RotateCcw,
  Volume2,
  VolumeX,
  Square,
  GraduationCap,
  List,
  MousePointer2,
  ChevronDown,
} from 'lucide-react'
import type { Game, Selection } from './model'
import { eventName, two } from './model'
import { choice, lesson, line, recap } from './coach'
import type { Clip } from './coach'
import { clipURL, localGet, localSet } from './platform'
import { narrators, voiceFor, recording } from './speech'
import { audioBytes, userRecording, inspectPack } from './voicePack'
import type { Pack } from './voicePack'

let context: AudioContext | undefined
const cache = new Map<string, Promise<AudioBuffer>>()
const MAX_CLIPS = 24
function activate() {
  try {
    context ??= new AudioContext()
    if (context.state !== 'running') void context.resume().catch(() => {})
    // Unlock the output during the user's click, including on mobile Safari.
    const empty = context.createBufferSource()
    empty.buffer = context.createBuffer(1, 1, context.sampleRate)
    empty.connect(context.destination)
    empty.start()
  } catch {
    /* The message and all controls also work without an output device. */
  }
}
function clip(ctx: AudioContext, key: string, pack: Pack | null, phrase: Clip) {
  if (!cache.has(key)) {
    const source = pack
      ? Promise.resolve(audioBytes(pack, phrase))
      : fetch(clipURL(key)).then((r) => {
          if (!r.ok) throw new Error('Нет записи')
          return r.arrayBuffer()
        })
    const loading = source
      .then((b) => ctx.decodeAudioData(b))
      .catch((error) => {
        cache.delete(key)
        throw error
      })
    // Limit memory on phones. Only the original recordings are cached.
    if (cache.size >= MAX_CLIPS) cache.delete(cache.keys().next().value!)
    cache.set(key, loading)
  }
  return cache.get(key)!
}

export function useTraining(g: Game | null, atTable: boolean, busy: boolean) {
  const [enabled, setEnabled] = useState(localGet('lesson') === 'on')
  const [sound, setSound] = useState(localGet('sound') !== 'off')
  const [voice, setVoice] = useState(() => voiceFor(localGet('voice')).id)
  const [external, setExternal] = useState<Pack | null>(null)
  const [packStatus, setPackStatus] = useState('')
  const [importing, setImporting] = useState(false)
  useEffect(() => {
    let mounted = true
    userRecording()
      .then((pack) => {
        if (!mounted || !pack) return
        setExternal(pack)
        if (localGet('voice') === 'user') setVoice('user')
      })
      .catch(() => {})
    return () => {
      mounted = false
    }
  }, [])
  const [readCount, repeat] = useState(0)
  const [status, setStatus] = useState<'quiet' | 'reading' | 'failed'>('quiet')
  const cancel = useRef(() => {})
  const visible = atTable && enabled
  const note = g && visible && (g.over || g.advice) ? lesson(g) : null
  function enter(learn: boolean) {
    if (learn && sound) activate()
    setEnabled(learn)
    localSet('lesson', learn ? 'on' : 'off')
  }
  const clips = note?.clips.join('|')
  useEffect(() => {
    if (!visible || !sound || !clips || busy) {
      setStatus('quiet')
      return
    }
    const ctx = context
    if (!ctx) {
      setStatus('failed')
      return
    }
    let cancelled = false
    const sources: AudioBufferSourceNode[] = []
    const bus = ctx.createGain()
    bus.connect(ctx.destination)
    function stop() {
      if (cancelled) return
      cancelled = true
      const now = bus.context.currentTime
      bus.gain.setValueAtTime(1, now)
      bus.gain.linearRampToValueAtTime(0, now + 0.018)
      for (const src of sources) {
        src.onended = null
        src.stop(now + 0.02)
      }
      setTimeout(() => {
        for (const src of sources) src.disconnect()
        bus.disconnect()
      }, 50)
    }
    cancel.current = () => {
      stop()
      setStatus('quiet')
    }
    const hide = () => {
      if (document.hidden) cancel.current()
    }
    document.addEventListener('visibilitychange', hide)
    setStatus('reading')
    const timer = setTimeout(() => {
      if (!cancelled && ctx.state !== 'running') {
        stop()
        setStatus('failed')
      }
    }, 2200)
    const custom = voice === 'user' ? external : null
    Promise.all(
      (clips.split('|') as Clip[]).map((k) =>
        clip(ctx, custom ? 'user-' + k : recording(voice, k), custom, k),
      ),
    )
      .then((buffers) => {
        if (cancelled) return
        let time = ctx.currentTime + 0.035
        for (const buffer of buffers) {
          const part = ctx.createBufferSource()
          part.buffer = buffer
          part.connect(bus)
          sources.push(part)
          part.start(time)
          time += buffer.duration + 0.07
        }
        sources[sources.length - 1].onended = () => {
          if (!cancelled) setStatus('quiet')
        }
      })
      .catch(() => {
        if (!cancelled) {
          stop()
          setStatus('failed')
        }
      })
    return () => {
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', hide)
      stop()
    }
  }, [visible, clips, sound, g?.revision, g?.id, busy, voice, external, readCount])
  return {
    enabled,
    sound,
    voice,
    external,
    importing,
    packStatus,
    addVoice: async (file: File) => {
      if (importing) return
      if (sound) activate()
      setImporting(true)
      setPackStatus('Проверяем записи…')
      try {
        const pack = await inspectPack(file)
        setPackStatus('')
        try {
          await userRecording(pack)
        } catch {
          setPackStatus('Голос доступен до закрытия игры.')
        }
        cache.clear()
        setExternal(pack)
        setVoice('user')
        localSet('voice', 'user')
      } catch (err) {
        setPackStatus(
          err instanceof Error && /[А-Яа-я]/.test(err.message)
            ? err.message
            : 'Не удалось прочитать набор .astra.',
        )
      } finally {
        setImporting(false)
      }
    },
    chooseVoice: (id: string) => {
      setPackStatus('')
      if (sound) activate()
      const valid = id === 'user' && external ? id : voiceFor(id).id
      setVoice(valid)
      localSet('voice', valid)
    },
    enter,
    note,
    status,
    stop: () => cancel.current(),
    replay: () => {
      activate()
      setSound(true)
      localSet('sound', 'on')
      repeat((n) => n + 1)
    },
    toggleSound: () => {
      if (!sound) activate()
      setSound(!sound)
      localSet('sound', sound ? 'off' : 'on')
    },
  }
}

export type Training = ReturnType<typeof useTraining>
function Playback({ training: t }: { training: Training }) {
  const reading = t.status === 'reading'
  const picker = useRef<HTMLInputElement>(null)
  return (
    <>
      <div className="narration">
        <button
          className="textBtn"
          aria-pressed={t.sound}
          aria-label={t.sound ? 'Выключить голос' : 'Включить голос'}
          onClick={t.toggleSound}
        >
          {t.sound ? <Volume2 size={16} /> : <VolumeX size={16} />}
        </button>
        <label className="voicePicker" title="Голос тренера">
          <select
            aria-label="Голос тренера"
            value={t.voice}
            disabled={t.importing}
            onChange={(e) => {
              if (e.target.value === 'import') picker.current?.click()
              else t.chooseVoice(e.target.value)
            }}
          >
            {narrators.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
            {t.external && <option value="user">{t.external.name} · мой</option>}
            <option value="import">Из файла…</option>
          </select>
          <ChevronDown size={12} aria-hidden="true" />
        </label>
        {reading ? (
          <button className="textBtn" onClick={t.stop} aria-label="Остановить озвучку">
            <Square size={12} fill="currentColor" />
            Стоп
          </button>
        ) : (
          <button className="textBtn" onClick={t.replay} aria-label="Повторить голосом">
            <RotateCcw size={14} />
            Повторить
          </button>
        )}
      </div>
      <input
        ref={picker}
        type="file"
        hidden
        accept=".astra"
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) void t.addVoice(file)
          e.target.value = ''
        }}
      />
      {t.packStatus && (
        <small className="audioNote" role="status">
          {t.packStatus}
        </small>
      )}
      {t.status === 'failed' && (
        <small className="audioNote" role="alert">
          Звук недоступен. Проверьте устройство и нажмите «Повторить».
        </small>
      )}
    </>
  )
}
export function Trainer({
  training: t,
  game: g,
  select,
  show,
  log,
  busy,
}: {
  training: Training
  game: Game
  select: Selection
  show: () => void
  log: () => void
  busy: boolean
}) {
  const n = t.note
  if (!n)
    return (
      <aside className="journal trainer" aria-label="Тренер">
        <div className="journalHeading">
          <h2>
            <GraduationCap size={20} /> Обучение
          </h2>
        </div>
        <div className="llmNotice" role="status">
          <p>Тренер выбирает ход с вашей стороны стола…</p>
        </div>
      </aside>
    )
  const prev = g.events.filter((e) => !e.actor).at(-1)
  const reply = g.events.at(-1)
  const alternative = choice(g, select)
  return (
    <aside className="journal trainer" aria-label="Тренер">
      <div className="journalHeading">
        <h2>
          <GraduationCap size={20} /> Обучение
        </h2>
        <button className="iconBtn" title="Вся история" aria-label="Вся история" onClick={log}>
          <List size={18} />
        </button>
      </div>
      <Playback training={t} />
      <div className="lesson" key={g.revision} aria-live="polite">
        <div className="lessonBefore">
          <div className="kicker">
            {prev ? `Ход ${two(prev.turn)} · ${eventName(prev)}` : 'Ваш первый ход'}
          </div>
          <p>{line(n.after)}</p>
          {reply?.actor === 1 && <div className="answer">ИИ · {eventName(reply)}</div>}
        </div>
        <div className="lessonNext">
          <h3>{n.title}</h3>
          <p>{n.why}</p>
          <div className="lessonDetail">{n.detail}</div>
        </div>
      </div>
      <div className="nextStep">
        <p className={alternative ? 'alternative' : ''}>
          {alternative ||
            (select ? 'Нажмите на подсвеченное действие или выберите другую карту.' : n.step)}
        </p>
        <button className="btn full" onClick={show} disabled={busy || !!(select && !alternative)}>
          <MousePointer2 size={15} />
          {select && !alternative ? 'Карта выбрана' : 'Показать ход'}
        </button>
      </div>
    </aside>
  )
}

export function Summary({ training: t, game: g }: { training: Training; game: Game }) {
  const stats = recap(g.events)
  return (
    <section className="summary">
      <h3>Разбор тренера</h3>
      <Playback training={t} />
      {t.note && (
        <p>
          {line(t.note.after)} {t.note.title}
        </p>
      )}
      <div className="lessonDetail">
        Ваших ходов {stats.moves} · Очков {stats.hits} · Промахов {stats.misses} · Потеряно последних
        копий при сбросе {stats.loss}
      </div>
      {stats.focus && <strong>{stats.focus}</strong>}
      <p>{stats.tip}</p>
    </section>
  )
}
