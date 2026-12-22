import { useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight, Eye, EyeOff } from 'lucide-react'
import { Suit } from './Art'
import { Card, Stack } from './Cards'
import { Modal } from './Shared'
import { ModelEvidence } from './Partner'
import type { EventItem, Slot } from './model'
import { actionName, cardName, colorOf, eventName, percent, rankOf, reasons, request } from './model'
import './replay.css'

type Frame = {
  prompt?: { system: string; user: string }
  turn: number
  human: EventItem
  action: EventItem
  hand: Slot[]
  visible: number[]
  actual: number[]
  clues: number
  lives: number
  stacks: number[]
  deck: number
  cases?: { card: number; weight: number; playable: boolean }[]
  threshold?: number
  eliminated?: number
}
type Analysis = { frames: Frame[]; score: number; turns: number; errors: number }

export function Replay({ id, close }: { id?: string; close: () => void }) {
  const [data, setData] = useState<Analysis>()
  const [error, setError] = useState(false)
  const [index, setIndex] = useState(0)
  const [reveal, setReveal] = useState(false)
  useEffect(() => {
    let active = true
    setData(undefined)
    setError(false)
    setReveal(false)
    request<Analysis>(id ? 'games/' + id + '/analysis' : 'example')
      .then((result) => {
        if (!active) return
        setIndex(0)
        setData(result)
      })
      .catch(() => {
        if (active) setError(true)
      })
    return () => {
      active = false
    }
  }, [id])
  const f = data?.frames[index]
  const e = f?.action
  const to = (i: number) => {
    setReveal(false)
    setIndex(i)
  }
  useEffect(() => {
    document.querySelector('.replay')?.closest('.dialogContent')?.scrollTo(0, 0)
  }, [index])
  const mistake =
    data?.frames.findIndex((x) => x.action.uid >= 5 && x.action.uid < 10 && !x.action.scored) ?? -1
  const selected = e && e.uid < 10 ? e.uid % 5 : -1
  return (
    <Modal
      title="Как модель выбрала ход"
      wide
      close={close}
      subtitle={
        data ? `${id ? 'Ваша партия' : 'Пример'} · ${data.score} из 25 · ходов ${data.turns}` : 'Разбор'
      }
    >
      {error ? (
        <p>Не удалось проверить журнал партии.</p>
      ) : !f || !e || !data ? (
        <p>Восстановление ходов…</p>
      ) : (
        <div className="replay">
          {e.llm && (
            <div className="nextChoice">
              <span>Ответ LLM · {e.llm.label}</span>
              {mistake >= 0 && mistake !== index && (
                <button className="textBtn" onClick={() => to(mistake)}>
                  Промах · ход {data.frames[mistake].turn}
                </button>
              )}
              <button
                className="textBtn"
                onClick={(event) => {
                  const evidence = event.currentTarget
                    .closest('.replay')
                    ?.querySelector('details.modelEvidence')
                  if (evidence instanceof HTMLDetailsElement) {
                    evidence.open = true
                    evidence.scrollIntoView({ block: 'start' })
                  }
                }}
              >
                Запрос и ответ <ChevronRight size={14} />
              </button>
            </div>
          )}
          <div className="transport">
            <button
              className="iconBtn"
              aria-label="Предыдущий ход ИИ"
              disabled={index === 0}
              onClick={() => to(index - 1)}
            >
              <ChevronLeft size={17} />
            </button>
            <input
              aria-label="Номер решения ИИ"
              type="range"
              min="1"
              max={data.frames.length}
              value={index + 1}
              onChange={(event) => to(Number(event.target.value) - 1)}
            />
            <button
              className="iconBtn"
              aria-label="Следующий ход ИИ"
              disabled={index === data.frames.length - 1}
              onClick={() => to(index + 1)}
            >
              <ChevronRight size={17} />
            </button>
            <span>
              Ход {f.turn} / {data.turns}
            </span>
          </div>
          <div className="before">
            <div>
              Предыдущий ход <b>{eventName(f.human)}</b>
            </div>
            <div>
              Подсказки <b>{f.clues}</b> · Жизни <b>{f.lives}</b>
            </div>
          </div>
          <div className="stacks">
            {f.stacks.map((height, c) => (
              <Stack key={c} color={c} height={height} />
            ))}
          </div>
          <div className="viewTitle">
            <h3>{reveal ? 'Карты в руке ИИ' : 'Что знал ИИ'}</h3>
            <button className="textBtn" onClick={() => setReveal(!reveal)}>
              {reveal ? <EyeOff size={16} /> : <Eye size={16} />}
              {reveal ? 'Скрыть карты' : 'Открыть карты'}
            </button>
          </div>
          <div className="cards">
            {f.hand.map((slot, i) => (
              <div className="mini" key={i}>
                <Card
                  side="review"
                  index={i}
                  actual={reveal ? f.actual[i] : undefined}
                  mask={slot.mask}
                  marked={false}
                  selected={selected === i}
                  disabled
                  dimmed={false}
                  pick={() => {}}
                />
                <strong className={slot.play === 1 ? 'certain' : ''}>{percent(slot.play)}</strong>
              </div>
            ))}
          </div>
          <p className="muted small">Проценты показывают шанс успешного розыгрыша до хода.</p>
          <div className="seen">
            <span>ИИ видит у игрока</span>
            <div>
              {f.visible.map((card, i) => (
                <b
                  key={i}
                  title={cardName(card)}
                  className={`tone-${colorOf(card)} ${e.touched.includes(i) ? 'indicated' : ''}`}
                >
                  <Suit color={colorOf(card)} />
                  {rankOf(card)}
                </b>
              ))}
            </div>
          </div>
          <div className="verdict">
            <strong>{actionName(e.uid)}</strong>
            <p>
              {f.threshold != null
                ? `Оценка успеха — ${percent(f.hand[selected].play)}. Порог риска на этом ходу — ${percent(f.threshold)}.`
                : e.reason && reasons[e.reason]}
              {f.eliminated != null && <span> Исключено вариантов по руке — {f.eliminated}.</span>}
            </p>
            {f.cases && f.cases.length <= 5 && (
              <div className="cases">
                {f.cases.map((item) => (
                  <span
                    key={item.card}
                    className={'tone-' + colorOf(item.card)}
                    title={item.playable ? 'Можно сыграть' : 'Сейчас не подходит'}
                  >
                    <Suit color={colorOf(item.card)} />
                    {rankOf(item.card)} · {percent(item.weight)}
                    {item.playable ? ' ✓' : ''}
                  </span>
                ))}
              </div>
            )}
            <span>
              {eventName(e)} · Счёт после хода {e.score} / 25
            </span>
          </div>
          {e.llm && <ModelEvidence key={f.turn} trace={e.llm} prompt={f.prompt} />}
          {mistake >= 0 && mistake !== index && (
            <button className="textBtn mistake" onClick={() => to(mistake)}>
              Перейти к промаху ИИ <ChevronRight size={14} />
            </button>
          )}
        </div>
      )}
    </Modal>
  )
}
