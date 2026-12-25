<script setup lang="ts">
import type { Resumo } from '../api'
defineProps<{ itens: Resumo[] }>()
defineEmits<{ abrir: [raiz: string] }>()
</script>

<template>
  <ul class="lista">
    <li v-for="c in itens" :key="c.raiz">
      <button @click="$emit('abrir', c.raiz)">
        <span class="nome">{{ c.nome }}</span>
        <span class="nota" :class="{ forte: c.faixa.startsWith('A') }">{{ c.faixa }}</span>
        <span class="det">{{ c.cidade }} · {{ c.oferta }} · {{ c.unidades }} un. · {{ c.acao }} · {{ c.ciclo }}</span>
        <span v-if="c.sinais.length" class="det sinais">{{ c.sinais.join(' · ') }}</span>
      </button>
    </li>
  </ul>
</template>
