import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { ApiError } from '@/api/client'
import { useVmScreenSession, type VmToast } from '@/components/vm/useVmScreenSession'
import type { AgentOut } from '@/types/muse'
import type { VmScreenStatusOut } from '@/types/vm'

const start = vi.fn()
const status = vi.fn()
const takeover = vi.fn()
const release = vi.fn()
const wakeAgentVm = vi.fn()

vi.mock('@/api/vm-screen', () => ({
  vmScreenApi: {
    start: (...args: unknown[]) => start(...args),
    status: (...args: unknown[]) => status(...args),
    takeover: (...args: unknown[]) => takeover(...args),
    release: (...args: unknown[]) => release(...args),
  },
}))
vi.mock('@/api/realtimeSessions', () => ({
  wakeAgentVm: (...args: unknown[]) => wakeAgentVm(...args),
}))

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((res) => {
    resolve = res
  })
  return { promise, resolve }
}

const agent = (id: number) =>
  ({
    id,
    handle: `agent-${id}`,
    display_name: `Agent ${id}`,
    transport: 'muse_direct',
    has_muse_cookie: true,
    status: 'idle',
    role: '',
    avatar: '',
    model: '',
    skills: [],
    connectors: [],
  }) as unknown as AgentOut

const screen = (overrides: Partial<VmScreenStatusOut> = {}): VmScreenStatusOut => ({
  active: true,
  agent_id: 1,
  task_id: 'task-1',
  control_owner: 'agent',
  current_url: 'https://example.test',
  page_title: 'Example',
  width: 1280,
  height: 720,
  vnc_url: 'wss://example.test/screen',
  session_token: 'token',
  ...overrides,
})

type Vm = ReturnType<typeof useVmScreenSession>
type Exposed = {
  session: VmScreenStatusOut | null
  loading: boolean
  busy: boolean
  errorMsg: string
  connectVm: Vm['connectVm']
  refreshStatus: Vm['refreshStatus']
  onTakeover: Vm['onTakeover']
  onRelease: Vm['onRelease']
  wakeVm: Vm['wakeVm']
  toasts: VmToast[]
}

const Harness = defineComponent({
  props: { agent: { type: Object, default: null } },
  setup(props, { expose }) {
    const toasts: VmToast[] = []
    const vm = useVmScreenSession({
      agent: () => props.agent as AgentOut | null,
      onToast: (toast) => toasts.push(toast),
    })
    expose({ ...vm, toasts })
    return () => h('div')
  },
})

function mountHarness(id = 1) {
  const wrapper = mount(Harness, { props: { agent: agent(id) } })
  return { wrapper, exposed: wrapper.vm as unknown as Exposed }
}

let timerSeq = 0
const timers = new Map<number, () => void>()

function tickAll() {
  for (const callback of [...timers.values()]) callback()
}

