export interface Recording {
  version: number
  durationMs: number
  packets: { offsetMs: number; raw: unknown }[]
}

// Python JSON can contain NaN/Infinity. Replace only unquoted tokens;
// keep valid fields and skip invalid fields rather than dropping the entire packet.
export function decodePacket(raw: unknown): Record<string, any> {
  const parsed = typeof raw === 'string' ? JSON.parse(raw.replace(
    /"(?:\\.|[^"\\])*"|-?Infinity|NaN/g,
    token => token.startsWith('"') ? token : 'null'
  )) : raw
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {}
  const valid = (value: unknown): boolean => value !== null && value !== undefined &&
    (typeof value !== 'number' || Number.isFinite(value)) &&
    (!Array.isArray(value) || value.every(valid))
  return Object.fromEntries(Object.entries(parsed).filter(([, value]) => valid(value)))
}

export function validateRecording(value: Recording): Recording {
  if (!value || value.version !== 1 || !Number.isFinite(value.durationMs) || value.durationMs <= 0 ||
      !Array.isArray(value.packets) || !value.packets.length) throw new Error('Invalid or empty recording')
  let previous = -1
  for (const packet of value.packets) {
    if (!Number.isFinite(packet.offsetMs) || packet.offsetMs < 0 || packet.offsetMs < previous ||
        packet.offsetMs > value.durationMs) throw new Error('Invalid recording timestamps')
    previous = packet.offsetMs
  }
  return value
}

export async function loadRecording(): Promise<Recording> {
  const text = window.ipcRenderer
    ? await window.ipcRenderer.invoke('read-packet-recording')
    : await fetch(`${import.meta.env.BASE_URL}recordings/latest.json`, { cache: 'no-store' }).then(response => {
      if (!response.ok) throw new Error(`Recording HTTP ${response.status}`)
      return response.text()
    })
  return validateRecording(JSON.parse(text))
}

// Monotonic elapsed time preserves original packet order and spacing across loops.
export function createReplayCursor(recording: Recording, emit: (raw: unknown) => void) {
  let index = 0
  let cycle = 0
  return (elapsedMs: number) => {
    while (cycle * recording.durationMs + recording.packets[index].offsetMs <= elapsedMs) {
      emit(recording.packets[index].raw)
      if (++index === recording.packets.length) { index = 0; cycle++ }
    }
  }
}
