<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { X, Globe, Trash2, Eye, Sparkles, Cpu, ChevronDown } from 'lucide-vue-next'
import { agentApi } from '@/api/agents'
import { useFeatures } from '@/composables/useFeatures'
import { ApiError } from '@/api/client'
import { ROLE_PRESETS, type RolePreset } from '@/constants/rolePresets'
import HandshakePromptCard from '@/components/agents/HandshakePromptCard.vue'
import MuseDirectSessionSettings from '@/components/agents/MuseDirectSessionSettings.vue'
import type { AgentCreated, AgentOut, AgentTransport, ChannelOut } from '@/types/muse'
import { cleanCookie, useAgentCredentialForm } from './agentCredentialForm'

const props = defineProps<{ open: boolean; editingAgent: AgentOut | null; latestHandshakedAgentId: number | null; activeChannelId?: number | null; channels: ChannelOut[] }>()

const emit = defineEmits<{ (e: 'close'): void; (e: 'saved', msg: string): void; (e: 'openCloudLogin', agent: AgentOut): void }>()

const handle = ref('')
const displayName = ref('')
const role = ref('worker')
const transport = ref<AgentTransport>('muse_direct')
const modelId = ref('gpt-4o-mini')
const systemPrompt = ref('')
const museCookie = ref('')
const museProxyUrl = ref('')
const museSessionId = ref('')
const sessionMode = ref<'side_chat' | 'main' | 'custom'>('side_chat')
const proactiveTarget = ref<'dm' | 'general' | 'selected' | 'off'>('dm')
const proactiveChannelId = ref<number | null>(null)
const features = useFeatures()
const approvalPolicy = ref<'manual' | 'yolo'>('manual')
const showDevModes = ref(false)
const selectedPresetKey = ref('')
const promptPreviewText = ref('')
const previewLoading = ref(false)
const { onCookiePaste, proxyError } = useAgentCredentialForm(museCookie, museProxyUrl)

const submitting = ref(false)
const errorMsg = ref('')
const createdResult = ref<AgentCreated | null>(null)
const HANDLE_RE = /^[a-z0-9][a-z0-9_-]{1,31}$/
function genRandomHandle() {
  handle.value = `muse-${Math.random().toString(36).slice(2, 6)}`
  errorMsg.value = ''
}

function normalizeHandle(raw: string): string {
  return raw.trim().replace(/^@+/, '').replace(/\s+/g, '-').toLowerCase()
}

const isHandshakeDone = computed(
  () => createdResult.value !== null && props.latestHandshakedAgentId === createdResult.value.id,
)

function applyPreset(preset: RolePreset) {
  selectedPresetKey.value = preset.key
  role.value = preset.role
  systemPrompt.value = preset.prompt
  if (!displayName.value.trim()) displayName.value = preset.defaultName
}

async function loadPromptPreview() {
  if (!props.editingAgent) return
  if (promptPreviewText.value) {
    promptPreviewText.value = ''
    return
  }
  previewLoading.value = true
  try {
    const res = await agentApi.promptPreview(props.editingAgent.id, props.activeChannelId || undefined)
    promptPreviewText.value = res.prompt
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '预览提示词失败，请稍后重试'
  } finally {
    previewLoading.value = false
  }
}

async function removeCurrentAgent() {
  if (!props.editingAgent || submitting.value) return
  if (!window.confirm(`确认删除成员 @${props.editingAgent.handle}？`)) return
  submitting.value = true
  try {
    await agentApi.remove(props.editingAgent.id)
    emit('saved', `已移除成员 @${props.editingAgent.handle}`)
    emit('close')
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '删除失败'
  } finally {
    submitting.value = false
  }
}

watch(() => [props.open, props.editingAgent], () => {
  errorMsg.value = ''; createdResult.value = null; showDevModes.value = false; selectedPresetKey.value = ''; promptPreviewText.value = ''
  const a = props.editingAgent
  handle.value = a?.handle ?? ''; displayName.value = a?.display_name ?? ''; role.value = a?.role || 'worker'; systemPrompt.value = a?.system_prompt || ''; transport.value = a?.transport ?? 'muse_direct'; modelId.value = 'gpt-4o-mini'
  museCookie.value = ''; museProxyUrl.value = a?.muse_proxy_url || ''; museSessionId.value = a?.muse_session_id || ''; sessionMode.value = a?.session_mode || 'side_chat'; proactiveTarget.value = a?.proactive_target || 'dm'; proactiveChannelId.value = a?.proactive_channel_id ?? null; approvalPolicy.value = a?.approval_policy ?? 'manual'
})

