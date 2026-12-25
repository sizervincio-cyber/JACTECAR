<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, type Dossie } from '../api'
const props = defineProps<{ raiz: string }>()
const emit = defineEmits<{ fechar: [] }>()
const d = ref<Dossie | null>(null), erro = ref(''), aviso = ref(''), salvando = ref(false)
const tipo = ref('visita'), motivo = ref(''), nota = ref(''), dlg = ref<HTMLDialogElement>()
const ficha = computed(() => d.value?.fichas[d.value.oferta] ?? null)
const mensagem = computed(() => ficha.value
  ? `Olá! Sou da Tecar, concessionária JAC. Gostaria de apresentar o JAC ${ficha.value.nome}: ${ficha.value.resumo} Podemos marcar uma conversa?`
  : '')
async function carregar() { try { d.value = await api('/clientes/' + props.raiz) } catch (e) { erro.value = (e as Error).message } }
async function registrar() {
  salvando.value = true; erro.value = ''; aviso.value = ''
  try {
    await api(`/clientes/${props.raiz}/atividades`, { tipo: tipo.value, motivo: motivo.value || null, nota: nota.value || null })
    motivo.value = ''; nota.value = ''; aviso.value = 'Registrado.'
    await carregar()
  } catch (e) { erro.value = (e as Error).message }
  finally { salvando.value = false }
}
async function copiar() {
  try { await navigator.clipboard.writeText(mensagem.value); aviso.value = 'Mensagem copiada.' }
  catch { aviso.value = 'Selecione o texto e copie.' }
}
onMounted(() => { dlg.value?.showModal(); carregar() })
</script>

<template>
  <dialog ref="dlg" class="dossie" aria-label="Dossiê de visita" @close="emit('fechar')">
    <button class="leve fechar" @click="dlg?.close()">Fechar</button>
    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-if="!d && !erro" class="centro">Carregando…</p>
    <template v-if="d">
      <h2>{{ d.nome }}</h2>
      <p class="apoio">{{ d.cidade }} · {{ d.faixa }} ({{ d.score.toLocaleString('pt-BR') }}) · {{ d.acao }} · {{ d.ciclo }}</p>
      <p v-if="d.cadastro">{{ [d.cadastro.vertical, d.cadastro.porte, d.cadastro.situacao, d.cadastro.bairro].filter(Boolean).join(' · ') }}<br>
        <template v-if="d.cadastro.tel">Telefone cadastral: <a :href="'tel:' + d.cadastro.tel.replace(/\D/g, '')">{{ d.cadastro.tel }}</a><br></template>
        <template v-if="d.cadastro.socios?.length">Sócios: {{ d.cadastro.socios.join(', ') }}</template></p>

      <section class="cartao">
        <h3>Registrar</h3>
        <form class="filtros" @submit.prevent="registrar">
          <label>O que aconteceu<select v-model="tipo"><option value="contato">Contato</option><option value="visita">Visita</option><option value="proposta">Proposta</option><option value="ganho">Ganho</option><option value="perda">Perda</option></select></label>
          <label v-if="tipo === 'perda'">Motivo<select v-model="motivo" required><option value="">Escolha</option><option>Preço</option><option>Crédito</option><option>Peças e pós-venda</option><option>Marca nova</option><option>Ficou com a marca atual</option><option>Sem compra prevista</option></select></label>
          <label class="largo">Observação (sem CPF ou dado pessoal)<input v-model="nota" maxlength="1000" /></label>
          <button class="primario" :disabled="salvando">{{ salvando ? 'Salvando…' : 'Salvar' }}</button>
        </form>
        <p aria-live="polite">{{ aviso }}</p>
        <ul v-if="d.historico.length"><li v-for="(h, i) in d.historico" :key="i">{{ new Date(h.quando + 'Z').toLocaleDateString('pt-BR') }} · {{ h.tipo }}<template v-if="h.motivo"> ({{ h.motivo }})</template> · {{ h.autor }}<template v-if="h.nota">: {{ h.nota }}</template></li></ul>
      </section>

      <section class="cartao">
        <h3>Frota registrada</h3>
        <div class="rolagem"><table>
          <thead><tr><th>Modelo atual</th><th>Un.</th><th>Último ano</th><th>JAC a ofertar</th></tr></thead>
          <tbody><tr v-for="f in d.frota" :key="f.modelo"><td>{{ f.modelo }}<small>{{ f.marca }} · {{ f.faixa }}</small></td><td>{{ f.unidades }}</td><td>{{ f.ultimo }}</td><td>{{ f.oferta ? `${f.oferta} (${f.aderencia.toLowerCase()})` : 'Sem oferta' }}</td></tr></tbody>
        </table></div>
      </section>

      <section v-if="ficha" class="cartao">
        <h3>Como argumentar: {{ ficha.nome }}</h3>
        <ul v-if="ficha.args"><li v-for="a in ficha.args" :key="a">{{ a }}</li></ul>
        <template v-if="ficha.perguntas"><h4>Perguntas</h4><ul><li v-for="p in ficha.perguntas" :key="p">{{ p }}</li></ul></template>
        <template v-if="ficha.objecoes"><h4>Objeções</h4><p v-for="[o, r] in ficha.objecoes" :key="o"><b>{{ o }}</b><br>{{ r }}</p></template>
        <h4>Mensagem</h4>
        <p class="mensagem">{{ mensagem }}</p>
        <button class="leve" @click="copiar">Copiar para o WhatsApp</button>
      </section>
    </template>
  </dialog>
</template>
