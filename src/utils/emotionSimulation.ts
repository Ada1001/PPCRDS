export const EMOTION_CYCLE_MS = 60_000
export const EMOTION_SAMPLE_MS = 250
export const EMOTION_WINDOW_MS = 60_000

// Shared order: calm, disgust, fear, anger, sadness. Matching endpoints.
const KEYFRAMES = [
  [0, .62, .12, .10, .10, .06],
  [3, .94, .02, .01, .02, .01],
  [6, .50, .22, .08, .12, .08],
  [9, .65, .12, .09, .10, .04],
  [12, .36, .26, .12, .16, .10],
  [16, .55, .19, .10, .12, .04],
  [20, .87, .05, .03, .04, .01],
  [24, .93, .03, .01, .02, .01],
  [27, .75, .10, .04, .08, .03],
  [30, .96, .01, .01, .01, .01],
  [34, .96, .01, .01, .01, .01],
  [37, .88, .04, .02, .04, .02],
  [41, .985, .004, .003, .005, .003],
  [45, .97, .01, .005, .01, .005],
  [49, .91, .04, .02, .02, .01],
  [52, .985, .004, .003, .005, .003],
  [55, .82, .07, .04, .05, .02],
  [58, .94, .02, .01, .02, .01],
  [60, .62, .12, .10, .10, .06],
]

export function generateLoopingEmotion(elapsedMs: number): number[] {
  const seconds = ((elapsedMs % EMOTION_CYCLE_MS) + EMOTION_CYCLE_MS) % EMOTION_CYCLE_MS / 1000
  const nextIndex = KEYFRAMES.findIndex(frame => frame[0] > seconds)
  const start = KEYFRAMES[nextIndex - 1]
  const end = KEYFRAMES[nextIndex]
  const fraction = (seconds - start[0]) / (end[0] - start[0])
  const blend = (1 - Math.cos(Math.PI * fraction)) / 2
  const values = start.slice(1).map((value, index) => value + (end[index + 1] - value) * blend)
  return normalizeEmotion(values)!
}

export function normalizeEmotion(input: unknown): number[] | null {
  if (!Array.isArray(input) || input.length !== 5 ||
      !input.every(value => typeof value === 'number' && Number.isFinite(value) && value >= 0)) return null
  const sum = input.reduce((total, value) => total + value, 0)
  if (!Number.isFinite(sum)) return null
  if (sum === 0) return [0.80, 0.05, 0.05, 0.05, 0.05]
  // Preserve relative proportions without category-specific floors or caps.
  return input.map(value => value / sum)
}

// Random phases are sampled once, so consecutive frames remain smooth.
const ripplePhases = Array.from({ length: 5 }, () => Math.random() * Math.PI * 2)

// All-zero fallback: smooth multi-frequency motion, not equal-sized bands.
// Calm varies around 80% (roughly 73%-87%); the remainder is shared unevenly.
export function generateZeroInputEmotion(elapsedMs: number): number[] {
  const t = elapsedMs / 1000
  const calm = 0.80
    + 0.045 * Math.sin(t / 7.3 + ripplePhases[0])
    + 0.018 * Math.sin(t / 3.7 + ripplePhases[2])
    + 0.007 * Math.sin(t / 1.9 + ripplePhases[4])
  const weights = [0.65, 1.5, 0.35, 1.05].map((base, index) =>
    base * Math.exp(
      0.9 * Math.sin(t / (4.1 + index * 1.7) + ripplePhases[index + 1])
      + 0.35 * Math.sin(t / (1.8 + index * 0.6) + ripplePhases[index])
    )
  )
  const total = weights.reduce((a, b) => a + b, 0)
  return [calm, ...weights.map(value => (1 - calm) * value / total)]
}

export function addEmotionRipple(baseline: number[], elapsedMs: number): number[] {
  const values = [...baseline]
  const dominant = values.indexOf(Math.max(...values))
  values.forEach((_, index) => {
    if (index === dominant) return
    const transfer = 0.001 + 0.002 * (1 + Math.sin(elapsedMs / 1900 + ripplePhases[index])) / 2
    values[index] += transfer
    values[dominant] -= transfer
  })
  return values
}

export function getEmotionWave(phase: number): number {
  return Math.sin(phase + 0.4)
}
