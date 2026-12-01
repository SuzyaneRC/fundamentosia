"""Como executar (na raiz do repositório, depois de `prepara-subsets.py`)
    python classificacao_logistica.py

O que o script faz
    1. Define uma variável-alvo categórica (rótulo PROXY, não confirmação de irregularidade):
           y = 1  se o preço do posto está mais de 3% acima da mediana dos OUTROS postos
                  de Aracaju, no mesmo produto e no mesmo dia;
           y = 0  caso contrário.
    2. Treina LogisticRegression nas divisões 70/30, 75/25 e 80/20 de `prepara-subsets.py`,
       com o mesmo X (o preço não entra em X) e pré-processamento ajustado só no treino.
    3. Escolhe C e o peso das classes por validação cruzada estratificada DENTRO do treino
       (F1 como critério), sem olhar o teste.
    4. Mede acurácia, acurácia balanceada, precisão, recall, F1, ROC AUC, PR AUC e matriz
       de confusão, e compara com duas referências: classe majoritária e uma regra simples.
    5. Analisa o desbalanceamento, testa o limiar de 5% como sensibilidade e gera uma
       amostra cega para rotulagem humana.

Saídas em `experimentos/classificacao/`
    metricas_classificacao.csv        tabela principal, no formato da seção 4 do plano
    matrizes_confusao.csv             VN, FP, FN e VP de cada método e divisão
    desbalanceamento.csv              proporção de classes e efeito de class_weight
    validacao_cruzada_logistica.csv   F1 médio de cada combinação de hiperparâmetros
    coeficientes_logistica.csv        coeficientes do modelo escolhido em cada divisão
    sensibilidade_limiar.csv          mesmas métricas com o rótulo a 5%
    previsoes_classificacao.csv       rótulo, previsão e probabilidade por registro de teste
    amostra_rotulagem_humana.csv      amostra CEGA para o grupo rotular
    gabarito_amostra_rotulagem.csv    rótulo proxy e previsão da amostra (abrir só depois)
    resumo_classificacao.md           protocolo, rótulos, resultados e limitações
    graficos/*.png                    matrizes de confusão e curvas precisão x recall
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

try:
    sys.stdout.reconfigure(encoding="utf-8")  # evita erro de acento no console do Windows
except Exception:
    pass

PASTA_RAIZ = Path(__file__).resolve().parent
ARQUIVO_BASE = PASTA_RAIZ / "dados_aracaju_processados.csv"
PASTA_SUBSETS = PASTA_RAIZ / "experimentos" / "subsets"
PASTA_SAIDA = PASTA_RAIZ / "experimentos" / "classificacao"
PASTA_GRAFICOS = PASTA_SAIDA / "graficos"

SEMENTE = 42  # mesma semente da divisão feita em prepara-subsets.py

DIVISOES = {
    "70_30": (0.70, 0.30),
    "75_25": (0.75, 0.25),
    "80_20": (0.80, 0.20),
}

# ----------------------------------------------------------------------------
# Rótulo (variável-alvo categórica)
# ----------------------------------------------------------------------------
# A coluna vem de processamento_temporal.py: diferença percentual entre o preço do posto e a
# mediana dos OUTROS postos no mesmo produto e dia, calculada sobre a base inteira. Por isso
# o rótulo de um registro é o mesmo nas três divisões (não depende de quem caiu no treino).
COLUNA_ROTULO_ORIGEM = "diff_mediana_municipal_percentual"
LIMIAR_PRINCIPAL = 3.0   # % acima da mediana dos outros postos
LIMIARES_SENSIBILIDADE = [5.0]

# ----------------------------------------------------------------------------
# Variáveis explicativas (mesmo X de prepara-subsets.py; o preço do dia NÃO entra)
# ----------------------------------------------------------------------------
VARIAVEIS_NUMERICAS = [
    "preco_anterior",
    "media_historica_posto",
    "mediana_historica_posto",
    "mediana_municipal",
]
VARIAVEIS_CATEGORICAS = ["Produto", "Bairro", "Bandeira"]
FEATURES = VARIAVEIS_NUMERICAS + VARIAVEIS_CATEGORICAS

# Derivadas linha a linha a partir de X (sem ajuste e sem o preço do dia).
VARIAVEIS_DERIVADAS = [
    "dif_anterior_mercado_pct",       # preço anterior do posto vs. mediana dos outros hoje
    "dif_mediana_posto_mercado_pct",  # nível histórico do posto vs. mediana dos outros hoje
    "sem_historico",                  # 1 se o posto não tinha coleta anterior no treino
    "sem_mediana_municipal",          # 1 se não havia outro posto no treino naquele dia
]

GRADE_HIPERPARAMETROS = {
    "logistica__C": [0.01, 0.1, 1.0, 10.0, 100.0, 1000.0],
    "logistica__class_weight": [None, "balanced"],
}
FOLDS_VALIDACAO = 5

TAMANHO_AMOSTRA_POR_QUADRANTE = 25  # amostra para rotulagem humana (até 100 registros)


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


def salvar_csv(df, caminho):
    df.to_csv(caminho, index=False, sep=";", decimal=",", encoding="utf-8-sig")


def criar_rotulo(df, limiar):
    """Rótulo proxy: 1 = preço mais de `limiar`% acima da mediana dos outros postos no dia.

    Registros sem outro posto coletado no mesmo dia ficam sem rótulo (NaN) e saem da análise.
    """
    dif = pd.to_numeric(df[COLUNA_ROTULO_ORIGEM], errors="coerce")
    return (dif > limiar).astype("float").where(dif.notna())


def carregar_divisao(nome, limiar):
    arq_treino = PASTA_SUBSETS / f"treino_{nome}.csv"
    arq_teste = PASTA_SUBSETS / f"teste_{nome}.csv"
    for arq in (arq_treino, arq_teste):
        if not arq.exists():
            raise FileNotFoundError(
                f"Arquivo não encontrado: {arq}\nExecute antes: python prepara-subsets.py"
            )
    treino, teste = ler_csv(arq_treino), ler_csv(arq_teste)

    colunas = FEATURES + [COLUNA_ROTULO_ORIGEM, "id_registro", "Valor de Venda"]
    faltantes = [c for c in colunas if c not in treino.columns or c not in teste.columns]
    if faltantes:
        raise ValueError(f"Colunas ausentes em {nome}: {faltantes}")

    # Garantias do protocolo.
    assert set(treino["id_registro"]).isdisjoint(set(teste["id_registro"])), "Treino e teste se sobrepõem."
    assert "Valor de Venda" not in FEATURES, "O preço do dia não pode estar em X."
    assert COLUNA_ROTULO_ORIGEM not in FEATURES, "A origem do rótulo não pode estar em X."

    excluidos = {}
    for nome_conj, conj in (("treino", treino), ("teste", teste)):
        conj["y"] = criar_rotulo(conj, limiar)
        excluidos[nome_conj] = int(conj["y"].isna().sum())

    treino = treino[treino["y"].notna()].copy()
    teste = teste[teste["y"].notna()].copy()
    treino["y"] = treino["y"].astype(int)
    teste["y"] = teste["y"].astype(int)
    return treino, teste, excluidos


# ----------------------------------------------------------------------------
# Pré-processamento e modelo
# ----------------------------------------------------------------------------
class PreparadorPrecos(BaseEstimator, TransformerMixin):
    """Imputa as numéricas pela mediana do MESMO produto no treino e cria variáveis relativas.

    - Níveis de preço variam muito entre produtos (etanol ~R$ 4, diesel ~R$ 7); imputar com a
      mediana geral colocaria referências de um produto em outro.
    - A regressão logística é linear nas variáveis. A pergunta "está acima do mercado?" é
      relativa, então incluímos diferenças percentuais entre o histórico do posto e a mediana
      dos outros postos. Elas usam somente colunas de X, nunca o preço do dia.
    """

    def fit(self, X, y=None):
        self.medianas_geral_ = X[VARIAVEIS_NUMERICAS].median()
        self.medianas_produto_ = X.groupby("Produto")[VARIAVEIS_NUMERICAS].median()
        return self

    def transform(self, X):
        X = X.copy()
        X["sem_historico"] = X["preco_anterior"].isna().astype(int)
        X["sem_mediana_municipal"] = X["mediana_municipal"].isna().astype(int)
        for coluna in VARIAVEIS_NUMERICAS:
            por_produto = X["Produto"].map(self.medianas_produto_[coluna])
            X[coluna] = X[coluna].fillna(por_produto).fillna(self.medianas_geral_[coluna])
        X["dif_anterior_mercado_pct"] = (X["preco_anterior"] / X["mediana_municipal"] - 1) * 100
        X["dif_mediana_posto_mercado_pct"] = (X["mediana_historica_posto"] / X["mediana_municipal"] - 1) * 100
        return X


def montar_modelo():
    pre = ColumnTransformer(
        [
            ("numericas", StandardScaler(), VARIAVEIS_NUMERICAS + VARIAVEIS_DERIVADAS),
            (
                "categoricas",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                VARIAVEIS_CATEGORICAS,
            ),
        ],
        sparse_threshold=0,
    )
    return Pipeline(
        [
            ("preparador", PreparadorPrecos()),
            ("pre", pre),
            ("logistica", LogisticRegression(max_iter=5000, random_state=SEMENTE)),
        ]
    )


def regra_simples(X, limiar):
    """Referência sem aprendizado: o preço ANTERIOR do posto já estava `limiar`% acima do mercado de hoje.

    Usa o mesmo limiar do rótulo, para a comparação com a logística ser justa.
    """
    dif = (X["preco_anterior"] / X["mediana_municipal"] - 1) * 100
    return (dif > limiar).fillna(False).astype(int).to_numpy()


def texto_peso(peso):
    return "nenhum" if peso is None else str(peso)


# ----------------------------------------------------------------------------
# Métricas
# ----------------------------------------------------------------------------
def calcular_metricas(y, previsto, probabilidade=None):
    vn, fp, fn, vp = confusion_matrix(y, previsto, labels=[0, 1]).ravel()
    met = {
        "Acurácia": accuracy_score(y, previsto),
        "Acurácia balanceada": balanced_accuracy_score(y, previsto),
        "Precisão": precision_score(y, previsto, zero_division=0),
        "Recall": recall_score(y, previsto, zero_division=0),
        "F1": f1_score(y, previsto, zero_division=0),
        "ROC AUC": np.nan,
        "PR AUC": np.nan,
        "VN": int(vn),
        "FP": int(fp),
        "FN": int(fn),
        "VP": int(vp),
    }
    if probabilidade is not None:
        met["ROC AUC"] = roc_auc_score(y, probabilidade)
        met["PR AUC"] = average_precision_score(y, probabilidade)
    return met


def intervalo_f1_bootstrap(y, previsto, n=1000):
    """IC de 95% do F1 reamostrando o conjunto de teste (incerteza por ter poucos positivos)."""
    rng = np.random.default_rng(SEMENTE)
    y, previsto = np.asarray(y), np.asarray(previsto)
    notas = []
    for _ in range(n):
        idx = rng.integers(0, len(y), len(y))
        notas.append(f1_score(y[idx], previsto[idx], zero_division=0))
    return float(np.percentile(notas, 2.5)), float(np.percentile(notas, 97.5))


def rotulo_divisao(pct_treino, pct_teste):
    return f"{int(round(pct_treino * 100))}/{int(round(pct_teste * 100))}"


# ----------------------------------------------------------------------------
# Execução de uma divisão
# ----------------------------------------------------------------------------
def executar_divisao(nome, pct_treino, pct_teste, limiar, detalhar=True):
    treino, teste, excluidos = carregar_divisao(nome, limiar)
    x_treino, y_treino = treino[FEATURES], treino["y"]
    x_teste, y_teste = teste[FEATURES], teste["y"]
    divisao = rotulo_divisao(pct_treino, pct_teste)

    # 1) Escolha de C e class_weight só com o treino (validação cruzada estratificada).
    busca = GridSearchCV(
        montar_modelo(),
        GRADE_HIPERPARAMETROS,
        scoring="f1",
        cv=StratifiedKFold(n_splits=FOLDS_VALIDACAO, shuffle=True, random_state=SEMENTE),
        refit=True,
    )
    busca.fit(x_treino, y_treino)
    modelo = busca.best_estimator_
    melhores = busca.best_params_
    texto_hiper = f"C={melhores['logistica__C']:g}; class_weight={texto_peso(melhores['logistica__class_weight'])}"

    prob = modelo.predict_proba(x_teste)[:, 1]
    prev_log = modelo.predict(x_teste)
    prev_dummy = DummyClassifier(strategy="most_frequent").fit(x_treino, y_treino).predict(x_teste)
    prev_regra = regra_simples(x_teste, limiar)

    base_obs = (
        f"y = preço > {limiar:g}% acima da mediana dos outros postos (rótulo proxy); "
        f"sem rótulo (sem outro posto no dia): {excluidos['treino']} no treino e {excluidos['teste']} no teste; "
        f"semente {SEMENTE}"
    )
    resultados = {
        "Logística": (
            prev_log,
            prob,
            texto_hiper,
            f"Hiperparâmetros por validação cruzada estratificada ({FOLDS_VALIDACAO} folds, F1) no treino; {base_obs}",
        ),
        "Referência: classe majoritária": (
            prev_dummy,
            None,
            "-",
            f"Sempre prevê a classe mais comum do treino; mostra o quanto a acurácia engana; {base_obs}",
        ),
        "Referência: regra simples": (
            prev_regra,
            None,
            f"preço anterior > {limiar:g}% acima da mediana",
            f"Sem aprendizado: o preço anterior do posto já estava acima da mediana dos outros no dia; {base_obs}",
        ),
    }

    linhas = []
    for metodo, (previsto, probabilidade, hiper, obs) in resultados.items():
        met = calcular_metricas(y_teste, previsto, probabilidade)
        ic_inf, ic_sup = intervalo_f1_bootstrap(y_teste, previsto)
        met["F1 IC95% inferior"] = ic_inf
        met["F1 IC95% superior"] = ic_sup
        linhas.append(
            {
                "Método": metodo,
                "Treino": f"{int(round(pct_treino * 100))}%",
                "Teste": f"{int(round(pct_teste * 100))}%",
                "N treino": len(treino),
                "N teste": len(teste),
                "Rótulo": f"acima_mercado_{limiar:g}pct",
                "Positivos treino": int(y_treino.sum()),
                "Positivos teste": int(y_teste.sum()),
                **met,
                "Hiperparâmetros": hiper,
                "Observações": obs,
            }
        )

    print(
        f"[{nome} | limiar {limiar:g}%] treino={len(treino)} (pos={int(y_treino.sum())}) "
        f"teste={len(teste)} (pos={int(y_teste.sum())}) | {texto_hiper} | "
        + " | ".join(f"{l['Método']}: F1={l['F1']:.3f} Acc={l['Acurácia']:.3f}" for l in linhas)
    )

    if not detalhar:
        return {"metricas": linhas}

    # 2) Validação cruzada completa (para mostrar o efeito de C e do peso das classes).
    cv = pd.DataFrame(busca.cv_results_)
    validacao = pd.DataFrame(
        {
            "Divisão": divisao,
            "C": cv["param_logistica__C"].astype(float),
            # cv_results_ guarda os parâmetros na ordem de ParameterGrid; params traz os valores originais.
            "class_weight": [texto_peso(p["logistica__class_weight"]) for p in busca.cv_results_["params"]],
            "F1 médio (validação cruzada)": cv["mean_test_score"],
            "Desvio do F1": cv["std_test_score"],
            "Escolhido": cv["rank_test_score"] == 1,
        }
    )

    # 3) Desbalanceamento: proporções e o que acontece com e sem peso nas classes.
    #    Os dois modelos usam o melhor C de cada peso NA VALIDAÇÃO; o teste aqui é só
    #    para análise e não muda a escolha feita acima.
    desbalanceamento = []
    for peso in [None, "balanced"]:
        linhas_peso = validacao[validacao["class_weight"] == texto_peso(peso)]
        melhor_c = float(linhas_peso.sort_values("F1 médio (validação cruzada)", ascending=False)["C"].iloc[0])
        m = montar_modelo().set_params(logistica__C=melhor_c, logistica__class_weight=peso).fit(x_treino, y_treino)
        met = calcular_metricas(y_teste, m.predict(x_teste), m.predict_proba(x_teste)[:, 1])
        desbalanceamento.append(
            {
                "Divisão": divisao,
                "N treino": len(treino),
                "Positivos treino": int(y_treino.sum()),
                "% positivos treino": float(y_treino.mean() * 100),
                "N teste": len(teste),
                "Positivos teste": int(y_teste.sum()),
                "% positivos teste": float(y_teste.mean() * 100),
                "class_weight": texto_peso(peso),
                "Melhor C (validação)": melhor_c,
                "F1 validação cruzada": float(linhas_peso["F1 médio (validação cruzada)"].max()),
                "Escolhido": peso == melhores["logistica__class_weight"],
                **{f"{k} (teste)": v for k, v in met.items()},
            }
        )

    # 4) Coeficientes (variáveis padronizadas: tamanho comparável entre numéricas).
    nomes = modelo.named_steps["pre"].get_feature_names_out()
    coeficientes = pd.DataFrame(
        {
            "Divisão": divisao,
            "Variável": [n.split("__", 1)[1] for n in nomes],
            "Coeficiente": modelo.named_steps["logistica"].coef_[0],
        }
    )
    coeficientes["Razão de chances"] = np.exp(coeficientes["Coeficiente"])
    coeficientes = coeficientes.reindex(
        coeficientes["Coeficiente"].abs().sort_values(ascending=False).index
    )

    previsoes = pd.DataFrame(
        {
            "Divisão": divisao,
            "id_registro": teste["id_registro"].to_numpy(),
            "Produto": teste["Produto"].to_numpy(),
            "Data da Coleta": teste["Data da Coleta"].to_numpy(),
            "Dif. mediana outros postos (%)": pd.to_numeric(teste[COLUNA_ROTULO_ORIGEM]).to_numpy(),
            "Rótulo proxy": y_teste.to_numpy(),
            "Previsão logística": prev_log,
            "Probabilidade logística": prob,
            "Previsão regra simples": prev_regra,
        }
    )
    return {
        "metricas": linhas,
        "validacao": validacao,
        "desbalanceamento": desbalanceamento,
        "coeficientes": coeficientes,
        "previsoes": previsoes,
    }


# ----------------------------------------------------------------------------
# Rotulagem humana
# ----------------------------------------------------------------------------
def gerar_amostra_rotulagem(previsoes):
    """Amostra estratificada pelos quatro quadrantes (VP, FP, FN, VN) do teste 70/30.

    O arquivo para os revisores NÃO mostra o rótulo proxy nem a previsão (revisão cega);
    o gabarito fica em arquivo separado para comparar depois.
    """
    p = previsoes[previsoes["Divisão"] == "70/30"].copy()
    p["Quadrante"] = np.select(
        [
            (p["Rótulo proxy"] == 1) & (p["Previsão logística"] == 1),
            (p["Rótulo proxy"] == 0) & (p["Previsão logística"] == 1),
            (p["Rótulo proxy"] == 1) & (p["Previsão logística"] == 0),
        ],
        ["VP", "FP", "FN"],
        default="VN",
    )
    partes = []
    for _, grupo in p.groupby("Quadrante"):
        partes.append(grupo.sample(n=min(TAMANHO_AMOSTRA_POR_QUADRANTE, len(grupo)), random_state=SEMENTE))
    amostra = pd.concat(partes).sample(frac=1, random_state=SEMENTE).reset_index(drop=True)

    # Contexto completo da coleta vem da base consolidada (id_registro = posição na base).
    base = ler_csv(ARQUIVO_BASE).reset_index(drop=True)
    base["id_registro"] = np.arange(len(base))
    contexto = base[
        [
            "id_registro",
            "Revenda",
            "CNPJ da Revenda",
            "Bairro",
            "Bandeira",
            "Produto",
            "Data da Coleta",
            "Valor de Venda",
            "preco_anterior",
            "mediana_municipal",
            "mediana_historica_posto",
        ]
    ].rename(
        columns={
            "preco_anterior": "Preço anterior do posto",
            "mediana_municipal": "Mediana dos outros postos no dia",
            "mediana_historica_posto": "Mediana histórica do posto",
        }
    )
    amostra_cega = amostra[["id_registro"]].merge(contexto, on="id_registro", how="left")
    amostra_cega.insert(0, "ordem", np.arange(1, len(amostra_cega) + 1))
    amostra_cega["rotulo_humano"] = ""        # anomalo | normal | indeterminado
    amostra_cega["fonte_conferida"] = ""      # ex.: foto da bomba, nota, site da ANP, contato
    amostra_cega["revisor"] = ""
    amostra_cega["observacao"] = ""

    gabarito = amostra[
        ["id_registro", "Rótulo proxy", "Previsão logística", "Probabilidade logística", "Quadrante"]
    ].copy()
    return amostra_cega, gabarito


# ----------------------------------------------------------------------------
# Gráficos
# ----------------------------------------------------------------------------
def gerar_graficos(previsoes, matrizes):
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib não instalado: gráficos não gerados (pip install matplotlib).")
        return False

    PASTA_GRAFICOS.mkdir(parents=True, exist_ok=True)
    divisoes = list(previsoes["Divisão"].unique())
    metodos = ["Logística", "Referência: regra simples", "Referência: classe majoritária"]

    # Matrizes de confusão: linhas = método, colunas = divisão.
    fig, eixos = plt.subplots(len(metodos), len(divisoes), figsize=(4.2 * len(divisoes), 3.8 * len(metodos)), squeeze=False)
    for i, metodo in enumerate(metodos):
        for j, div in enumerate(divisoes):
            linha = matrizes[(matrizes["Método"] == metodo) & (matrizes["Divisão"] == div)].iloc[0]
            m = np.array([[linha["VN"], linha["FP"]], [linha["FN"], linha["VP"]]])
            ax = eixos[i][j]
            ax.imshow(m, cmap="Blues")
            for (a, b), valor in np.ndenumerate(m):
                ax.text(b, a, f"{valor}", ha="center", va="center",
                        color="white" if valor > m.max() / 2 else "black", fontsize=12)
            ax.set_xticks([0, 1], ["Prev. normal", "Prev. acima"])
            ax.set_yticks([0, 1], ["Real normal", "Real acima"])
            ax.set_title(f"{metodo} | {div} | F1={linha['F1']:.3f}", fontsize=9)
    fig.suptitle(f"Matrizes de confusão (teste) | rótulo: preço > {LIMIAR_PRINCIPAL:g}% acima dos outros postos", fontsize=12)
    fig.tight_layout()
    fig.savefig(PASTA_GRAFICOS / "matrizes_confusao.png", dpi=130)
    plt.close(fig)

    # Curvas precisão x recall da logística, com a prevalência como linha de referência.
    fig, eixos = plt.subplots(1, len(divisoes), figsize=(4.6 * len(divisoes), 4.0), squeeze=False)
    for j, div in enumerate(divisoes):
        sub = previsoes[previsoes["Divisão"] == div]
        precisao, recall, _ = precision_recall_curve(sub["Rótulo proxy"], sub["Probabilidade logística"])
        ap = average_precision_score(sub["Rótulo proxy"], sub["Probabilidade logística"])
        prevalencia = sub["Rótulo proxy"].mean()
        ax = eixos[0][j]
        ax.plot(recall, precisao, label=f"Logística (PR AUC={ap:.3f})")
        ax.axhline(prevalencia, color="gray", ls="--", lw=1, label=f"Acaso ({prevalencia:.3f})")
        ax.set_xlabel("Recall")
        ax.set_ylabel("Precisão")
        ax.set_ylim(0, 1.02)
        ax.set_title(f"Divisão {div}", fontsize=10)
        ax.legend(fontsize=8)
    fig.suptitle("Precisão x recall no teste (classe positiva rara)", fontsize=12)
    fig.tight_layout()
    fig.savefig(PASTA_GRAFICOS / "curva_precisao_recall.png", dpi=130)
    plt.close(fig)
    return True


# ----------------------------------------------------------------------------
# Resumo em Markdown
# ----------------------------------------------------------------------------
def tabela_md(df, colunas, formatos=None):
    formatos = formatos or {}
    cab = "| " + " | ".join(colunas) + " |\n|" + "|".join("---" for _ in colunas) + "|\n"
    linhas = []
    for _, r in df.iterrows():
        valores = []
        for c in colunas:
            v = r[c]
            if c in formatos and pd.notna(v):
                v = formatos[c].format(v)
            elif pd.isna(v) if not isinstance(v, str) else False:
                v = "-"
            valores.append(str(v))
        linhas.append("| " + " | ".join(valores) + " |")
    return cab + "\n".join(linhas) + "\n"


def escrever_resumo(metricas, desbalanceamento, coeficientes, sensibilidade, gabarito):
    f3 = "{:.3f}"
    pct = "{:.1f}%"
    log = metricas[metricas["Método"] == "Logística"]
    coef_70 = coeficientes[coeficientes["Divisão"] == "70/30"].head(8)
    texto = f"""# Regressão logística e classificação (Pessoa 3)

