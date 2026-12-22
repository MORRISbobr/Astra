import { Filigree, Seal, Suit } from './Art'
import { alternatives, cardName, colorOf, rankOf, suits } from './model'

export function Card({
  side,
  index,
  mask,
  actual,
  selected,
  marked,
  dimmed,
  disabled,
  pick,
}: {
  side: 'own' | 'other' | 'review'
  index: number
  mask: number
  actual?: number
  selected: boolean
  marked: boolean
  dimmed: boolean
  disabled: boolean
  pick: () => void
}) {
  const { colors, ranks } = alternatives(mask)
  const color = actual != null ? colorOf(actual) : colors.length === 1 ? colors[0] : null
  const rank = actual != null ? rankOf(actual) : ranks.length === 1 ? ranks[0] : null
  const knownColor = colors.length === 1
  const knownRank = ranks.length === 1
  const own = side === 'own'
  const unknown = actual == null && color == null && rank == null
  const label =
    actual != null
      ? cardName(actual)
      : unknown
        ? 'карта скрыта'
        : `${color != null ? suits[color] : 'Цвет неизвестен'}, ${rank ?? 'число неизвестно'}`
  return (
    <button
      type="button"
      className={`cardWrap ${selected ? 'selected' : ''} ${marked ? 'marked' : ''} ${dimmed ? 'dimmed' : ''}`}
      aria-label={`${own ? 'Ваша карта' : 'Карта напарника'} № ${index + 1}, ${label}`}
      aria-pressed={selected}
      disabled={disabled}
      onClick={pick}
    >
      <div
        className={`card ${color != null ? 'tone-' + color : 'neutral'} ${unknown ? 'hiddenCard' : 'face'}`}
      >
        <Filigree />
        {unknown ? (
          <Seal className="backSeal" />
        ) : (
          <>
            <span className="corner top">{rank ?? '?'}</span>
            {color != null ? (
              <Suit color={color} className="centerSuit" />
            ) : (
              <span className="centerRank">{rank}</span>
            )}
            <span className="corner bottom">{rank ?? '?'}</span>
          </>
        )}
        {marked && <i className="mark" />}
      </div>
      {side === 'review' ? null : own ? (
        <span className="underCard">{index + 1}</span>
      ) : (
        <span className="underCard insights" title="Что уже знает напарник">
          {knownColor && <i className={`tone-${color}`} />}
          {knownRank && <strong>{rank}</strong>}
          {!knownColor && !knownRank && <span>·</span>}
        </span>
      )}
    </button>
  )
}

export function Stack({ color, height }: { color: number; height: number }) {
  return (
    <div
      className={`stack tone-${color} ${height === 5 ? 'complete' : ''}`}
      aria-label={`${suits[color]} фейерверк ${height} из 5`}
      title={`${suits[color]} · ${height === 5 ? 'готов' : 'далее ' + (height + 1)}`}
    >
      <div className="stackMark">
        <Suit color={color} />
        <strong>{height}</strong>
      </div>
      <span className="trail">
        {[1, 2, 3, 4, 5].map((i) => (
          <i key={i} className={i <= height ? 'filled' : ''} />
        ))}
      </span>
    </div>
  )
}
