// Resultados dos experimentos com divisões aleatórias (70/30, 75/25 e 80/20).
// Os CSVs são gerados pelos scripts Python, sobre a base inteira:
//   prepara-subsets.py          -> experimentos/subsets/relatorio_divisoes.csv
//   regressao_experimentos.py   -> experimentos/regressao/*.csv
//   classificacao_logistica.py  -> experimentos/classificacao/metricas_classificacao.csv
// Por isso não acompanham os filtros do painel.
import Papa from 'papaparse'
import divisionsUrl from '../../../experimentos/subsets/relatorio_divisoes.csv?url'
import regressionUrl from '../../../experimentos/regressao/metricas_regressao.csv?url'
import overfittingUrl from '../../../experimentos/regressao/sobreajuste_grau_polinomial.csv?url'
import classificationUrl from '../../../experimentos/classificacao/metricas_classificacao.csv?url'

import methodsUrl from '../../../experimentos/pessoa4/metricas.csv?url'
import agreementUrl from '../../../experimentos/pessoa4/concordancia_estabilidade.csv?url'

type Row = Record<string, string | undefined>

export type Division = { name: string; train: number; test: number; total: number; seed: string }

export type RegressionResult = {
  method: string
  division: string
  trainSize: number
  testSize: number
  degree: number
  mae: number
  rmse: number
  r2: number
  notes: string
}

export type OverfittingResult = {
  division: string
  degree: number
  rmseTrain: number
  rmseValidation: number
  rmseTest: number
  chosen: boolean
}

export type ClassificationResult = {
  method: string
  division: string
  trainSize: number
  testSize: number
  label: string
  positivesTest: number
  accuracy: number
  balancedAccuracy: number
  precision: number
  recall: number
  f1: number
  f1Low: number | null
  f1High: number | null
  prAuc: number | null
  tn: number
  fp: number
  fn: number
  tp: number
  hyperparameters: string
}

export type ExperimentResults = {
  divisions: Division[]
  regression: RegressionResult[]
  overfitting: OverfittingResult[]
  classification: ClassificationResult[]
  forestMae: { protocol: string; mae: number; evaluated: number }[]
  detectorAlerts: {
    division: string
    evaluated: number
    sharedAlerts: number
    isolationAlerts: number | null
    isolationRate: number | null
    kmeansAlerts: number | null
    kmeansRate: number | null
  }[]
}

// CSVs do Python: separador ";" e vírgula decimal.
function num(value?: string) {
  const number = Number((value ?? '').replace(',', '.'))
  return Number.isFinite(number) ? number : NaN
}

function optionalNum(value?: string) {
  if (!value?.trim()) return null
  const number = num(value)
  return Number.isNaN(number) ? null : number
}

// "70%" + "30%" -> "70/30"; "0,7" + "0,3" -> "70/30".
function divisionName(train?: string, test?: string) {
  const pct = (v?: string) => {
    const n = num((v ?? '').replace('%', ''))
    return Math.round(n <= 1 ? n * 100 : n)
  }
  return `${pct(train)}/${pct(test)}`
}

async function loadCsv(url: string, required: string[], signal?: AbortSignal) {
  const response = await fetch(url, { signal })
  if (!response.ok) throw new Error('Não foi possível carregar os resultados dos experimentos.')
  const parsed = Papa.parse<Row>(await response.text(), {
    delimiter: ';',
    header: true,
    skipEmptyLines: true,
    transformHeader: (header) => header.replace(/^﻿/, '').trim(),
  })
  if (parsed.errors.length || required.some((key) => !parsed.meta.fields?.includes(key))) {
    throw new Error('Os resultados dos experimentos estão incompletos. Execute novamente os scripts de experimentos.')
  }
  return parsed.data
}