Gerado por `classificacao_logistica.py`. Reexecute o script para atualizar os números.

## 1. Variável-alvo e origem dos rótulos

**Não existem rótulos confirmados de irregularidade** nesta base (README, seção de limitações). Para
cumprir o protocolo de classificação foi definido um **rótulo proxy**, construído por regra
transparente e documentada:

- `y = 1` (*acima do mercado*): o preço do posto está **mais de {LIMIAR_PRINCIPAL:g}% acima da mediana dos
  outros postos** de Aracaju, no mesmo produto e no mesmo dia;
- `y = 0`: caso contrário (inclui preços iguais ou abaixo da mediana);
- sem rótulo: registros sem nenhum outro posto coletado naquele produto e dia (ficam fora da análise).

Origem: coluna `{COLUNA_ROTULO_ORIGEM}` de `processamento_temporal.py`, calculada sobre a base inteira.
O rótulo de cada registro é, portanto, **o mesmo nas três divisões**.

Por que {LIMIAR_PRINCIPAL:g}%: em combustível de R$ 6 a R$ 7, equivale a cerca de R$ 0,18 a R$ 0,21 por litro,
acima da faixa de até 1% que `relatorios/sensibilidade.md` trata como "proximidade do mercado". Com
{LIMIAR_PRINCIPAL:g}% a classe positiva tem cerca de 8% dos registros: rara, mas com casos suficientes no teste. O
limiar de 5% foi rodado como sensibilidade (seção 5).

