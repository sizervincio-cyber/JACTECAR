<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { api, type Resumo } from '../api'
import Lista from '../comp/Lista.vue'
defineEmits<{ abrir: [raiz: string] }>()
const q = ref(''), faixa = ref(''), cidade = ref(''), pagina = ref(0), erro = ref('')
const total = ref(0), itens = ref<Resumo[]>([]), cidades = ref<string[]>([])
let pedido = 0
async function buscar() {
  const meu = ++pedido
  try {
    const p = new URLSearchParams({ q: q.value, faixa: faixa.value, cidade: cidade.value, pagina: String(pagina.value) })
    const r = await api<{ total: number; itens: Resumo[]; cidades: string[] }>('/carteira?' + p)
    if (meu !== pedido) return // resposta antiga chegou depois: descarta
    total.value = r.total; itens.value = r.itens; cidades.value = r.cidades; erro.value = ''
  } catch (e) { erro.value = (e as Error).message }
}
watch([q, faixa, cidade], () => { pagina.value = 0; buscar() })
watch(pagina, buscar)
onMounted(buscar)
</script>

<template>
  <section class="cartao">
    <h2>Carteira</h2>
    <div class="filtros">
      <label>Buscar<input v-model="q" type="search" placeholder="Nome da empresa" /></label>
      <label>Prioridade<select v-model="faixa"><option value="">Todas</option><option>A+</option><option>A</option><option>B</option><option>C</option></select></label>
      <label>Cidade<select v-model="cidade"><option value="">Todas</option><option v-for="c in cidades" :key="c">{{ c }}</option></select></label>
    </div>
    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p class="apoio">{{ total.toLocaleString('pt-BR') }} clientes</p>
    <Lista :itens="itens" @abrir="$emit('abrir', $event)" />
    <p v-if="!total && !erro">Nenhum cliente com esses filtros.</p>
    <div v-if="total > 30" class="paginas">
      <button class="leve" :disabled="!pagina" @click="pagina--">Anterior</button>
      <span>{{ pagina + 1 }} de {{ Math.ceil(total / 30) }}</span>
      <button class="leve" :disabled="(pagina + 1) * 30 >= total" @click="pagina++">Próxima</button>
    </div>
  </section>
</template>
