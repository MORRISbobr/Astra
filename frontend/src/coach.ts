import phrases from './phrases.json' with { type: 'json' }
import { alternatives, cardName, colorOf, eventName, hintName, percent, rankOf } from './model.ts'
import type { Game, EventItem, Selection } from './model.ts'
export type Clip = keyof typeof phrases
export const line = (key: Clip) => phrases[key]

export function feedback(g: Game): Clip {
  const prev = g.events.filter((e) => e.actor === 0).at(-1)
  if (!prev) return g.policy === 'planner' ? 'welcome' : 'welcomeBot'
  const reply = g.events.at(-1)!
  if (prev.uid >= 10) {
    if (prev.eliminated === 0) return 'hintRepeated'
    if (reply.actor === 1 && reply.scored && prev.touched.includes(reply.uid - 5))
      return prev.turn % 4 === 1 ? 'hintPlay' : 'hintPlayAgain'
    if (prev.touched.length > 1) return 'hintMany'
    return prev.eliminated ? (prev.turn % 4 === 1 ? 'hintUseful' : 'hintNoPlay') : 'hintOne'
  }
  if (prev.uid >= 5) {
    if (prev.scored)
      return rankOf(prev.shown!) === 5
        ? 'hit5'
        : !g.over && g.clues === 0
          ? 'hitNoClues'
          : prev.turn % 4 === 1
            ? 'hit'
            : 'hit2'
    if (!g.over && g.lives === 1) return 'missLast'
    return prev.wasSpent
      ? 'missOld'
      : prev.wasCritical
        ? 'criticalMiss'
        : prev.wasCritical === false
          ? 'missEarly'
          : 'miss'
  }
  if (prev.wasCritical) return rankOf(prev.shown!) === 5 ? 'dropFive' : 'dropCritical'
  if (prev.wasSpent) return prev.turn % 4 === 1 ? 'dropGood' : 'dropUnused'
  if (prev.wasPlayable) return 'dropPlay'
  return prev.turn % 4 === 1 ? 'drop' : 'drop2'
}

