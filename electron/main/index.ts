import { app, BrowserWindow, shell, ipcMain, globalShortcut } from 'electron'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import os from 'node:os'
import { existsSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { ChildProcess, spawn, spawnSync } from 'node:child_process'

const require = createRequire(import.meta.url)
const __dirname = path.dirname(fileURLToPath(import.meta.url))

// The built directory structure
//
// ├─┬ dist-electron
// │ ├─┬ main
// │ │ └── index.js    > Electron-Main
// │ └─┬ preload
// │   └── index.mjs   > Preload-Scripts
// ├─┬ dist
// │ └── index.html    > Electron-Renderer
//
process.env.APP_ROOT = path.join(__dirname, '../..')

export const MAIN_DIST = path.join(process.env.APP_ROOT, 'dist-electron')
export const RENDERER_DIST = path.join(process.env.APP_ROOT, 'dist')
export const VITE_DEV_SERVER_URL = process.env.VITE_DEV_SERVER_URL

process.env.VITE_PUBLIC = VITE_DEV_SERVER_URL
  ? path.join(process.env.APP_ROOT, 'public')
  : RENDERER_DIST

// Disable GPU Acceleration for Windows 7
if (os.release().startsWith('6.1')) app.disableHardwareAcceleration()

// Set application name for Windows 10+ notifications
if (process.platform === 'win32') app.setAppUserModelId(app.getName())

if (!app.requestSingleInstanceLock()) {
  app.quit()
  process.exit(0)
}

let win: BrowserWindow | null = null
let backendProcess: ChildProcess | null = null
const preload = path.join(__dirname, '../preload/index.mjs')
const indexHtml = path.join(RENDERER_DIST, 'index.html')

// Read an editable file outside app.asar after packaging.
ipcMain.handle('read-emotion-mode', () => readFile(
  app.isPackaged
    ? path.join(process.resourcesPath, 'emotion-mode.txt')
    : path.join(process.env.APP_ROOT!, 'public', 'emotion-mode.txt'),
  'utf8'
))

ipcMain.handle('read-packet-recording', () => readFile(
  app.isPackaged
    ? path.join(process.resourcesPath, 'recordings', 'latest.json')
    : path.join(process.env.APP_ROOT!, 'public', 'recordings', 'latest.json'),
  'utf8'
))

function startBackend() {
  let root = app.isPackaged ? process.resourcesPath : process.env.APP_ROOT!
  const isWindows = process.platform === 'win32'
  const env = { ...process.env }
  let releaseDrive: (() => void) | undefined

  // MediaPipe on Windows needs an ASCII path to the bundled model files.
  if (isWindows && /[^\x00-\x7F]/.test(root)) {
    const subst = path.join(process.env.SystemRoot!, 'System32', 'subst.exe')
    const letter = [...'ZYXWVUTSRQP'].find(letter =>
      !existsSync(`${letter}:\\`) && spawnSync(subst, [`${letter}:`, root], { windowsHide: true }).status === 0
    )
    if (!letter) {
      console.error('Could not assign a temporary drive letter for MediaPipe.')
      return
    }
    root = `${letter}:\\`
    const cleanup = () => {
      if (!releaseDrive) return
      releaseDrive = undefined
      app.removeListener('will-quit', cleanup)
      spawnSync(subst, [`${letter}:`, '/D'], { windowsHide: true })
    }
    releaseDrive = cleanup
    app.once('will-quit', cleanup)
  }

  const venvPython = isWindows
    ? path.join(root, '.venv', 'Scripts', 'python.exe')
    : path.join(root, '.venv', 'bin', 'python')
  const bundledPython = path.join(root, '.python-runtime', 'cpython-3.10.22-local', 'python.exe')
  const packages = path.join(root, '.venv', 'Lib', 'site-packages')
  let python = existsSync(venvPython) ? venvPython : 'python'
  if (isWindows && existsSync(bundledPython) && existsSync(packages)) {
    python = bundledPython
    for (const key of Object.keys(env)) {
      if (['PYTHONHOME', 'PYTHONPATH'].includes(key.toUpperCase())) delete env[key]
    }
    env.PYTHONPATH = packages
  }

  const script = path.join(root, 'data', 'flask_server.py')
  backendProcess = spawn(python, ['-B', '-u', script], {
    cwd: root,
    env,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  if (releaseDrive) backendProcess.once('close', releaseDrive)
  backendProcess.stdout?.on('data', data => process.stdout.write(data))
  backendProcess.stderr?.on('data', data => process.stderr.write(data))
  backendProcess.on('error', error => {
    console.error('Receiver backend could not be started:', error)
  })
  backendProcess.on('exit', code => {
    if (code) console.error(`Receiver backend exited with code ${code}. Check the Python environment.`)
  })
}

async function createWindow() {
  win = new BrowserWindow({
    title: 'Main window',
    icon: path.join(process.env.VITE_PUBLIC, 'favicon.ico'),
    width: 1600,
    height: 900,
    autoHideMenuBar: true,
    webPreferences: {
      preload,
      // Warning: Enable nodeIntegration and disable contextIsolation is not secure in production
      // nodeIntegration: true,

      // Consider using contextBridge.exposeInMainWorld
      // Read more on https://www.electronjs.org/docs/latest/tutorial/context-isolation
      // contextIsolation: false,
    },
  })
  
  if (VITE_DEV_SERVER_URL) { // #298
    win.loadURL(VITE_DEV_SERVER_URL)
    // Open devTool if the app is not packaged
    // win.webContents.openDevTools()

    // globalShortcut.register('F11', () => {
    //   if (win) {
    //     win.setFullScreen(!win.isFullScreen())
    //   }
    // })

  } else {
    win.loadFile(indexHtml)
  }

  // Test actively push message to the Electron-Renderer
  win.webContents.on('did-finish-load', () => {
    win?.webContents.send('main-process-message', new Date().toLocaleString())
  })

  // Make all links open with the browser, not with the application
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https:')) shell.openExternal(url)
    return { action: 'deny' }
  })
  // win.webContents.on('will-navigate', (event, url) => { }) #344
}

app.whenReady().then(() => {
  startBackend()
  createWindow()
})

app.on('before-quit', () => backendProcess?.kill())

app.on('window-all-closed', () => {
  win = null
  backendProcess?.kill()
  backendProcess = null
  if (process.platform !== 'darwin') app.quit()
})

app.on('second-instance', () => {
  if (win) {
    // Focus on the main window if the user tried to open another
    if (win.isMinimized()) win.restore()
    win.focus()
  }
})

app.on('activate', () => {
  const allWindows = BrowserWindow.getAllWindows()
  if (allWindows.length) {
    allWindows[0].focus()
  } else {
    createWindow()
  }
})

// New window example arg: new windows url
ipcMain.handle('open-win', (_, arg) => {
  const childWindow = new BrowserWindow({
    webPreferences: {
      preload,
      nodeIntegration: true,
      contextIsolation: false,
    },
  })

  if (VITE_DEV_SERVER_URL) {
    childWindow.loadURL(`${VITE_DEV_SERVER_URL}#${arg}`)
  } else {
    childWindow.loadFile(indexHtml, { hash: arg })
  }
})
