"""Testes sem internet: leitura das respostas das APIs e gravação do histórico.

Rodar: python -m unittest discover -s tests
"""
import os
import tempfile
import unittest
from unittest import mock


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["DATA_DIR"] = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()


class TestParsers(Base):
    def test_coinbase(self):
        from src.coletores.preco import parse_coinbase
        # [time, low, high, open, close, volume]
        l = parse_coinbase([[1700000900, 99, 110, 100, 105, 12.5]])[0]
        self.assertEqual((l["open"], l["high"], l["low"], l["close"]), (100, 110, 99, 105))

    def test_kraken(self):
        from src.coletores.preco import parse_kraken
        d = {"error": [], "result": {"XXBTZUSD": [[1700000900, "100", "110", "99", "105", "103", "7.1", 50]],
                                     "last": 1700000900}}
        l = parse_kraken(d)[0]
        self.assertEqual((l["close"], l["volume"], l["fonte"]), (105, 7.1, "kraken"))

    def test_vela_invalida(self):
        from src.coletores.preco import parse_coinbase
        with self.assertRaises(ValueError):
            parse_coinbase([[1700000900, 120, 110, 100, 105, 1]])  # low > high

    def test_funding_normalizado(self):
        from src.coletores import derivativos
        meta = {"universe": [{"name": "ETH"}, {"name": "BTC"}]}
        ctx = [{}, {"funding": "0.0000125", "openInterest": "1000", "markPx": "60000"}]
        with mock.patch.object(derivativos, "pedir_json", return_value=[meta, ctx]):
            l = derivativos.hyperliquid(1700000000)
        self.assertAlmostEqual(l["funding_8h"], 0.0001)
        self.assertEqual(l["oi_usd"], 60_000_000)

    def test_intervalo_funding(self):
        from src.coletores.derivativos import _com_intervalo
        h = 3_600_000
        linhas = _com_intervalo("x", [(0, "0.0001"), (8 * h, "0.0001"), (12 * h, "0.00005")])
        self.assertEqual([l["intervalo_h"] for l in linhas], [8, 8, 4])
        self.assertAlmostEqual(linhas[2]["funding_8h"], 0.0001)


class TestHistorico(Base):
    def test_sem_duplicar(self):
        from src import historico
        from src.coletores.preco import CAMPOS, parse_coinbase
        a = parse_coinbase([[1700000000, 99, 110, 100, 105, 1], [1700000900, 99, 110, 100, 106, 1]])
        self.assertEqual(historico.gravar("p", a, CAMPOS, ("ts_unix",)), 2)
        b = parse_coinbase([[1700000900, 99, 110, 100, 107, 1], [1700001800, 99, 110, 100, 108, 1]])
        self.assertEqual(historico.gravar("p", b, CAMPOS, ("ts_unix",)), 1)
        self.assertEqual(historico.ultimo_ts("p"), 1700001800)
        linhas = historico.ler_desde("p", 0)
        self.assertEqual([float(l["close"]) for l in linhas], [105, 107, 108])

    def test_atualizar_com_reserva(self):
        """Coinbase cai no meio; o que já veio é mantido e a Kraken completa o resto."""
        from src import historico
        from src.coletores import preco
        from src.rede import ErroFonte
        agora = 1700000000 // 900 * 900 + 10
        v = lambda t, f: {"ts": historico.iso(t), "ts_unix": t, "open": 1, "high": 1, "low": 1,
                          "close": 1, "volume": 1, "fonte": f}
        base = agora // 900 * 900 - 10 * 900
        parcial = [v(base + i * 900, "coinbase") for i in range(4)]

        def cb(*_):
            raise ErroFonte("caiu", parcial=list(parcial))
        resto = [v(base + i * 900, "kraken") for i in range(4, 12)]  # inclui vela ainda aberta
        with mock.patch.object(preco, "coinbase", cb), mock.patch.object(preco, "kraken", return_value=resto):
            st = preco.atualizar("15m", agora, desde=base)
        self.assertEqual(st["fonte"], "kraken")
        linhas = historico.ler_desde("preco_15m", 0)
        self.assertEqual(len(linhas), 10)  # velas abertas descartadas
        self.assertTrue((historico.raiz() / "falhas.csv").exists())


