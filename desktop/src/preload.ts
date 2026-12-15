import { contextBridge, ipcRenderer, type IpcRendererEvent } from 'electron'

type PageConfig = { apiBase: string | null; setup: boolean }

const config: PageConfig = ipcRenderer.sendSync('ehon:config')

// The first-run setup page talks to desktop/src/setup.ts through these. Only while setting up.
const setup = config.setup
  ? {
      getState: (): Promise<unknown> => ipcRenderer.invoke('ehon:setup:get-state'),
      onState: (listener: (state: unknown) => void): (() => void) => {
        const handler = (_event: IpcRendererEvent, state: unknown): void => listener(state)
        ipcRenderer.on('ehon:setup:state', handler)
        return () => {
          ipcRenderer.off('ehon:setup:state', handler)
        }
      },
      retry: (): void => ipcRenderer.send('ehon:setup:retry'),
    }
  : undefined

contextBridge.exposeInMainWorld('ehon', { apiBase: config.apiBase, setup })
