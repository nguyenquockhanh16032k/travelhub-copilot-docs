<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '../services/api'

const token = ref('')
const password = ref('')
const repeatPassword = ref('')
const sending = ref(false)
const done = ref(false)
const error = ref('')

onMounted(() => {
  token.value = new URLSearchParams(window.location.hash.replace(/^#/, '')).get('token') || ''
  // Remove one-time token from visible browser URL as soon as it is read.
  window.history.replaceState(null, '', window.location.pathname + window.location.search)
})

async function submit(): Promise<void> {
  if (!token.value) { error.value = 'Missing or invalid recovery link.'; return }
  if (password.value.length < 8 || password.value !== repeatPassword.value) {
    error.value = 'Passwords must match and contain at least 8 characters.'
    return
  }
  sending.value = true
  error.value = ''
  try {
    await api.post('/auth/password/reset', { token: token.value, new_password: password.value })
    token.value = ''
    done.value = true
  } catch {
    error.value = 'Link is invalid or expired. Please request a new reset link.'
  } finally {
    sending.value = false
  }
}
</script>

<template>
  <v-container class="py-12" style="max-width: 520px">
    <v-card>
      <v-card-title class="text-h5">Reset TravelHub password</v-card-title>
      <v-card-text>
        <v-alert v-if="done" type="success" variant="tonal" class="mb-4">Your password has been changed. Sign in again on the appropriate TravelHub site.</v-alert>
        <v-alert v-if="error" type="error" variant="tonal" class="mb-4">{{ error }}</v-alert>
        <v-form v-if="!done" @submit.prevent="submit">
          <v-text-field v-model="password" label="New password" type="password" autocomplete="new-password" required minlength="8" maxlength="128" />
          <v-text-field v-model="repeatPassword" label="Repeat password" type="password" autocomplete="new-password" required />
          <v-btn color="primary" type="submit" block :loading="sending">Reset password</v-btn>
        </v-form>
        <v-btn variant="text" to="/login" class="mt-3">Back to sign in</v-btn>
      </v-card-text>
    </v-card>
  </v-container>
</template>
