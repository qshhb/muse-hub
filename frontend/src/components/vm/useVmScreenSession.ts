import { computed, onUnmounted, ref, watch } from 'vue'
import { vmScreenApi } from '@/api/vm-screen'
import { wakeAgentVm } from '@/api/realtimeSessions'
import { ApiError } from '@/api/client'
import type { AgentOut, VmScreenStatusOut } from '@/types/muse'

export type VmToast = { text: string; tone: 'info' | 'success' | 'error' }

/**
 * VM 画面会话：所有请求都带“会话代次 + Agent 身份”双重校验。
 * 切 Agent、关闭、重开都会让代次 +1，晚到的旧响应既不能改画面，也不能改 Toast/loading。
 */
export function useVmScreenSession(options: { agent: () => AgentOut | null; onToast: (toast: VmToast) => void }) {
  const loading = ref(false)
  const busy = ref(false)
  const waking = ref(false)
  const errorMsg = ref('')
  const iframeKey = ref(0)
  const iframeEl = ref<HTMLIFrameElement | null>(null)
  const session = ref<VmScreenStatusOut | null>(null)
  let pollTimer: number | null = null
  let pollBusy = false
  let wakeSeq = 0
  let sessionSeq = 0

  const isUserControl = computed(() => session.value?.control_owner === 'user')
  const recycled = computed(
    () => Boolean(session.value) && session.value?.active === false && !loading.value && !errorMsg.value,
  )

  function clearPoll() {
    if (pollTimer !== null) {
      window.clearInterval(pollTimer)
      pollTimer = null
    }
    pollBusy = false
  }

  function isCurrent(mySeq: number, agentId?: number): boolean {
    return mySeq === sessionSeq && (!agentId || options.agent()?.id === agentId)
  }

  function connectErrorText(err: unknown): string {
    const message = err instanceof Error ? err.message : ''
    if (!(err instanceof ApiError) && /timeout|超时/i.test(message)) {
      return '连接虚拟机超时，请检查网络后重试'
    }
    if (err instanceof ApiError) {
      if (err.status === 401 || err.status === 403) return 'Muse 账号登录已失效，请重新登录该账号后再连接'
      if (err.status === 502 || err.status === 503 || err.status === 504) return '虚拟机网关暂时不可用（502），请稍后重试'
      if (err.status === 408 || /timeout|超时/i.test(err.message)) return '连接虚拟机超时，请检查网络后重试'
      return err.message
    }
    return '无法连接 Muse 虚拟机画面，请重试'
  }

  async function connectVm(taskId?: string, expectedAgentId?: number) {
    const agentId = expectedAgentId ?? options.agent()?.id
    if (!agentId) return
    const mySeq = ++sessionSeq
    clearPoll()
    if (taskId) iframeKey.value += 1
    loading.value = true
    errorMsg.value = ''
    if (!taskId) session.value = null
    try {
      const started = await vmScreenApi.start(agentId, taskId)
      if (!isCurrent(mySeq, agentId)) return
      session.value = started
      iframeKey.value += 1
      pollTimer = window.setInterval(() => void refreshStatus(mySeq, agentId), 5000)
    } catch (err) {
      if (!isCurrent(mySeq, agentId)) return
      errorMsg.value = connectErrorText(err)
    } finally {
      if (isCurrent(mySeq, agentId)) loading.value = false
    }
  }

  async function refreshStatus(mySeq = sessionSeq, agentId = options.agent()?.id) {
    if (!agentId || pollBusy || !session.value?.active) return
    pollBusy = true
    try {
      const status = await vmScreenApi.status(agentId)
      if (!isCurrent(mySeq, agentId) || !session.value?.active) return
      session.value = status
      if (!status.active) clearPoll()
    } catch {
      // 轮询瞬时失败不改变画面状态，下一轮继续
    } finally {
      pollBusy = false
    }
  }

  async function wakeVm() {
    const target = options.agent()
    if (!target || waking.value) return
    const seq = ++wakeSeq
    waking.value = true
    try {
      for (let attempt = 0; attempt <= 3; attempt += 1) {
        if (seq !== wakeSeq) return
        const result = await wakeAgentVm(target.id, attempt)
        if (seq !== wakeSeq) return
        if (result.awake) {
          options.onToast({ text: '虚拟机已唤醒，正在重连画面', tone: 'success' })
          await connectVm(session.value?.task_id || undefined, target.id)
          return
        }
        if (!result.retryable) break
        await new Promise((resolve) => window.setTimeout(resolve, 1200 * (attempt + 1)))
      }
      if (seq === wakeSeq) options.onToast({ text: '唤醒尚未完成，请稍后重试', tone: 'error' })
    } catch (err) {
      if (seq === wakeSeq) {
        options.onToast({ text: err instanceof ApiError ? err.message : '唤醒虚拟机失败', tone: 'error' })
      }
    } finally {
      if (seq === wakeSeq) waking.value = false
    }
  }

  async function onTakeover() {
    const agent = options.agent()
    if (!agent || busy.value) return
    if (!window.confirm(`确认接管 @${agent.handle} 的虚拟机并控制鼠标和键盘？`)) return
    const mySeq = sessionSeq
    busy.value = true
    try {
      const status = await vmScreenApi.takeover(agent.id)
      if (!isCurrent(mySeq, agent.id)) return
      session.value = status
      options.onToast({ text: `已接管 @${agent.handle} 的 VM 浏览器，可直接点击和输入`, tone: 'success' })
    } catch (err) {
      if (!isCurrent(mySeq, agent.id)) return
      options.onToast({ text: err instanceof ApiError ? err.message : '接管失败', tone: 'error' })
    } finally {
      if (isCurrent(mySeq, agent.id)) busy.value = false
    }
  }

  async function onRelease(closeBrowser = false) {
    const agent = options.agent()
    if (!agent || busy.value) return
    const mySeq = sessionSeq
    busy.value = true
    try {
      const status = await vmScreenApi.release(agent.id, closeBrowser)
      if (!isCurrent(mySeq, agent.id)) return
      session.value = status
      if (closeBrowser) {
        clearPoll()
        options.onToast({ text: `已关闭 @${agent.handle} 的 VM 浏览器`, tone: 'info' })
      } else {
        options.onToast({ text: `已将控制权交还给 @${agent.handle}`, tone: 'success' })
      }
    } catch (err) {
      if (!isCurrent(mySeq, agent.id)) return
      options.onToast({ text: err instanceof ApiError ? err.message : '交还失败', tone: 'error' })
    } finally {
      if (isCurrent(mySeq, agent.id)) busy.value = false
    }
  }

  watch(
    () => options.agent()?.id,
    (id) => {
      sessionSeq += 1
      wakeSeq += 1
      waking.value = false
      busy.value = false
      loading.value = false
      errorMsg.value = ''
      clearPoll()
      if (id) connectVm()
      else session.value = null
    },
    { immediate: true },
  )

  onUnmounted(() => {
    sessionSeq += 1
    wakeSeq += 1
    clearPoll()
  })

  return {
    busy,
    connectVm,
    errorMsg,
    iframeEl,
    iframeKey,
    isUserControl,
    loading,
    onRelease,
    onTakeover,
    recycled,
    refreshStatus,
    session,
    wakeVm,
    waking,
  }
}
