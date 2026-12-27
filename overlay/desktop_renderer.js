'use strict'
const $ = id => document.getElementById(id)
let polling = false
const defaultKeys = { through: 'Ctrl+Shift+F8', reset: 'Ctrl+Shift+F9', close: 'Ctrl+Shift+F10' }
const sections = ['home', 'diagnostics', 'updates']
for (const section of sections) {
  $(section + '-nav').addEventListener('click', () => {
    for (const name of sections) {
      $(name).hidden = name !== section
      $(name + '-nav').ariaCurrent = name === section ? 'page' : 'false'
    }
  })
}
function text(id, value, kind) { $(id).textContent = value; if (kind) $(id).className = kind }
function number(value) { return value == null ? '—' : Number(value).toLocaleString('zh-CN') }
async function refresh() {
  if (polling) return
  polling = true
  try {
    const state = await window.rocoApp.invoke('status')
    if (state.error) throw Error(state.error)
    const cap = state.live.capture
    text('server-state', state.server.available ? '已连接' : '未连接', state.server.available ? 'good' : 'bad')
    text('server-detail', state.server.available ? '本机端口 ' + state.server.port + ' · ' + (state.server.owned ? '由助手管理' : '复用外部服务') : '点击连接服务，或直接打开悬浮面板。')
    $('start-service').hidden = state.server.available
    $('start-service').disabled = state.server.available
    $('stop-service').hidden = !state.server.owned
    $('stop-service').disabled = !state.server.owned
    const relay = state.relay
    const disconnected = relay.owned && !relay.available
    text('capture-state', relay.pending ? '正在处理抓包请求…' : relay.available ? '中继在线' :
      disconnected ? (relay.running ? '进程运行中 · 中继未就绪' : '采集进程已退出') : '中继未连接', relay.available ? 'good' : 'waiting')
    text('capture-detail', relay.available ? (relay.owned ? '采集进程运行中' : '复用外部抓包，无需再次管理员授权') + (relay.port ? ' · 端口 ' + relay.port : '') :
      disconnected ? (relay.running ? '正在重试连接。长时间无响应时，可停止抓包后重试。' : '请停止抓包以清理旧记录，再重新启动。') :
      relay.result?.error || '请选择游戏使用的网卡。首次抓包需要管理员权限。')
    $('iface').disabled = relay.pending || relay.available || relay.owned
    $('capture-start').hidden = Boolean(relay.owned)
    $('capture-stop').hidden = !relay.owned
    $('capture-start').disabled = relay.pending || relay.available || relay.owned
    $('capture-start').textContent = relay.available ? (relay.owned ? '抓包已启动' : '已复用现有抓包') : '开始抓包'
    $('capture-start').title = relay.available ? '现有中继已连接，无需再次启动或管理员授权' : '启动新的采集进程，必要时请求管理员授权'
    $('capture-stop').disabled = relay.pending || !relay.owned
    const syncing = relay.available && state.live.linked === false
    const ready = state.server.available && relay.available && !syncing && !state.live.statusStale && !state.live.keyMissing &&
      (cap.key_hits > 0 || cap.parsed_business_records > 0 || state.live.hasBattle)
    text('game-state', !state.relay.available ? '等待抓包连接' : state.live.statusStale ? '本地服务响应暂缓' : syncing ? '等待本地服务同步' : state.live.keyMissing ? '等待会话密钥' : state.live.hasBattle ? state.live.finished ? '上一局已结束' : '对局同步中' : ready ? '密钥就绪 · 等待对局' : '中继在线 · 等待对局数据', ready && !state.live.statusStale ? 'good' : 'waiting')
    text('game-detail', disconnected ? '中继就绪后再登录游戏。' :
      !state.relay.available ? '抓包后重新登录游戏。统计显示最近一次采集数据。' :
      syncing ? '中继已连接，等待本地服务读取数据。' :
      state.live.hint || (state.live.hasBattle ? '第 ' + state.live.round + ' 回合 · 已接收 ' + state.live.events + ' 条事件' : '进入对局后，助手将同步战况。'))
    text('packets', number(cap.target_packets)); text('records', number(cap.parsed_business_records)); text('keys', number(cap.key_hits))
    const shortcuts = state.shortcuts
    const warning = shortcuts?.warning || ''
    text('hud-status', warning ? '快捷键冲突' : state.hudCount ? '面板已打开' : '面板已关闭', warning ? 'waiting' : state.hudCount ? 'good' : 'idle')
    for (const action of Object.keys(defaultKeys)) {
      text('key-' + action, shortcuts?.[action] === '' ? '不可用' : shortcuts?.[action] || defaultKeys[action])
    }
    text('shortcut-warning', warning)
    $('shortcut-warning').hidden = !warning
    $('hud-close').hidden = !state.hudCount
    $('hud-close').disabled = !state.hudCount
    text('overall', ready ? (state.live.hasBattle && !state.live.finished ? '对局同步中' : '实战连接已就绪') :
      !state.server.available ? '等待连接本地服务' : state.live.statusStale ? '正在重试连接' :
      disconnected ? (relay.running ? '正在连接中继' : '采集进程已退出') : relay.available ? '等待游戏连接' : '准备连接游戏')
    text('next-step', !state.server.available ? '打开悬浮面板将自动连接本地服务。' :
      state.live.statusStale ? '暂时无法读取战况，请查看连接诊断。' :
      ready ? (state.hudCount ? '双方状态和技能伤害将在面板中同步。' : '打开悬浮面板，查看双方状态与技能伤害。') :
      syncing ? '中继已连接，正在等待战况同步。' :
      disconnected ? (relay.running ? '采集进程已启动，无需重复点击。' : '请先停止抓包，再重新启动。') :
      state.relay.available ? '请重新登录游戏，以同步当前会话。' : '选择游戏网卡，开始抓包后重新登录游戏。')
    text('log', [state.logs.map(row => '[' + row.at + '] ' + row.kind + ' · ' + row.message).join('\n'), state.captureOutput].filter(Boolean).join('\n') || '暂无错误；等待连接事件。')
    if (state.lastError) text('notice', state.lastError, 'bad')
    else if ($('notice').className === 'bad' && !actionError) text('notice', '', 'good')
  } catch (e) { text('notice', e.message, 'bad') } finally { polling = false }
}
let actionError = false
let noticeTimer
for (const id of ['start-service','stop-service','capture-start','capture-stop','hud-open','hud-close','logs']) {
  $(id).addEventListener('click', async () => {
    clearTimeout(noticeTimer)
    actionError = false
    $(id).disabled = true
    text('notice', id.startsWith('capture') ? '正在处理抓包请求；需要管理员权限时会弹出UAC…' : '正在处理…', 'waiting')
    try {
      const result = await window.rocoApp.invoke(id, id === 'capture-start' ? $('iface').value : undefined)
      if (result?.error) throw Error(result.error)
      text('notice', '', 'good')
    } catch (e) {
      actionError = true
      text('notice', e.message, 'bad')
      noticeTimer = setTimeout(() => { actionError = false; refresh() }, 8000)
    } finally { $(id).disabled = false; refresh() }
  })
}
refresh(); setInterval(refresh, 2000)

