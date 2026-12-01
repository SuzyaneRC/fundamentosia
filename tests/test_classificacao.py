"""Testes da regressão logística. Na raiz do projeto: `python -m unittest discover -s tests`.

Usam dados pequenos criados na hora; não dependem dos arquivos de `experimentos/`.
"""
import unittest

import numpy as np
import pandas as pd

from classificacao_logistica import (
    COLUNA_ROTULO_ORIGEM,
    FEATURES,
    PreparadorPrecos,
    criar_rotulo,
    montar_modelo,
    regra_simples,
)


def base_sintetica(n=200, semente=0):
    rng = np.random.default_rng(semente)
    produto = rng.choice(["GASOLINA", "ETANOL"], n)
    nivel = np.where(produto == "GASOLINA", 6.5, 4.5)
    mercado = nivel + rng.normal(0, 0.05, n)
    anterior = mercado * (1 + rng.normal(0, 0.03, n))
    df = pd.DataFrame(
        {
            "preco_anterior": anterior,
            "media_historica_posto": anterior,
            "mediana_historica_posto": anterior,
            "mediana_municipal": mercado,
            "Produto": produto,
            "Bairro": rng.choice(["CENTRO", "ATALAIA"], n),
            "Bandeira": rng.choice(["BRANCA", "VIBRA"], n),
        }
    )
    preco_dia = anterior * (1 + rng.normal(0, 0.01, n))
    df["Valor de Venda"] = preco_dia
    df[COLUNA_ROTULO_ORIGEM] = (preco_dia / mercado - 1) * 100
    return df


class ClassificacaoTests(unittest.TestCase):
    def test_rotulo_usa_limiar_estrito_e_deixa_sem_mediana_sem_rotulo(self):
        df = pd.DataFrame({COLUNA_ROTULO_ORIGEM: [2.9, 3.0, 3.1, -5.0, np.nan]})
        rotulo = criar_rotulo(df, 3.0)
        self.assertEqual(rotulo.iloc[:4].tolist(), [0.0, 0.0, 1.0, 0.0])
        self.assertTrue(np.isnan(rotulo.iloc[4]))

    def test_preco_do_dia_e_origem_do_rotulo_fora_de_x(self):
        self.assertNotIn("Valor de Venda", FEATURES)
        self.assertNotIn(COLUNA_ROTULO_ORIGEM, FEATURES)

    def test_imputacao_usa_mediana_do_produto_no_treino(self):
        treino = pd.DataFrame(
            {
                "preco_anterior": [6.0, 6.2, 4.0, 4.2],
                "media_historica_posto": [6.0, 6.2, 4.0, 4.2],
                "mediana_historica_posto": [6.0, 6.2, 4.0, 4.2],
                "mediana_municipal": [6.1, 6.1, 4.1, 4.1],
                "Produto": ["GASOLINA", "GASOLINA", "ETANOL", "ETANOL"],
            }
        )
        novo = treino.iloc[[0, 2]].copy()
        novo["preco_anterior"] = np.nan
        saida = PreparadorPrecos().fit(treino).transform(novo)
        self.assertEqual(saida["preco_anterior"].tolist(), [6.1, 4.1])
        self.assertEqual(saida["sem_historico"].tolist(), [1, 1])

    def test_regra_simples_segue_o_limiar(self):
        x = pd.DataFrame({"preco_anterior": [1.04, 1.04, np.nan], "mediana_municipal": [1.0, 1.0, 1.0]})
        self.assertEqual(regra_simples(x, 3.0).tolist(), [1, 1, 0])
        self.assertEqual(regra_simples(x, 5.0).tolist(), [0, 0, 0])

    def test_previsao_nao_muda_quando_o_preco_do_dia_muda(self):
        df = base_sintetica()
        y = criar_rotulo(df, 3.0).astype(int)
        modelo = montar_modelo().fit(df[FEATURES], y)
        alterado = df.copy()
        alterado["Valor de Venda"] = 99.0
        alterado[COLUNA_ROTULO_ORIGEM] = 1000.0
        np.testing.assert_array_equal(
            modelo.predict_proba(df[FEATURES]), modelo.predict_proba(alterado[FEATURES])
        )


if __name__ == "__main__":
    unittest.main()