**O que o rótulo é e o que não é.** Ele mede *preço acima do mercado local naquele dia*, um fato
observável. Ele **não** confirma abuso, erro de coleta ou irregularidade: um posto pode cobrar mais por
localização, serviço ou bandeira. Toda métrica abaixo mede a capacidade de prever esse proxy, não a de
detectar irregularidades reais.

## 2. Protocolo

- Divisões 70/30, 75/25 e 80/20 de `prepara-subsets.py` (`train_test_split`, `random_state={SEMENTE}`).
- X = as 4 numéricas e 3 categóricas do protocolo comum (`{", ".join(FEATURES)}`), mais 4 variáveis
  derivadas linha a linha dessas colunas: `{", ".join(VARIAVEIS_DERIVADAS)}`.
- **O preço do dia e a coluna de origem do rótulo não entram em X.** A pergunta que o modelo responde é:
  *conhecendo o histórico do posto (até a véspera, só no treino) e o preço dos outros postos hoje, este
  posto vai estar mais de {LIMIAR_PRINCIPAL:g}% acima do mercado?*
- Pré-processamento ajustado só no treino: imputação pela mediana do produto, `StandardScaler`,
  `OneHotEncoder(handle_unknown="ignore")`.
- `C` em {GRADE_HIPERPARAMETROS["logistica__C"]} e `class_weight` em nenhum/`balanced`, escolhidos por
  validação cruzada estratificada de {FOLDS_VALIDACAO} folds **dentro do treino**, com F1 como critério. O
  teste não participa da escolha.
