import { useEffect, useState } from 'react'
import { ArrowRight, Check, ChevronRight, Download, Sparkles } from 'lucide-react'
import { Modal, EventRow } from './Shared'
import { Replay } from './Replay'
import { ModelEvidence, PartnerControl, PartnerDetails, PartnerTotals } from './Partner'
import type { Partner } from './Partner'
import { Summary } from './Narrator'
import type { Training } from './Narrator'
import { Seal, Suit } from './Art'
import {
  actionName,
  alternatives,
  decimal,
  numbers,
  percent,
  levels,
  reasons,
  request,
  suits,
  sum,
} from './model'
import type { DialogName, Game, Policy, Study } from './model'

type Props = {
  partner: Partner
  training: Training
  panel: DialogName | 'inspect'
  close: () => void
  game: Game | null
  index: number
  open: (panel: DialogName) => void
  policy: Policy
  start: (p: Policy, coaching: boolean) => void
  chooseAdvice: () => void
  busy: boolean
}

function Rulebook() {
  return (
    <div className="rulebook">
      <p>
        Ваша общая цель — набрать 25 очков. Соберите по одному ряду каждого цвета от 1 до 5. Ходите по
        очереди, начиная с вас.
      </p>
      <div className="demoRow">
        {suits.map((name, i) => (
          <div className={'tone-' + i} key={name}>
            <Suit color={i} />
            {name}
          </div>
        ))}
      </div>
      <h3>Один ход — одно действие</h3>
      <ol className="how">
        <li>
          <b>Дать подсказку.</b> Нажмите на карту ИИ сверху. Назовите цвет или число за одну подсказку.
          Отметятся все совпадающие карты. Точка и цифра под картой показывают, что уже знает ИИ.
        </li>
        <li>
          <b>Сыграть свою карту.</b> Нажмите на карту снизу. Если в ряду уже есть синяя 2, дальше нужна
          синяя 3. Верный ход даёт очко. Промах отправляет карту в сброс и забирает жизнь.
        </li>
        <li>
          <b>Сбросить карту.</b> Вы получите одну подсказку. Когда их восемь, сброс закрыт. Завершение
          ряда пятёркой также возвращает подсказку, если есть место.
        </li>
      </ol>
      <h3>Что важно помнить</h3>
      <p>
        Каждого цвета в колоде три единицы, по две двойки, тройки и четвёрки и одна пятёрка. После игры
        или сброса карты сдвигаются влево, новая приходит справа. При пустой колоде каждый ходит ещё
        раз.
      </p>
      <p>
        Если закончились жизни, OpenSpiel обнуляет счёт. Можно закончить с любым результатом от 0 до 25.
        Чем больше, тем лучше.
      </p>
      <h3>Сложность партии</h3>
      <p>
        На лёгком уровне цель команды составляет 12 очков, на среднем 16, на сложном 20. Чем выше
        сложность, тем больше планирования берёте на себя. Считается итоговый результат. Даже достигнув
        цели, вы можете продолжать до 25 очков.
      </p>
      <h3>Помощь во время игры</h3>
      <p>
        Кнопка «Тренер» включает обучение в любой момент партии. Тренер оценивает прошлый ход и
        предлагает следующий голосом и текстом. «Показать ход» выбирает карту. Действие всегда
        подтверждаете вы.
      </p>
      <p>
        «Совет» вызывает LLM только с теми данными, которые доступны вам. Выберите свою карту и нажмите
        на её номер в панели действий, чтобы увидеть оставшиеся варианты. Клавиши 1–5 выбирают карту,
        Esc снимает выбор.
      </p>
    </div>
  )
}

function Pile({ game: g }: { game: Game }) {
  return (
    <>
      <p>
        Сюда попадают сброшенные карты и неудачные розыгрыши. Цифра в клетке показывает, сколько копий
        выбыло.
      </p>
      <div className="matrix">
        <div />
        {numbers.map((n) => (
          <b key={n}>{n}</b>
        ))}
        {suits.map((s, i) => (
          <div className={'matrixRow tone-' + i} key={s}>
            <strong>
              <Suit color={i} />
              {s}
            </strong>
            {numbers.map((n) => {
              const count = g.discarded[5 * i + n - 1]
              const lost = count === [3, 2, 2, 2, 1][n - 1] && g.stacks[i] < n
              return (
                <span className={lost ? 'lost' : count ? 'has' : ''} key={n}>
                  {count || '–'}
                </span>
              )
            })}
          </div>
        ))}
      </div>
      <p className="muted small">
        Красная рамка означает, что все копии нужной карты потеряны. Выше этого числа фейерверк уже не
        поднять.
      </p>
    </>
  )
}

