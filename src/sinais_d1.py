"""Sinais de compra e venda D1 (docs/sinal-do-satoshi.md, seção 21).

Julgados pelo que aconteceu DEPOIS de cada sinal, contra um dia qualquer.
Uso: DATA_DIR=dados python -m src.sinais_d1
"""
import calendar
import json
import time

from src import acumulacao, backtest, historico

DIA = 86400
INICIO = calendar.timegm((2012, 1, 1, 0, 0, 0))
PRAZOS = [30, 90, 180, 365]
GAP_EPISODIO = 30
NOMES = {
    "C1": "Zona de valor",
    "C2": "Zona de valor + virada",
    "C3": "Zona de valor + capitulação",
    "V1": "Euforia (MVRV)",
    "V2": "Euforia (Mayer)",
}
TIPO = {"C1": "compra", "C2": "compra", "C3": "compra", "V1": "venda", "V2": "venda"}


def _funding_diario():
    por_hora = backtest.carregar_funding()
    dias = {}
    for t, f in por_hora.items():
        dias.setdefault(t // DIA * DIA, []).append(f)
    return {d: sum(v) / len(v) for d, v in dias.items() if len(v) >= 12}


class Base:
    def __init__(self, serie=None):
        serie = serie or acumulacao.carregar()
        self.ind = acumulacao.Indicadores(serie)
        self.fund = _funding_diario()
        p = self.ind.preco
        self.media20 = [None if i < 19 else sum(p[i - 19:i + 1]) / 20 for i in range(len(p))]

    def ativos(self, i):
        """Sinais acesos no dia i (com dados do próprio dia i, usados a partir do dia seguinte)."""
        ind = self.ind
        q_mvrv = ind._percentil(ind.mvrv, i, acumulacao.JANELA_REL)
        q_mayer = ind._percentil(ind.mayer, i, acumulacao.JANELA_REL)
        out = set()
        if q_mvrv is not None and q_mvrv <= 0.10:
            out.add("C1")
            if self.media20[i] and ind.preco[i] > self.media20[i]:
                out.add("C2")
            f = self.fund.get(ind.dias[i])
            if f is not None and f < 0:
                out.add("C3")
        if q_mvrv is not None and q_mvrv >= 0.90:
            out.add("V1")
        if q_mayer is not None and q_mayer >= 0.95:
            out.add("V2")
        return out, q_mvrv, q_mayer


def _mediana(xs):
    xs = sorted(xs)
    n = len(xs)
    return None if not n else xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def avaliar(b=None):
    b = b or Base()
    ind = b.ind
    n = len(ind.dias)
    i0 = next(i for i, d in enumerate(ind.dias) if d >= INICIO)
    dias_sinal = {s: [] for s in NOMES}
    for i in range(i0, n - 1):
        for s in b.ativos(i)[0]:
            dias_sinal[s].append(i)

    def fwd(i, k):
        e = i + 1  # entra no dia seguinte
        if e + k >= n:
            return None
        pe = ind.preco[e]
        return ind.preco[e + k] / pe - 1, min(ind.preco[e:e + k + 1]) / pe - 1

    # base: qualquer dia do mesmo período em que o sinal poderia ser medido
    base = {}
    for k in PRAZOS:
        rs = [fwd(i, k) for i in range(i0, n - 1)]
        rs = [r for r in rs if r]
        base[k] = {"mediana": round(_mediana([r[0] for r in rs]), 3), "subiu": round(sum(r[0] > 0 for r in rs) / len(rs), 3),
                   "pior_queda_mediana": round(_mediana([r[1] for r in rs]), 3), "dias": len(rs)}
    res = {}
    for s, idx in dias_sinal.items():
        episodios = []
        for i in idx:
            if not episodios or i - episodios[-1][-1] > GAP_EPISODIO:
                episodios.append([i])
            else:
                episodios[-1].append(i)
        r = {"nome": NOMES[s], "tipo": TIPO[s], "dias": len(idx), "episodios": len(episodios), "prazos": {},
             "lista_episodios": []}
        for k in PRAZOS:
            rs = [x for x in (fwd(i, k) for i in idx) if x]
            if not rs:
                continue
            r["prazos"][k] = {"dias_medidos": len(rs), "mediana": round(_mediana([x[0] for x in rs]), 3),
                              "subiu": round(sum(x[0] > 0 for x in rs) / len(rs), 3),
                              "pior_queda_mediana": round(_mediana([x[1] for x in rs]), 3),
                              "pior_queda_max": round(min(x[1] for x in rs), 3)}
        for ep in episodios:
            f = fwd(ep[0], 180)
            r["lista_episodios"].append({"inicio": historico.iso(ind.dias[ep[0]])[:10],
                                         "fim": historico.iso(ind.dias[ep[-1]])[:10], "dias": len(ep),
                                         "preco_inicio": round(ind.preco[ep[0] + 1]),
                                         "retorno_180d_do_1o_dia": round(f[0], 3) if f else None})
        p180 = r["prazos"].get(180)
        if p180:
            if TIPO[s] == "compra":
                r["passou"] = (p180["subiu"] >= 0.70 and p180["mediana"] > base[180]["mediana"]
                               and len(episodios) >= 4)
            else:
                r["passou"] = (1 - p180["subiu"] >= 0.60 and p180["mediana"] < base[180]["mediana"]
                               and len(episodios) >= 4)
        else:
            r["passou"] = False
        res[s] = r
    return {"gerado_em": historico.iso(time.time()), "base_dia_qualquer": base, "sinais": res}


def _base180(resultado):
    b = resultado["base_dia_qualquer"]
    return (b.get("180") or b.get(180))["mediana"]


def texto_sinal(a):
    """Frase curta com o histórico do sinal."""
    if a["tipo"] == "compra":
        return (f'Das {a["episodios"]} vezes desde 2012, 180 dias depois o preço estava mais alto em '
                f'{round(a["subiu_180d"] * 100)}% dos casos (mediana {a["mediana_180d"] * 100:+.0f}%; num dia qualquer, '
                f'{a["base_mediana_180d"] * 100:+.0f}%). Antes de subir, a queda típica foi de {a["pior_queda_mediana_180d"] * 100:.0f}%, '
                f'e a pior chegou a {a["pior_queda_max_180d"] * 100:.0f}%.')
    return (f'Das {a["episodios"]} vezes desde 2012, 180 dias depois o preço estava mais baixo em '
            f'{round((1 - a["subiu_180d"]) * 100)}% dos casos (mediana {a["mediana_180d"] * 100:+.0f}%).')


def ao_vivo(agora, resultado):
    """Sinais acesos hoje (só os aprovados), com o histórico de cada um para a tela."""
    serie = [x for x in acumulacao.carregar() if x[0] <= agora - DIA - 4 * 3600]
    b = Base(serie)
    i = len(serie) - 1
    ativos, q_mvrv, q_mayer = b.ativos(i)
    acesos = []
    for s in sorted(ativos):
        r = resultado["sinais"].get(s)
        if not r or not r.get("passou"):
            continue
        p = r["prazos"].get(180) or r["prazos"].get("180")
        acesos.append({"id": s, "nome": r["nome"], "tipo": r["tipo"], "episodios": r["episodios"],
                       "subiu_180d": p["subiu"], "mediana_180d": p["mediana"],
                       "pior_queda_mediana_180d": p["pior_queda_mediana"], "pior_queda_max_180d": p["pior_queda_max"],
                       "base_mediana_180d": _base180(resultado)})
    for a in acesos:
        a["texto"] = texto_sinal(a)
    return {"dia": historico.iso(b.ind.dias[i])[:10], "acesos": acesos,
            "zona_valor": "C1" in ativos, "capitulacao": "C3" in ativos,
            "fechamento": round(b.ind.preco[i], 2), "media20": round(b.media20[i], 2) if b.media20[i] else None,
            "mvrv_percentil_4a": None if q_mvrv is None else round(q_mvrv, 3),
            "mayer_percentil_4a": None if q_mayer is None else round(q_mayer, 3),
            "aprovados": [s for s, r in resultado["sinais"].items() if r.get("passou")]}


def main():
    r = avaliar()
    (historico.raiz() / "d1_resultado.json").write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n")
    print("dia qualquer:", r["base_dia_qualquer"][180])
    for s, x in r["sinais"].items():
        p = x["prazos"].get(180, {})
        print(s, x["nome"], "| episódios", x["episodios"], "| dias", x["dias"], "| 180d subiu", p.get("subiu"),
              "mediana", p.get("mediana"), "pior queda mediana", p.get("pior_queda_mediana"), "max", p.get("pior_queda_max"),
              "| PASSOU" if x["passou"] else "| não passou")
        for k in (30, 90, 365):
            q = x["prazos"].get(k)
            if q:
                print("    ", k, "d: subiu", q["subiu"], "mediana", q["mediana"])
        for e in x["lista_episodios"]:
            print("     ep", e)
    return r


if __name__ == "__main__":
    main()
