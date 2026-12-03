const test = require('node:test')
const assert = require('node:assert/strict')
const { Engine } = require('../engine.cjs')

test('engine waits for readiness and reaps its child on stop and restart', async () => {
  let exits = 0
  // Ignores stdin EOF on purpose: stop() must fall back to signals.
  const script = `console.log(JSON.stringify({event:'ready',port:12345}));setInterval(()=>{},1000)`
  const engine = new Engine({ command: process.execPath, args: ['-e', script], onExit: () => exits++, gracefulMs: 200 })
  await engine.start()
  assert.equal(engine.origin, 'http://127.0.0.1:12345')
  assert.equal(engine.token.length, 64)
  const first = engine.child.pid
  await engine.stop()
  assert.equal(engine.child, null)
  assert.throws(() => process.kill(first, 0))
  await engine.start()
  await engine.stop()
  assert.equal(exits, 0)
})

test('unexpected child termination rejects startup without raw diagnostics', async () => {
  const engine = new Engine({ command: process.execPath, args: ['-e', 'console.error("secret");process.exit(1)'] })
  await assert.rejects(engine.start(), { message: '本地引擎启动失败，请检查设置文件或重新安装应用' })
  assert.equal(engine.child, null)
})

test('a missing interpreter leaves no live child handle', async () => {
  const engine = new Engine({ command: '/nonexistent/dbchat-python', args: [] })
  await assert.rejects(engine.start(), /无法启动 Python/)
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(engine.child, null)
  await engine.stop()
})

test('stop asks the engine to exit by closing stdin before any signal', async () => {
  // Exits cleanly on stdin EOF, as dbchat.desktop does; a signal would show up as exit signal.
  const script = `console.log(JSON.stringify({event:'ready',port:23456}));process.stdin.resume();process.stdin.on('end',()=>process.exit(0))`
  const engine = new Engine({ command: process.execPath, args: ['-e', script], gracefulMs: 10000 })
  await engine.start()
  const child = engine.child
  const closed = new Promise(resolve => child.once('exit', (code, signal) => resolve({ code, signal })))
  const started = Date.now()
  await engine.stop()
  assert.deepEqual(await closed, { code: 0, signal: null })
  assert.ok(Date.now() - started < 5000, 'graceful stop should not wait for the signal fallback')
})
