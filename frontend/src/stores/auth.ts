import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { useApi } from '@/composables/useApi'
import type { CodeSent, User, RegisterData, TokenResponse } from '@/types'

export const useAuthStore = defineStore('auth', () => {
  const { get, post, patch, setToken, clearToken, getToken } = useApi()

  const user = ref<User | null>(null)
  const error = ref<string | null>(null)

  const isAuthenticated = computed(() => !!user.value && !!getToken())

  const useTokens = async (tokens: TokenResponse) => {
    setToken(tokens.access_token, tokens.refresh_token)
    await fetchCurrentUser()
  }

  /** Email a sign-in code. Throws on failure. */
  const requestCode = (email: string) => post<CodeSent>('/auth/code', { email })

  /** Email a code that creates the account once it is entered. Throws on failure. */
  const register = (data: RegisterData) => post<CodeSent>('/auth/register', data)

  /** Sign in (or finish signing up) with an emailed code. Throws on failure. */
  const login = async (challengeId: string, code: string) => {
    await useTokens(await post<TokenResponse>('/auth/token', { challenge_id: challengeId, code }))
    if (!user.value) throw new Error('Could not load your account. Please try again.')
  }

  const fetchCurrentUser = async () => {
    try {
      user.value = await get<User>('/users/me')
    } catch (err: any) {
      error.value = err.response?.data?.detail || 'Failed to fetch user'
      clearToken()
      user.value = null
    }
  }

  /** Rename the signed-in user. Throws on failure. */
  const updateProfile = async (name: string) => {
    user.value = await patch<User>('/users/me', { name })
  }

  /** Email a code to the new address; the change happens in confirmEmail. */
  const changeEmail = (email: string) => post<CodeSent>('/users/me/email', { email })

  /** Switch to the new address; the API returns new tokens since tokens name the email. */
  const confirmEmail = async (challengeId: string, code: string) => {
    await useTokens(await post<TokenResponse>('/users/me/email/confirm', { challenge_id: challengeId, code }))
  }

  const logout = () => {
    clearToken()
    user.value = null
  }

  const initialize = async () => {
    if (getToken()) {
      await fetchCurrentUser()
    }
  }

  return {
    user,
    error,
    isAuthenticated,
    requestCode,
    register,
    login,
    logout,
    initialize,
    updateProfile,
    changeEmail,
    confirmEmail,
  }
})
