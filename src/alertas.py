"""Alertas de movimento por push (ntfy). São FATOS medidos, não previsões nem sinal de compra/venda.

Regras (docs/sinal-do-satoshi.md, seção 14):
- Preço em 1h: a cada 3% de queda ou alta.
- Preço em 24h: a cada 5% de queda ou alta (5, 10, 15...).
- Funding médio extremo: >= 0,05% ou <= -0,03% por 8h.
- Open interest total: variação de 8% ou mais em ~4h (liquidações ou alavancagem entrando).

Cada alerta só se repete se o movimento aprofundar para a faixa seguinte ou depois de 6h.
O tópico do ntfy fica no Secret NTFY_TOPICO. Sem ele, os alertas só aparecem no log.
"""
import json
import math
import os
import urllib.request
from pathlib import Path

from src import historico

PASSO_1H = 3.0
PASSO_24H = 5.0
FUNDING_ALTO = 0.0005
FUNDING_BAIXO = -0.0003
OI_PASSO = 8.0
REPETIR_APOS_S = 6 * 3600
DADO_VELHO_S = 45 * 60
RODAPE = "Estimativa medida no histórico, não é certeza nem recomendação de investimento."


def _f(x):
    return None if x in (None, "") else float(x)


def variacao_1h(agora):
    velas = historico.ler_desde("preco_15m", agora - 3 * 3600)
    if not velas:
        return None
    ult = velas[-1]
    if agora - int(ult["ts_unix"]) > DADO_VELHO_S:
        return None
    alvo = int(ult["ts_unix"]) - 3600
    base = next((v for v in velas if int(v["ts_unix"]) == alvo), None)
    if not base:
        return None
    return round((_f(ult["close"]) / _f(base["close"]) - 1) * 100, 2)


def variacao_oi(agora, horas=4, folga_min=45):
    """Variação % do open interest total (em BTC) contra a leitura de ~`horas` atrás, só com as mesmas fontes."""
    linhas = historico.ler_desde("derivativos", agora - (horas + 2) * 3600)
    por_ts = {}
    for l in linhas:
        if _f(l["oi_btc"]) is not None:
            por_ts.setdefault(int(l["ts_unix"]), {})[l["fonte"]] = _f(l["oi_btc"])
    if not por_ts:
        return None
    ts_atual = max(por_ts)
    if agora - ts_atual > DADO_VELHO_S:
        return None
    alvo = ts_atual - horas * 3600
    perto = [t for t in por_ts if abs(t - alvo) <= folga_min * 60]
    if not perto:
        return None
    ts_base = min(perto, key=lambda t: abs(t - alvo))
    fontes = set(por_ts[ts_atual]) & set(por_ts[ts_base])
    if not fontes:
        return None
    a = sum(por_ts[ts_atual][f] for f in fontes)
    b = sum(por_ts[ts_base][f] for f in fontes)
    return round((a / b - 1) * 100, 2) if b else None


def _pct(x):
    return f"{x:+.1f}%".replace(".", ",")


def _usd(x):
    return "US$ " + f"{x:,.0f}".replace(",", ".")