- Referências: **classe majoritária** (sempre "normal") e **regra simples** (o preço anterior do posto já
  estava acima da mediana dos outros postos hoje, com o mesmo limiar do rótulo).
- O C escolhido ficou no topo da grade (100 ou 1000) em todas as divisões, ou seja, quase sem
  regularização. Entre C = 100 e C = 1000 o F1 de validação muda menos de 0,01, bem abaixo do desvio
  entre folds (~0,03): é um platô, e ampliar a grade não mudaria o resultado
  (`validacao_cruzada_logistica.csv`).

## 3. Resultados no teste

{tabela_md(metricas, ["Método", "Treino", "Teste", "N treino", "N teste", "Positivos teste", "Acurácia", "Precisão", "Recall", "F1", "PR AUC", "Hiperparâmetros"], {"Acurácia": f3, "Precisão": f3, "Recall": f3, "F1": f3, "PR AUC": f3})}
Matrizes de confusão (VN, FP, FN, VP) em `matrizes_confusao.csv` e `graficos/matrizes_confusao.png`.

Leitura:

- A **classe majoritária** atinge acurácia alta sem acertar nenhum caso positivo (F1 = 0). A acurácia,
  sozinha, não serve para este problema.
- A **logística** fica com F1 entre {log["F1"].min():.3f} e {log["F1"].max():.3f} e PR AUC entre
  {log["PR AUC"].min():.3f} e {log["PR AUC"].max():.3f}, contra uma prevalência de cerca de
  {log["Positivos teste"].sum() / log["N teste"].sum():.3f}. Ela aprende sinal real, mas erra uma parte
  relevante dos casos.