function Inspection({ game: g, index: i }: { game: Game; index: number }) {
  const card = g.hand[i]
  return (
    <>
      <div className="odds">
        <div>
          <strong>{percent(card.play)}</strong>Можно сыграть
        </div>
        <div>
          <strong>{percent(card.spent)}</strong>Уже не нужна
        </div>
        <div>
          <strong>{percent(card.critical)}</strong>Последняя нужная копия
        </div>
      </div>
      <p>Ярко отмечены возможные карты с учётом подсказок, видимых карт и оставшихся копий.</p>
      <div className="matrix choices">
        <div />
        {numbers.map((n) => (
          <b key={n}>{n}</b>
        ))}
        {suits.map((s, c) => (
          <div className={'matrixRow tone-' + c} key={s}>
            <strong>
              <Suit color={c} />
              {s}
            </strong>
            {numbers.map((n) => {
              const possible = card.possible & (1 << (c * 5 + n - 1))
              return (
                <span key={n} className={possible ? 'has' : ''}>
                  {possible ? n : '–'}
                </span>
              )
            })}
          </div>
        ))}
      </div>
      <p className="muted small">
        Оценки могут пересекаться. К примеру, единственную оставшуюся пятёрку иногда уже можно сыграть.
        Выбор подсказки напарником не меняет веса вариантов сверх её буквального смысла.
      </p>
    </>
  )
}

function Results() {
  const [study, setStudy] = useState<Study>()
  const [error, setError] = useState(false)
  useEffect(() => {
    request<Study>('study')
      .then(setStudy)
      .catch(() => setError(true))
  }, [])
  if (error) return <p>Не удалось открыть результаты теста.</p>
  if (!study) return <p>Загрузка результатов…</p>
  const num = (n: number) => n.toLocaleString('ru-RU')
  return (
    <div className="rulebook">
      <h3>Qwen 2.5 · лёгкая сложность</h3>
      <p>
        В тесте было {study.games} раздач. За человека действовал один и тот же тестовый алгоритм.
        Результаты показывают, как эта пара справилась с разными раздачами.
      </p>
      <dl className="stats">
        <div>
          <dt>Средний счёт</dt>
          <dd>{decimal(study.mean, 3)} из 25</dd>
        </div>
        <div>
          <dt>Ответы LLM на ходах напарника</dt>
          <dd>
            {num(study.choices)} из {num(study.partner_turns)}
          </dd>
        </div>
        <div>
          <dt>Промахи напарника при розыгрыше</dt>
          <dd>
            {num(study.partner_misses)} из {num(study.partner_plays)}
          </dd>
        </div>
        <div>
          <dt>Доля промахов команды при розыгрыше</dt>
          <dd>{decimal(study.error_per_play * 100)}%</dd>
        </div>
        <div>
          <dt>Медиана времени запроса</dt>
          <dd>{num(study.median_ms)} мс</dd>
        </div>
      </dl>
      <h3>Что получает модель</h3>
      <p>
        Игра предлагает два или три действия. Модель отвечает одной буквой. В тесте она выбрала A{' '}
        {num(study.labels.A || 0)} раз, B — {num(study.labels.B || 0)}, C — {num(study.labels.C || 0)}.
        Варианты упорядочены по оценке игры, поэтому первый часто оказывается полезным.
      </p>
      <p className="small muted">
        Тест на локальном сервере llama.cpp. Всего {num(study.input_tokens + study.output_tokens)}{' '}
        токенов. Плата за API — 0. Время в приложении зависит от вашего устройства и может быть больше.
      </p>
    </div>
  )
}

