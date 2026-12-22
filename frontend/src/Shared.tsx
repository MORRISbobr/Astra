import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowRight,
  GraduationCap,
  BookOpen,
  ChartNoAxesColumn,
  ChevronDown,
  X,
  RotateCcw,
  Telescope,
} from 'lucide-react'
import { Seal } from './Art'
import { colorOf, eventName, levels, reasons, two, percent } from './model'
import type { DialogName, EventItem, Game, Policy } from './model'

export function Modal({
  title,
  subtitle,
  close,
  children,
  wide = false,
}: {
  title: string
  subtitle?: string
  close: () => void
  children: ReactNode
  wide?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-labelledby="modal-heading"
      className={wide ? 'wide' : ''}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
    >
      <div className="dialogBody">
        <header className="dialogHeader">
          <div>
            {subtitle && <div className="kicker">{subtitle}</div>}
            <h2 id="modal-heading">{title}</h2>
          </div>
          <button className="iconBtn" aria-label="Закрыть" onClick={close}>
            <X size={20} />
          </button>
        </header>
        <div className="dialogContent">{children}</div>
      </div>
    </dialog>
  )
}

export function Counters({ data }: { data: [number, string][] }) {
  return (
    <div className="counters">
      {data.map(([n, name], i) => (
        <div className="counter" key={name}>
          {i > 0 && <b aria-hidden="true">:</b>}
          <strong key={n}>{two(n)}</strong>
          <span>{name}</span>
        </div>
      ))}
    </div>
  )
}

export function Landing({
  game,
  policy,
  start,
  resume,
  open,
  busy,
  learn,
  learning,
}: {
  game: Game | null
  policy: Policy
  start: () => void
  learn: () => void
  learning: boolean
  resume: () => void
  open: (n: DialogName) => void
  busy: boolean
}) {
  const saved = game && !game.over
  return (
    <main className="landing">
      <div className="intro">
        <Seal className="mainSeal" />
        <h1 className="brand">
          As<span>tra</span>
        </h1>
        <div className="subtitle">Hanabi с ИИ-напарником</div>
        <p className="tagline">
          Соберите вместе пять фейерверков. Вы видите карты друг друга, а свои узнаёте по подсказкам.
        </p>
        <div className="ready">
          <i />
          {busy
            ? 'Подготовка партии'
            : saved
              ? `${learning ? 'Обучение' : game.temporary ? 'Текущая партия' : 'Партия сохранена'} · ${levels[game.policy].name} · Ход ${game.revision + 1}`
              : 'Напарник · LLM'}
        </div>
        <Counters
          data={
            saved
              ? [
                  [game.score, 'Очки'],
                  [game.clues, 'Подсказки'],
                  [game.lives, 'Жизни'],
                  [game.deck, 'Колода'],
                ]
              : [
                  [2, 'Игрока'],
                  [5, 'Цветов'],
                  [8, 'Подсказок'],
                  [25, 'Максимум'],
                ]
          }
        />
        <div className="ornament">
          <i />
        </div>
        <div className="homeActions">
          <button className="btn primary" disabled={busy} onClick={saved ? resume : start}>
            {saved ? 'Продолжить' : 'Начать партию'}
            <ArrowRight size={17} />
          </button>
          <button
            className="btn trainStart"
            disabled={busy}
            onClick={learn}
            title={
              saved && learning
                ? 'Продолжить самостоятельно'
                : 'Тренер разбирает каждый ход голосом и текстом'
            }
          >
            <GraduationCap size={18} />
            {saved && learning ? 'Без тренера' : saved ? 'С тренером' : 'Обучение с ИИ'}
          </button>
        </div>
        <div className="homeNav">
          {saved ? (
            <button className="textBtn" disabled={busy} onClick={() => open('replace')}>
              <RotateCcw size={14} />
              Новая партия
            </button>
          ) : (
            <button className="textBtn" onClick={() => open('strategy')}>
              Сложность <b>{levels[policy].name}</b>
              <ChevronDown size={14} />
            </button>
          )}
          <span />
          <button className="textBtn" onClick={() => open('rules')}>
            <BookOpen size={15} />
            Как играть
          </button>
          <span />
          <button className="textBtn" onClick={() => open('study')}>
            <ChartNoAxesColumn size={15} />
            Результаты LLM
          </button>
          <span />
          <button className="textBtn demoLink" onClick={() => open('demo')}>
            <Telescope size={15} />
            Пример партии
          </button>
        </div>
        {game?.over && (
          <button className="textBtn past" onClick={resume}>
            Разбор последней партии · {game.score} / 25
          </button>
        )}
      </div>
      <footer>
        <span>ASTRA</span>
        <i />
        OpenSpiel Hanabi
        <i />
        <button onClick={() => open('about')}>О проекте</button>
      </footer>
    </main>
  )
}

export function EventRow({ item: e, expanded = false }: { item: EventItem; expanded?: boolean }) {
  const hint = e.uid >= 10
  const cls = hint ? 'hint' : e.uid < 5 ? 'discard' : e.scored ? 'success' : 'miss'
  return (
    <li className={`event ${cls}`}>
      <span className="turnNo">{two(e.turn)}</span>
      <div className="eventText">
        <div className="eventMeta">
          {e.actor === 0 ? 'Вы' : 'ИИ'}
          {hint ? ' · подсказка' : ` · карта № ${(e.uid % 5) + 1}`}
        </div>
        <div className="eventTitle">
          {e.shown !== null && <i className={`tone-${colorOf(e.shown)}`} />}
          {eventName(e)}
        </div>
        {expanded && e.reason && (
          <p className="explain">
            {reasons[e.reason]}
            {e.confidence != null && (
              <span>
                {' '}
                {e.uid >= 5 ? 'Шанс успеха' : 'Вероятность бесполезной карты'} — {percent(e.confidence)}
                .
              </span>
            )}
          </p>
        )}
      </div>
      {e.uid >= 5 && !hint && <span className="delta">{e.scored ? '+1' : '−1 ♥'}</span>}
    </li>
  )
}