function renderEnvironment (report) {
  const analysis = report.analysis
  const errors = analysis.query_errors
  const states = { running: '驱动运行中', observed: '已发现相关组件', not_observed: '本次查询未发现', unknown: '状态未确认' }
  const gameKnown = report.observations?.processes?.status === 'ok'
  const games = gameKnown ? analysis.game_processes.length ? '运行中' : '本次未发现游戏进程' : '状态未确认'
  const candidates = analysis.anti_cheat_name_candidates
  const running = candidates.filter(row => row.State === 'Running' || row.section === 'processes').length
  const events = analysis.npcap_related_events
  const failures = events.filter(row => row.failure_or_block_wording).length
  const time = new Date(report.collected_at)
  text('environment-time', Number.isFinite(time.getTime()) ? '检查时间 ' + time.toLocaleString('zh-CN') : '检查时间未记录')
  text('environment-status', errors.length ? '部分查询未完成 · 专门检测能力无法确认' : '查询已完成 · 专门检测能力无法确认', 'waiting')
  text('environment-summary', 'Npcap ' + (states[analysis.npcap_state] || states.unknown) + ' · 游戏 ' + games + '\n' +
    '反作弊名称候选 ' + candidates.length + ' 项，其中运行中 ' + running + ' 项\n' +
    'Npcap 相关系统记录 ' + events.length + ' 条，其中含失败或限制用词 ' + failures + ' 条 · 查询失败 ' + errors.length + ' 项')
  const sections = { services: '服务', drivers: '驱动', processes: '进程' }
  const lines = candidates.map(row => (sections[row.section] || row.section) + ' · ' + row.Name + ' · ' + (row.State || '进程已观察到'))
  for (const event of events) lines.push('\n系统记录 · ' + event.Time + ' · ' + event.ProviderName + ' · ID ' + event.Id + '\n' + event.Message)
  for (const error of errors) lines.push('\n查询未完成 · ' + error.section + '\n' + error.error)
  lines.push('\n' + analysis.limits.join('\n'))
  text('environment-details', lines.join('\n'))
  $('environment-details-container').open = errors.length > 0
  $('environment-result').hidden = false
  $('environment-report').disabled = false
}
$('environment-check').addEventListener('click', async () => {
  $('environment-check').disabled = true
  $('environment-check').textContent = '正在检查…'
  $('environment-report').disabled = true
  $('environment-result').hidden = true
  text('environment-status', '正在读取本机环境，通常数秒，最长约50秒…', 'waiting')
  try {
    const result = await window.rocoApp.invoke('environment-check')
    if (result.error) throw Error(result.error)
    renderEnvironment(result.report)
  } catch (error) { text('environment-status', '检查未完成 · ' + error.message, 'bad') }
  finally { $('environment-check').disabled = false; $('environment-check').textContent = '检查环境' }
})
$('environment-report').addEventListener('click', async () => {
  try {
    const result = await window.rocoApp.invoke('environment-report')
    if (result.error) throw Error(result.error)
  } catch (error) { text('environment-status', '打开报告失败 · ' + error.message, 'bad') }
})

