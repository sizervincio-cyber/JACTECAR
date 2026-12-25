import { reactive } from 'vue'

export interface Usuario { id: number; nome: string; papel: 'diretor' | 'gestor' | 'vendedor'; referencia?: string }
export interface Resumo { raiz: string; nome: string; cidade: string; score: number; faixa: string; acao: string; oferta: string; unidades: number; ciclo: string; dias: number; sinais: string[] }
export interface Ficha { nome: string; resumo: string; args?: string[]; perguntas?: string[]; objecoes?: [string, string][] }
export interface Dossie extends Resumo {
  cadastro: { vertical?: string; porte?: string; situacao?: string; bairro?: string; tel?: string; socios?: string[] } | null
  frota: { modelo: string; marca: string; unidades: number; ultimo: number; faixa: string; oferta: string | null; aderencia: string }[]
  historico: { tipo: string; motivo: string | null; nota: string | null; quando: string; autor: string }[]
  fichas: Record<string, Ficha | null>
}

export const sessao = reactive<{ usuario: Usuario | null; erro: string }>({ usuario: null, erro: '' })

export async function api<T>(rota: string, corpo?: unknown, metodo = corpo === undefined ? 'GET' : 'POST'): Promise<T> {
  let r: Response
  try {
    r = await fetch('/api' + rota, {
      method: metodo,
      headers: { 'x-requisicao': 'jac', ...(corpo ? { 'content-type': 'application/json' } : {}) },
      body: corpo ? JSON.stringify(corpo) : undefined,
    })
  } catch {
    throw new Error('Sem conexão com o servidor.')
  }
  const dados = await r.json().catch(() => ({}))
  if (!r.ok) {
    if (r.status === 401 && rota !== '/entrar') sessao.usuario = null
    throw new Error(typeof dados.detail === 'string' ? dados.detail : 'Não foi possível concluir.')
  }
  return dados as T
}
