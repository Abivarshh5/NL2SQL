// electron/main.ts
import { app, BrowserWindow } from 'electron'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { spawn, ChildProcess } from 'node:child_process'

const __dirname = path.dirname(fileURLToPath(import.meta.url))

// The built-in path to the backend
const isDev = process.env.NODE_ENV === 'development'
let backendProcess: ChildProcess | null = null

function createWindow() {
    const win = new BrowserWindow({
        width: 1400,
        height: 900,
        webPreferences: {
            preload: path.join(__dirname, 'preload.js'),
            nodeIntegration: true,
            contextIsolation: false,
        },
        backgroundColor: '#020617',
    })

    if (isDev) {
        win.loadURL('http://localhost:5173')
    } else {
        win.loadFile(path.join(__dirname, '../dist/index.html'))
    }
}

function startBackend() {
    const pythonPath = 'python' // Assumption: python is in PATH
    const serverPath = path.join(__dirname, '..', 'backend', 'server.py')

    console.log(`Starting sidecar: ${pythonPath} ${serverPath}`)

    backendProcess = spawn(pythonPath, [serverPath])

    backendProcess.stdout?.on('data', (data) => {
        console.log(`[Backend]: ${data}`)
    })

    backendProcess.stderr?.on('data', (data) => {
        console.error(`[Backend Error]: ${data}`)
    })
}

app.whenReady().then(() => {
    // startBackend() // Commented out to manage backend manually
    createWindow()

    app.on('activate', () => {
        if (BrowserWindow.getAllWindows().length === 0) createWindow()
    })
})

app.on('window-all-closed', () => {
    if (process.platform !== 'darwin') {
        if (backendProcess) backendProcess.kill()
        app.quit()
    }
})

app.on('quit', () => {
    if (backendProcess) backendProcess.kill()
})
