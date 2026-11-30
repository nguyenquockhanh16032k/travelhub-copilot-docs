<script setup lang="ts">
import { ref } from 'vue'
import { api } from '../services/api'

const email = ref('')
const sending = ref(false)
const done = ref(false)
const error = ref('')

async function send(): Promise<void> {
  sending.value = true
  error.value = ''
  try {
    await api.post('/auth/password/forgot', { email: email.value.trim() })
    done.value = true
  } catch {
    // A neutral error; never reveal whether the account exists.
    error.value = 'Request could not be sent. Try again later.'
  } finally {
    sending.value = false
  }
}
</script>

<template>
  <v-container class="py-12" style="max-width: 520px">
    <v-card>
      <v-card-title class="text-h5">Forgot password</v-card-title>
      <v-card-text>
        <p class="mb-4">Enter your TravelHub account email. If email recovery is configured and the account exists, you will receive a one-time link.</p>
        <v-alert v-if="done" type="success" variant="tonal" class="mb-4">
          If an active account exists, a password-reset email will be sent. Check spam too.
        </v-alert>
        <v-alert v-if="error" type="error" variant="tonal" class="mb-4">{{ error }}</v-alert>
        <v-form v-if="!done" @submit.prevent="send">
          <v-text-field v-model="email" label="Email" type="email" autocomplete="email" required />
          <v-btn color="primary" type="submit" block :loading="sending">Send recovery link</v-btn>
        </v-form>
      </v-card-text>
    </v-card>
  </v-container>
</template>
