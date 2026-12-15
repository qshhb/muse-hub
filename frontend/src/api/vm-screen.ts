import { apiRequest } from './client'
import type {
  VmScreenStatusOut,
} from '@/types/muse'

export const vmScreenApi = {
  start: (agentId: number, taskId?: string) =>
    apiRequest<VmScreenStatusOut>(
      `/api/agents/${agentId}/vm-screen/start${taskId ? `?task_id=${encodeURIComponent(taskId)}` : ''}`,
      { method: 'POST' },
    ),
  status: (agentId: number) =>
    apiRequest<VmScreenStatusOut>(`/api/agents/${agentId}/vm-screen/status`),
  takeover: (agentId: number) =>
    apiRequest<VmScreenStatusOut>(`/api/agents/${agentId}/vm-screen/takeover`, { method: 'POST', body: JSON.stringify({ confirm: true }) }),
  release: (agentId: number, closeBrowser = false) =>
    apiRequest<VmScreenStatusOut>(`/api/agents/${agentId}/vm-screen/release`, {
      method: 'POST',
      body: JSON.stringify({ close_browser: closeBrowser }),
    }),
  clipboard: (agentId: number, text: string) =>
    apiRequest<{ ok: boolean; length: number }>(`/api/agents/${agentId}/vm-screen/clipboard`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    }),
}
