import { channelApi } from '@/api/channels'
import { interactionApi } from '@/api/interactions'
import { messageApi } from '@/api/messages'
import { taskApi } from '@/api/tasks'
import { ApiError } from '@/api/client'
import { useWorkspaceStore } from '@/stores/workspace'
import type { MessageOut } from '@/types/muse'

export function useWorkspaceActions() {
  const store = useWorkspaceStore()

  async function onSendMessage(payload: { content: string; mode: 'chat' | 'discuss'; attachmentIds: string[] }) {
    if (!store.activeChannelId) return
    try {
      const sent = await channelApi.postMessage(store.activeChannelId, payload.content, payload.mode, payload.attachmentIds)
      if (!store.messages.some((m) => m.id === sent.id)) store.messages.push(sent)
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '发送失败', 'error')
    }
  }

  async function onStopGenerating(agentId?: number) {
    if (!store.activeChannelId) return
    try {
      await channelApi.stopGenerating(store.activeChannelId, agentId)
      store.pushToast(agentId ? '已停止该成员生成' : '已发送全部停止指令', 'info')
      await store.refreshAll()
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '停止生成失败', 'error')
    }
  }

  async function onClearChannel() {
    if (!store.activeChannel || !window.confirm(`确认清空 ${store.activeChannel.name} 的聊天记录？（长期规则会保留）`)) return
    try {
      await channelApi.clearMessages(store.activeChannel.id, true)
      store.messages = []
      store.pushToast('已清空本频道聊天记录', 'success')
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '清屏失败', 'error')
    }
  }

  async function onDeleteChannel() {
    if (!store.activeChannel || !window.confirm(`确认删除群聊 ${store.activeChannel.name}？`)) return
    try {
      await channelApi.remove(store.activeChannel.id)
      store.activeChannelId = null
      await store.refreshAll()
      store.pushToast('已删除群聊', 'success')
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '删群失败', 'error')
    }
  }

  async function onToggleMute() {
    if (!store.activeChannel) return
    try {
      const res = await channelApi.setMute(store.activeChannel.id, !store.activeChannel.is_muted)
      store.activeChannel.is_muted = res.is_muted
      store.pushToast(res.is_muted ? `已静音并取消 ${res.cancelled_runs} 条排队任务` : '已恢复本频道发言', 'info')
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '静音操作失败', 'error')
    }
  }

  async function onChooseOption(payload: { messageId: number; option: string; widgetId?: string | null }) {
    try {
      const updated = await messageApi.choose(payload.messageId, payload.option, payload.widgetId)
      const idx = store.messages.findIndex((m) => m.id === updated.id)
      if (idx !== -1) store.messages[idx] = updated
      store.pushToast(`已选择：${payload.option}`, 'success')
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '提交选择失败', 'error')
    }
  }

  async function onDeleteMessage(messageId: number) {
    try {
      await messageApi.remove(messageId)
      store.messages = store.messages.filter((m) => m.id !== messageId)
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '删除消息失败', 'error')
    }
  }

  async function onRetryMessage(payload: { messageId: number; agentId?: number }) {
    if (!store.activeChannelId) return
    try {
      await channelApi.retryMessage(store.activeChannelId, payload.messageId, payload.agentId)
      store.pushToast('已重新触发生成', 'info')
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '重试失败', 'error')
    }
  }

  function onSecretSent(msg: MessageOut) {
    if (!store.messages.some((m) => m.id === msg.id)) store.messages.push(msg)
    store.pushToast('已提交凭证投递请求', 'success')
  }

  async function onRespondInteraction(payload: { id: number; action: 'approve' | 'reject' | 'continue' | 'decide'; choice_id?: string; note?: string; pin?: string }) {
    try {
      await interactionApi.respond(payload.id, payload)
      store.pushToast('审批决策已提交并同步给目标智能体', 'success')
      if (store.activeChannelId) await store.loadActiveChannelData(store.activeChannelId)
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '审批提交失败', 'error')
    }
  }

  async function onPinContext(payload: { content: string; kind: 'decision' | 'fact' }) {
    if (!store.activeChannelId) return
    try {
      await channelApi.pinContext(store.activeChannelId, payload.content, payload.kind)
      store.contextBundle = await channelApi.getContext(store.activeChannelId)
      store.pushToast('已钉选到频道 Tier 1 长期记忆', 'success')
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '保存记忆失败', 'error')
    }
  }

  async function onPinMessage(msg: MessageOut) {
    const snippet = msg.content.trim().slice(0, 600)
    if (!snippet) return
    await onPinContext({ content: `[${msg.sender_name}] ${snippet}`, kind: 'decision' })
  }

  async function onDeleteContext(itemId: number) {
    if (!store.activeChannelId) return
    try {
      await channelApi.deleteContext(store.activeChannelId, itemId)
      store.contextBundle = await channelApi.getContext(store.activeChannelId)
      store.pushToast('已删除该条记忆', 'info')
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '删除记忆失败', 'error')
    }
  }

  async function onClearExpiredMuseTasks(items: Array<{ agentId: number; jobId: string }>) {
    if (!items.length) return
    let ok = 0
    for (const it of items) {
      try {
        await taskApi.controlMuseNative(it.agentId, it.jobId, 'delete')
        ok += 1
      } catch {
        // continue cleaning remaining expired tasks
      }
    }
    store.pushToast(`已清理 ${ok} 条已过期原生任务`, 'success')
    await store.loadMuseNativeTasks()
  }

  async function onCancelTask(taskId: number) {
    try {
      await taskApi.update(taskId, { status: 'cancelled' })
      store.pushToast(`已取消任务 #${taskId}`)
      if (store.activeChannelId) await store.loadActiveChannelData(store.activeChannelId)
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '取消失败', 'error')
    }
  }

  async function onReassignTask(payload: { taskId: number; agentId: number }) {
    try {
      await taskApi.update(payload.taskId, { assignee_agent_id: payload.agentId })
      store.pushToast(`任务 #${payload.taskId} 已重新指派`, 'success')
      if (store.activeChannelId) await store.loadActiveChannelData(store.activeChannelId)
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '转派失败', 'error')
    }
  }

  async function onControlMuseTask(payload: { agentId: number; jobId: string; action: 'pause' | 'resume' | 'run' | 'delete' }) {
    try {
      await taskApi.controlMuseNative(payload.agentId, payload.jobId, payload.action)
      store.pushToast('已同步操作到 Meta Muse 虚拟机', 'success')
      await store.loadMuseNativeTasks()
    } catch (err) {
      store.pushToast(err instanceof ApiError ? err.message : '操作 Meta 原生任务失败', 'error')
    }
  }

  async function jumpToPendingApproval() {
    const first = store.pendingInteractions[0]
    if (!first) return store.pushToast('当前没有待处理审批')
    await store.selectChannel(first.channel_id)
  }

  return {
    onSendMessage, onStopGenerating, onClearChannel, onDeleteChannel, onToggleMute,
    onChooseOption, onDeleteMessage, onRetryMessage, onSecretSent, onRespondInteraction,
    onPinContext, onPinMessage, onDeleteContext, onCancelTask, onReassignTask,
    onControlMuseTask, onClearExpiredMuseTasks, jumpToPendingApproval,
  }
}
