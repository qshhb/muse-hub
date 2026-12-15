<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Users, FileText, Flame, RefreshCw, X, Sparkles } from 'lucide-vue-next'
import { workspaceApi } from '@/api/workspace'
import { ApiError } from '@/api/client'
import type { AgentOut } from '@/types/muse'

const props = defineProps<{ open: boolean; agents: AgentOut[] }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void
}>()

const DEFAULT_RULES_MD = `# Muse Hub 全军团公共守则

1. **协同与防死循环**：主人指令优先，回复简洁直接，统一使用北京时间（Asia/Shanghai）。严格分工，不重复认领队友已接手的任务/提醒；队友已确认分工或给出结论时，无需再 @对方寒暄复读。
2. **VM 浏览器与过程旁白**：执行网页检索、浏览器操作、脚本或耗时任务时，主动用简短中文阶段旁白汇报当前进度；若遇到验证码、扫码或登录墙，立即停下提醒主人点「看 VM」接管，不要长时间静默。
3. **文件 / 图片 / 视频产物回传**：生成的截图、图表、录屏视频（mp4/webm）、音频、PDF、表格或压缩包，统一保存到 \`your_files/\` 并随回复作为附件回传；Muse Hub 会自动渲染视频/音频播放器与文件下载卡，超大或特殊格式会自动提供「VM 直连下载卡」。
4. **权限边界与安全红线**：严禁擅自执行支付、转账、下单、改密、注销、删除重要数据或替主人对外公开报名、发帖——即使处于自动放行（YOLO）模式，高危或不可逆操作也必须先停下汇报并等待主人明确批准。
5. **敏感凭证零复述**：收到定向凭证卡中的密码、验证码或 Token 后仅用于当次操作，严禁在任何聊天回复、日志或记忆文件中复述明文。
6. **定时任务与静默边界**：定时巡检或提醒完成后直接回报结果，不刷屏、不打扰无关频道。
`

const activeTab = ref<'USER.md' | 'AGENTS.md'>('USER.md')
const callName = ref('')
const timezone = ref('Asia/Shanghai（北京时间）')
const preference = ref('回复简洁直接，优先给结论与下一步动作')
const userContent = ref('')
const rulesContent = ref(DEFAULT_RULES_MD)
const selectedIds = ref<number[]>([])
const backupBeforeBurn = ref(true)
const loadingSample = ref(false)
const burning = ref(false)
let sampleSeq = 0

const directAgents = computed(() => props.agents.filter((a) => a.transport === 'muse_direct' && a.has_muse_cookie))
const currentContent = computed({
  get: () => (activeTab.value === 'USER.md' ? userContent.value : rulesContent.value),
  set: (v: string) => {
    if (activeTab.value === 'USER.md') userContent.value = v
    else rulesContent.value = v
  },
})

function applyUserTemplate() {
  const name = callName.value.trim() || '主人'
  userContent.value = `# About Your Human\n\n- **Name:** ${name}\n- **What to call them:** ${name}\n- **Timezone:** ${timezone.value.trim() || 'Asia/Shanghai'}\n- **Preferences:** ${preference.value.trim() || '简洁直接，结论先行'}\n`
}

function toggleAgent(id: number) {
  selectedIds.value = selectedIds.value.includes(id)
    ? selectedIds.value.filter((x) => x !== id)
    : [...selectedIds.value, id]
}

async function loadFromFirstVm() {
  const first = directAgents.value[0]
  if (!first || loadingSample.value) return
  const seq = ++sampleSeq
  loadingSample.value = true
  try {
    const res = await workspaceApi.readFiles(first.id)
    if (seq !== sampleSeq) return
    if (res.files?.['USER.md'] && !userContent.value.trim()) userContent.value = res.files['USER.md']
    if (res.files?.['AGENTS.md']?.trim()) rulesContent.value = res.files['AGENTS.md']
    emit('toast', { text: `已从 @${first.handle} 读取当前 VM 档案作为参考`, tone: 'info' })
  } catch (err) {
    if (seq !== sampleSeq) return
    emit('toast', { text: err instanceof ApiError ? err.message : '读取 VM 档案失败', tone: 'error' })
  } finally {
    if (seq === sampleSeq) loadingSample.value = false
  }
}

