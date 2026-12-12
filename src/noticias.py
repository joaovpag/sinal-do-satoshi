"""Mesa do Satoshi, semana 2: coleta de notícias por RSS/Atom, sem chave e sem IA.

Regras em docs/sinal-do-satoshi.md, seção 23 ("Coleta de notícias — regras").
Nada daqui entra no sinal, no nível ou no risco.

Rodar:  python -m src.noticias            (uma rodada de coleta)
        python -m src.noticias --checar   (critério de pronto: buracos > 2h nos últimos 7 dias)
"""
import csv
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from src.historico import CAMPOS_FALHA, raiz
from src.rede import UA

# (nome, url, primária?)
FONTES = [
    ("coindesk", "https://www.coindesk.com/arc/outboundfeeds/rss/", True),
    ("cointelegraph", "https://cointelegraph.com/rss/tag/bitcoin", True),
    ("decrypt", "https://decrypt.co/feed", True),
    ("fed", "https://www.federalreserve.gov/feeds/press_monetary.xml", True),
    ("sec", "https://www.sec.gov/news/pressreleases.rss", True),
    ("bitcoinmagazine", "https://bitcoinmagazine.com/feed", False),
    ("theblock", "https://www.theblock.co/rss.xml", False),
]

TIMEOUT = 10
TENTATIVAS = 2
JACCARD_MIN = 0.6
JANELA_CLUSTER_H = 12
RESUMO_MAX = 300
MIN_PRIMARIAS = 2

CAMPOS_SAUDE = ["ts", "fonte", "primaria", "ok", "itens", "novos", "ms", "erro"]


# ---------- rede ----------