function Ending({
  game: g,
  open,
  busy,
  training,
}: Pick<Props, 'open' | 'busy' | 'training'> & { game: Game }) {
  const miss = g.events.filter((e) => e.uid >= 5 && e.uid < 10 && !e.scored).length
  return (
    <div className="outcome">
      <Seal />
      <div className="scoreEnd">
        {g.score}
        <span> / 25</span>
      </div>
      <p className={g.score >= levels[g.policy].target ? 'levelResult won' : 'levelResult'}>
        {levels[g.policy].name} ·{' '}
        {g.score >= levels[g.policy].target ? 'Цель достигнута' : 'Цель не достигнута'} ·{' '}
        {levels[g.policy].target} очков
      </p>
      <p>
        {g.ending === 'lives'
          ? `Жизни закончились. До обнуления вы собрали ${sum(g.stacks)} из 25 карт.`
          : g.ending === 'complete'
            ? 'Вы собрали все пять фейерверков!'
            : 'Колода закончилась. Оба игрока сделали последний ход.'}
      </p>
      <dl className="stats">
        <div>
          <dt>Ходов</dt>
          <dd>{g.revision}</dd>
        </div>
        <div>
          <dt>Промахов</dt>
          <dd>{miss}</dd>
        </div>
        <div>
          <dt>Подсказок дано</dt>
          <dd>{g.events.filter((e) => e.uid >= 10).length}</dd>
        </div>
      </dl>
      {training.enabled && <Summary training={training} game={g} />}
      <PartnerTotals game={g} />
      <div className="endBtns">
        <button className="btn primary" disabled={busy} onClick={() => open('strategy')}>
          Ещё партия
          <ArrowRight size={16} />
        </button>
        <button className="btn" onClick={() => open('log')}>
          Разбор
        </button>
      </div>
    </div>
  )
}