describe('VM 画面会话时序', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    start.mockReset()
    status.mockReset()
    takeover.mockReset()
    release.mockReset()
    wakeAgentVm.mockReset()
    timers.clear()
    timerSeq = 0
    vi.spyOn(window, 'setInterval').mockImplementation(((callback: () => void) => {
      timerSeq += 1
      timers.set(timerSeq, callback)
      return timerSeq
    }) as unknown as typeof window.setInterval)
    vi.spyOn(window, 'clearInterval').mockImplementation(((id: number) => {
      timers.delete(id)
    }) as unknown as typeof window.clearInterval)
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('A 慢响应期间切到 B，A 的 start 返回不得改变 B 的画面或 Toast', async () => {
    const pendingA = deferred<VmScreenStatusOut>()
    const pendingB = deferred<VmScreenStatusOut>()
    start.mockImplementation((id: number) => (id === 1 ? pendingA.promise : pendingB.promise))

    const { wrapper, exposed } = mountHarness(1)
    await flushPromises()
    await wrapper.setProps({ agent: agent(2) })
    await flushPromises()

    pendingA.resolve(screen({ agent_id: 1, vnc_url: 'wss://a-late/screen' }))
    await flushPromises()
    expect(exposed.session).toBeNull()
    expect(exposed.toasts).toHaveLength(0)

    pendingB.resolve(screen({ agent_id: 2, vnc_url: 'wss://b/screen' }))
    await flushPromises()
    expect(exposed.session?.agent_id).toBe(2)
    expect(exposed.session?.vnc_url).toBe('wss://b/screen')
    expect(exposed.loading).toBe(false)
  })

  it('A→B→A 乱序返回时只认最后一次 A 的响应', async () => {
    const pendingA1 = deferred<VmScreenStatusOut>()
    const pendingB = deferred<VmScreenStatusOut>()
    const pendingA2 = deferred<VmScreenStatusOut>()
    start.mockImplementation((id: number) => {
      if (id === 2) return pendingB.promise
      return start.mock.calls.filter((call) => call[0] === 1).length === 1 ? pendingA1.promise : pendingA2.promise
    })

    const { wrapper, exposed } = mountHarness(1)
    await flushPromises()
    await wrapper.setProps({ agent: agent(2) })
    await flushPromises()
    await wrapper.setProps({ agent: agent(1) })
    await flushPromises()

    pendingA1.resolve(screen({ agent_id: 1, vnc_url: 'wss://a1/screen' }))
    pendingB.resolve(screen({ agent_id: 2, vnc_url: 'wss://b/screen' }))
    await flushPromises()
    expect(exposed.session).toBeNull()

    pendingA2.resolve(screen({ agent_id: 1, vnc_url: 'wss://a2/screen' }))
    await flushPromises()
    expect(exposed.session?.vnc_url).toBe('wss://a2/screen')
  })

  it('切机后旧轮询被终止，旧 status 结果不落到新会话', async () => {
    start.mockImplementation((id: number) =>
      Promise.resolve(screen({ agent_id: id, vnc_url: id === 1 ? 'wss://a/screen' : 'wss://b/screen' })),
    )
    const pendingStatus = deferred<VmScreenStatusOut>()
    status.mockReturnValueOnce(pendingStatus.promise).mockResolvedValue(screen({ agent_id: 2, vnc_url: 'wss://b/screen' }))

    const { wrapper, exposed } = mountHarness(1)
    await flushPromises()
    expect(timers.size).toBe(1)

    tickAll()
    expect(status).toHaveBeenCalledWith(1)

    await wrapper.setProps({ agent: agent(2) })
    await flushPromises()
    expect(timers.size).toBe(1)

    pendingStatus.resolve(screen({ agent_id: 1, vnc_url: 'wss://a-late/screen' }))
    await flushPromises()
    expect(exposed.session?.vnc_url).toBe('wss://b/screen')

    tickAll()
    await flushPromises()
    expect(status.mock.calls.filter((call) => call[0] === 1)).toHaveLength(1)
    expect(status.mock.calls.filter((call) => call[0] === 2)).toHaveLength(1)
  })

  it('点一次重试只保留一组轮询', async () => {
    start.mockResolvedValue(screen())
    status.mockResolvedValue(screen())

    const { exposed } = mountHarness(1)
    await flushPromises()
    await exposed.connectVm()
    await flushPromises()
    expect(timers.size).toBe(1)

    status.mockClear()
    tickAll()
    await flushPromises()
    expect(status).toHaveBeenCalledTimes(1)
  })

  it('关闭再开不重复轮询，关闭后不再唤醒', async () => {
    start.mockResolvedValue(screen())
    status.mockResolvedValue(screen())

    const first = mountHarness(1)
    await flushPromises()
    expect(timers.size).toBe(1)
    first.wrapper.unmount()
    expect(timers.size).toBe(0)

    const pendingWake = deferred<{ awake: boolean; retryable: boolean }>()
    wakeAgentVm.mockReturnValue(pendingWake.promise)
    const reopened = mountHarness(1)
    await flushPromises()
    expect(timers.size).toBe(1)

    const waking = reopened.exposed.wakeVm()
    await flushPromises()
    reopened.wrapper.unmount()
    pendingWake.resolve({ awake: true, retryable: false })
    await waking
    await flushPromises()
    expect(start).toHaveBeenCalledTimes(2)
    expect(reopened.exposed.toasts).toHaveLength(0)
  })

  it('接管请求乱序返回时旧响应不改新会话状态', async () => {
    vi.spyOn(window, 'confirm').mockReturnValueOnce(true)
    start.mockResolvedValue(screen())
    const pendingTakeover = deferred<VmScreenStatusOut>()
    takeover.mockReturnValue(pendingTakeover.promise)

    const { wrapper, exposed } = mountHarness(1)
    await flushPromises()
    const taking = exposed.onTakeover()
    await flushPromises()

    await wrapper.setProps({ agent: agent(2) })
    await flushPromises()
    pendingTakeover.resolve(screen({ agent_id: 1, control_owner: 'user' }))
    await taking
    await flushPromises()

    expect(exposed.session?.vnc_url).toBe('wss://example.test/screen')
    expect(exposed.toasts).toHaveLength(0)
  })

  it('502 / 连接超时 / 账号失效分别走既有错误文案', async () => {
    start.mockRejectedValueOnce(new ApiError('bad gateway', 502)).mockRejectedValueOnce(new Error('connect timeout')).mockRejectedValueOnce(new ApiError('unauthorized', 401))

    const first = mountHarness(1)
    await flushPromises()
    expect(first.exposed.errorMsg).toContain('502')
    first.wrapper.unmount()

    const second = mountHarness(1)
    await flushPromises()
    expect(second.exposed.errorMsg).toContain('超时')
    second.wrapper.unmount()

    const third = mountHarness(1)
    await flushPromises()
    expect(third.exposed.errorMsg).toContain('登录已失效')
  })
})