def candidatos(dados, agora):
    """Lista de (chave, faixa, titulo, texto, prioridade). Faixa maior = movimento mais forte."""
    saida = []
    preco = dados.get("preco_usd")
    preco_txt = _usd(preco) if preco else "preço indisponível"
    dado_fresco = dados.get("atraso_dados_min") is not None and dados["atraso_dados_min"] * 60 <= DADO_VELHO_S

    v1 = variacao_1h(agora)
    if v1 is not None and abs(v1) >= PASSO_1H:
        faixa = math.floor(abs(v1) / PASSO_1H)
        caiu = v1 < 0
        saida.append(("queda_1h" if caiu else "alta_1h", faixa,
                      f"BTC {'caiu' if caiu else 'subiu'} {_pct(v1)} em 1h",
                      f"Agora: {preco_txt}.", 5 if caiu and faixa >= 2 else 4 if caiu else 3))

    v24 = dados.get("variacao_24h_pct")
    if dado_fresco and v24 is not None and abs(v24) >= PASSO_24H:
        faixa = math.floor(abs(v24) / PASSO_24H)
        caiu = v24 < 0
        saida.append(("queda_24h" if caiu else "alta_24h", faixa,
                      f"BTC {'caiu' if caiu else 'subiu'} {_pct(v24)} em 24h",
                      f"Agora: {preco_txt}.", 5 if caiu and faixa >= 2 else 4 if caiu else 3))

    fund = (dados.get("derivativos") or {}).get("funding_8h_medio")
    if dado_fresco and fund is not None:
        if fund >= FUNDING_ALTO:
            faixa = math.floor(fund / FUNDING_ALTO)
            saida.append(("funding_alto", faixa, "Funding muito alto",
                          f"Média {fund * 100:.3f}% por 8h: muita gente alavancada comprando. "
                          "Historicamente, isso aumenta o risco de queda brusca.", 4))
        elif fund <= FUNDING_BAIXO:
            faixa = math.floor(fund / FUNDING_BAIXO)
            saida.append(("funding_negativo", faixa, "Funding muito negativo",
                          f"Média {fund * 100:.3f}% por 8h: muita gente alavancada vendendo.", 3))

    oi = variacao_oi(agora)
    if oi is not None and abs(oi) >= OI_PASSO:
        faixa = math.floor(abs(oi) / OI_PASSO)
        if oi < 0:
            saida.append(("oi_caiu", faixa, f"Open interest {_pct(oi)} em 4h",
                          "Posições alavancadas fechando rápido (liquidações ou realização).", 4))
        else:
            saida.append(("oi_subiu", faixa, f"Open interest {_pct(oi)} em 4h",
                          "Alavancagem entrando rápido: movimentos bruscos ficam mais prováveis.", 4))
    return saida


def _estado_arquivo():
    return historico.raiz() / "alertas_estado.json"