export function Panels({
  partner,
  training,
  panel,
  game: g,
  close,
  open,
  index,
  policy,
  start,
  busy,
  chooseAdvice,
}: Props) {
  const [picked, setPicked] = useState<Policy>(policy)
  const [withCoach, setWithCoach] = useState(training.enabled)
  if (panel === 'partner' && g)
    return (
      <Modal title="Напарник с LLM" subtitle="Выбор действия" close={close}>
        <PartnerDetails partner={partner} game={g} />
      </Modal>
    )

  if (panel === 'about')
    return (
      <Modal title="Об Астре" subtitle="AI Engineering · A1" close={close}>
        <div className="rulebook">
          <p>
            Астра играет вместе с человеком в среде Hanabi из OpenSpiel. Она запоминает подсказки,
            считает возможные сочетания карт и сравнивает риск разных ходов.
          </p>
          <h3>Что делает языковая модель</h3>
          <p>
            На каждом ходу напарника LLM выбирает одно из предложенных действий. В настольной сборке
            Qwen работает на устройстве. После партии запрос и ответ можно посмотреть в разборе.
          </p>
          <h3>Как тренер помогает в игре</h3>
          <p>
            Для совета тренер отдельно обращается к модели, используя только доступные вам сведения.
            После хода он видит открытый результат и объясняет, что изменилось. Русская речь собирается
            из встроенных реплик. Нажмите на имя диктора, чтобы сменить голос. Для своего набора
            выберите «Из файла…» и откройте файл .astra из студии озвучки. Микрофон не нужен.
          </p>
          <h3>Что остаётся на устройстве</h3>
          <p>
            Игра сохраняет раздачу и ходы локально. В меню можно продолжить последнюю партию. После
            завершения доступен экспорт и разбор решений напарника.
          </p>
          <p className="muted small">
            Astra 1.3 · OpenSpiel 2.0.2 · Hanabi Learning Environment · React. Голоса Миры и Льва
            синтезированы с помощью TeraTTSv2 от TeraSpace. Ксению и Айдара озвучивает Silero TTS 5.6.
          </p>
          <Notices />
        </div>
      </Modal>
    )
  if (panel === 'demo') return <Replay close={close} />
  if (panel === 'analysis' && g?.over) return <Replay id={g.id} close={() => open('log')} />
  if (panel === 'study')
    return (
      <Modal title="Результаты LLM" subtitle="OpenSpiel · результаты" wide close={close}>
        <Results />
      </Modal>
    )
  if (panel === 'rules')
    return (
      <Modal title="Как играть" subtitle="Hanabi · два игрока" close={close}>
        <Rulebook />
      </Modal>
    )
  if (panel === 'strategy' || panel === 'replace')
    return (
      <Modal title="Новая партия" subtitle="Выберите сложность" close={close}>
        <div className="strategies" role="group" aria-label="Сложность партии">
          {(Object.keys(levels) as Policy[]).map((key, i) => (
            <button
              type="button"
              aria-pressed={picked === key}
              key={key}
              onClick={() => setPicked(key)}
            >
              <div>
                <h3>
                  <i className="difficultyBars" aria-hidden="true">
                    {[0, 1, 2].map((n) => (
                      <i key={n} className={n <= i ? 'lit' : ''} />
                    ))}
                  </i>
                  {levels[key].name}
                  <small>От {levels[key].target} очков</small>
                </h3>
                <span>{levels[key].description}</span>
              </div>
              {picked === key && <Check size={19} />}
            </button>
          ))}
        </div>
        <PartnerControl partner={partner} disabled={busy} />
        <label className="coachChoice">
          <input type="checkbox" checked={withCoach} onChange={(e) => setWithCoach(e.target.checked)} />
          <span>
            Обучение с ИИ <small>Советы на каждом ходу</small>
          </span>
        </label>
        {panel === 'replace' && (
          <p className="muted small">После старта новая партия заменит текущее сохранение в меню.</p>
        )}
        <button
          className="btn primary full"
          disabled={busy || !partner.canStart}
          onClick={() => start(picked, withCoach)}
        >
          {partner.loading
            ? 'Загрузка модели…'
            : panel === 'replace'
              ? 'Начать заново'
              : 'Начать партию'}
          <ArrowRight size={16} />
        </button>
      </Modal>
    )
  if (!g) return null
  if (panel === 'end')
    return (
      <Modal title={g.score === 25 ? 'Идеальная партия' : 'Партия завершена'} close={close}>
        <Ending training={training} game={g} open={open} busy={busy} />
      </Modal>
    )
  if (panel === 'discard')
    return (
      <Modal title="Сброс" subtitle={`Всего карт · ${sum(g.discarded)}`} close={close}>
        <Pile game={g} />
      </Modal>
    )
  if (panel === 'inspect')
    return (
      <Modal
        title={`Карта № ${index + 1}`}
        subtitle={`Вариантов · ${alternatives(g.hand[index].possible).count}`}
        close={close}
      >
        <Inspection game={g} index={index} />
      </Modal>
    )
  if (panel === 'log')
    return (
      <Modal
        title={g.over ? 'Разбор партии' : 'История ходов'}
        subtitle={`Ходов · ${g.revision}`}
        close={close}
      >
        {g.over && (
          <div className="export">
            <button className="textBtn" onClick={() => open('analysis')}>
              Решения ИИ
              <ChevronRight size={14} />
            </button>
            <ExportButton id={g.id} />
            <span>{g.score} / 25</span>
          </div>
        )}
        {!g.events.length && <p>Здесь появятся ваши ходы и ответы ИИ.</p>}
        <ol className="entries all">
          {[...g.events].reverse().map((e) => (
            <EventRow key={e.turn} item={e} expanded={g.over} />
          ))}
        </ol>
      </Modal>
    )
  if (panel === 'coach' && !g.advice)
    return (
      <Modal title="Совет по ходу" subtitle="Только доступные вам данные" close={close}>
        <p role="status">Тренер выбирает ход с вашей стороны стола…</p>
      </Modal>
    )
  if (panel === 'coach' && g.advice) {
    const advice = g.advice
    return (
      <Modal title="Совет по ходу" subtitle="Только доступные вам данные" close={close}>
        <div className="suggestion">
          <Sparkles size={20} />
          {actionName(advice.uid)}
        </div>
        <p>{reasons[advice.reason]}</p>
        <p className="small muted">Совет LLM · {advice.llm.ms} мс</p>
        {advice.confidence != null && (
          <p>
            {advice.uid >= 5 ? 'Шанс успеха' : 'Вероятность, что карта не пригодится'} —{' '}
            {percent(advice.confidence)}.
          </p>
        )}
        <button className="btn primary full" onClick={chooseAdvice}>
          Показать карту
          <ChevronRight size={16} />
        </button>
        <ModelEvidence trace={advice.llm} prompt={advice.prompt} live />
      </Modal>
    )
  }
  return null
}

function ExportButton({ id }: { id: string }) {
  const [failed, setFailed] = useState(false)
  async function download() {
    try {
      const data = await request<object>('games/' + id + '/export')
      const url = URL.createObjectURL(
        new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }),
      )
      const link = document.createElement('a')
      link.href = url
      link.download = 'astra-game.json'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 20000)
    } catch {
      setFailed(true)
    }
  }
  return (
    <button className="textBtn" onClick={download}>
      <Download size={15} />
      {failed ? 'Повторить загрузку' : 'Скачать разбор JSON'}
    </button>
  )
}

function Notices() {
  const [notes, setNotes] = useState('')
  async function show() {
    try {
      const embedded = document.getElementById('licenses')?.textContent
      if (embedded) {
        setNotes(embedded)
        return
      }
      const file = await fetch('./notices.txt')
      if (!file.ok) throw Error()
      setNotes(await file.text())
    } catch {
      setNotes('Лицензии находятся в папке licenses проекта.')
    }
  }
  return notes ? (
    <pre className="notices" tabIndex={0}>
      {notes}
    </pre>
  ) : (
    <button className="textBtn" onClick={show}>
      Лицензии компонентов
      <ChevronRight size={14} />
    </button>
  )
}
