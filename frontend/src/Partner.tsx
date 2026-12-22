import { useEffect, useRef, useState } from 'react'
import { BrainCircuit, FileUp, LoaderCircle } from 'lucide-react'
import { actionName, request } from './model'
import type { Game, Inference, ModelTrace } from './model'
import './partner.css'

type Config = {
  available: boolean
  mode: 'builtin' | 'file' | 'local' | 'remote' | 'server'
  model?: string
  loaded?: boolean
  error?: string
}

export function usePartner() {
  const [config, setConfig] = useState<Config>()
  const [consent, setConsent] = useState(false)
  const [loading, setLoading] = useState(false)
  const [warning, setWarning] = useState('')
  useEffect(() => {
    let live = true
    request<Config>('llm')
      .then((current) => {
        if (live) setConfig(current)
      })
      .catch(() => {
        if (live) setWarning('Не удалось проверить модель. Перезапустите игру.')
      })
    return () => {
      live = false
    }
  }, [])

  const canStart = !!config?.available && (config.mode !== 'remote' || consent)
  async function prepare(file?: File) {
    if (!config || loading) return false
    if (config.mode === 'local' || config.mode === 'remote') return canStart
    if (config.loaded) return true
    if (!file && !canStart) return false
    setLoading(true)
    setWarning('')
    try {
      const current = await request<Config>('llm/load', file ? { file } : {})
      setConfig(current)
      if (!current.loaded) {
        setWarning(
          current.error === 'weights'
            ? 'Файл не подошёл. Нужен оригинальный qwen.gguf из комплекта Астры.'
            : 'Не удалось запустить модель. Проверьте свободную память и повторите загрузку.',
        )
      }
      return !!current.loaded
    } catch {
      setWarning('Не удалось открыть модель. Повторите загрузку.')
      return false
    } finally {
      setLoading(false)
    }
  }
  function invalidate() {
    if (config?.mode === 'file' || config?.mode === 'builtin')
      setConfig({ ...config, loaded: false, available: config.mode === 'builtin' })
  }
  return { config, canStart, prepare, loading, warning, invalidate, consent, setConsent }
}
export type Partner = ReturnType<typeof usePartner>

export function PartnerControl({
  partner,
  disabled = false,
}: {
  partner: Partner
  disabled?: boolean
}) {
  const { config, loading, prepare, warning } = partner
  const picker = useRef<HTMLInputElement>(null)
  return (
    <div className="partnerConfig">
      {!config ? (
        <p className="small muted">{warning || 'Проверяем модель…'}</p>
      ) : config.mode === 'server' ? (
        <p role="alert">
          Для игры нужна LLM. Настройте её по инструкции в docs/llm.md и перезапустите сервер.
        </p>
      ) : config.mode === 'file' && !config.loaded ? (
        <>
          <input
            hidden
            ref={picker}
            type="file"
            accept=".gguf"
            onChange={(event) => {
              const file = event.target.files?.[0]
              event.target.value = ''
              if (file) void prepare(file)
            }}
          />
          <button
            className="textBtn"
            disabled={disabled || loading}
            onClick={() => picker.current?.click()}
          >
            <FileUp size={16} /> {loading ? 'Загрузка модели…' : 'Выбрать qwen.gguf'}
          </button>
          <p>
            Откройте файл модели из комплекта Астры. Он останется на вашем устройстве до закрытия
            страницы.
          </p>
        </>
      ) : (
        <>
          <div className="modelName">
            {loading ? <LoaderCircle className="llmSpinner" size={17} /> : <BrainCircuit size={17} />}
            <span>
              {config.mode === 'builtin' || config.mode === 'file' ? 'Qwen 2.5' : config.model}
            </span>
            <small>
              {loading
                ? 'Загрузка модели…'
                : config.mode === 'remote'
                  ? 'Внешняя LLM'
                  : config.mode === 'local'
                    ? 'Локальный сервер'
                    : 'Локальная LLM'}
            </small>
          </div>
          {config.mode === 'remote' && !partner.consent && (
            <label className="coachChoice">
              <input
                type="checkbox"
                checked={partner.consent}
                disabled={disabled}
                onChange={(e) => partner.setConsent(e.target.checked)}
              />
              <span>
                Разрешаю запросы к внешней модели
                <small>
                  Сервис получит условия хода и варианты действий. За каждый ход и совет может взиматься
                  плата.
                </small>
              </span>
            </label>
          )}
        </>
      )}
      {config && warning && (
        <p role="alert" className="partnerWarning">
          {warning}
        </p>
      )}
    </div>
  )
}

