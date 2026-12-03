import { io } from 'socket.io-client'
import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const durationMs = 120_000
const directory = new URL('../public/recordings/', import.meta.url)
await mkdir(directory, { recursive: true })
const packets = []
let startedAt = 0
let timer
let finished = false
const socket = io(process.env.RECORD_SERVER_URL || 'http://127.0.0.1:8000', {
  reconnection: true, timeout: 5000,
})
const firstPacketTimeout = setTimeout(() => finish('No packets received within 20 seconds'), 20_000)

async function finish(error) {
  if (finished) return
  finished = true
  clearTimeout(timer)
  clearTimeout(firstPacketTimeout)
  socket.close()
  if (error || !packets.length) {
    console.error(error || 'No packets received')
    process.exitCode = 1
    return
  }
  const recording = { version: 1, recordedAt: new Date(startedAt).toISOString(), durationMs, packets }
  const text = JSON.stringify(recording)
  const archive = new URL(`packets-${startedAt}.json`, directory)
  await writeFile(archive, text)
  await writeFile(new URL('latest.json', directory), text)
  console.log(JSON.stringify({ file: fileURLToPath(archive), packets: packets.length, durationMs, bytes: Buffer.byteLength(text) }))
}

socket.on('data', raw => {
  if (finished) return
  if (!startedAt) {
    startedAt = Date.now()
    clearTimeout(firstPacketTimeout)
    timer = setTimeout(() => finish(), durationMs)
    console.log('Recording incoming packets for 120 seconds...')
  }
  packets.push({ offsetMs: Date.now() - startedAt, raw })
})
socket.on('connect_error', error => console.error('Connection:', error.message))
