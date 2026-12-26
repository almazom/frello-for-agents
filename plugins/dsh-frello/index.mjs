/**
 * Host half of @almazom/dsh-frello.
 *
 * Mounts exact HTTP routes on the DSH stable web server (same convention as
 * @almazom/dsh-plan-bridge):
 *   GET  /dsh-frello/v1/health
 *   GET  /dsh-frello/v1/status
 *   GET  /dsh-frello/v1/queue?role=planner|worker|verifier&limit=20
 *   POST /dsh-frello/v1/seed    {title, mode:'cool'|'fast', constraints?, budget?}
 *   POST /dsh-frello/v1/archive {id, reason?}
 *
 * @module @almazom/dsh-frello
 */
import fs from 'node:fs'
import { dirname } from 'node:path'

import { createFrelloCore } from './core.mjs'

export const name = '@almazom/dsh-frello'
export const inject = ['webServer', 'connection']

export const HEALTH_PATH = '/dsh-frello/v1/health'
export const STATUS_PATH = '/dsh-frello/v1/status'
export const QUEUE_PATH = '/dsh-frello/v1/queue'
export const SEED_PATH = '/dsh-frello/v1/seed'
export const ARCHIVE_PATH = '/dsh-frello/v1/archive'

const DEFAULTS = {
  enabled: true,
  frelloBin: 'frello',
  defaultDir: '/path/to/your/repo/.frello',
  allowedDirs: ['/path/to/your/repo/.frello'],
  timeoutMs: 10000,
  bodyLimit: 32768,
  maxBuffer: 262144,
  logPath: null,
}

function checkRequestRejection(connection, req) {
  if (typeof connection?.requestRejection === 'function') {
    return connection.requestRejection(req)
  }
  return undefined
}

function replyJson(res, status, payload) {
  const body = JSON.stringify(payload)
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store',
  })
  res.end(body)
}

function readJsonBody(req, limit) {
  return new Promise((resolve, reject) => {
    const chunks = []
    let size = 0
    let overLimit = false
    req.on('data', chunk => {
      if (overLimit) return
      const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk)
      size += buf.length
      if (size > limit) {
        overLimit = true
        chunks.length = 0
        return
      }
      chunks.push(buf)
    })
    req.on('end', () => {
      if (overLimit) {
        const err = new Error('payload too large')
        err.statusCode = 413
        reject(err)
        return
      }
      const body = Buffer.concat(chunks).toString('utf8')
      if (!body.trim()) {
        resolve({})
        return
      }
      try {
        const parsed = JSON.parse(body)
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
          const err = new Error('JSON object body required')
          err.statusCode = 400
          reject(err)
          return
        }
        resolve(parsed)
      } catch {
        const err = new Error('invalid JSON body')
        err.statusCode = 400
        reject(err)
      }
    })
    req.on('error', reject)
  })
}

export function apply(ctx, config) {
  const settings = { ...DEFAULTS, ...(config ?? {}) }
  if (!settings.enabled) return

  let logDirReady = false
  function emit(event, fields = {}) {
    if (!settings.logPath) return
    try {
      if (!logDirReady) {
        fs.mkdirSync(dirname(settings.logPath), { recursive: true })
        logDirReady = true
      }
      const line = JSON.stringify({ ts: new Date().toISOString(), plugin: 'dsh-frello', event, ...fields })
      fs.appendFileSync(settings.logPath, line + '\n', 'utf8')
    } catch {
      // Never break requests on log write failure.
    }
  }

  const core = createFrelloCore(settings)

  function register(routePath, method, handler) {
    ctx.effect(() => ctx.webServer.register({
      path: routePath,
      kind: 'exact',
      handler: async (req, res) => {
        const rej = checkRequestRejection(ctx.connection, req)
        if (rej) {
          const status = typeof rej === 'number' ? rej : (rej.status ?? 403)
          const msg = typeof rej === 'number' ? (rej === 401 ? 'unauthorized' : 'forbidden') : (rej.message ?? 'forbidden')
          replyJson(res, status, { ok: false, error: msg })
          return
        }
        if (req.method !== method) {
          res.setHeader('allow', method)
          replyJson(res, 405, { ok: false, error: `method ${req.method} not allowed` })
          return
        }
        try {
          const url = new URL(req.url || routePath, 'http://127.0.0.1')
          const result = await handler(req, url)
          replyJson(res, result.status, result.body)
        } catch (err) {
          const sc = err?.statusCode || 500
          emit('route_error', { path: routePath, status: sc, error: err?.message || 'error' })
          replyJson(res, sc, { ok: false, error: err?.message || 'internal error' })
        }
      },
    }), `dsh-frello: ${routePath}`)
  }

  register(HEALTH_PATH, 'GET', async (_req, url) => {
    const dir = url.searchParams.get('dir') || undefined
    return core.health(dir)
  })

  register(STATUS_PATH, 'GET', async (_req, url) => {
    const dir = url.searchParams.get('dir') || undefined
    return core.status(dir)
  })

  register(QUEUE_PATH, 'GET', async (_req, url) => {
    const role = url.searchParams.get('role') || 'planner'
    const limit = url.searchParams.get('limit') || '20'
    const dir = url.searchParams.get('dir') || undefined
    return core.queue({ role, limit, dir })
  })

  register(SEED_PATH, 'POST', async req => {
    const body = await readJsonBody(req, settings.bodyLimit)
    const res = await core.seed(body)
    emit('seed', { status: res.status, mode: body.mode || 'cool', id: res.body?.id || null })
    return res
  })

  register(ARCHIVE_PATH, 'POST', async req => {
    const body = await readJsonBody(req, settings.bodyLimit)
    const res = await core.archive(body)
    emit('archive', { status: res.status, id: body.id || null, reason: body.reason || 'ttl_14d_expired' })
    return res
  })

  emit('mounted', { defaultDir: settings.defaultDir, allowedCount: settings.allowedDirs.length })
  console.log(`[dsh-frello] mounted (defaultDir=${settings.defaultDir}, allowed=${settings.allowedDirs.length}, routes=5)`)
}

export default { name, inject, apply }
