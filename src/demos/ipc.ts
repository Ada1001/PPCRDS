
window.ipcRenderer.on('main-process-message', (_event: unknown, ...args: unknown[]) => {
  console.log('[Receive Main-process message]:', ...args)
})
