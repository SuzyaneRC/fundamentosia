# Avaliação do Random Forest, Isolation Forest e K-Means

Foram reutilizadas as três divisões da Pessoa 1, sobre 4.801 registros, com semente 42. O script ajusta um modelo por combustível, usando somente linhas de treino com as variáveis necessárias. A cobertura é a proporção do teste que pôde ser avaliada. Linhas sem histórico ou comparação municipal suficiente ficam fora das métricas.

## Previsão de preço com Random Forest

| Protocolo | Avaliados | Cobertura do teste | MAE (R$) | RMSE (R$) | R² |
|---|---:|---:|---:|---:|---:|
| Aleatório 70/30 | 1.341 de 1.441 | 93,06% | 0,0232 | 0,0544 | 0,9962 |
| Aleatório 75/25 | 1.123 de 1.201 | 93,51% | 0,0216 | 0,0515 | 0,9965 |
| Aleatório 80/20 | 902 de 961 | 93,86% | 0,0221 | 0,0521 | 0,9965 |
| Janelas temporais | 1.718 | — | 0,2044 | 0,3258 | 0,8743 |

O Random Forest reutiliza o pipeline de 200 árvores, com codificação das categorias ajustada no treino. O preço é o alvo. As entradas são as quatro referências de preço calculadas pela Pessoa 1 e as categorias produto, bairro e bandeira.

A divisão 75/25 teve o menor MAE e RMSE observados entre as três divisões aleatórias. A diferença para 80/20 foi inferior a R$ 0,001 nas duas métricas, e os conjuntos de teste têm tamanhos e composições diferentes. As três partições usam a mesma semente e compartilham observações, portanto os resultados são descritivos.

O protocolo temporal do projeto foi reexecutado. Ele treina, calibra e testa em blocos cronológicos por combustível. Sinalizou 491 das 1.718 previsões (28,58%), usando o percentil 95 do erro de calibração de cada janela. O MAE temporal foi entre 8,8 e 9,5 vezes o MAE aleatório. A divisão aleatória permite que o modelo veja no treino coletas dos mesmos postos e de datas próximas às do teste. A referência municipal também usa preços contemporâneos, quando disponíveis. No protocolo temporal original, essa referência pode usar outras coletas do mesmo dia de teste, então os resultados descrevem previsão condicionada a essa informação. A diferença entre protocolos combina mudanças nas amostras avaliadas e nas referências disponíveis. Nos experimentos aleatórios o Random Forest foi avaliado como regressor, sem limiar de alerta.

## Detecção sem rótulos

| Divisão | Avaliados por ambos | Isolation Forest | K-Means | Alertas compartilhados | Jaccard |
|---|---:|---:|---:|---:|---:|
| 70/30 | 1.341 | 74 (5,52%) | 80 (5,97%) | 51 | 49,51% |
| 75/25 | 1.123 | 57 (5,08%) | 66 (5,88%) | 33 | 36,67% |
| 80/20 | 902 | 54 (5,99%) | 62 (6,87%) | 33 | 39,76% |

A tabela usa a semente 42 dos modelos. Para cada detector, os desvios e a variação percentual foram recalculados a partir das referências geradas com o treino de cada divisão. Os detectores recebem o preço observado para identificar registros atípicos. O isolamento usa contaminação de 5%. O K-Means usa três grupos e sinaliza distâncias ao centroide mais próximo a partir do percentil 95 do treino. A padronização e os dois limiares vêm do treino. A taxa de alertas pode variar no teste e depende da configuração.

A concordância geral ficou entre 94,46% e 96,12% na semente 42 porque inclui registros que nenhum método sinalizou. O Jaccard divide os alertas compartilhados pela união dos alertas nos registros avaliados por ambos e mostra que a sobreposição de alertas foi parcial.

Com as sementes de modelo 43 e 44 comparadas com a 42, mantendo os mesmos testes, o Jaccard ficou entre 64,06% e 80,95% para Isolation Forest e entre 90% e 100% para K-Means. Entre proporções, com semente de modelo 42 e apenas nos testes compartilhados, ficou entre 62,90% e 78,57% para Isolation Forest e 50,67% e 81,25% para K-Means. A estabilidade ao variar a semente e ao mudar o conjunto de treino mede efeitos diferentes. Sem rótulos de referência confirmados, os alertas são indícios estatísticos e não permitem calcular acurácia, F1 ou matriz de confusão.

## Reprodução

Na raiz do repositório, com pandas, NumPy e scikit-learn instalados:

```bash
python experimentos_pessoa4.py
```

- [Métricas por execução](metricas.csv), com 21 linhas aleatórias e uma temporal. Cobertura e taxas são frações de 0 a 1. Campos vazios indicam métricas ou parâmetros que não se aplicam.
- [Concordância e estabilidade](concordancia_estabilidade.csv), com comparações por método, semente e proporção, sempre usando IDs avaliados em comum.