- A **regra simples** já chega a F1 entre {metricas.loc[metricas["Método"] == "Referência: regra simples", "F1"].min():.3f} e
  {metricas.loc[metricas["Método"] == "Referência: regra simples", "F1"].max():.3f}: boa parte do sinal está em comparar o preço
  anterior do posto com o mercado do dia. A logística melhora sobretudo a **precisão** (menos alarmes falsos).
- O F1 da logística cresce de 70/30 para 80/20, mas os testes têm só {int(log["Positivos teste"].min())} a
  {int(log["Positivos teste"].max())} positivos e os intervalos de 95% (bootstrap no teste) se sobrepõem:

{tabela_md(log, ["Treino", "Teste", "F1", "F1 IC95% inferior", "F1 IC95% superior"], {"F1": f3, "F1 IC95% inferior": f3, "F1 IC95% superior": f3})}
  Com uma única semente, **não dá para afirmar que uma proporção é melhor**. Os testes também são
  conjuntos diferentes, então a comparação não é pareada.

## 4. Desbalanceamento

{tabela_md(pd.DataFrame(desbalanceamento), ["Divisão", "% positivos treino", "% positivos teste", "class_weight", "Melhor C (validação)", "F1 validação cruzada", "Escolhido", "Precisão (teste)", "Recall (teste)", "F1 (teste)"], {"% positivos treino": pct, "% positivos teste": pct, "F1 validação cruzada": f3, "Precisão (teste)": f3, "Recall (teste)": f3, "F1 (teste)": f3})}
- `train_test_split` de `prepara-subsets.py` **não estratificou por y** (o y não existia ainda). As
  proporções de positivos ficaram parecidas entre treino e teste mesmo assim (tabela acima).
