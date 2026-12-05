"""Placar por família (Fase A, docs/sinal-do-satoshi.md seção 7).

O MESMO código é usado no backtest e ao vivo, para o que foi testado ser o que roda.
Poucos parâmetros, todos fixos de antemão (nada é ajustado olhando o resultado),
para reduzir o risco de "decorar" o passado.

Modelo A2 (etapa 2): técnico, derivativos (funding), on-chain, macro e sentimento.
O modelo A1 (só técnico + funding) continua disponível para comparação: VERSAO = "A1".
"""
import math

VERSAO = "A1"  # troca para A2 só depois de revisar o backtest com os dados novos

HORIZONTES = {
    # janela em horas e queda X que conta (seção 5)
    "curto": {"h": 24, "queda": 0.03},
    "medio": {"h": 24 * 7, "queda": 0.07},
    "longo": {"h": 24 * 30, "queda": 0.15},
}

# Pesos por horizonte (seção 3), fixados ANTES de rodar o backtest
PESOS = {
    "A1": {
        "curto": {"tecnico": 0.5, "derivativos": 0.5},
        "medio": {"tecnico": 0.6, "derivativos": 0.4},
        "longo": {"tecnico": 0.8, "derivativos": 0.2},
    },
    "A2": {
        "curto": {"tecnico": 0.4, "derivativos": 0.4, "sentimento": 0.2},
        "medio": {"tecnico": 0.35, "derivativos": 0.25, "sentimento": 0.15, "macro": 0.15, "onchain": 0.10},
        "longo": {"tecnico": 0.30, "derivativos": 0.05, "sentimento": 0.10, "macro": 0.20, "onchain": 0.35},
    },
}

NOMES_FAMILIA = {"tecnico": "Preço", "derivativos": "Derivativos", "onchain": "On-chain",
                 "macro": "Macro", "sentimento": "Sentimento"}

# Freio de quedas: funding médio de 24h acima disso rebaixa COMPRA para SEGURA
FREIO_FUNDING = 0.0005
FUNDING_NEUTRO = 0.0001  # 0,01% por 8h é o funding "normal" das corretoras
LIMIAR_ACAO = 20  # nota combinada mínima (em módulo) para sair do SEGURA
FAIXAS = [(20, 40), (40, 60), (60, 101)]  # força do sinal, para calibrar

# Confiança calibrada (seção 4): acerto histórico -> nível
NIVEIS = [(0.80, 5), (0.70, 4), (0.60, 3), (0.50, 2)]
# Família importante fora do ar limita a confiança (seção 4)


def nivel_maximo(horizonte, faltando, versao=None):
    versao = versao or VERSAO
    if versao == "A1" and horizonte == "longo":
        return 3  # sem on-chain e macro
    pesos = PESOS[versao][horizonte]
    return 3 if any(pesos.get(f, 0) >= 0.15 for f in faltando) else 5


def _clip(x, lim=1.0):
    return max(-lim, min(lim, x))


class Serie:
    """Fechamentos horários com somas acumuladas, para médias rápidas."""

    def __init__(self, fech):
        self.fech = fech
        self.acum = [0.0]
        for x in fech:
            self.acum.append(self.acum[-1] + x)

    def media(self, ini, fim):  # média de fech[ini:fim]
        return (self.acum[fim] - self.acum[ini]) / (fim - ini)


def nota_tecnica(serie, i, horizonte):
    """Nota de -100 a +100 a partir dos fechamentos horários até o índice i (inclusive).

    tendência: preço contra a média do período (curto 7d, médio 50d, longo 200d)
    momento: retorno recente (curto 24h, médio 7d, longo 30d) dividido pela volatilidade
    """
    janela_media = {"curto": 24 * 7, "medio": 24 * 50, "longo": 24 * 200}[horizonte]
    janela_mom = {"curto": 24, "medio": 24 * 7, "longo": 24 * 30}[horizonte]
    if i < janela_media:
        return None
    fech = serie.fech
    p = fech[i]
    media = serie.media(i - janela_media + 1, i + 1)
    escala_tend = {"curto": 0.05, "medio": 0.15, "longo": 0.30}[horizonte]
    tendencia = _clip((p / media - 1) / escala_tend)
    # volatilidade: desvio dos retornos de 24h nos últimos 30 dias, levada para a janela do momento
    rets = [fech[k] / fech[k - 24] - 1 for k in range(i - 24 * 30 + 24, i + 1, 24) if k - 24 >= 0]
    if len(rets) < 10:
        return None
    m = sum(rets) / len(rets)
    vol_dia = (sum((r - m) ** 2 for r in rets) / (len(rets) - 1)) ** 0.5 or 1e-9
    vol = vol_dia * (janela_mom / 24) ** 0.5
    momento = _clip((p / fech[i - janela_mom] - 1) / (2 * vol))
    return round(100 * (tendencia + momento) / 2, 1)


def nota_derivativos(funding_24h):
    """Funding alto = muita gente alavancada comprando = risco de queda (nota negativa).

    Funding muito negativo = alavancagem vendida = combustível para alta (nota positiva).
    """
    if funding_24h is None:
        return None
    return round(100 * _clip(-(funding_24h - FUNDING_NEUTRO) / 0.0004), 1)


