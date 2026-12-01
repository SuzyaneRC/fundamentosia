# Regressão logística e classificação (Pessoa 3)

Gerado por `classificacao_logistica.py`. Reexecute o script para atualizar os números.

## 1. Variável-alvo e origem dos rótulos

**Não existem rótulos confirmados de irregularidade** nesta base (README, seção de limitações). Para
cumprir o protocolo de classificação foi definido um **rótulo proxy**, construído por regra
transparente e documentada:

- `y = 1` (*acima do mercado*): o preço do posto está **mais de 3% acima da mediana dos
  outros postos** de Aracaju, no mesmo produto e no mesmo dia;
- `y = 0`: caso contrário (inclui preços iguais ou abaixo da mediana);
- sem rótulo: registros sem nenhum outro posto coletado naquele produto e dia (ficam fora da análise).

Origem: coluna `diff_mediana_municipal_percentual` de `processamento_temporal.py`, calculada sobre a base inteira.
O rótulo de cada registro é, portanto, **o mesmo nas três divisões**.

Por que 3%: em combustível de R$ 6 a R$ 7, equivale a cerca de R$ 0,18 a R$ 0,21 por litro,
acima da faixa de até 1% que `relatorios/sensibilidade.md` trata como "proximidade do mercado". Com
3% a classe positiva tem cerca de 8% dos registros: rara, mas com casos suficientes no teste. O
limiar de 5% foi rodado como sensibilidade (seção 5).

**O que o rótulo é e o que não é.** Ele mede *preço acima do mercado local naquele dia*, um fato
observável. Ele **não** confirma abuso, erro de coleta ou irregularidade: um posto pode cobrar mais por
localização, serviço ou bandeira. Toda métrica abaixo mede a capacidade de prever esse proxy, não a de
detectar irregularidades reais.

## 2. Protocolo

- Divisões 70/30, 75/25 e 80/20 de `prepara-subsets.py` (`train_test_split`, `random_state=42`).
- X = as 4 numéricas e 3 categóricas do protocolo comum (`preco_anterior, media_historica_posto, mediana_historica_posto, mediana_municipal, Produto, Bairro, Bandeira`), mais 4 variáveis
  derivadas linha a linha dessas colunas: `dif_anterior_mercado_pct, dif_mediana_posto_mercado_pct, sem_historico, sem_mediana_municipal`.
- **O preço do dia e a coluna de origem do rótulo não entram em X.** A pergunta que o modelo responde é:
  *conhecendo o histórico do posto (até a véspera, só no treino) e o preço dos outros postos hoje, este
  posto vai estar mais de 3% acima do mercado?*
- Pré-processamento ajustado só no treino: imputação pela mediana do produto, `StandardScaler`,
  `OneHotEncoder(handle_unknown="ignore")`.
- `C` em [0.01, 0.1, 1.0, 10.0, 100.0, 1000.0] e `class_weight` em nenhum/`balanced`, escolhidos por
  validação cruzada estratificada de 5 folds **dentro do treino**, com F1 como critério. O
  teste não participa da escolha.
- Referências: **classe majoritária** (sempre "normal") e **regra simples** (o preço anterior do posto já
  estava acima da mediana dos outros postos hoje, com o mesmo limiar do rótulo).
- O C escolhido ficou no topo da grade (100 ou 1000) em todas as divisões, ou seja, quase sem
  regularização. Entre C = 100 e C = 1000 o F1 de validação muda menos de 0,01, bem abaixo do desvio
  entre folds (~0,03): é um platô, e ampliar a grade não mudaria o resultado
  (`validacao_cruzada_logistica.csv`).

## 3. Resultados no teste