def _cabecalho(fonte):
    ua = UA
    contato = os.environ.get("SEC_CONTATO", "").strip()
    if fonte == "sec" and contato:
        ua = f"sinal-do-satoshi {contato}"  # a SEC pede nome + contato
    return {"User-Agent": ua, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"}


def baixar(fonte, url):
    ultimo = "sem resposta"
    for i in range(TENTATIVAS):
        try:
            req = urllib.request.Request(url, headers=_cabecalho(fonte))
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            ultimo = f"HTTP {e.code}"
            if e.code != 429 and e.code < 500:
                break
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            ultimo = f"{type(e).__name__}: {e}"
        if i + 1 < TENTATIVAS:
            time.sleep(2)
    raise RuntimeError(ultimo)


# ---------- leitura do feed ----------

def _local(tag):
    return tag.rsplit("}", 1)[-1].lower()


def _filho(el, *nomes):
    for c in el:
        if _local(c.tag) in nomes:
            return c
    return None


def _texto(el, *nomes):
    c = _filho(el, *nomes)
    return (c.text or "").strip() if c is not None and c.text else ""


def limpar_html(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def ler_data(s):
    """Data do feed (RFC 822 ou ISO 8601) em UTC, ou None."""
    s = (s or "").strip()
    if not s:
        return None
    try:
        dt = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def ler_feed(conteudo):
    """RSS 2.0, RSS 1.0 (RDF) ou Atom -> lista de {titulo, url, resumo, publicado}."""
    raiz_xml = ET.fromstring(conteudo)
    itens = [e for e in raiz_xml.iter() if _local(e.tag) in ("item", "entry")]
    saida = []
    for it in itens:
        titulo = limpar_html(_texto(it, "title"))
        url = ""
        link = _filho(it, "link")
        if link is not None:
            url = (link.get("href") or link.text or "").strip()
            if link.get("href"):  # Atom: prefere rel="alternate"
                for c in it:
                    if _local(c.tag) == "link" and c.get("rel", "alternate") == "alternate" and c.get("href"):
                        url = c.get("href").strip()
                        break
        if not url:
            guid = _texto(it, "guid", "id")
            url = guid if guid.startswith("http") else ""
        if not titulo or not url:
            continue
        resumo = limpar_html(_texto(it, "description", "summary", "content"))
        data = ler_data(_texto(it, "pubdate", "published", "updated", "date"))
        saida.append({"titulo": titulo, "url": url, "resumo": resumo, "publicado": data})
    return saida


# ---------- mesma notícia ----------

def url_canonica(url):
    p = urllib.parse.urlsplit(url.strip())
    query = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
             if not k.lower().startswith("utm_")]
    caminho = p.path.rstrip("/") or "/"
    return urllib.parse.urlunsplit((p.scheme.lower() or "https", p.netloc.lower(), caminho,
                                    urllib.parse.urlencode(query), ""))


def id_item(url):
    return hashlib.sha1(url_canonica(url).encode()).hexdigest()[:16]


def palavras(titulo):
    return {w for w in re.findall(r"[a-z0-9$%]+", titulo.lower()) if len(w) > 1}


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# ---------- log ----------

def _pasta():
    return raiz() / "mesa"


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _arquivo_mes(dt):
    return _pasta() / "raw" / f"{dt.year}-{dt.month:02d}.jsonl"


def ler_log(agora, meses=2):
    """Linhas do log do mês atual e do anterior."""
    linhas = []
    dt = agora.replace(day=1)
    arquivos = []
    for _ in range(meses):
        arquivos.append(_arquivo_mes(dt))
        dt = (dt - timedelta(days=1)).replace(day=1)
    for arq in reversed(arquivos):
        if arq.exists():
            with open(arq, encoding="utf-8") as f:
                linhas += [json.loads(l) for l in f if l.strip()]
    return linhas


def _anexar_csv(arquivo, campos, linhas):
    novo = not arquivo.exists()
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with open(arquivo, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        if novo:
            w.writeheader()
        w.writerows(linhas)


def agrupar(novos, log, agora):
    """Dá item_id, cluster_id e n_fontes a cada item novo. Devolve só os que ainda não estavam no log."""
    vistos = {l["item_id"] for l in log}
    limite = _iso(agora - timedelta(hours=JANELA_CLUSTER_H))
    recentes = [dict(l, _p=palavras(l["titulo"])) for l in log if l["fetched_at_utc"] >= limite]
    saida = []
    for it in novos:
        iid = id_item(it["url"])
        if iid in vistos:
            continue
        vistos.add(iid)
        p = palavras(it["titulo"])
        pub = it["publicado"]
        melhor, nota = None, 0.0
        for r in recentes:
            if pub and r.get("published_at_utc"):
                outra = datetime.fromisoformat(r["published_at_utc"].replace("Z", "+00:00"))
                if abs(pub - outra) > timedelta(hours=JANELA_CLUSTER_H):
                    continue  # títulos repetidos de datas diferentes (ex.: "FOMC statement") não são a mesma história
            j = jaccard(p, r["_p"])
            if j >= JACCARD_MIN and j > nota:
                melhor, nota = r, j
        cluster = melhor["cluster_id"] if melhor else iid
        fontes = {r["fonte"] for r in recentes if r["cluster_id"] == cluster} | {it["fonte"]}
        linha = {
            "item_id": iid,
            "cluster_id": cluster,
            "n_fontes": len(fontes),
            "fonte": it["fonte"],
            "url": it["url"],
            "titulo": it["titulo"][:300],
            "resumo": it["resumo"][:RESUMO_MAX],
            "published_at_utc": _iso(pub) if pub else None,
            "fetched_at_utc": _iso(agora),
            "lag_min": round((agora - pub).total_seconds() / 60, 1) if pub else None,
        }
        saida.append(linha)
        recentes.append(dict(linha, _p=p))
    return saida


def rodar(agora=None, baixar_fn=baixar):
    agora = (agora or datetime.now(timezone.utc)).replace(microsecond=0)
    log = ler_log(agora)
    saude, falhas, todos_novos = [], [], []
    primarias_ok = 0
    for nome, url, primaria in FONTES:
        t0 = time.monotonic()
        try:
            itens = ler_feed(baixar_fn(nome, url))
            if not itens:
                raise RuntimeError("feed sem itens")
        except Exception as e:  # noqa: BLE001 — qualquer falha da fonte vira registro, nunca derruba a rodada
            erro = str(e)[:300]
            saude.append({"ts": _iso(agora), "fonte": nome, "primaria": int(primaria), "ok": 0, "itens": 0,
                          "novos": 0, "ms": int((time.monotonic() - t0) * 1000), "erro": erro})
            falhas.append({"ts": _iso(agora), "fonte": nome, "tipo": "noticias", "erro": erro})
            continue
        primarias_ok += int(primaria)
        for it in itens:
            it["fonte"] = nome
        novos = agrupar(itens, log + todos_novos, agora)
        todos_novos += novos
        saude.append({"ts": _iso(agora), "fonte": nome, "primaria": int(primaria), "ok": 1, "itens": len(itens),
                      "novos": len(novos), "ms": int((time.monotonic() - t0) * 1000), "erro": ""})

    if todos_novos:
        arq = _arquivo_mes(agora)
        arq.parent.mkdir(parents=True, exist_ok=True)
        with open(arq, "a", encoding="utf-8") as f:
            for l in todos_novos:
                f.write(json.dumps(l, ensure_ascii=False) + "\n")
    _anexar_csv(_pasta() / "saude_fontes.csv", CAMPOS_SAUDE, saude)
    if falhas:
        _anexar_csv(_pasta() / "falhas.csv", CAMPOS_FALHA, falhas)

    status = {
        "ts": _iso(agora),
        "status": "ok" if primarias_ok >= MIN_PRIMARIAS else "sem_dados",
        "texto": None if primarias_ok >= MIN_PRIMARIAS else "sem dados de notícias",
        "primarias_ok": primarias_ok,
        "primarias_total": sum(1 for f in FONTES if f[2]),
        "fontes_fora_do_ar": [s["fonte"] for s in saude if not s["ok"]],
        "novos": len(todos_novos),
    }
    with open(_pasta() / "noticias_status.json", "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=1)
    return status


def checar(agora=None, dias=7, buraco_h=2):
    """Maior intervalo entre rodadas nos últimos `dias` (critério de pronto da semana 2)."""
    agora = agora or datetime.now(timezone.utc)
    arq = _pasta() / "saude_fontes.csv"
    if not arq.exists():
        return {"pronto": False, "motivo": "sem saude_fontes.csv"}
    with open(arq, newline="", encoding="utf-8") as f:
        horas = sorted({r["ts"] for r in csv.DictReader(f)})
    inicio = agora - timedelta(days=dias)
    pontos = [datetime.fromisoformat(h.replace("Z", "+00:00")) for h in horas]
    pontos = [p for p in pontos if p >= inicio]
    if not pontos or pontos[0] - inicio > timedelta(hours=buraco_h):
        return {"pronto": False, "motivo": f"menos de {dias} dias de registro", "rodadas": len(pontos)}
    pontos.append(agora)
    maior = max((b - a for a, b in zip(pontos, pontos[1:])), default=timedelta(0))
    return {"pronto": maior <= timedelta(hours=buraco_h), "maior_buraco_h": round(maior.total_seconds() / 3600, 2),
            "rodadas": len(pontos) - 1}


if __name__ == "__main__":
    if "--checar" in sys.argv:
        print(json.dumps(checar(), ensure_ascii=False))
    else:
        print(json.dumps(rodar(), ensure_ascii=False))
