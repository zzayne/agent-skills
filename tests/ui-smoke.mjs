// Optional Chromium check. DevTools runs over inherited pipes, without a server or driver.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { accessSync, constants, copyFileSync, mkdtempSync, rmSync, statSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const executable = process.argv[2] && resolve(process.argv[2])
try {
  accessSync(executable, constants.X_OK)
  assert.ok(statSync(executable).isFile())
} catch {
  console.log('UNVERIFIED: supply a local Chromium executable or follow skills/ui-acceptance/SKILL.md manually.')
  process.exit(0)
}

const home = mkdtempSync(join(tmpdir(), 'ui acceptance '))
const page = join(home, 'recording review.html')
copyFileSync(new URL('../skills/ui-acceptance/fixtures/interaction.html', import.meta.url), page)
const browser = spawn(executable, [
  '--headless', '--remote-debugging-pipe', '--no-first-run', '--no-default-browser-check',
  '--disable-crashpad-for-testing', '--window-size=1000,800',
  '--user-data-dir=' + join(home, 'profile'), '--password-store=basic', '--use-mock-keychain',
  '--disable-background-networking', '--disable-component-update', '--disable-sync',
  '--disable-extensions', '--disable-default-apps', '--host-resolver-rules=MAP * ~NOTFOUND',
  'about:blank'
], {
  cwd: home,
  env: { HOME: home, TMPDIR: home, XDG_CONFIG_HOME: home, XDG_CACHE_HOME: home, PATH: process.env.PATH },
  stdio: ['ignore', 'ignore', 'inherit', 'pipe', 'pipe']
})

const pending = new Map()
let sequence = 0
let buffer = ''
let step = 'launch'
browser.stdio[4].setEncoding('utf8').on('data', chunk => {
  const messages = (buffer + chunk).split('\0')
  buffer = messages.pop()
  for (const message of messages) {
    const { id, result, error } = JSON.parse(message)
    if (!pending.has(id)) continue
    const { resolve, reject } = pending.get(id)
    pending.delete(id)
    if (error) reject(new Error(error.message))
    else resolve(result)
  }
})

function send(method, params = {}, sessionId) {
  step = method
  return new Promise((resolve, reject) => {
    const id = ++sequence
    pending.set(id, { resolve, reject })
    browser.stdio[3].write(JSON.stringify({ id, method, params, sessionId }) + '\0')
  })
}

async function check(broken, scenario) {
  const { targetId } = await send('Target.createTarget', { url: 'about:blank' })
  const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true })
  const command = (method, params) => send(method, params, sessionId)
  const evaluate = async expression => {
    const { result, exceptionDetails } = await command('Runtime.evaluate', { expression, returnByValue: true })
    assert.ok(!exceptionDetails, result.description)
    return result.value
  }
  const text = id => evaluate(`(() => {
    const node = document.getElementById("${id}")
    const box = node.getBoundingClientRect()
    const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2)
    return node.contains(hit) && node.innerText
  })()`)
  const click = async (id, clickCount = 1) => {
    const { x, y } = await evaluate(`(() => {
      const r = document.getElementById("${id}").getBoundingClientRect()
      return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
    })()`)
    for (const type of ['mousePressed', 'mouseReleased']) {
      await command('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount })
    }
  }
  await command('Network.enable')
  await command('Network.setBlockedURLs', { urls: ['http://*', 'https://*', 'ws://*', 'wss://*'] })
  const navigation = await command('Page.navigate', { url: pathToFileURL(page).href + (broken ? '#broken' : '') })
  assert.ok(!navigation.errorText, navigation.errorText)
  while (!await evaluate('document.readyState === "complete" && location.protocol === "file:"')) {
    await new Promise(resolve => setTimeout(resolve, 20))
  }
  if (scenario === 'duration') {
    assert.equal(await text('duration'), broken ? '00:00' : '00:42')
    await click('play')
    assert.equal(await text('play'), 'Playing')
    assert.equal(await text('duration'), '00:42')
  } else {
    assert.equal(await text('saved'), 'Draft')
    await click('titleInput', 3)
    await command('Input.insertText', { text: 'Revised' })
    assert.equal(await evaluate('document.querySelector("input").value'), 'Revised')
    await click('review')
    assert.equal(await evaluate('document.querySelector("dialog").open'), true)
    await click('close')
    assert.equal(await evaluate('document.querySelector("dialog").open'), false)
    await click('save')
    assert.equal(await text('saved'), broken ? 'Draft' : 'Revised')
  }
  console.log('OK', scenario, broken ? 'reproduced failure' : 'visible result')
  await send('Target.closeTarget', { targetId })
}

const closed = once(browser, 'close').catch(error => {
  step = 'launch (' + error.message + ')'
})
const timer = setTimeout(() => browser.kill('SIGKILL'), 30000)
try {
  await Promise.race([
    closed.then(() => { throw new Error('Chromium exited during ' + step) }),
    (async () => {
      for (const broken of [true, false]) {
        await check(broken, 'duration')
        await check(broken, 'save')
      }
    })()
  ])
} catch (error) {
  console.error(error.code === 'ERR_ASSERTION' ? 'FAILED:' : 'UNVERIFIED:', error.message)
  process.exitCode = 1
} finally {
  try {
    if (browser.pid && browser.exitCode === null && browser.signalCode === null) {
      await Promise.race([closed, send('Browser.close')])
    }
    await closed
  } finally {
    clearTimeout(timer)
    rmSync(home, { recursive: true, maxRetries: 3 })
  }
}
