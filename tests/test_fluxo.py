"""Testes sem internet das liquidações e do volume agressor (src/coletores/fluxo.py, seção 25)."""
import os
import tempfile
import unittest
from unittest import mock

from src import historico
from src.coletores import fluxo
from src.rede import ErroFonte

T0 = 1798632000  # múltiplo de 900
AGORA = T0 + 24 * 3600 + 120


def liq(ms, lado="long", sz="100"):
    return {"ts": str(ms), "posSide": lado, "side": "sell" if lado == "long" else "buy", "sz": sz}


def api(registros, por_pagina=100, falha_na=None):
    """Imita a OKX: do mais novo ao mais antigo, só anteriores a `after`."""
    chamadas = []

    def pedir(url, params=None, **_):
        chamadas.append(params)
        if falha_na == len(chamadas):
            raise ErroFonte("HTTP 500")
        r = sorted((x for x in registros if int(x["ts"]) < params["after"]), key=lambda x: -int(x["ts"]))[:por_pagina]
        return {"code": "0", "data": [{"instId": fluxo.INST, "details": r}] if r else []}
    return pedir


class TestFluxo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["DATA_DIR"] = self.tmp.name
        p = mock.patch.object(fluxo.time, "sleep")
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def gravadas(self):
        return {int(r["ts_unix"]): r for r in historico.ler_desde("liquidacoes", 0)}

    def test_soma_por_janela_e_grava_zero(self):
        fim = fluxo._fim(AGORA)
        regs = [liq((fim - 100) * 1000), liq((fim - 50) * 1000, "short", "50")]
        with mock.patch.object(fluxo, "pedir_json", api(regs)):
            fluxo.atualizar_liquidacoes(AGORA)
        g = self.gravadas()
        self.assertEqual(len(g), fluxo.ALCANCE // 900)
        self.assertEqual((float(g[fim - 900]["comprados_btc"]), float(g[fim - 900]["vendidos_btc"])), (1.0, 0.5))
        self.assertEqual(g[fim - 1800]["n"], "0")

    def test_mesmo_milissegundo_entre_paginas(self):
        ms = (T0 + 100) * 1000
        regs = [liq(ms + 5), liq(ms), liq(ms), liq(ms - 5)]
        with mock.patch.object(fluxo, "pedir_json", api(regs, por_pagina=3)):
            r, desde = fluxo.ler_liquidacoes(T0, T0 + 900)
        self.assertEqual((len(r), desde), (4, T0))

    def test_falha_no_meio_nao_vira_zero_e_recupera(self):
        fim = fluxo._fim(AGORA)
        regs = [liq((fim - 60 * i) * 1000) for i in range(1, 200)]
        with mock.patch.object(fluxo, "pedir_json", api(regs, por_pagina=40, falha_na=2)):
            self.assertIn("okx_liquidacoes", fluxo.coletar(AGORA))
        g = self.gravadas()
        self.assertEqual(sorted(g), [fim - 1800, fim - 900])  # 40 min lidos = 2 janelas completas
        with mock.patch.object(fluxo, "pedir_json", api(regs, por_pagina=40)):
            fluxo.atualizar_liquidacoes(AGORA)
        g = self.gravadas()
        self.assertEqual(len(g), fluxo.ALCANCE // 900)
        self.assertEqual(sum(int(r["n"]) for r in g.values()), 199)

    def test_lado_desconhecido_e_erro(self):
        with self.assertRaises(KeyError):
            fluxo.somar([liq(T0 * 1000, "net")], T0, T0 + 900)

    def test_resumo_so_com_24h_completas(self):
        fim = fluxo._fim(AGORA)
        linhas = fluxo.somar([liq((fim - 10) * 1000, "long", "123450")], fim - 86400, fim)
        historico.gravar("liquidacoes", linhas[1:], fluxo.CAMPOS_LIQ, ("ts_unix", "fonte"))
        s = fluxo.resumo(AGORA)
        self.assertIsNone(s["comprados_btc_24h"])
        self.assertIn("incompletos", s["linha"])
        historico.gravar("liquidacoes", linhas[:1], fluxo.CAMPOS_LIQ, ("ts_unix", "fonte"))
        s = fluxo.resumo(AGORA)
        self.assertIn("1.234,5 BTC de comprados, 0,0 BTC de vendidos", s["linha"])
        self.assertIn("incompletos", fluxo.resumo(AGORA + 7200)["linha"])  # dado velho não vale como novo

    def test_agressor_so_periodo_fechado(self):
        h = T0 // 3600 * 3600
        pag = {"code": "0", "data": [[str(t * 1000), "10", "20"] for t in (h + 7200, h + 3600, h)]
               + [[str((h - 3600) * 1000), "0", "0"]]}  # zero nos dois lados = sem dado
        with mock.patch.object(fluxo, "pedir_json", return_value=pag):
            fluxo.atualizar_agressor("1H", h + 7200 + 600)
        r = historico.ler_desde("fluxo_1h", 0)
        self.assertEqual([int(x["ts_unix"]) for x in r], [h, h + 3600])
        self.assertEqual((r[0]["compra_btc"], r[0]["venda_btc"]), ("20.0", "10.0"))
        with mock.patch.object(fluxo, "pedir_json", side_effect=AssertionError("não devia pedir")):
            fluxo.atualizar_agressor("1H", h + 7200 + 900)


if __name__ == "__main__":
    unittest.main()
