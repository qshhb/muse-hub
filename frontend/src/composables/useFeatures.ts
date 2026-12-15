import { computed, inject, type ComputedRef, type InjectionKey } from 'vue'
import type { Features } from '@/types/auth'

export const featuresKey: InjectionKey<ComputedRef<Features>> = Symbol('features')

export function useFeatures() {
  return inject(featuresKey, computed<Features>(() => ({})))
}
