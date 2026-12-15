<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { Settings, Wifi, Bell, KeyRound, Terminal, Copy, X } from 'lucide-vue-next'
import { settingsApi } from '@/api/settings'
import { useFeatures } from '@/composables/useFeatures'
import { ApiError } from '@/api/client'
import SettingsWebhookTab from './SettingsWebhookTab.vue'
import SettingsSecurityTab from './SettingsSecurityTab.vue'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void
}>()

type TabKey = 'network' | 'notify' | 'openai' | 'security'
const tab = ref<TabKey>('network')
const features = useFeatures()
const tabs: Array<{ key: TabKey; label: string; icon: typeof Wifi }> = [
  { key: 'network', label: '网络与代理', icon: Wifi },
  { key: 'notify', label: '消息推送', icon: Bell },
  { key: 'openai', label: 'OpenAI 网关', icon: Terminal },
  { key: 'security', label: '安全与密码', icon: KeyRound },
]
const testProxy = ref('')
const savingProxy = ref(false)
const openaiKeyMask = ref('')
const newOpenaiKey = ref('')
const rotatingKey = ref(false)
const checkingNet = ref(false)
const netTargets = ref<Array<{ name: string; ok: boolean; status_code: number | null; latency_ms: number; error: string }>>([])
const apiBaseUrl = typeof window !== 'undefined' ? `${window.location.origin}/v1` : '/v1'
const proxyError = computed(() => {
  const v = testProxy.value.trim()
  if (!v) return ''
  return /^(https?|socks5):\/\/\S+$/i.test(v) ? '' : '代理地址需以 http://、https:// 或 socks5:// 开头'
})