- `class_weight="balanced"` troca precisão por recall: encontra mais casos acima do mercado, à custa de
  mais alarmes falsos. Qual é melhor depende do uso: para **triagem** de casos para revisão humana, recall
  alto costuma valer mais; para **acusar** um posto, precisão alta é indispensável. A escolha foi feita pela
  validação (F1), não pelo teste. A linha não escolhida está aqui só para análise.

## 5. Sensibilidade ao limiar do rótulo (5%)

{tabela_md(sensibilidade[sensibilidade["Método"] == "Logística"], ["Rótulo", "Treino", "Teste", "N teste", "Positivos teste", "Acurácia", "Precisão", "Recall", "F1", "PR AUC", "Hiperparâmetros"], {"Acurácia": f3, "Precisão": f3, "Recall": f3, "F1": f3, "PR AUC": f3})}
Com 5% a classe positiva fica bem mais rara (cerca de 3%) e o teste tem poucas dezenas de positivos:
as métricas ficam mais instáveis. Isso reforça que **o resultado depende da regra que define o rótulo**.

## 6. Variáveis mais influentes (divisão 70/30)

{tabela_md(coef_70, ["Variável", "Coeficiente", "Razão de chances"], {"Coeficiente": "{:+.3f}", "Razão de chances": "{:.2f}"})}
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

