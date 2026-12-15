<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { Copy, Check, Lock, ExternalLink, CheckCircle2, RotateCcw, Volume2, Square } from 'lucide-vue-next'
import {
  isAbortError,
  playAudioBlob,
  speakText,
  speechErrorMessage,
  SpeakError,
  type SpeechPlayback,
} from '@/api/voiceAvatarDiag'
import { toggleNativeReaction } from '@/api/realtimeSessions'
import MessageActionBar from '@/components/chat/MessageActionBar.vue'
import MessageAttachmentGrid from '@/components/chat/MessageAttachmentGrid.vue'
import { parseMarkdownBlocks } from '@/utils/markdown'
import type { MessageOut } from '@/types/muse'

const props = defineProps<{ msg: MessageOut }>()

const emit = defineEmits<{
  (e: 'quote', msg: MessageOut): void
  (e: 'pinMemory', msg: MessageOut): void
  (e: 'delete', msgId: number): void
  (e: 'createTask', msg: MessageOut): void
  (e: 'choose', payload: { messageId: number; option: string; widgetId?: string | null }): void
  (e: 'previewImage', url: string): void
  (e: 'previewVideo', payload: { url: string; filename: string }): void
  (e: 'retry', payload: { messageId: number; agentId?: number }): void
}>()

