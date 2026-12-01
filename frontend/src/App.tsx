// Tela principal do painel. Fluxo dos dados:
//   FuelApp baixa o CSV -> App guarda os filtros -> `filtered` alimenta indicadores, gráficos,
//   comparação de métodos e tabela -> RecordDetails mostra uma coleta e sua revisão.
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  ArrowDownToLine,
  Building2,
  CalendarDays,
  ChartNoAxesCombined,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  Droplets,
  Eye,
  FilterX,
  Fuel,
  MapPin,
  RefreshCw,
  SearchCheck,
  TrendingDown,
  TriangleAlert,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip as ChartTooltip,
  XAxis,
  YAxis,
} from 'recharts'
import Papa from 'papaparse'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { loadFuelRecords, methodKeys, methodLabels, type FuelRecord } from '@/lib/fuel-data'
import { MethodComparison } from '@/components/method-comparison'
import { ExperimentResultsSection } from '@/components/experiment-results'
import { RecordReview } from '@/components/record-review'
import { ReviewProvider } from '@/lib/reviews'
import { useReviews, recordKey, reviewLabels, fingerprint } from '@/lib/review-store'

// Valor interno dos filtros para a opção "todos"; não coincide com nenhum valor real da base.
const ALL = '__all__'

// Formatadores compartilhados mantêm moeda, números e meses no padrão brasileiro.
const currency = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })
const integer = new Intl.NumberFormat('pt-BR')
const monthFormatter = new Intl.DateTimeFormat('pt-BR', { month: 'short', year: '2-digit' })

function unique(values: string[]) {
  return [...new Set(values)].sort((a, b) => a.localeCompare(b, 'pt-BR'))
}

function toInputDate(date: Date) {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function median(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b)
  const middle = Math.floor(sorted.length / 2)
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2
}

function shortName(name: string) {
  return name.length > 22 ? `${name.slice(0, 21)}…` : name
}

function formatCnpj(value: string) {
  const digits = value.replace(/\D/g, '').padStart(14, '0')
  return digits.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, '$1.$2.$3/$4-$5')
}

const productColors: Record<string, string> = {
  ETANOL: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  GASOLINA: 'border-sky-200 bg-sky-50 text-sky-700',
  'GASOLINA ADITIVADA': 'border-amber-200 bg-amber-50 text-amber-800',
  DIESEL: 'border-slate-300 bg-slate-100 text-slate-700',
  'DIESEL S10': 'border-violet-200 bg-violet-50 text-violet-700',
  GNV: 'border-cyan-200 bg-cyan-50 text-cyan-800',
}

function productColor(product: string) {
  return productColors[product] ?? 'border-neutral-200 bg-neutral-50 text-neutral-700'
}

function optionalCurrency(value: number | null) {
  return value === null ? 'Não disponível' : currency.format(value)
}

function optionalPercentage(value: number | null) {
  if (value === null) return 'Não disponível'
  const signal = value > 0 ? '+' : ''
  return `${signal}${value.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`
}

function variationColor(value: number | null) {
  if (value === null || value === 0) return 'text-muted-foreground'
  return value > 0 ? 'text-rose-700' : 'text-teal-700'
}

type FilterSelectProps = {
  label: string
  value: string
  options: string[]
  placeholder: string
  onChange: (value: string) => void
}

function FilterSelect({ label, value, options, placeholder, onChange }: FilterSelectProps) {
  return (
    <label className="grid min-w-0 gap-1.5 text-xs font-medium text-muted-foreground">
      {label}
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger aria-label={label}><SelectValue placeholder={placeholder} /></SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL}>{placeholder}</SelectItem>
          {options.map((option) => <SelectItem key={option} value={option}>{option}</SelectItem>)}
        </SelectContent>
      </Select>
    </label>
  )
}

type StatCardProps = {
  label: string
  value: string
  detail: string
  icon: ReactNode
  accent?: 'teal' | 'amber' | 'red' | 'blue'
}

const accents = {
  teal: 'bg-teal-50 text-teal-700',
  amber: 'bg-amber-50 text-amber-700',
  red: 'bg-rose-50 text-rose-700',
  blue: 'bg-sky-50 text-sky-700',
}

function StatCard({ label, value, detail, icon, accent = 'teal' }: StatCardProps) {
  return (
    <Card className="min-w-0">
      <CardContent className="flex items-start justify-between gap-3 p-4 sm:p-5">
        <div className="min-w-0">
          <p className="text-xs font-medium text-muted-foreground">{label}</p>
          <p className="mt-2 truncate text-2xl font-semibold text-foreground">{value}</p>
          <p className="mt-1 min-h-8 text-[11px] leading-4 text-muted-foreground">{detail}</p>
        </div>
        <span className={`flex size-9 shrink-0 items-center justify-center rounded-md ${accents[accent]}`}>{icon}</span>
      </CardContent>
    </Card>
  )
}