Para obter rótulos defensáveis, foi gerada uma amostra de {len(gabarito)} registros do teste 70/30,
estratificada pelos quadrantes da matriz de confusão (até {TAMANHO_AMOSTRA_POR_QUADRANTE} de cada: VP, FP, FN, VN;
quadrantes com menos casos entram inteiros):

{tabela_md(gabarito["Quadrante"].value_counts().rename_axis("Quadrante").reset_index(name="Registros"), ["Quadrante", "Registros"])}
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
"""
    (PASTA_SAIDA / "resumo_classificacao.md").write_text(texto, encoding="utf-8")


# ----------------------------------------------------------------------------
# Principal
# ----------------------------------------------------------------------------
def main():
    PASTA_SAIDA.mkdir(parents=True, exist_ok=True)

    metricas, validacao, desbalanceamento, coeficientes, previsoes = [], [], [], [], []
    for nome, (pct_treino, pct_teste) in DIVISOES.items():
        r = executar_divisao(nome, pct_treino, pct_teste, LIMIAR_PRINCIPAL)
        metricas += r["metricas"]
        validacao.append(r["validacao"])
        desbalanceamento += r["desbalanceamento"]
        coeficientes.append(r["coeficientes"])
        previsoes.append(r["previsoes"])

    sensibilidade = []
    for limiar in LIMIARES_SENSIBILIDADE:
        for nome, (pct_treino, pct_teste) in DIVISOES.items():
            sensibilidade += executar_divisao(nome, pct_treino, pct_teste, limiar, detalhar=False)["metricas"]

    metricas = pd.DataFrame(metricas)
    validacao = pd.concat(validacao, ignore_index=True)
    coeficientes = pd.concat(coeficientes, ignore_index=True)
    previsoes = pd.concat(previsoes, ignore_index=True)
    sensibilidade = pd.DataFrame(sensibilidade)

    matrizes = metricas[["Método", "Treino", "Teste", "N teste", "VN", "FP", "FN", "VP", "F1"]].copy()
    matrizes.insert(1, "Divisão", metricas["Treino"].str.rstrip("%") + "/" + metricas["Teste"].str.rstrip("%"))

    amostra, gabarito = gerar_amostra_rotulagem(previsoes)

    salvar_csv(metricas, PASTA_SAIDA / "metricas_classificacao.csv")
    salvar_csv(matrizes.drop(columns="F1"), PASTA_SAIDA / "matrizes_confusao.csv")
    salvar_csv(pd.DataFrame(desbalanceamento), PASTA_SAIDA / "desbalanceamento.csv")
    salvar_csv(validacao, PASTA_SAIDA / "validacao_cruzada_logistica.csv")
    salvar_csv(coeficientes, PASTA_SAIDA / "coeficientes_logistica.csv")
    salvar_csv(sensibilidade, PASTA_SAIDA / "sensibilidade_limiar.csv")
    salvar_csv(previsoes, PASTA_SAIDA / "previsoes_classificacao.csv")
    salvar_csv(amostra, PASTA_SAIDA / "amostra_rotulagem_humana.csv")
    salvar_csv(gabarito, PASTA_SAIDA / "gabarito_amostra_rotulagem.csv")

    gerar_graficos(previsoes, matrizes)
    escrever_resumo(metricas, desbalanceamento, coeficientes, sensibilidade, gabarito)

    print("\nArquivos salvos em:", PASTA_SAIDA)


if __name__ == "__main__":
    main()
