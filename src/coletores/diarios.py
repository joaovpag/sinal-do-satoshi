"""Dados que mudam devagar (1x por dia): on-chain, macro e sentimento.

Cada coleta baixa o histórico inteiro de novo (são poucos milhares de linhas), então buracos
se corrigem sozinhos e valores preliminares ("flash" da CoinMetrics) são atualizados.

- On-chain: CoinMetrics Community (MVRV, endereços ativos, hashrate, fluxo de BTC para corretoras)
- Macro: FRED, sem chave (dólar amplo, juros de 10 anos, Nasdaq, VIX)
- Sentimento: alternative.me (Fear & Greed)
"""
import calendar
import csv
import io
import json
import time
import urllib.request

from src import historico
from src.rede import UA, ErroFonte, pedir_json

INTERVALO_S = 6 * 3600  # baixa de novo no máximo a cada 6h

CAMPOS_ONCHAIN = ["ts", "ts_unix", "preco", "mvrv", "enderecos_ativos", "hashrate", "fluxo_entrada", "fluxo_saida",
                  "saldo_corretoras"]
METRICAS_CM = {"PriceUSD": "preco", "CapMVRVCur": "mvrv", "AdrActCnt": "enderecos_ativos", "HashRate": "hashrate",
               "FlowInExNtv": "fluxo_entrada", "FlowOutExNtv": "fluxo_saida", "SplyExNtv": "saldo_corretoras"}
INICIO_CM = "2010-07-18"  # preço e MVRV diários desde o começo do mercado (mais ciclos para o Modo Acumulação)

CAMPOS_MACRO = ["ts", "ts_unix", "dolar", "juros_10a", "nasdaq", "vix"]
SERIES_FRED = {"DTWEXBGS": "dolar", "DGS10": "juros_10a", "NASDAQCOM": "nasdaq", "VIXCLS": "vix"}

CAMPOS_SENT = ["ts", "ts_unix", "fear_greed"]

INICIO = "2015-01-01"


def _dia_unix(texto):
    return calendar.timegm(time.strptime(texto[:10], "%Y-%m-%d"))


def onchain():
    url = "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
    params = {"assets": "btc", "metrics": ",".join(METRICAS_CM), "start_time": INICIO_CM,
              "page_size": 10000, "frequency": "1d"}
    linhas, proxima = [], None
    for _ in range(10):
        d = pedir_json(proxima or url, None if proxima else params, timeout=60)
        for r in d.get("data", []):
            t = _dia_unix(r["time"])
            linha = {"ts": historico.iso(t), "ts_unix": t}
            for origem, nome in METRICAS_CM.items():
                linha[nome] = r.get(origem, "")
            linhas.append(linha)
        proxima = d.get("next_page_url")
        if not proxima:
            break
    if len(linhas) < 1000:
        raise ErroFonte(f"coinmetrics: só {len(linhas)} dias")
    return linhas


def _fred(serie):
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={serie}&cosd={INICIO}"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    ultimo = None
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                texto = r.read().decode()
            break
        except Exception as e:  # FRED às vezes demora; tenta de novo
            ultimo = e
            time.sleep(3 * (i + 1))
    else:
        raise ErroFonte(f"fred {serie}: {ultimo}")
    saida = {}
    for r in csv.DictReader(io.StringIO(texto)):
        v = r.get(serie, "").strip()
        data = r.get("observation_date") or r.get("DATE")
        if data and v not in ("", "."):
            saida[_dia_unix(data)] = float(v)
    if len(saida) < 500:
        raise ErroFonte(f"fred {serie}: só {len(saida)} valores")
    return saida


def macro():
    series = {nome: _fred(codigo) for codigo, nome in SERIES_FRED.items()}
    dias = sorted(set().union(*[s.keys() for s in series.values()]))
    return [{"ts": historico.iso(t), "ts_unix": t, **{n: s.get(t, "") for n, s in series.items()}} for t in dias]


def sentimento():
    d = pedir_json("https://api.alternative.me/fng/", {"limit": 0, "format": "json"}, timeout=60)
    linhas = []
    for r in d.get("data", []):
        t = int(r["timestamp"]) // 86400 * 86400
        v = int(r["value"])
        if not 0 <= v <= 100:
            raise ErroFonte(f"fear&greed fora do esperado: {v}")
        linhas.append({"ts": historico.iso(t), "ts_unix": t, "fear_greed": v})
    if len(linhas) < 1000:
        raise ErroFonte(f"fear&greed: só {len(linhas)} dias")
    return linhas


FONTES = [("onchain_v2", onchain, CAMPOS_ONCHAIN), ("macro", macro, CAMPOS_MACRO),
          ("sentimento", sentimento, CAMPOS_SENT)]


def _estado():
    try:
        return json.loads((historico.raiz() / "diarios_estado.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def atualizar(agora, forcar=False):
    """Atualiza as famílias diárias que estiverem velhas. Devolve {familia: erro} das que falharam."""
    estado = _estado()
    erros = {}
    for nome, func, campos in FONTES:
        if not forcar and agora - estado.get(nome, 0) < INTERVALO_S:
            continue
        try:
            linhas = func()
            historico.gravar(nome.split("_v")[0], linhas, campos, ("ts_unix",), "ano")
            estado[nome] = agora
            print(f"{nome}: {len(linhas)} dias")
        except Exception as e:
            erros[nome] = f"{type(e).__name__}: {e}"[:200]
            historico.registrar_falha(nome, "diario", e, agora)
    arq = historico.raiz() / "diarios_estado.json"
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(estado, indent=2) + "\n")
    return erros