| Método | Treino | Teste | N treino | N teste | Positivos teste | Acurácia | Precisão | Recall | F1 | PR AUC | Hiperparâmetros |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Logística | 70% | 30% | 3291 | 1420 | 121 | 0.956 | 0.854 | 0.579 | 0.690 | 0.769 | C=100; class_weight=nenhum |
| Referência: classe majoritária | 70% | 30% | 3291 | 1420 | 121 | 0.915 | 0.000 | 0.000 | 0.000 | - | - |
| Referência: regra simples | 70% | 30% | 3291 | 1420 | 121 | 0.925 | 0.547 | 0.678 | 0.605 | - | preço anterior > 3% acima da mediana |
| Logística | 75% | 25% | 3529 | 1182 | 98 | 0.963 | 0.886 | 0.633 | 0.738 | 0.791 | C=1000; class_weight=nenhum |
| Referência: classe majoritária | 75% | 25% | 3529 | 1182 | 98 | 0.917 | 0.000 | 0.000 | 0.000 | - | - |
| Referência: regra simples | 75% | 25% | 3529 | 1182 | 98 | 0.942 | 0.624 | 0.745 | 0.679 | - | preço anterior > 3% acima da mediana |
| Logística | 80% | 20% | 3768 | 943 | 76 | 0.968 | 0.926 | 0.658 | 0.769 | 0.807 | C=1000; class_weight=nenhum |
| Referência: classe majoritária | 80% | 20% | 3768 | 943 | 76 | 0.919 | 0.000 | 0.000 | 0.000 | - | - |
| Referência: regra simples | 80% | 20% | 3768 | 943 | 76 | 0.941 | 0.606 | 0.750 | 0.671 | - | preço anterior > 3% acima da mediana |

Matrizes de confusão (VN, FP, FN, VP) em `matrizes_confusao.csv` e `graficos/matrizes_confusao.png`.

Leitura:

- A **classe majoritária** atinge acurácia alta sem acertar nenhum caso positivo (F1 = 0). A acurácia,
  sozinha, não serve para este problema.
- A **logística** fica com F1 entre 0.690 e 0.769 e PR AUC entre
  0.769 e 0.807, contra uma prevalência de cerca de
  0.083. Ela aprende sinal real, mas erra uma parte
  relevante dos casos.
- A **regra simples** já chega a F1 entre 0.605 e
  0.679: boa parte do sinal está em comparar o preço
  anterior do posto com o mercado do dia. A logística melhora sobretudo a **precisão** (menos alarmes falsos).
- O F1 da logística cresce de 70/30 para 80/20, mas os testes têm só 76 a
  121 positivos e os intervalos de 95% (bootstrap no teste) se sobrepõem:

| Treino | Teste | F1 | F1 IC95% inferior | F1 IC95% superior |
|---|---|---|---|---|
| 70% | 30% | 0.690 | 0.614 | 0.765 |
| 75% | 25% | 0.738 | 0.653 | 0.811 |
| 80% | 20% | 0.769 | 0.676 | 0.846 |

  Com uma única semente, **não dá para afirmar que uma proporção é melhor**. Os testes também são
  conjuntos diferentes, então a comparação não é pareada.

## 4. Desbalanceamento

| Divisão | % positivos treino | % positivos teste | class_weight | Melhor C (validação) | F1 validação cruzada | Escolhido | Precisão (teste) | Recall (teste) | F1 (teste) |
|---|---|---|---|---|---|---|---|---|---|
| 70/30 | 8.1% | 8.5% | nenhum | 100.0 | 0.667 | True | 0.854 | 0.579 | 0.690 |
| 70/30 | 8.1% | 8.5% | balanced | 0.01 | 0.556 | False | 0.423 | 0.860 | 0.567 |
| 75/25 | 8.2% | 8.3% | nenhum | 1000.0 | 0.688 | True | 0.886 | 0.633 | 0.738 |
| 75/25 | 8.2% | 8.3% | balanced | 1000.0 | 0.563 | False | 0.393 | 0.878 | 0.543 |
| 80/20 | 8.3% | 8.1% | nenhum | 1000.0 | 0.712 | True | 0.926 | 0.658 | 0.769 |
| 80/20 | 8.3% | 8.1% | balanced | 1000.0 | 0.581 | False | 0.414 | 0.882 | 0.563 |

- `train_test_split` de `prepara-subsets.py` **não estratificou por y** (o y não existia ainda). As
  proporções de positivos ficaram parecidas entre treino e teste mesmo assim (tabela acima).
- `class_weight="balanced"` troca precisão por recall: encontra mais casos acima do mercado, à custa de
  mais alarmes falsos. Qual é melhor depende do uso: para **triagem** de casos para revisão humana, recall
  alto costuma valer mais; para **acusar** um posto, precisão alta é indispensável. A escolha foi feita pela
  validação (F1), não pelo teste. A linha não escolhida está aqui só para análise.

## 5. Sensibilidade ao limiar do rótulo (5%)

