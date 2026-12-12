"""Painel único: uma frase do que o app vê hoje, e os alertas na linguagem do João.

Junta o sinal D1 (zona/virada/euforia), o risco de curto prazo (C2) e a posição.
Não cria sinal novo: só organiza o que já foi testado.
"""
import json

from src import historico, previsao

CORES = {"compra": "verde", "zona": "amarelo", "venda": "vermelho", "neutro": "cinza"}


def _usd(x):
    return "US$ " + f"{x:,.0f}".replace(",", ".")


def _n(x, casas=1):
    return f"{x:.{casas}f}".replace(".", ",")


def montar(dados):
    d1 = dados.get("sinais_d1") or {}
    preco = dados.get("preco_usd")
    ids = {a["id"] for a in d1.get("acesos", [])}
    m20 = d1.get("media20")
    falta = round((m20 / preco - 1) * 100, 1) if (m20 and preco) else None

    if "V2" in ids:
        status, cor = "SINAL DE VENDA · Euforia", "venda"
        frase = "Preço muito esticado acima da média de 200 dias. Historicamente, 180 dias depois estava mais baixo em 90% das vezes."
    elif "C2" in ids:
        status, cor = "SINAL DE COMPRA ACESO", "compra"
        frase = ("Zona de valor + virada: o preço fechou acima da média de 20 dias. Das 6 vezes desde 2012, "
                 "180 dias depois estava mais alto em 80% dos casos; a pior queda depois foi de 27%.")
    elif d1.get("zona_valor"):
        status, cor = "ZONA DE COMPRA · esperando a virada", "zona"
        if falta is not None and falta > 0:
            frase = (f"O preço está na zona de valor, mas a virada só acende quando ele fechar o dia acima de "
                     f"{_usd(m20)} (média de 20 dias). Faltam {_n(falta)}%.")
        else:
            frase = (f"O preço já está acima da média de 20 dias ({_usd(m20)}). Se fechar o dia assim, "
                     f"a virada acende amanhã.")
        if d1.get("capitulacao"):
            frase += " Capitulação acesa: alavancados apostando contra."
    else:
        status, cor = "SEM SINAL", "neutro"
        frase = "Fora da zona de valor e sem euforia. O app não vê vantagem histórica para comprar ou vender agora."

    risco = None
    q = previsao.chance(dados.get("previsao"), "24h")
    if q:
        x = q.get("vezes_o_normal") or 1
        nivel = "alto" if x >= 1.5 else "um pouco acima do normal" if x >= 1.2 else "normal"
        risco = {"texto": f'Risco de curto prazo {nivel}: chance de cair {q["queda_pct"]}% em 24h = '
                          f'{round(q["chance"] * 100)}% (normal {round(q["normal"] * 100)}%).',
                 "nivel": nivel}
    mov = movimento(preco, dados.get("_agora"))
    return {"status": status, "cor": CORES[cor], "tipo": cor, "frase": frase, "risco": risco,
            "falta_virada_pct": falta, "media20": m20, "movimento_7d": mov}


def movimento(preco, agora):
    """Distância da mínima e da máxima dos últimos 7 dias (velas de 1h)."""
    if not preco or not agora:
        return None
    velas = historico.ler_desde("preco_1h", agora - 7 * 86400)
    if not velas:
        return None
    lo = min(velas, key=lambda v: float(v["low"]))
    hi = max(velas, key=lambda v: float(v["high"]))
    return {"minima": float(lo["low"]), "minima_em": lo["ts"], "maxima": float(hi["high"]), "maxima_em": hi["ts"],
            "desde_minima_pct": round((preco / float(lo["low"]) - 1) * 100, 1),
            "desde_maxima_pct": round((preco / float(hi["high"]) - 1) * 100, 1),
            # só para o gráfico do app e do widget: fechamentos de 1h, em ordem
            "serie_1h": {"inicio": velas[0]["ts"], "fechamentos": [round(float(v["close"])) for v in velas]}}


# ---------------- alertas ----------------

