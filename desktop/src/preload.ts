import { contextBridge, ipcRenderer } from 'electron'

const apiBase: string = ipcRenderer.sendSync('ehon:api-base')

contextBridge.exposeInMainWorld('ehon', { apiBase })
