import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import BrowserTaskPane from '@/components/vm/BrowserTaskPane.vue'
import { browserRelease, browserTakeover, fetchBrowserContext } from '@/api/subagentsBrowser'
import type { BrowserContextPayload } from '@/api/subagentsBrowser'

vi.mock('@/api/subagentsBrowser', () => ({
  fetchBrowserContext: vi.fn(),
  browserTakeover: vi.fn(),
  browserRelease: vi.fn(),
}))

const mockContext = vi.mocked(fetchBrowserContext)
const mockTakeover = vi.mocked(browserTakeover)
const mockRelease = vi.mocked(browserRelease)

function makeContext(overrides: Partial<BrowserContextPayload> = {}): BrowserContextPayload {
  return {
    debug_access: { allowed: false, reason: 'permission denied' },
    tasks: [
      {
        task_id: 'browser-task:test-1',
        title: '检查优惠券',
        status: 'Completed',
        step_count: 56,
        control_owner: 'main_agent',
        activity_title: 'Check voucher purchase options',
        activity_action_id: 'act-1',
      },
    ],
    active_count: 1,
    read_only: true,
    unsupported: false,
    ...overrides,
  }
}

async function mountPane(context = makeContext()) {
  mockContext.mockResolvedValue(context)
  const wrapper = mount(BrowserTaskPane, { props: { agentId: 1 } })
  await flushPromises()
  return wrapper
}

describe('BrowserTaskPane', () => {
  afterEach(() => { vi.restoreAllMocks() })
  beforeEach(() => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    mockContext.mockReset()
    mockTakeover.mockReset()
    mockRelease.mockReset()
  })

  it('展示任务、动作快照与未准入标签', async () => {
    const wrapper = await mountPane()
    expect(mockContext).toHaveBeenCalledWith(1)
    expect(wrapper.text()).toContain('检查优惠券')
    expect(wrapper.text()).toContain('调试未准入')
    expect(wrapper.text()).toContain('Check voucher purchase options')
    expect(wrapper.text()).toContain('56 步')
  })

  it('准入开启时显示调试已准入', async () => {
    const wrapper = await mountPane(makeContext({ debug_access: { allowed: true } }))
    expect(wrapper.text()).toContain('调试已准入')
  })

  it('取消确认不会提交接管请求', async () => {
    vi.mocked(window.confirm).mockReturnValueOnce(false)
    const wrapper = await mountPane()
    await wrapper.get('[aria-label="接管远程浏览器任务"]').trigger('click')
    expect(mockTakeover).not.toHaveBeenCalled()
  })

  it('点击接管调用 browserTakeover 并刷新', async () => {
    mockTakeover.mockResolvedValue({ ok: true })
    const wrapper = await mountPane()
    await wrapper.get('[aria-label="接管远程浏览器任务"]').trigger('click')
    await flushPromises()
    expect(mockTakeover).toHaveBeenCalledWith(1, 'browser-task:test-1')
    expect(mockContext).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('已提交接管请求。')
  })

  it('接管 403 时显示服务端错误原文', async () => {
    mockTakeover.mockRejectedValue(new Error('当前 Muse 账号未开通远程浏览器调试权限（403）'))
    const wrapper = await mountPane()
    await wrapper.get('[aria-label="接管远程浏览器任务"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('当前 Muse 账号未开通远程浏览器调试权限（403）')
  })

  it('点击释放调用 browserRelease', async () => {
    mockRelease.mockResolvedValue({ ok: true })
    const wrapper = await mountPane()
    await wrapper.get('[aria-label="释放远程浏览器任务"]').trigger('click')
    await flushPromises()
    expect(mockRelease).toHaveBeenCalledWith(1, 'browser-task:test-1')
  })

  it('没有任务时显示空态', async () => {
    const wrapper = await mountPane(makeContext({ tasks: [], active_count: 0 }))
    expect(wrapper.text()).toContain('当前没有活跃的远程浏览器任务。')
  })

  it('切换 agentId 立即清空旧任务，新请求返回前不显示残留', async () => {
    const wrapper = await mountPane()
    expect(wrapper.text()).toContain('检查优惠券')
    mockContext.mockImplementationOnce(() => new Promise(() => {}))
    await wrapper.setProps({ agentId: 2 })
    await flushPromises()
    expect(wrapper.text()).not.toContain('检查优惠券')
    expect(wrapper.text()).toContain('正在读取远程浏览器上下文')
  })

  it('切换 agentId 后旧接管请求返回不会回写新 Agent 状态', async () => {
    mockTakeover.mockImplementationOnce(() => new Promise(() => {}))
    const wrapper = await mountPane()
    await wrapper.get('[aria-label="接管远程浏览器任务"]').trigger('click')
    mockContext.mockResolvedValueOnce(
      makeContext({ tasks: [{ ...makeContext().tasks[0], task_id: 'browser-task:new', title: '新任务' }] }),
    )
    await wrapper.setProps({ agentId: 2 })
    await flushPromises()
    expect(wrapper.text()).toContain('新任务')
    expect(wrapper.text()).not.toContain('已提交接管请求。')
    expect(wrapper.text()).not.toContain('检查优惠券')
  })
})