// Painel com os dados já carregados. useMemo evita recalcular listas e gráficos sem necessidade:
// cada bloco só roda de novo quando mudam as dependências indicadas no fim dele.
function App({ fuelRecords }: { fuelRecords: FuelRecord[] }) {
  const { reviews } = useReviews()
  // Opções disponíveis nos filtros, extraídas diretamente da base carregada.
  const products = useMemo(() => unique(fuelRecords.map((item) => item.product)), [fuelRecords])
  const stations = useMemo(() => unique(fuelRecords.map((item) => item.station)), [fuelRecords])
  const neighborhoods = useMemo(() => unique(fuelRecords.map((item) => item.neighborhood)), [fuelRecords])
  const brands = useMemo(() => unique(fuelRecords.map((item) => item.brand)), [fuelRecords])
  const totalStations = useMemo(() => new Set(fuelRecords.map((item) => item.cnpj)).size, [fuelRecords])
  const minDataDate = useMemo(() => new Date(Math.min(...fuelRecords.map((item) => item.date.getTime()))), [fuelRecords])
  const maxDataDate = useMemo(() => new Date(Math.max(...fuelRecords.map((item) => item.date.getTime()))), [fuelRecords])

  const [product, setProduct] = useState(ALL)
  const [station, setStation] = useState(ALL)
  const [neighborhood, setNeighborhood] = useState(ALL)
  const [brand, setBrand] = useState(ALL)
  const [startDate, setStartDate] = useState(toInputDate(minDataDate))
  const [endDate, setEndDate] = useState(toInputDate(maxDataDate))
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [recordStatus, setRecordStatus] = useState(ALL)

  // O botão de limpeza só aparece quando o usuário altera o recorte inicial.
  const hasActiveFilters =
    recordStatus !== ALL ||
    product !== ALL ||
    station !== ALL ||
    neighborhood !== ALL ||
    brand !== ALL ||
    startDate !== toInputDate(minDataDate) ||
    endDate !== toInputDate(maxDataDate)

  // Aplica todos os filtros antes de calcular indicadores, gráficos e tabela.
  const filtered = useMemo(() => {
    const start = new Date(`${startDate}T00:00:00`)
    const end = new Date(`${endDate}T23:59:59`)
    return fuelRecords.filter((item) =>
      (product === ALL || item.product === product) &&
      (station === ALL || item.station === station) &&
      (neighborhood === ALL || item.neighborhood === neighborhood) &&
      (brand === ALL || item.brand === brand) &&
      item.date >= start && item.date <= end,
    )
  }, [brand, endDate, neighborhood, product, startDate, station, fuelRecords])

  // Calcula os indicadores resumidos apresentados no topo do painel.
  const stats = useMemo(() => {
    if (!filtered.length) return { average: 0, minimum: 0, maximum: 0, stations: 0 }
    const prices = filtered.map((item) => item.price)
    return {
      average: prices.reduce((sum, price) => sum + price, 0) / prices.length,
      minimum: Math.min(...prices),
      maximum: Math.max(...prices),
      stations: new Set(filtered.map((item) => item.cnpj)).size,
    }
  }, [filtered])

  // Agrupa os preços por mês para comparar média e mediana ao longo do tempo.
  const timeline = useMemo(() => {
    const groups = new Map<string, { date: Date; prices: number[] }>()
    filtered.forEach((item) => {
      const key = `${item.date.getFullYear()}-${String(item.date.getMonth() + 1).padStart(2, '0')}`
      const current = groups.get(key) ?? { date: new Date(item.date.getFullYear(), item.date.getMonth(), 1), prices: [] }
      current.prices.push(item.price)
      groups.set(key, current)
    })
    return [...groups.entries()]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([, group]) => ({
        month: monthFormatter.format(group.date).replace('.', ''),
        media: Number((group.prices.reduce((sum, price) => sum + price, 0) / group.prices.length).toFixed(2)),
        mediana: Number(median(group.prices).toFixed(2)),
      }))
  }, [filtered])

  // Agrupa por CNPJ para não misturar postos diferentes com o mesmo nome de revenda.
  const stationComparison = useMemo(() => {
    const groups = new Map<string, FuelRecord[]>()
    filtered.forEach((item) => groups.set(item.cnpj, [...(groups.get(item.cnpj) ?? []), item]))
    return [...groups.entries()]
      .map(([cnpj, records]) => ({
        name: shortName(records[0].station),
        fullName: records[0].station,
        cnpj: formatCnpj(cnpj),
        brand: unique(records.map((item) => item.brand)).join(', '),
        average: Number((records.reduce((sum, item) => sum + item.price, 0) / records.length).toFixed(2)),
      }))
      .sort((a, b) => a.average - b.average)
      .slice(0, 8)
  }, [filtered])

  // Calcula o preço médio de cada bairro no recorte selecionado.
  const neighborhoodComparison = useMemo(() => {
    const groups = new Map<string, number[]>()
    filtered.forEach((item) => groups.set(item.neighborhood, [...(groups.get(item.neighborhood) ?? []), item.price]))
    return [...groups.entries()]
      .map(([name, prices]) => ({
        name: shortName(name),
        fullName: name,
        average: Number((prices.reduce((sum, price) => sum + price, 0) / prices.length).toFixed(2)),
      }))
      .sort((a, b) => a.average - b.average)
  }, [filtered])

  // Ordena as coletas mais recentes primeiro e separa apenas a página atual.
  // O filtro de sinalizações afeta só a tabela; os indicadores continuam usando `filtered`.
  const sortedRecords = useMemo(() => filtered.filter(record => {
    const flagged = methodKeys.filter(key => record.methods[key].evaluated && record.methods[key].anomaly)
    return recordStatus === ALL || (recordStatus === 'Pelo menos um método' && flagged.length > 0)
      || (recordStatus === 'Dois ou mais métodos' && flagged.length >= 2)
      || flagged.some(key => methodLabels[key] === recordStatus)
  }).sort((a, b) => b.date.getTime() - a.date.getTime()), [filtered, recordStatus])
  const pageCount = Math.max(1, Math.ceil(sortedRecords.length / pageSize))
  const currentPage = Math.min(page, pageCount)
  const paginatedRecords = useMemo(
    () => sortedRecords.slice((currentPage - 1) * pageSize, currentPage * pageSize),
    [currentPage, pageSize, sortedRecords],
  )

  function resetFilters() {
    setProduct(ALL)
    setStation(ALL)
    setNeighborhood(ALL)
    setBrand(ALL)
    setStartDate(toInputDate(minDataDate))
    setEndDate(toInputDate(maxDataDate))
    setPage(1)
    setRecordStatus(ALL)
  }

  // Exporta somente os registros do recorte atual no mesmo padrão CSV da base.
  // tableOnly também aplica o filtro de sinalizações. escapeFormulae impede que o Excel execute
  // texto como fórmula, e a marca BOM inicial faz o Excel reconhecer os acentos em UTF-8.
  function downloadFiltered(tableOnly = false) {
    const rows = (tableOnly ? sortedRecords : filtered).map((item) => ({
      Revenda: item.station,
      'CNPJ da Revenda': item.cnpj,
      Bairro: item.neighborhood,
      Produto: item.product,
      'Data da Coleta': item.dateLabel,
      'Valor de Venda': item.price.toFixed(2).replace('.', ','),
      Bandeira: item.brand,
      revisao: reviews[recordKey(item)] ? reviewLabels[reviews[recordKey(item)].status] : 'Pendente',
      observacoes_revisao: reviews[recordKey(item)]?.note ?? '',
      data_revisao: reviews[recordKey(item)]?.updatedAt ?? '',
      revisao_desatualizada: reviews[recordKey(item)] ? reviews[recordKey(item)].fingerprint !== fingerprint(item) : false,
      ...Object.fromEntries(methodKeys.flatMap(key => [
        [`utilizado_${key}`, item.methods[key].evaluated],
        [`anomalia_${key}`, item.methods[key].evaluated ? item.methods[key].anomaly : ''],
        [`pontuacao_${key}`, item.methods[key].score ?? ''],
      ])),
    }))
    const csv = Papa.unparse(rows, { delimiter: ';', escapeFormulae: true })
    const url = URL.createObjectURL(new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8' }))
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'precos_aracaju_filtrados.csv'
    anchor.click()
    URL.revokeObjectURL(url)
  }

  return (
    <TooltipProvider>
      <div className="min-h-screen bg-background text-foreground">
        {/* Identificação do painel e ação de exportação rápida. */}
        <header className="border-b bg-card">
          <div className="mx-auto flex min-h-16 max-w-[1600px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
            <div className="flex min-w-0 items-center gap-3">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground"><Fuel className="size-5" /></span>
              <div className="min-w-0">
                <h1 className="truncate text-base font-semibold">Radar de Preços</h1>
                <p className="truncate text-xs text-muted-foreground">Combustíveis em Aracaju</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Badge className="hidden sm:inline-flex"><span className="mr-1.5 size-1.5 rounded-full bg-teal-600" />Base atualizada</Badge>
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button variant="outline" size="icon" onClick={() => downloadFiltered()} aria-label="Baixar dados filtrados"><ArrowDownToLine /></Button>
                </TooltipTrigger>
                <TooltipContent>Baixar dados filtrados</TooltipContent>
              </Tooltip>
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-[1600px] px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
          <div className="mb-5 flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
            <div>
              <div className="mb-1 flex items-center gap-2 text-xs font-medium text-primary"><MapPin className="size-3.5" />ARACAJU, SERGIPE</div>
              <h2 className="text-xl font-semibold sm:text-2xl">Visão geral dos preços</h2>
              <p className="mt-1 text-sm text-muted-foreground">Acompanhe o comportamento dos combustíveis por posto e período.</p>
            </div>
            <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><CalendarDays className="size-3.5" />Dados até {maxDataDate.toLocaleDateString('pt-BR')}</p>
          </div>

          <div className="grid items-start gap-5 lg:grid-cols-[272px_minmax(0,1fr)]">
            {/* Os filtros controlam todos os indicadores e visualizações da página. */}
            <Card className="lg:sticky lg:top-5">
              <CardHeader className="flex-row items-center justify-between space-y-0">
                <div>
                  <CardTitle>Filtros</CardTitle>
                  <CardDescription className="mt-1">Refine toda a análise</CardDescription>
                </div>
                {hasActiveFilters && (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Button className="text-rose-600 hover:bg-rose-50 hover:text-rose-700" variant="ghost" size="icon" onClick={resetFilters} aria-label="Limpar filtros"><FilterX /></Button>
                    </TooltipTrigger>
                    <TooltipContent>Limpar filtros</TooltipContent>
                  </Tooltip>
                )}
              </CardHeader>
              <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-1">
                <FilterSelect label="Produto" value={product} options={products} placeholder="Todos os produtos" onChange={(value) => { setProduct(value); setPage(1) }} />
                <FilterSelect label="Posto" value={station} options={stations} placeholder="Todos os postos" onChange={(value) => { setStation(value); setPage(1) }} />
                <FilterSelect label="Bairro" value={neighborhood} options={neighborhoods} placeholder="Todos os bairros" onChange={(value) => { setNeighborhood(value); setPage(1) }} />
                <FilterSelect label="Bandeira" value={brand} options={brands} placeholder="Todas as bandeiras" onChange={(value) => { setBrand(value); setPage(1) }} />
                <label className="grid gap-1.5 text-xs font-medium text-muted-foreground">
                  Data inicial
                  <input className="h-9 min-w-0 rounded-md border border-input bg-background px-3 text-sm text-foreground outline-none focus:ring-2 focus:ring-primary/25" type="date" min={toInputDate(minDataDate)} max={endDate} value={startDate} onChange={(event) => { setStartDate(event.target.value); setPage(1) }} />
                </label>
                <label className="grid gap-1.5 text-xs font-medium text-muted-foreground">
                  Data final
                  <input className="h-9 min-w-0 rounded-md border border-input bg-background px-3 text-sm text-foreground outline-none focus:ring-2 focus:ring-primary/25" type="date" min={startDate} max={toInputDate(maxDataDate)} value={endDate} onChange={(event) => { setEndDate(event.target.value); setPage(1) }} />
                </label>
                <div className="flex items-center justify-between border-t pt-4 text-xs text-muted-foreground sm:col-span-2 lg:col-span-1">
                  <span>Registros encontrados</span>
                  <strong className="text-foreground">{integer.format(filtered.length)}</strong>
                </div>
              </CardContent>
            </Card>

            <section className="min-w-0 space-y-5">
              {/* Indicadores principais do recorte selecionado. */}
              <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
                <StatCard label="Preço médio" value={currency.format(stats.average)} detail={`Máximo ${currency.format(stats.maximum)}`} icon={<ChartNoAxesCombined className="size-5" />} accent="teal" />
                <StatCard label="Menor preço" value={currency.format(stats.minimum)} detail="No recorte selecionado" icon={<TrendingDown className="size-5" />} accent="amber" />
                <StatCard label="Postos analisados" value={integer.format(stats.stations)} detail={`${integer.format(totalStations)} na base completa`} icon={<Building2 className="size-5" />} accent="blue" />
                <StatCard label="Registros" value={integer.format(filtered.length)} detail={`${products.length} tipos de combustível`} icon={<SearchCheck className="size-5" />} accent="red" />
              </div>

              {/* Comparações temporais, por posto e por bairro. */}
              <div className="grid gap-5 xl:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle>Evolução dos preços</CardTitle>
                    <CardDescription>Média e mediana mensal no período selecionado</CardDescription>
                  </CardHeader>
                  <CardContent>
                    <div className="h-[300px] w-full">
                      {timeline.length ? (
                        <ResponsiveContainer width="100%" height="100%">
                          <LineChart data={timeline} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                            <CartesianGrid vertical={false} stroke="#e7e9e8" />
                            <XAxis dataKey="month" tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: '#66706d' }} minTickGap={28} />
                            <YAxis tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: '#66706d' }} tickFormatter={(value) => `R$ ${Number(value).toFixed(1)}`} domain={['dataMin - 0.3', 'dataMax + 0.3']} />
                            <ChartTooltip formatter={(value) => currency.format(Number(value))} contentStyle={{ borderRadius: 6, borderColor: '#dfe3e1', fontSize: 12 }} />
                            <Line type="monotone" dataKey="media" name="Média" stroke="#087f6f" strokeWidth={2.5} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
                            <Line type="monotone" dataKey="mediana" name="Mediana" stroke="#d48a19" strokeWidth={2} strokeDasharray="5 5" dot={false} isAnimationActive={false} />
                          </LineChart>
                        </ResponsiveContainer>
                      ) : <EmptyState />}
                    </div>
                    <div className="mt-3 flex items-center gap-5 text-xs text-muted-foreground">
                      <span className="flex items-center gap-2"><i className="h-0.5 w-5 bg-primary" />Média</span>
                      <span className="flex items-center gap-2"><i className="h-0.5 w-5 bg-amber-600" />Mediana</span>
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle>Postos com menor média</CardTitle>
                    <CardDescription>Comparação no recorte selecionado</CardDescription>
                  </CardHeader>
                  <CardContent>
                    <div className="h-[332px] w-full">
                      {stationComparison.length ? (
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={stationComparison} layout="vertical" margin={{ top: 0, right: 16, left: 5, bottom: 0 }}>
                            <CartesianGrid horizontal={false} stroke="#e7e9e8" />
                            <XAxis type="number" hide domain={[0, 'dataMax + 1']} />
                            <YAxis dataKey="name" type="category" width={132} tickLine={false} axisLine={false} tick={{ fontSize: 10, fill: '#4e5955' }} />
                            <ChartTooltip
                              cursor={{ fill: '#f1f4f3' }}
                              content={({ active, payload }) => {
                                const item = payload?.[0]?.payload as (typeof stationComparison)[number] | undefined
                                if (!active || !item) return null
                                return (
                                  <div className="max-w-72 rounded-md border bg-popover p-3 text-xs text-popover-foreground shadow-md">
                                    <p className="font-semibold leading-4">{item.fullName}</p>
                                    <dl className="mt-2 grid grid-cols-[64px_1fr] gap-x-2 gap-y-1 text-muted-foreground">
                                      <dt>Bandeira</dt><dd className="font-medium text-foreground">{item.brand}</dd>
                                      <dt>CNPJ</dt><dd className="font-medium text-foreground">{item.cnpj}</dd>
                                      <dt>Média</dt><dd className="font-semibold text-primary">{currency.format(item.average)}</dd>
                                    </dl>
                                  </div>
                                )
                              }}
                            />
                            <Bar dataKey="average" name="Preço médio" fill="#087f6f" radius={[0, 4, 4, 0]} maxBarSize={20} isAnimationActive={false} />
                          </BarChart>
                        </ResponsiveContainer>
                      ) : <EmptyState />}
                    </div>
                  </CardContent>
                </Card>

                <Card className="xl:col-span-2">
                  <CardHeader className="flex-row items-start justify-between gap-4 space-y-0">
                    <div>
                      <CardTitle>Preço médio por bairro</CardTitle>
                      <CardDescription className="mt-1">Comparação em ordem crescente no recorte selecionado</CardDescription>
                    </div>
                    <Badge variant="outline" className="whitespace-nowrap">{neighborhoodComparison.length} bairros</Badge>
                  </CardHeader>
                  <CardContent>
                    <div className="max-h-[520px] min-h-[320px] w-full overflow-y-auto pr-1">
                      {neighborhoodComparison.length ? (
                        <div style={{ height: Math.max(320, neighborhoodComparison.length * 34) }}>
                          <ResponsiveContainer width="100%" height="100%">
                            <BarChart data={neighborhoodComparison} layout="vertical" margin={{ top: 0, right: 18, left: 5, bottom: 0 }}>
                              <CartesianGrid horizontal={false} stroke="#e7e9e8" />
                              <XAxis type="number" tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: '#66706d' }} tickFormatter={(value) => `R$ ${Number(value).toFixed(1)}`} domain={[0, 'dataMax + 1']} />
                              <YAxis dataKey="name" type="category" width={112} tickLine={false} axisLine={false} tick={{ fontSize: 10, fill: '#4e5955' }} />
                              <ChartTooltip formatter={(value) => currency.format(Number(value))} labelFormatter={(_, payload) => payload?.[0]?.payload?.fullName ?? ''} contentStyle={{ borderRadius: 6, borderColor: '#dfe3e1', fontSize: 12 }} />
                              <Bar dataKey="average" name="Preço médio" fill="#d48a19" radius={[0, 4, 4, 0]} maxBarSize={18} isAnimationActive={false} />
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      ) : <EmptyState />}
                    </div>
                  </CardContent>
                </Card>
              </div>

              <MethodComparison records={filtered} />
              <ExperimentResultsSection />
              {/* Tabela completa com paginação e exportação dos dados filtrados. */}
              <Card>
                <CardHeader className="flex-row items-start justify-between gap-4 space-y-0">
                  <div>
                    <CardTitle>Registros mais recentes</CardTitle>
                    <CardDescription className="mt-1">Últimas coletas disponíveis no recorte atual</CardDescription>
                  </div>
                  <Button variant="outline" size="sm" onClick={() => downloadFiltered(true)}><ArrowDownToLine />Exportar</Button>
                </CardHeader>
                <CardContent className="px-0 pb-0">
                  <div className="mb-4 max-w-sm px-5"><FilterSelect label="Sinalizações na tabela" value={recordStatus} options={['Pelo menos um método', 'Dois ou mais métodos', ...methodKeys.map(key => methodLabels[key])]} placeholder="Todos os registros" onChange={value => { setRecordStatus(value); setPage(1) }} /><p className="mt-2 text-xs text-muted-foreground">Este filtro refina a tabela e sua exportação; a comparação acima mantém o recorte completo.</p></div>
                  {paginatedRecords.length ? (
                    <>
                      <RecordsTable records={paginatedRecords} />
                      <Pagination
                        page={currentPage}
                        pageCount={pageCount}
                        pageSize={pageSize}
                        total={sortedRecords.length}
                        onPageChange={setPage}
                        onPageSizeChange={(size) => { setPageSize(size); setPage(1) }}
                      />
                    </>
                  ) : <div className="px-5 pb-5"><EmptyState /></div>}
                </CardContent>
              </Card>
            </section>
          </div>
        </main>
      </div>
    </TooltipProvider>
  )
}

