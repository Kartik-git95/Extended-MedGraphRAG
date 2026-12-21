<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

// Backend URLs: same-origin by default (nginx proxies /api in containers,
// Vite dev-server proxies /api locally). Override with VITE_CHAT_API_URL.
const env = import.meta.env
const CHAT_API_URL = (env.VITE_CHAT_API_URL || '').replace(/\/+$/, '')

// --- types mirroring backend/main_api.py responses -------------------------
interface Citation {
  subject: string
  predicate: string
  object: string
  pub_id: string | null
  source: string
}
interface ChatResponse {
  answer: string
  summary?: string
  citations: Citation[]
  relations_used: number
  meta: {
    provider: string
    store?: string
    entity_search?: string
    latency_ms?: number
    rejected?: string
  }
}

interface HealthServices {
  llm?: { provider?: string; model?: string; up?: boolean }
  kg?: { built?: boolean; relations?: number }
  graphdb?: { mode?: string }
  weaviate?: { mode?: string }
}

const question = ref('')
const busy = ref(false)
const error = ref('')
const reply = ref<ChatResponse | null>(null)
const showCitations = ref<number>(5)
const mode = ref<HealthServices>({})

async function ask() {
  const q = question.value.trim()
  if (!q || busy.value) return
  busy.value = true
  error.value = ''
  reply.value = null
  showCitations.value = 5
  try {
    const r = await fetch(`${CHAT_API_URL}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: q }),
    })
    if (!r.ok) {
      const detail = await r.json().catch(() => ({}))
      throw new Error(detail.detail || `The chat API answered ${r.status}.`)
    }
    reply.value = (await r.json()) as ChatResponse
  } catch (e) {
    error.value =
      e instanceof TypeError
        ? 'Chat API not reachable - start the backend (see README, "Run without Docker").'
        : (e as Error).message
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  try {
    const r = await fetch(`${CHAT_API_URL}/api/health`)
    if (r.ok) mode.value = ((await r.json()) as { services: HealthServices }).services ?? {}
  } catch {
    /* health panel is best-effort */
  }
})

function citeKey(c: Citation, i: number): string {
  return `${c.subject}|${c.predicate}|${c.object}|${c.pub_id}|${i}`
}
</script>

<template>
  <main class="shell">
    <header>
      <h1>AMD Research Chat</h1>
      <p class="muted">
        Task 2: knowledge-graph grounded answers with programmatic citations.
        <RouterLink to="/">Service status</RouterLink>
      </p>
    </header>

    <section class="card meta-panel">
      <span v-if="mode.llm" class="pill">
        LLM: {{ mode.llm.provider }}<template v-if="mode.llm.model"> · {{ mode.llm.model }}</template>
      </span>
      <span v-if="mode.kg" class="pill">
        KG: {{ mode.kg.built ? `${mode.kg.relations} relations` : 'not built' }}
      </span>
      <span v-if="mode.graphdb" class="pill">store: {{ mode.graphdb.mode }}</span>
      <span v-if="mode.weaviate" class="pill">search: {{ mode.weaviate.mode }}</span>
    </section>

    <section class="card">
      <form class="ask" @submit.prevent="ask">
        <input
          v-model="question"
          type="text"
          maxlength="500"
          placeholder="e.g. Does smoking increase the risk of AMD?"
          aria-label="Question"
        />
        <button type="submit" :disabled="busy || !question.trim()">
          {{ busy ? 'Asking…' : 'Ask' }}
        </button>
      </form>
      <p class="muted hints">
        Try: What are the risk factors for AMD? · What treatments exist for wet AMD?
      </p>
      <p v-if="error" class="error">{{ error }}</p>
    </section>

    <section v-if="reply" class="card">
      <h2>Answer</h2>
      <p class="answer">{{ reply.answer }}</p>

      <h2 v-if="reply.citations.length">
        Citations <span class="muted">({{ reply.citations.length }} retrieved relations, attached by
        the pipeline — never by the model)</span>
      </h2>
      <ol class="citations">
        <li v-for="(c, i) in reply.citations.slice(0, showCitations)" :key="citeKey(c, i)">
          <span class="triple">
            {{ c.subject }} <em>{{ c.predicate }}</em> {{ c.object }}
          </span>
          <a
            v-if="c.pub_id?.startsWith('pub.')"
            class="pub"
            :href="`https://pubmed.ncbi.nlm.nih.gov/${c.pub_id.slice(4)}/`"
            target="_blank"
            rel="noopener"
          >
            PubMed {{ c.pub_id }}
          </a>
          <span v-else class="pub">{{ c.pub_id }}</span>
          <span class="source-tag" :data-source="c.source">{{ c.source }}</span>
        </li>
      </ol>
      <button
        v-if="reply.citations.length > showCitations"
        class="more"
        @click="showCitations = reply.citations.length"
      >
        Show all {{ reply.citations.length }} citations
      </button>

      <p class="muted meta-line">
        {{ reply.relations_used }} relations used · provider {{ reply.meta.provider }}
        <template v-if="reply.meta.latency_ms"> · {{ reply.meta.latency_ms }} ms</template>
        <template v-if="reply.meta.rejected"> · rejected: {{ reply.meta.rejected }}</template>
      </p>
    </section>
  </main>
</template>

<style scoped>
.meta-panel { display: flex; flex-wrap: wrap; gap: 8px; }
.pill {
  background: #eef2f6;
  border: 1px solid #d0d5dd;
  border-radius: 999px;
  padding: 2px 10px;
  font-size: 13px;
}
.ask { display: flex; gap: 8px; }
.ask input {
  flex: 1;
  padding: 10px 12px;
  border: 1px solid #d0d5dd;
  border-radius: 8px;
  font-size: 15px;
}
.ask button {
  padding: 10px 18px;
  border: none;
  border-radius: 8px;
  background: #1c2333;
  color: #fff;
  font-size: 15px;
  cursor: pointer;
}
.ask button:disabled { background: #98a2b3; cursor: not-allowed; }
.hints { font-size: 13px; margin-top: 10px; }
.answer { line-height: 1.55; }
.citations { margin: 8px 0 0; padding-left: 20px; }
.citations li { margin: 6px 0; font-size: 14px; }
.citations .triple em { color: #475467; font-style: italic; }
.pub { margin-left: 8px; font-size: 12px; color: #175cd3; }
.source-tag {
  margin-left: 8px;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 4px;
  background: #ecfdf3;
  color: #067647;
  border: 1px solid #abefc6;
}
.more {
  margin-top: 8px;
  background: none;
  border: 1px solid #d0d5dd;
  border-radius: 6px;
  padding: 4px 10px;
  font-size: 13px;
  cursor: pointer;
}
.meta-line { font-size: 12px; margin-top: 14px; }
</style>