export async function loadExperimentResults(signal?: AbortSignal): Promise<ExperimentResults> {
  const [divisions, regression, overfitting, classification, methods, agreement] = await Promise.all([
    loadCsv(divisionsUrl, ['percentual_treino', 'percentual_teste', 'n_treino', 'n_teste'], signal),
    loadCsv(regressionUrl, ['Método', 'Treino', 'Teste', 'MAE', 'RMSE', 'R2'], signal),
    loadCsv(overfittingUrl, ['Divisão', 'Grau', 'RMSE treino', 'RMSE teste', 'Escolhido'], signal),
    loadCsv(classificationUrl, ['Método', 'Treino', 'Teste', 'Acurácia', 'Precisão', 'Recall', 'F1', 'VN', 'FP', 'FN', 'VP'], signal),
    loadCsv(methodsUrl, ['protocolo', 'divisao', 'metodo', 'semente_modelo', 'mae', 'avaliados', 'sinalizados', 'taxa_sinalizacao'], signal),
    loadCsv(agreementUrl, ['tipo', 'divisao', 'semente_a', 'semente_b', 'avaliados_em_comum', 'alertas_em_comum'], signal),
  ])

  const reference = methods.filter((r) => r.semente_modelo === '42')
  const detector = (row: Row, method: string) =>
    reference.find((r) => r.protocolo === 'aleatório' && r.divisao === row.divisao && r.metodo === method)

  return {
    forestMae: reference.filter((r) => r.metodo === 'Random Forest Regressor').map((r) => ({
      protocol: r.protocolo === 'temporal' ? 'Teste temporal' : (r.divisao ?? '').replace('_', '/'),
      mae: num(r.mae),
      evaluated: num(r.avaliados),
    })),
    detectorAlerts: agreement
      .filter((r) => r.tipo === 'entre métodos' && r.semente_a === '42' && r.semente_b === '42')
      .map((r) => {
        const isolation = detector(r, 'Isolation Forest')
        const kmeans = detector(r, 'K-Means')
        return {
          division: (r.divisao ?? '').replace('_', '/'),
          evaluated: num(r.avaliados_em_comum),
          sharedAlerts: num(r.alertas_em_comum),
          isolationAlerts: optionalNum(isolation?.sinalizados),
          isolationRate: optionalNum(isolation?.taxa_sinalizacao),
          kmeansAlerts: optionalNum(kmeans?.sinalizados),
          kmeansRate: optionalNum(kmeans?.taxa_sinalizacao),
        }
      }),
    divisions: divisions.map((r) => ({
      name: divisionName(r.percentual_treino, r.percentual_teste),
      train: num(r.n_treino),
      test: num(r.n_teste),
      total: num(r.total),
      seed: r.semente ?? '',
    })),
    regression: regression.map((r) => ({
      method: r['Método'] ?? '',
      division: divisionName(r.Treino, r.Teste),
      trainSize: num(r['N treino']),
      testSize: num(r['N teste']),
      degree: num(r.Grau),
      mae: num(r.MAE),
      rmse: num(r.RMSE),
      r2: num(r.R2),
      notes: r['Observações'] ?? '',
    })),
    overfitting: overfitting.map((r) => ({
      division: r['Divisão'] ?? '',
      degree: num(r.Grau),
      rmseTrain: num(r['RMSE treino']),
      rmseValidation: num(r['RMSE validação cruzada (treino)']),
      rmseTest: num(r['RMSE teste']),
      chosen: r.Escolhido?.toLowerCase() === 'true',
    })),
    classification: classification.map((r) => ({
      method: r['Método'] ?? '',
      division: divisionName(r.Treino, r.Teste),
      trainSize: num(r['N treino']),
      testSize: num(r['N teste']),
      label: r['Rótulo'] ?? '',
      positivesTest: num(r['Positivos teste']),
      accuracy: num(r['Acurácia']),
      balancedAccuracy: num(r['Acurácia balanceada']),
      precision: num(r['Precisão']),
      recall: num(r.Recall),
      f1: num(r.F1),
      f1Low: optionalNum(r['F1 IC95% inferior']),
      f1High: optionalNum(r['F1 IC95% superior']),
      prAuc: optionalNum(r['PR AUC']),
      tn: num(r.VN),
      fp: num(r.FP),
      fn: num(r.FN),
      tp: num(r.VP),
      hyperparameters: r['Hiperparâmetros'] ?? '',
    })),
  }
}
