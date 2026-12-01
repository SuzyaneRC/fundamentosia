"""Método 3, K-Means: sinaliza registros distantes de todos os grupos típicos.

O algoritmo divide os registros em K grupos parecidos, cada um com um centro (centroide).
A pontuação é a distância até o centroide mais próximo. Quem fica acima do percentil
escolhido é sinalizado, por isso a taxa de cerca de 5% decorre da configuração.
"""
import numpy as np
from sklearn.cluster import KMeans

from util_dados import (
    FEATURES_ANOMALIA,
    carregar_dados,
    imprimir_resumo_base,
    padronizar_features,
    salvar_numero_txt,
    salvar_resultados,
    selecionar_registros_aptos,
    validar_colunas,
)


N_CLUSTERS = 3
PERCENTIL_ANOMALIA = 0.95
RANDOM_STATE = 42


def executar_kmeans(x_scaled, n_clusters=N_CLUSTERS, percentil=PERCENTIL_ANOMALIA, *, random_state=RANDOM_STATE):
    """Devolve (modelo, grupo de cada registro, pontuações, sinalizações, limite)."""
    modelo = KMeans(
        n_clusters=n_clusters,
        random_state=random_state,
        n_init=10,
    )
    clusters = modelo.fit_predict(x_scaled)
    distancias = modelo.transform(x_scaled)
    # Arredonda o ruído numérico para que o resultado se repita entre execuções.
    scores = np.round(distancias.min(axis=1), 8)
    limite_anomalia = round(float(np.quantile(scores, percentil)), 8)
    # Distância zero nunca é alerta, mesmo se muitos registros idênticos zerarem o limite.
    anomalias = (scores >= limite_anomalia) & (scores > 1e-12)
    return modelo, clusters, scores, anomalias, limite_anomalia


def aplicar_resultados(df_original, indices_modelo, clusters, scores, anomalias):
    """Copia os resultados para a base; registros fora de `indices_modelo` ficam não avaliados."""
    df_resultado = df_original.copy()
    df_resultado["utilizado_kmeans"] = False
    df_resultado["cluster_kmeans"] = float("nan")
    df_resultado["score_kmeans"] = float("nan")
    df_resultado["anomalia_kmeans"] = False

    df_resultado.loc[indices_modelo, "utilizado_kmeans"] = True
    df_resultado.loc[indices_modelo, "cluster_kmeans"] = clusters
    df_resultado.loc[indices_modelo, "score_kmeans"] = scores
    df_resultado.loc[indices_modelo, "anomalia_kmeans"] = anomalias

    return df_resultado


def exibir_resultados(df_resultado, limite_anomalia):
    """Imprime um resumo, o tamanho dos grupos e os 10 registros mais distantes."""
    usados = int(df_resultado["utilizado_kmeans"].sum())
    quantidade_anomalias = int(df_resultado["anomalia_kmeans"].sum())

    print("\nResultados do KMeans:")
    print("Registros utilizados pelo modelo:", usados)
    print("Quantidade de possiveis anomalias:", quantidade_anomalias)
    print(f"Limite de score para anomalia: {limite_anomalia:.4f}")

    print("\nDistribuicao dos clusters:")
    print(
        df_resultado.loc[df_resultado["utilizado_kmeans"], "cluster_kmeans"]
        .value_counts()
        .sort_index()
        .to_string()
    )

    colunas_amostra = [
        "Revenda",
        "CNPJ da Revenda",
        "Bairro",
        "Produto",
        "Data da Coleta",
        "Valor de Venda",
        "cluster_kmeans",
        "score_kmeans",
        "anomalia_kmeans",
    ]
    colunas_amostra = [c for c in colunas_amostra if c in df_resultado.columns]

    print("\nRegistros com maior distancia ao centroide:")
    amostra = (
        df_resultado.loc[df_resultado["utilizado_kmeans"], colunas_amostra]
        .sort_values("score_kmeans", ascending=False)
        .head(10)
    )
    print(amostra.to_string(index=False))


def main():
    """Executa o método isoladamente; o pipeline usa `comparar_metodos.py`."""
    # Importado aqui porque modelos_produto também importa este módulo (evita ciclo).
    from modelos_produto import aplicar_por_produto
    df_resultado, limites, contaminacoes = aplicar_por_produto(carregar_dados())
    print("Modelos e padronização separados por combustível.")
    print("Limites K-Means:", limites)
    print("Testes de contaminação por produto:", contaminacoes)
    quantidade_anomalias = int(df_resultado["anomalia_kmeans"].sum())
    caminho_txt = salvar_numero_txt(quantidade_anomalias, "anomalias_kmeans.txt")
    caminho = salvar_resultados(df_resultado, "resultado_kmeans.csv")
    print(f"Arquivo TXT gerado: {caminho_txt}")
    print(f"\nArquivo gerado: {caminho}")


if __name__ == "__main__":
    main()