const copiedCodeIdx = ref<number | null>(null)
const isHuman = computed(() => props.msg.sender_type === 'human')
const choices = computed(() => props.msg.meta?.choices || [])
const attachments = computed(() => props.msg.meta?.attachments || [])
const receipt = computed(() => props.msg.meta?.secret_receipt || null)
const card = computed(() => props.msg.meta?.card || null)
const displayContent = computed(() => {
  const raw = props.msg.content || ''
  if (!attachments.value.some((a) => a.kind === 'image' || a.kind === 'video')) return raw
  return raw
    .replace(/[（(]?\s*(?:图片|视频|附件)?文件名(?:是|为|叫)?\s*[：:]?\s*[`「“"]?media-generation-[\w.-]+\.[a-z0-9]+[`」”"]?\s*[）)]?[。，,.!！]*/gi, '')
    .replace(/^\s*[`「“"]?media-generation-[\w.-]+\.[a-z0-9]+[`」”"]?[。,.]?\s*$/gim, '')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
})
const speaking = ref(false)
const speakError = ref('')
let speechPlayback: SpeechPlayback | null = null
let speechAbort: AbortController | null = null
let speakSeq = 0
const canSpeak = computed(
  () => props.msg.sender_type === 'agent' && Boolean(props.msg.sender_id) && displayContent.value.trim().length > 0,
)
const REACTIONS = ['👍', '❤️', '😂', '🎉']
const nativeMessageId = computed(() => String(props.msg.meta?.native_message_id || ''))
const reactions = ref<string[]>([])
const reactingEmoji = ref('')
const reactError = ref('')
let reactSeq = 0

watch(
  () => [props.msg.id, props.msg.meta?.reactions] as const,
  ([id, saved], prev) => {
    reactions.value = Array.isArray(saved) ? [...saved] : []
    if (prev && prev[0] !== id) { reactSeq += 1; reactingEmoji.value = ''; reactError.value = '' }
  },
  { immediate: true },
)
async function react(emoji: string): Promise<void> {
  const agentId = props.msg.sender_id
  const targetId = nativeMessageId.value
  if (!agentId || !targetId || reactingEmoji.value) return
  const seq = ++reactSeq
  reactingEmoji.value = emoji
  reactError.value = ''
  try {
    const res = await toggleNativeReaction(agentId, targetId, emoji)
    if (seq !== reactSeq) return
    const next = Array.isArray(res?.reactions)
      ? res.reactions
      : reactions.value.includes(emoji) ? reactions.value.filter((item) => item !== emoji) : [...reactions.value, emoji]
    reactions.value = next
    if (props.msg.meta) props.msg.meta.reactions = [...next]
  } catch (error) {
    if (seq === reactSeq) reactError.value = error instanceof Error ? error.message : '表情回应失败，请稍后重试'
  } finally {
    if (seq === reactSeq) reactingEmoji.value = ''
  }
}

/** Drop any in-flight request and playback, releasing audio resources. */
function releaseSpeech(): void {
  speechAbort?.abort()
  speechAbort = null
  speechPlayback?.stop()
  speechPlayback = null
  speaking.value = false
}

function stopSpeak(): void {
  speakSeq += 1
  releaseSpeech()
}

async function toggleSpeak(): Promise<void> {
  if (speaking.value) {
    stopSpeak()
    return
  }
  const agentId = props.msg.sender_id
  // A message without native speechability must never borrow another agent's voice.
  if (!canSpeak.value || !agentId) return
  speakError.value = ''
  const seq = ++speakSeq
  const controller = new AbortController()
  speechAbort = controller
  speaking.value = true
  try {
    const blob = await speakText(agentId, displayContent.value.slice(0, 1200), undefined, controller.signal)
    if (seq !== speakSeq || controller.signal.aborted) return
    const playback = playAudioBlob(blob, controller.signal)
    speechPlayback = playback
    await playback.finished
    if (seq !== speakSeq) return
    speechPlayback = null
    speechAbort = null
    speaking.value = false
  } catch (err) {
    if (seq !== speakSeq) return
    releaseSpeech()
    if (isAbortError(err) || (err instanceof SpeakError && err.code === 'cancelled')) return
    speakError.value = speechErrorMessage(err)
  }
}

const TYPING_WINDOW_MS = 4000
const shownContent = ref('')
let typingTimer: number | null = null

function stopTyping() {
  if (typingTimer !== null) window.clearInterval(typingTimer)
  typingTimer = null
  shownContent.value = displayContent.value
}

function startTyping() {
  stopTyping()
  const arrived = Date.parse(props.msg.created_at || '') || 0
  const fresh = !isHuman.value && Date.now() - arrived < TYPING_WINDOW_MS
  if (!fresh || displayContent.value.length < 8) return
  shownContent.value = ''
  typingTimer = window.setInterval(() => {
    const next = shownContent.value.length + 3
    if (next >= displayContent.value.length) {
      stopTyping()
      return
    }
    shownContent.value = displayContent.value.slice(0, next)
  }, 24)
}

const visibleBlocks = computed(() => (shownContent.value ? parseMarkdownBlocks(shownContent.value) : []))

watch(() => [props.msg.id, props.msg.content], startTyping, { immediate: true })
watch(
  () => [props.msg.id, props.msg.channel_id, props.msg.thread_id],
  () => {
    if (speaking.value) stopSpeak()
  },
  { flush: 'sync' },
)
onUnmounted(stopTyping)
onUnmounted(stopSpeak)

async function copyCode(val: string, idx: number) {
  await navigator.clipboard.writeText(val).catch(() => {})
  copiedCodeIdx.value = idx
  window.setTimeout(() => (copiedCodeIdx.value = null), 1500)
}
defineExpose({ toggleSpeak, react })
</script>

<template>
  <div tabindex="0" class="group/msg relative inline-block max-w-[92%] sm:max-w-[82%] space-y-1.5 focus:outline-none" :class="isHuman ? 'text-left' : ''">
    <div
      v-if="msg.msg_type === 'secret_receipt' || receipt"
      class="rounded-2xl border border-[#2A2C34] bg-[#18181B] text-white px-4 py-3 max-w-full sm:max-w-[440px] space-y-1.5 break-words"
    >
      <div class="flex items-center gap-2 text-xs font-medium text-[#A1A1AA]">
        <Lock class="w-3.5 h-3.5 shrink-0" />
        <span>凭证投递回执</span>
        <span class="ml-auto px-1.5 py-0.5 rounded bg-white/10 text-[10px] text-white/75">不落库</span>
      </div>
      <div class="text-[13px] font-medium">
        目标：@{{ receipt?.target_handle || '指定成员' }} · {{ receipt?.label || '敏感凭证' }}
      </div>
      <div v-if="receipt?.masked_account" class="text-xs text-white/70 font-mono break-all leading-relaxed">
        账号：{{ receipt.masked_account }} · 密码/验证码已脱敏销毁
      </div>
      <div v-else class="text-xs text-white/70">{{ msg.content }}</div>
    </div>

    <div
      v-else
      class="rounded-[18px] px-3.5 py-2.5 text-[14px] leading-[1.6] break-words text-pretty space-y-2 max-w-full min-w-0 overflow-hidden"
      :class="
        isHuman
          ? 'rounded-br-[5px] bg-[#18181B] text-white [&_strong]:text-white [&_a]:text-[#93C5FD] [&_code]:bg-white/15 [&_code]:text-white'
          : 'rounded-bl-[5px] bg-[#F5F5F7] text-[#111113] [&_a]:text-[#2563EB]'
      "
    >
      <template v-for="(blk, idx) in visibleBlocks" :key="idx">
        <!-- eslint-disable-next-line vue/no-v-html -->
        <div v-if="blk.kind === 'text'" class="space-y-0.5" v-html="blk.html" />
        <div v-else class="rounded-xl bg-[#141519] text-[#E4E4E7] overflow-hidden border border-black/10 my-1">
          <div class="px-3 py-1.5 bg-[#1C1D22] text-[11px] text-[#9A9AA4] flex items-center justify-between">
            <span class="font-mono">{{ blk.lang }}</span>
            <button type="button" class="inline-flex items-center gap-1 px-1.5 py-0.5 rounded pressable hover:bg-white/10 hover:text-white max-sm:min-h-10" @click="copyCode(blk.content, idx)">
              <Check v-if="copiedCodeIdx === idx" class="w-3 h-3 text-[#10B981]" />
              <Copy v-else class="w-3 h-3" />
              {{ copiedCodeIdx === idx ? '已复制' : '复制' }}
            </button>
          </div>
          <pre class="p-3 text-[12px] font-mono overflow-x-auto feishu-scroll leading-relaxed"><code>{{ blk.content }}</code></pre>
        </div>
      </template>

      <MessageAttachmentGrid :attachments="attachments" @preview-image="emit('previewImage', $event)" @preview-video="emit('previewVideo', $event)" />

      <div v-if="card && (card.title || card.url)" class="rounded-xl border border-[#E4E4E8] bg-white px-3 py-2 text-xs space-y-1">
        <div class="font-medium text-[#111113]">{{ card.title || 'Muse 互动卡片' }}</div>
        <div v-if="card.subtitle" class="text-[#6E6E77]">{{ card.subtitle }}</div>
        <a v-if="card.url" :href="card.url" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 text-[#2563EB] hover:underline">
          <span>打开链接</span><ExternalLink class="w-3 h-3" />
        </a>
      </div>

      <div v-if="msg.meta?.retry_message_id" class="pt-1">
        <button
          type="button"
          class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[#18181B] text-white text-xs font-medium pressable"
          @click="emit('retry', { messageId: msg.meta!.retry_message_id!, agentId: msg.meta?.failed_agent_id })"
        >
          <RotateCcw class="w-3 h-3" />重新生成
        </button>
      </div>
    </div>

    <div v-for="(w, wi) in choices" :key="w.id || wi" class="flex flex-wrap gap-1.5 pt-0.5">
      <button
        v-for="opt in w.options"
        :key="opt"
        :disabled="Boolean(w.selected)"
        class="px-3 py-1.5 rounded-full text-xs font-medium border pressable inline-flex items-center gap-1 max-sm:min-h-9"
        :class="
          w.selected === opt
            ? 'bg-[#18181B] border-[#18181B] text-white'
            : w.selected
              ? 'bg-[#F4F4F5] border-[#ECECEF] text-[#8A8A93] cursor-not-allowed'
              : 'bg-white border-[#E4E4E8] text-[#111113] hover:border-[#18181B]'
        "
        @click="emit('choose', { messageId: msg.id, option: opt, widgetId: w.id })"
      >
        <CheckCircle2 v-if="w.selected === opt" class="w-3.5 h-3.5" />
        <span>{{ opt }}</span>
      </button>
    </div>

    <div class="flex flex-wrap items-center gap-1">
      <button v-if="canSpeak" type="button" class="inline-flex items-center gap-1 h-10 sm:h-7 px-2 rounded-lg text-[11px] text-[#8A8A93] hover:bg-[#F1F1F3] hover:text-[#111113] pressable" :class="speaking ? 'text-[#111113] bg-[#F1F1F3]' : ''" @click="toggleSpeak">
        <Square v-if="speaking" class="w-3 h-3" /><Volume2 v-else class="w-3 h-3" />{{ speaking ? '停止朗读' : '朗读' }}
      </button>
      <template v-if="nativeMessageId && msg.sender_id">
        <button v-for="emoji in REACTIONS" :key="emoji" type="button" :disabled="Boolean(reactingEmoji)" :aria-pressed="reactions.includes(emoji)" class="h-7 px-1.5 rounded-full border text-[12px] leading-none transition pressable inline-flex items-center justify-center" :class="reactions.includes(emoji) ? 'border-[#18181B]/25 bg-[#F1F1F3] text-[#111113] dark:border-white/25 dark:bg-white/10' : 'border-transparent hover:bg-[#F1F1F3] dark:hover:bg-white/10'" :aria-label="`添加回应 ${emoji}`" @click="react(emoji)">{{ emoji }}</button>
      </template>
      <MessageActionBar :msg="msg" :is-human="isHuman" @quote="emit('quote', $event)" @pin-memory="emit('pinMemory', $event)" @delete="emit('delete', $event)" @create-task="emit('createTask', $event)" />
    </div>
    <p v-if="speakError || reactError" class="text-[11px] text-[#DC2626]">{{ speakError || reactError }}</p>
  </div>
</template>