async function burnFleetFile() {
  if (burning.value || !selectedIds.value.length) return
  if (!currentContent.value.trim()) {
    emit('toast', { text: `请先填写 ${activeTab.value} 内容或点「生成模板」`, tone: 'error' })
    return
  }
  burning.value = true
  try {
    const res = await workspaceApi.syncUserProfile(currentContent.value, {
      target_file: activeTab.value,
      backup_before_burn: backupBeforeBurn.value,
      agent_ids: selectedIds.value,
    })
    const bakNote = res.backups?.length ? `（已自动备份 ${res.backups.length} 份）` : ''
    const failNote = res.failed.length ? `，${res.failed.length} 个失败` : ''
    emit('toast', {
      text: `已将 ${activeTab.value} 烧录至 ${res.synced_agent_ids.length} 个 Muse VM${bakNote}${failNote}`,
      tone: res.failed.length ? 'info' : 'success',
    })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '全军团烧录失败', tone: 'error' })
  } finally {
    burning.value = false
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (!isOpen) return
    selectedIds.value = directAgents.value.map((a) => a.id)
    if (!userContent.value.trim()) applyUserTemplate()
  },
  { immediate: true },
)
</script>

<template>
  <div v-if="open" class="fixed inset-0 bg-black/50 backdrop-blur-[2px] flex items-center justify-center p-0 sm:p-4 z-50 animate-fade" @click.self="emit('close')">
    <div class="w-full max-w-[760px] h-[100dvh] sm:h-[82vh] rounded-none sm:rounded-2xl bg-white shadow-2xl border-0 sm:border border-[#EAEAEF] flex flex-col overflow-hidden animate-popover">
      <div class="px-4 py-3 border-b border-[#F1F1F3] flex items-center justify-between gap-3 shrink-0">
        <div class="flex items-center gap-2.5 min-w-0">
          <div class="w-8 h-8 rounded-lg bg-[#F4F4F5] text-[#2563EB] flex items-center justify-center shrink-0"><Users class="w-4 h-4" /></div>
          <div class="min-w-0">
            <h2 class="text-[14px] font-semibold text-[#111113]">全军团统一档案烧录</h2>
            <p class="text-[11px] text-[#8A8A93] truncate">一处维护主人称呼 (USER.md) 与公共守则 (AGENTS.md)，一键同步全部 Muse，告别逐个写提示词</p>
          </div>
        </div>
        <button title="关闭" class="h-10 w-10 rounded-lg bg-[#F4F4F5] hover:bg-[#E5E6EB] text-[#52525B] flex items-center justify-center shrink-0 pressable" @click="emit('close')"><X class="w-4 h-4" /></button>
      </div>

      <div class="px-4 py-2 border-b border-[#F1F1F3] bg-[#F7F7F8] flex items-center justify-between gap-2 flex-wrap text-xs shrink-0">
        <div class="flex items-center gap-1.5">
          <button class="min-h-10 px-3 py-1.5 rounded-md font-medium inline-flex items-center gap-1" :class="activeTab === 'USER.md' ? 'bg-[#18181B] text-white' : 'bg-white border border-[#EAEAEF] text-[#52525B]'" @click="activeTab = 'USER.md'">
            <Users class="w-3.5 h-3.5" />统一主人称呼 (USER.md)
          </button>
          <button class="min-h-10 px-3 py-1.5 rounded-md font-medium inline-flex items-center gap-1" :class="activeTab === 'AGENTS.md' ? 'bg-[#18181B] text-white' : 'bg-white border border-[#EAEAEF] text-[#52525B]'" @click="activeTab = 'AGENTS.md'">
            <FileText class="w-3.5 h-3.5" />全军团公共守则 (AGENTS.md)
          </button>
        </div>
        <button :disabled="loadingSample || !directAgents.length" class="min-h-10 px-2.5 py-1 rounded text-[#2563EB] hover:bg-[#F4F4F5] disabled:opacity-40 inline-flex items-center gap-1" @click="loadFromFirstVm">
          <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': loadingSample }" />从首位 Muse 读取参考
        </button>
      </div>

      <div v-if="activeTab === 'USER.md'" class="px-4 py-2.5 border-b border-[#F1F1F3] bg-[#F7F7F8] flex flex-wrap items-center gap-2 text-xs shrink-0">
        <input v-model="callName" type="text" placeholder="希望怎么称呼我（如：老板 / 昵称）" class="min-h-10 w-44 px-2.5 py-1.5 rounded-md border border-[#EAEAEF] bg-white focus:outline-none focus:border-[#2563EB]" />
        <input v-model="timezone" type="text" placeholder="时区" class="min-h-10 w-44 px-2.5 py-1.5 rounded-md border border-[#EAEAEF] bg-white focus:outline-none focus:border-[#2563EB]" />
        <input v-model="preference" type="text" placeholder="沟通偏好" class="min-h-10 flex-1 min-w-[160px] px-2.5 py-1.5 rounded-md border border-[#EAEAEF] bg-white focus:outline-none focus:border-[#2563EB]" />
        <button type="button" class="min-h-10 px-2.5 py-1.5 rounded-md bg-[#F4F4F5] hover:bg-[#EAEAEF] text-[#2563EB] font-medium inline-flex items-center gap-1 shrink-0" @click="applyUserTemplate">
          <Sparkles class="w-3.5 h-3.5" />填入模板
        </button>
      </div>

      <textarea
        v-model="currentContent"
        class="flex-1 w-full p-4 font-mono text-[13px] leading-relaxed text-[#111113] bg-white focus:outline-none resize-none feishu-scroll"
        :placeholder="`编辑要烧录到所有 Muse 虚拟机根目录的 ${activeTab} 内容...`"
      />

      <div class="px-4 py-3 border-t border-[#F1F1F3] bg-[#F7F7F8] space-y-2.5 text-xs shrink-0">
        <div class="flex items-center gap-1.5 flex-wrap">
          <span class="text-[#52525B] shrink-0 tabular-nums">目标 Muse（{{ selectedIds.length }}/{{ directAgents.length }}）：</span>
          <span v-if="!directAgents.length" class="text-[#8A8A93]">暂无已登录的直连 Muse</span>
          <button
            v-for="a in directAgents"
            :key="a.id"
            type="button"
            class="min-h-10 px-3 py-0.5 rounded-full border transition"
            :class="selectedIds.includes(a.id) ? 'bg-[#F4F4F5] border-[#2563EB] text-[#2563EB] font-medium' : 'bg-white border-[#EAEAEF] text-[#8A8A93]'"
            @click="toggleAgent(a.id)"
          >
            @{{ a.handle }}
          </button>
        </div>
        <div class="flex items-center justify-between gap-2 flex-wrap">
          <label class="inline-flex items-center gap-1.5 text-[#52525B] cursor-pointer select-none">
            <input v-model="backupBeforeBurn" type="checkbox" class="rounded accent-[#18181B]" />
            <span>烧录前自动备份各 VM 原文件（存至 your_files/backups/）</span>
          </label>
          <button
            :disabled="burning || !selectedIds.length"
            class="min-h-10 px-4 py-1.5 rounded-lg bg-[#18181B] hover:bg-[#27272A] disabled:opacity-50 text-white font-medium inline-flex items-center gap-1.5 shadow-sm tabular-nums"
            @click="burnFleetFile"
          >
            <Flame class="w-3.5 h-3.5" />{{ burning ? '烧录中...' : `一键烧录 ${activeTab} (${selectedIds.length})` }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