async function submit() {
  errorMsg.value = ''
  if (proxyError.value) { errorMsg.value = proxyError.value; return }
  submitting.value = true
  try {
    if (props.editingAgent) {
      await agentApi.update(props.editingAgent.id, {
        display_name: displayName.value.trim() || props.editingAgent.display_name,
        role: role.value.trim() || props.editingAgent.role,
        system_prompt: systemPrompt.value.trim(),
        ...(props.editingAgent.transport === 'muse_direct' ? {
          session_mode: sessionMode.value,
          proactive_target: proactiveTarget.value,
          proactive_channel_id: proactiveTarget.value === 'selected' ? proactiveChannelId.value : null,
          muse_session_id: museSessionId.value.trim() || null,
        } : {}),
      })
      if (props.editingAgent.transport === 'muse_direct') {
        const body: Record<string, unknown> = {
          muse_proxy_url: museProxyUrl.value.trim() || null,
          muse_session_id: museSessionId.value.trim() || null,
          session_mode: sessionMode.value,
          proactive_target: proactiveTarget.value,
          proactive_channel_id: proactiveTarget.value === 'selected' ? proactiveChannelId.value : null,
          approval_policy: approvalPolicy.value,
        }
        if (cleanCookie(museCookie.value)) body.muse_cookie = cleanCookie(museCookie.value)
        await agentApi.updateMuseCredentials(props.editingAgent.id, body)
      }
      emit('saved', `已更新 @${props.editingAgent.handle} 的人设提示词与配置`)
      emit('close')
      return
    }

    const rawHandle = handle.value.trim()
    const cleanHandle = rawHandle ? normalizeHandle(rawHandle) : `muse-${Math.random().toString(36).slice(2, 6)}`
    if (!HANDLE_RE.test(cleanHandle)) {
      errorMsg.value = 'Handle 仅支持 2-32 位小写字母、数字、- 和 _（留空可自动生成，中文请填右侧「机器人备注名」）'
      submitting.value = false
      return
    }
    handle.value = cleanHandle
    const payload: Record<string, unknown> = {
      handle: cleanHandle,
      display_name: displayName.value.trim() || cleanHandle,
      role: role.value.trim() || 'worker',
      transport: transport.value,
      system_prompt: systemPrompt.value.trim(),
      capabilities: ['chat', 'coding'],
    }
    if (transport.value === 'hosted') {
      payload.model_id = modelId.value.trim() || 'cn:deepseek-v4-flash'
    } else if (transport.value === 'muse_direct') {
      payload.muse_cookie = cleanCookie(museCookie.value) || null
      payload.muse_proxy_url = museProxyUrl.value.trim() || null
      payload.muse_session_id = museSessionId.value.trim() || null
      payload.session_mode = sessionMode.value
      payload.proactive_target = proactiveTarget.value
      payload.proactive_channel_id = proactiveTarget.value === 'selected' ? proactiveChannelId.value : null
      payload.approval_policy = approvalPolicy.value
    }

    const res = await agentApi.create(payload)
    emit('saved', `已添加成员 @${res.handle}`)
    if (transport.value.startsWith('external_')) createdResult.value = res
    else if (transport.value === 'muse_direct' && !cleanCookie(museCookie.value)) { emit('close'); emit('openCloudLogin', res) }
    else emit('close')
  } catch (err) { errorMsg.value = err instanceof ApiError ? err.message : '操作失败' } finally { submitting.value = false }
}
</script>

