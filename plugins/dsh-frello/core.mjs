/**
 * Dependency-free core for @almazom/dsh-frello.
 *
 * Security invariants:
 *  - Uses execFile (never a shell) so user input cannot inject commands.
 *  - Always places `--dir <path>` AFTER the subcommand (`frello <cmd> --dir <path> --json`).
 *  - Restricts `--dir` to an explicit realpath allowlist; rejects traversal or symlinks escaping it.
 *  - Bounds stdout/stderr buffer and execution timeout.
 *  - Strict validation on nodeId, role, limit, mode, budget, title, constraints, and reason.
 *
 * @module @almazom/dsh-frello/core
 */
import { execFile } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'

const VALID_ROLES = new Set(['planner', 'worker', 'verifier'])
const VALID_MODES = new Set(['cool', 'fast'])
const VALID_NODE_ID_RE = /^[A-Za-z][A-Za-z0-9_-]{0,31}$/

/**
 * Resolve and validate a target `.frello` directory against `allowedDirs`.
 * Throws an Error with `statusCode = 403` when the directory is outside the allowlist.
 */
export function resolveAllowedDir(requestedDir, defaultDir, allowedDirs) {
  const allowed = (Array.isArray(allowedDirs) && allowedDirs.length > 0 ? allowedDirs : [defaultDir])
    .filter(Boolean)
    .map(p => {
      try {
        return fs.realpathSync(path.resolve(String(p)))
      } catch {
        return path.resolve(String(p))
      }
    })

  const rawTarget = requestedDir ? String(requestedDir).trim() : String(defaultDir || '').trim()
  if (!rawTarget) {
    const err = new Error('missing frello dir')
    err.statusCode = 400
    throw err
  }
  const resolved = path.resolve(rawTarget)
  let realTarget = resolved
  try {
    realTarget = fs.realpathSync(resolved)
  } catch {
    realTarget = resolved
  }

  if (!allowed.includes(realTarget)) {
    const err = new Error('frello dir not in allowedDirs')
    err.statusCode = 403
    throw err
  }
  return realTarget
}

/** Validate a frello node id (e.g. `i1`, `t2`). */
export function validateNodeId(nodeId) {
  const clean = String(nodeId ?? '').trim()
  if (!VALID_NODE_ID_RE.test(clean)) {
    const err = new Error('invalid node id')
    err.statusCode = 400
    throw err
  }
  return clean
}

/** Build validated CLI args for a `frello` subcommand (`--dir` strictly after subcommand). */
export function buildFrelloArgs(subcommand, extraArgs, targetDir) {
  return [subcommand, '--dir', targetDir, '--json', ...(extraArgs || [])]
}