export function stateText(info?: Inference) {
  if (info?.state === 'chosen') return 'Выбор LLM · ' + (info.ms || 0).toLocaleString('ru-RU') + ' мс'
  return 'Языковая модель выбирает каждый ход напарника'
}

export function PartnerBadge({
  partner,
  info,
  busy,
  open,
}: {
  partner: Partner
  info?: Inference
  busy: boolean
  open: () => void
}) {
  return (
    <button
      className="partnerBadge on"
      aria-label="Как работает LLM"
      title={stateText(info)}
      disabled={busy}
      onClick={open}
    >
      {busy || partner.loading ? (
        <LoaderCircle size={13} className="llmSpinner" />
      ) : (
        <BrainCircuit size={14} />
      )}
      LLM
    </button>
  )
}

export function PartnerDetails({ partner, game }: { partner: Partner; game: Game }) {
  return (
    <div className="rulebook">
      <PartnerControl partner={partner} />
      <h3>Как выбирается ход</h3>
      <p>
        Игра оценивает риск и предлагает два или три допустимых действия. На каждом ходу напарника
        языковая модель выбирает один вариант. Движок проверяет ход. Если ответа нет, позиция остаётся
        прежней.
      </p>
      <p>
        Напарник не видит своих карт. Для совета тренер отдельно обращается к модели с вашей стороны
        стола. Игра объясняет выбранный ход и озвучивает его записанными фразами.
      </p>
      {game.inference && (
        <>
          <h3>Последний ход напарника</h3>
          <p>{stateText(game.inference)}</p>
        </>
      )}
      {game.advice?.llm && (
        <>
          <h3>Совет для вас</h3>
          <p>{actionName(game.advice.uid)}</p>
          <ModelEvidence trace={game.advice.llm} prompt={game.advice.prompt} live />
        </>
      )}
      <p className="muted small">
        После партии откройте «Разбор» → «Решения ИИ». Там появятся варианты, запрос и выбор модели.
      </p>
    </div>
  )
}

export function PartnerTotals({ game }: { game: Game }) {
  const choices = game.events.filter((e) => e.llm?.state === 'chosen').length
  if (!choices) return null
  return <p className="modelTotals">Решений языковой модели за напарника — {choices}.</p>
}

export function ModelEvidence({
  trace,
  prompt,
  live = false,
}: {
  live?: boolean
  trace: ModelTrace
  prompt?: { system: string; user: string }
}) {
  return (
    <details className="modelEvidence" open>
      <summary>
        {live ? 'Запрос тренера' : 'Выбор LLM'} · {trace.ms} мс · ответ {trace.label}
      </summary>
      <p>
        {trace.model} · токенов на входе {trace.input}, на выходе {trace.output}
      </p>
      <ol>
        {trace.candidates.map((uid, i) => {
          const label = 'ABC'[i]
          return (
            <li key={uid} className={label === trace.label ? 'chosen' : ''}>
              {label} · {actionName(uid)} {label === trace.label ? ' · выбор LLM' : ''}
            </li>
          )
        })}
      </ol>
      {prompt && (
        <>
          <h4>Инструкция модели</h4>
          <pre>{prompt.system}</pre>
          <h4>Данные хода</h4>
          <pre>{prompt.user}</pre>
        </>
      )}
      <p>
        {live
          ? 'Это отдельный запрос с вашей стороны стола. Совет не меняет позицию.'
          : 'Запрос восстановлен из позиции перед ходом. Ответ модели сохранён в журнале. Пояснение к ходу даёт игра.'}
      </p>
    </details>
  )
}
