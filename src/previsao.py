"""Previsão C1/C2: probabilidade de cada tamanho de queda e faixa provável de preço (seção 20).

Passo 1: prevê a volatilidade das próximas H horas (HAR no log da volatilidade realizada,
         + fator de horário/dia da semana; C2 adiciona funding e tendência).
Passo 2: a pior queda e o fechamento das próximas H horas, medidos em "volatilidades",
         formam uma distribuição empírica do treino. Dela saem as probabilidades.

Uso:
  DATA_DIR=dados python -m src.previsao dev        # compara C1 e C2 (2021 a jun/2025)
  DATA_DIR=dados python -m src.previsao holdout C? # uma vez
"""
import bisect
import calendar
import json
import math
import sys
import time

from src import backtest, historico
from src.probabilidade import _resolver

HORIZONTES = {"4h": 4, "24h": 24, "7d": 168}
QUEDAS = {"4h": [0.01, 0.02, 0.03], "24h": [0.02, 0.03, 0.05], "7d": [0.05, 0.07, 0.10, 0.15]}
FIM_DEV = calendar.timegm((2025, 7, 1, 0, 0, 0))
ANOS_DEV = [2021, 2022, 2023, 2024, 2025]
PASSO = 4
INICIO = backtest.INICIO_UNIX
FAIXA = (0.10, 0.90)  # faixa de 80% do preço


class Dados:
    def __init__(self):
        self.ts, self.fech, self.minimas = backtest.carregar_precos()
        r2 = [0.0] + [math.log(self.fech[k] / self.fech[k - 1]) ** 2 for k in range(1, len(self.fech))]
        self.r2 = r2
        self.acum = [0.0]
        for x in r2:
            self.acum.append(self.acum[-1] + x)
        self.fund = backtest.carregar_funding()
        self.minfut = {h: backtest._min_a_frente(self.minimas, H) for h, H in HORIZONTES.items()}

    def rv(self, ini, fim):
        """volatilidade por hora (raiz da média dos retornos² horários) em [ini, fim)."""
        n = fim - ini
        return math.sqrt(max((self.acum[fim] - self.acum[ini]) / n, 1e-12))


def sazonal(d, ate):
    """Volatilidade relativa por (dia da semana, hora UTC), medida antes de `ate`."""
    soma = [[0.0] * 24 for _ in range(7)]
    cont = [[0] * 24 for _ in range(7)]
    for k in range(1, len(d.ts)):
        if d.ts[k] >= ate:
            break
        g = time.gmtime(d.ts[k])
        soma[g.tm_wday][g.tm_hour] += d.r2[k]
        cont[g.tm_wday][g.tm_hour] += 1
    total = sum(map(sum, soma)) / max(1, sum(map(sum, cont)))
    return [[(soma[w][h] / cont[w][h] / total) if cont[w][h] else 1.0 for h in range(24)] for w in range(7)]


def indicadores(d, i, horizonte, saz, variante):
    if i < 24 * 31:
        return None
    H = HORIZONTES[horizonte]
    x = [1.0, math.log(d.rv(i - 3, i + 1)), math.log(d.rv(i - 23, i + 1)),
         math.log(d.rv(i - 167, i + 1)), math.log(d.rv(i - 719, i + 1))]
    fat = sum(saz[time.gmtime(d.ts[i] + 3600 * k).tm_wday][time.gmtime(d.ts[i] + 3600 * k).tm_hour]
              for k in range(1, H + 1)) / H if H <= 24 else 1.0
    x.append(0.5 * math.log(fat))
    tend = math.log(d.fech[i] / d.fech[i - 168])
    if variante == "C2":
        f24 = backtest.funding_24h(d.fund, d.ts[i])
        x += [0.0 if f24 is None else f24 * 1000, tend]
    return x, tend


def _ols(X, Y, l2=1e-3):
    k = len(X[0])
    A = [[0.0] * k for _ in range(k)]
    b = [0.0] * k
    for x, y in zip(X, Y):
        for a in range(k):
            b[a] += x[a] * y
            xa = x[a]
            Aa = A[a]
            for c in range(k):
                Aa[c] += xa * x[c]
    for a in range(1, k):
        A[a][a] += l2 * len(X)
    return _resolver(A, b)