function EmptyState() {
  return (
    <div className="flex h-full min-h-40 flex-col items-center justify-center gap-2 text-center text-muted-foreground">
      <RefreshCw className="size-5" />
      <p className="text-sm">Nenhum registro para este filtro.</p>
    </div>
  )
}

// Coluna "Sinalizações": métodos que sinalizaram, total de avaliados e situação da revisão.
function MethodFlags({ record }: { record: FuelRecord }) {
  const { reviews } = useReviews()
  const review = reviews[recordKey(record)]
  const flagged = methodKeys.filter(key => record.methods[key].evaluated && record.methods[key].anomaly)
  const evaluated = methodKeys.filter(key => record.methods[key].evaluated).length
  return <div className="flex flex-wrap gap-1">{flagged.map(key => <Badge key={key} variant="outline" className="border-amber-200 bg-amber-50 text-[10px] text-amber-800">{methodLabels[key]}</Badge>)}<span className="block w-full text-[11px] text-muted-foreground">{evaluated ? `${flagged.length} sinalizam / ${evaluated} avaliados` : 'Não avaliado'}</span>{review && <Badge variant="outline" className="text-[10px]">{review.fingerprint === fingerprint(record) ? reviewLabels[review.status] : 'Revisão desatualizada'}</Badge>}</div>
}

