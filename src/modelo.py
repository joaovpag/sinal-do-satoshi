"""Placar por família (Fase A, docs/sinal-do-satoshi.md seção 7).

O MESMO código é usado no backtest e ao vivo, para o que foi testado ser o que roda.
Poucos parâmetros, todos fixos de antemão (nada é ajustado olhando o resultado),
para reduzir o risco de "decorar" o passado.

Famílias disponíveis hoje: técnico (preço) e derivativos (funding).
"""

HORIZONTES = {
    # janela em horas, queda X que conta (seção 5), pesos técnico/derivativos (seção 3)
    "curto": {"h": 24, "queda": 0.03, "peso_tec": 0.5, "peso_der": 0.5},
    "medio": {"h": 24 * 7, "queda": 0.07, "peso_tec": 0.6, "peso_der": 0.4},
    "longo": {"h": 24 * 30, "queda": 0.15, "peso_tec": 0.8, "peso_der": 0.2},
}

# Freio de quedas: funding médio de 24h acima disso rebaixa COMPRA para SEGURA
FREIO_FUNDING = 0.0005
FUNDING_NEUTRO = 0.0001  # 0,01% por 8h é o funding "normal" das corretoras
LIMIAR_ACAO = 20  # nota combinada mínima (em módulo) para sair do SEGURA
FAIXAS = [(20, 40), (40, 60), (60, 101)]  # força do sinal, para calibrar

# Confiança calibrada (seção 4): acerto histórico -> nível
NIVEIS = [(0.80, 5), (0.70, 4), (0.60, 3), (0.50, 2)]
# Sem on-chain e macro, o longo prazo fica limitado (seção 4)
NIVEL_MAX = {"curto": 5, "medio": 5, "longo": 3}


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


def decidir(horizonte, tec, der, funding_24h):
    """Combina as famílias com consenso e freio. Devolve (acao, nota, motivos)."""
    cfg = HORIZONTES[horizonte]
    if tec is None:
        return "SEGURA", None, ["Sem dados de preço suficientes"]
    if der is None:
        nota = tec
        familias = [tec]
    else:
        nota = cfg["peso_tec"] * tec + cfg["peso_der"] * der
        familias = [tec, der]
    nota = round(nota, 1)
    motivos = _motivos(horizonte, tec, der, funding_24h)
    # Consenso: com duas famílias, nenhuma pode apontar forte para o lado contrário
    if nota >= LIMIAR_ACAO:
        if any(f <= -LIMIAR_ACAO for f in familias):
            return "SEGURA", nota, ["Famílias de dados discordam"] + motivos
        if funding_24h is not None and funding_24h >= FREIO_FUNDING:
            return "SEGURA", nota, ["Freio de quedas: funding muito alto"] + motivos
        return "COMPRA", nota, motivos
    if nota <= -LIMIAR_ACAO:
        if any(f >= LIMIAR_ACAO for f in familias):
            return "SEGURA", nota, ["Famílias de dados discordam"] + motivos
        return "VENDE", nota, motivos
    return "SEGURA", nota, motivos


def _motivos(horizonte, tec, der, funding_24h):
    m = []
    if tec is not None:
        if tec >= 20:
            m.append("Preço em tendência de alta")
        elif tec <= -20:
            m.append("Preço em tendência de queda")
        else:
            m.append("Preço sem tendência clara")
    if funding_24h is not None:
        f = f"{funding_24h * 100:.3f}%".replace(".", ",")
        if funding_24h >= FREIO_FUNDING:
            m.append(f"Funding muito alto ({f}/8h): alavancagem comprada")
        elif der is not None and der <= -20:
            m.append(f"Funding acima do normal ({f}/8h)")
        elif der is not None and der >= 20:
            m.append(f"Funding baixo ou negativo ({f}/8h)")
        else:
            m.append(f"Funding normal ({f}/8h)")
    return m[:3]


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