def ler_estado():
    try:
        return json.loads(_estado_arquivo().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def filtrar(cands, estado, agora):
    """Decide o que enviar e devolve (enviar, novo_estado)."""
    novo = {}
    enviar = []
    ativos = {c[0] for c in cands}
    for chave, faixa, titulo, texto, prio in cands:
        ant = estado.get(chave)
        if not ant or faixa > ant["faixa"] or agora - ant["ts"] >= REPETIR_APOS_S:
            enviar.append((chave, faixa, titulo, texto, prio))
            novo[chave] = {"faixa": faixa, "ts": agora}
        else:
            novo[chave] = ant
    # chaves que sumiram (movimento acabou) são esquecidas, para avisar de novo numa próxima vez
    return enviar, {k: v for k, v in novo.items() if k in ativos}


def enviar_ntfy(topico, titulo, texto, prioridade, servidor="https://ntfy.sh"):
    corpo = {
        "topic": topico,
        "title": titulo,
        "message": f"{texto}\n{RODAPE}",
        "priority": prioridade,
        "tags": ["rotating_light"] if prioridade >= 4 else ["chart_with_upwards_trend"],
        "click": "https://joaovpag.github.io/sinal-do-satoshi/",
    }
    req = urllib.request.Request(servidor, data=json.dumps(corpo).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        r.read()


NOMES_H = {"curto": "24h", "medio": "7 dias", "longo": "30–90 dias"}


def mudancas(anterior, dados):
    """Regra do push (seção 13): VENDE sempre; COMPRA só nível 4-5; SEGURA se vier de COMPRA/VENDE 4-5."""
    saida = []
    if not anterior or anterior.get("status") != "calibrado":
        return saida
    for h, novo in (dados.get("sinais") or {}).items():
        velho = (anterior.get("sinais") or {}).get(h) or {}
        if novo["acao"] == velho.get("acao"):
            continue
        avisa = (novo["acao"] == "VENDE"
                 or (novo["acao"] == "COMPRA" and novo["nivel"] >= 4)
                 or (novo["acao"] == "SEGURA" and velho.get("acao") in ("COMPRA", "VENDE")
                     and velho.get("nivel", 1) >= 4))
        if avisa:
            titulo = f'Sinal {NOMES_H[h]}: {velho.get("acao", "?")} → {novo["acao"]}'
            if novo["acao"] != "SEGURA":
                titulo += f' (nível {novo["nivel"]})'
            texto = "; ".join(novo.get("motivos", [])[:2])
            saida.append(("sinal_" + h, titulo, texto, 5 if novo["acao"] == "VENDE" else 4))
    return saida


def processar(dados, agora, anterior=None):
    """Avalia, envia o que for novo e devolve a lista de alertas ativos (para o signal.json)."""
    cands = candidatos(dados, agora)
    enviar, novo_estado = filtrar(cands, ler_estado(), agora)
    try:
        from src import carteira
        for c in carteira.alertas(dados.get("carteira")):
            if c[0] not in {x[0] for x in enviar}:
                ant = ler_estado().get(c[0])
                if not ant or c[1] > ant["faixa"] or agora - ant["ts"] >= REPETIR_APOS_S:
                    enviar.append(c)
                    novo_estado[c[0]] = {"faixa": c[1], "ts": agora}
                else:
                    novo_estado[c[0]] = ant
    except Exception as e:
        historico.registrar_falha("carteira", "alerta", e, agora)
    try:
        from src import calendario, previsao
        extra = calendario.linha_resumo(dados.get("mesa"))
        for k, (titulo, texto, prio) in enumerate(previsao.alertas_push(dados.get("previsao"), agora)):
            if extra and titulo.startswith("Previsão do dia"):
                texto = f"{texto}\n{extra}"
            enviar.append((f"previsao_{k}", 0, titulo, texto, prio))
    except Exception as e:
        historico.registrar_falha("previsao", "alerta", e, agora)
    try:
        from src import calendario
        for k, (titulo, texto, prio) in enumerate(calendario.alertas(dados.get("mesa"), agora)):
            enviar.append((f"mesa_{k}", 0, titulo, texto, prio))
    except Exception as e:
        historico.registrar_falha("mesa", "alerta", e, agora)
    try:
        from src import painel
        teste = None
        try:
            teste = json.loads((Path(__file__).resolve().parent.parent / "config" / "push_teste.json").read_text()).get("id")
        except (FileNotFoundError, json.JSONDecodeError):
            pass
        for k, (titulo, texto, prio) in enumerate(painel.alertas(dados.get("painel"), agora, teste)):
            enviar.append((f"painel_{k}", 0, titulo, texto, prio))
    except Exception as e:
        historico.registrar_falha("painel", "alerta", e, agora)
    for chave, titulo, texto, prio in mudancas(anterior, dados):
        enviar.append((chave, 0, titulo, texto, prio))
    topico = os.environ.get("NTFY_TOPICO", "").strip()
    for chave, faixa, titulo, texto, prio in enviar:
        if not topico:
            print(f"[alerta, push desligado] {titulo} — {texto}")
            novo_estado.pop(chave, None)  # sem push configurado, não marca como avisado
            continue
        try:
            enviar_ntfy(topico, titulo, texto, prio)
            print(f"[alerta enviado] {titulo}")
        except Exception as e:
            historico.registrar_falha("ntfy", "alerta", e, agora)
            if not chave.startswith(("sinal_", "previsao_", "d1_", "painel_", "mesa_")):
                novo_estado.pop(chave, None)  # tenta de novo na próxima execução
    novo_estado = {k: v for k, v in novo_estado.items() if not k.startswith(("previsao_", "d1_", "painel_", "mesa_"))}
    arq = _estado_arquivo()
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(novo_estado, indent=2) + "\n")
    return [{"tipo": c[0], "titulo": c[2], "texto": c[3]} for c in cands]
