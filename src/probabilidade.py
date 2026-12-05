"""Modelo B1: probabilidade calibrada por regressão logística (docs/sinal-do-satoshi.md, seção 17).

Plano pré-registrado: 3 variantes de indicadores, escolha pelo Brier skill no desenvolvimento
(walk-forward 2021 a jun/2025) e prova única no holdout (jul/2025 em diante).

Uso:
  DATA_DIR=dados python -m src.probabilidade dev       # compara V1, V2, V3 (sem tocar no holdout)
  DATA_DIR=dados python -m src.probabilidade holdout V? # roda UMA vez a variante escolhida
"""
import calendar
import json
import math
import sys
import time

from src import backtest, diarios, historico, modelo

FIM_DEV = calendar.timegm((2025, 7, 1, 0, 0, 0))
ANOS_DEV = [2021, 2022, 2023, 2024, 2025]  # 2025 só até FIM_DEV
L2 = 1.0

INDICADORES = {
    "V1": ["vol_1d", "vol_7d", "vol_30d", "ret_7d", "ret_30d", "dist_sma200", "queda_topo_30d"],
}
INDICADORES["V2"] = INDICADORES["V1"] + ["funding_24h"]
INDICADORES["V3"] = INDICADORES["V2"] + ["log_mvrv", "fluxo_7d", "fear_greed", "macro"]


# ---------- indicadores ----------

def _vol(fech, i, horas):
    """Desvio dos retornos horários nas últimas `horas`, anualizado por dia (x sqrt(24))."""
    rs = [math.log(fech[k] / fech[k - 1]) for k in range(i - horas + 1, i + 1)]
    m = sum(rs) / len(rs)
    return (sum((r - m) ** 2 for r in rs) / (len(rs) - 1)) ** 0.5 * math.sqrt(24)


def indicadores(serie, i, t, f24, dia):
    fech = serie.fech
    if i < 24 * 200:
        return None
    p = fech[i]
    v1, v7, v30 = _vol(fech, i, 24), _vol(fech, i, 24 * 7), _vol(fech, i, 24 * 30)
    x = {
        "vol_1d": math.log(v1 + 1e-6),
        "vol_7d": math.log(v7 + 1e-6),
        "vol_30d": math.log(v30 + 1e-6),
        "ret_7d": math.log(p / fech[i - 24 * 7]) / (v30 * math.sqrt(7) + 1e-6),
        "ret_30d": math.log(p / fech[i - 24 * 30]) / (v30 * math.sqrt(30) + 1e-6),
        "dist_sma200": math.log(p / serie.media(i - 24 * 200 + 1, i + 1)),
        "queda_topo_30d": p / max(fech[i - 24 * 30:i + 1]) - 1,
        "funding_24h": f24,
    }
    if dia is not None:
        oc, mc, st = dia.em("onchain", t), dia.em("macro", t), dia.em("sentimento", t)
        x["log_mvrv"] = math.log(oc["mvrv"]) if oc and oc.get("mvrv") else None
        x["fluxo_7d"] = oc.get("fluxo_7d_pct") if oc else None
        x["fear_greed"] = st["fear_greed"] / 100 if st and st.get("fear_greed") is not None else None
        nm = modelo.nota_macro(mc)
        x["macro"] = nm / 100 if nm is not None else None
    return x


def montar_amostras():
    ts, fech, minimas = backtest.carregar_precos()
    serie = modelo.Serie(fech)
    fund = backtest.carregar_funding()
    dia = diarios.Diarios()
    idx0 = next(i for i, t in enumerate(ts) if t >= backtest.INICIO_UNIX)
    minfut = {h: backtest._min_a_frente(minimas, cfg["h"]) for h, cfg in modelo.HORIZONTES.items()}
    saida = []
    hmax = max(cfg["h"] for cfg in modelo.HORIZONTES.values())
    for i in range(idx0, len(ts), backtest.PASSO_H):
        x = indicadores(serie, i, ts[i], backtest.funding_24h(fund, ts[i]), dia)
        if x is None:
            continue
        rot = {}
        for h, cfg in modelo.HORIZONTES.items():
            j = i + cfg["h"]
            if j >= len(ts) or minfut[h][i] is None:
                continue
            caiu = minfut[h][i] <= fech[i] * (1 - cfg["queda"])
            rot[h] = {"caiu": caiu, "sobe": (not caiu) and fech[j] > fech[i], "fim": ts[j]}
        saida.append({"t": ts[i], "x": x, "rot": rot})
        if i + hmax >= len(ts) and not rot:
            break
    return saida