<template>
  <div v-if="open" class="fixed inset-0 bg-black/40 backdrop-blur-[2px] flex items-center justify-center p-3 z-50 animate-fade">
    <div class="w-full max-w-lg max-h-[92dvh] rounded-2xl bg-white shadow-2xl border border-[#EAEAEF] flex flex-col overflow-hidden animate-popover">
      <div class="px-5 py-3.5 border-b border-[#F1F1F3] flex items-center justify-between shrink-0">
        <div>
          <h2 class="text-[15px] font-semibold text-[#111113]">{{ editingAgent ? `配置 @${editingAgent.handle}` : createdResult ? '交手接入 · 复制提示词发给 Muse' : '添加 Muse 成员' }}</h2>
          <p class="text-xs text-[#8A8A93] mt-0.5">{{ editingAgent ? '修改人设、旁聊模式、云端重登、独立代理或审批策略' : '支持真 Meta Muse 云端一键登录与站内极速大模型' }}</p>
        </div>
        <button type="button" title="关闭" class="min-h-10 min-w-10 rounded-lg pressable text-[#8A8A93] hover:text-[#111113] hover:bg-[#F4F4F5] flex items-center justify-center" @click="emit('close')"><X class="w-4 h-4" /></button>
      </div>
      <HandshakePromptCard v-if="createdResult" :created="createdResult" :handshake-done="isHandshakeDone" @close="emit('close')" />
      <form v-else class="min-h-0 flex-1 overflow-y-auto p-5 space-y-3 text-xs feishu-scroll" @submit.prevent="submit">
        <div v-if="!editingAgent" class="grid grid-cols-2 gap-3">
          <div class="space-y-1">
            <div class="flex items-center justify-between gap-1">
              <label class="min-w-0 truncate text-[#52525B] font-medium">Handle（用于 @提及）</label>
              <button type="button" class="inline-flex shrink-0 whitespace-nowrap min-h-10 items-center text-[11px] text-[#2563EB] hover:underline sm:min-h-0" @click="genRandomHandle">随机生成</button>
            </div>
            <input v-model="handle" placeholder="留空自动生成，如 muse-2（不可含中文）" class="min-h-10 w-full px-3 py-2 rounded-md border border-[#EAEAEF] focus:outline-none focus:border-[#2563EB]" />
          </div>
          <div class="space-y-1">
            <label class="text-[#52525B] font-medium">机器人备注名</label>
            <input v-model="displayName" required placeholder="如 1号主力 / 研发 Muse" class="min-h-10 w-full px-3 py-2 rounded-md border border-[#EAEAEF] focus:outline-none focus:border-[#2563EB]" />
          </div>
        </div>
        <div v-else class="grid grid-cols-2 gap-3">
          <div class="space-y-1">
            <label class="text-[#52525B] font-medium">机器人备注名</label>
            <input v-model="displayName" required placeholder="如 研发主力 / 吃药提醒管家" class="min-h-10 w-full px-3 py-2 rounded-md border border-[#EAEAEF] focus:outline-none focus:border-[#2563EB]" />
          </div>
          <div class="space-y-1">
            <label class="text-[#52525B] font-medium">角色标签</label>
            <input v-model="role" placeholder="如 developer / ops / assistant" class="min-h-10 w-full px-3 py-2 rounded-md border border-[#EAEAEF] focus:outline-none focus:border-[#2563EB]" />
          </div>
        </div>

        <div v-if="!editingAgent" class="space-y-2">
          <label class="text-[#52525B] font-medium">选择接入方式</label>
          <div class="grid grid-cols-2 gap-2.5">
            <button type="button" class="p-2.5 rounded-lg border text-left transition space-y-1" :class="transport === 'muse_direct' ? 'border-[#2563EB] bg-[#F4F4F5]/70 ring-1 ring-[#18181B]' : 'border-[#EAEAEF] hover:bg-[#F7F7F8]'" @click="transport = 'muse_direct'">
              <div class="flex items-center gap-1.5 font-semibold text-[#111113]"><Sparkles class="w-3.5 h-3.5 text-[#2563EB]" />真 Meta Muse</div>
              <div class="text-[11px] text-[#52525B]">云端一键登录 · 原生审批与任务</div>
            </button>
            <button type="button" class="p-2.5 rounded-lg border text-left transition space-y-1" :class="transport === 'hosted' ? 'border-[#2563EB] bg-[#F4F4F5]/70 ring-1 ring-[#18181B]' : 'border-[#EAEAEF] hover:bg-[#F7F7F8]'" @click="transport = 'hosted'">
              <div class="flex items-center gap-1.5 font-semibold text-[#111113]"><Cpu class="w-3.5 h-3.5 text-[#10B981]" />站内极速模型</div>
              <div class="text-[11px] text-[#52525B]">零登录秒回 · 适合总管/审计</div>
            </button>
          </div>
          <button type="button" class="inline-flex min-h-10 items-center gap-1 text-[11px] text-[#8A8A93] hover:text-[#2563EB] sm:min-h-0" @click="showDevModes = !showDevModes">
            <ChevronDown class="w-3 h-3 transition-transform" :class="{ 'rotate-180': showDevModes }" />
            更多开发者接入（外部交手 Token / MCP 协议）
          </button>
          <div v-if="showDevModes" class="grid grid-cols-2 gap-2 pt-0.5">
            <button type="button" class="min-h-10 px-2.5 py-1.5 rounded-md border text-[11px] sm:min-h-0" :class="transport === 'external_poll' ? 'border-[#2563EB] bg-[#F4F4F5] text-[#2563EB] font-medium' : 'border-[#EAEAEF] text-[#52525B]'" @click="transport = 'external_poll'">外部交手 (Token/Hook)</button>
            <button v-if="features.external_mcp" type="button" class="min-h-10 px-2.5 py-1.5 rounded-md border text-[11px] sm:min-h-0" :class="transport === 'external_mcp' ? 'border-[#2563EB] bg-[#F4F4F5] text-[#2563EB] font-medium' : 'border-[#EAEAEF] text-[#52525B]'" @click="transport = 'external_mcp'">外部 MCP 客户端</button>
          </div>
        </div>

        <template v-if="transport === 'muse_direct'">
          <div v-if="editingAgent" class="p-3 rounded-lg bg-[#F4F4F5] border border-[#D4D4D8] flex items-center justify-between gap-2">
            <div>
              <p class="font-medium text-[#111113]">云端隔离浏览器一键登录</p>
              <p class="text-[11px] text-[#52525B] mt-0.5">独立目录防串号，登录完成自动抓 Cookie 并后台续期</p>
            </div>
            <button type="button" class="inline-flex min-h-10 items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#18181B] hover:bg-[#27272A] text-white font-medium shrink-0 sm:min-h-0" @click="emit('close'); emit('openCloudLogin', editingAgent)">
              <Globe class="w-3.5 h-3.5" />云端登录
            </button>
          </div>
          <div class="space-y-1">
            <label class="text-[#52525B] font-medium">hatch_sess Cookie（{{ editingAgent ? '可选手动热更新' : '留空则在创建后自动弹云端登录窗' }}；粘贴自动清理首尾空白与换行）</label>
            <input v-model="museCookie" type="password" :placeholder="editingAgent ? '留空表示保持现有 Cookie 不变' : '留空将直接弹出云端隔离浏览器登录（免手抄）'" class="min-h-10 w-full px-3 py-2 rounded-md border border-[#EAEAEF] focus:outline-none focus:border-[#2563EB]" @paste="onCookiePaste" />
            <p class="text-[11px] text-[#8A8A93]">步骤：云端隔离浏览器登录 muse.ai → 开发者工具复制 hatch_sess Cookie → 粘贴到此（自动清洗）→ 保存。</p>
          </div>
          <div class="grid grid-cols-2 gap-3">
            <div class="space-y-1">
              <label class="text-[#52525B] font-medium">独立代理（可选，留空直连）</label>
              <input v-model="museProxyUrl" placeholder="留空直连（海外推荐）；国内可填 http://127.0.0.1:7897" class="min-h-10 w-full px-3 py-2 rounded-md border border-[#EAEAEF] focus:outline-none focus:border-[#2563EB]" />
              <p v-if="proxyError" class="text-[11px] text-[#B91C1C]">{{ proxyError }}</p>
            </div>
            <div class="space-y-1">
              <label class="text-[#52525B] font-medium">原生审批策略</label>
              <select v-model="approvalPolicy" class="min-h-10 w-full px-3 py-2 rounded-md border border-[#EAEAEF] bg-white">
                <option value="manual">手动审批（弹飞书审批卡）</option>
                <option v-if="features.yolo" value="yolo">YOLO 自动放行</option>
              </select>
            </div>
          </div>
          <MuseDirectSessionSettings :agent-id="editingAgent?.id ?? null" :channels="channels" v-model:session-mode="sessionMode" v-model:proactive-target="proactiveTarget" v-model:proactive-channel-id="proactiveChannelId" v-model:muse-session-id="museSessionId" />
        </template>

        <div v-else-if="transport === 'hosted'" class="space-y-1">
          <label class="text-[#52525B] font-medium">wb2api 模型 ID</label>
          <input v-model="modelId" placeholder="cn:deepseek-v4-flash / cn:hy4std" class="min-h-10 w-full px-3 py-2 rounded-md border border-[#EAEAEF] focus:outline-none focus:border-[#2563EB]" />
        </div>

        <div class="space-y-1.5">
          <div class="flex items-center justify-between gap-2">
            <label class="text-[#52525B] font-medium">职责 / 人设提示词（点预设一键填充）</label>
            <button v-if="editingAgent" type="button" :disabled="previewLoading" class="inline-flex min-h-10 items-center gap-1 text-[11px] text-[#2563EB] hover:underline sm:min-h-0" @click="loadPromptPreview">
              <Eye class="w-3 h-3" />{{ promptPreviewText ? '收起预览' : '预览实际提示词' }}
            </button>
          </div>
          <div class="flex flex-wrap gap-1.5">
            <button v-for="p in ROLE_PRESETS" :key="p.key" type="button" class="min-h-10 px-2 py-0.5 rounded-full text-[11px] border transition sm:min-h-0" :class="selectedPresetKey === p.key ? 'bg-[#18181B] border-[#2563EB] text-white font-medium shadow-sm' : 'border-[#EAEAEF] bg-[#F4F4F5] text-[#2563EB] hover:bg-[#EAEAEF]'" @click="applyPreset(p)">
              {{ p.label }}
            </button>
          </div>
          <p v-if="selectedPresetKey" class="text-[11px] text-[#B45309]">已填入预设提示词，请点击下方「{{ editingAgent ? '保存并生效' : '创建' }}」按钮后生效</p>
          <textarea v-model="systemPrompt" rows="2" placeholder="留空也会自动注入团队协作守则；点上方预设可一键填充专业角色提示词" class="w-full px-3 py-2 rounded-md border border-[#EAEAEF] focus:outline-none focus:border-[#2563EB] resize-none" />
          <pre v-if="promptPreviewText" class="max-h-32 overflow-y-auto feishu-scroll p-2.5 rounded-md bg-[#F4F4F5] border border-[#E4E4E8] text-[11px] font-mono text-[#52525B] whitespace-pre-wrap">{{ promptPreviewText }}</pre>
        </div>

        <p v-if="errorMsg" class="text-[#EF4444] bg-[#FEF2F2] px-3 py-2 rounded-md">{{ errorMsg }}</p>

        <div class="sticky bottom-0 z-10 -mx-5 -mb-5 flex items-center justify-between gap-2 border-t border-[#F1F1F3] bg-white px-5 py-3">
          <button v-if="editingAgent" type="button" :disabled="submitting" class="inline-flex min-h-10 items-center gap-1 px-2.5 py-1.5 rounded-md text-[#EF4444] hover:bg-[#FEF2F2]" @click="removeCurrentAgent">
            <Trash2 class="w-3.5 h-3.5" />删除成员
          </button>
          <span v-else />
          <div class="flex gap-2">
            <button type="button" class="min-h-10 px-3.5 py-1.5 rounded-md border border-[#EAEAEF] text-[#52525B] hover:bg-[#F4F4F5]" @click="emit('close')">取消</button>
            <button type="submit" :disabled="submitting" class="min-h-10 px-4 py-1.5 rounded-md bg-[#18181B] hover:bg-[#27272A] disabled:opacity-60 text-white font-medium">
              {{ submitting ? '提交中...' : editingAgent ? '保存并生效' : (transport === 'muse_direct' && !cleanCookie(museCookie)) ? '创建并云端登录' : '创建成员' }}
            </button>
          </div>
        </div>
      </form>
    </div>
  </div>
</template>
