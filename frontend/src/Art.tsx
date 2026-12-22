import { useEffect, useRef } from 'react'

type Point = [number, number]
const paths: Point[][] = [
  [
    [6, 35],
    [9, 27],
    [15, 26],
    [18, 30],
    [13, 33],
    [6, 35],
  ],
  [
    [9, 27],
    [12, 21],
    [15, 26],
    [16, 18],
    [19, 20],
  ],
  [
    [20, 78],
    [23, 68],
    [29, 71],
    [31, 81],
    [25, 85],
    [20, 78],
    [18, 84],
  ],
  [
    [79, 15],
    [84, 10],
    [89, 16],
    [86, 19],
    [79, 15],
    [76, 22],
  ],
  [
    [89, 16],
    [92, 23],
    [94, 21],
  ],
  [
    [74, 75],
    [80, 69],
    [85, 74],
    [83, 82],
    [78, 80],
    [74, 75],
  ],
  [
    [85, 74],
    [89, 64],
    [94, 66],
  ],
  [
    [3, 61],
    [7, 53],
    [13, 57],
    [11, 64],
    [6, 65],
  ],
  [
    [28, 18],
    [32, 12],
    [36, 16],
    [35, 21],
  ],
  [
    [60, 91],
    [65, 85],
    [71, 90],
    [68, 96],
  ],
  [
    [57, 19],
    [61, 12],
    [65, 16],
    [67, 10],
  ],
  [
    [32, 60],
    [37, 52],
    [43, 55],
    [47, 50],
    [49, 59],
    [43, 55],
    [41, 63],
  ],
]
function seeded(seed: number) {
  let s = seed >>> 0
  return () => {
    s = (Math.imul(1664525, s) + 1013904223) >>> 0
    return s / 4294967296
  }
}

export function Firmament() {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current!
    const ctx = canvas.getContext('2d')!
    const paint = () => {
      const w = window.innerWidth,
        h = window.innerHeight,
        ratio = Math.min(2, window.devicePixelRatio || 1)
      canvas.width = w * ratio
      canvas.height = h * ratio
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
      const rnd = seeded(5721)
      const dot = (x: number, y: number, r: number, a: number, warm = false) => {
        const c = warm ? '255,215,166' : '219,229,255'
        if (r > 0.72) {
          const glow = ctx.createRadialGradient(x, y, 0, x, y, 6 * r)
          glow.addColorStop(0, `rgba(${c},${a * 0.34})`)
          glow.addColorStop(0.32, `rgba(${c},${a * 0.1})`)
          glow.addColorStop(1, `rgba(${c},0)`)
          ctx.fillStyle = glow
          ctx.fillRect(x - 6 * r, y - 6 * r, 12 * r, 12 * r)
        }
        ctx.fillStyle = `rgba(${c},${a})`
        ctx.beginPath()
        ctx.arc(x, y, r, 0, Math.PI * 2)
        ctx.fill()
        if (r > 1.3) {
          ctx.fillStyle = `rgba(${c},${a * 0.32})`
          ctx.fillRect(x - 4 * r, y - 0.25, 8 * r, 0.5)
          ctx.fillRect(x - 0.25, y - 4 * r, 0.5, 8 * r)
        }
      }
      for (let i = 0; i < Math.max(180, (w * h) / 2200); i++) {
        const x = rnd() * w,
          y = rnd() * h
        const quiet = Math.abs(x / w - 0.5) < 0.24 && Math.abs(y / h - 0.5) < 0.33
        dot(x, y, 0.23 + 1.23 * rnd() ** 4, (0.11 + 0.8 * rnd()) * (quiet ? 0.46 : 1), rnd() > 0.78)
      }
      const scale = Math.min((w / h) * 0.68, 1)
      for (const path of paths) {
        const points = path.map(
          ([x, y]) => [(x * w) / 100, ((y * scale + path[0][1] * (1 - scale)) * h) / 100] as Point,
        )
        ctx.beginPath()
        for (const [x, y] of points) ctx.lineTo(x, y)
        ctx.lineWidth = 0.72
        ctx.strokeStyle = 'rgba(186,193,216,.155)'
        ctx.stroke()
        for (const [x, y] of points) dot(x, y, 0.64 + rnd() * 0.68, 0.43 + rnd() * 0.36)
      }
    }
    paint()
    window.addEventListener('resize', paint)
    return () => window.removeEventListener('resize', paint)
  }, [])
  return (
    <div className="cosmos" aria-hidden="true">
      <canvas ref={ref} />
      <div className="twinkle" />
      <div className="grain" />
      <div className="edges">
        <i />
        <i />
        <i />
        <i />
      </div>
    </div>
  )
}

