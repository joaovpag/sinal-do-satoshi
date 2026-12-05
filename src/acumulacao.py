"""Modo Acumulação (docs/sinal-do-satoshi.md, seção 18).

Zonas semanais para juntar USDT, comprar BTC nas quedas e realizar parte na euforia.
Simulação contra o DCA simples, com inícios a cada trimestre desde 2012, janelas de 4 anos.

Uso: DATA_DIR=dados python -m src.acumulacao
"""
import bisect
import calendar
import csv
import json
import math
import time

from src import historico

DIA = 86400
JANELA_REL = 4 * 365        # limites adaptativos: últimos 4 anos
APORTE = 1000.0             # USDT por mês (só a proporção importa)
ANOS_SIM = 4
COMPRA_FORTE, COMPRA, VENDA = 0.25, 0.10, 0.10  # fração por semana
ZONAS = ("acumular_forte", "acumular", "esperar", "realizar")
NOMES = {"acumular_forte": "Acumular forte", "acumular": "Acumular", "esperar": "Esperar", "realizar": "Realizar"}


def carregar():
    """Preço e MVRV diários (CoinMetrics), desde 2010. Lista ordenada de (dia, preço, mvrv)."""
    dias = {}
    for arq in historico.arquivos("onchain"):
        with open(arq, newline="") as f:
            for r in csv.DictReader(f):
                try:
                    p, m = float(r.get("preco") or "nan"), float(r.get("mvrv") or "nan")
                except ValueError:
                    continue
                if p > 0 and m > 0 and math.isfinite(p) and math.isfinite(m):
                    dias[int(r["ts_unix"])] = (p, m)
    return [(d, p, m) for d, (p, m) in sorted(dias.items())]


class Indicadores:
    """MVRV e múltiplo de Mayer por dia, e o percentil de cada um nos últimos 4 anos."""

    def __init__(self, serie):
        self.dias = [d for d, _, _ in serie]
        self.preco = [p for _, p, _ in serie]
        self.mvrv = [m for _, _, m in serie]
        acum = [0.0]
        for p in self.preco:
            acum.append(acum[-1] + p)
        self.mayer = [None if i < 199 else self.preco[i] / ((acum[i + 1] - acum[i - 199]) / 200)
                      for i in range(len(self.preco))]

    @staticmethod
    def _percentil(valores, i, janela):
        ini = max(0, i - janela + 1)
        hist = [v for v in valores[ini:i + 1] if v is not None]
        if len(hist) < 365 or valores[i] is None:
            return None
        hist.sort()
        return bisect.bisect_left(hist, valores[i]) / (len(hist) - 1)

    def zona(self, variante, i):
        if variante == "Z1":
            m = self.mvrv[i]
            return "acumular_forte" if m < 1.0 else "acumular" if m < 1.5 else "realizar" if m > 3.5 else "esperar"
        valores = self.mvrv if variante == "Z2" else self.mayer
        q = self._percentil(valores, i, JANELA_REL)
        if q is None:
            return None
        return "acumular_forte" if q <= 0.10 else "acumular" if q <= 0.30 else "realizar" if q >= 0.90 else "esperar"

    def detalhes(self, i):
        return {"mvrv": round(self.mvrv[i], 3),
                "mvrv_percentil_4a": _r(self._percentil(self.mvrv, i, JANELA_REL)),
                "mayer": _r(self.mayer[i]),
                "mayer_percentil_4a": _r(self._percentil(self.mayer, i, JANELA_REL))}


def _r(x, n=3):
    return None if x is None else round(x, n)


