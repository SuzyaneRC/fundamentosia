"""Avalia os métodos da Pessoa 4 nas divisões publicadas de treino e teste."""
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from threadpoolctl import threadpool_limits

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ / "Modelos" / "algoritmos"))

from isolation_forest import executar_isolation_forest
from kmeans import N_CLUSTERS, executar_kmeans
from random_forest import (
    COLUNAS_MODELO, FEATURES_CATEGORICAS, FEATURES_NUMERICAS, TARGET,
    criar_pipeline, executar_random_forest,
)
from util_dados import (
    FEATURES_ANOMALIA, carregar_dados, padronizar_features, selecionar_registros_aptos,
)

SUBSETS = RAIZ / "experimentos" / "subsets"
SAIDA = RAIZ / "experimentos" / "pessoa4"
DIVISOES = ("70_30", "75_25", "80_20")
SEMENTES = (42, 43, 44)
DETECTORES = ("Isolation Forest", "K-Means")
RF = "Random Forest Regressor"


def ler_subset(tipo, divisao):
    return pd.read_csv(
        SUBSETS / f"{tipo}_{divisao}.csv", sep=";", decimal=",", encoding="utf-8-sig",
        index_col="id_registro",
    )


def recalcular_desvios(df):
    """Usa as referências calculadas pela Pessoa 1 a partir do treino da divisão."""
    preco = df[TARGET]
    anterior = df["preco_anterior"].replace(0, np.nan)
    municipal = df["mediana_municipal"].replace(0, np.nan)
    return df.assign(
        variacao_percentual=100 * (preco - anterior) / anterior,
        diff_mediana_historica_posto=preco - df["mediana_historica_posto"],
        diff_mediana_municipal_percentual=100 * (preco - municipal) / municipal,
    )


def avaliar_detectores(treino, teste, semente):
    treino, _ = selecionar_registros_aptos(recalcular_desvios(treino), FEATURES_ANOMALIA)
    teste, _ = selecionar_registros_aptos(recalcular_desvios(teste), FEATURES_ANOMALIA)
    partes = {metodo: [] for metodo in DETECTORES}
    teste_por_produto = teste.groupby("Produto")
    for produto, grupo in treino.groupby("Produto"):
        if len(grupo) < 10 or produto not in teste_por_produto.groups:
            continue
        amostra = teste_por_produto.get_group(produto)
        x_treino, scaler = padronizar_features(grupo, FEATURES_ANOMALIA)
        x_teste = scaler.transform(amostra[FEATURES_ANOMALIA])
        modelo, _, _ = executar_isolation_forest(x_treino, random_state=semente)
        partes["Isolation Forest"].append(pd.Series(modelo.predict(x_teste) == -1, index=amostra.index))

        if len(np.unique(x_treino, axis=0)) >= N_CLUSTERS:
            modelo, _, _, _, limite = executar_kmeans(x_treino, random_state=semente)
            distancias = np.round(modelo.transform(x_teste).min(axis=1), 8)
            flags = (distancias >= limite) & (distancias > 1e-12)
            partes["K-Means"].append(pd.Series(flags, index=amostra.index))
    return {
        metodo: pd.concat(series) if series else pd.Series(dtype=bool)
        for metodo, series in partes.items()
    }


def avaliar_random_forest(treino, teste):
    treino, _ = selecionar_registros_aptos(treino, COLUNAS_MODELO)
    teste, _ = selecionar_registros_aptos(teste, COLUNAS_MODELO)
    features = FEATURES_NUMERICAS + FEATURES_CATEGORICAS
    previsoes = []
    treinos_por_produto = treino.groupby("Produto")
    for produto, grupo in teste.groupby("Produto"):
        if produto not in treinos_por_produto.groups:
            continue
        amostra = treinos_por_produto.get_group(produto)
        modelo = criar_pipeline()
        modelo.fit(amostra[features], amostra[TARGET])
        previsto = np.round(modelo.predict(grupo[features]), 8)
        previsoes.append(pd.Series(previsto, index=grupo.index))
    if not previsoes:
        raise ValueError("Random Forest sem registros aptos em produtos comuns ao treino e teste.")
    previsto = pd.concat(previsoes)
    real = teste.loc[previsto.index, TARGET]
    return {
        "avaliados": len(previsto),
        "mae": mean_absolute_error(real, previsto),
        "rmse": np.sqrt(mean_squared_error(real, previsto)),
        "r2": r2_score(real, previsto),
    }