def nota_onchain(oc):
    """MVRV baixo (preço perto do custo médio dos donos) = barato; alto = caro.
    BTC entrando nas corretoras em 7 dias (em % do saldo delas) = pressão de venda."""
    if not oc or oc.get("mvrv") is None:
        return None
    partes = [_clip(-math.log(oc["mvrv"] / 1.8) / math.log(1.8))]
    if oc.get("fluxo_7d_pct") is not None:
        partes.append(_clip(-oc["fluxo_7d_pct"] / 0.01))
    return round(100 * sum(partes) / len(partes), 1)


def nota_macro(mc):
    """Dólar e juros subindo = ruim para risco; Nasdaq subindo = bom; VIX alto = medo no mercado."""
    if not mc:
        return None
    partes = []
    if mc.get("dolar_28d") is not None:
        partes.append(_clip(-mc["dolar_28d"] / 0.02))
    if mc.get("juros_28d") is not None:
        partes.append(_clip(-mc["juros_28d"] / 0.30))
    if mc.get("nasdaq_28d") is not None:
        partes.append(_clip(mc["nasdaq_28d"] / 0.06))
    if mc.get("vix") is not None:
        partes.append(_clip(-(mc["vix"] - 20) / 15))
    return round(100 * sum(partes) / len(partes), 1) if len(partes) >= 3 else None


def nota_sentimento(st):
    """Contrário: ganância extrema costuma vir antes de quedas; medo extremo, antes de repiques."""
    if not st or st.get("fear_greed") is None:
        return None
    return round(100 * _clip(-(st["fear_greed"] - 50) / 40), 1)


def decidir(horizonte, notas, funding_24h=None, versao=None):
    """Combina as famílias com consenso e freio. `notas`: {familia: nota ou None}.

    Devolve (acao, nota, motivos, familias_faltando).
    """
    pesos = PESOS[versao or VERSAO][horizonte]
    if notas.get("tecnico") is None:
        return "SEGURA", None, ["Sem dados de preço suficientes"], list(pesos)
    usadas = {f: notas[f] for f in pesos if notas.get(f) is not None}
    faltando = [f for f in pesos if notas.get(f) is None]
    peso_total = sum(pesos[f] for f in usadas)
    nota = round(sum(pesos[f] * n for f, n in usadas.items()) / peso_total, 1)
    motivos = _motivos(notas, funding_24h, pesos)
    direcao = 1 if nota >= LIMIAR_ACAO else -1 if nota <= -LIMIAR_ACAO else 0
    if direcao == 0:
        return "SEGURA", nota, motivos, faltando
    # Consenso: entre as famílias com opinião forte, a maioria tem de concordar
    a_favor = sum(1 for n in usadas.values() if n * direcao >= LIMIAR_ACAO)
    contra = sum(1 for n in usadas.values() if n * direcao <= -LIMIAR_ACAO)
    if contra >= a_favor:
        return "SEGURA", nota, ["Famílias de dados discordam"] + motivos, faltando
    if direcao > 0:
        freio = _freio(notas, funding_24h, versao or VERSAO)
        if freio:
            return "SEGURA", nota, [f"Freio de quedas: {freio}"] + motivos, faltando
        return "COMPRA", nota, motivos, faltando
    return "VENDE", nota, motivos, faltando


def _freio(notas, funding_24h, versao):
    if funding_24h is not None and funding_24h >= FREIO_FUNDING:
        return "funding muito alto"
    if versao != "A1":
        if notas.get("macro") is not None and notas["macro"] <= -60:
            return "cenário macro muito ruim"
        if notas.get("onchain") is not None and notas["onchain"] <= -60:
            return "on-chain muito negativo"
    return None


def _motivos(notas, funding_24h, pesos):
    """As famílias que mais pesaram na nota, em português."""
    textos = {
        "tecnico": ("Preço em tendência de alta", "Preço em tendência de queda"),
        "derivativos": ("Funding baixo ou negativo", "Funding acima do normal"),
        "onchain": ("On-chain favorável (MVRV baixo ou BTC saindo das corretoras)",
                    "On-chain desfavorável (MVRV alto ou BTC entrando nas corretoras)"),
        "macro": ("Macro favorável (dólar/juros caindo, bolsa subindo)",
                  "Macro desfavorável (dólar/juros subindo, bolsa caindo)"),
        "sentimento": ("Medo extremo no mercado (costuma vir antes de repiques)",
                       "Ganância extrema no mercado (costuma vir antes de quedas)"),
    }
    peso_nota = sorted(((abs(notas[f]) * p, f) for f, p in pesos.items() if notas.get(f) is not None), reverse=True)
    m = []
    for _, f in peso_nota:
        n = notas[f]
        if abs(n) < 20:
            continue
        t = textos[f][0 if n > 0 else 1]
        if f == "derivativos" and funding_24h is not None:
            t += f" ({funding_24h * 100:.3f}%/8h)".replace(".", ",")
        m.append(t)
    return m[:3] or ["Nenhuma família com sinal forte"]


def faixa(nota):
    a = abs(nota)
    for i, (lo, hi) in enumerate(FAIXAS):
        if lo <= a < hi:
            return i
    return None


def nivel_de(taxa):
    for minimo, nivel in NIVEIS:
        if taxa >= minimo:
            return nivel
    return 1
