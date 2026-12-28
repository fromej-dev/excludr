/// <reference types="vite/client" />

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<{}, {}, any>
  export default component
}

interface ImportMetaEnv {
  readonly VITE_CONTACT_EMAIL?: string
  readonly VITE_COMPANY_NAME?: string
  readonly VITE_KVK_NUMBER?: string
  readonly VITE_SUPPORT_URL?: string
}