| Rótulo | Treino | Teste | N teste | Positivos teste | Acurácia | Precisão | Recall | F1 | PR AUC | Hiperparâmetros |
|---|---|---|---|---|---|---|---|---|---|---|
| acima_mercado_5pct | 70% | 30% | 1420 | 51 | 0.982 | 0.903 | 0.549 | 0.683 | 0.767 | C=100; class_weight=nenhum |
| acima_mercado_5pct | 75% | 25% | 1182 | 42 | 0.981 | 0.955 | 0.500 | 0.656 | 0.846 | C=10; class_weight=nenhum |
| acima_mercado_5pct | 80% | 20% | 943 | 31 | 0.987 | 0.952 | 0.645 | 0.769 | 0.883 | C=10; class_weight=nenhum |

Com 5% a classe positiva fica bem mais rara (cerca de 3%) e o teste tem poucas dezenas de positivos:
as métricas ficam mais instáveis. Isso reforça que **o resultado depende da regra que define o rótulo**.

## 6. Variáveis mais influentes (divisão 70/30)

| Variável | Coeficiente | Razão de chances |
|---|---|---|
| mediana_municipal | +7.896 | 2687.73 |
| media_historica_posto | +6.470 | 645.33 |
| Produto_GASOLINA | -5.900 | 0.00 |
| Bairro_CIRURGIA | -5.764 | 0.00 |
| mediana_historica_posto | -5.385 | 0.00 |
| preco_anterior | -5.300 | 0.00 |
| Produto_ETANOL | +4.275 | 71.91 |
| Bairro_INDUSTRIAL | -3.975 | 0.02 |

Numéricas padronizadas: coeficiente positivo aumenta a chance de "acima do mercado" a cada desvio-padrão.
Correlações fortes entre as variáveis de histórico tornam os sinais individuais pouco confiáveis; leia
a tabela como indicação, não como efeito causal. Tabela completa em `coeficientes_logistica.csv`.

## 7. Limitações

1. **Rótulo proxy, não verdade de campo.** Precisão e recall medem concordância com uma regra de preço, não
   acerto em detectar irregularidades.
2. **Divisão aleatória** mistura coletas do mesmo posto e de datas próximas entre treino e teste. O
   resultado tende a ser otimista para previsão de datas futuras. A avaliação temporal do Random Forest
   continua sendo o teste de robustez de referência.
3. O rótulo usa a mediana de **todos** os outros postos do dia (base inteira), enquanto a variável
   `mediana_municipal` de X usa só os postos do treino. Isso é intencional (o rótulo não deve mudar com a
   divisão), mas significa que o rótulo usa informação de preços que estão no teste. Não há vazamento para
   X: o modelo nunca vê esses preços.
4. Resultado de uma única semente. Para escolher proporção ou limiar com segurança seria preciso repetir
   com várias sementes e relatar a variação.

## 8. Proposta de rotulagem humana

Para obter rótulos defensáveis, foi gerada uma amostra de 87 registros do teste 70/30,
estratificada pelos quadrantes da matriz de confusão (até 25 de cada: VP, FP, FN, VN;
quadrantes com menos casos entram inteiros):

| Quadrante | Registros |
|---|---|
| VP | 25 |
| FN | 25 |
| VN | 25 |
| FP | 12 |

Procedimento sugerido:

1. Abrir **só** `amostra_rotulagem_humana.csv`. Ele não mostra o rótulo proxy, a previsão nem o
   quadrante, e a ordem é embaralhada. A cegueira é parcial: o preço e a mediana dos outros postos
   aparecem como contexto, então o revisor deve julgar o caso, não recalcular a regra de 3%.
2. Dois integrantes rotulam cada registro, de forma independente, como `anomalo`, `normal` ou
   `indeterminado`. Registrar a fonte conferida (série da ANP, posto vizinho, notícia de reajuste etc.).
   Um registro é `anomalo` quando o preço não se explica pelo mercado nem pelo histórico do posto.
3. Medir a concordância entre os dois (kappa de Cohen). Divergências são resolvidas por um terceiro.
4. Só então cruzar com `gabarito_amostra_rotulagem.csv` para estimar quanto o rótulo proxy e a logística
   concordam com o julgamento humano.

Mesmo assim, o rótulo humano é um julgamento sobre coerência de preço. Ele não substitui uma
fiscalização com documentos comerciais.
