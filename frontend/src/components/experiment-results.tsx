import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { loadExperimentResults, type ClassificationResult, type ExperimentResults } from '@/lib/experiment-data'

// Seção "Experimentos por divisão". Mostra os resultados dos scripts Python com divisões aleatórias
// 70/30, 75/25 e 80/20. Os números vêm prontos dos CSVs e valem para a base inteira: os filtros do
// painel não se aplicam aqui. Regressão e classificação ficam separadas porque as métricas não são
// comparáveis entre si.

const regressionColors: Record<string, string> = {
  Linear: '#087f6f',
  Polinomial: '#d48a19',
  'Linear (baseline temporal)': '#8a9490',
}

const decimal = (value: number | null, digits = 3) =>
  value === null || Number.isNaN(value) ? 'N/D' : value.toLocaleString('pt-BR', { minimumFractionDigits: digits, maximumFractionDigits: digits })
const currency = (value: number) => `R$ ${decimal(value, 4)}`
const integer = (value: number) => (Number.isNaN(value) ? 'N/D' : value.toLocaleString('pt-BR'))

const alertCount = (count: number | null, rate: number | null) =>
  count === null || rate === null ? 'N/D' : `${integer(count)} (${decimal(rate * 100, 2)}%)`

function ConfusionMatrix({ result }: { result: ClassificationResult }) {
  const max = Math.max(result.tn, result.fp, result.fn, result.tp, 1)
  const cell = (value: number, label: string, correct: boolean) => {
    // Intensidade limitada para o texto escuro continuar legível na célula mais cheia.
    const intensity = 0.1 + 0.25 * (value / max)
    return (
      <div
        className="flex flex-col items-center justify-center rounded-md border p-3 text-center"
        style={{ backgroundColor: correct ? `rgba(8, 127, 111, ${intensity})` : `rgba(212, 138, 25, ${intensity})` }}
      >
        <span className="text-xl font-semibold">{integer(value)}</span>
        <span className="text-[11px] text-foreground/75">{label}</span>
      </div>
    )
  }
  return (
    <figure className="min-w-0" aria-label={`Matriz de confusão: ${result.method}, divisão ${result.division}`}>
      <figcaption className="mb-2 text-sm font-medium">{result.method}</figcaption>
      <div className="grid grid-cols-[auto_1fr_1fr] gap-1.5 text-xs">
        <span />
        <span className="text-center text-muted-foreground">Previsto normal</span>
        <span className="text-center text-muted-foreground">Previsto acima</span>
        <span className="self-center pr-1 text-right text-muted-foreground">Real normal</span>
        {cell(result.tn, 'verdadeiro negativo', true)}
        {cell(result.fp, 'falso positivo', false)}
        <span className="self-center pr-1 text-right text-muted-foreground">Real acima</span>
        {cell(result.fn, 'falso negativo', false)}
        {cell(result.tp, 'verdadeiro positivo', true)}
      </div>
    </figure>
  )
}

