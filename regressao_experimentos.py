"""Como executar (na raiz do repositório, depois de `prepara-subsets.py`)
    python regressao_experimentos.py

Saídas em `experimentos/regressao/`
    metricas_regressao.csv             tabela principal, no formato da seção 4 do plano
    sobreajuste_grau_polinomial.csv    erro de treino, validação e teste por grau
    previsoes_regressao.csv            preço real, previsto e resíduo de cada registro de teste
    resumo_regressao.md                protocolo e tabelas em texto
    graficos/*.png                     real x previsto, resíduos e sobreajuste
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import KFold, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, PolynomialFeatures, StandardScaler

try:
    sys.stdout.reconfigure(encoding="utf-8")  # evita erro de acento no console do Windows
except Exception:
    pass

PASTA_RAIZ = Path(__file__).resolve().parent
PASTA_SUBSETS = PASTA_RAIZ / "experimentos" / "subsets"
PASTA_SAIDA = PASTA_RAIZ / "experimentos" / "regressao"
PASTA_GRAFICOS = PASTA_SAIDA / "graficos"

SEMENTE = 42  # mesma semente da divisão feita em prepara-subsets.py

# Divisões (mesmos nomes de arquivo gerados por prepara-subsets.py).
DIVISOES = {
    "70_30": (0.70, 0.30),
    "75_25": (0.75, 0.25),
    "80_20": (0.80, 0.20),
}

# Mesmo X e mesmo alvo do protocolo de prepara-subsets.py. O preço não entra em X.
ALVO = "Valor de Venda"
VARIAVEIS_NUMERICAS = [
    "preco_anterior",
    "media_historica_posto",
    "mediana_historica_posto",
    "mediana_municipal",
]
VARIAVEIS_CATEGORICAS = ["Produto", "Bairro", "Bandeira"]
FEATURES = VARIAVEIS_NUMERICAS + VARIAVEIS_CATEGORICAS

GRAUS_CANDIDATOS = [2, 3, 4]  # graus moderados: acima disso o número de termos explode
FOLDS_VALIDACAO = 5


# ----------------------------------------------------------------------------
# Leitura
# ----------------------------------------------------------------------------
def ler_csv(caminho):
    return pd.read_csv(
        caminho,
        sep=";",
        decimal=",",
        encoding="utf-8-sig",
        dtype={"CNPJ da Revenda": "string"},
    )


def carregar_divisao(nome):
    """Carrega treino e teste de uma divisão e confere o protocolo."""
    arq_treino = PASTA_SUBSETS / f"treino_{nome}.csv"
    arq_teste = PASTA_SUBSETS / f"teste_{nome}.csv"
    for arq in (arq_treino, arq_teste):
        if not arq.exists():
            raise FileNotFoundError(
                f"Arquivo não encontrado: {arq}\n"
                "Execute antes: python prepara-subsets.py"
            )
    treino, teste = ler_csv(arq_treino), ler_csv(arq_teste)

    faltantes = [c for c in FEATURES + [ALVO, "tempo", "id_registro"] if c not in treino.columns]
    if faltantes:
        raise ValueError(f"Colunas ausentes no treino de {nome}: {faltantes}")

    # Garantias do protocolo: nada de registro nos dois conjuntos e alvo fora de X.
    assert set(treino["id_registro"]).isdisjoint(set(teste["id_registro"])), "Treino e teste se sobrepõem."
    assert ALVO not in FEATURES, "O alvo não pode estar em X."
    assert treino[ALVO].notna().all() and teste[ALVO].notna().all(), "Alvo com valores ausentes."
    return treino, teste


# ----------------------------------------------------------------------------
# Modelos
# ----------------------------------------------------------------------------
class ImputadorPorProduto(BaseEstimator, TransformerMixin):
    """Preenche as variáveis numéricas ausentes com a mediana do MESMO produto no treino.

    Os preços de produtos diferentes têm níveis muito distintos (etanol perto de R$ 4 e diesel
    perto de R$ 7). Preencher com a mediana de todos os produtos misturados colocaria, por
    exemplo, um diesel com referência de preço de etanol. Se o produto não aparece no treino,
    usa a mediana geral do treino.
    """

    def fit(self, X, y=None):
        self.medianas_geral_ = X[VARIAVEIS_NUMERICAS].median()
        self.medianas_produto_ = X.groupby("Produto")[VARIAVEIS_NUMERICAS].median()
        return self

    def transform(self, X):
        X = X.copy()
        for coluna in VARIAVEIS_NUMERICAS:
            por_produto = X["Produto"].map(self.medianas_produto_[coluna])
            X[coluna] = X[coluna].fillna(por_produto).fillna(self.medianas_geral_[coluna])
        return X


def montar_modelo(grau):
    """Pipeline completo. Todas as transformações são ajustadas só com o treino.

    grau = 1 é a regressão linear. grau >= 2 acrescenta PolynomialFeatures nas
    variáveis numéricas (já padronizadas, para evitar números enormes nas potências).
    """
    etapas_numericas = [
        ("imputador", SimpleImputer(strategy="median")),  # primeiros registros não têm histórico
        ("padronizador", StandardScaler()),
    ]
    if grau > 1:
        etapas_numericas.append(("polinomio", PolynomialFeatures(degree=grau, include_bias=False)))

    pre = ColumnTransformer(
        [
            ("numericas", Pipeline(etapas_numericas), VARIAVEIS_NUMERICAS),
            (
                "categoricas",
                Pipeline(
                    [
                        ("imputador", SimpleImputer(strategy="most_frequent")),
                        ("codificador", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
                    ]
                ),
                VARIAVEIS_CATEGORICAS,
            ),
        ],
        sparse_threshold=0,
    )
    return Pipeline(
        [
            ("imputador_por_produto", ImputadorPorProduto()),
            ("pre", pre),
            ("regressao", LinearRegression()),
        ]
    )


def ajustar_baseline_temporal(treino):
    """Uma reta preço x tempo por produto, ajustada só com o treino."""
    modelos = {}
    for produto, grupo in treino.groupby("Produto"):
        if len(grupo) >= 3 and grupo["tempo"].nunique() >= 2:
            modelos[produto] = LinearRegression().fit(grupo[["tempo"]], grupo[ALVO])
    media_geral = treino[ALVO].mean()
    return modelos, media_geral


def prever_baseline_temporal(modelos, media_geral, df):
    previsto = np.full(len(df), media_geral, dtype=float)  # produto sem reta: média do treino
    for produto, modelo in modelos.items():
        mascara = (df["Produto"] == produto).to_numpy()
        if mascara.any():
            previsto[mascara] = modelo.predict(df.loc[mascara, ["tempo"]])
    return previsto


# ----------------------------------------------------------------------------
# Métricas
# ----------------------------------------------------------------------------
def calcular_metricas(real, previsto):
    return {
        "MAE": float(mean_absolute_error(real, previsto)),
        "RMSE": float(np.sqrt(mean_squared_error(real, previsto))),
        "R2": float(r2_score(real, previsto)),
    }


def rmse_validacao_cruzada(grau, treino):
    """RMSE médio em validação cruzada dentro do treino (usado para escolher o grau)."""
    kfold = KFold(n_splits=FOLDS_VALIDACAO, shuffle=True, random_state=SEMENTE)
    notas = cross_val_score(
        montar_modelo(grau),
        treino[FEATURES],
        treino[ALVO],
        cv=kfold,
        scoring="neg_root_mean_squared_error",
    )
    return float(-notas.mean())


# ----------------------------------------------------------------------------
# Execução de uma divisão
# ----------------------------------------------------------------------------
def executar_divisao(nome, pct_treino, pct_teste):
    treino, teste = carregar_divisao(nome)
    x_treino, y_treino = treino[FEATURES], treino[ALVO]
    x_teste, y_teste = teste[FEATURES], teste[ALVO]

    n_faltantes_treino = int(x_treino[VARIAVEIS_NUMERICAS].isna().any(axis=1).sum())
    n_faltantes_teste = int(x_teste[VARIAVEIS_NUMERICAS].isna().any(axis=1).sum())
    obs_base = (
        f"X = 4 numéricas + 3 categóricas; imputação pela mediana do produto no treino "
        f"({n_faltantes_treino} no treino, {n_faltantes_teste} no teste); semente {SEMENTE}"
    )

    # 1) Todos os graus (1 = linear), com erro de treino, validação cruzada e teste.
    diagnostico = []
    modelos_ajustados = {}
    for grau in [1] + GRAUS_CANDIDATOS:
        modelo = montar_modelo(grau).fit(x_treino, y_treino)
        modelos_ajustados[grau] = modelo
        m_treino = calcular_metricas(y_treino, modelo.predict(x_treino))
        m_teste = calcular_metricas(y_teste, modelo.predict(x_teste))
        diagnostico.append(
            {
                "Divisão": f"{int(pct_treino * 100)}/{int(pct_teste * 100)}",
                "Grau": grau,
                "N termos": int(modelo[:-1].transform(x_treino.head(2)).shape[1]),
                "RMSE validação cruzada (treino)": rmse_validacao_cruzada(grau, treino),
                "MAE treino": m_treino["MAE"],
                "RMSE treino": m_treino["RMSE"],
                "R2 treino": m_treino["R2"],
                "MAE teste": m_teste["MAE"],
                "RMSE teste": m_teste["RMSE"],
                "R2 teste": m_teste["R2"],
                "Escolhido": False,
            }
        )

    # 2) Escolha do grau polinomial: menor RMSE de validação cruzada, sem olhar o teste.
    candidatos = [d for d in diagnostico if d["Grau"] in GRAUS_CANDIDATOS]
    melhor = min(candidatos, key=lambda d: d["RMSE validação cruzada (treino)"])
    melhor["Escolhido"] = True
    grau_escolhido = melhor["Grau"]

    # 3) Baseline temporal (referência).
    modelos_tempo, media_treino = ajustar_baseline_temporal(treino)
    prev_tempo = prever_baseline_temporal(modelos_tempo, media_treino, teste)

    previsoes = {
        "Linear": (1, modelos_ajustados[1].predict(x_teste)),
        "Polinomial": (grau_escolhido, modelos_ajustados[grau_escolhido].predict(x_teste)),
        "Linear (baseline temporal)": (1, prev_tempo),
    }

    linhas_metricas, linhas_previsao = [], []
    for metodo, (grau, previsto) in previsoes.items():
        met = calcular_metricas(y_teste, previsto)
        if metodo == "Linear (baseline temporal)":
            obs = f"Referência: reta preço x tempo por produto, ajustada só no treino; semente {SEMENTE}"
        elif metodo == "Polinomial":
            obs = f"Grau {grau} escolhido por validação cruzada ({FOLDS_VALIDACAO} folds) no treino; {obs_base}"
        else:
            obs = obs_base
        linhas_metricas.append(
            {
                "Método": metodo,
                "Treino": f"{int(pct_treino * 100)}%",
                "Teste": f"{int(pct_teste * 100)}%",
                "N treino": len(treino),
                "N teste": len(teste),
                "Grau": grau,
                "MAE": met["MAE"],
                "RMSE": met["RMSE"],
                "R2": met["R2"],
                "Observações": obs,
            }
        )
        linhas_previsao.append(
            pd.DataFrame(
                {
                    "Divisão": f"{int(pct_treino * 100)}/{int(pct_teste * 100)}",
                    "Método": metodo,
                    "Grau": grau,
                    "id_registro": teste["id_registro"].to_numpy(),
                    "Produto": teste["Produto"].to_numpy(),
                    "Preço real": y_teste.to_numpy(),
                    "Preço previsto": previsto,
                    "Resíduo": y_teste.to_numpy() - previsto,
                }
            )
        )

    print(
        f"[{nome}] treino={len(treino)} teste={len(teste)} | grau escolhido={grau_escolhido} | "
        + " | ".join(f"{l['Método']}: RMSE={l['RMSE']:.4f} R2={l['R2']:.4f}" for l in linhas_metricas)
    )
    return linhas_metricas, diagnostico, pd.concat(linhas_previsao, ignore_index=True)


# ----------------------------------------------------------------------------
# Saídas
# ----------------------------------------------------------------------------
def salvar_csv(df, caminho):
    df.to_csv(caminho, index=False, sep=";", decimal=",", encoding="utf-8-sig")


def gerar_graficos(previsoes, diagnostico):
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib não instalado: gráficos não gerados (pip install matplotlib).")
        return False

    PASTA_GRAFICOS.mkdir(parents=True, exist_ok=True)
    divisoes = list(previsoes["Divisão"].unique())
    metodos = ["Linear", "Polinomial"]
    lim_min, lim_max = previsoes["Preço real"].min(), previsoes["Preço real"].max()
    margem = 0.05 * (lim_max - lim_min)
    faixa = (lim_min - margem, lim_max + margem)

    def grade(titulo, arquivo, desenhar):
        fig, eixos = plt.subplots(len(metodos), len(divisoes), figsize=(5 * len(divisoes), 4.4 * len(metodos)), squeeze=False)
        for i, metodo in enumerate(metodos):
            for j, div in enumerate(divisoes):
                sub = previsoes[(previsoes["Método"] == metodo) & (previsoes["Divisão"] == div)]
                desenhar(eixos[i][j], sub, metodo, div)
        fig.suptitle(titulo, fontsize=13)
        fig.tight_layout()
        fig.savefig(PASTA_GRAFICOS / arquivo, dpi=130)
        plt.close(fig)

    def real_previsto(ax, sub, metodo, div):
        fora = int(((sub["Preço previsto"] < faixa[0]) | (sub["Preço previsto"] > faixa[1])).sum())
        ax.scatter(sub["Preço real"], sub["Preço previsto"], s=8, alpha=0.4)
        ax.plot(faixa, faixa, color="red", lw=1)
        ax.set_xlim(faixa)
        ax.set_ylim(faixa)
        r2 = r2_score(sub["Preço real"], sub["Preço previsto"])
        grau = int(sub["Grau"].iloc[0])
        rotulo = metodo if metodo == "Linear" else f"Polinomial (grau {grau})"
        extra = f" | {fora} fora do eixo" if fora else ""
        ax.set_title(f"{rotulo} | {div} | R²={r2:.4f}{extra}", fontsize=9)
        ax.set_xlabel("Preço real (R$)")
        ax.set_ylabel("Preço previsto (R$)")

    def residuos(ax, sub, metodo, div):
        ax.scatter(sub["Preço previsto"], sub["Resíduo"], s=8, alpha=0.4)
        ax.axhline(0, color="red", lw=1)
        ax.set_xlim(faixa)
        grau = int(sub["Grau"].iloc[0])
        rotulo = metodo if metodo == "Linear" else f"Polinomial (grau {grau})"
        ax.set_title(f"{rotulo} | {div}", fontsize=9)
        ax.set_xlabel("Preço previsto (R$)")
        ax.set_ylabel("Resíduo = real - previsto (R$)")

    def histograma(ax, sub, metodo, div):
        corte = sub["Resíduo"].abs().quantile(0.99)  # ignora o 1% mais extremo só para enxergar o formato
        ax.hist(sub["Resíduo"].clip(-corte, corte), bins=50)
        ax.axvline(0, color="red", lw=1)
        grau = int(sub["Grau"].iloc[0])
        rotulo = metodo if metodo == "Linear" else f"Polinomial (grau {grau})"
        ax.set_title(f"{rotulo} | {div}", fontsize=9)
        ax.set_xlabel("Resíduo (R$)")
        ax.set_ylabel("Registros de teste")

    grade("Preço real x previsto (conjunto de teste)", "real_vs_previsto.png", real_previsto)
    grade("Resíduos x preço previsto (conjunto de teste)", "residuos.png", residuos)
    grade("Distribuição dos resíduos (conjunto de teste)", "histograma_residuos.png", histograma)

    # Sobreajuste: erro por grau, treino x validação cruzada x teste.
    fig, eixos = plt.subplots(1, len(divisoes), figsize=(5 * len(divisoes), 4.2), squeeze=False)
    for j, div in enumerate(divisoes):
        sub = diagnostico[diagnostico["Divisão"] == div].sort_values("Grau")
        ax = eixos[0][j]
        ax.plot(sub["Grau"], sub["RMSE treino"], marker="o", label="Treino")
        ax.plot(sub["Grau"], sub["RMSE validação cruzada (treino)"], marker="o", label="Validação cruzada")
        ax.plot(sub["Grau"], sub["RMSE teste"], marker="o", label="Teste")
        ax.set_xticks(sub["Grau"])
        ax.set_title(f"Divisão {div}", fontsize=10)
        ax.set_xlabel("Grau (1 = linear)")
        ax.set_ylabel("RMSE (R$)")
        ax.legend(fontsize=8)
    fig.suptitle("Sobreajuste: erro por grau do polinômio", fontsize=13)
    fig.tight_layout()
    fig.savefig(PASTA_GRAFICOS / "sobreajuste_grau.png", dpi=130)
    plt.close(fig)
    return True


def main():
    PASTA_SAIDA.mkdir(parents=True, exist_ok=True)
    todas_metricas, todo_diagnostico, todas_previsoes = [], [], []

    for nome, (pct_treino, pct_teste) in DIVISOES.items():
        metricas, diagnostico, previsoes = executar_divisao(nome, pct_treino, pct_teste)
        todas_metricas += metricas
        todo_diagnostico += diagnostico
        todas_previsoes.append(previsoes)

    metricas = pd.DataFrame(todas_metricas)
    diagnostico = pd.DataFrame(todo_diagnostico)
    previsoes = pd.concat(todas_previsoes, ignore_index=True)

    salvar_csv(metricas, PASTA_SAIDA / "metricas_regressao.csv")
    salvar_csv(diagnostico, PASTA_SAIDA / "sobreajuste_grau_polinomial.csv")
    salvar_csv(previsoes, PASTA_SAIDA / "previsoes_regressao.csv")

    gerar_graficos(previsoes, diagnostico)

    print("\nArquivos salvos em:", PASTA_SAIDA)


if __name__ == "__main__":
    main()
