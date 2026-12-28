<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { getErrorMessage } from '@/utils/errors'
import type { CodeSent } from '@/types'
import CodeForm from '@/components/auth/CodeForm.vue'
import Button from '@/components/ui/Button.vue'
import Input from '@/components/ui/Input.vue'
import Label from '@/components/ui/Label.vue'
import Card from '@/components/ui/Card.vue'
import PublicHeader from '@/components/layout/PublicHeader.vue'

const router = useRouter()
const route = useRoute()

// Only follow in-app redirects, never an absolute URL
const redirectTarget = () => {
  const target = route.query.redirect
  return typeof target === 'string' && target.startsWith('/') && !target.startsWith('//')
    ? target
    : '/dashboard'
}
const authStore = useAuthStore()

const name = ref('')
const email = ref('')
const loading = ref(false)
const errorMessage = ref('')
const sent = ref<CodeSent | null>(null)

const requestCode = () => authStore.register({ name: name.value.trim(), email: email.value.trim() })

const handleSubmit = async () => {
  errorMessage.value = ''
  loading.value = true
  try {
    sent.value = await requestCode()
  } catch (err) {
    errorMessage.value = getErrorMessage(err, 'Could not send the code')
  } finally {
    loading.value = false
  }
}

const submitCode = async (challengeId: string, code: string) => {
  await authStore.login(challengeId, code)
  await router.push(redirectTarget())
}
</script>

<template>
  <div class="flex min-h-dvh flex-col bg-background text-foreground">
    <PublicHeader />
    <main class="flex flex-1 items-center justify-center px-4 py-4 sm:py-12">
      <Card class="w-full max-w-md p-6 sm:p-8">
        <div class="mb-6 text-center sm:mb-8">
          <h1 class="text-2xl font-bold sm:text-3xl">Create your account</h1>
          <p class="mt-2 text-muted-foreground">Start your first review with Excludr</p>
        </div>

        <CodeForm
          v-if="sent"
          :email="email.trim()"
          :sent="sent"
          submit-label="Create account"
          busy-label="Creating account..."
          :submit="submitCode"
          :resend="requestCode"
          @back="sent = null"
        />
        <form v-else @submit.prevent="handleSubmit" class="space-y-4">
          <div class="space-y-2">
            <Label for="name">Name</Label>
            <Input
              id="name"
              v-model="name"
              type="text"
              autocomplete="name"
              placeholder="Your name"
              required
            />
          </div>

          <div class="space-y-2">
            <Label for="email">Email</Label>
            <Input
              id="email"
              v-model="email"
              type="email"
              autocomplete="email"
              placeholder="you@example.com"
              required
            />
          </div>

          <p class="text-xs text-muted-foreground">
            No password needed: we email you a code to confirm your address.
          </p>

          <div v-if="errorMessage" role="alert" data-testid="auth-error" class="rounded-md bg-destructive/15 p-3 text-sm text-destructive">
            {{ errorMessage }}
          </div>

          <Button type="submit" class="w-full" :disabled="loading">
            {{ loading ? 'Sending code...' : 'Email me a code' }}
          </Button>
        </form>

        <div v-if="!sent" class="mt-4 text-center text-sm">
          <span class="text-muted-foreground">Already have an account?</span>
          <router-link to="/login" class="ml-1 font-medium text-primary hover:underline">
            Sign in
          </router-link>
        </div>
      </Card>
    </main>
  </div>
</template>