def _estado_arq():
    return historico.raiz() / "painel_estado.json"


def alertas(painel, agora, teste_id=None):
    """[(titulo, texto, prioridade)]. Estado próprio para não repetir."""
    if not painel:
        return []
    try:
        est = json.loads(_estado_arq().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        est = {}
    saida = []

    if teste_id and est.get("teste") != teste_id:
        saida.append(("Teste do Sinal do Satoshi ✅", f'Se você leu isto, os avisos estão chegando. Agora: {painel["status"]}.', 4))
        est["teste"] = teste_id

    if est.get("status") and est["status"] != painel["status"]:
        saida.append((f'Mudou: {painel["status"]}', painel["frase"], 5 if painel["tipo"] in ("compra", "venda") else 4))
    est["status"] = painel["status"]

    m = painel.get("movimento_7d")
    if m:
        # sobe: +10%, +15%, +20%... desde a mínima de 7 dias
        faixa_s = int(m["desde_minima_pct"] // 5) if m["desde_minima_pct"] >= 10 else 0
        ant = est.get("subida", {})
        if faixa_s and (faixa_s > ant.get("faixa", 0) or ant.get("ref") != m["minima_em"]):
            saida.append((f'BTC subiu +{m["desde_minima_pct"]:.0f}% desde a mínima de 7 dias',
                          f'Mínima: {_usd(m["minima"])} em {m["minima_em"][8:10]}/{m["minima_em"][5:7]}. Agora {_usd(m["minima"] * (1 + m["desde_minima_pct"] / 100))}.', 4))
            est["subida"] = {"faixa": faixa_s, "ref": m["minima_em"]}
        elif not faixa_s:
            est.pop("subida", None)
        # cai: -10%, -15%, -20%... desde a máxima de 7 dias
        faixa_q = int(-m["desde_maxima_pct"] // 5) if m["desde_maxima_pct"] <= -10 else 0
        ant = est.get("queda", {})
        if faixa_q and not est.get("iniciado"):  # 1ª execução: não reenvia queda antiga
            est["queda"] = {"faixa": faixa_q, "ref": m["maxima_em"]}
        elif faixa_q and (faixa_q > ant.get("faixa", 0) or ant.get("ref") != m["maxima_em"]):
            saida.append((f'BTC caiu {m["desde_maxima_pct"]:.0f}% desde a máxima de 7 dias',
                          f'Máxima: {_usd(m["maxima"])} em {m["maxima_em"][8:10]}/{m["maxima_em"][5:7]}.', 5))
            est["queda"] = {"faixa": faixa_q, "ref": m["maxima_em"]}
        elif not faixa_q:
            est.pop("queda", None)

    # virada perto: faltam 3% ou menos (uma vez por aproximação)
    f = painel.get("falta_virada_pct")
    if painel["tipo"] == "zona" and f is not None:
        if f <= 3 and not est.get("virada_perto"):
            msg = (f"Faltam {_n(f)}% para o preço passar a média de 20 dias ({_usd(painel['media20'])})."
                   if f > 0 else f"O preço está acima da média de 20 dias ({_usd(painel['media20'])}). Se fechar o dia assim, a virada acende amanhã.")
            saida.append(("Virada perto de acender", msg, 5))
            est["virada_perto"] = True
        elif f > 6:
            est.pop("virada_perto", None)

    est["iniciado"] = True
    _estado_arq().write_text(json.dumps(est, indent=1) + "\n")
    return saida


def linha_widget(painel):
    """Versão curta para caber no widget pequeno."""
    curto = {"compra": "🟢 COMPRA ACESA", "venda": "🔴 VENDA · euforia", "neutro": "⚪ SEM SINAL"}
    if painel["tipo"] == "zona":
        f = painel.get("falta_virada_pct")
        texto = "🟡 ZONA DE COMPRA" + (f" · virada a +{_n(f, 0)}%" if f and f > 0 else " · virada hoje?")
    else:
        texto = curto[painel["tipo"]]
    return {"texto": texto, "cor": painel["cor"]}