function reason(g: Game): Clip {
  const a = g.advice!
  const slot = g.hand[a.uid % 5]
  if (!g.revision && a.uid >= 10) {
    if (a.uid === 15) return 'firstOnes'
    if (a.uid < 15) return 'firstColor'
    return 'firstOther'
  }
  if (a.reason === 'certain') {
    const c = alternatives(slot.possible)
    if (c.ranks.length === 1) {
      if (c.ranks[0] === 5 && g.clues < 8) return 'certainFive'
      if (c.ranks[0] === 1) return 'certainOne'
      if (c.colors.length > 1) return 'certainMixed'
    }
    if (c.count === 1 && c.ranks[0] < 5 && g.other.includes(5 * c.colors[0] + c.ranks[0]))
      return 'certainChain'
    return c.count === 1 ? 'certainKnown' : 'certain'
  }
  if (a.reason === 'spent' && alternatives(slot.possible).count === 1) {
    const c = alternatives(slot.possible)
    return g.stacks[c.colors[0]] >= c.ranks[0] ? 'safeDuplicate' : 'spentKnown'
  }
  if (a.reason === 'point' && g.other.filter((card) => matchesHint(card, a.uid)).length > 1)
    return 'pointMany'
  if (
    a.reason === 'unlock' &&
    a.uid < 15 &&
    g.other.some(
      (card, i) =>
        matchesHint(card, a.uid) &&
        alternatives(g.otherMasks[i]).ranks.length === 1 &&
        g.stacks[colorOf(card)] + 1 === rankOf(card),
    )
  )
    return 'unlockKnown'
  if (a.reason === 'preserve') {
    if (g.clues === 0) return 'lowEmpty'
    // Avoid claiming this is the safest discard when the model preferred another slot.
    if (g.hand.some((s) => s.spent === 1 || s.critical < slot.critical)) return 'drop2'
    return 'low_risk'
  }
  if (a.reason === 'low_risk' && g.clues === 0) return 'lowEmpty'
  if (a.reason === 'risk' && g.turnsLeft === 2 && slot.play <= 0.5) return 'riskLow'
  if (a.reason === 'risk' && g.lives === 2) return 'riskLastTwo'
  if (a.reason === 'unlock' && g.clues === 1) return 'lastToken'
  if (g.revision % 4 === 2) {
    if (a.reason === 'point') return 'pointAgain'
    if (a.reason === 'unlock') return 'unlockAgain'
    if (a.reason === 'spent') return 'spentAgain'
  }
  if (a.reason === 'risk' && g.events.at(-1)?.touched.includes(a.uid - 5)) return 'riskClue'
  return a.reason in phrases ? (a.reason as Clip) : 'pass'
}
export function matchesHint(card: number, uid: number) {
  return uid >= 15 ? rankOf(card) === uid - 14 : colorOf(card) === uid - 10
}
export function targetFor(g: Game): NonNullable<Selection> {
  const uid = g.advice!.uid
  if (uid < 10) return { side: 'own', index: uid % 5 }
  return { side: 'other', index: g.other.findIndex((c) => matchesHint(c, uid)) }
}
function nameForPlay(card: number) {
  const tone = ['красную', 'жёлтую', 'зелёную', 'белую', 'синюю'][colorOf(card)]
  const number = ['единицу', 'двойку', 'тройку', 'четвёрку', 'пятёрку'][rankOf(card) - 1]
  return tone + ' ' + number
}
export function lesson(g: Game) {
  const after = feedback(g)
  if (g.over) {
    const finish: Clip =
      g.ending === 'complete' ? 'finishWin' : g.ending === 'lives' ? 'finishLoss' : 'finishDeck'
    return { after, clips: [after, finish], title: line(finish), step: '', why: '', detail: '' }
  }
  const uid = g.advice!.uid
  const why = reason(g)
  const repeated = g.events.filter((e) => e.actor === 0 && e.uid === uid).length % 2 === 1
  const move = ((repeated ? 'again' : 'move') + uid) as Clip
  const target = targetFor(g)
  const step =
    uid >= 10
      ? `Нажмите на карту № ${target.index + 1} сверху, затем «${hintName(uid)}».`
      : `Выберите карту № ${target.index + 1} снизу и нажмите «${uid >= 5 ? 'Сыграть' : 'Сбросить'}».`
  let detail = ''
  if (uid >= 10) {
    const hits = g.other.map((card, i) => (matchesHint(card, uid) ? i + 1 : null)).filter(Boolean)
    const playable = g.other.filter(
      (c) => matchesHint(c, uid) && g.stacks[colorOf(c)] + 1 === rankOf(c),
    )
    detail = `Отметим № ${hits.join(', ')} за один жетон`
    if (playable.length) {
      const ids = [...new Set(playable)].map(nameForPlay)
      detail +=
        ids.length > 2
          ? '. Подходят карты нескольких цветов.'
          : '. Можно сыграть ' + ids.join(' или ') + '.'
    }
  } else {
    const slot = g.hand[uid % 5]
    const options = alternatives(slot.possible)
    if (uid >= 5) {
      detail =
        `Шанс успеха ${percent(slot.play)}. ` +
        (options.count === 1
          ? `По открытым данным это ${cardName(5 * options.colors[0] + options.ranks[0] - 1).toLowerCase()}.`
          : `Возможных карт — ${options.count}.`)
    } else {
      detail = `Риск потерять последнюю нужную копию — ${percent(slot.critical)}.`
    }
  }
  const explanation =
    why === 'drop2' ? 'После сброса вернётся жетон. Его можно потратить на подсказку.' : line(why)
  return { after, clips: [after, move, why], title: line(move), why: explanation, step, detail }
}
export function choice(g: Game, s: Selection) {
  if (!s || !g.advice) return null
  const uid = g.advice.uid
  if (s.side === 'other') {
    if (uid >= 10 && matchesHint(g.other[s.index], uid)) return null
    if (!g.clues) return 'Подсказок нет. Выберите свою карту.'
    const known = alternatives(g.otherMasks[s.index])
    if (known.count === 1) return line('repeatedHint')
    return 'Для подсказки выберите цвет или число. Проверьте, что уже знает напарник.'
  }
  if (uid < 10 && uid % 5 === s.index) return null
  const card = g.hand[s.index]
  if (!g.revision && card.play < 1) return line('firstRisk')
  if (card.play === 1) return line('safeChoice')
  if (!card.play)
    return g.clues === 0
      ? 'Эту карту нельзя сыграть без промаха. Проверьте риск сброса.'
      : line('dangerous')
  return g.lives === 1
    ? line('lastLife')
    : `Шанс сыграть эту карту — ${percent(card.play)}. Есть риск потерять жизнь.`
}
export function recap(events: EventItem[]) {
  const own = events.filter((e) => !e.actor)
  const bad = own.filter((e) => e.uid >= 5 && e.uid < 10 && !e.scored)
  const critical = own.filter((e) => e.uid < 5 && e.wasCritical)
  const repeated = own.filter((e) => e.uid >= 10 && e.eliminated === 0)
  const focus = bad[0] ?? critical[0] ?? repeated[0]
  return {
    moves: own.length,
    hits: own.filter((e) => e.scored).length,
    misses: bad.length,
    loss: critical.length,
    repeat: repeated.length,
    focus: focus ? `Ход ${focus.turn} · ${eventName(focus)}` : null,
    tip: bad.length
      ? 'Сверяйте номер с высотой стопки. Чем меньше жизней, тем важнее дождаться точной подсказки.'
      : critical.length
        ? 'Смотрите в сброс перед ходом. У пятёрок всего одна копия, у двоек, троек и четвёрок по две.'
        : repeated.length
          ? 'Проверяйте значки под картами напарника. Повтор известного цвета или числа тоже тратит жетон.'
          : 'Попробуйте следующую партию без тренера. Сначала ищите надёжный розыгрыш, затем полезную подсказку.',
  }
}
