import { useEffect, useState } from 'react'
import {
  BookOpen,
  GraduationCap,
  ChevronRight,
  CircleHelp,
  House,
  Layers,
  List,
  Play,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react'
import { Trainer } from './Narrator'
import { PartnerBadge } from './Partner'
import type { Partner } from './Partner'
import type { Training } from './Narrator'
import { Seal, Suit } from './Art'
import { Card, Stack } from './Cards'
import { Counters, EventRow } from './Shared'
import type { DialogName, Game, Selection } from './model'
import {
  alternatives,
  colorOf,
  eventName,
  hintName,
  percent,
  levels,
  rankOf,
  suits,
  sum,
  two,
} from './model'

type Props = {
  partner: Partner
  training: Training
  showAdvice: () => void
  game: Game
  busy: boolean
  open: (panel: DialogName) => void
  home: () => void
  move: (uid: number) => void
  select: Selection
  setSelect: (s: Selection) => void
  inspect: (index: number) => void
}

export function Table({
  partner,
  training,
  showAdvice,
  game: g,
  busy,
  open,
  home,
  move,
  select,
  setSelect,
  inspect,
}: Props) {
  const [preview, setPreview] = useState<number | null>(null)
  const [confirm, setConfirm] = useState(false)
  const latest = g.events.at(-1)
  const marked = latest?.actor === 1 && latest.uid >= 10 ? latest.touched : []
  const active = !busy && !g.over
  const learning = training.enabled && !g.over
  const suggested = (uid: number) => (learning && g.advice?.uid === uid ? ' coached' : '')
  const isHint = select?.side === 'other'
  const ix = select?.index ?? 0
  const card = g.other[ix]
  const slot = g.hand[ix]
  const color = colorOf(card)
  const rank = rankOf(card)
  const partnerKnows = alternatives(g.otherMasks[ix])
  const pick = (side: 'other' | 'own', index: number) => {
    setSelect(select?.side === side && select.index === index ? null : { side, index })
  }
  useEffect(() => {
    setConfirm(false)
    setPreview(null)
  }, [select, g.revision])
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (document.querySelector('dialog[open]') || e.altKey || e.ctrlKey || e.metaKey || !active)
        return
      if (e.key === 'Escape') setSelect(null)
      if (/^[1-5]$/.test(e.key) && Number(e.key) <= g.hand.length)
        setSelect({ side: 'own', index: Number(e.key) - 1 })
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [setSelect, active, g.hand.length])
  function hintButton(uid: number) {
    const count = g.other.filter((c) =>
      uid >= 15 ? rankOf(c) === uid - 14 : colorOf(c) === uid - 10,
    ).length
    return (
      <button
        className={'btn' + suggested(uid)}
        disabled={!active || !g.legal.includes(uid)}
        onMouseEnter={() => setPreview(uid)}
        onMouseLeave={() => setPreview(null)}
        onFocus={() => setPreview(uid)}
        onBlur={() => setPreview(null)}
        onClick={() => move(uid)}
      >
        {uid < 15 && <Suit color={uid - 10} />}
        {hintName(uid)} <small>×{count}</small>
      </button>
    )
  }
  const shortTurn = g.over
    ? 'Партия завершена'
    : partner.loading
      ? 'Загрузка LLM…'
      : busy
        ? learning && !g.advice
          ? 'Тренер думает…'
          : 'Напарник думает…'
        : `Ваш ход · ${two(g.revision + 1)}`
  return (
    <main className={learning ? 'inGame learning' : 'inGame'}>
      <header className="toolbar">
        <button className="wordmark" onClick={home} aria-label="На главную">
          <Seal />
          <span>
            As<b>tra</b>
          </span>
        </button>
        <div className="live">
          <i />
          {shortTurn}
        </div>
        <nav className="tools">
          {!g.over && (
            <button
              className="textBtn lessonToggle"
              aria-label="Тренер"
              aria-pressed={learning}
              disabled={busy}
              onClick={() => training.enter(!learning)}
            >
              <GraduationCap size={18} />
              <span>Тренер</span>
            </button>
          )}
          <button className="textBtn" onClick={() => open('rules')} aria-label="Правила">
            <BookOpen size={16} />
            <span>Правила</span>
          </button>
          <button className="textBtn shortLog" onClick={() => open('log')} aria-label="История ходов">
            <List size={18} />
          </button>
          <button className="textBtn" onClick={home} aria-label="В меню" disabled={busy}>
            <House size={16} />
            <span>Меню</span>
          </button>
        </nav>
      </header>
      <div className="layout">
        <section className="board" aria-label="Игровой стол">
          <Counters
            data={[
              [g.score, 'Очки'],
              [g.clues, 'Подсказки'],
              [g.lives, 'Жизни'],
              [g.deck, 'Колода'],
            ]}
          />
          <div className="sideLabel">
            <h2>
              Напарник{' '}
              <small title="Сложность и цель партии">
                {levels[g.policy].name} · {levels[g.policy].target}+
              </small>
              {!g.over && (
                <PartnerBadge
                  partner={partner}
                  info={g.inference}
                  busy={busy}
                  open={() => open('partner')}
                />
              )}
            </h2>
            <span>
              {g.over
                ? 'Рука напарника'
                : g.clues > 0
                  ? 'Выберите карту для подсказки'
                  : 'Нет подсказок'}
            </span>
          </div>
          <div className="cards partner">
            {g.other.map((c, i) => {
              const match =
                preview == null
                  ? false
                  : preview >= 15
                    ? rankOf(c) === preview - 14
                    : colorOf(c) === preview - 10
              return (
                <Card
                  key={i}
                  actual={c}
                  mask={g.otherMasks[i]}
                  index={i}
                  side="other"
                  selected={isHint && ix === i}
                  marked={match}
                  dimmed={preview != null && !match}
                  disabled={!active}
                  pick={() => pick('other', i)}
                />
              )
            })}
          </div>
          <div className="launches">
            <div className="sideLabel">
              <h3>Фейерверки</h3>
              <button className="textBtn" onClick={() => open('discard')}>
                <Layers size={13} />
                Сброс · {sum(g.discarded)}
                <ChevronRight size={13} />
              </button>
            </div>
            <div className="stacks">
              {g.stacks.map((n, i) => (
                <Stack key={i} height={n} color={i} />
              ))}
            </div>
          </div>
          <div className="sideLabel">
            <h2>Ваша рука</h2>
            <span className={marked.length ? 'emphasis' : ''} aria-live="polite">
              {g.over
                ? 'Карты открыты'
                : marked.length
                  ? eventName(latest!)
                  : g.turnsLeft
                    ? g.turnsLeft === 1
                      ? 'Последний ход!'
                      : 'Осталось два хода'
                    : 'Выберите карту для хода'}
            </span>
          </div>
          <div className="cards own">
            {g.hand.map((s, i) => (
              <Card
                key={i}
                actual={g.revealed?.[i]}
                mask={s.mask}
                index={i}
                side="own"
                selected={select?.side === 'own' && ix === i}
                marked={marked.includes(i)}
                dimmed={false}
                disabled={!active}
                pick={() => pick('own', i)}
              />
            ))}
          </div>
          <div className={`commands ${select ? 'chosen' : ''}`}>
            {g.over ? (
              <>
                <span>
                  Итог <b>{g.score} / 25</b>
                </span>
                <button className="btn primary" onClick={() => open('end')}>
                  Результат
                  <ChevronRight size={15} />
                </button>
              </>
            ) : busy ? (
              <span className="muted">
                {learning && !g.advice ? 'Тренер выбирает ход…' : 'Напарник выбирает ход…'}
              </span>
            ) : !select ? (
              <>
                <span className="tip">
                  {learning
                    ? 'Вы можете выбрать любой доступный ход'
                    : g.turnsLeft
                      ? 'Финальный круг'
                      : g.clues === 0
                        ? 'Сброс вернёт одну подсказку'
                        : g.revision === 0
                          ? 'Для начала подскажите число или цвет'
                          : 'Карта напарника — подсказка, своя — ход'}
                </span>
                {learning ? (
                  <button className="btn" onClick={() => open('log')}>
                    <List size={15} />
                    История
                  </button>
                ) : (
                  <button className="btn" disabled={busy} onClick={() => open('coach')}>
                    <Sparkles size={15} />
                    Совет
                  </button>
                )}
              </>
            ) : (
              <>
                <button
                  className="iconBtn unpick"
                  onClick={() => setSelect(null)}
                  title="Отменить выбор"
                  aria-label="Отменить выбор"
                >
                  <X size={15} />
                </button>
                {isHint ? (
                  <>
                    <div className="actionInfo">
                      <strong>{g.clues ? 'Дать подсказку' : 'Подсказки закончились'}</strong>
                      <span>
                        {!g.clues
                          ? 'Сбросьте свою карту для пополнения'
                          : partnerKnows.colors.length === 1 && partnerKnows.ranks.length === 1
                            ? 'Эта карта уже известна ИИ'
                            : partnerKnows.colors.length === 1
                              ? `ИИ знает цвет · ${suits[color]}`
                              : partnerKnows.ranks.length === 1
                                ? `ИИ знает число ${rank}`
                                : 'Будут отмечены все совпадения'}
                      </span>
                    </div>
                    <div className="pair">
                      {hintButton(10 + color)}
                      {hintButton(14 + rank)}
                    </div>
                  </>
                ) : (
                  <>
                    <button className="actionInfo infoLink" onClick={() => inspect(ix)}>
                      <strong>
                        Карта № {ix + 1} <CircleHelp size={13} />
                      </strong>
                      <span>{confirm ? 'Последняя жизнь!' : `Шанс успеха ${percent(slot.play)}`}</span>
                    </button>
                    <div className="pair">
                      <button
                        className={'btn primary' + suggested(5 + ix)}
                        disabled={busy || !g.legal.includes(5 + ix)}
                        onClick={() => {
                          if (!confirm && g.lives === 1 && slot.play < 1) setConfirm(true)
                          else move(5 + ix)
                        }}
                      >
                        <Play size={14} />
                        {confirm ? 'Рискнуть' : 'Сыграть'}
                      </button>
                      <button
                        className={'btn' + suggested(ix)}
                        disabled={busy || !g.legal.includes(ix)}
                        title={
                          g.clues === 8 ? 'При 8 подсказках сброс недоступен' : 'Вернуть подсказку'
                        }
                        onClick={() => move(ix)}
                      >
                        <Trash2 size={14} />
                        Сбросить
                      </button>
                    </div>
                  </>
                )}
              </>
            )}
          </div>
          {select && !isHint && g.clues === 8 && (
            <span className="smallNote">Сброс недоступен при восьми подсказках</span>
          )}
          {select && !learning && (
            <button className="coachMobile textBtn" disabled={busy} onClick={() => open('coach')}>
              <Sparkles size={13} />
              Совет по ходу
            </button>
          )}
          <button className="mobileUpdate" onClick={() => open('log')}>
            <List size={15} />
            {latest ? `${latest.actor ? 'ИИ' : 'Вы'} · ${eventName(latest)}` : 'История ходов'}
            <ChevronRight size={15} />
          </button>
        </section>

        {learning ? (
          <Trainer
            training={training}
            game={g}
            select={select}
            show={showAdvice}
            busy={busy}
            log={() => open('log')}
          />
        ) : (
          <aside className="journal">
            <div className="journalHeading">
              <h2>Ход партии</h2>
              <button
                className="iconBtn"
                title="Вся история"
                aria-label="Вся история"
                onClick={() => open('log')}
              >
                <List size={18} />
              </button>
            </div>
            {g.turnsLeft != null && !g.over && (
              <div className="finalRound">
                {g.turnsLeft === 1 ? 'Последний ход' : 'Осталось два хода'}
              </div>
            )}
            {g.revision === 0 ? (
              <div className="opening">
                <Seal />
                <h3>Первый ход за вами</h3>
                <p>
                  Верхний ряд — карты напарника. Подскажите ему единицы, если они есть. С них начинается
                  каждый фейерверк.
                </p>
                <p>Внизу ваши карты. ИИ видит их и поможет разобраться с вашей рукой.</p>
                <button className="textBtn" onClick={() => open('rules')}>
                  Правила игры <ChevronRight size={14} />
                </button>
              </div>
            ) : (
              <ol className="entries" aria-live="polite" aria-label="Последние ходы">
                {g.events
                  .slice(-7)
                  .reverse()
                  .map((e) => (
                    <EventRow key={e.turn} item={e} />
                  ))}
              </ol>
            )}
            <div className="journalBottom">
              {g.revision > 0 && (
                <button className="textBtn" onClick={() => open('log')}>
                  {g.over ? 'Разбор решений' : 'Все ходы'}
                  <ChevronRight size={14} />
                </button>
              )}
              {!g.over && select && (
                <button className="textBtn" disabled={busy} onClick={() => open('coach')}>
                  <Sparkles size={14} />
                  Совет
                </button>
              )}
              <span>{g.temporary ? 'Только до выхода' : 'Автосохранение'}</span>
            </div>
          </aside>
        )}
      </div>
    </main>
  )
}