export function Seal({ className = '' }: { className?: string }) {
  return (
    <svg
      className={'seal ' + className}
      viewBox="0 0 120 120"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.25"
      strokeLinejoin="round"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <circle cx="60" cy="60" r="36" opacity=".66" />
      <path
        d="M22 51a39 39 0 0 1 29-29m18 0a39 39 0 0 1 29 29M22 69a39 39 0 0 0 29 29m18 0a39 39 0 0 0 29-29"
        opacity=".65"
      />
      <g className="orbit">
        <ellipse cx="60" cy="60" rx="55" ry="15" transform="rotate(-32 60 60)" opacity=".8" />
        <circle cx="18" cy="94" r="2.8" fill="#100f0e" />
        <circle cx="101" cy="26.4" r="2.3" fill="currentColor" />
      </g>
      <path d="M60 7 67.5 52.5 104 60 67.5 67.5 60 113 52.5 67.5 16 60 52.5 52.5Z" fill="#140f0c" />
      <path
        d="m60 25 3.9 31.1L88 60l-24.1 3.9L60 95l-3.9-31.1L32 60l24.1-3.9Z"
        stroke="none"
        fill="currentColor"
      />
      <path d="m40 40 14 10m12 20 14 10m-40 0 13-11m14-18 13-11" />
      <circle cx="60" cy="60" r="4" fill="#ffd28c" />
      <circle cx="31" cy="30" r="1" fill="currentColor" />
      <circle cx="89" cy="90" r="1" fill="currentColor" />
    </svg>
  )
}

export function Suit({ color, className = '' }: { color: number; className?: string }) {
  return (
    <svg
      viewBox="0 0 48 48"
      className={`suit tone-${color} ${className}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinejoin="round"
      strokeLinecap="round"
      aria-hidden="true"
    >
      {color === 0 && (
        <>
          <path
            d="M24 43C7 43 4 25 15 15q0 7 4 8C16 12 27 9 23 3q11 6 9 18 4-2 4-7C44 28 39 43 24 43Z"
            fill="currentColor"
            fillOpacity=".08"
          />
          <path d="M24 43c-8-4-7-10-2-15 3-3 4-5 4-9 5 8 10 17-2 24Z" />
          <path d="m24 37 2-5" />
        </>
      )}
      {color === 1 && (
        <>
          <circle cx="24" cy="24" r="10" />
          <circle cx="24" cy="24" r="6" fill="currentColor" opacity=".32" />
          {Array.from({ length: 12 }, (_, i) => (
            <path key={i} transform={`rotate(${i * 30} 24 24)`} d={i % 2 ? 'M24 10V6' : 'M24 10V3'} />
          ))}
        </>
      )}
      {color === 2 && (
        <>
          <path
            d="M24 42C4 40 4 24 4 19c13 3 19 10 20 23m0 0c20-2 20-18 20-23-13 3-19 10-20 23Z"
            fill="currentColor"
            fillOpacity=".08"
          />
          <path d="M15 23q-1-9 9-19 10 10 9 19M24 38V14M11 27l9 10m17-10-9 10" />
        </>
      )}
      {color === 3 && (
        <>
          <path
            d="M40 31A18.2 18.2 0 0 1 17 7a18.7 18.7 0 1 0 23 24Z"
            fill="currentColor"
            fillOpacity=".1"
          />
          <path
            d="M32 5l1.8 9.2L42 16l-8.2 1.8L32 27l-1.8-9.2L22 16l8.2-1.8Z"
            fill="currentColor"
            strokeWidth=".7"
          />
        </>
      )}
      {color === 4 && (
        <>
          <path d="M24 3 40 17 36 33 24 45 12 33 8 17Z" fill="currentColor" fillOpacity=".08" />
          <path d="m24 3 7 14-7 28-7-28ZM8 17h32M12 33l5-16m14 0 5 16" />
        </>
      )}
    </svg>
  )
}

export function Filigree() {
  return (
    <svg
      viewBox="0 0 100 140"
      preserveAspectRatio="none"
      className="filigree"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth=".8"
    >
      <path d="M14 5H86A9 9 0 0 0 95 14V126A9 9 0 0 0 86 135H14A9 9 0 0 0 5 126V14A9 9 0 0 0 14 5Z" />
      <path d="M5 32V16L16 5H32M68 5H84L95 16V32M95 108V124L84 135H68M32 135H16L5 124V108" />
      <path
        d="M50 9l2 3-2 3-2-3Zm0 116 2 3-2 3-2-3ZM9 70l2-3 2 3-2 3Zm78 0 2-3 2 3-2 3Z"
        fill="currentColor"
      />
      <circle cx="50" cy="70" r="29" opacity=".47" strokeDasharray="1.5 3" />
      <path d="M21 70q29-8 29-45 0 37 29 45-29 8-29 45 0-37-29-45Z" opacity=".3" />
    </svg>
  )
}
