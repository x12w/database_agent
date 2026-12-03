const { build, Platform, Arch } = require('electron-builder')
const { execFileSync } = require('node:child_process')
const fs = require('node:fs')
const path = require('node:path')
const { productName } = require('../package.json').build
process.chdir(path.resolve(__dirname, '..'))
const windows = process.argv.includes('--windows') || process.platform === 'win32'
const platform = windows ? Platform.WINDOWS : Platform.current()
const arch = windows ? Arch.x64 : Arch[process.arch]
const target = fs.readFileSync('runtime/platform.txt', 'utf8').split(' ')
const machines = windows ? ['x64'] : [process.arch, process.arch === 'x64' ? 'x86_64' : 'aarch64']
if (target[0] !== (windows ? 'win32' : process.platform) || !machines.includes(target[1]))
  throw Error('Run prepare:runtime for the target platform first')
const config = {}
if (process.env.DBCHAT_ELECTRON_DIST) config.electronDist = path.resolve(process.env.DBCHAT_ELECTRON_DIST)
if (windows && process.platform !== 'win32') config.win = { signAndEditExecutable: false }
build({ targets: platform.createTarget('dir', arch), config, publish: 'never' }).then(() => {
  const mac = !windows && process.platform === 'darwin'
  const app = path.join('release', process.arch === 'arm64' ? 'mac-arm64' : 'mac', productName + '.app')
  const resources = mac ? path.join(app, 'Contents/Resources')
    : windows ? 'release/win-unpacked/resources' : 'release/linux-unpacked/resources'
  fs.rmSync(path.join(resources, 'default_app.asar'), { force: true })
  execFileSync('uv', ['run', '--no-project', '--python', '3.13', 'scripts/check_release.py', resources], { stdio: 'inherit' })
  if (mac) {
    execFileSync('codesign', ['--force', '--deep', '--sign', '-', app], { stdio: 'inherit' })
    execFileSync('codesign', ['--verify', '--deep', '--strict', app], { stdio: 'inherit' })
  }
}).catch(error => { console.error(error); process.exitCode = 1 })