let updatePolling = false
async function refreshUpdates () {
  if (updatePolling) return
  updatePolling = true
  try {
    const state = await window.rocoApp.invoke('update-status')
    if (state.error) throw Error(state.error)
    text('app-version', '当前版本 ' + state.version + (state.availableVersion ? ' · 可更新至 ' + state.availableVersion : ''))
    text('version', 'v' + state.version)
    $('update-dot').hidden = !state.availableVersion
    $('update-download').hidden = !state.availableVersion || state.canInstall
    $('update-install').hidden = !state.canInstall
    text('update-status', state.message, state.stage === 'error' ? 'bad' : state.stage === 'ready' || state.stage === 'current' ? 'good' : 'waiting')
    $('update-check').disabled = state.busy || !state.installed
    $('update-download').disabled = state.busy || !state.installed || state.canInstall
    $('update-install').disabled = state.busy || !state.canInstall
    $('update-progress').hidden = state.progress == null
    if (state.progress != null) $('update-progress').value = state.progress
  } catch (error) { text('update-status', error.message, 'bad') }
  finally { updatePolling = false }
}
for (const [id, action] of Object.entries({ 'update-check': 'update-check', 'update-download': 'update-download',
  'update-install': 'update-install', 'update-help': 'update-help' })) {
  $(id).addEventListener('click', async () => {
    $(id).disabled = true
    try {
      const request = window.rocoApp.invoke(action)
      if (id !== 'update-help') text('update-status', '正在处理，请稍候…', 'waiting')
      const result = await request
      if (result?.error) throw Error(result.error)
    } catch (error) { text('update-status', error.message, 'bad') }
    finally { $(id).disabled = false; refreshUpdates() }
  })
}
refreshUpdates(); setInterval(refreshUpdates, 1000)
