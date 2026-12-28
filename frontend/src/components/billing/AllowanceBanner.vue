<script setup lang="ts">
import { computed } from 'vue'
import { PURCHASE_LABELS, planLocation, useBillingStore } from '@/stores/billing'

interface Props {
  projectId: number
  /** Only the owner can buy a pass. */
  canBuy: boolean
}

const props = defineProps<Props>()
const billing = useBillingStore()

/** From this share of the allowance on, the owner is told that it is running out. */
const WARN_AT = 0.8

const notice = computed(() => {
  const s = billing.status
  // An expired pass has its own banner; without anything to buy there is nothing to offer
  if (!s?.billing_enabled || s.read_only || !billing.purchase) return null
  const stages = [
    { usage: s.full_text, noun: 'full texts' },
    // An upgrade raises only the full-text limit, so don't sell one for titles and abstracts
    ...(s.active ? [] : [{ usage: s.title_abstract, noun: 'titles and abstracts' }]),
  ]
  const allowance = s.active ? "This pass's AI allowance" : 'The free AI allowance'
  const usedUp = stages.find(({ usage }) => usage.used >= usage.limit)
  if (usedUp) {
    return `${allowance} of ${usedUp.usage.limit.toLocaleString('en')} ${usedUp.noun} is used up.`
  }
  // Only the owner can act on an early warning
  const low = stages.find(({ usage }) => usage.used >= usage.limit * WARN_AT)
  if (!low || !props.canBuy) return null
  const left = (low.usage.limit - low.usage.used).toLocaleString('en')
  return `${allowance} is running out: ${left} of ${low.usage.limit.toLocaleString('en')} ${low.noun} left.`
})
</script>

<template>
  <div
    v-if="notice"
    role="status"
    data-testid="allowance-banner"
    class="rounded-md border border-uncertain/60 bg-uncertain-soft p-3 text-sm text-uncertain-soft-foreground"
  >
    {{ notice }}
    <router-link
      v-if="canBuy && billing.purchase"
      :to="planLocation(projectId)"
      class="ml-1 font-medium underline hover:no-underline"
    >
      {{ PURCHASE_LABELS[billing.purchase] }}
    </router-link>
    <template v-else>Ask the project owner for a larger allowance.</template>
  </div>
</template>
