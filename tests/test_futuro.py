"""Teste de olhar o futuro (docs/sinal-do-satoshi.md, seção 24).

Os indicadores de cada modelo, calculados no histórico inteiro, têm de dar exatamente
o mesmo valor que calculados sem os últimos 100 dias. Se um indicador usar algum dado
que só existe depois do momento do sinal, o valor muda e o teste quebra.
Sem internet: séries de mentira, geradas com semente fixa.
"""
import math
import os
import random
import tempfile
import unittest

CORTE_DIAS = 100


def _passeio(n, semente, inicio=10_000.0, vol=0.01):
    rnd = random.Random(semente)
    p, xs = inicio, []
    for _ in range(n):
        p *= math.exp(rnd.gauss(0, vol))
        xs.append(p)
    return xs


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["DATA_DIR"] = self.tmp.name  # pasta vazia: sem funding nem dados diários

    def tearDown(self):
        self.tmp.cleanup()


class TestOlharOFuturo(Base):
    def setUp(self):
        super().setUp()
        self.fech = _passeio(24 * 400, semente=7, vol=0.004)  # 400 dias de velas de 1h
        self.curto = self.fech[:-24 * CORTE_DIAS]
        # depois do aquecimento de 200 dias, até a última vela antes do corte
        self.pontos = list(range(24 * 210, len(self.curto), 97)) + [len(self.curto) - 1]

    def test_a1_nota_tecnica_e_decisao(self):
        from src import modelo
        cheia, curta = modelo.Serie(self.fech), modelo.Serie(self.curto)
        for h in modelo.HORIZONTES:
            for i in self.pontos:
                a, b = modelo.nota_tecnica(cheia, i, h), modelo.nota_tecnica(curta, i, h)
                self.assertEqual(a, b, f"A1 {h} olhou o futuro no índice {i}")
                notas = {"tecnico": a, "derivativos": modelo.nota_derivativos(0.0002)}
                self.assertEqual(modelo.decidir(h, notas, 0.0002)[:2],
                                 modelo.decidir(h, {**notas, "tecnico": b}, 0.0002)[:2])

    def test_b1_indicadores(self):
        from src import modelo, probabilidade
        cheia, curta = modelo.Serie(self.fech), modelo.Serie(self.curto)
        for i in self.pontos:
            a = probabilidade.indicadores(cheia, i, 0, 0.0001, None)
            b = probabilidade.indicadores(curta, i, 0, 0.0001, None)
            self.assertEqual(a, b, f"B1 olhou o futuro no índice {i}")

    def test_c2_indicadores(self):
        from src import previsao

        def dados(fech):
            d = object.__new__(previsao.Dados)  # sem ler arquivos
            d.ts = [1_600_000_000 + 3600 * k for k in range(len(fech))]
            d.fech = fech
            d.r2 = [0.0] + [math.log(fech[k] / fech[k - 1]) ** 2 for k in range(1, len(fech))]
            d.acum = [0.0]
            for x in d.r2:
                d.acum.append(d.acum[-1] + x)
            d.fund = {}
            return d

        cheia, curta = dados(self.fech), dados(self.curto)
        corte = curta.ts[-1] + 3600
        # a sazonalidade é medida antes de `ate`: com o mesmo `ate`, tem de ser igual
        saz = previsao.sazonal(cheia, corte)
        self.assertEqual(saz, previsao.sazonal(curta, corte))
        for h in previsao.HORIZONTES:
            for i in self.pontos:
                for var in ("C1", "C2"):
                    self.assertEqual(previsao.indicadores(cheia, i, h, saz, var),
                                     previsao.indicadores(curta, i, h, saz, var),
                                     f"C2 {h}/{var} olhou o futuro no índice {i}")

    def test_d1_sinais_acesos(self):
        from src import robustez, sinais_d1
        dias = 1_300_000_000
        preco = _passeio(2200, semente=11, inicio=300.0, vol=0.035)
        mvrv = [max(0.3, 1.5 * p / sum(preco[max(0, k - 365):k + 1]) * (min(k, 365) + 1)) for k, p in enumerate(preco)]
        serie = [(dias + 86400 * k, p, m) for k, (p, m) in enumerate(zip(preco, mvrv))]
        curta = serie[:-CORTE_DIAS]
        for classe in (sinais_d1.Base, robustez.BaseParam):
            cheia_b, curta_b = classe(serie), classe(curta)
            for i in list(range(400, len(curta), 7)) + [len(curta) - 1]:
                self.assertEqual(cheia_b.ativos(i), curta_b.ativos(i), f"D1 olhou o futuro no dia {i}")

    def test_o_teste_pega_quem_olha_o_futuro(self):
        """Controle: um indicador que espia o dia seguinte tem de ser pego pelo mesmo método."""
        def espiao(fech, i):
            return fech[i + 1] / fech[i] if i + 1 < len(fech) else None
        ultimo = len(self.curto) - 1
        self.assertNotEqual(espiao(self.fech, ultimo), espiao(self.curto, ultimo))


if __name__ == "__main__":
    unittest.main()
