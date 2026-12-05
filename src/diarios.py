"""Lê as famílias diárias e calcula os indicadores de cada dia, sem olhar o futuro.

Cada família só é usada depois de publicada (DEFASAGEM): o valor do dia D da CoinMetrics
sai por volta de 02h UTC de D+1; o FRED publica no dia útil seguinte; o Fear & Greed do dia D
sai no começo de D.
"""
import bisect
import csv
import math

from src import historico

DIA = 86400
DEFASAGEM = {"onchain": DIA + 4 * 3600, "macro": 2 * DIA, "sentimento": 2 * 3600}


def _f(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _ler(pasta):
    linhas = {}
    for arq in historico.arquivos(pasta):
        with open(arq, newline="") as f:
            for r in csv.DictReader(f):
                linhas[int(r["ts_unix"])] = r
    return linhas


def _onchain():
    rs = _ler("onchain")
    dias = sorted(rs)
    saida = {}
    for i, d in enumerate(dias):
        r = rs[d]
        mvrv, saldo = _f(r["mvrv"]), _f(r["saldo_corretoras"])
        fluxos = []
        for k in range(max(0, i - 6), i + 1):
            e, s = _f(rs[dias[k]]["fluxo_entrada"]), _f(rs[dias[k]]["fluxo_saida"])
            if e is not None and s is not None:
                fluxos.append(e - s)
        fluxo7 = sum(fluxos) / len(fluxos) * 7 if len(fluxos) >= 5 else None
        saida[d] = {"mvrv": mvrv,
                    "fluxo_7d_pct": fluxo7 / saldo if fluxo7 is not None and saldo else None}
    return saida


def _macro():
    rs = _ler("macro")
    dias = sorted(rs)
    ultimo = {}
    serie = {}
    for d in dias:  # repete o último valor nos dias sem pregão
        for c in ("dolar", "juros_10a", "nasdaq", "vix"):
            v = _f(rs[d][c])
            if v is not None:
                ultimo[c] = (d, v)
        serie[d] = dict(ultimo)
    saida = {}
    for d in dias:
        atual = serie[d]
        idx = bisect.bisect_right(dias, d - 28 * DIA) - 1
        antes = serie[dias[idx]] if idx >= 0 else {}

        def val(dic, c):
            x = dic.get(c)
            return x[1] if x and d - x[0] <= 7 * DIA else None  # valor velho demais não conta
        def var(c, rel=True):
            a, b = val(atual, c), (antes.get(c) or (None, None))[1]
            if a is None or b is None:
                return None
            return a / b - 1 if rel else a - b
        saida[d] = {"dolar_28d": var("dolar"), "juros_28d": var("juros_10a", False),
                    "nasdaq_28d": var("nasdaq"), "vix": val(atual, "vix")}
    return saida


def _sentimento():
    return {d: {"fear_greed": _f(r["fear_greed"])} for d, r in _ler("sentimento").items()}


class Diarios:
    """Consulta: indicadores de cada família disponíveis no instante t."""

    def __init__(self):
        self.familias = {"onchain": _onchain(), "macro": _macro(), "sentimento": _sentimento()}
        self.dias = {k: sorted(v) for k, v in self.familias.items()}

    def em(self, familia, t, idade_max=5 * DIA):
        dias = self.dias[familia]
        i = bisect.bisect_right(dias, t - DEFASAGEM[familia]) - 1
        if i < 0 or t - DEFASAGEM[familia] - dias[i] > idade_max:
            return None
        return self.familias[familia][dias[i]]
