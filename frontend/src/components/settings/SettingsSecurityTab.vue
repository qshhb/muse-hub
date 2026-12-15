<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Gauge, KeyRound } from 'lucide-vue-next'
import { authApi } from '@/api/auth'
import { settingsApi } from '@/api/settings'
import { ApiError } from '@/api/client'

const emit = defineEmits<{ (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void }>()
const oldPwd = ref('')
const newPwd = ref('')
const confirmPwd = ref('')
const saving = ref(false)
const threshold = ref(15)
const loadingThreshold = ref(false)
const savingThreshold = ref(false)
const pwdTouched = ref(false)
const pwdSaveError = ref('')
const oldPwdError = computed(() => (pwdTouched.value && !oldPwd.value ? '请输入当前密码' : ''))
const newPwdError = computed(() => {
  if (!newPwd.value) return pwdTouched.value ? '请输入新密码' : ''
  return newPwd.value.trim().length < 12 ? `新密码至少 12 位（当前 ${newPwd.value.trim().length} 位）` : ''
})
const confirmPwdError = computed(() => {
  if (!confirmPwd.value) return pwdTouched.value ? '请再次输入新密码' : ''
  return confirmPwd.value !== newPwd.value ? '两次输入的新密码不一致' : ''
})

async function changePassword() {
  pwdTouched.value = true
  pwdSaveError.value = ''
  if (oldPwdError.value || newPwdError.value || confirmPwdError.value) return
  saving.value = true
  try {
    await authApi.changePassword(oldPwd.value, newPwd.value)
    oldPwd.value = newPwd.value = confirmPwd.value = ''
    pwdTouched.value = false
    emit('toast', { text: '管理员密码已更新，下次登录请使用新密码', tone: 'success' })
  } catch (err) {
    pwdSaveError.value = err instanceof ApiError ? err.message : '修改密码失败'
    emit('toast', { text: pwdSaveError.value, tone: 'error' })
  } finally { saving.value = false }
}

async function loadThreshold() {
  loadingThreshold.value = true
  try {
    const settings = await settingsApi.get()
    threshold.value = settings.quota_yield_threshold ?? 15
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '读取低额度让行阈值失败', tone: 'error' })
  } finally { loadingThreshold.value = false }
}

async function saveThreshold() {
  const value = Number(threshold.value)
  if (!Number.isInteger(value) || value < 0 || value > 50) {
    return emit('toast', { text: '让行阈值需为 0~50 的整数（0 表示关闭）', tone: 'error' })
  }
  savingThreshold.value = true
  try {
    const settings = await settingsApi.updateQuotaYieldThreshold(value)
    threshold.value = settings.quota_yield_threshold ?? value
    emit('toast', { text: '低额度让行阈值已保存', tone: 'success' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '保存让行阈值失败', tone: 'error' })
  } finally { savingThreshold.value = false }
}

onMounted(loadThreshold)
</script>

<template>
  <div class="space-y-3">
    <form class="p-4 rounded-xl border border-[#EAEAEF] bg-[#FAFAFB] space-y-2.5 text-xs" @submit.prevent="changePassword">
      <div class="flex items-center gap-1.5 font-semibold text-[13px] text-[#111113]"><KeyRound class="w-4 h-4 text-[#52525B]" />修改面板管理员密码</div>
      <div class="space-y-1">
        <input v-model="oldPwd" type="password" required placeholder="当前密码" aria-label="当前密码" class="w-full px-3 py-2 rounded-xl border bg-white text-[16px] sm:text-[14px] focus:outline-none focus:border-[#18181B]" :class="oldPwdError ? 'border-[#DC2626]' : 'border-[#EAEAEF]'" @input="pwdTouched = true" />
        <p v-if="oldPwdError" class="text-[11px] text-[#DC2626]">当前密码：{{ oldPwdError }}</p>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
        <div class="space-y-1">
          <input v-model="newPwd" type="password" required minlength="12" placeholder="新密码（至少 12 位）" aria-label="新密码" class="w-full px-3 py-2 rounded-xl border bg-white text-[16px] sm:text-[14px] focus:outline-none focus:border-[#18181B]" :class="newPwdError ? 'border-[#DC2626]' : 'border-[#EAEAEF]'" @input="pwdTouched = true" />
          <p v-if="newPwdError" class="text-[11px] text-[#DC2626]">新密码：{{ newPwdError }}</p>
        </div>
        <div class="space-y-1">
          <input v-model="confirmPwd" type="password" required minlength="12" placeholder="确认新密码" aria-label="确认新密码" class="w-full px-3 py-2 rounded-xl border bg-white text-[16px] sm:text-[14px] focus:outline-none focus:border-[#18181B]" :class="confirmPwdError ? 'border-[#DC2626]' : 'border-[#EAEAEF]'" @input="pwdTouched = true" />
          <p v-if="confirmPwdError" class="text-[11px] text-[#DC2626]">确认新密码：{{ confirmPwdError }}</p>
        </div>
      </div>
      <p v-if="pwdSaveError" class="text-[11px] text-[#DC2626] bg-[#FEF2F2] border border-[#FECACA] px-3 py-2 rounded-lg">修改失败：{{ pwdSaveError }}（输入已保留，可修改后重试）</p>
      <div class="flex justify-end pt-1"><button type="submit" :disabled="saving" class="min-h-[40px] px-3.5 rounded-xl bg-[#18181B] hover:bg-[#27272A] disabled:opacity-50 text-white font-medium">{{ saving ? '修改中...' : '确认修改密码' }}</button></div>
    </form>

    <form class="p-4 rounded-xl border border-[#EAEAEF] bg-[#FAFAFB] space-y-2.5 text-xs" @submit.prevent="saveThreshold">
      <div class="flex items-center gap-1.5 font-semibold text-[13px] text-[#111113]"><Gauge class="w-4 h-4 text-[#52525B]" />低额度让行阈值</div>
      <p class="text-[11px] leading-5 text-[#52525B]">剩余额度低于阈值且没有加油包时，派单评分额外降低 18 分，优先让给高额度成员；0 表示关闭。军团内没有更高额度成员时仍可兜底接单。</p>
      <div class="flex items-center gap-2">
        <input v-model.number="threshold" type="number" min="0" max="50" step="1" :disabled="loadingThreshold || savingThreshold" class="w-24 px-3 py-2 rounded-xl border border-[#EAEAEF] bg-white text-[16px] sm:text-[14px] focus:outline-none focus:border-[#18181B] disabled:opacity-50" />
        <span class="text-[#52525B]">%（0~50）</span>
        <button type="submit" :disabled="loadingThreshold || savingThreshold" class="ml-auto min-h-[40px] px-3.5 rounded-xl bg-[#18181B] hover:bg-[#27272A] disabled:opacity-50 text-white font-medium">{{ savingThreshold ? '保存中...' : '保存阈值' }}</button>
      </div>
    </form>
  </div>
</template>
