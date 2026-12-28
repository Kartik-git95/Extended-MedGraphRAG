<script setup lang="ts">
import { onMounted, ref } from 'vue'

// Backend URLs: same-origin by default (nginx proxies /api in containers,
// Vite dev-server proxies /api locally). Override with VITE_CHAT_API_URL.
const env = import.meta.env
const CHAT_API_URL = (env.VITE_CHAT_API_URL || '').replace(/\/+$/, '')

interface ServiceInfo {
  url?: string
  up?: boolean
  bm25_only?: boolean
  provider?: string
  model?: string
  error?: string | null
  cache_dir?: string
}

const health = ref<Record<string, ServiceInfo> | null>(null)
const healthError = ref('')

onMounted(async () => {
  try {
    const r = await fetch(`${CHAT_API_URL}/api/health`)
    if (!r.ok) throw new Error(`The chat API answered ${r.status}.`)
    const data = await r.json()
    health.value = data.services ?? null
  } catch (e) {
    healthError.value =
      e instanceof TypeError
        ? 'Chat API not reachable - start the backend (see README, "Run without Docker").'
        : (e as Error).message
  }
})
</script>

<template>
  <main class="shell">
    <header>
      <h1>Hybrid KG-RAG · Ophthalmology QA</h1>
      <p class="muted">
        Phase 1 build — 5 diseases: AMD, Diabetic Retinopathy, Glaucoma, Cataract, Retinitis Pigmentosa.
      </p>
    </header>

    <section class="card">
      <h2>Service status</h2>
      <p v-if="healthError" class="error">{{ healthError }}</p>
      <ul v-else-if="health">
        <li v-for="(svc, name) in health" :key="name">
          <span class="dot" :class="{ up: svc.up, down: svc.up === false }"></span>
          <strong>{{ name }}</strong>
          <span v-if="svc.url" class="muted">{{ svc.url }}</span>
          <span v-if="svc.model" class="muted">({{ svc.provider }}: {{ svc.model }})</span>
          <span v-if="svc.error" class="error">{{ svc.error }}</span>
        </li>
      </ul>
      <p v-else class="muted">Checking…</p>
    </section>

    <section class="card">
      <h2>Chat</h2>
      <p class="muted">
        Task 2 is live: the AMD chatbot answers with knowledge-graph citations on
        <RouterLink to="/chat">the chat page</RouterLink>. Hybrid retrieval and source
        tags for the other four diseases land in Task 5.
      </p>
    </section>
  </main>
</template>