class Modelo:
    """Um horizonte. Treina com rótulos encerrados antes de `ate`."""

    def __init__(self, horizonte, variante):
        self.h, self.v = horizonte, variante

    def treinar(self, d, ate, saz):
        H = HORIZONTES[self.h]
        X, Y, linhas = [], [], []
        i0 = bisect.bisect_left(d.ts, INICIO - 365 * 86400 * 2)  # 2 anos a mais de treino de volatilidade
        for i in range(max(i0, 24 * 31), len(d.ts) - H, PASSO):
            if d.ts[i] + H * 3600 >= ate:
                break
            r = indicadores(d, i, self.h, saz, self.v)
            if r is None or d.minfut[self.h][i] is None:
                continue
            x, tend = r
            X.append(x)
            Y.append(math.log(d.rv(i + 1, i + H + 1)))
            linhas.append((i, tend))
        self.w = _ols(X, Y)
        self.zmin, self.zfim = {"alta": [], "baixa": [], "todos": []}, {"alta": [], "baixa": [], "todos": []}
        self.base = {k: 0 for k in QUEDAS[self.h]}
        for x, (i, tend) in zip(X, linhas):
            sig = math.exp(sum(a * b for a, b in zip(self.w, x))) * math.sqrt(H)
            zm = math.log(d.minfut[self.h][i] / d.fech[i]) / sig
            zf = math.log(d.fech[i + H] / d.fech[i]) / sig
            for g in ("todos", "alta" if tend > 0 else "baixa"):
                self.zmin[g].append(zm)
                self.zfim[g].append(zf)
            for k in QUEDAS[self.h]:
                self.base[k] += d.minfut[self.h][i] <= d.fech[i] * (1 - k)
        n = len(X)
        self.base = {k: v / n for k, v in self.base.items()}
        for g in self.zmin:
            self.zmin[g].sort()
            self.zfim[g].sort()
        self.n = n
        return self

    def prever(self, x, tend):
        H = HORIZONTES[self.h]
        sig = math.exp(sum(a * b for a, b in zip(self.w, x))) * math.sqrt(H)
        g = ("alta" if tend > 0 else "baixa") if self.v == "C2" else "todos"
        zs, zf = self.zmin[g], self.zfim[g]
        probs = {k: bisect.bisect_right(zs, math.log(1 - k) / sig) / len(zs) for k in QUEDAS[self.h]}
        q = [zf[min(len(zf) - 1, int(p * len(zf)))] for p in FAIXA]
        return {"vol": sig, "probs": probs, "faixa": [math.exp(q[0] * sig), math.exp(q[1] * sig)]}

    def para_json(self):
        cortar = lambda xs: [round(v, 4) for v in xs[::max(1, len(xs) // 4000)]]  # amostra p/ caber no JSON
        return {"h": self.h, "v": self.v, "w": self.w, "base": {str(k): round(v, 4) for k, v in self.base.items()},
                "zmin": {g: cortar(z) for g, z in self.zmin.items()},
                "zfim": {g: cortar(z) for g, z in self.zfim.items()}, "n": self.n}

    @classmethod
    def de_json(cls, j):
        m = cls(j["h"], j["v"])
        m.w, m.n = j["w"], j["n"]
        m.base = {float(k): v for k, v in j["base"].items()}
        m.zmin, m.zfim = j["zmin"], j["zfim"]
        return m


def avaliar(d, variante, periodos, saz_de=None):
    """Brier skill por horizonte e queda, mais confiabilidade, nos períodos dados."""
    res = {h: {k: {"bs": 0.0, "bref": 0.0, "n": 0, "bins": {}} for k in QUEDAS[h]} for h in HORIZONTES}
    for ini, fim in periodos:
        saz = sazonal(d, ini)
        modelos = {h: Modelo(h, variante).treinar(d, ini, saz) for h in HORIZONTES}
        for i in range(bisect.bisect_left(d.ts, ini), len(d.ts), PASSO):
            if d.ts[i] >= fim:
                break
            for h, m in modelos.items():
                H = HORIZONTES[h]
                if i + H >= len(d.ts) or (fim == FIM_DEV and d.ts[i] + H * 3600 > FIM_DEV):
                    continue
                r = indicadores(d, i, h, saz, variante)
                if r is None or d.minfut[h][i] is None:
                    continue
                pr = m.prever(*r)
                for k, p in pr["probs"].items():
                    y = 1.0 if d.minfut[h][i] <= d.fech[i] * (1 - k) else 0.0
                    c = res[h][k]
                    c["bs"] += (p - y) ** 2
                    c["bref"] += (m.base[k] - y) ** 2
                    c["n"] += 1
                    b = min(9, int(p * 10))
                    bb = c["bins"].setdefault(b, [0, 0.0, 0.0])
                    bb[0] += 1
                    bb[1] += p
                    bb[2] += y
    saida = {}
    for h, ks in res.items():
        saida[h] = {}
        for k, c in ks.items():
            if not c["n"]:
                continue
            saida[h][f"{k:.0%}"] = {
                "skill": round(1 - c["bs"] / c["bref"], 4), "amostras": c["n"],
                "confiabilidade": [{"faixa": f"{b*10}-{b*10+10}%", "n": v[0], "previsto": round(v[1] / v[0], 3),
                                    "real": round(v[2] / v[0], 3)} for b, v in sorted(c["bins"].items()) if v[0] >= 30]}
    return saida


def skill_medio(av):
    vals = [x["skill"] for h in av.values() for x in h.values()]
    return round(sum(vals) / len(vals), 4)


def periodos_dev():
    return [(calendar.timegm((a, 1, 1, 0, 0, 0)), min(calendar.timegm((a + 1, 1, 1, 0, 0, 0)), FIM_DEV))
            for a in ANOS_DEV]


def rodar_dev(d=None):
    d = d or Dados()
    out = {}
    for v in ("C1", "C2"):
        por_ano = {time.gmtime(ini).tm_year: avaliar(d, v, [(ini, fim)]) for ini, fim in periodos_dev()}
        medias = {}
        for h in HORIZONTES:
            for k in QUEDAS[h]:
                kk = f"{k:.0%}"
                vals = [por_ano[a][h][kk]["skill"] for a in por_ano if kk in por_ano[a].get(h, {})]
                medias[f"{h} queda {kk}"] = round(sum(vals) / len(vals), 4)
        out[v] = {"skill_medio": round(sum(medias.values()) / len(medias), 4), "por_alvo": medias}
    escolhida = max(out, key=lambda v: out[v]["skill_medio"])
    saida = {"gerado_em": historico.iso(time.time()), "variantes": out, "escolhida": escolhida}
    (historico.raiz() / "c1_dev.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1) + "\n")
    return saida


def rodar_holdout(variante, d=None):
    arq = historico.raiz() / "c1_holdout.json"
    if arq.exists():
        raise SystemExit("Holdout do C1 já rodado (c1_holdout.json existe).")
    d = d or Dados()
    av = avaliar(d, variante, [(FIM_DEV, d.ts[-1] + 1)])
    saida = {"gerado_em": historico.iso(time.time()), "variante": variante,
             "periodo": [historico.iso(FIM_DEV), historico.iso(d.ts[-1])], "avaliacao": av,
             "skill_medio": skill_medio(av)}
    arq.write_text(json.dumps(saida, ensure_ascii=False, indent=1) + "\n")
    return saida


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "dev"
    if modo == "dev":
        r = rodar_dev()
        for v, x in r["variantes"].items():
            print(v, x["skill_medio"], x["por_alvo"])
        print("escolhida:", r["escolhida"])
    elif modo == "holdout":
        r = rodar_holdout(sys.argv[2])
        print(json.dumps({h: {k: v["skill"] for k, v in x.items()} for h, x in r["avaliacao"].items()}), r["skill_medio"])


# ---------------- ao vivo ----------------

VARIANTE_AO_VIVO = "C2"
NOMES = {"4h": "nas próximas 4h", "24h": "nas próximas 24h", "7d": "nos próximos 7 dias"}
DESTAQUE = {"4h": 0.02, "24h": 0.03, "7d": 0.07}  # queda usada nos alertas e no widget


def treinar_final(d=None):
    d = d or Dados()
    ate = d.ts[-1] + 3600
    saz = sazonal(d, ate)
    return {"variante": VARIANTE_AO_VIVO, "sazonal": [[round(x, 4) for x in l] for l in saz],
            "modelos": {h: Modelo(h, VARIANTE_AO_VIVO).treinar(d, ate, saz).para_json() for h in HORIZONTES}}


class DadosRecentes(Dados):
    """Mesmos cálculos de Dados, só com as últimas ~40 dias de velas e o funding recente."""

    def __init__(self, agora):
        velas = historico.ler_desde("preco_1h", agora - 40 * 86400)
        por_ts = {int(v["ts_unix"]): (float(v["close"]), float(v["low"])) for v in velas}
        t0, t1 = min(por_ts), max(por_ts)
        self.ts, self.fech, self.minimas = [], [], []
        ult = None
        for t in range(t0, t1 + 3600, 3600):
            if t in por_ts:
                ult = por_ts[t][0]
            self.ts.append(t)
            self.fech.append(ult)
            self.minimas.append(por_ts[t][1] if t in por_ts else ult)
        self.r2 = [0.0] + [math.log(self.fech[k] / self.fech[k - 1]) ** 2 for k in range(1, len(self.fech))]
        self.acum = [0.0]
        for x in self.r2:
            self.acum.append(self.acum[-1] + x)
        self.fund = {}
        for r in historico.ler_desde("derivativos", agora - 26 * 3600):
            if r["fonte"] == "deribit" and r["funding_8h"] not in ("", None):
                self.fund.setdefault(int(r["ts_unix"]) // 3600 * 3600, float(r["funding_8h"]))


def prever_ao_vivo(c2, agora):
    d = DadosRecentes(agora)
    i = len(d.ts) - 1
    if agora - d.ts[i] > 3 * 3600:
        return None
    saz = c2["sazonal"]
    p0 = d.fech[i]
    saida = {"base_em": historico.iso(d.ts[i]), "preco_base": round(p0, 2), "modelo": c2["variante"], "horizontes": {}}
    for h, mj in c2["modelos"].items():
        m = Modelo.de_json(mj)
        r = indicadores(d, i, h, saz, m.v)
        if r is None:
            continue
        pr = m.prever(*r)
        saida["horizontes"][h] = {
            "nome": NOMES[h],
            "quedas": [{"queda_pct": round(k * 100), "chance": round(p, 3), "normal": round(m.base[k], 3),
                        "vezes_o_normal": round(p / m.base[k], 2) if m.base[k] else None}
                       for k, p in sorted(pr["probs"].items())],
            "faixa_80": [round(p0 * pr["faixa"][0]), round(p0 * pr["faixa"][1])],
            "vol_pct": round(pr["vol"] * 100, 2),
        }
    return saida


def chance(prev, h, queda=None):
    queda = round((queda or DESTAQUE[h]) * 100)
    for q in (prev or {}).get("horizontes", {}).get(h, {}).get("quedas", []):
        if q["queda_pct"] == queda:
            return q
    return None


# ---------------- registro ao vivo e placar ----------------

CAMPOS_REG = ["ts", "ts_unix", "preco", "horizonte", "queda_pct", "chance", "normal"]


def registrar(prev, agora):
    """Grava uma previsão por hora (a primeira coleta de cada hora)."""
    if not prev:
        return
    hora = agora // 3600 * 3600
    linhas = [{"ts": historico.iso(hora), "ts_unix": hora, "preco": prev["preco_base"], "horizonte": h,
               "queda_pct": q["queda_pct"], "chance": q["chance"], "normal": q["normal"]}
              for h, x in prev["horizontes"].items() for q in x["quedas"]]
    existentes = {(r["horizonte"], r["queda_pct"]) for r in historico.ler_desde("previsoes", hora)
                  if int(r["ts_unix"]) == hora}
    linhas = [l for l in linhas if (l["horizonte"], str(l["queda_pct"])) not in existentes]
    if linhas:
        historico.gravar("previsoes", linhas, CAMPOS_REG, ("ts_unix", "horizonte", "queda_pct"))


def placar_ao_vivo(agora, dias=90):
    """Confere as previsões cujo prazo já venceu: Brier skill e 'previu X%, aconteceu Y%'."""
    regs = historico.ler_desde("previsoes", agora - dias * 86400)
    if not regs:
        return None
    velas = {int(v["ts_unix"]): float(v["low"]) for v in historico.ler_desde("preco_1h", agora - (dias + 8) * 86400)}
    res = {}
    for r in regs:
        h, t0 = r["horizonte"], int(r["ts_unix"])
        H = HORIZONTES.get(h)
        if H is None or t0 + H * 3600 > max(velas, default=0):
            continue
        lows = [velas[t] for t in range(t0 + 3600, t0 + H * 3600 + 1, 3600) if t in velas]
        if len(lows) < H * 0.9:
            continue
        y = 1.0 if min(lows) <= float(r["preco"]) * (1 - int(r["queda_pct"]) / 100) else 0.0
        p, b = float(r["chance"]), float(r["normal"])
        c = res.setdefault(f'{h}|{r["queda_pct"]}', [0, 0.0, 0.0, 0.0, 0.0])
        c[0] += 1
        c[1] += (p - y) ** 2
        c[2] += (b - y) ** 2
        c[3] += p
        c[4] += y
    saida = []
    for k, (n, bs, bref, sp, sy) in sorted(res.items()):
        h, q = k.split("|")
        saida.append({"horizonte": h, "queda_pct": int(q), "conferidas": n,
                      "skill": round(1 - bs / bref, 3) if bref else None,
                      "previsto_medio": round(sp / n, 3), "aconteceu": round(sy / n, 3)})
    return {"janela_dias": dias, "itens": saida} if saida else None


# ---------------- push ----------------

def _estado_arq():
    return historico.raiz() / "previsao_estado.json"


def alertas_push(prev, agora):
    """Alertas mais agressivos (seção 20). Devolve [(titulo, texto, prioridade)]."""
    if not prev:
        return []
    try:
        est = json.loads(_estado_arq().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        est = {}
    saida = []
    preco = prev["preco_base"]

    def pct(x):
        return f"{round(x * 100)}%"

    regras = {
        "4h": lambda q: q["vezes_o_normal"] and q["vezes_o_normal"] >= 2,
        "24h": lambda q: q["chance"] >= 0.40,
        "7d": lambda q: q["chance"] >= 0.40,
    }
    alto_agora = {}
    for h, regra in regras.items():
        q = chance(prev, h)
        if not q:
            continue
        faixa = int(q["chance"] * 10)
        chave = f"risco_{h}"
        ant = est.get(chave)
        if regra(q):
            alto_agora[h] = True
            if not ant or faixa > ant["faixa"] or agora - ant["ts"] >= 6 * 3600:
                faixa_txt = prev["horizontes"][h]["faixa_80"]
                saida.append((f"Chance de cair {q['queda_pct']}% {NOMES[h]}: {pct(q['chance'])}",
                              (f"Normal: {pct(q['normal'])} ({q['vezes_o_normal']:.1f}x). ".replace(".", ",", 1) +
                               f"Agora US$ {preco:,.0f}. Faixa provável (80%): US$ {faixa_txt[0]:,.0f} a {faixa_txt[1]:,.0f}.".replace(",", ".")),
                              5 if q["chance"] >= 0.5 else 4))
                est[chave] = {"faixa": faixa, "ts": agora}
        else:
            if ant and q["vezes_o_normal"] is not None and q["vezes_o_normal"] <= 1.2:
                saida.append((f"Alívio: risco de queda {NOMES[h]} voltou ao normal",
                              f"Chance de cair {q['queda_pct']}%: {pct(q['chance'])} (normal {pct(q['normal'])}). "
                              f"Agora US$ {preco:,.0f}.".replace(",", "."), 3))
                est.pop(chave, None)
    # resumo diário às 8h de Brasília (11h UTC)
    dia = time.strftime("%Y-%m-%d", time.gmtime(agora - 11 * 3600))
    if est.get("resumo_dia") != dia:  # `dia` vira às 11h UTC (8h de Brasília)
        partes = []
        for h in ("24h", "7d"):
            q = chance(prev, h)
            if q:
                partes.append(f"{NOMES[h]}: cair {q['queda_pct']}% = {pct(q['chance'])} (normal {pct(q['normal'])})")
        f24 = prev["horizontes"].get("24h", {}).get("faixa_80")
        if partes:
            texto = "; ".join(partes)[0].upper() + "; ".join(partes)[1:] + (f". Faixa provável em 24h: US$ {f24[0]:,.0f} a {f24[1]:,.0f}".replace(",", ".") if f24 else "")
            saida.append((f"Previsão do dia · BTC US$ {preco:,.0f}".replace(",", "."), texto + ".", 3))
            est["resumo_dia"] = dia
    _estado_arq().write_text(json.dumps(est, indent=1) + "\n")
    return saida


if __name__ == "__main__":
    main()
