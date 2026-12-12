"""Teste retrospectivo da Mesa (seção 23, pré-registrado em 12/12/2026, antes de rodar).

Pergunta: num dia em que o volume de notícias sobre bitcoin foi anormal, a volatilidade das
24h seguintes fica acima do que o modelo C2 (HAR) já previa?

- Cobertura: GDELT DOC 2.0, busca "bitcoin", contagem diária de artigos dividida pelo total
  monitorado no dia (participação, que não cresce só porque a GDELT cresceu).
- Variável: z = log(participação de ontem / mediana dos 30 dias anteriores a ontem).
- Alvo: e = log(vol. realizada das próximas 24h) - log(vol. prevista pelo C2), às 00h UTC.
  O C2 é treinado só com os anos anteriores (walk-forward, como na seção 20).
- Anos avaliados: 2021 a 2026.
- Teste: regressão e = a + b·z, erro de Newey-West (2 defasagens), b > 0, p < 0,05 (unilateral).
  Fora da amostra: para cada ano de 2022 a 2026, a e b vêm só dos anos anteriores; mede-se a
  redução do erro quadrático contra o mesmo modelo só com intercepto.
- "Sinal de vida" = b > 0 com p < 0,05 E redução > 0 em pelo menos 3 dos 5 anos.
- Qualquer resultado NÃO entra no sinal. Só informa o teste ao vivo de 6 meses.

Uso: DATA_DIR=dados python -m src.teste_gdelt
"""
import bisect
import calendar
import csv
import json
import math
import statistics
import time
import urllib.error
import urllib.request

from src import historico
from src.rede import UA

URL = "https://api.gdeltproject.org/api/v2/doc/doc"
INICIO_GDELT = (2017, 1, 1)
ANOS = list(range(2021, 2027))
PAUSA_S = 60  # a GDELT limita muito os servidores do GitHub (HTTP 429)


# ---------------- coleta ----------------

def _janelas(ate_unix, meses=12):
    """Janelas de `meses` meses de jan/2017 até `ate_unix`."""
    a, m = INICIO_GDELT[0], 1
    while True:
        ini = calendar.timegm((a, m, 1, 0, 0, 0))
        if ini >= ate_unix:
            return
        k = m - 1 + meses
        a2, m2 = a + k // 12, k % 12 + 1
        fim = min(calendar.timegm((a2, m2, 1, 0, 0, 0)), ate_unix)
        yield ini, fim
        a, m = a2, m2


def _fmt(t):
    return time.strftime("%Y%m%d%H%M%S", time.gmtime(t))


def parse_timeline(j):
    """{dia_unix: (artigos, total)} a partir da resposta timelinevolraw."""
    saida = {}
    for serie in j.get("timeline", []):
        for p in serie.get("data", []):
            t = calendar.timegm(time.strptime(p["date"], "%Y%m%dT%H%M%SZ"))
            saida[t] = (int(p["value"]), int(p["norm"]))
    return saida


def _pedir(ini, fim, tentativas=5):
    q = (f"{URL}?query=bitcoin&mode=timelinevolraw&format=json"
         f"&startdatetime={_fmt(ini)}&enddatetime={_fmt(fim)}")
    erro = None
    for k in range(tentativas):
        try:
            req = urllib.request.Request(q, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return parse_timeline(json.loads(r.read().decode()))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ConnectionError, ValueError) as e:
            erro = e
            time.sleep(min(300, 60 * 2 ** k))
    raise RuntimeError(f"GDELT falhou em {_fmt(ini)}: {erro}")


