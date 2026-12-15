// API 层：子代理实时态 / 远程浏览器任务 / Noise 长流（挂载点：SubagentsStatusPane.vue、BrowserTaskPane.vue）
import { ApiError, apiRequest, getStoredToken } from './client'

export type NoiseDomain = 'activity' | 'tasks' | 'computer'
export type NoiseStreamStatus = 'connecting' | 'open' | 'reconnecting' | 'closed'

export interface SubagentRow {
  agent_id: string
  parent_task_id?: string | null
  parent_agent_id?: string | null
  depth?: number | null
  created_at?: string | number | null
  completed_at?: string | number | null
  seen_at?: string | number | null
  status?: string | null
  final_response?: string | null
  prompt?: string | null
}

export interface SubagentPayload {
  active: SubagentRow[]
  active_count: number
  limit: number
  recent: SubagentRow[]
  recent_count: number
  scope?: string
  unsupported: boolean
}

export interface BrowserDebugAccess {
  allowed: boolean
  reason?: string
  raw?: Record<string, unknown> | null
}

export interface BrowserTaskRow {
  task_id: string
  browser_task_id?: string
  title?: string | null
  status?: string | null
  display_state?: string | null
  control_owner?: string | null
  owner_kind?: string | null
  step_count?: number | null
  activity_title?: string | null
  activity_action_id?: string | null
  latest_action_id?: string | null
  updated_at_ms?: number | null
  preview_available?: boolean
  current_site?: { domain?: string; page_title?: string; url?: string } | null
  latest_tab?: { title?: string; url?: string } | null
  latest_screenshot?: { url?: string; width?: number; height?: number } | null
}

export interface BrowserContextPayload {
  debug_access: BrowserDebugAccess
  tasks: BrowserTaskRow[]
  active_count: number
  default_desktop_image?: { url?: string; width?: number; height?: number } | null
  read_only: boolean
  unsupported: boolean
}

export interface BrowserClipboardPayload {
  action: 'copy' | 'paste'
  text?: string
  expected_takeover_id?: string
  operation_id?: string
}

export interface NoiseStreamFrame {
  type: 'open' | 'event' | 'heartbeat' | 'error' | 'closed' | 'unknown'
  domain?: string
  event?: string
  seq?: number | null
  ts_ms?: number | null
  payload?: unknown
  message?: string
  error_type?: string
  method?: string
  reason?: string
  reconnect_after_ms?: number
}

export interface NoiseStreamOptions {
  onEvent?: (frame: NoiseStreamFrame) => void
  onStatus?: (status: NoiseStreamStatus) => void
  onError?: (message: string) => void
  maxReconnects?: number
  reconnectDelayMs?: number
  maxSeconds?: number
}

export interface NoiseStreamHandle {
  close: () => void
  isClosed: () => boolean
}

export function fetchSubagents(agentId: number, limit = 20): Promise<SubagentPayload> {
  return apiRequest<SubagentPayload>(`/api/agents/${agentId}/subagents?limit=${limit}`)
}

export function fetchBrowserContext(agentId: number): Promise<BrowserContextPayload> {
  return apiRequest<BrowserContextPayload>(`/api/agents/${agentId}/browser-tasks/context`)
}

export function fetchBrowserTask(agentId: number, taskId: string): Promise<BrowserTaskRow> {
  return apiRequest<BrowserTaskRow>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}`,
  )
}

export function browserLease(agentId: number, taskId: string): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/lease`,
    { method: 'POST' },
  )
}

export function browserTakeover(agentId: number, taskId: string): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/takeover`,
    { method: 'POST', body: JSON.stringify({ confirm: true }) },
  )
}

export function browserRelease(agentId: number, taskId: string): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/release`,
    { method: 'POST' },
  )
}

export function browserClipboard(
  agentId: number,
  taskId: string,
  payload: BrowserClipboardPayload,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/clipboard`,
    { method: 'POST', body: JSON.stringify(payload) },
  )
}

export function browserViewer(
  agentId: number,
  taskId: string,
  payload: Record<string, unknown>,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/viewer`,
    { method: 'PATCH', body: JSON.stringify(payload) },
  )
}

export function browserStop(
  agentId: number,
  taskId: string,
  confirm: boolean,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/stop`,
    { method: 'POST', body: JSON.stringify({ confirm }) },
  )
}

export function browserEndAndRelease(
  agentId: number,
  taskId: string,
  confirm: boolean,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/end-and-release`,
    { method: 'POST', body: JSON.stringify({ confirm }) },
  )
}