class TestSinal(Base):
    def test_signal_em_teste(self):
        from src import historico, sinal
        from src.coletores.preco import CAMPOS
        agora = 1700100000
        t0 = agora // 900 * 900 - 100 * 900
        linhas = [{"ts": historico.iso(t0 + i * 900), "ts_unix": t0 + i * 900, "open": 100, "high": 120,
                   "low": 90, "close": 100 + i, "volume": 1, "fonte": "coinbase"} for i in range(100)]
        historico.gravar("preco_15m", linhas, CAMPOS, ("ts_unix",))
        d = sinal.montar(agora, {"15m": {"novas": 1, "fonte": "coinbase", "erros": []}}, [], {"okx": "x"}, 1.0)
        self.assertEqual(d["preco_usd"], 199)
        self.assertEqual(d["variacao_24h_pct"], round((199 / 103 - 1) * 100, 2))
        self.assertEqual(d["sinais"]["curto"]["acao"], "SEGURA")
        self.assertEqual(d["fontes_fora_do_ar"], ["okx"])


if __name__ == "__main__":
    unittest.main()


class TestAlertas(Base):
    def _velas(self, agora, inicio, fim):
        from src import historico
        from src.coletores.preco import CAMPOS
        base = agora - agora % 900 - 900
        linhas = []
        for i, preco in enumerate([inicio] * 8 + [fim]):
            ts = base - (8 - i) * 900
            linhas.append({"ts": historico.iso(ts), "ts_unix": ts, "open": preco, "high": preco,
                           "low": preco, "close": preco, "volume": 1, "fonte": "coinbase"})
        historico.gravar("preco_15m", linhas, CAMPOS, ("ts_unix",))

    def test_queda_1h_e_24h(self):
        from src import alertas
        agora = 1800000000
        self._velas(agora, 50000, 47000)  # -6% em 1h
        dados = {"preco_usd": 47000, "atraso_dados_min": 15, "variacao_24h_pct": -10.6,
                 "derivativos": {"funding_8h_medio": 0.0001}}
        c = {x[0]: x for x in alertas.candidatos(dados, agora)}
        self.assertEqual(c["queda_1h"][1], 2)
        self.assertEqual(c["queda_24h"][1], 2)
        self.assertNotIn("funding_alto", c)

    def test_nao_repete_e_aprofunda(self):
        from src import alertas
        a = [("queda_24h", 1, "t", "x", 4)]
        env, est = alertas.filtrar(a, {}, 1000)
        self.assertEqual(len(env), 1)
        env, est = alertas.filtrar(a, est, 2000)
        self.assertEqual(env, [])
        env, est = alertas.filtrar([("queda_24h", 2, "t", "x", 5)], est, 3000)
        self.assertEqual(len(env), 1)
        env, est = alertas.filtrar(a, est, 3000 + alertas.REPETIR_APOS_S)
        self.assertEqual(len(env), 1)
        env, est = alertas.filtrar([], est, 9999999)
        self.assertEqual(est, {})

    def test_dado_velho_nao_alerta(self):
        from src import alertas
        dados = {"preco_usd": 47000, "atraso_dados_min": 300, "variacao_24h_pct": -12,
                 "derivativos": {"funding_8h_medio": 0.001}}
        self.assertEqual(alertas.candidatos(dados, 1800000000), [])