async function saveDefaultProxy() {
  if (proxyError.value) return
  savingProxy.value = true
  try {
    const saved = await settingsApi.update({ default_proxy: testProxy.value.trim() })
    testProxy.value = saved.default_proxy || ''
    emit('toast', { text: testProxy.value ? '全局默认代理已热保存生效' : '已切换为直连（清空默认代理）', tone: 'success' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '保存代理失败', tone: 'error' })
  } finally { savingProxy.value = false }
}
async function rotateOpenaiKey() {
  rotatingKey.value = true
  try {
    const res = await settingsApi.rotateApiKey()
    newOpenaiKey.value = res.openai_api_key
    openaiKeyMask.value = 'sk-muse-***'
    emit('toast', { text: '已生成新的 OpenAI 兼容 API Key（仅展示一次，请立即复制）', tone: 'success' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '生成 Key 失败', tone: 'error' })
  } finally { rotatingKey.value = false }
}
function copyText(text: string) {
  navigator.clipboard?.writeText(text).then(() => emit('toast', { text: '已复制到剪贴板', tone: 'success' })).catch(() => emit('toast', { text: '复制失败，请手动选择', tone: 'error' }))
}
async function runNetworkCheck() {
  checkingNet.value = true
  try {
    const res = await settingsApi.checkNetwork(testProxy.value.trim() || undefined)
    netTargets.value = res.targets || []
    emit('toast', { text: res.ok ? '网络连通正常，可顺畅连接 Meta Muse' : '部分节点不可达，请检查服务器网络或代理配置', tone: res.ok ? 'success' : 'error' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '网络检测失败', tone: 'error' })
  } finally { checkingNet.value = false }
}
async function loadSettings() {
  try {
    const cfg = await settingsApi.get()
    testProxy.value = cfg.default_proxy || ''
    openaiKeyMask.value = cfg.openai_api_key || ''
    newOpenaiKey.value = ''
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '加载系统设置失败', tone: 'error' })
  }
}
function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && props.open) emit('close')
}
watch(() => props.open, (v) => { if (v) { tab.value = 'network'; loadSettings() } })
onMounted(() => window.addEventListener('keydown', onKeydown))
onUnmounted(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div v-if="open" class="fixed inset-0 bg-black/50 backdrop-blur-[2px] flex items-center justify-center p-2.5 z-50 animate-fade" @click.self="emit('close')">
    <div role="dialog" aria-modal="true" aria-label="系统设置" class="w-full max-w-[680px] h-[min(640px,90dvh)] rounded-2xl bg-white shadow-[0_20px_50px_rgba(0,0,0,0.12)] border border-[#EAEAEF] flex flex-col overflow-hidden animate-popover">
      <div class="px-5 py-3.5 border-b border-[#EAEAEF] flex items-center justify-between shrink-0">
        <div class="flex items-center gap-2 font-semibold text-[#111113] text-[15px]"><Settings class="w-4 h-4 text-[#111113]" />系统设置</div>
        <button title="关闭" aria-label="关闭系统设置" class="w-10 h-10 sm:w-8 sm:h-8 rounded-lg bg-[#F4F4F5] hover:bg-[#EAEAEF] text-[#52525B] flex items-center justify-center pressable" @click="emit('close')"><X class="w-4 h-4" /></button>
      </div>

      <div class="flex-1 min-h-0 flex flex-col md:flex-row">
        <nav class="md:w-[150px] shrink-0 border-b md:border-b-0 md:border-r border-[#EAEAEF] bg-[#FAFAFB] p-2 flex md:flex-col gap-1 overflow-x-auto no-scrollbar">
          <button v-for="t in tabs.filter(item => item.key !== 'notify' || features.webhook)" :key="t.key" class="min-h-[40px] px-3 rounded-lg text-left text-xs inline-flex items-center gap-2 whitespace-nowrap pressable" :class="tab === t.key ? 'bg-[#ECECEF] text-[#111113] font-medium' : 'text-[#52525B] hover:bg-[#F4F4F5]'" @click="tab = t.key">
            <component :is="t.icon" class="w-4 h-4 shrink-0" />{{ t.label }}
          </button>
        </nav>

        <div class="flex-1 min-h-0 overflow-y-auto feishu-scroll p-4 space-y-4 text-xs">
          <template v-if="tab === 'network'">
            <section class="p-4 rounded-xl border border-[#EAEAEF] bg-[#FAFAFB] space-y-2.5">
              <div class="flex items-center gap-1.5 font-semibold text-[13px] text-[#111113]"><Wifi class="w-4 h-4 text-[#52525B]" />全局默认代理与网络测速（热生效，无需重启）</div>
              <input v-model="testProxy" type="text" placeholder="留空直连（海外推荐）；国内可填 http://host.docker.internal:7897 或 socks5://..." class="w-full px-3 py-2 rounded-xl border bg-white text-[16px] sm:text-[14px] focus:outline-none focus:border-[#18181B]" :class="proxyError ? 'border-[#DC2626]' : 'border-[#EAEAEF]'" />
              <p v-if="proxyError" class="text-[11px] text-[#DC2626]">{{ proxyError }}</p>
              <div class="flex items-center gap-2">
                <button :disabled="savingProxy || !!proxyError" class="min-h-[40px] px-3 rounded-xl bg-[#18181B] hover:bg-[#27272A] disabled:opacity-50 text-white font-medium" @click="saveDefaultProxy">{{ savingProxy ? '保存...' : '保存代理' }}</button>
                <button :disabled="checkingNet" class="min-h-[40px] px-3 rounded-xl bg-[#F4F4F5] hover:bg-[#EAEAEF] disabled:opacity-50 text-[#111113] font-medium" @click="runNetworkCheck">{{ checkingNet ? '检测...' : '测速' }}</button>
              </div>
              <div v-if="netTargets.length" class="flex flex-wrap gap-2 pt-0.5">
                <span v-for="t in netTargets" :key="t.name" class="px-2.5 py-1 rounded-full text-[11px] font-medium border" :class="t.ok ? 'bg-[#F4F4F5] border-[#EAEAEF] text-[#111113]' : 'bg-[#FEF2F2] border-[#FECACA] text-[#DC2626]'">{{ t.name }} · {{ t.ok ? `HTTP ${t.status_code} · ${t.latency_ms}ms` : `失败 (${t.error || '超时'})` }}</span>
              </div>
            </section>
          </template>

          <template v-else-if="tab === 'openai'">
            <section class="p-4 rounded-xl border border-[#EAEAEF] bg-[#FAFAFB] space-y-2.5">
              <div class="flex items-center justify-between gap-2">
                <span class="flex items-center gap-1.5 font-semibold text-[13px] text-[#111113]"><Terminal class="w-4 h-4 text-[#52525B]" />OpenAI 兼容 API 网关 (/v1)</span>
                <button :disabled="rotatingKey" class="min-h-[36px] px-3 rounded-xl bg-[#18181B] hover:bg-[#27272A] disabled:opacity-50 text-white font-medium text-[11px]" @click="rotateOpenaiKey">{{ rotatingKey ? '生成中...' : openaiKeyMask ? '轮换 API Key' : '生成 API Key' }}</button>
              </div>
              <div class="flex items-center gap-2 rounded-lg border border-[#EAEAEF] bg-white px-2.5 py-2">
                <span class="shrink-0 text-[11px] text-[#52525B]">当前站点 Base URL</span>
                <code class="min-w-0 flex-1 truncate font-mono text-[11px] text-[#111113]">{{ apiBaseUrl }}</code>
                <button class="min-h-[32px] shrink-0 rounded border border-[#EAEAEF] bg-[#F4F4F5] px-2 text-[11px] text-[#111113] hover:border-[#18181B] inline-flex items-center gap-1" @click="copyText(apiBaseUrl)"><Copy class="w-3 h-3" />复制</button>
              </div>
              <p class="text-[11px] text-[#52525B]">供 Cursor / Cherry Studio / OpenClaw 接入：Base URL 填当前站点 <code class="px-1 bg-white rounded border">/v1</code>，模型填 <code class="px-1 bg-white rounded border">muse-pool</code> 或 <code class="px-1 bg-white rounded border">muse:handle</code>。</p>
              <div v-if="newOpenaiKey" class="p-2.5 rounded-lg bg-[#FAFAFB] border border-[#EAEAEF] space-y-1">
                <div class="text-[11px] text-[#111113] font-medium">新密钥仅显示这一次，请立即保存：</div>
                <div class="flex items-center gap-2"><code class="flex-1 truncate font-mono text-[11px] bg-white px-2 py-1 rounded border">{{ newOpenaiKey }}</code><button class="min-h-[36px] px-2 rounded bg-[#18181B] text-white inline-flex items-center gap-1 text-[11px]" @click="copyText(newOpenaiKey)"><Copy class="w-3 h-3" />复制</button></div>
              </div>
              <p v-else-if="openaiKeyMask" class="text-[11px] text-[#111113] bg-[#F4F4F5] border border-[#EAEAEF] px-2.5 py-1 rounded break-all">已启用：{{ openaiKeyMask }}（密文存储）</p>
            </section>
          </template>

          <SettingsWebhookTab v-else-if="tab === 'notify'" @toast="emit('toast', $event)" />
          <SettingsSecurityTab v-else @toast="emit('toast', $event)" />
        </div>
      </div>
    </div>
  </div>
</template>
