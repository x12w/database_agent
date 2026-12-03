const fs = require('node:fs')
const path = require('node:path')
const { execFileSync } = require('node:child_process')
const { version } = require('../package.json')
process.chdir(path.resolve(__dirname, '..'))
const run = (cmd, args) => execFileSync(cmd, args, { stdio: 'inherit' })

if (process.argv.includes('--windows') || process.platform === 'win32') {
  // Only remove files owned by this build on uninstall. User data lives elsewhere.
  const root = 'release/win-unpacked'
  const entries = fs.readdirSync(root, { recursive: true }).sort().reverse()
  const commands = entries.map(name => {
    const action = fs.statSync(path.join(root, name)).isDirectory() ? 'RMDir' : 'Delete'
    return action + ' "$INSTDIR\\' + name.replaceAll('/', '\\').replaceAll('$', '$$$$') + '"'
  })
  fs.writeFileSync('release/remove-files.nsh', commands.join('\n'))
  const prefix = process.platform === 'win32' ? '/' : '-'
  run('makensis', [prefix + 'V2', prefix + 'DVERSION=' + version, 'scripts/windows.nsi'])
} else if (process.platform === 'darwin') {
  const app = process.arch === 'arm64' ? 'release/mac-arm64/dbchat.app' : 'release/mac/dbchat.app'
  const dmg = 'release/dbchat-' + version + '-mac-' + process.arch + '.dmg'
  const stage = fs.mkdtempSync('release/dmg-')
  try {
    run('codesign', ['--verify', '--deep', '--strict', app])
    run('ditto', [app, path.join(stage, 'dbchat.app')])
    fs.symlinkSync('/Applications', path.join(stage, 'Applications'))
    run('hdiutil', ['create', '-ov', '-volname', 'dbchat', '-srcfolder', stage, '-format', 'UDZO', dmg])
    run('hdiutil', ['verify', dmg])
  } finally {
    fs.rmSync(stage, { recursive: true, force: true })
  }
} else {
  run('uv', ['run', '--no-project', '--python', '3.13', 'scripts/archive.py'])
}
