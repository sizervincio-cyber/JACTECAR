<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, type Resumo } from '../api'
import Lista from '../comp/Lista.vue'
defineEmits<{ abrir: [raiz: string] }>()
const d = ref<{ total: number; fortes: number; visitar: Resumo[] } | null>(null), erro = ref('')
onMounted(async () => { try { d.value = await api('/mesa') } catch (e) { erro.value = (e as Error).message } })
</script>

<template>
  <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
  <p v-else-if="!d" class="centro">Carregando…</p>
  <template v-else>
    <div class="numeros">
      <div><b>{{ d.total.toLocaleString('pt-BR') }}</b><span>clientes na carteira</span></div>
      <div><b>{{ d.fortes }}</b><span>prioridade A ou A+</span></div>
    </div>
    <section class="cartao">
      <h2>Visitar esta semana</h2>
      <Lista v-if="d.visitar.length" :itens="d.visitar" @abrir="$emit('abrir', $event)" />
      <p v-else>Nenhum cliente na carteira. Peça ao gestor para atribuir cidades.</p>
    </section>
  </template>
</template>
