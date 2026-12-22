import { portable, rpc } from './platform.ts'
export type Policy = 'planner' | 'rules' | 'manual'
export const levels: Record<Policy, { name: string; target: number; description: string }> = {
  planner: {
    name: 'Лёгкая',
    target: 12,
    description:
      'Модель получает варианты с учётом риска и пользы подсказок. Подходит для первой партии.',
  },
  manual: {
    name: 'Средняя',
    target: 16,
    description:
      'После подсказки напарник сохраняет обычный порог риска. Помогайте ему определить и цвет, и число.',
  },
  rules: {
    name: 'Сложная',
    target: 20,
    description:
      'Напарник играет карту только при полной уверенности. Для подсказок используется упрощённая оценка.',
  },
}
export type Hint = {
  uid: number
  reason: string
  confidence: number | null
  revision: number
  llm: ModelTrace
  prompt: { system: string; user: string; labels: string }
}
export type Inference = {
  state: 'chosen'
  model?: string
  ms?: number
}
export type ModelTrace = Inference & {
  label: string
  candidates: number[]
  input?: number
  output?: number
}
export type Slot = { mask: number; possible: number; play: number; spent: number; critical: number }
export type EventItem = {
  actor: 0 | 1
  uid: number
  turn: number
  touched: number[]
  shown: number | null
  eliminated?: number
  wasCritical?: boolean
  wasSpent?: boolean
  wasPlayable?: boolean
  score: number
  scored: boolean
  reason?: string
  confidence?: number | null
  llm?: ModelTrace
}
export type Game = {
  id: string
  policy: Policy
  revision: number
  score: number
  deck: number
  clues: number
  lives: number
  stacks: number[]
  discarded: number[]
  hand: Slot[]
  other: number[]
  otherMasks: number[]
  legal: number[]
  turnsLeft: number | null
  over: boolean
  events: EventItem[]
  advice?: Hint
  inference?: Inference
  temporary?: boolean
  seed?: string
  revealed?: number[]
  ending?: 'lives' | 'complete' | 'deck'
}
export type Study = {
  games: number
  model: string
  mean: number
  choices: number
  partner_turns: number
  partner_plays: number
  partner_misses: number
  error_per_play: number
  plays: number
  misplays: number
  input_tokens: number
  output_tokens: number
  median_ms: number
  labels: Record<string, number>
}
export type Selection = { side: 'own' | 'other'; index: number } | null
export type DialogName =
  | 'rules'
  | 'strategy'
  | 'log'
  | 'discard'
  | 'study'
  | 'coach'
  | 'end'
  | 'replace'
  | 'demo'
  | 'analysis'
  | 'about'
  | 'partner'
export const suits = ['Красный', 'Жёлтый', 'Зелёный', 'Белый', 'Синий']
export const numbers = [1, 2, 3, 4, 5]
export const colorOf = (card: number) => Math.floor(card / 5)
export const rankOf = (card: number) => (card % 5) + 1
export const cardName = (card: number) => `${suits[colorOf(card)]} ${rankOf(card)}`
export const two = (n: number) => n.toString().padStart(2, '0')
export const percent = (n: number) =>
  n > 0 && n < 0.01 ? '<1%' : n > 0.99 && n < 1 ? '>99%' : `${Math.round(n * 100)}%`
export const decimal = (n: number, places = 2) => n.toFixed(places).replace('.', ',')
export const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)
export function alternatives(mask: number) {
  const ranks = new Set<number>(),
    colors = new Set<number>()
  let count = 0
  for (let i = 0; i < 25; i++) {
    if ((mask & (1 << i)) !== 0) {
      count++
      ranks.add(rankOf(i))
      colors.add(colorOf(i))
    }
  }
  return { ranks: [...ranks].sort(), colors: [...colors], count }
}
export const hintName = (uid: number) => (uid >= 15 ? `Число ${uid - 14}` : suits[uid - 10])
export function eventName(e: EventItem) {
  if (e.uid >= 10) return `${hintName(e.uid)} → № ${e.touched.map((i) => i + 1).join(', ')}`
  const verb = e.uid < 5 ? 'Сброс' : e.scored ? 'Сыграно' : 'Промах'
  return `${verb} · ${cardName(e.shown!)}`
}
export function actionName(uid: number) {
  if (uid >= 10) return `Подсказать «${hintName(uid)}»`
  return `${uid >= 5 ? 'Сыграть' : 'Сбросить'} карту № ${(uid % 5) + 1}`
}
export const reasons: Record<string, string> = {
  certain: 'Все оставшиеся варианты этой карты подходят к фейерверкам.',
  point: 'Эта подсказка помогает найти карту, которую уже можно сыграть.',
  unlock: 'После этой подсказки напарник сможет уверенно сыграть карту.',
  save: 'Подсказка помогает сберечь последнюю копию нужной карты.',
  narrow: 'Подсказка сужает набор возможных карт в руке напарника.',
  spent: 'Ни один из возможных вариантов этой карты уже не нужен.',
  low_risk: 'Сброс вернёт подсказку. По оценке стратегии эта карта наименее ценна.',
  preserve: 'Сброс вернёт жетон для подсказки. Остаётся риск потерять нужную карту.',
  oldest: 'Если безопасного сброса не видно, базовая стратегия выбирает старейшую карту.',
  risk: 'Модель выбрала рискованный ход при запасе жизней. Успех не гарантирован.',
  last: 'Это последний ход. Есть запас жизней и шанс заработать ещё очко.',
  end: 'Это последний ход. Такой выбор сохранит текущий счёт.',
  pass: 'Подсказка передаёт ход и сохраняет жизни. За неё уходит один жетон.',
}
export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}
export async function request<T>(path: string, body?: object): Promise<T> {
  if (portable) {
    const reply = await rpc(path, body)
    if (reply.status) throw new ApiError(reply.status, reply.error || 'Запрос не выполнен')
    return reply.data as T
  }
  const response = await fetch(
    '/api/' + path,
    body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
      : { cache: 'no-store' },
  )
  const json = await response.json()
  if (!response.ok)
    throw new ApiError(
      response.status,
      typeof json.detail === 'string' ? json.detail : 'Не удалось выполнить ход',
    )
  return json as T
}
