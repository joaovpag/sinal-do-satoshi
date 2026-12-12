"""Teste de robustez ("quebrador") dos sinais D1 (docs/sinal-do-satoshi.md, seção 24).

Roda uma vez. Não muda nenhum sinal: só mede se o resultado da seção 21 aguenta
(R1) contar episódios em vez de dias, (R2) tirar o melhor episódio e (R3) mexer 20% nos limites.

Uso: DATA_DIR=dados python -m src.robustez   (grava dados/robustez_d1.json)
"""
import json
import time

from src import acumulacao, historico, sinais_d1
from src.sinais_d1 import NOMES, TIPO, _mediana

PRAZO = 180
LIMITES = {"compra": 0.10, "v1": 0.90, "v2": 0.95, "media": 20}  # os da seção 21

# R3: cada limite 20% para cima e para baixo (na cauda), um de cada vez
VARIACOES = {
    "zona_8pct": {"compra": 0.08}, "zona_12pct": {"compra": 0.12},
    "media_16d": {"media": 16}, "media_24d": {"media": 24},
    "mvrv_alto_8pct": {"v1": 0.92}, "mvrv_alto_12pct": {"v1": 0.88},
    "mayer_alto_4pct": {"v2": 0.96}, "mayer_alto_6pct": {"v2": 0.94},
}
AFETA = {"compra": {"C1", "C2", "C3"}, "media": {"C2"}, "v1": {"V1"}, "v2": {"V2"}}


class BaseParam(sinais_d1.Base):
    """A mesma regra do D1, com os limites trocáveis. Com LIMITES, é idêntica à seção 21."""

    def __init__(self, serie=None, **lim):
        super().__init__(serie)
        self.lim = {**LIMITES, **lim}
        m, p = self.lim["media"], self.ind.preco
        self.media20 = [None if i < m - 1 else sum(p[i - m + 1:i + 1]) / m for i in range(len(p))]

    def ativos(self, i):
        ind, lim = self.ind, self.lim
        q_mvrv = ind._percentil(ind.mvrv, i, acumulacao.JANELA_REL)
        q_mayer = ind._percentil(ind.mayer, i, acumulacao.JANELA_REL)
        out = set()
        if q_mvrv is not None and q_mvrv <= lim["compra"]:
            out.add("C1")
            if self.media20[i] and ind.preco[i] > self.media20[i]:
                out.add("C2")
            f = self.fund.get(ind.dias[i])
            if f is not None and f < 0:
                out.add("C3")
        if q_mvrv is not None and q_mvrv >= lim["v1"]:
            out.add("V1")
        if q_mayer is not None and q_mayer >= lim["v2"]:
            out.add("V2")
        return out, q_mvrv, q_mayer


def _ret(b, i, k=PRAZO):
    """Retorno de k dias comprando no dia seguinte ao dia i (None se o futuro ainda não chegou)."""
    p, e = b.ind.preco, i + 1
    return None if e + k >= len(p) else p[e + k] / p[e] - 1


def episodios(b):
    """Dias de sinal agrupados em episódios, como na seção 21."""
    n = len(b.ind.dias)
    i0 = next(i for i, d in enumerate(b.ind.dias) if d >= sinais_d1.INICIO)
    eps = {s: [] for s in NOMES}
    for i in range(i0, n - 1):
        for s in b.ativos(i)[0]:
            if eps[s] and i - eps[s][-1][-1] <= sinais_d1.GAP_EPISODIO:
                eps[s][-1].append(i)
            else:
                eps[s].append([i])
    return eps


def criterio(tipo, rets, base_med):
    """Os limites da seção 21 (sem a regra dos 4 episódios)."""
    if not rets:
        return {"medidos": 0, "subiu": None, "mediana": None, "passou": False}
    subiu = sum(r > 0 for r in rets) / len(rets)
    med = _mediana(rets)
    ok = (subiu >= 0.70 and med > base_med) if tipo == "compra" else (1 - subiu >= 0.60 and med < base_med)
    return {"medidos": len(rets), "subiu": round(subiu, 3), "mediana": round(med, 3), "passou": ok}


