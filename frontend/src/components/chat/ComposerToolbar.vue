<script setup lang="ts">
import { useFeatures } from '@/composables/useFeatures'
import { ref } from 'vue'
import { ArrowUp, AtSign, ClipboardList, ImagePlus, Loader2, Lock, MessageCircle, Plus } from 'lucide-vue-next'
import ComposerSnippetsPopover from './ComposerSnippetsPopover.vue'
import VoiceDictationButton from './VoiceDictationButton.vue'

defineProps<{
  group: boolean
  channelId: number
  agentId: number
  canSend: boolean
  uploading: boolean
  sending?: boolean
}>()

const emit = defineEmits<{
  more: []
  action: [action: 'upload' | 'mention' | 'secret' | 'discuss' | 'task']
  insert: [text: string]
  transcribed: [text: string, origin: { agentId: number; channelId: number }]
  dictationState: [payload: { state: 'idle' | 'requesting' | 'recording' | 'uploading'; seconds: number }]
  error: [message: string]
  send: []
}>()

const voiceRef = ref<InstanceType<typeof VoiceDictationButton> | null>(null)
defineExpose({ cancelDictation: () => voiceRef.value?.resetSession() })

const features = useFeatures()
const desktopTools = [
  { key: 'secret', icon: Lock, label: '凭证' },
  { key: 'discuss', icon: MessageCircle, label: '讨论' },
  { key: 'task', icon: ClipboardList, label: '派任务' },
] as const
</script>

<template>
  <div class="flex items-center gap-0.5 px-2 pb-2 sm:gap-1 sm:px-2.5 sm:pb-2 text-[#6E6E77]" role="group" aria-label="消息工具">
    <div class="flex flex-1 min-w-0 items-center gap-0.5 overflow-x-auto no-scrollbar">
      <button type="button" class="tool flex sm:hidden" aria-label="更多输入工具" @click="emit('more')">
        <Plus />
      </button>
      <button type="button" class="tool flex" title="发送图片或文件" :disabled="uploading" @click="emit('action', 'upload')">
        <Loader2 v-if="uploading" class="animate-spin" />
        <ImagePlus v-else />
        <span class="hidden sm:inline">文件</span>
      </button>
      <button v-if="group" type="button" class="tool flex" title="提及成员" @click="emit('action', 'mention')">
        <AtSign />
      </button>
      <template v-for="tool in desktopTools" :key="tool.key">
        <button v-if="(group || tool.key !== 'discuss') && (tool.key !== 'secret' || features.secret_dispatch)" type="button" class="tool hidden sm:flex" @click="emit('action', tool.key)">
          <component :is="tool.icon" />{{ tool.label }}
        </button>
      </template>
    </div>
    <ComposerSnippetsPopover @insert="emit('insert', $event)" />
    <VoiceDictationButton
      ref="voiceRef"
      v-show="agentId && channelId"
      :agent-id="agentId"
      :channel-id="channelId"
      @transcribed="(text, origin) => emit('transcribed', text, origin)"
      @state-change="emit('dictationState', $event)"
      @error="emit('error', $event)"
    />
    <button
      type="button" aria-label="发送消息" title="发送消息" :disabled="!canSend"
      class="ml-1 flex h-10 w-10 sm:h-8 sm:w-8 shrink-0 items-center justify-center rounded-full pressable bg-[#18181B] text-white hover:bg-[#27272A] disabled:bg-[#D4D4D8] disabled:text-white disabled:cursor-not-allowed"
      @click="emit('send')"
    >
      <Loader2 v-if="sending" class="h-4 w-4 animate-spin" />
      <ArrowUp v-else class="h-4 w-4" :stroke-width="2.25" />
    </button>
  </div>
</template>

<style scoped>
.tool {
  @apply items-center justify-center shrink-0 gap-1 min-w-10 h-10 sm:min-w-8 sm:h-8 sm:px-2 rounded-xl text-[12px] transition-colors;
}
.tool:enabled:is(:hover, :active) { background: rgba(24, 24, 27, 0.06); color: var(--ink-900); }
.tool :deep(svg) { width: 17px; height: 17px; margin: auto; }
@media (min-width: 640px) {
  .tool :deep(svg) { width: 15px; height: 15px; }
}
</style>