def _gravar(arq, dados):
    arq.parent.mkdir(parents=True, exist_ok=True)
    with open(arq, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts", "ts_unix", "artigos", "total"])
        for t in sorted(dados):
            w.writerow([historico.iso(t), t, *dados[t]])


def _diario(novos, ini, fim):
    return len(novos) >= 0.8 * (fim - ini) / 86400 and not any(t % 86400 for t in novos)


def baixar(ate_unix):
    """Baixa por ano; se a GDELT não devolver dias, divide em trimestres. Grava a cada janela,
    então uma nova execução continua de onde parou."""
    arq = historico.raiz() / "mesa" / "gdelt_bitcoin_diario.csv"
    dados = {}
    if arq.exists():
        with open(arq, newline="") as f:
            for r in csv.DictReader(f):
                dados[int(r["ts_unix"])] = (int(r["artigos"]), int(r["total"]))
    fila = list(_janelas(ate_unix, 12))
    while fila:
        ini, fim = fila.pop(0)
        dias = range(ini, fim, 86400)
        # A GDELT às vezes não tem alguns dias (ex.: 01-02/12/2017). Janela com ≥ 95% dos dias já baixada
        # conta como feita; senão a mesma janela era pedida de novo a cada execução e gastava a cota.
        if sum(t in dados for t in dias) >= 0.95 * len(dias):
            continue
        novos = _pedir(ini, fim)
        time.sleep(PAUSA_S)
        if not _diario(novos, ini, fim):
            if fim - ini > 100 * 86400:
                fila = [j for j in _janelas_entre(ini, fim)] + fila
                continue
            raise RuntimeError(f"GDELT não devolveu dados diários em {_fmt(ini)} ({len(novos)} pontos)")
        dados.update(novos)
        _gravar(arq, dados)
        print(f"GDELT {_fmt(ini)[:8]}–{_fmt(fim)[:8]}: ok ({len(dados)} dias)")
    return dados


def _janelas_entre(ini, fim):
    """Trimestres entre ini e fim."""
    g = time.gmtime(ini)
    a, m = g.tm_year, g.tm_mon
    while True:
        i = calendar.timegm((a, m, 1, 0, 0, 0))
        if i >= fim:
            return
        k = m - 1 + 3
        a2, m2 = a + k // 12, k % 12 + 1
        yield i, min(calendar.timegm((a2, m2, 1, 0, 0, 0)), fim)
        a, m = a2, m2


# ---------------- variável e estatística ----------------

def anomalia(dados):
    """{dia: z}, z do dia d usa só a participação até d-1."""
    dias = sorted(t for t, (a, n) in dados.items() if n > 0)
    part = {t: dados[t][0] / dados[t][1] for t in dias}
    z = {}
    for t in dias:
        ontem = t - 86400
        ref = [part[t - k * 86400] for k in range(2, 32) if (t - k * 86400) in part]
        if ontem in part and len(ref) >= 20 and part[ontem] > 0:
            med = statistics.median(ref)
            if med > 0:
                z[t] = math.log(part[ontem] / med)
    return z


def ols(x, y):
    mx, my = sum(x) / len(x), sum(y) / len(y)
    sxx = sum((a - mx) ** 2 for a in x)
    b = sum((a - mx) * (c - my) for a, c in zip(x, y)) / sxx
    return my - b * mx, b


def newey_west_b(x, y, a, b, lags=2):
    """Erro-padrão de Newey-West do coeficiente b numa regressão simples."""
    n = len(x)
    mx = sum(x) / n
    u = [(xi - mx) * (yi - a - b * xi) for xi, yi in zip(x, y)]
    s = sum(v * v for v in u)
    for L in range(1, lags + 1):
        w = 1 - L / (lags + 1)
        s += 2 * w * sum(u[t] * u[t - L] for t in range(L, n))
    sxx = sum((xi - mx) ** 2 for xi in x)
    return math.sqrt(s) / sxx


def p_unilateral(t):
    return 0.5 * math.erfc(t / math.sqrt(2))


# ---------------- residuais do C2 ----------------

def residuais(d):
    """{dia_unix: e} às 00h UTC, com o C2 de 24h treinado só com os anos anteriores."""
    from src import previsao
    saida = {}
    for ano in ANOS:
        ini, fim = calendar.timegm((ano, 1, 1, 0, 0, 0)), calendar.timegm((ano + 1, 1, 1, 0, 0, 0))
        saz = previsao.sazonal(d, ini)
        m = previsao.Modelo("24h", "C2").treinar(d, ini, saz)
        i = bisect.bisect_left(d.ts, ini)
        while i < len(d.ts) and d.ts[i] < fim:
            if d.ts[i] % 86400 == 0 and i + 25 < len(d.ts):
                r = previsao.indicadores(d, i, "24h", saz, "C2")
                if r is not None:
                    prev = sum(a * b for a, b in zip(m.w, r[0]))
                    saida[d.ts[i]] = math.log(d.rv(i + 1, i + 25)) - prev
            i += 1
        print(f"residuais {ano}: ok")
    return saida


def avaliar(e, z):
    dias = sorted(set(e) & set(z))
    x, y = [z[t] for t in dias], [e[t] for t in dias]
    a, b = ols(x, y)
    se = newey_west_b(x, y, a, b)
    t = b / se if se else 0.0
    oos = {}
    for ano in ANOS[1:]:
        ini = calendar.timegm((ano, 1, 1, 0, 0, 0))
        fim = calendar.timegm((ano + 1, 1, 1, 0, 0, 0))
        tr = [t_ for t_ in dias if t_ < ini]
        te = [t_ for t_ in dias if ini <= t_ < fim]
        if len(tr) < 200 or len(te) < 100:
            continue
        a1, b1 = ols([z[k] for k in tr], [e[k] for k in tr])
        a0 = sum(e[k] for k in tr) / len(tr)
        mse1 = sum((e[k] - a1 - b1 * z[k]) ** 2 for k in te) / len(te)
        mse0 = sum((e[k] - a0) ** 2 for k in te) / len(te)
        oos[str(ano)] = {"dias": len(te), "reducao_erro": round(1 - mse1 / mse0, 4)}
    anos_ok = sum(1 for v in oos.values() if v["reducao_erro"] > 0)
    p = p_unilateral(t)
    return {"dias": len(dias), "a": round(a, 4), "b": round(b, 4), "erro_b": round(se, 4), "t": round(t, 2),
            "p_unilateral": round(p, 4), "fora_da_amostra": oos, "anos_com_ganho": anos_ok,
            "sinal_de_vida": bool(b > 0 and p < 0.05 and anos_ok >= 3)}


def main():
    from src import previsao
    d = previsao.Dados()
    dados = baixar(d.ts[-1] // 86400 * 86400)
    res = avaliar(residuais(d), anomalia(dados))
    saida = {"gerado_em": historico.iso(time.time()), "pre_registro": "docs/sinal-do-satoshi.md, seção 23",
             "no_sinal": False, **res}
    (historico.raiz() / "mesa").mkdir(parents=True, exist_ok=True)
    (historico.raiz() / "mesa" / "teste_gdelt.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1) + "\n",
                                                                     encoding="utf-8")
    print(json.dumps(saida, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
