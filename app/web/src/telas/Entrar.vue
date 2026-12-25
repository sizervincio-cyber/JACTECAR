<script setup lang="ts">
import { ref } from 'vue'
import { api } from '../api'
const emit = defineEmits<{ entrou: [] }>()
const login = ref(''), senha = ref(''), erro = ref(''), enviando = ref(false)
async function entrar() {
  erro.value = ''
  enviando.value = true
  try { await api('/entrar', { login: login.value, senha: senha.value }); emit('entrou') }
  catch (e) { erro.value = (e as Error).message }
  finally { enviando.value = false }
}
</script>

<template>
  <form class="entrar cartao" @submit.prevent="entrar">
    <h1>JAC Inteligência de Mercado</h1>
    <label>Login<input v-model="login" autocomplete="username" required autocapitalize="none" /></label>
    <label>Senha<input v-model="senha" type="password" autocomplete="current-password" required /></label>
    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <button class="primario" :disabled="enviando">{{ enviando ? 'Entrando…' : 'Entrar' }}</button>
  </form>
</template>
