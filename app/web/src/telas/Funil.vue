<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { api, sessao } from '../api'
type Etapas = Record<string, number>
const dias = ref(90), erro = ref('')
const d = ref<{ etapas: Etapas; motivos: [string, number][]; vendedores: (Etapas & { nome: string })[] } | null>(null)
const ETAPAS = [['contato', 'Contatos'], ['visita', 'Visitas'], ['proposta', 'Propostas'], ['ganho', 'Ganhos'], ['perda', 'Perdas']] as const
async function carregar() { try { d.value = await api('/funil?dias=' + dias.value) } catch (e) { erro.value = (e as Error).message } }
watch(dias, carregar)
onMounted(carregar)
</script>

<template>
  <section class="cartao">
    <h2>Funil</h2>
    <label class="curto">Período<select v-model.number="dias"><option :value="7">7 dias</option><option :value="30">30 dias</option><option :value="90">90 dias</option><option :value="365">12 meses</option></select></label>
    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <template v-if="d">
      <p class="apoio">Clientes distintos com cada registro no período.</p>
      <div class="numeros"><div v-for="[id, nome] in ETAPAS" :key="id"><b>{{ d.etapas[id] }}</b><span>{{ nome }}</span></div></div>
      <template v-if="sessao.usuario?.papel !== 'vendedor' && d.vendedores.length">
        <h3>Por pessoa</h3>
        <div class="rolagem"><table>
          <thead><tr><th>Nome</th><th v-for="[id, nome] in ETAPAS" :key="id">{{ nome }}</th></tr></thead>
          <tbody><tr v-for="v in d.vendedores" :key="v.nome"><td>{{ v.nome }}</td><td v-for="[id] in ETAPAS" :key="id">{{ v[id] }}</td></tr></tbody>
        </table></div>
      </template>
      <template v-if="d.motivos.length">
        <h3>Motivos de perda</h3>
        <ul><li v-for="[m, n] in d.motivos" :key="m">{{ m }}: {{ n }}</li></ul>
      </template>
    </template>
  </section>
</template>
