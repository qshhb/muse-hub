<!-- 远程浏览器任务面板（只读上下文 + 接管/释放入口）。建议挂载：FleetControlDrawer 的 agent 副栏，props: agentId -->
<template>
  <section class="rounded-xl border border-[#EAEAEF] bg-white p-4">
    <header class="flex items-start justify-between gap-3">
      <div class="min-w-0">
        <h3 class="text-[13px] font-semibold text-[#111113]">远程浏览器</h3>
        <p class="mt-1 text-[12px] text-[#52525B]">{{ summary }}</p>
      </div>
      <div class="flex items-center gap-2">
        <span
          class="rounded-full border px-2 py-1 text-[11px]"
          :class="allowed ? 'border-[#18181B] text-[#111113]' : 'border-[#EAEAEF] text-[#8A8A93]'"
        >
          {{ allowed ? '调试已准入' : '调试未准入' }}
        </span>
        <button
          type="button"
          class="flex h-10 min-w-10 items-center justify-center rounded-lg border border-[#EAEAEF] text-[#52525B] transition-colors hover:border-[#18181B] hover:text-[#111113] disabled:opacity-40"
          aria-label="刷新远程浏览器上下文"
          :disabled="loading"
          @click="load"
        >
          <RefreshCw :size="15" :class="loading ? 'animate-spin' : ''" />
        </button>
      </div>
    </header>

    <p v-if="error" class="mt-3 rounded-lg bg-[#EAEAEF] px-3 py-2 text-[12px] text-[#111113]">{{ error }}</p>
    <p v-else-if="loading && !context" class="mt-3 text-[12px] text-[#8A8A93]">正在读取远程浏览器上下文…</p>
    <div v-else-if="context" class="mt-3 space-y-2">
      <p v-if="!allowed" class="rounded-lg bg-[#EAEAEF] px-3 py-2 text-[11px] text-[#52525B]">
        调试准入未开启（browser.debug_access.get）；接管 / 释放会被服务端拒绝并在此提示。
      </p>
      <p v-if="notice" class="rounded-lg border border-[#EAEAEF] px-3 py-2 text-[12px] text-[#111113]">{{ notice }}</p>
      <p v-if="context.unsupported" class="text-[12px] text-[#8A8A93]">当前 Muse 版本未提供远程浏览器上下文。</p>
      <p v-else-if="!tasks.length" class="text-[12px] text-[#8A8A93]">当前没有活跃的远程浏览器任务。</p>
      <ul v-else class="space-y-2">
        <li v-for="task in tasks" :key="task.task_id" class="rounded-lg border border-[#EAEAEF] p-3">
          <div class="flex items-start justify-between gap-3">
            <div class="min-w-0">
              <p class="truncate text-[12px] font-medium text-[#111113]">{{ task.title || task.task_id }}</p>
              <p class="mt-0.5 truncate text-[11px] text-[#52525B]">{{ taskMeta(task) }}</p>
              <p class="mt-0.5 truncate text-[11px] text-[#8A8A93]">{{ snapshotText(task) }}</p>
            </div>
            <div class="flex shrink-0 flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                class="h-10 min-w-10 rounded-lg bg-[#18181B] px-3 text-[12px] text-[#EAEAEF] transition-opacity hover:opacity-90 disabled:opacity-40"
                aria-label="接管远程浏览器任务"
                :disabled="busyKey !== ''"
                @click="run(task.task_id, 'takeover')"
              >
                接管
              </button>
              <button
                type="button"
                class="h-10 min-w-10 rounded-lg border border-[#EAEAEF] px-3 text-[12px] text-[#52525B] transition-colors hover:border-[#18181B] hover:text-[#111113] disabled:opacity-40"
                aria-label="释放远程浏览器任务"
                :disabled="busyKey !== ''"
                @click="run(task.task_id, 'release')"
              >
                释放
              </button>
              <button
                type="button"
                class="h-10 min-w-10 rounded-lg border border-[#EAEAEF] px-3 text-[12px] text-[#52525B] transition-colors hover:border-[#18181B] hover:text-[#111113] disabled:opacity-40"
                aria-label="停止远程浏览器任务"
                :disabled="busyKey !== ''"
                @click="run(task.task_id, 'stop')"
              >
                停止
              </button>
              <button
                type="button"
                class="h-10 min-w-10 rounded-lg border border-[#EAEAEF] px-3 text-[12px] text-[#52525B] transition-colors hover:border-[#18181B] hover:text-[#111113] disabled:opacity-40"
                aria-label="结束并释放远程浏览器任务"
                :disabled="busyKey !== ''"
                @click="run(task.task_id, 'endAndRelease')"
              >
                结束并释放
              </button>
            </div>
          </div>
        </li>
      </ul>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import {
  browserEndAndRelease,
  browserRelease,
  browserStop,
  browserTakeover,
  fetchBrowserContext,
  type BrowserContextPayload,
  type BrowserTaskRow,
} from '@/api/subagentsBrowser'

type BrowserTaskAction = 'takeover' | 'release' | 'stop' | 'endAndRelease'

const ACTION_NOTICES: Record<BrowserTaskAction, string> = {
  takeover: '已提交接管请求。',
  release: '已提交释放请求。',
  stop: '已提交停止请求。',
  endAndRelease: '已提交结束并释放请求。',
}

const props = defineProps<{ agentId: number }>()

const context = ref<BrowserContextPayload | null>(null)
const loading = ref(false)
const error = ref('')
const notice = ref('')
const busyKey = ref('')
let requestSeq = 0
let runSeq = 0

const tasks = computed<BrowserTaskRow[]>(() => context.value?.tasks ?? [])
const allowed = computed(() => context.value?.debug_access?.allowed === true)

const summary = computed(() => {
  if (error.value) return '读取失败'
  if (!context.value) return loading.value ? '读取中…' : '尚未加载'
  if (context.value.unsupported) return '该 Muse 版本不支持远程浏览器上下文'
  return `活跃任务 ${context.value.active_count} 个 · 只读`
})

async function load(): Promise<void> {
  const current = ++requestSeq
  loading.value = true
  error.value = ''
  try {
    const payload = await fetchBrowserContext(props.agentId)
    if (current !== requestSeq) return
    context.value = payload
  } catch (err) {
    if (current !== requestSeq) return
    context.value = null
    error.value = err instanceof Error ? err.message : '远程浏览器上下文读取失败'
  } finally {
    if (current === requestSeq) loading.value = false
  }
}

async function run(taskId: string, kind: BrowserTaskAction): Promise<void> {
  if (kind === 'takeover' && !window.confirm('确认接管这个远程浏览器任务？')) return
  if (kind === 'stop' || kind === 'endAndRelease') {
    const prompt = kind === 'stop' ? '确认停止该远程浏览器任务？' : '确认结束并释放该远程浏览器任务？'
    if (!window.confirm(prompt)) return
  }
  const agentId = props.agentId
  const seq = ++runSeq
  busyKey.value = `${kind}:${taskId}`
  notice.value = ''
  try {
    if (kind === 'takeover') await browserTakeover(agentId, taskId)
    else if (kind === 'release') await browserRelease(agentId, taskId)
    else if (kind === 'stop') await browserStop(agentId, taskId, true)
    else await browserEndAndRelease(agentId, taskId, true)
    if (seq !== runSeq || props.agentId !== agentId) return
    notice.value = ACTION_NOTICES[kind]
    await load()
  } catch (err) {
    if (seq !== runSeq || props.agentId !== agentId) return
    notice.value = err instanceof Error ? err.message : '操作失败'
  } finally {
    if (seq === runSeq && props.agentId === agentId) busyKey.value = ''
  }
}

function taskMeta(task: BrowserTaskRow): string {
  const owner = task.control_owner || task.owner_kind || ''
  return [task.task_id, task.status || 'unknown', `${task.step_count ?? 0} 步`, owner].filter(Boolean).join(' · ')
}

function snapshotText(task: BrowserTaskRow): string {
  const label = task.activity_title || task.latest_tab?.title || task.current_site?.page_title || ''
  const action = task.activity_action_id || task.latest_action_id || ''
  if (!label) return '暂无动作快照'
  return `快照：${label}${action ? ` (${action})` : ''}`
}

watch(() => props.agentId, () => {
  requestSeq += 1
  runSeq += 1
  context.value = null
  notice.value = ''
  busyKey.value = ''
  error.value = ''
  void load()
})
onMounted(() => void load())
</script>
