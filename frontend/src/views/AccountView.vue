<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useWebSocketStore } from '@/stores/websocket'
import { useApi } from '@/composables/useApi'
import { getErrorMessage } from '@/utils/errors'
import { PURCHASE_LABELS, planLocation } from '@/stores/billing'
import type { AccountBilling, AccountProject, BillingUsage, CodeSent } from '@/types'
import CodeForm from '@/components/auth/CodeForm.vue'
import AppLayout from '@/components/layout/AppLayout.vue'
import Card from '@/components/ui/Card.vue'
import Badge from '@/components/ui/Badge.vue'
import Button from '@/components/ui/Button.vue'
import Input from '@/components/ui/Input.vue'
import Label from '@/components/ui/Label.vue'
import Progress from '@/components/ui/Progress.vue'

const authStore = useAuthStore()
const wsStore = useWebSocketStore()
const { get } = useApi()

// --- Profile -----------------------------------------------------------------

const name = ref('')
const savingName = ref(false)
const nameError = ref<string | null>(null)

watch(
  () => authStore.user?.name,
  (value) => (name.value = value ?? ''),
  { immediate: true }
)

const nameChanged = computed(() => name.value.trim() !== '' && name.value.trim() !== authStore.user?.name)

const saveName = async () => {
  savingName.value = true
  nameError.value = null
  try {
    await authStore.updateProfile(name.value.trim())
    wsStore.addNotification('Name updated', 'success')
  } catch (err) {
    nameError.value = getErrorMessage(err, 'Could not update your name')
  } finally {
    savingName.value = false
  }
}

// --- Email -------------------------------------------------------------------

const editingEmail = ref(false)
const newEmail = ref('')
const savingEmail = ref(false)
const emailError = ref<string | null>(null)
const emailSent = ref<CodeSent | null>(null)

const startEmailChange = () => {
  newEmail.value = ''
  emailError.value = null
  emailSent.value = null
  editingEmail.value = true
}

const requestEmailChange = () => authStore.changeEmail(newEmail.value.trim())

const sendEmailCode = async () => {
  savingEmail.value = true
  emailError.value = null
  try {
    emailSent.value = await requestEmailChange()
  } catch (err) {
    emailError.value = getErrorMessage(err, 'Could not send the code')
  } finally {
    savingEmail.value = false
  }
}

const confirmEmail = async (challengeId: string, code: string) => {
  await authStore.confirmEmail(challengeId, code)
  editingEmail.value = false
  wsStore.addNotification('Email updated. Use it the next time you sign in.', 'success')
}

// --- AI usage ----------------------------------------------------------------

const usage = ref<AccountBilling | null>(null)
const usageError = ref<string | null>(null)

onMounted(async () => {
  try {
    usage.value = await get<AccountBilling>('/billing/account')
  } catch (err) {
    usageError.value = getErrorMessage(err, 'Could not load your AI usage')
  }
})

const percent = (u: BillingUsage) => (u.limit ? Math.min(100, Math.round((u.used / u.limit) * 100)) : 0)

const meterVariant = (u: BillingUsage) => {
  const p = percent(u)
  return p >= 100 ? 'destructive' : p >= 80 ? 'warning' : 'default'
}

const formatDate = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })

const memberSince = computed(() => (authStore.user?.created_at ? formatDate(authStore.user.created_at) : null))

const freeProjects = computed(() => usage.value?.projects.filter((p) => p.full_text_limit === null) ?? [])

const planBadge = (p: AccountProject) => {
  if (p.read_only) return { text: 'Expired', variant: 'destructive' as const }
  if (p.active) return { text: 'Pass', variant: 'default' as const }
  return { text: 'Free', variant: 'secondary' as const }
}

const projectUsage = (p: AccountProject) =>
  p.full_text_limit === null
    ? `${p.full_text_used.toLocaleString('en')} full texts`
    : `${p.full_text_used.toLocaleString('en')} / ${p.full_text_limit.toLocaleString('en')} full texts`
</script>

