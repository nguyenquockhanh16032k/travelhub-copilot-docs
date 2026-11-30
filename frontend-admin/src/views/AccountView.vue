<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'

interface LoginSession {
  id: string
  created_at: string
  expires_at: string
  revoked_at: string | null
}
const auth = useAuthStore()
const router = useRouter()
const name = ref(auth.user?.display_name ?? '')
const currentPassword = ref('')
const newPassword = ref('')
const sessions = ref<LoginSession[]>([])
const busy = ref(false)
const message = ref('')
const error = ref('')

async function loadSessions(): Promise<void> {
  try {
    const { data } = await api.get<LoginSession[]>('/auth/sessions')
    sessions.value = data
  } catch {
    error.value = 'Cannot list sessions.'
  }
}

async function saveName(): Promise<void> {
  busy.value = true; error.value = ''; message.value = ''
  try {
    const { data } = await api.patch('/auth/profile', { display_name: name.value })
    auth.user = data
    message.value = 'Profile updated.'
  } catch { error.value = 'Cannot save profile.' }
  finally { busy.value = false }
}

async function changePassword(): Promise<void> {
  busy.value = true; error.value = ''; message.value = ''
  try {
    await api.post('/auth/change-password', {
      current_password: currentPassword.value,
      new_password: newPassword.value,
    })
    currentPassword.value = ''
    newPassword.value = ''
    try { await auth.signOut() } catch { /* local credentials cleared */ }
    await router.replace('/login')
  } catch { error.value = 'Current password incorrect or new password invalid.' }
  finally { busy.value = false }
}

async function revoke(id: string): Promise<void> {
  error.value = ''
  try { await api.delete('/auth/sessions/' + encodeURIComponent(id)); await loadSessions() }
  catch { error.value = 'Cannot end session.' }
}
async function logoutEverywhere(): Promise<void> {
  busy.value = true; error.value = ''
  try {
    await api.post('/auth/logout-all')
    try { await auth.signOut() } catch { /* tokens have been revoked */ }
    await router.replace('/login')
  } catch { error.value = 'Unable to revoke sessions.' }
  finally { busy.value = false }
}
onMounted(() => { void loadSessions() })
</script>

<template>
  <v-container class="py-6" style="max-width: 720px">
    <h1 class="text-h4 mb-6">My account & security</h1>
    <v-alert v-if="message" type="success" variant="tonal" class="mb-4">{{ message }}</v-alert>
    <v-alert v-if="error" type="error" variant="tonal" class="mb-4">{{ error }}</v-alert>
    <v-card class="mb-5">
      <v-card-title>Profile</v-card-title>
      <v-card-text>
        <p class="mb-3">Email: {{ auth.user?.email }}</p>
        <p class="mb-3">Roles: {{ auth.user?.roles.join(', ') }}</p>
        <v-form @submit.prevent="saveName">
          <v-text-field v-model="name" label="Display name" maxlength="120" />
          <v-btn color="primary" type="submit" :loading="busy">Save profile</v-btn>
        </v-form>
        <p class="mt-3 text-medium-emphasis">Email and role changes require an authorized administrator.</p>
      </v-card-text>
    </v-card>
    <v-card class="mb-5">
      <v-card-title>Change password</v-card-title>
      <v-card-text>
        <v-form @submit.prevent="changePassword">
          <v-text-field v-model="currentPassword" label="Current password" type="password" autocomplete="current-password" minlength="8" required />
          <v-text-field v-model="newPassword" label="New password" type="password" autocomplete="new-password" minlength="8" maxlength="128" required />
          <v-btn color="primary" type="submit" :loading="busy">Change password & sign out</v-btn>
        </v-form>
      </v-card-text>
    </v-card>
    <v-card>
      <v-card-title>Login sessions</v-card-title>
      <v-card-text>
        <p class="mb-3 text-medium-emphasis">Last 50 refresh sessions. Revocation blocks renewal; access tokens may remain active until expiration unless you use Sign out everywhere.</p>
        <v-list>
          <v-list-item v-for="session in sessions" :key="session.id"
            :title="new Date(session.created_at).toLocaleString()"
            :subtitle="session.revoked_at ? 'Revoked' : 'Expires ' + new Date(session.expires_at).toLocaleString()">
            <template #append>
              <v-btn v-if="!session.revoked_at" size="small" variant="outlined" @click="revoke(session.id)">End</v-btn>
            </template>
          </v-list-item>
        </v-list>
        <v-btn color="error" :loading="busy" @click="logoutEverywhere">Sign out everywhere</v-btn>
      </v-card-text>
    </v-card>
  </v-container>
</template>
