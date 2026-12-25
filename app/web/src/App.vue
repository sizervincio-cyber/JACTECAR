<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, sessao, type Usuario } from './api'
import Entrar from './telas/Entrar.vue'
import Mesa from './telas/Mesa.vue'
import Carteira from './telas/Carteira.vue'
import Funil from './telas/Funil.vue'
import Territorio from './telas/Territorio.vue'
import Dossie from './telas/Dossie.vue'

const aba = ref('mesa')
const aberto = ref<string | null>(null)
const versao = ref(0)
const pronto = ref(false)
const abas = computed(() => [
  { id: 'mesa', nome: 'Semana', tela: Mesa },
  { id: 'carteira', nome: 'Carteira', tela: Carteira },
  { id: 'funil', nome: 'Funil', tela: Funil },
  ...(sessao.usuario?.papel !== 'vendedor' ? [{ id: 'territorio', nome: 'Áreas', tela: Territorio }] : []),
])
const tela = computed(() => (abas.value.find((a) => a.id === aba.value) ?? abas.value[0]).tela)

async function carregar() {
  try { sessao.usuario = await api<Usuario>('/eu') } catch { sessao.usuario = null }
  pronto.value = true
}
async function sair() {
  await api('/sair', {})
  sessao.usuario = null
  aba.value = 'mesa'
}
onMounted(carregar)
</script>

<template>
  <p v-if="!pronto" class="centro">Carregando…</p>
  <Entrar v-else-if="!sessao.usuario" @entrou="carregar" />
  <template v-else>
    <header class="topo">
      <div>
        <strong>JAC Inteligência de Mercado</strong>
        <small>{{ sessao.usuario.nome }} · base até {{ sessao.usuario.referencia }} (parcial)</small>
      </div>
      <button class="leve" @click="sair">Sair</button>
    </header>
    <nav class="abas" aria-label="Seções">
      <button v-for="a in abas" :key="a.id" :aria-current="aba === a.id ? 'page' : undefined" @click="aba = a.id">{{ a.nome }}</button>
    </nav>
    <main><component :is="tela" :key="versao" @abrir="aberto = $event" /></main>
    <Dossie v-if="aberto" :raiz="aberto" @fechar="aberto = null; versao++" />
  </template>
</template>