<template>
  <AppLayout>
    <div class="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 class="text-2xl font-bold tracking-tight sm:text-3xl">Account</h1>
        <p v-if="memberSince" class="mt-1 text-sm text-muted-foreground">Member since {{ memberSince }}</p>
      </div>

      <!-- Profile -->
      <Card class="space-y-6 p-6" data-testid="account-profile">
        <h2 class="font-semibold">Profile</h2>

        <form class="space-y-2" @submit.prevent="saveName">
          <Label for="account-name">Name</Label>
          <div class="flex flex-col gap-2 sm:flex-row">
            <Input id="account-name" v-model="name" autocomplete="name" required data-testid="account-name" />
            <Button type="submit" class="shrink-0" :disabled="!nameChanged || savingName" data-testid="save-name">
              {{ savingName ? 'Saving...' : 'Save' }}
            </Button>
          </div>
          <p v-if="nameError" role="alert" class="text-sm text-destructive">{{ nameError }}</p>
        </form>

        <div class="space-y-2 border-t pt-6">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="min-w-0">
              <p class="text-sm font-medium">Email</p>
              <p class="truncate text-sm text-muted-foreground" data-testid="account-email">{{ authStore.user?.email }}</p>
            </div>
            <Button v-if="!editingEmail" variant="outline" size="sm" data-testid="change-email" @click="startEmailChange">
              Change email
            </Button>
          </div>

          <CodeForm
            v-if="editingEmail && emailSent"
            class="max-w-md pt-2"
            :email="newEmail.trim()"
            :sent="emailSent"
            submit-label="Confirm new email"
            busy-label="Confirming..."
            :submit="confirmEmail"
            :resend="requestEmailChange"
            @back="emailSent = null"
          />
          <form v-else-if="editingEmail" class="space-y-3 pt-2" @submit.prevent="sendEmailCode">
            <div class="space-y-2">
              <Label for="account-new-email">New email</Label>
              <Input id="account-new-email" v-model="newEmail" type="email" autocomplete="email" required />
              <p class="text-xs text-muted-foreground">
                We email a code to the new address. Your email changes once you enter it.
              </p>
            </div>
            <p v-if="emailError" role="alert" class="text-sm text-destructive">{{ emailError }}</p>
            <div class="flex gap-2">
              <Button type="submit" :disabled="savingEmail" data-testid="save-email">
                {{ savingEmail ? 'Sending code...' : 'Send code' }}
              </Button>
              <Button type="button" variant="ghost" @click="editingEmail = false">Cancel</Button>
            </div>
          </form>
        </div>
      </Card>

      <!-- AI usage -->
      <Card class="space-y-5 p-6" data-testid="account-usage">
        <div>
          <h2 class="font-semibold">AI screening usage</h2>
          <p class="mt-1 text-sm text-muted-foreground">
            Counted per article the AI agent has screened; re-screening the same article is free.
          </p>
        </div>

        <p v-if="usageError" role="alert" class="text-sm text-destructive">{{ usageError }}</p>
        <div v-else-if="!usage" class="h-24 animate-pulse rounded-md bg-muted" aria-busy="true">
          <span class="sr-only">Loading usage...</span>
        </div>

        <template v-else>
          <div v-if="usage.billing_enabled" class="space-y-4" data-testid="free-allowance">
            <div>
              <p class="text-sm font-medium">Free allowance</p>
              <p class="text-xs text-muted-foreground">
                Shared by
                {{ freeProjects.length === 1 ? 'your 1 project' : `your ${freeProjects.length} projects` }}
                without a review pass.
              </p>
            </div>
            <div class="space-y-1">
              <div class="flex justify-between text-sm">
                <span>Full texts</span>
                <span class="font-medium tabular-nums" data-testid="free-full-text">
                  {{ usage.free_full_text.used.toLocaleString('en') }} /
                  {{ usage.free_full_text.limit.toLocaleString('en') }}
                </span>
              </div>
              <Progress :value="percent(usage.free_full_text)" :variant="meterVariant(usage.free_full_text)" />
            </div>
            <div class="space-y-1">
              <div class="flex justify-between text-sm">
                <span>Titles and abstracts</span>
                <span class="font-medium tabular-nums">
                  {{ usage.free_title_abstract.used.toLocaleString('en') }} /
                  {{ usage.free_title_abstract.limit.toLocaleString('en') }}
                </span>
              </div>
              <Progress :value="percent(usage.free_title_abstract)" :variant="meterVariant(usage.free_title_abstract)" />
            </div>
          </div>
          <p v-else class="text-sm text-muted-foreground" data-testid="billing-disabled">
            AI screening has no usage limits here.
          </p>

          <div class="space-y-2 border-t pt-5">
            <p class="text-sm font-medium">Your projects</p>
            <p v-if="!usage.projects.length" class="text-sm text-muted-foreground">
              You don't own any projects yet.
            </p>
            <ul v-else class="divide-y rounded-md border" data-testid="usage-projects">
              <li
                v-for="project in usage.projects"
                :key="project.id"
                class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3"
              >
                <div class="min-w-0">
                  <router-link
                    :to="`/projects/${project.id}`"
                    class="block truncate text-sm font-medium hover:underline"
                  >
                    {{ project.name }}
                  </router-link>
                  <p v-if="usage.billing_enabled" class="text-xs text-muted-foreground">
                    {{ project.plan_label }}
                    <template v-if="project.expires_at && project.active">
                      · until {{ formatDate(project.expires_at) }}
                    </template>
                    <template v-else-if="project.expires_at"> · expired {{ formatDate(project.expires_at) }}</template>
                  </p>
                </div>
                <div class="flex flex-wrap items-center gap-3">
                  <span class="whitespace-nowrap text-sm tabular-nums text-muted-foreground">{{ projectUsage(project) }}</span>
                  <Badge v-if="usage.billing_enabled" :variant="planBadge(project).variant">
                    {{ planBadge(project).text }}
                  </Badge>
                  <router-link
                    v-if="project.purchase"
                    :to="planLocation(project.id)"
                    :aria-label="`${PURCHASE_LABELS[project.purchase]} for ${project.name}`"
                    class="inline-flex h-9 items-center whitespace-nowrap rounded-md bg-primary px-3 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                    data-testid="buy-pass"
                  >
                    {{ PURCHASE_LABELS[project.purchase] }}
                  </router-link>
                </div>
              </li>
            </ul>
            <p v-if="usage.billing_enabled" class="text-xs text-muted-foreground">
              A review pass is a one-off payment for one project. It lasts 12 months, raises the AI
              screening limit and includes dual screening.
            </p>
          </div>
        </template>
      </Card>
    </div>
  </AppLayout>
</template>
