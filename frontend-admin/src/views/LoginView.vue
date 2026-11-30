<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useAuthStore } from '../stores/auth'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const email = ref('')
const password = ref('')
const ssoEnabled = import.meta.env.VITE_ADMIN_ACCESS_SSO_ENABLED === 'true'
const ssoAttempted = ref(false)

function safeDestination(): string {
  const value = route.query.redirect
  return typeof value === 'string' && value.startsWith('/') && !value.startsWith('//')
    ? value : '/dashboard'
}

async function tryCloudflareAccess(): Promise<void> {
  if (!ssoEnabled) return
  try {
    await auth.signInWithCloudflareAccess()
    await router.replace(safeDestination())
  } catch {
    // Keep password login available when Access JWT or account is not ready.
  } finally {
    ssoAttempted.value = true
  }
}

onMounted(() => { void tryCloudflareAccess() })

async function submit(): Promise<void> {
  try {
    await auth.signIn(email.value, password.value)
    await router.replace(safeDestination())
  } catch {
    // Store exposes a user-facing error message.
  }
}
</script>

<template>
  <v-container class="d-flex justify-center">
    <v-card max-width="420" width="100%" elevation="2">
      <v-card-title class="text-h5 py-6">TravelHub Admin</v-card-title>
      <v-card-text>
        <v-alert
          v-if="auth.error"
          type="error"
          variant="tonal"
          class="mb-4"
        >
          {{ auth.error }}
        </v-alert>
        <v-alert v-if="ssoEnabled && !ssoAttempted" type="info" variant="tonal" class="mb-4">
          Verifying Cloudflare Access identity...
        </v-alert>
        <v-btn v-if="ssoEnabled" color="secondary" variant="outlined" block
          :loading="auth.loading" class="mb-4" @click="tryCloudflareAccess">
          Continue with Cloudflare Access
        </v-btn>
        <v-form @submit.prevent="submit">
          <v-text-field
            v-model="email"
            label="Email"
            type="email"
            autocomplete="username"
            required
          />
          <v-text-field
            v-model="password"
            label="Password"
            type="password"
            autocomplete="current-password"
            min-length="8"
            required
          />
          <v-btn
            type="submit"
            color="primary"
            block
            :loading="auth.loading"
          >
            Sign in
          </v-btn>
        </v-form>
        <v-btn to="/forgot-password" variant="text" class="mt-2">Forgot password?</v-btn>
      </v-card-text>
    </v-card>
  </v-container>
</template>