/** Create a frello runner bound to config defaults. */
export function createFrelloCore(options = {}) {
  const frelloBin = String(options.frelloBin || process.env.FRELLO_BIN || 'frello')
  const defaultDir = String(options.defaultDir || '.frello')
  const allowedDirs = Array.isArray(options.allowedDirs) && options.allowedDirs.length > 0
    ? options.allowedDirs
    : [defaultDir]
  const timeoutMs = Math.max(1000, Math.min(30000, Number(options.timeoutMs) || 10000))
  const maxBuffer = Math.max(16384, Math.min(2 * 1024 * 1024, Number(options.maxBuffer) || 262144))

  function run(subcommand, extraArgs, requestedDir) {
    let targetDir
    try {
      targetDir = resolveAllowedDir(requestedDir, defaultDir, allowedDirs)
    } catch (err) {
      return Promise.resolve({
        status: err.statusCode || 400,
        body: { ok: false, error: err.message },
      })
    }

    const args = buildFrelloArgs(subcommand, extraArgs, targetDir)
    return new Promise(resolve => {
      execFile(
        frelloBin,
        args,
        { timeout: timeoutMs, maxBuffer, encoding: 'utf8', shell: false },
        (err, stdout, stderr) => {
          const out = String(stdout || '').trim()
          const errOut = String(stderr || '').trim()
          if (err) {
            const isTimeout = Boolean(err.killed && err.signal === 'SIGTERM')
            resolve({
              status: isTimeout ? 504 : 502,
              body: {
                ok: false,
                error: isTimeout
                  ? `frello ${subcommand} timed out`
                  : (errOut || out || err.message || 'frello command failed').slice(0, 400),
              },
            })
            return
          }
          if (!out) {
            resolve({ status: 200, body: { ok: true } })
            return
          }
          try {
            const parsed = JSON.parse(out)
            resolve({ status: 200, body: parsed })
          } catch {
            resolve({ status: 200, body: { ok: true, raw: out.slice(0, 1000) } })
          }
        },
      )
    })
  }

  async function health(requestedDir) {
    const res = await run('doctor', [], requestedDir)
    if (res.status !== 200) return res
    return {
      status: 200,
      body: { ok: true, plugin: '@almazom/dsh-frello', doctor: res.body },
    }
  }

  async function status(requestedDir) {
    const res = await run('status', [], requestedDir)
    if (res.status !== 200) return res
    return {
      status: 200,
      body: {
        ok: true,
        ...(typeof res.body === 'object' && res.body && !Array.isArray(res.body) ? res.body : { data: res.body }),
      },
    }
  }

  async function queue({ role = 'planner', limit = 20, dir } = {}) {
    if (!VALID_ROLES.has(role)) {
      return { status: 400, body: { ok: false, error: `invalid role: ${role}` } }
    }
    const numLimit = Number(limit)
    const safeLimit = Number.isFinite(numLimit) ? Math.max(1, Math.min(100, Math.trunc(numLimit))) : 20
    const res = await run('next', ['--role', role, '--limit', String(safeLimit)], dir)
    if (res.status !== 200) return res
    const items = Array.isArray(res.body) ? res.body : []
    return { status: 200, body: { ok: true, role, count: items.length, items } }
  }

  async function seed({ title, mode = 'cool', constraints = '', budget = 50000, dir } = {}) {
    const cleanTitle = String(title ?? '').trim().slice(0, 220)
    if (!cleanTitle) {
      return { status: 400, body: { ok: false, error: 'title is required' } }
    }
    if (cleanTitle.startsWith('-')) {
      return { status: 400, body: { ok: false, error: 'title must not start with -' } }
    }
    if (!VALID_MODES.has(mode)) {
      return { status: 400, body: { ok: false, error: `invalid mode: ${mode}` } }
    }
    const args = [cleanTitle]
    if (mode === 'fast') {
      args.push('--task')
    } else {
      const cleanConstraints = String(constraints ?? '').replace(/[\x00-\x1f\x7f]+/g, ' ').trim().slice(0, 500)
      const numBudget = Number(budget)
      const safeBudget = Number.isFinite(numBudget) && numBudget > 0
        ? Math.min(2_000_000, Math.trunc(numBudget))
        : 50000
      if (cleanConstraints) {
        args.push(`--constraints=${cleanConstraints}`)
      }
      args.push('--budget', String(safeBudget))
    }
    const res = await run('seed', args, dir)
    if (res.status !== 200) return res
    const data = (typeof res.body === 'object' && res.body && !Array.isArray(res.body)) ? res.body : {}
    return {
      status: 200,
      body: {
        ok: true,
        mode,
        id: data.id || null,
        state: data.state || (mode === 'fast' ? 'ready' : 'forming'),
        similar: Array.isArray(data.similar) ? data.similar : [],
      },
    }
  }

  async function archive({ id, reason = 'ttl_14d_expired', dir } = {}) {
    let cleanId
    try {
      cleanId = validateNodeId(id)
    } catch (err) {
      return { status: err.statusCode || 400, body: { ok: false, error: err.message } }
    }
    const cleanReason = String(reason ?? 'ttl_14d_expired').replace(/[\x00-\x1f\x7f]+/g, ' ').trim().slice(0, 160) || 'ttl_14d_expired'
    const res = await run('abandon', [cleanId, `--reason=${cleanReason}`], dir)
    if (res.status !== 200) return res
    return {
      status: 200,
      body: { ok: true, id: cleanId, action: 'archived', reason: cleanReason, result: res.body },
    }
  }

  return { health, status, queue, seed, archive }
}