# ---------- regressão logística (Newton com L2), só biblioteca padrão ----------

def _resolver(A, b):
    n = len(b)
    M = [row[:] + [b[k]] for k, row in enumerate(A)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[piv] = M[piv], M[c]
        d = M[c][c] or 1e-12
        for r in range(n):
            if r != c and M[r][c]:
                f = M[r][c] / d
                M[r] = [a - f * bb for a, bb in zip(M[r], M[c])]
    return [M[k][n] / (M[k][k] or 1e-12) for k in range(n)]


def _sig(z):
    return 1 / (1 + math.exp(-max(-30, min(30, z))))


class Logistica:
    def __init__(self, nomes):
        self.nomes = nomes

    def _vet(self, x):
        v = [1.0]
        for k, n in enumerate(self.nomes):
            val = x.get(n)
            val = self.media[k] if val is None else val
            v.append((val - self.media[k]) / self.desvio[k])
        return v

    def treinar(self, xs, ys, iters=25):
        cols = [[x[n] for x in xs if x.get(n) is not None] for n in self.nomes]
        self.media = [sum(c) / len(c) for c in cols]
        self.desvio = [((sum((a - m) ** 2 for a in c) / len(c)) ** 0.5 or 1.0) for c, m in zip(cols, self.media)]
        X = [self._vet(x) for x in xs]
        k = len(X[0])
        w = [0.0] * k
        base = sum(ys) / len(ys)
        w[0] = math.log(base / (1 - base))
        for _ in range(iters):
            g = [0.0] * k
            H = [[0.0] * k for _ in range(k)]
            for v, y in zip(X, ys):
                p = _sig(sum(a * b for a, b in zip(w, v)))
                e, s = p - y, p * (1 - p)
                for a in range(k):
                    g[a] += e * v[a]
                    sa = s * v[a]
                    Ha = H[a]
                    for b in range(a, k):
                        Ha[b] += sa * v[b]
            for a in range(k):
                for b in range(a):
                    H[a][b] = H[b][a]
                if a > 0:
                    g[a] += L2 * w[a]
                    H[a][a] += L2
            passo = _resolver(H, g)
            w = [a - b for a, b in zip(w, passo)]
            if max(abs(p) for p in passo) < 1e-6:
                break
        self.w = w
        return self

    def prob(self, x):
        return _sig(sum(a * b for a, b in zip(self.w, self._vet(x))))

    def para_json(self):
        return {"nomes": self.nomes, "media": self.media, "desvio": self.desvio, "w": self.w}

    @classmethod
    def de_json(cls, d):
        m = cls(d["nomes"])
        m.media, m.desvio, m.w = d["media"], d["desvio"], d["w"]
        return m


# ---------- avaliação ----------

def _ano(t):
    return time.gmtime(t).tm_year


def _treino(amostras, h, alvo, ate):
    xs, ys = [], []
    for a in amostras:
        r = a["rot"].get(h)
        if r and r["fim"] < ate:
            xs.append(a["x"])
            ys.append(1 if r[alvo] else 0)
    return xs, ys


def prever_periodos(amostras, variante, periodos):
    """periodos: lista de (inicio, fim). Treina com rótulos encerrados antes do início de cada período."""
    nomes = INDICADORES[variante]
    saida = []
    for ini, fim in periodos:
        modelos = {}
        for h in modelo.HORIZONTES:
            for alvo in ("caiu", "sobe"):
                xs, ys = _treino(amostras, h, alvo, ini)
                modelos[(h, alvo)] = Logistica(nomes).treinar(xs, ys)
        for a in amostras:
            if not ini <= a["t"] < fim:
                continue
            for h in modelo.HORIZONTES:
                r = a["rot"].get(h)
                if not r or (fim == FIM_DEV and r["fim"] > FIM_DEV):
                    continue  # no desenvolvimento, nenhum rótulo pode atravessar para o holdout
                saida.append({"h": h, "t": a["t"], "caiu": r["caiu"], "sobe": r["sobe"],
                              "p_caiu": modelos[(h, "caiu")].prob(a["x"]),
                              "p_sobe": modelos[(h, "sobe")].prob(a["x"])})
    return saida


def _brier_skill(prev, chave_p, chave_y, base):
    bs = sum((p[chave_p] - p[chave_y]) ** 2 for p in prev) / len(prev)
    bref = sum((base - p[chave_y]) ** 2 for p in prev) / len(prev)
    return 1 - bs / bref


def avaliar(amostras, prev, ate):
    """Brier skill contra a chance normal medida SÓ no treino (o que se sabia antes)."""
    res = {}
    for h in modelo.HORIZONTES:
        ps = [p for p in prev if p["h"] == h]
        if not ps:
            continue
        r = {"amostras": len(ps), "independentes": round(len(ps) * backtest.PASSO_H / modelo.HORIZONTES[h]["h"], 1)}
        for alvo in ("caiu", "sobe"):
            ys = _treino(amostras, h, alvo, ate)[1]
            base = sum(ys) / len(ys)
            r[f"skill_{alvo}"] = round(_brier_skill(ps, "p_" + alvo, alvo, base), 4)
        r["confiabilidade_caiu"] = confiabilidade(ps, "p_caiu", "caiu")
        res[h] = r
    return res


def confiabilidade(ps, chave_p, chave_y, faixas=(0, .1, .2, .3, .4, .5, .6, .7, .8, 1.01)):
    saida = []
    for lo, hi in zip(faixas, faixas[1:]):
        xs = [p for p in ps if lo <= p[chave_p] < hi]
        if len(xs) >= 30:
            saida.append({"faixa": f"{int(lo*100)}-{min(100, int(hi*100))}%", "n": len(xs),
                          "previsto": round(sum(p[chave_p] for p in xs) / len(xs), 3),
                          "real": round(sum(p[chave_y] for p in xs) / len(xs), 3)})
    return saida


def periodos_dev():
    out = []
    for ano in ANOS_DEV:
        ini = calendar.timegm((ano, 1, 1, 0, 0, 0))
        fim = min(calendar.timegm((ano + 1, 1, 1, 0, 0, 0)), FIM_DEV)
        out.append((ini, fim))
    return out


def rodar_dev():
    amostras = montar_amostras()
    resultado = {}
    for v in INDICADORES:
        prev = []
        por_ano = {}
        for ini, fim in periodos_dev():
            p = prever_periodos(amostras, v, [(ini, fim)])
            por_ano[_ano(ini)] = avaliar(amostras, p, ini)
            prev += p
        # skill médio: média dos anos, por horizonte e alvo
        medias = {}
        for h in modelo.HORIZONTES:
            for alvo in ("caiu", "sobe"):
                vals = [por_ano[a][h][f"skill_{alvo}"] for a in por_ano if h in por_ano[a]]
                medias[f"{h}_{alvo}"] = round(sum(vals) / len(vals), 4)
        resultado[v] = {"skill_medio": round(sum(medias.values()) / len(medias), 4), "por_alvo": medias,
                        "por_ano": {a: {h: {k: r[k] for k in ("skill_caiu", "skill_sobe")} for h, r in d.items()}
                                    for a, d in por_ano.items()}}
    escolhida = max(resultado, key=lambda v: resultado[v]["skill_medio"])
    saida = {"gerado_em": historico.iso(time.time()), "variantes": resultado, "escolhida": escolhida}
    (historico.raiz() / "b1_dev.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1) + "\n")
    return saida


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "dev"
    if modo == "dev":
        r = rodar_dev()
        for v, d in r["variantes"].items():
            print(v, "skill médio", d["skill_medio"], d["por_alvo"])
        print("escolhida:", r["escolhida"])
    elif modo == "holdout":
        print(json.dumps(rodar_holdout(sys.argv[2]), ensure_ascii=False, indent=1))


VARIANTE_AO_VIVO = "V2"
HORIZONTES_AO_VIVO = ("curto", "medio")  # só os que passaram no holdout (seção 17)
FAIXA_VALIDADA = 0.40  # no holdout, a P(queda) nunca passou de ~40%: acima disso, a calibração não foi testada


def treinar_final():
    """Modelos de P(queda) com TODO o histórico rotulado, para uso ao vivo."""
    amostras = montar_amostras()
    nomes = INDICADORES[VARIANTE_AO_VIVO]
    saida = {"variante": VARIANTE_AO_VIVO, "modelos": {}, "normal": {}}
    for h in HORIZONTES_AO_VIVO:
        xs, ys = _treino(amostras, h, "caiu", 10 ** 12)
        saida["modelos"][h] = Logistica(nomes).treinar(xs, ys).para_json()
        saida["normal"][h] = round(sum(ys) / len(ys), 3)
    return saida


def prob_queda_ao_vivo(b1, fech, t, f24):
    serie = modelo.Serie(fech)
    x = indicadores(serie, len(fech) - 1, t, f24, None)
    if x is None:
        return {}
    return {h: round(Logistica.de_json(m).prob(x), 3) for h, m in b1["modelos"].items()}


def decidir_b1(p_caiu, p_sobe, base_caiu):
    """Regra da seção 17. Devolve (acao, probabilidade de acerto que define o nível)."""
    if p_caiu >= 0.5:
        return "VENDE", p_caiu
    if p_sobe >= 0.5 and p_caiu < base_caiu:
        return "COMPRA", p_sobe
    return "SEGURA", None


def acoes_e_niveis(prev, base):
    """Acerto real por (horizonte, ação, nível prometido), com janelas independentes."""
    res = {}
    for p in prev:
        acao, prob = decidir_b1(p["p_caiu"], p["p_sobe"], base[p["h"]])
        if acao == "SEGURA":
            continue
        nivel = min(modelo.nivel_de(prob), 5)
        if nivel < 2:
            continue
        acerto = p["caiu"] if acao == "VENDE" else p["sobe"]
        k = f'{p["h"]}|{acao}|{nivel}'
        n, ok = res.get(k, (0, 0))
        res[k] = (n + 1, ok + acerto)
    return {k: {"horizonte": k.split("|")[0], "acao": k.split("|")[1], "nivel": int(k.split("|")[2]),
                "amostras": n, "independentes": round(n * backtest.PASSO_H / modelo.HORIZONTES[k.split("|")[0]]["h"], 1),
                "acerto": round(ok / n, 3)} for k, (n, ok) in sorted(res.items())}


def rodar_holdout(variante):
    arq = historico.raiz() / "b1_holdout.json"
    if arq.exists():
        raise SystemExit("O holdout já foi rodado (b1_holdout.json existe). O plano permite uma única vez.")
    amostras = montar_amostras()
    fim = max(a["t"] for a in amostras) + 1
    prev = prever_periodos(amostras, variante, [(FIM_DEV, fim)])
    base = {h: sum(_treino(amostras, h, "caiu", FIM_DEV)[1]) / len(_treino(amostras, h, "caiu", FIM_DEV)[1])
            for h in modelo.HORIZONTES}
    base_sobe = {h: sum(_treino(amostras, h, "sobe", FIM_DEV)[1]) / len(_treino(amostras, h, "sobe", FIM_DEV)[1])
                 for h in modelo.HORIZONTES}
    saida = {
        "gerado_em": historico.iso(time.time()), "variante": variante,
        "periodo": [historico.iso(FIM_DEV), historico.iso(max(p["t"] for p in prev))],
        "avaliacao": avaliar(amostras, prev, FIM_DEV),
        "chance_normal": {"caiu": {h: round(v, 3) for h, v in base.items()},
                          "sobe": {h: round(v, 3) for h, v in base_sobe.items()}},
        "acertos_por_nivel": acoes_e_niveis(prev, base),
    }
    arq.write_text(json.dumps(saida, ensure_ascii=False, indent=1) + "\n")
    return saida


if __name__ == "__main__":
    main()
