<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import type { CodeSent } from '@/types'
import { getErrorMessage } from '@/utils/errors'
import Button from '@/components/ui/Button.vue'
import Input from '@/components/ui/Input.vue'
import Label from '@/components/ui/Label.vue'

/** Second step of signing in, signing up and changing the email: enter the emailed code. */
const props = defineProps<{
  email: string
  sent: CodeSent
  submitLabel: string
  busyLabel: string
  /** Exchange the code; a rejection is shown and the form stays open. */
  submit: (challengeId: string, code: string) => Promise<void>
  /** Send a new code. */
  resend: () => Promise<CodeSent>
}>()
const emit = defineEmits<{ back: [] }>()

const RESEND_WAIT_SECONDS = 30

const current = ref(props.sent)
const code = ref('')
const busy = ref(false)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)
const wait = ref(RESEND_WAIT_SECONDS)
const form = ref<HTMLFormElement | null>(null)

const focusCode = () => nextTick(() => form.value?.querySelector('input')?.focus())

const timer = setInterval(() => {
  if (wait.value > 0) wait.value--
}, 1000)
onMounted(focusCode)
onUnmounted(() => clearInterval(timer))

// Codes are often pasted with spaces around or inside them
const digits = computed(() => String(code.value).replace(/\s/g, ''))
const minutes = computed(() => Math.round(current.value.expires_in / 60))

const handleSubmit = async () => {
  if (busy.value) return
  error.value = notice.value = null
  if (!/^\d{6}$/.test(digits.value)) {
    error.value = 'Enter the 6 digits from the email'
    return
  }
  busy.value = true
  try {
    await props.submit(current.value.challenge_id, digits.value)
  } catch (err) {
    error.value = getErrorMessage(err, 'Could not check the code')
  } finally {
    busy.value = false
  }
}

const handleResend = async () => {
  error.value = notice.value = null
  busy.value = true
  try {
    current.value = await props.resend()
    code.value = ''
    wait.value = RESEND_WAIT_SECONDS
    notice.value = 'We sent a new code. Earlier codes no longer work here.'
    focusCode()
  } catch (err) {
    error.value = getErrorMessage(err, 'Could not send a new code')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <form ref="form" class="space-y-4" data-testid="code-form" @submit.prevent="handleSubmit">
    <p class="text-sm text-muted-foreground">
      We sent an email to <span class="break-all font-medium text-foreground">{{ email }}</span
      >. Enter the 6-digit code from it within {{ minutes }} minutes. Nothing there? Check your spam folder.
    </p>

    <div class="space-y-2">
      <Label for="code">Code</Label>
      <Input
        id="code"
        v-model="code"
        inputmode="numeric"
        autocomplete="one-time-code"
        class="text-center text-lg tracking-[0.4em]"
        :aria-invalid="!!error"
        required
      />
    </div>

    <p v-if="notice" role="status" class="text-sm text-muted-foreground">{{ notice }}</p>
    <div v-if="error" role="alert" data-testid="auth-error" class="rounded-md bg-destructive/15 p-3 text-sm text-destructive">
      {{ error }}
    </div>

    <Button type="submit" class="w-full" :disabled="busy">{{ busy ? busyLabel : submitLabel }}</Button>

    <div class="flex flex-wrap justify-between gap-2">
      <Button type="button" variant="ghost" size="sm" @click="emit('back')">Use another address</Button>
      <Button type="button" variant="ghost" size="sm" :disabled="busy || wait > 0" data-testid="resend-code" @click="handleResend">
        {{ wait > 0 ? `Send a new code (${wait}s)` : 'Send a new code' }}
      </Button>
    </div>
  </form>
</template>