def simular(ind, variante, i0, i1):
    """Uma janela. Decisão semanal com a zona de ONTEM, executada no preço de hoje."""
    caixa = btc = gasto = btc_comprado = 0.0
    dca_btc = 0.0
    aportado = 0.0
    pico_rel = 1.0
    pior = 0.0
    semanas_caixa = semanas = 0
    mes_atual = None
    zonas_vistas = {z: 0 for z in ZONAS}
    for i in range(i0, i1 + 1):
        p = ind.preco[i]
        mes = time.gmtime(ind.dias[i])[:2]
        if mes != mes_atual:  # aporte no 1º dia de cada mês
            mes_atual = mes
            caixa += APORTE
            aportado += APORTE
            dca_btc += APORTE / p
        if (i - i0) % 7 == 0 and i > i0:
            z = ind.zona(variante, i - 1)
            semanas += 1
            if z:
                zonas_vistas[z] += 1
            frac = {"acumular_forte": COMPRA_FORTE, "acumular": COMPRA}.get(z, 0)
            if frac and caixa > 0:
                usar = caixa * frac
                caixa -= usar
                btc += usar / p
                gasto += usar
                btc_comprado += usar / p
            elif z == "realizar" and btc > 0:
                vende = btc * VENDA
                btc -= vende
                caixa += vende * p
            if caixa >= 3 * APORTE:
                semanas_caixa += 1
        patrimonio = btc * p + caixa
        rel = patrimonio / aportado
        pico_rel = max(pico_rel, rel)
        pior = min(pior, rel / pico_rel - 1)
    p_fim = ind.preco[i1]
    eq = btc + caixa / p_fim
    return {"razao_vs_dca": eq / dca_btc, "btc_equivalente": eq, "dca_btc": dca_btc,
            "preco_medio": gasto / btc_comprado if btc_comprado else None,
            "preco_medio_dca": aportado / dca_btc, "pior_queda": pior,
            "tempo_com_caixa": semanas_caixa / max(1, semanas),
            "caixa_fim_pct": caixa / (btc * p_fim + caixa) if (btc * p_fim + caixa) else 0,
            "zonas": zonas_vistas}


def inicios(ind):
    saida = []
    for ano in range(2012, 2030):
        for mes in (1, 4, 7, 10):
            t0 = calendar.timegm((ano, mes, 1, 0, 0, 0))
            t1 = calendar.timegm((ano + ANOS_SIM, mes, 1, 0, 0, 0))
            if t1 > ind.dias[-1]:
                return saida
            saida.append((bisect.bisect_left(ind.dias, t0), bisect.bisect_left(ind.dias, t1) - 1))
    return saida


def avaliar(ind, variante):
    res = [simular(ind, variante, a, b) for a, b in inicios(ind)]
    raz = sorted(r["razao_vs_dca"] for r in res)
    med = raz[len(raz) // 2] if len(raz) % 2 else (raz[len(raz) // 2 - 1] + raz[len(raz) // 2]) / 2
    return {
        "janelas": len(res),
        "mediana_razao_vs_dca": round(med, 3),
        "pior_razao": round(raz[0], 3), "melhor_razao": round(raz[-1], 3),
        "ganha_do_dca_pct": round(sum(r > 1 for r in raz) / len(raz), 3),
        "pior_queda_mediana": round(sorted(r["pior_queda"] for r in res)[len(res) // 2], 3),
        "tempo_com_caixa_mediano": round(sorted(r["tempo_com_caixa"] for r in res)[len(res) // 2], 3),
        "por_inicio": [{"inicio": historico.iso(ind.dias[a])[:10], "razao": round(r["razao_vs_dca"], 3),
                        "preco_medio": _r(r["preco_medio"], 0), "preco_medio_dca": round(r["preco_medio_dca"]),
                        "pior_queda": round(r["pior_queda"], 3)}
                       for (a, _), r in zip(inicios(ind), res)],
    }


def passa(r):
    return r["pior_razao"] >= 0.8 and r["ganha_do_dca_pct"] >= 0.6


def contexto_ao_vivo(agora):
    """Zona de hoje (só contexto: nenhuma regra ganhou do DCA no teste da seção 18)."""
    serie = [x for x in carregar() if x[0] <= agora - DIA - 4 * 3600]  # dado do dia D sai em D+1
    if len(serie) < 400:
        return None
    ind = Indicadores(serie)
    i = len(serie) - 1
    return {"dia": historico.iso(ind.dias[i])[:10], **ind.detalhes(i),
            "zona_mvrv_adaptativo": ind.zona("Z2", i), "zona_mayer_adaptativo": ind.zona("Z3", i),
            "aviso": "Só contexto: no teste (2012-2026), essas regras perderam do DCA simples em ~2/3 das janelas."}


def main():
    ind = Indicadores(carregar())
    resultado = {v: avaliar(ind, v) for v in ("Z1", "Z2", "Z3")}
    validas = [v for v in resultado if resultado[v]["pior_razao"] >= 0.8]
    escolhida = max(validas, key=lambda v: resultado[v]["mediana_razao_vs_dca"]) if validas else None
    saida = {"gerado_em": historico.iso(time.time()), "variantes": resultado, "escolhida": escolhida,
             "aprovada": bool(escolhida and passa(resultado[escolhida]))}
    (historico.raiz() / "acumulacao_resultado.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1) + "\n")
    for v, r in resultado.items():
        print(v, {k: r[k] for k in r if k != "por_inicio"})
    print("escolhida:", escolhida, "aprovada:", saida["aprovada"])
    return saida


if __name__ == "__main__":
    main()