export function browserClipboardReadiness(
  agentId: number,
  taskId: string,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/clipboard/readiness`,
    { method: 'POST' },
  )
}

export function browserHeartbeat(
  agentId: number,
  taskId: string,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/heartbeat`,
    { method: 'POST' },
  )
}

export function browserPresent(
  agentId: number,
  taskId: string,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/present`,
    { method: 'POST' },
  )
}

export function browserClose(
  agentId: number,
  taskId: string,
  confirm: boolean,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/close`,
    { method: 'POST', body: JSON.stringify({ confirm }) },
  )
}

export function browserRefreshEnvironment(
  agentId: number,
  taskId: string,
  confirm: boolean,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/api/agents/${agentId}/browser-tasks/${encodeURIComponent(taskId)}/refresh-environment`,
    { method: 'POST', body: JSON.stringify({ confirm }) },
  )
}

function parseNoiseFrames(chunk: string): NoiseStreamFrame[] {
  const frames: NoiseStreamFrame[] = []
  for (const line of chunk.split('\n')) {
    const text = line.trim()
    if (!text.startsWith('data:')) continue
    try {
      frames.push(JSON.parse(text.slice(5).trim()) as NoiseStreamFrame)
    } catch {
      /* 忽略无法解析的心跳/调试帧，保持连接 */
    }
  }
  return frames
}

/**
 * 打开一条可自愈的 Noise 长流（fetch + ReadableStream，因为 EventSource 不能带 Authorization）。
 * 服务端每条流最多 maxSeconds 秒，closed 帧的 reconnect_after_ms 决定重连延迟。
 */
export function openAgentNoiseStream(
  agentId: number,
  domain: NoiseDomain,
  options: NoiseStreamOptions = {},
): NoiseStreamHandle {
  const controller = new AbortController()
  const maxReconnects = options.maxReconnects ?? 5
  const baseDelay = options.reconnectDelayMs ?? 1500
  const maxSeconds = options.maxSeconds ?? 50
  let closed = false
  let attempt = 0

  const setStatus = (value: NoiseStreamStatus): void => {
    if (!closed) options.onStatus?.(value)
  }

  function close(): void {
    if (closed) return
    closed = true
    controller.abort()
    options.onStatus?.('closed')
  }

  function sleep(ms: number): Promise<void> {
    return new Promise((resolve) => {
      if (closed) return resolve()
      const timer = window.setTimeout(done, Math.min(ms, 30000))
      function done() {
        window.clearTimeout(timer)
        controller.signal.removeEventListener('abort', done)
        resolve()
      }
      controller.signal.addEventListener('abort', done, { once: true })
    })
  }

  async function consume(): Promise<number> {
    const headers: Record<string, string> = { Accept: 'text/event-stream' }
    const token = getStoredToken()
    if (token) headers.Authorization = `Bearer ${token}`
    const url = `/api/agents/${agentId}/stream/${domain}?max_seconds=${maxSeconds}`
    const response = await fetch(url, { headers, signal: controller.signal, cache: 'no-store' })
    if (response.status === 401) throw new ApiError('登录状态已过期，请重新登录', 401)
    if (!response.ok) throw new ApiError(`Noise 长流建立失败 (${response.status})`, response.status)
    if (!response.body) throw new ApiError('当前浏览器不支持流式响应', 0)

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let reconnectAfter = baseDelay
    try {
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        let cut = buffer.indexOf('\n\n')
        while (cut >= 0) {
          for (const frame of parseNoiseFrames(buffer.slice(0, cut))) {
            if (frame.type === 'open') {
              attempt = 0
              setStatus('open')
            } else if (frame.type === 'closed') {
              reconnectAfter = frame.reconnect_after_ms || baseDelay
            } else if (frame.type === 'error') {
              options.onError?.(frame.message || 'Noise 长流错误')
            }
            options.onEvent?.(frame)
          }
          buffer = buffer.slice(cut + 2)
          cut = buffer.indexOf('\n\n')
        }
      }
    } finally {
      reader.releaseLock()
    }
    return reconnectAfter
  }

  async function run(): Promise<void> {
    while (!closed) {
      setStatus(attempt ? 'reconnecting' : 'connecting')
      try {
        const delay = await consume()
        if (closed) return
        attempt += 1
        if (attempt > maxReconnects) return close()
        await sleep(delay)
      } catch (error) {
        if (closed) return
        options.onError?.(error instanceof Error ? error.message : 'Noise 长流连接中断')
        attempt += 1
        if (attempt > maxReconnects) return close()
        await sleep(baseDelay * 2 ** Math.max(0, attempt - 1))
      }
    }
  }

  void run()
  return { close, isClosed: () => closed }
}
