export type EmotionMode = 0 | 1 | 2

export function parseEmotionMode(text: string): EmotionMode | null {
  const value = text.trim()
  return value === '0' ? 0 : value === '1' ? 1 : value === '2' ? 2 : null
}

export async function readEmotionMode(): Promise<EmotionMode> {
  const text = window.ipcRenderer
    ? await window.ipcRenderer.invoke('read-emotion-mode')
    : await fetch(`${import.meta.env.BASE_URL}emotion-mode.txt`, { cache: 'no-store' }).then(response => {
      if (!response.ok) throw new Error(`Emotion mode: HTTP ${response.status}`)
      return response.text()
    })
  const mode = parseEmotionMode(text)
  if (mode === null) throw new Error('emotion-mode.txt must contain 0, 1 or 2')
  return mode
}
