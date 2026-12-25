<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'
type Cidade = { cidade: string; clientes: number; vendedor_id: number | null }
const vendedores = ref<{ id: number; nome: string }[]>([]), cidades = ref<Cidade[]>([]), erro = ref('')
const totais = computed(() => vendedores.value.map((v) => {
  const minhas = cidades.value.filter((c) => c.vendedor_id === v.id)
  return { nome: v.nome, cidades: minhas.length, clientes: minhas.reduce((t, c) => t + c.clientes, 0) }
}))
async function carregar() {
  try { const r = await api<{ vendedores: typeof vendedores.value; cidades: Cidade[] }>('/territorio'); vendedores.value = r.vendedores; cidades.value = r.cidades }
  catch (e) { erro.value = (e as Error).message }
}
async function mudar(c: Cidade, ev: Event) {
  const id = Number((ev.target as HTMLSelectElement).value) || null
  try { await api('/territorio', { cidade: c.cidade, vendedor_id: id }, 'PUT'); c.vendedor_id = id; erro.value = '' }
  catch (e) { erro.value = (e as Error).message; await carregar() }
}
onMounted(carregar)
</script>

<template>
  <section class="cartao">
    <h2>Divisão da área</h2>
    <p class="apoio">Só clientes de rua são divididos por cidade. Órgãos públicos ficam com Licitações; locadoras e grandes contas, com Corporativo.</p>
    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <div class="numeros"><div v-for="t in totais" :key="t.nome"><b>{{ t.clientes }}</b><span>{{ t.nome }} · {{ t.cidades }} cidades</span></div></div>
    <div class="rolagem"><table>
      <thead><tr><th>Cidade</th><th>Clientes</th><th>Responsável</th></tr></thead>
      <tbody><tr v-for="c in cidades" :key="c.cidade">
        <td>{{ c.cidade }}</td><td>{{ c.clientes }}</td>
        <td><select :value="c.vendedor_id ?? ''" :aria-label="'Responsável por ' + c.cidade" @change="mudar(c, $event)">
          <option value="">Sem responsável</option><option v-for="v in vendedores" :key="v.id" :value="v.id">{{ v.nome }}</option>
        </select></td>
      </tr></tbody>
    </table></div>
  </section>
</template>