class TestModelo(unittest.TestCase):
    def test_freio_e_consenso(self):
        from src import modelo
        n = lambda t, d, **k: {"tecnico": t, "derivativos": d, **k}
        self.assertEqual(modelo.decidir("medio", n(60, 50), 0.0001)[0], "COMPRA")
        self.assertEqual(modelo.decidir("medio", n(60, 50), 0.0006)[0], "SEGURA")  # freio de funding
        self.assertEqual(modelo.decidir("medio", n(80, -60), 0.0004, "A1")[0], "SEGURA")  # discordam
        self.assertEqual(modelo.decidir("medio", n(-60, -10), 0.0002)[0], "VENDE")
        self.assertEqual(modelo.decidir("medio", n(5, 5), 0.0001)[0], "SEGURA")
        # freio macro (só A2) e família faltando limita o nível
        self.assertEqual(modelo.decidir("medio", n(80, 60, macro=-70, onchain=50, sentimento=50), None, "A2")[0], "SEGURA")
        acao, _, _, faltando = modelo.decidir("longo", n(60, 0, sentimento=40), None, "A2")
        self.assertEqual(set(faltando), {"macro", "onchain"})
        self.assertEqual(modelo.nivel_maximo("longo", faltando, "A2"), 3)

    def test_familias_novas(self):
        from src import modelo
        self.assertGreater(modelo.nota_onchain({"mvrv": 0.9, "fluxo_7d_pct": -0.01}), 80)
        self.assertLess(modelo.nota_onchain({"mvrv": 3.5, "fluxo_7d_pct": 0.01}), -80)
        self.assertLess(modelo.nota_macro({"dolar_28d": 0.03, "juros_28d": 0.4, "nasdaq_28d": -0.08, "vix": 40}), -90)
        self.assertEqual(modelo.nota_sentimento({"fear_greed": 10}), 100)

    def test_nivel(self):
        from src import modelo
        self.assertEqual([modelo.nivel_de(x) for x in (0.85, 0.75, 0.65, 0.55, 0.45)], [5, 4, 3, 2, 1])

    def test_min_a_frente(self):
        from src import backtest
        self.assertEqual(backtest._min_a_frente([5, 3, 4, 1, 6, 7], 2), [3, 1, 1, 6, None, None])

    def test_nota_tecnica_tendencia(self):
        from src import modelo
        alta = modelo.Serie([100 * 1.0005 ** i for i in range(24 * 220)])
        baixa = modelo.Serie([100 * 0.9995 ** i for i in range(24 * 220)])
        for h in modelo.HORIZONTES:
            self.assertGreater(modelo.nota_tecnica(alta, 24 * 220 - 1, h), 20)
            self.assertLess(modelo.nota_tecnica(baixa, 24 * 220 - 1, h), -20)


class TestLogistica(unittest.TestCase):
    def test_aprende_e_salva(self):
        import random
        from src.probabilidade import Logistica
        random.seed(1)
        xs = [{"a": random.gauss(0, 1)} for _ in range(2000)]
        ys = [1 if random.random() < 1 / (1 + 2.718 ** (-2 * x["a"])) else 0 for x in xs]
        m = Logistica(["a"]).treinar(xs, ys)
        self.assertGreater(m.prob({"a": 2}), 0.9)
        self.assertLess(m.prob({"a": -2}), 0.1)
        m2 = Logistica.de_json(m.para_json())
        self.assertAlmostEqual(m.prob({"a": 0.3}), m2.prob({"a": 0.3}))


class TestCarteira(unittest.TestCase):
    def test_compra_e_venda(self):
        from src import carteira
        cfg = {"alvo_realizacao_pct": 15, "alerta_queda_pct": 10, "operacoes": []}
        e = carteira.estado(cfg, 44000)
        self.assertEqual((e["btc_pct"], e["usdt_pct"]), (0.0, 100.0))
        cfg["operacoes"].append({"tipo": "compra", "fracao": 1.0, "preco": 40000})
        e = carteira.estado(cfg, 46000)
        self.assertEqual(e["btc_pct"], 100.0)
        self.assertAlmostEqual(e["posicao_resultado_pct"], 15.0)
        self.assertEqual(e["preco_alvo"], 46000.0)
        self.assertEqual(carteira.alertas(e)[0][0], "carteira_alvo")
        self.assertEqual(carteira.alertas(carteira.estado(cfg, 35000))[0][0], "carteira_queda")
        cfg["operacoes"].append({"tipo": "venda", "fracao": 0.5, "preco": 46000})
        e = carteira.estado(cfg, 46000)
        self.assertEqual(e["usdt_pct"], 50.0)
        self.assertAlmostEqual(e["carteira_resultado_pct"], 15.0)
        self.assertEqual(e["preco_medio"], 40000.0)


