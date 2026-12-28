<script setup lang="ts">
/** Footer of the public pages. The slot holds the page's own links. */

// Shown only when configured, so self-hosted installs do not carry someone else's details
const companyName = import.meta.env.VITE_COMPANY_NAME
const kvkNumber = import.meta.env.VITE_KVK_NUMBER
const contactEmail = import.meta.env.VITE_CONTACT_EMAIL
const supportUrl = import.meta.env.VITE_SUPPORT_URL
</script>

<template>
  <footer class="border-t py-8">
    <div class="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-4 text-sm text-muted-foreground sm:flex-row">
      <div class="space-y-1 text-center sm:text-left">
        <p>© {{ new Date().getFullYear() }} Excludr<template v-if="companyName">, a product of {{ companyName }}</template></p>
        <p v-if="kvkNumber || contactEmail" class="flex flex-wrap justify-center gap-x-4 sm:justify-start">
          <span v-if="kvkNumber">KVK {{ kvkNumber }}</span>
          <a v-if="contactEmail" :href="`mailto:${contactEmail}`" class="hover:text-foreground">{{ contactEmail }}</a>
        </p>
      </div>
      <nav class="flex flex-wrap justify-center gap-6">
        <slot />
        <a v-if="supportUrl" :href="supportUrl" target="_blank" rel="noopener" class="hover:text-foreground">
          Contact &amp; support
        </a>
        <router-link to="/login" class="hover:text-foreground">Sign in</router-link>
      </nav>
    </div>
  </footer>
</template>