def avaliar(serie=None):
    serie = serie or acumulacao.carregar()
    b = BaseParam(serie)
    original = sinais_d1.avaliar(b)
    base_med = original["base_dia_qualquer"][PRAZO]["mediana"]
    eps = episodios(b)

    variacoes = {}
    for nome, lim in VARIACOES.items():
        r = sinais_d1.avaliar(BaseParam(serie, **lim))
        variacoes[nome] = {s: {"passou": x["passou"], "episodios": x["episodios"]} for s, x in r["sinais"].items()}

    saida = {}
    for s in NOMES:
        tipo = TIPO[s]
        # R1: um voto por episódio, comprando no dia seguinte ao 1º dia
        r1 = criterio(tipo, [r for r in (_ret(b, ep[0]) for ep in eps[s]) if r is not None], base_med)

        # R2: tira o episódio mais favorável e refaz a conta por dias
        por_ep = []
        for ep in eps[s]:
            rs = [r for r in (_ret(b, i) for i in ep) if r is not None]
            if rs:
                por_ep.append((_mediana(rs), ep, rs))
        r2 = {"medidos": 0, "passou": False, "removido": None}
        if len(por_ep) >= 2:
            melhor = max(por_ep, key=lambda x: x[0]) if tipo == "compra" else min(por_ep, key=lambda x: x[0])
            resto = [r for m, ep, rs in por_ep if ep is not melhor[1] for r in rs]
            r2 = {**criterio(tipo, resto, base_med),
                  "removido": {"inicio": historico.iso(b.ind.dias[melhor[1][0]])[:10], "dias": len(melhor[1]),
                               "mediana_180d": round(melhor[0], 3)}}

        # R3: só as variações que mexem neste sinal
        r3 = {nome: variacoes[nome][s] for nome, lim in VARIACOES.items() if s in AFETA[next(iter(lim))]}
        r3_ok = all(v["passou"] for v in r3.values())

        passou_21 = original["sinais"][s]["passou"]
        falhas = [t for t, ok in (("R1", r1["passou"]), ("R2", r2["passou"]), ("R3", r3_ok)) if not ok]
        saida[s] = {
            "nome": NOMES[s], "tipo": tipo, "passou_secao_21": passou_21,
            "R1_por_episodio": r1, "R2_sem_melhor_episodio": r2,
            "R3_limites": {"passou": r3_ok, "variacoes": r3},
            "veredito": ("não passou na seção 21" if not passou_21 else
                         "robusto" if not falhas else "frágil em " + ", ".join(falhas)),
        }
    return {"gerado_em": historico.iso(time.time()), "prazo_dias": PRAZO,
            "base_mediana_180d": base_med, "sinais": saida}


def main():
    r = avaliar()
    (historico.raiz() / "robustez_d1.json").write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("dia qualquer, mediana 180d:", r["base_mediana_180d"])
    for s, x in r["sinais"].items():
        r1, r2, r3 = x["R1_por_episodio"], x["R2_sem_melhor_episodio"], x["R3_limites"]
        print(f"\n{s} {x['nome']}: {x['veredito'].upper()}")
        print(f"  R1 por episódio: {r1['medidos']} episódios, subiu {r1['subiu']}, mediana {r1['mediana']}"
              f" -> {'ok' if r1['passou'] else 'FALHOU'}")
        print(f"  R2 sem {r2.get('removido')}: subiu {r2.get('subiu')}, mediana {r2.get('mediana')}"
              f" -> {'ok' if r2['passou'] else 'FALHOU'}")
        print("  R3:", ", ".join(f"{k} {'ok' if v['passou'] else 'FALHOU'} ({v['episodios']} ep)"
                                 for k, v in r3["variacoes"].items()))
    return r


if __name__ == "__main__":
    main()
