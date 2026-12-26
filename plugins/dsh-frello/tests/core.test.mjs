import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'

import { buildFrelloArgs, createFrelloCore, resolveAllowedDir, validateNodeId } from '../core.mjs'

const FRELLO_BIN = process.env.FRELLO_BIN || 'frello'

test('buildFrelloArgs always places --dir after subcommand', () => {
  const args = buildFrelloArgs('seed', ['Hello', '--task'], '/tmp/demo/.frello')
  assert.deepEqual(args, ['seed', '--dir', '/tmp/demo/.frello', '--json', 'Hello', '--task'])
})

test('resolveAllowedDir blocks path outside allowlist and traversal', () => {
  const allowed = ['/tmp/safe/.frello']
  assert.throws(() => resolveAllowedDir('/etc/.frello', '/tmp/safe/.frello', allowed), /not in allowedDirs/)
  assert.throws(() => resolveAllowedDir('/tmp/safe/.frello/../../etc', '/tmp/safe/.frello', allowed), /not in allowedDirs/)
})

test('validateNodeId blocks flag injection and garbage', () => {
  assert.equal(validateNodeId('i1'), 'i1')
  assert.equal(validateNodeId('t42'), 't42')
  assert.throws(() => validateNodeId('--dir'), /invalid node id/)
  assert.throws(() => validateNodeId('i1; rm -rf /'), /invalid node id/)
  assert.throws(() => validateNodeId(''), /invalid node id/)
})

test('live core lifecycle: health, seed cool/fast, queue separation, archive', async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-frello-test-'))
  const fdir = path.join(tmp, '.frello')
  try {
    execFileSync(FRELLO_BIN, ['init', '--dir', fdir, '--json'], { encoding: 'utf8' })
    const core = createFrelloCore({
      frelloBin: FRELLO_BIN,
      defaultDir: fdir,
      allowedDirs: [fdir],
    })

    const h = await core.health()
    assert.equal(h.status, 200)
    assert.equal(h.body.ok, true)

    // Flag-like title must be rejected before spawning frello
    const bad = await core.seed({ title: '--help' })
    assert.equal(bad.status, 400)

    const badRole = await core.queue({ role: 'admin' })
    assert.equal(badRole.status, 400)

    const badMode = await core.seed({ title: 'Valid title', mode: 'yolo' })
    assert.equal(badMode.status, 400)

    // Symlink pointing outside allowedDirs must be rejected by realpathSync
    const escapeLink = path.join(tmp, 'escape-link')
    fs.symlinkSync('/etc', escapeLink)
    const esc = await core.status(escapeLink)
    assert.equal(esc.status, 403)

    // Leading-dash constraints/reason must not break clap flag parsing
    const cool = await core.seed({
      title: 'Cooling idea from unit test (русский текст)',
      mode: 'cool',
      constraints: '--not-a-flag; ttl=14d',
      budget: 50000,
    })
    assert.equal(cool.status, 200)
    assert.equal(cool.body.state, 'forming')
    assert.ok(cool.body.id)

    const fast = await core.seed({
      title: 'Quick evening task from unit test',
      mode: 'fast',
    })
    assert.equal(fast.status, 200)
    assert.equal(fast.body.state, 'ready')
    assert.ok(fast.body.id)

    const plannerQ = await core.queue({ role: 'planner', limit: 10 })
    assert.equal(plannerQ.status, 200)
    assert.equal(plannerQ.body.count, 1)
    assert.equal(plannerQ.body.items[0].id, cool.body.id)

    const workerQ = await core.queue({ role: 'worker', limit: 10 })
    assert.equal(workerQ.status, 200)
    assert.equal(workerQ.body.count, 1)
    assert.equal(workerQ.body.items[0].id, fast.body.id)

    const arch = await core.archive({ id: cool.body.id, reason: 'ttl_14d_expired' })
    assert.equal(arch.status, 200)
    assert.equal(arch.body.action, 'archived')

    const st = await core.status()
    assert.equal(st.status, 200)
    assert.equal(st.body.ok, true)
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true })
  }
})