export function ExperimentResultsSection() {
  const [data, setData] = useState<ExperimentResults | null>(null)
  const [error, setError] = useState('')
  const [division, setDivision] = useState('70/30')

  useEffect(() => {
    const controller = new AbortController()
    loadExperimentResults(controller.signal)
      .then(setData)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : 'Falha ao carregar os experimentos.')
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (data && window.location.hash === '#resultados-pessoa4') {
      document.getElementById('resultados-pessoa4')?.scrollIntoView()
    }
  }, [data])

  const header = (
    <CardHeader>
      <div className="flex flex-wrap items-center gap-2">
        <CardTitle>Experimentos por divisão</CardTitle>
        <Badge variant="secondary">Base inteira · não acompanha os filtros</Badge>
      </div>
      <CardDescription>
        Treino e teste sorteados com <code>train_test_split</code> (semente 42) nas proporções 70/30, 75/25 e 80/20.
        Para prever preços, o valor observado é o alvo. Os detectores usam esse valor para identificar preços atípicos.
      </CardDescription>
    </CardHeader>
  )

  if (error) return <Card>{header}<CardContent><p role="alert" className="text-sm text-rose-700">{error}</p></CardContent></Card>
  if (!data) return <Card>{header}<CardContent><p role="status" className="text-sm text-muted-foreground">Carregando experimentos…</p></CardContent></Card>

  const divisions = data.divisions.map((d) => d.name)
  const regressionMethods = [...new Set(data.regression.map((r) => r.method))]
  const rmseChart = divisions.map((name) => ({
    division: name,
    ...Object.fromEntries(data.regression.filter((r) => r.division === name).map((r) => [r.method, r.rmse])),
  }))
  const overfitting = data.overfitting.filter((r) => r.division === division).sort((a, b) => a.degree - b.degree)
  const classification = data.classification
  const matrices = classification.filter((r) => r.division === division && r.method !== 'Referência: classe majoritária')
  const logistic = classification.filter((r) => r.method === 'Logística')
  const prevalence = logistic.length
    ? logistic.reduce((sum, r) => sum + r.positivesTest, 0) / logistic.reduce((sum, r) => sum + r.testSize, 0)
    : null

  return (
    <Card>
      {header}
      <CardContent className="space-y-7">
        {/* Tamanho de cada divisão (Pessoa 1). */}
        <div className="grid gap-3 sm:grid-cols-3">
          {data.divisions.map((d) => (
            <div key={d.name} className="rounded-md border bg-muted/40 p-4">
              <p className="text-sm font-medium">Divisão {d.name}</p>
              <p className="mt-2 text-2xl font-semibold">{integer(d.train)} <span className="text-base font-normal text-muted-foreground">/ {integer(d.test)}</span></p>
              <p className="text-xs text-muted-foreground">registros de treino / teste · {integer(d.total)} aptos</p>
            </div>
          ))}
        </div>

        {/* Regressão linear e polinomial (Pessoa 2). */}
        <section className="space-y-3" aria-labelledby="exp-regressao">
          <div>
            <h3 id="exp-regressao" className="text-base font-semibold">Regressão: prever o preço</h3>
            <p className="text-xs text-muted-foreground">Erro em reais no conjunto de teste. Quanto menor o MAE e o RMSE, e mais perto de 1 o R², melhor.</p>
          </div>
          <div className="h-60" aria-label="Gráfico do RMSE de teste por divisão e método">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={rmseChart} margin={{ top: 8, right: 8, left: -8, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke="#e7e9e8" />
                <XAxis dataKey="division" tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: '#66706d' }} />
                <YAxis tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: '#66706d' }} tickFormatter={(v) => `R$ ${decimal(Number(v), 2)}`} />
                <Tooltip formatter={(value) => currency(Number(value))} contentStyle={{ borderRadius: 6, borderColor: '#dfe3e1', fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                {regressionMethods.map((method) => (
                  <Bar key={method} dataKey={method} name={`${method} (RMSE)`} fill={regressionColors[method] ?? '#3b6fb6'} radius={[4, 4, 0, 0]} isAnimationActive={false} />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader><TableRow><TableHead>Método</TableHead><TableHead>Divisão</TableHead><TableHead>Grau</TableHead><TableHead>MAE</TableHead><TableHead>RMSE</TableHead><TableHead>R²</TableHead></TableRow></TableHeader>
              <TableBody>
                {data.regression.map((r) => (
                  <TableRow key={`${r.method}-${r.division}`}>
                    <TableCell className="whitespace-nowrap">{r.method}</TableCell>
                    <TableCell>{r.division}</TableCell>
                    <TableCell>{r.degree}</TableCell>
                    <TableCell className="whitespace-nowrap">{currency(r.mae)}</TableCell>
                    <TableCell className="whitespace-nowrap">{currency(r.rmse)}</TableCell>
                    <TableCell>{decimal(r.r2, 4)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <p className="text-xs leading-5 text-muted-foreground">
            O grau do polinômio é escolhido por validação cruzada dentro do treino, sem olhar o teste. A baseline temporal
            (uma reta preço × tempo por produto) serve de referência.
          </p>
        </section>

        {/* Seletor de divisão usado nos detalhes abaixo. */}
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Divisão exibida nos detalhes">
          <span className="text-sm font-medium">Detalhar divisão:</span>
          {divisions.map((name) => (
            <Button key={name} size="sm" variant={name === division ? 'default' : 'outline'} aria-pressed={name === division} onClick={() => setDivision(name)}>{name}</Button>
          ))}
        </div>

        <details className="rounded-md border p-3">
          <summary className="cursor-pointer text-sm font-semibold">Sobreajuste por grau do polinômio ({division})</summary>
          <div className="mt-3 overflow-x-auto">
            <Table>
              <TableHeader><TableRow><TableHead>Grau</TableHead><TableHead>RMSE treino</TableHead><TableHead>RMSE validação cruzada</TableHead><TableHead>RMSE teste</TableHead><TableHead /></TableRow></TableHeader>
              <TableBody>
                {overfitting.map((r) => (
                  <TableRow key={r.degree}>
                    <TableCell>{r.degree === 1 ? '1 (linear)' : r.degree}</TableCell>
                    <TableCell className="whitespace-nowrap">{currency(r.rmseTrain)}</TableCell>
                    <TableCell className="whitespace-nowrap">{currency(r.rmseValidation)}</TableCell>
                    <TableCell className="whitespace-nowrap">{currency(r.rmseTest)}</TableCell>
                    <TableCell>{r.chosen && <Badge>Escolhido</Badge>}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <p className="mt-2 text-xs text-muted-foreground">Erro de treino caindo enquanto o de validação sobe indica sobreajuste.</p>
        </details>

        {/* Regressão logística (Pessoa 3). */}
        <section className="space-y-3" aria-labelledby="exp-classificacao">
          <div>
            <h3 id="exp-classificacao" className="text-base font-semibold">Classificação: preço acima do mercado</h3>
            <p className="text-xs text-muted-foreground">
              Regressão logística prevê se o posto vai cobrar mais de 3% acima da mediana dos outros postos no mesmo produto e dia.
            </p>
          </div>
          <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-xs leading-5 text-amber-950">
            <strong>Rótulo proxy, não irregularidade confirmada.</strong> A base não tem casos verificados de abuso. O rótulo
            é uma regra de preço, e as métricas medem a concordância com essa regra. Cerca de{' '}
            {prevalence === null ? 'N/D' : `${decimal(prevalence * 100, 1)}%`} dos registros de teste estão acima do mercado.
            Por isso a acurácia engana: prever sempre “normal” já acerta mais de 90%.
          </div>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader><TableRow><TableHead>Método</TableHead><TableHead>Divisão</TableHead><TableHead>Acurácia</TableHead><TableHead>Precisão</TableHead><TableHead>Recall</TableHead><TableHead>F1 (IC 95%)</TableHead><TableHead>PR AUC</TableHead></TableRow></TableHeader>
              <TableBody>
                {classification.map((r) => (
                  <TableRow key={`${r.method}-${r.division}`} className={r.method === 'Logística' ? 'font-medium' : undefined}>
                    <TableCell className="whitespace-nowrap">{r.method}</TableCell>
                    <TableCell>{r.division}</TableCell>
                    <TableCell>{decimal(r.accuracy)}</TableCell>
                    <TableCell>{decimal(r.precision)}</TableCell>
                    <TableCell>{decimal(r.recall)}</TableCell>
                    <TableCell className="whitespace-nowrap">
                      {decimal(r.f1)}
                      {r.f1Low !== null && r.f1High !== null && r.f1High > 0 && <span className="text-muted-foreground"> ({decimal(r.f1Low, 2)} a {decimal(r.f1High, 2)})</span>}
                    </TableCell>
                    <TableCell>{decimal(r.prAuc)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <div>
            <h4 className="mb-2 text-sm font-semibold">Matrizes de confusão no teste ({division})</h4>
            <div className="grid gap-5 md:grid-cols-2">
              {matrices.map((r) => <ConfusionMatrix key={r.method} result={r} />)}
            </div>
          </div>
          <p className="text-xs leading-5 text-muted-foreground">
            A regra simples não aprende nada: compara o preço anterior do posto com a mediana dos outros postos no dia. Os
            intervalos de F1 das três divisões se sobrepõem, então os dados não mostram que uma proporção seja melhor.
            Hiperparâmetros escolhidos por validação cruzada no treino. Detalhes em <code className="break-all">experimentos/classificacao/resumo_classificacao.md</code>.
          </p>
        </section>

        <section id="resultados-pessoa4" className="space-y-4 scroll-mt-4" aria-labelledby="exp-random-forest">
          <div>
            <h3 id="exp-random-forest" className="text-base font-semibold">Random Forest: erro médio por protocolo</h3>
            <p className="text-xs text-muted-foreground">MAE em reais. O teste temporal avalia coletas posteriores às de treino e calibração.</p>
          </div>
          <div className="h-60" aria-label="Gráfico do erro médio do Random Forest por protocolo">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.forestMae} margin={{ top: 22, right: 8, left: -4, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke="#e7e9e8" />
                <XAxis dataKey="protocol" tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: '#66706d' }} />
                <YAxis width={62} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: '#66706d' }}
                  tickFormatter={(v) => `R$ ${decimal(Number(v), 2)}`} />
                <Tooltip formatter={(value) => currency(Number(value))} />
                <Bar dataKey="mae" name="MAE" radius={[4, 4, 0, 0]} isAnimationActive={false}>
                  {data.forestMae.map((row) => (
                    <Cell key={row.protocol} fill={row.protocol === 'Teste temporal' ? '#d48a19' : '#087f6f'} />
                  ))}
                  <LabelList dataKey="mae" position="top" fontSize={10} formatter={(value) => currency(Number(value))} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <ul className="sr-only">
            {data.forestMae.map((row) => (
              <li key={row.protocol}>{row.protocol}: MAE de {currency(row.mae)} em {integer(row.evaluated)} registros.</li>
            ))}
          </ul>

          <div>
            <h3 id="exp-alertas" className="text-base font-semibold">Isolation Forest e K-Means: alertas por divisão</h3>
            <p className="text-xs text-muted-foreground">Semente 42. As porcentagens indicam a parcela dos registros avaliados que cada modelo sinalizou.</p>
          </div>
          <Table aria-labelledby="exp-alertas">
            <TableHeader>
              <TableRow>
                <TableHead>Divisão</TableHead>
                <TableHead>Avaliados por ambos</TableHead>
                <TableHead>Isolation Forest</TableHead>
                <TableHead>K-Means</TableHead>
                <TableHead>Alertas em comum</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.detectorAlerts.map((row) => (
                <TableRow key={row.division}>
                  <TableCell>{row.division}</TableCell>
                  <TableCell>{integer(row.evaluated)}</TableCell>
                  <TableCell>{alertCount(row.isolationAlerts, row.isolationRate)}</TableCell>
                  <TableCell>{alertCount(row.kmeansAlerts, row.kmeansRate)}</TableCell>
                  <TableCell>{integer(row.sharedAlerts)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-xs text-muted-foreground">Os alertas indicam registros para revisão. A confirmação de uma anomalia depende de evidências sobre o caso.</p>
        </section>

        <p className="border-t pt-4 text-xs leading-5 text-muted-foreground">
          A divisão aleatória coloca coletas do mesmo posto e de datas próximas tanto no treino quanto no teste, o que tende
          a deixar os resultados otimistas. Para prever preços futuros, a referência continua sendo a avaliação temporal do
          Random Forest, mostrada no gráfico.
        </p>
      </CardContent>
    </Card>
  )
}
