"""Liquidações e volume agressor do BTC na OKX (documento base, seção 25).

É CONTEXTO: nada daqui entra no sinal, no nível ou no risco.
A OKX só guarda ~24h de liquidações, então somamos em janelas de 15 min e gravamos.
Uma janela só é gravada (mesmo com zero) se a API foi lida até o começo dela: zero não é falta de dado.
"""
import time

from src import historico
from src.rede import ErroFonte, pedir_json

BASE = "https://www.okx.com"
INST = "BTC-USDT-SWAP"
BTC_POR_CONTRATO = 0.01  # ctVal do BTC-USDT-SWAP, conferido em 30/12/2026
JANELA = 900
ALCANCE = 23 * 3600      # a OKX guarda ~24h; 1h de folga
FOLGA = 60               # espera 1 min depois do fim da janela para o dado chegar
LIMITE_S = 25            # tempo máximo lendo liquidações por coleta
CAMPOS_LIQ = ["ts", "ts_unix", "fonte", "comprados_btc", "vendidos_btc", "n"]
CAMPOS_AGR = ["ts", "ts_unix", "fonte", "compra_btc", "venda_btc"]
PERIODOS = {"1H": ("fluxo_1h", 3600, "mes"), "1Dutc": ("fluxo_1d", 86400, "ano")}


def _pedir(path, params):
    d = pedir_json(BASE + path, params, timeout=8, tentativas=2)
    if str(d.get("code")) != "0":
        raise ErroFonte(f"okx {path}: {str(d)[:150]}")
    return d.get("data") or []


# ---------------- liquidações ----------------

def ler_liquidacoes(inicio, fim, prazo=None):
    """Lê de `fim` para trás até `inicio` (segundos). Devolve (registros, lido_desde).

    Tudo entre `lido_desde` e `fim` foi lido por completo. Se parar no meio, lido_desde > inicio.
    """
    prazo = prazo or time.time() + LIMITE_S
    registros, depois = [], fim * 1000  # `after` devolve só registros anteriores a esse instante
    while True:
        try:
            grupos = _pedir("/api/v5/public/liquidation-orders",
                            {"instType": "SWAP", "uly": "BTC-USDT", "state": "filled", "limit": 100, "after": depois})
        except ErroFonte as e:
            raise ErroFonte(str(e), (registros, depois / 1000))
        pagina = [r for g in grupos if g.get("instId") == INST for r in g["details"]]
        if not pagina:  # a API não tem nada mais antigo
            return registros, inicio
        velho = min(int(r["ts"]) for r in pagina)
        if velho < inicio * 1000:
            return registros + [r for r in pagina if int(r["ts"]) >= inicio * 1000], inicio
        # O último milissegundo pode continuar na página seguinte: relê ele inteiro lá.
        completos = [r for r in pagina if int(r["ts"]) > velho]
        if completos:
            registros += completos
            depois = velho + 1
        else:  # página inteira no mesmo milissegundo
            registros += pagina
            depois = velho
        if time.time() > prazo:
            return registros, depois / 1000
        time.sleep(0.1)


def somar(registros, inicio, fim):
    """Uma linha por janela de 15 min entre inicio e fim, com zero onde não houve liquidação."""
    j = {t: {"ts": historico.iso(t), "ts_unix": t, "fonte": "okx", "comprados_btc": 0.0, "vendidos_btc": 0.0, "n": 0}
         for t in range(inicio, fim, JANELA)}
    lado = {"long": "comprados_btc", "short": "vendidos_btc"}
    for r in registros:
        t = int(r["ts"]) // 1000 // JANELA * JANELA
        if t not in j:
            continue
        j[t][lado[r["posSide"]]] += float(r["sz"]) * BTC_POR_CONTRATO  # lado desconhecido = erro, não chute
        j[t]["n"] += 1
    for l in j.values():
        l["comprados_btc"], l["vendidos_btc"] = round(l["comprados_btc"], 6), round(l["vendidos_btc"], 6)
    return list(j.values())


def _fim(agora):
    return (agora - FOLGA) // JANELA * JANELA


def _faltando(agora):
    """Blocos seguidos [(inicio, fim)] de janelas ainda não gravadas, do mais novo ao mais antigo."""
    fim = _fim(agora)
    inicio = fim - ALCANCE
    tem = {int(r["ts_unix"]) for r in historico.ler_desde("liquidacoes", inicio)}
    blocos = []
    for t in range(inicio, fim, JANELA):
        if t in tem:
            continue
        if blocos and blocos[-1][1] == t:
            blocos[-1][1] = t + JANELA
        else:
            blocos.append([t, t + JANELA])
    return blocos[::-1]