class TestPainel(Base):
    def test_status_e_alertas(self):
        from src import painel
        base = {"preco_usd": 47000, "sinais_d1": {"acesos": [{"id": "C1"}, {"id": "C3"}], "zona_valor": True,
                                                   "capitulacao": True, "media20": 55000}}
        p = painel.montar(base)
        self.assertEqual(p["tipo"], "zona")
        self.assertAlmostEqual(p["falta_virada_pct"], 17.0)
        self.assertIn("Capitulação", p["frase"])
        p2 = painel.montar({**base, "sinais_d1": {**base["sinais_d1"], "acesos": [{"id": "C1"}, {"id": "C2"}]}})
        self.assertEqual(p2["status"], "SINAL DE COMPRA ACESO")
        p["movimento_7d"] = {"minima": 41000, "minima_em": "2026-12-05T13:00:00Z", "maxima": 50000,
                             "maxima_em": "2026-12-01T00:00:00Z", "desde_minima_pct": 14.6, "desde_maxima_pct": -6.0}
        a = painel.alertas(p, 1000, "t1")
        self.assertEqual([x[0][:5] for x in a], ["Teste", "BTC s"])
        self.assertEqual(painel.alertas(p, 2000, "t1"), [])  # não repete
        a = painel.alertas(p2, 3000, "t1")
        self.assertTrue(a[0][0].startswith("Mudou: SINAL DE COMPRA"))

    def test_movimento_com_serie(self):
        from src import historico, painel
        t0 = 1_800_000_000
        velas = [{"ts": historico.iso(t0 + i * 3600), "ts_unix": t0 + i * 3600, "open": 100, "high": 101 + i,
                  "low": 99 - i, "close": 100 + i, "volume": 1, "fonte": "x"} for i in range(5)]
        historico.gravar("preco_1h", velas, list(velas[0]), ["ts_unix"], por="ano")
        m = painel.movimento(104, t0 + 4 * 3600 + 60)
        self.assertEqual(m["serie_1h"]["fechamentos"], [100, 101, 102, 103, 104])
        self.assertEqual(m["serie_1h"]["inicio"], velas[0]["ts"])
        self.assertEqual(m["minima"], 95)


class TestDegraus(unittest.TestCase):
    def test_degraus_recompra(self):
        from src import carteira
        cfg = {"alvo_realizacao_pct": 15, "degraus_recompra_pct": [5, 10, 15],
               "operacoes": [{"tipo": "compra", "fracao": 0.5, "preco": 47500}]}
        e = carteira.estado(cfg, 47500 * 0.88)  # -12%
        a = {x[0]: x for x in carteira.alertas(e)}
        self.assertEqual(a["carteira_recompra"][1], 10)
        self.assertEqual(carteira.alertas(carteira.estado(cfg, 48000)), [])
        cfg["operacoes"].append({"tipo": "compra", "fracao": 1.0, "preco": 40000})
        self.assertNotIn("carteira_recompra", {x[0] for x in carteira.alertas(carteira.estado(cfg, 30000))})  # sem USDT


