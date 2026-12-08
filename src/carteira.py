"""Acompanhamento da posição do João, só em porcentagens (config/carteira.json).

A carteira começa com valor 1,0 em USDT. Cada compra usa uma fração do USDT; cada venda,
uma fração do BTC. O app mostra: divisão BTC/USDT, preço médio, resultado da posição e da
carteira, e a distância até o alvo de realização. Não é recomendação: só registra e avisa.
"""
import json
from pathlib import Path

ARQ = Path(__file__).resolve().parent.parent / "config" / "carteira.json"


def ler(arq=ARQ):
    try:
        return json.loads(Path(arq).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def estado(cfg, preco):
    if not cfg or not preco:
        return None
    usdt, btc, custo = 1.0, 0.0, 0.0
    realizado = 0.0
    for op in cfg.get("operacoes", []):
        f, p = float(op["fracao"]), float(op["preco"])
        if op["tipo"] == "compra":
            gasto = usdt * f
            usdt -= gasto
            btc += gasto / p
            custo += gasto
        elif op["tipo"] == "venda":
            vende = btc * f
            medio = custo / btc if btc else 0
            realizado += vende * (p - medio)
            custo -= vende * medio
            btc -= vende
            usdt += vende * p
    valor_btc = btc * preco
    total = valor_btc + usdt
    medio = custo / btc if btc > 1e-12 else None
    alvo = cfg.get("alvo_realizacao_pct")
    queda = cfg.get("alerta_queda_pct")
    saida = {
        "btc_pct": round(valor_btc / total * 100, 1),
        "usdt_pct": round(usdt / total * 100, 1),
        "carteira_resultado_pct": round((total - 1) * 100, 2),
        "operacoes": len(cfg.get("operacoes", [])),
        "ultima_operacao": (cfg.get("operacoes") or [None])[-1],
    }
    if medio:
        saida.update({
            "preco_medio": round(medio, 2),
            "posicao_resultado_pct": round((preco / medio - 1) * 100, 2),
            "alvo_pct": alvo,
            "preco_alvo": round(medio * (1 + alvo / 100), 2) if alvo else None,
            "falta_para_alvo_pct": round((medio * (1 + alvo / 100) / preco - 1) * 100, 2) if alvo else None,
            "alerta_queda_pct": queda,
            "degraus_recompra_pct": cfg.get("degraus_recompra_pct") or [],
            "preco_alerta_queda": round(medio * (1 - queda / 100), 2) if queda else None,
        })
    return saida


def alertas(est):
    """(chave, faixa, titulo, texto, prioridade) para o push."""
    if not est or est.get("preco_medio") is None:
        return []
    r = est["posicao_resultado_pct"]
    saida = []
    alvo, queda = est.get("alvo_pct"), est.get("alerta_queda_pct")
    if alvo and r >= alvo:
        saida.append(("carteira_alvo", int(r // 5), f"Alvo de +{alvo}% atingido ({r:+.1f}%)".replace(".", ","),
                      "Sua posição chegou no alvo de realização que você definiu.", 5))
    degraus = [d for d in est.get("degraus_recompra_pct", []) if r <= -d]
    if degraus and est.get("usdt_pct", 0) > 0.5:
        d = max(degraus)
        preco_agora = est["preco_medio"] * (1 + r / 100)
        saida.append(("carteira_recompra", d,
                      f"Recompra: BTC {r:+.1f}% abaixo da sua compra".replace(".", ","),
                      f"Preço médio US$ {est['preco_medio']:,.0f}, agora ~US$ {preco_agora:,.0f} (degrau -{d}%). ".replace(",", ".")
                      + f"Você tem {est['usdt_pct']:.0f}% em USDT para recomprar.", 5))
    if queda and r <= -queda:
        saida.append(("carteira_queda", int(-r // 5), f"Posição em {r:+.1f}%".replace(".", ","),
                      f"Passou do alerta de queda de -{queda}% que você definiu.", 5))
    return saida


def resumo(est):
    if not est:
        return None
    if est.get("preco_medio") is None:
        return f'Carteira: {est["usdt_pct"]:.0f}% USDT'
    return (f'BTC {est["posicao_resultado_pct"]:+.1f}% · alvo +{est["alvo_pct"]}%'.replace(".", ",")
            if est.get("alvo_pct") else f'BTC {est["posicao_resultado_pct"]:+.1f}%'.replace(".", ","))