def atualizar_liquidacoes(agora):
    prazo = time.time() + LIMITE_S
    for inicio, fim in _faltando(agora):
        erro = None
        try:
            registros, desde = ler_liquidacoes(inicio, fim, prazo)
        except ErroFonte as e:
            if not e.parcial:
                raise
            (registros, desde), erro = e.parcial, e
        completo = int(-(-desde // JANELA) * JANELA)  # só janelas lidas do começo ao fim
        historico.gravar("liquidacoes", somar(registros, completo, fim), CAMPOS_LIQ, ("ts_unix", "fonte"), "mes")
        if erro:
            raise erro
        if completo > inicio:
            raise ErroFonte("tempo esgotado; o que faltou fica para a próxima coleta")


def _btc(x):
    return f"{x:,.1f}".replace(",", "_").replace(".", ",").replace("_", ".")


def resumo(agora):
    """Campo `mesa.liquidacoes` do signal.json. Total só com as 96 janelas das últimas 24h."""
    fim = _fim(agora) - JANELA  # tolera a janela mais nova ainda não ter chegado
    linhas = historico.ler_desde("liquidacoes", fim - 86400)
    if linhas and max(int(r["ts_unix"]) for r in linhas) == fim:
        fim += JANELA
    linhas = [r for r in linhas if fim - 86400 <= int(r["ts_unix"]) < fim]
    esperadas = 86400 // JANELA
    s = {"no_sinal": False, "fonte": "okx", "ate": historico.iso(fim), "janelas": len(linhas), "esperadas": esperadas,
         "comprados_btc_24h": None, "vendidos_btc_24h": None}
    if len(linhas) < esperadas:
        s["linha"] = f"💥 Liquidações 24h (só OKX): dados incompletos ({_btc(len(linhas) / 4)}h de 24h)"
        return s
    c, v = (round(sum(float(r[k]) for r in linhas), 2) for k in ("comprados_btc", "vendidos_btc"))
    s.update(comprados_btc_24h=c, vendidos_btc_24h=v,
             linha=f"💥 Liquidações 24h (só OKX): {_btc(c)} BTC de comprados, {_btc(v)} BTC de vendidos")
    return s


# ---------------- volume agressor ----------------

def ler_agressor(periodo, desde, agora):
    """Períodos já fechados a partir de `desde`, em BTC, do mais antigo ao mais novo."""
    dur = PERIODOS[periodo][1]
    linhas, fim = {}, None
    for _ in range(20):  # a OKX guarda 1.440 períodos = 15 páginas
        p = {"instId": INST, "period": periodo, "unit": 0, "limit": 100}
        if fim:
            p["end"] = fim
        pagina = _pedir("/api/v5/rubik/stat/taker-volume-contract", p)
        novos = [r for r in pagina if int(r[0]) // 1000 not in linhas]
        for ts, venda, compra in novos:
            t = int(ts) // 1000
            linhas[t] = {"ts": historico.iso(t), "ts_unix": t, "fonte": "okx",
                         "compra_btc": round(float(compra), 4), "venda_btc": round(float(venda), 4)}
        if not novos or min(linhas) <= desde:
            break
        fim = min(linhas) * 1000
        time.sleep(0.45)  # limite da OKX: 5 pedidos a cada 2 s
    # volume zero nos dois lados é falta de dado na OKX (o diário antes de 03/02/2024), não mercado parado
    return [linhas[t] for t in sorted(linhas) if t >= desde and t + dur + FOLGA <= agora
            and (linhas[t]["compra_btc"] or linhas[t]["venda_btc"])]


def atualizar_agressor(periodo, agora):
    pasta, dur, por = PERIODOS[periodo]
    ultimo = historico.ultimo_ts(pasta)
    if ultimo is not None and ultimo + 2 * dur + FOLGA > agora:
        return  # o período seguinte ainda não fechou
    desde = 0 if ultimo is None else ultimo + dur
    historico.gravar(pasta, ler_agressor(periodo, desde, agora), CAMPOS_AGR, ("ts_unix", "fonte"), por)


def coletar(agora):
    """Atualiza tudo. Devolve {fonte: erro}; nunca derruba a coleta."""
    erros = {}
    for nome, fn in (("okx_liquidacoes", lambda: atualizar_liquidacoes(agora)),
                     ("okx_fluxo_1h", lambda: atualizar_agressor("1H", agora)),
                     ("okx_fluxo_1d", lambda: atualizar_agressor("1Dutc", agora))):
        try:
            fn()
        except Exception as e:
            erros[nome] = f"{type(e).__name__}: {e}"
            historico.registrar_falha(nome, "fluxo", erros[nome], agora)
    return erros