def comparar_alertas(a, b):
    a, b = a.align(b, join="inner")
    ambos = int((a & b).sum())
    uniao = int((a | b).sum())
    return {
        "avaliados_em_comum": len(a),
        "alertas_em_comum": ambos,
        "uniao_alertas": uniao,
        "concordancia": (a == b).mean(),
        "jaccard": ambos / uniao if uniao else None,
    }


def executar():
    metricas, comparacoes = [], []
    referencias = {}
    for divisao in DIVISOES:
        treino, teste = (ler_subset(tipo, divisao) for tipo in ("treino", "teste"))
        if not treino.index.is_unique or not teste.index.is_unique or not treino.index.intersection(teste.index).empty:
            raise ValueError(f"IDs duplicados ou compartilhados em {divisao}")
        base = dict(protocolo="aleatório", divisao=divisao, semente_divisao=42,
                    n_treino_divisao=len(treino), n_teste_divisao=len(teste))
        rf = avaliar_random_forest(treino, teste)
        metricas.append(dict(base, metodo=RF, semente_modelo=42,
                             cobertura=rf["avaliados"] / len(teste), **rf))
        for semente in SEMENTES:
            alertas = avaliar_detectores(treino, teste, semente)
            if semente == SEMENTES[0]:
                referencias[divisao] = alertas
            a, b = (alertas[metodo] for metodo in DETECTORES)
            comparacoes.append(dict(tipo="entre métodos", divisao=divisao, referencia=divisao,
                                    metodo_a=DETECTORES[0], metodo_b=DETECTORES[1],
                                    semente_a=semente, semente_b=semente, **comparar_alertas(a, b)))
            for metodo, flags in alertas.items():
                metricas.append(dict(base, metodo=metodo, semente_modelo=semente, avaliados=len(flags),
                                     cobertura=len(flags) / len(teste), sinalizados=int(flags.sum()),
                                     taxa_sinalizacao=flags.mean()))
                if semente != SEMENTES[0]:
                    comparacoes.append(dict(
                        tipo="entre sementes", divisao=divisao, referencia=divisao,
                        metodo_a=metodo, metodo_b=metodo, semente_a=semente, semente_b=SEMENTES[0],
                        **comparar_alertas(flags, referencias[divisao][metodo]),
                    ))

    for i, divisao in enumerate(DIVISOES):
        for outra in DIVISOES[i + 1:]:
            for metodo in DETECTORES:
                comparacoes.append(dict(
                    tipo="entre divisões", divisao=divisao, referencia=outra,
                    metodo_a=metodo, metodo_b=metodo, semente_a=42, semente_b=42,
                    **comparar_alertas(referencias[divisao][metodo], referencias[outra][metodo]),
                ))

    aptos, _ = selecionar_registros_aptos(carregar_dados(), COLUNAS_MODELO)
    _, _, _, flags, _, temporal, _ = executar_random_forest(aptos)
    metricas.append(dict(
        protocolo="temporal", divisao="janelas", metodo=RF, semente_modelo=42,
        avaliados=temporal["teste"], sinalizados=int(flags.sum()), taxa_sinalizacao=flags.mean(),
        **{metrica: temporal[metrica] for metrica in ("mae", "rmse", "r2")},
    ))
    SAIDA.mkdir(parents=True, exist_ok=True)
    tabela_metricas = pd.DataFrame(metricas).astype({
        coluna: "Int64" for coluna in (
            "semente_divisao", "n_treino_divisao", "n_teste_divisao", "sinalizados",
        )
    })
    tabelas = {"metricas": tabela_metricas, "concordancia_estabilidade": pd.DataFrame(comparacoes)}
    for nome, tabela in tabelas.items():
        tabela.to_csv(SAIDA / f"{nome}.csv", index=False, sep=";", decimal=",",
                      encoding="utf-8-sig", float_format="%.8f")


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        executar()
