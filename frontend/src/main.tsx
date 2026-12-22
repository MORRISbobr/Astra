import { StrictMode, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { X } from 'lucide-react'
import { Firmament } from './Art'
import { Landing, Modal } from './Shared'
import { Table } from './Table'
import { Panels } from './Panels'
import { usePartner, PartnerControl } from './Partner'
import { ApiError, request } from './model'
import { initialize, portable, localGet, localSet } from './platform'
import { targetFor } from './coach'
import { useTraining } from './Narrator'
import { selfTest } from './diagnostics'
import type { DialogName, Game, Hint, Policy, Selection } from './model'
import './styles.css'

const key = 'session.v1'
function save(game: Game) {
  if (game.temporary || !localSet(key, game.id)) game.temporary = true
}
type Task =
  | { type: 'move'; uid: number }
  | { type: 'start'; level: Policy }
  | { type: 'resume' }
  | { type: 'advice' }
function App() {
  const [game, setGame] = useState<Game | null>(null)
  const [policy, setPolicy] = useState<Policy>('planner')
  const [panel, setPanel] = useState<DialogName | 'inspect' | null>(null)
  const [atTable, setAtTable] = useState(false)
  const [busy, setBusy] = useState(true)
  const [select, setSelect] = useState<Selection>(null)
  const [index, setIndex] = useState(0)
  const [error, setError] = useState('')
  const training = useTraining(game, atTable, busy)
  const partner = usePartner()
  const [blocked, setBlocked] = useState<{ task: Task; message: string } | null>(null)
  const [unavailable, setUnavailable] = useState(false)
  const active = useRef(false)
  useEffect(() => {
    let cancelled = false
    const id = localGet(key)
    initialize()
      .then(() => (id ? request<Game>('games/' + id) : null))
      .then((g) => {
        if (cancelled || !g) return
        setGame(g)
        setPolicy(g.policy)
      })
      .catch((err) => {
        if (cancelled) return
        if (err instanceof ApiError && err.status === 404) {
          localSet(key, null)
        } else if (portable && !(err instanceof ApiError)) setUnavailable(true)
        else setError('Не удалось восстановить партию. Можно начать новую игру.')
      })
      .finally(() => {
        if (!cancelled) setBusy(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  function begin(learn: boolean) {
    training.enter(learn)
    if (game && !game.over) void run({ type: 'resume' })
    else setPanel('strategy')
  }
  async function run(task: Task) {
    if (active.current || busy || partner.loading) return
    active.current = true
    setBusy(true)
    setError('')
    try {
      if (!(await partner.prepare())) {
        if (task.type !== 'start')
          setBlocked({ task, message: 'Для продолжения нужна языковая модель.' })
        return
      }
      if (task.type === 'resume') {
        setAtTable(true)
        setPanel(game?.over ? 'log' : null)
        return
      }
      if (task.type === 'advice') {
        if (!game || game.over) return
        const advice = await request<Hint>(`games/${game.id}/advice`, { revision: game.revision })
        setGame((current) =>
          current?.id === game.id && current.revision === advice.revision
            ? { ...current, advice }
            : current,
        )
        return
      }
      const data =
        task.type === 'start'
          ? await request<Game>('games', { policy: task.level })
          : await request<Game>(`games/${game!.id}/move`, {
              uid: task.uid,
              revision: game!.revision,
            })
      save(data)
      if (!game?.temporary && data.temporary)
        setError('Хранилище недоступно. Эта партия сохранится только до закрытия окна.')
      setGame(data)
      setPolicy(data.policy)
      setAtTable(true)
      setSelect(null)
      setPanel(data.over ? 'end' : null)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && game) {
        try {
          const latest = await request<Game>('games/' + game.id)
          setGame(latest)
          setPanel(latest.over ? 'end' : null)
          setSelect(null)
          setError('Позиция уже изменилась в другой вкладке. Стол обновлён.')
        } catch {
          if (task.type === 'advice') {
            setPanel(null)
            training.enter(false)
          }
          setError('Не удалось обновить стол. Перезагрузите страницу.')
        }
      } else if (task.type === 'advice' || (err instanceof ApiError && err.status === 503)) {
        partner.invalidate()
        setBlocked({
          task,
          message: err instanceof ApiError ? err.message : 'Не удалось получить ответ от модели.',
        })
      } else {
        setError(
          err instanceof ApiError
            ? err.message
            : portable
              ? 'Не удалось выполнить ход. Перезапустите приложение.'
              : 'Нет связи с локальным сервером. Проверьте окно запуска и обновите страницу.',
        )
      }
    } finally {
      setBusy(false)
      active.current = false
    }
  }

  useEffect(() => {
    if (busy || blocked || !atTable || !game || game.over || game.advice) return
    if (training.enabled || panel === 'coach') void run({ type: 'advice' })
  }, [busy, blocked, atTable, game, training.enabled, panel])

  function leavePrompt() {
    if (busy || partner.loading) return
    if (blocked?.task.type === 'advice') {
      if (training.enabled) training.enter(false)
      if (panel === 'coach') setPanel(null)
    }
    setBlocked(null)
  }

  function showAdvice() {
    if (!game?.advice) return
    setSelect(targetFor(game))
    setPanel(null)
  }
  useEffect(() => {
    if (!error) return
    const timer = window.setTimeout(() => setError(''), 6600)
    return () => window.clearTimeout(timer)
  }, [error])

  return (
    <>
      <Firmament />
      {unavailable ? (
        <main className="landing">
          <div className="intro">
            <h2>Не удалось запустить игровой модуль</h2>
            <p className="tagline">
              Откройте приложение в современном браузере с поддержкой WebAssembly или используйте сборку
              для вашей системы.
            </p>
            <button className="btn primary" onClick={() => location.reload()}>
              Повторить запуск
            </button>
          </div>
        </main>
      ) : atTable && game ? (
        <Table
          partner={partner}
          training={training}
          showAdvice={showAdvice}
          game={game}
          busy={busy || partner.loading}
          select={select}
          setSelect={setSelect}
          inspect={(i) => {
            setIndex(i)
            setPanel('inspect')
          }}
          open={setPanel}
          move={(uid) => void run({ type: 'move', uid })}
          home={() => {
            if (!busy && !partner.loading && !active.current) {
              setSelect(null)
              setAtTable(false)
            }
          }}
        />
      ) : (
        <Landing
          game={game}
          policy={policy}
          start={() => setPanel('strategy')}
          busy={busy || partner.loading}
          learn={() => begin(!game || game.over || !training.enabled)}
          learning={training.enabled}
          resume={() => begin(training.enabled)}
          open={setPanel}
        />
      )}
      {panel && !blocked && (
        <Panels
          partner={partner}
          training={training}
          key={panel}
          game={game}
          panel={panel}
          open={setPanel}
          close={() => {
            if (!busy && !partner.loading) setPanel(null)
          }}
          index={index}
          policy={policy}
          start={(level, coaching) => {
            training.enter(coaching)
            void run({ type: 'start', level })
          }}
          busy={busy || partner.loading}
          chooseAdvice={showAdvice}
        />
      )}
      {blocked && (
        <Modal
          title={blocked.task.type === 'advice' ? 'Совет тренера' : 'Подключение LLM'}
          subtitle="Языковая модель"
          close={leavePrompt}
        >
          <div className="llmNotice">
            <p role="alert">
              {blocked.message}{' '}
              {blocked.task.type === 'move' && 'Ход не записан. Позиция осталась прежней.'}
            </p>
            <PartnerControl partner={partner} disabled={busy} />
            <button
              className="btn primary full"
              disabled={busy || partner.loading || !partner.canStart}
              onClick={() => {
                const task = blocked.task
                setBlocked(null)
                void run(task)
              }}
            >
              {blocked.task.type === 'resume'
                ? 'Продолжить'
                : blocked.task.type === 'move'
                  ? 'Повторить ход'
                  : 'Повторить запрос'}
            </button>
          </div>
        </Modal>
      )}
      {error && (
        <div role="alert" className="toast">
          {error}
          <button className="iconBtn" aria-label="Закрыть сообщение" onClick={() => setError('')}>
            <X size={15} />
          </button>
        </div>
      )}
    </>
  )
}
if (portable && ['http:', 'https:'].includes(location.protocol) && 'serviceWorker' in navigator) {
  navigator.serviceWorker.register('./sw.js').catch(() => console.warn('Автономный кэш недоступен.'))
}
if (
  ['?self-test=1', '?self-test=llm'].includes(location.search) &&
  portable &&
  (['astra:', 'file:'].includes(location.protocol) || location.hostname === '127.0.0.1')
)
  void selfTest()
else
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
