export type OutlierCoordinate = [number, number]

const MAIN_POINT_COUNT = 59

export function generateOutlierCoordinates(emotionWave = 0): OutlierCoordinate[] {
  const wave = Math.min(1, Math.max(-1, emotionWave))
  const points = Array.from({ length: MAIN_POINT_COUNT }, (_, index) => {
    const column = index % 8
    const row = Math.floor(index / 8)
    const x = 5 + column * (95 / 7) + Math.sin(index * 1.7) * 3 + wave * Math.sin(index) * 2
    const y = 5 + row * (95 / 7) + Math.cos(index * 1.3) * 3 + wave * Math.cos(index) * 2

    return [
      Math.min(100, Math.max(5, x)),
      Math.min(100, Math.max(5, y))
    ] as OutlierCoordinate
  })

  points.push([
    -8 + wave * 1.5,
    -8 + Math.sin(wave * Math.PI / 2) * 1.5
  ])

  return points
}

export function animateOutlierCoordinates(
  coordinates: OutlierCoordinate[],
  emotionWave: number
): OutlierCoordinate[] {
  const wave = Math.min(1, Math.max(-1, emotionWave))

  return coordinates.map((point, index) => {
    const amplitude = index === 59 ? 1.5 : 0.8
    return [
      Number(point[0]) + wave * Math.sin(index + 0.5) * amplitude,
      Number(point[1]) + wave * Math.cos(index + 0.5) * amplitude
    ]
  })
}

export function isValidOutlierCoordinates(value: unknown): value is OutlierCoordinate[] {
  return Array.isArray(value) && value.length >= 60 && value.every(point => (
    Array.isArray(point) &&
    point.length >= 2 &&
    Number.isFinite(Number(point[0])) &&
    Number.isFinite(Number(point[1]))
  ))
}