function RecordsTable({ records }: { records: FuelRecord[] }) {
  return (
    <Table className="min-w-[1080px]">
      <TableHeader>
        <TableRow>
          <TableHead className="w-64">Posto</TableHead>
          <TableHead className="w-44">Produto</TableHead>
          <TableHead className="w-36">Bairro</TableHead>
          <TableHead className="w-28">Variação</TableHead>
          <TableHead className="w-44">Mediana dos outros postos</TableHead>
          <TableHead className="w-28">Data</TableHead>
          <TableHead className="w-24 text-right">Preço</TableHead>
          <TableHead>Sinalizações</TableHead>
          <TableHead className="w-12"><span className="sr-only">Detalhes</span></TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {records.map((item) => (
          <TableRow key={item.id}>
            <TableCell className="max-w-64 font-medium"><span className="block truncate">{item.station}</span></TableCell>
            <TableCell>
              <Badge variant="outline" className={`h-auto min-h-6 max-w-full whitespace-normal py-1 text-[10px] leading-3 ${productColor(item.product)}`}>
                <Droplets className="mr-1 size-3 shrink-0" />{item.product}
              </Badge>
            </TableCell>
            <TableCell>{item.neighborhood}</TableCell>
            <TableCell className={`whitespace-nowrap font-medium ${variationColor(item.percentageVariation)}`}>{optionalPercentage(item.percentageVariation)}</TableCell>
            <TableCell className="whitespace-nowrap text-muted-foreground">{optionalCurrency(item.municipalMedian)}</TableCell>
            <TableCell className="whitespace-nowrap text-muted-foreground">{item.dateLabel}</TableCell>
            <TableCell className="whitespace-nowrap text-right font-semibold">{currency.format(item.price)}</TableCell>
            <TableCell className="min-w-44"><MethodFlags record={item} /></TableCell>
            <TableCell><RecordDetails record={item} /></TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

// Apresenta as variáveis temporais e municipais calculadas para uma coleta.
function RecordDetails({ record }: { record: FuelRecord }) {
  return (
    <Dialog>
      <Tooltip>
        <TooltipTrigger asChild>
          <DialogTrigger asChild>
            <Button variant="ghost" size="icon" className="size-8" aria-label={`Ver detalhes de ${record.station}`}><Eye /></Button>
          </DialogTrigger>
        </TooltipTrigger>
        <TooltipContent>Ver análise do registro</TooltipContent>
      </Tooltip>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Detalhes da coleta</DialogTitle>
          <DialogDescription>{record.product} em {record.dateLabel}</DialogDescription>
        </DialogHeader>

        <div className="mt-5 border-y py-4">
          <p className="font-semibold leading-5">{record.station}</p>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
            <span>CNPJ: {formatCnpj(record.cnpj)}</span>
            <span>Bandeira: {record.brand}</span>
            <span>Bairro: {record.neighborhood}</span>
          </div>
        </div>

        <div className="mt-5">
          <h4 className="text-sm font-semibold">Resultados dos métodos</h4>
          <div className="mt-3 grid grid-cols-2 gap-2">{methodKeys.map(key => {
            const result = record.methods[key]
            return <DetailMetric key={key} label={methodLabels[key]} value={result.evaluated ? `${result.anomaly ? 'Sinalizado' : 'Não sinalizado'} · ${result.score?.toLocaleString('pt-BR', { maximumFractionDigits: 3 }) ?? 'N/D'}${key === 'random_forest' ? ' R$ de erro' : ''}` : 'Não avaliado'} tone={result.evaluated && result.anomaly ? 'text-amber-800' : undefined} />
          })}</div>
          <p className="mt-2 text-xs text-muted-foreground">Pontuações têm escalas distintas. Random Forest mostra o erro absoluto fora do treino.</p>
          <div className="mt-3 rounded-md border bg-muted/40 p-3 text-xs leading-5">
            <h5 className="font-semibold">Indicadores associados à sinalização</h5>
            <ul className="mt-2 list-disc space-y-1 pl-4">
              <li>Desde a coleta anterior: {optionalCurrency(record.absoluteVariation)} ({optionalPercentage(record.percentageVariation)}).</li>
              <li>Em relação aos outros postos no mesmo dia: {optionalPercentage(record.municipalDifferencePercentage)}; mediana {optionalCurrency(record.municipalMedian)}.</li>
              <li>Em relação à mediana histórica do posto: {optionalCurrency(record.historicalMedianDifference)}.</li>
              {record.methods.regressao.evaluated && <li>Baseline: preço estimado {optionalCurrency(record.baselinePrediction)}; diferença {optionalCurrency(record.baselinePrediction === null ? null : record.price - record.baselinePrediction)}.</li>}
              {record.methods.random_forest.evaluated && <li>Random Forest: previsão {optionalCurrency(record.forestPrediction)}, erro {optionalCurrency(record.methods.random_forest.score)}, limite {optionalCurrency(record.forestThreshold)}. Janela: {record.forestWindow}.</li>}
            </ul>
            <p className="mt-2 text-muted-foreground">São referências para conferir o caso, sem atribuir uma causa ao alerta. Isolation Forest e K-Means combinam as variáveis e são ajustados separadamente por combustível.</p>
          </div>
        </div>
        <div className="mt-5">
          <h4 className="text-sm font-semibold">Comparação temporal</h4>
          <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
            <DetailMetric label="Preço atual" value={currency.format(record.price)} />
            <DetailMetric label="Preço anterior" value={optionalCurrency(record.previousPrice)} />
            <DetailMetric label="Variação" value={optionalPercentage(record.percentageVariation)} tone={variationColor(record.percentageVariation)} />
            <DetailMetric label="Média histórica" value={optionalCurrency(record.historicalAverage)} />
            <DetailMetric label="Mediana histórica" value={optionalCurrency(record.historicalMedian)} />
            <DetailMetric label="Dif. para média" value={optionalCurrency(record.historicalMeanDifference)} tone={variationColor(record.historicalMeanDifference)} />
            <DetailMetric label="Dif. para mediana" value={optionalCurrency(record.historicalMedianDifference)} tone={variationColor(record.historicalMedianDifference)} />
          </div>
        </div>

        <div className="mt-5">
          <h4 className="text-sm font-semibold">Comparação municipal</h4>
          <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
            <DetailMetric label="Preço do posto" value={currency.format(record.price)} />
            <DetailMetric label="Mediana dos outros postos" value={optionalCurrency(record.municipalMedian)} />
            <DetailMetric label="Diferença" value={optionalPercentage(record.municipalDifferencePercentage)} tone={variationColor(record.municipalDifferencePercentage)} />
          </div>
        </div>

        <div className={`mt-5 flex items-start gap-2 rounded-md border p-3 text-xs ${record.hasFewRecords ? 'border-amber-200 bg-amber-50 text-amber-800' : 'border-teal-200 bg-teal-50 text-teal-800'}`}>
          {record.hasFewRecords && <TriangleAlert className="mt-0.5 size-4 shrink-0" />}
          <p><strong>{record.seriesRecordCount} registros</strong> na série deste posto e produto. {record.hasFewRecords ? 'A série possui poucos dados para uma comparação histórica confiável.' : 'A série possui histórico suficiente para as comparações iniciais.'}</p>
        </div>
        <RecordReview record={record} />
      </DialogContent>
    </Dialog>
  )
}

function DetailMetric({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="min-w-0 rounded-md bg-muted p-3">
      <p className="text-[11px] text-muted-foreground">{label}</p>
      <p className={`mt-1 break-words text-sm font-semibold ${tone ?? 'text-foreground'}`}>{value}</p>
    </div>
  )
}

type PaginationProps = {
  page: number
  pageCount: number
  pageSize: number
  total: number
  onPageChange: (page: number) => void
  onPageSizeChange: (size: number) => void
}

function Pagination({ page, pageCount, pageSize, total, onPageChange, onPageSizeChange }: PaginationProps) {
  // Limites usados no texto "Exibindo X–Y de Z".
  const firstRecord = total ? (page - 1) * pageSize + 1 : 0
  const lastRecord = Math.min(page * pageSize, total)

  return (
    <div className="flex flex-col gap-3 border-t px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
      <p className="text-xs text-muted-foreground">
        Exibindo <strong className="font-medium text-foreground">{integer.format(firstRecord)}–{integer.format(lastRecord)}</strong> de <strong className="font-medium text-foreground">{integer.format(total)}</strong>
      </p>
      <div className="flex flex-wrap items-center justify-between gap-3 sm:justify-end">
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <span>Por página</span>
          <Select value={String(pageSize)} onValueChange={(value) => onPageSizeChange(Number(value))}>
            <SelectTrigger className="w-[68px]" aria-label="Registros por página"><SelectValue /></SelectTrigger>
            <SelectContent>
              {[10, 25, 50].map((size) => <SelectItem key={size} value={String(size)}>{size}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
        <span className="min-w-20 text-center text-xs font-medium">{page} de {pageCount}</span>
        <div className="flex items-center gap-1">
          <Tooltip>
            <TooltipTrigger asChild><Button variant="outline" size="icon" className="size-8" disabled={page === 1} onClick={() => onPageChange(1)} aria-label="Primeira página"><ChevronsLeft /></Button></TooltipTrigger>
            <TooltipContent>Primeira página</TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger asChild><Button variant="outline" size="icon" className="size-8" disabled={page === 1} onClick={() => onPageChange(page - 1)} aria-label="Página anterior"><ChevronLeft /></Button></TooltipTrigger>
            <TooltipContent>Página anterior</TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger asChild><Button variant="outline" size="icon" className="size-8" disabled={page === pageCount} onClick={() => onPageChange(page + 1)} aria-label="Próxima página"><ChevronRight /></Button></TooltipTrigger>
            <TooltipContent>Próxima página</TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger asChild><Button variant="outline" size="icon" className="size-8" disabled={page === pageCount} onClick={() => onPageChange(pageCount)} aria-label="Última página"><ChevronsRight /></Button></TooltipTrigger>
            <TooltipContent>Última página</TooltipContent>
          </Tooltip>
        </div>
      </div>
    </div>
  )
}

// Componente raiz: carrega a base e mostra carregamento ou erro antes de abrir o painel.
export default function FuelApp() {
  const [records, setRecords] = useState<FuelRecord[] | null>(null)
  const [error, setError] = useState('')
  // Incrementar `attempt` dispara novamente o useEffect abaixo: é o botão "Tentar novamente".
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    loadFuelRecords(controller.signal).then(data => {
      if (!controller.signal.aborted) setRecords(data)
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : 'Falha ao carregar os dados.')
    })
    return () => controller.abort()
  }, [attempt])
  if (!records) return <main className="mx-auto max-w-xl space-y-4 p-8"><h1 className="text-xl font-semibold">Radar de Preços</h1>{error ? <><p role="alert">{error}</p><Button onClick={() => { setError(''); setAttempt(value => value + 1) }}>Tentar novamente</Button></> : <p role="status">Carregando preços e comparação dos métodos…</p>}</main>
  return <ReviewProvider><App fuelRecords={records} /></ReviewProvider>
}