class TestCalendario(Base):
    def _cal(self):
        import json
        from pathlib import Path
        arq = Path(self.tmp.name) / "cal.json"
        arq.write_text(json.dumps({"valido_ate": "2027-12-10", "eventos": [
            {"id": "cpi-2027-01-13", "tipo": "cpi", "nome": "CPI (inflação dos EUA)", "utc": "2027-01-13T13:30Z"}]}))
        return arq

    def test_config_real_valida(self):
        from src import calendario
        evs, valido = calendario.carregar()
        self.assertGreater(len(evs), 20)
        self.assertEqual(len({e["id"] for e in evs}), len(evs))
        cpi = next(e for e in evs if e["id"] == "cpi-2027-01-13")
        self.assertEqual(cpi["utc"], "2027-01-13T13:30Z")  # 08:30 ET no inverno = 10:30 em Brasília

    def test_linha_e_widget(self):
        from src import calendario
        ev = calendario._ts("2027-01-13T13:30Z")
        m = calendario.montar(ev - 26 * 3600, self._cal())  # véspera, 08:30 BRT do dia 12
        self.assertFalse(m["no_sinal"])
        self.assertIn("amanhã às 10:30", m["linha"])
        m = calendario.montar(ev - 3 * 86400, self._cal())
        self.assertIsNone(m["linha_widget"])  # widget só nas últimas 24h
        self.assertIn("qua 13/01 às 10:30", m["linha"])
        m = calendario.montar(ev + 30 * 60, self._cal())
        self.assertIn("saiu há 30 min", m["linha"])
        self.assertIsNone(calendario.montar(ev + 3 * 3600, self._cal())["evento"])

    def test_push_uma_vez(self):
        from src import calendario
        ev = calendario._ts("2027-01-13T13:30Z")
        m = calendario.montar(ev - 60 * 60, self._cal())
        a = calendario.alertas(m, ev - 60 * 60)
        self.assertEqual(len(a), 1)
        self.assertIn("10:30", a[0][1])
        self.assertEqual(calendario.alertas(m, ev - 45 * 60), [])  # não repete
        cedo = calendario.montar(ev - 3 * 3600, self._cal())
        self.assertEqual(calendario.alertas(cedo, ev - 3 * 3600), [])

    def test_vencido(self):
        from src import calendario
        m = calendario.montar(calendario._ts("2028-01-01T00:00Z"), self._cal())
        self.assertFalse(m["calendario_ok"])
        self.assertIn("desatualizado", m["linha"])


class TestGdelt(Base):
    def test_parse(self):
        from src import teste_gdelt
        j = {"timeline": [{"series": "Article Count", "data": [
            {"date": "20240101T000000Z", "value": 269, "norm": 89190}]}]}
        self.assertEqual(teste_gdelt.parse_timeline(j), {1704067200: (269, 89190)})

    def test_anomalia_usa_so_o_passado(self):
        from src import teste_gdelt
        dados = {86400 * k: (100, 10000) for k in range(40)}
        dados[86400 * 35] = (300, 10000)  # pico no dia 35
        z = teste_gdelt.anomalia(dados)
        self.assertAlmostEqual(z[86400 * 35], 0.0)          # o próprio dia ainda não é conhecido
        self.assertAlmostEqual(z[86400 * 36], __import__("math").log(3))

    def test_regressao(self):
        from src import teste_gdelt
        x = [i / 10 for i in range(100)]
        y = [0.5 * v + (0.1 if i % 2 else -0.1) for i, v in enumerate(x)]
        a, b = teste_gdelt.ols(x, y)
        self.assertAlmostEqual(b, 0.5, places=2)
        self.assertGreater(b / teste_gdelt.newey_west_b(x, y, a, b), 10)
        self.assertLess(teste_gdelt.p_unilateral(3), 0.01)

    def test_janelas(self):
        from src import teste_gdelt
        j = list(teste_gdelt._janelas(teste_gdelt.calendar.timegm((2017, 8, 15, 0, 0, 0)), 3))
        self.assertEqual(len(j), 3)

    def test_divide_em_trimestres(self):
        from src import teste_gdelt
        cal = teste_gdelt.calendar
        ini, fim = cal.timegm((2018, 1, 1, 0, 0, 0)), cal.timegm((2019, 1, 1, 0, 0, 0))
        anual = {ini: (1, 10)}  # resolução grossa: 1 ponto no ano
        def falso(i, f):
            return anual if f - i > 100 * 86400 else {t: (1, 10) for t in range(i, f, 86400)}
        with mock.patch.object(teste_gdelt, "_pedir", side_effect=falso), \
             mock.patch.object(teste_gdelt, "PAUSA_S", 0), \
             mock.patch.object(teste_gdelt, "INICIO_GDELT", (2018, 1, 1)):
            dados = teste_gdelt.baixar(fim)
        self.assertEqual(len(dados), 365)
