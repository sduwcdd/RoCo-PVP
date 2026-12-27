'use strict'
// Keep the existing overlay as a child entry; the desktop console owns only its own children.
if (process.argv.includes('--hud-only')) {
  require('./main.js')
} else {
  const { app, BrowserWindow, Tray, Menu, ipcMain, shell, dialog } = require('electron')
  const { spawn } = require('node:child_process')
  const path = require('node:path')
  const fs = require('node:fs')
  const { DesktopServices, electronEnv, waitForHud, registerPanelKeys } = require('./desktop_services')
  const root = app.isPackaged ? path.dirname(process.execPath) : path.resolve(__dirname, '..')
  const icon = app.isPackaged ? path.join(__dirname, 'dimo.png') : path.join(root, 'web/assets/roco/pet-avatars/3004.png')
  let consoleWindow
  let tray
  let quitting = false
  let quitRequest = null
  let stoppingResources = null
  let updates
  function showConsole () {
    if (consoleWindow && !consoleWindow.isDestroyed()) {
      consoleWindow.restore(); consoleWindow.show(); consoleWindow.focus()
    }
  }
  const huds = new Set()
  const controller = new DesktopServices(root)
  app.setName('洛克辅助工具')
  const verificationProfile = process.argv.includes('--verify-desktop') && process.env.ROCO_VERIFY_PROFILE_ROOT
  if (verificationProfile && !path.isAbsolute(verificationProfile)) throw Error('桌面验证目录必须为绝对路径')
  app.setPath('userData', verificationProfile ? path.join(verificationProfile, 'electron') :
    path.join(app.getPath('appData'), app.isPackaged ? 'RocoPVPDesktopRelease' : 'RocoPVPDesktop'))
  app.disableHardwareAcceleration()
  app.commandLine.appendSwitch('disable-gpu')
  app.commandLine.appendSwitch('in-process-gpu')
  if (!app.requestSingleInstanceLock()) {
    app.quit()
  } else {
    app.on('second-instance', showConsole)
    app.whenReady().then(async () => {
      const { DesktopUpdater } = require('./desktop_updater')
      updates = new DesktopUpdater({ app, log: (kind, message) => controller.log(kind, message),
        beforeInstall: stopOwnedResources })
      consoleWindow = new BrowserWindow({ width: 1120, height: 790, minWidth: 840, minHeight: 640,
        show: !process.argv.includes('--verify-desktop'),
        title: '洛克辅助工具 · 连接控制台', icon, backgroundColor: '#f2f6f8',
        webPreferences: { preload: path.join(__dirname, 'desktop_preload.js'), nodeIntegration: false, contextIsolation: true, sandbox: true, devTools: !app.isPackaged } })
      consoleWindow.setMenuBarVisibility(false)
      tray = new Tray(fs.existsSync(path.join(__dirname, 'dimo.ico')) ? path.join(__dirname, 'dimo.ico') : icon)
      tray.setToolTip('洛克辅助工具 · 双击打开，右键退出')
      tray.setContextMenu(Menu.buildFromTemplate([
        { label: '打开洛克辅助工具', click: showConsole },
        { type: 'separator' },
        { label: '退出', click: () => app.quit() }
      ]))
      tray.on('double-click', showConsole)
      consoleWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
      consoleWindow.webContents.on('will-navigate', e => e.preventDefault())
      let toggles = Promise.resolve()
      function toggleHud () {
        toggles = toggles.then(async () => {
          if (quitRequest || stoppingResources) return
          if (huds.size) await closeAndWait()
          else await openHud()
        }).catch(error => { controller.log('错误', error.message); showConsole() })
        return toggles
      }
      const toggle = process.argv.includes('--verify-desktop') ? null :
        registerPanelKeys(require('electron'), { toggle: toggleHud })
      app.on('will-quit', () => {
        if (toggle?.toggle) require('electron').globalShortcut.unregister(toggle.toggle)
      })
      ipcMain.handle('desktop:invoke', async (event, action, payload) => {
        if (event.sender !== consoleWindow.webContents) throw Error('Unauthorized window')
        try {
          if ((quitRequest || stoppingResources) && action !== 'status') throw Error('正在停止APP服务，请稍候')
          if (action !== 'status') controller.lastError = ''
          if (action === 'status') {
            const active = [...huds].find(child => child.hudReady)
            const keys = active?.shortcuts
            const shortcuts = toggle ? { ...keys, close: toggle.toggle,
              warning: [toggle.warning, keys?.warning].filter(Boolean).join('\n') } : keys
            return { ...await controller.status(active ? 1 : 0), shortcuts }
          }
          if (action === 'start-service') return await controller.ensureService()
          if (action === 'stop-service') { closeHud(); return controller.stopService() }
          if (action === 'capture-start') return await controller.capture('Start', payload)
          if (action === 'capture-stop') return await controller.capture('Stop')
          if (action === 'environment-check') return await controller.checkEnvironment()
          if (action === 'environment-report') {
            if (!controller.environmentReportPath) throw Error('请先完成环境检查')
            const error = await shell.openPath(controller.environmentReportPath)
            if (error) throw Error(error)
            return { ok: true }
          }
          if (action === 'hud-open') return await openHud()
          if (action === 'hud-close') { closeHud(); return { ok: true } }
          if (action === 'logs') { await shell.openPath(controller.logsDir); return { ok: true } }
          if (action === 'update-status') { await updates.ready; return updates.snapshot() }
          if (action === 'update-check') return await updates.check()
          if (action === 'update-download') return await updates.update()
          if (action === 'update-install') return await updates.install()
          if (action === 'update-help') { await shell.openExternal('https://github.com/sduwcdd/RoCo-PVP/releases'); return { ok: true } }
          throw Error('Unknown action')
        } catch (error) { controller.log('错误', error.message); return { error: error.message } }
      })
      async function openHud () {
        await controller.ensureService()
        if (quitRequest || stoppingResources) return
        if (!huds.size) {
          const hudArgs = app.isPackaged ? ['--hud-only', '--disable-gpu', '--in-process-gpu'] : [__dirname, '--hud-only', '--no-sandbox', '--disable-gpu', '--disable-gpu-sandbox', '--in-process-gpu']
          const child = spawn(process.execPath, hudArgs, {
            cwd: root, windowsHide: true, env: electronEnv({ ROCO_HUD_MODE: 'duel', ROCO_HUD_TOGGLE: '1', ROCO_HUD_PORT: String(controller.port) }), stdio: ['pipe', 'pipe', 'pipe'] })
          huds.add(child)
          controller.watch(child, 'HUD')
          child.on('exit', () => huds.delete(child))
          child.on('error', () => huds.delete(child))
          try { await waitForHud(child); child.hudReady = true } catch (error) { child.kill(); huds.delete(child); throw error }
        } else {
          for (const child of huds) if (child.hudReady && !child.stdin.destroyed) child.stdin.write('show\n')
        }
        return { ok: true }
      }
      async function closeAndWait () {
        const children = [...huds]
        closeHud()
        await Promise.all(children.map(child => new Promise((resolve, reject) => {
          if (child.exitCode != null || child.signalCode) return resolve()
          const finish = error => {
            clearTimeout(timer); child.removeListener('exit', onExit); child.removeListener('error', onError)
            if (error) reject(error); else resolve()
          }
          const onExit = () => finish()
          const onError = error => finish(error)
          const timer = setTimeout(() => finish(Error('HUD尚未退出，请稍后重试退出')), 5000)
          child.once('exit', onExit); child.once('error', onError)
        })))
      }
      function closeHud() {
        for (const child of huds) {
          if (child.exitCode != null || child.signalCode) { huds.delete(child); continue }
          if (!child.killed && !child.kill()) throw Error('未能停止HUD进程，请重试退出')
        }
      }
      function stopOwnedResources() {
        if (stoppingResources) return stoppingResources
        stoppingResources = (async () => {
          // A pending Start may acquire an elevated child after quit was requested.
          if (controller.environmentCheckOperation) { try { await controller.environmentCheckOperation } catch (_) {} }
          if (controller.captureOperation) { try { await controller.captureOperation } catch (_) {} }
          if (controller.captureOwned()) await controller.capture('Stop')
          await closeAndWait()
          if (controller.starting) { try { await controller.starting } catch (_) {} }
          if (controller.server) await controller.stopService()
        })().finally(() => { stoppingResources = null })
        return stoppingResources
      }
      app.on('before-quit', event => {
        if (quitting) return
        event.preventDefault()
        if (quitRequest) return
        quitRequest = stopOwnedResources().then(() => {
          quitting = true
          if (tray) { tray.destroy(); tray = null }
          app.quit()
        }).catch(error => {
          quitRequest = null
          controller.log('退出失败', error.message)
          showConsole()
          dialog.showErrorBox('洛克辅助工具尚未退出', '未能停止APP自己的后台进程：' + error.message + '\n请允许停止抓包的管理员授权后，再从托盘重试退出。')
        })
      })
      consoleWindow.on('close', e => {
        if (!quitting) { e.preventDefault(); consoleWindow.hide() }
      })
      await consoleWindow.loadFile(path.join(__dirname, 'desktop.html'))
      if (!process.argv.includes('--verify-desktop')) updates.start()
      if (!quitting) controller.ensureService().catch(error => controller.log('启动失败', error.message))
      if (process.argv.includes('--verify-desktop')) {
        await controller.ensureService()
        const state = await controller.status(huds.size)
        const rendererState = await consoleWindow.webContents.executeJavaScript('window.rocoApp.invoke("status")')
        const imageReady = await consoleWindow.webContents.executeJavaScript('document.querySelector("header img").naturalWidth > 0')
        if (!rendererState.server?.available || !imageReady) throw Error('发布控制台或图标未能完成加载')
        const hud = await fetch(controller.base + '/hud-duel?side=my')
        const hudReady = hud.ok && (await hud.text()).includes('id="panel"') &&
          await consoleWindow.webContents.executeJavaScript('!!document.getElementById("hud-open")')
        if (!hudReady) throw Error('悬浮面板加载失败')
        const updateState = await consoleWindow.webContents.executeJavaScript('window.rocoApp.invoke("update-status")')
        const updatePanel = await consoleWindow.webContents.executeJavaScript('({message:document.getElementById("update-status").textContent,tokenInput:!!document.getElementById("update-token")})')
        if (updatePanel.tokenInput || updatePanel.message !== updateState.message) throw Error('公开更新设置未能完成渲染')
        fs.writeFileSync(path.join(controller.logsDir, 'desktop-verification.json'), JSON.stringify({ title: consoleWindow.getTitle(), server: state.server, rendererIpc: true, icon: imageReady, hudReady, publicUpdateSettings: true, timestamp: new Date().toISOString() }, null, 2))
        app.quit()
      }
    }).catch(error => { dialog.showErrorBox('洛克辅助工具启动失败', error.message); app.quit() })
    app.on('window-all-closed', () => {}) // Explicit tray exit owns shutdown; a hidden console stays alive.
    app.on('activate', showConsole)
  }
}
