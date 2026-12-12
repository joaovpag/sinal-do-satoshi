"""Mesa do Satoshi, parte 1: calendário de eventos macro agendados (seção 23).

CPI, payroll e decisões do Fed (FOMC) costumam aumentar a volatilidade do BTC na hora do anúncio.
É CONTEXTO: nada daqui entra no sinal, no nível ou no risco calculado.

As datas ficam em config/calendario_macro.json (UTC). Brasília é UTC-3 o ano todo.
"""
import calendar
import json
import time
from pathlib import Path

from src import historico

ARQ = Path(__file__).resolve().parent.parent / "config" / "calendario_macro.json"
BRT = -3 * 3600
AVISO_ANTES_MIN = 75      # push quando faltar até ~1h (folga para atraso da coleta)
JANELA_PAGINA_H = 14 * 24  # a página mostra o próximo evento dos próximos 14 dias
JANELA_WIDGET_H = 24       # o widget só mostra se for nas próximas 24h
DEPOIS_H = 2               # depois do anúncio, a linha fica 2h como "saiu há pouco"
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
CONTEXTO = "Contexto: não entra no sinal."


def _ts(iso):
    return calendar.timegm(time.strptime(iso, "%Y-%m-%dT%H:%MZ"))


def carregar(arq=None):
    j = json.loads(Path(arq or ARQ).read_text())
    evs = [{**e, "ts": _ts(e["utc"])} for e in j["eventos"]]
    valido = calendar.timegm(time.strptime(j["valido_ate"], "%Y-%m-%d")) + 86400
    return sorted(evs, key=lambda e: e["ts"]), valido


def quando(ts, agora):
    """'hoje às 10:30', 'amanhã às 10:30' ou 'qua 13/01 às 10:30' (horário de Brasília)."""
    g, h = time.gmtime(ts + BRT), time.gmtime(agora + BRT)
    hora = time.strftime("%H:%M", g)
    dias = (calendar.timegm(g[:3] + (0, 0, 0)) - calendar.timegm(h[:3] + (0, 0, 0))) // 86400
    if dias == 0:
        return f"hoje às {hora}"
    if dias == 1:
        return f"amanhã às {hora}"
    return f"{DIAS[g.tm_wday]} {time.strftime('%d/%m', g)} às {hora}"


def montar(agora, arq=None):
    """Campo `mesa` do signal.json."""
    evs, valido = carregar(arq)
    saida = {"no_sinal": False, "aviso": CONTEXTO, "evento": None, "linha": None, "linha_widget": None,
             "calendario_ok": agora < valido}
    if agora >= valido:
        saida["linha"] = "📅 Calendário macro desatualizado: atualizar config/calendario_macro.json."
        return saida
    recente = [e for e in evs if 0 <= agora - e["ts"] <= DEPOIS_H * 3600]
    proximos = [e for e in evs if 0 < e["ts"] - agora <= JANELA_PAGINA_H * 3600]
    if recente:
        e = recente[-1]
        minutos = (agora - e["ts"]) // 60
        saida["evento"] = {"id": e["id"], "tipo": e["tipo"], "nome": e["nome"], "utc": e["utc"], "em_min": -minutos}
        saida["linha"] = (f"📅 {e['nome']} saiu há {minutos} min. A volatilidade costuma ficar alta "
                          f"nas horas seguintes.")
        saida["linha_widget"] = f"📅 {e['nome'].split(' (')[0]} saiu agora"
        return saida
    if proximos:
        e = proximos[0]
        em_min = (e["ts"] - agora) // 60
        q = quando(e["ts"], agora)
        saida["evento"] = {"id": e["id"], "tipo": e["tipo"], "nome": e["nome"], "utc": e["utc"], "em_min": em_min}
        saida["linha"] = f"📅 {e['nome']}: {q} (Brasília). Costuma aumentar a volatilidade na hora do anúncio."
        if em_min <= JANELA_WIDGET_H * 60:
            saida["linha_widget"] = f"📅 {e['nome'].split(' (')[0]} {q}"
    return saida


# ---------------- push ----------------

def _estado_arq():
    return historico.raiz() / "mesa_estado.json"


def alertas(mesa, agora):
    """[(titulo, texto, prioridade)]: um aviso ~1h antes de cada evento."""
    ev = (mesa or {}).get("evento")
    if not ev or not (0 < ev["em_min"] <= AVISO_ANTES_MIN):
        return []
    try:
        est = json.loads(_estado_arq().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        est = {}
    avisados = est.get("avisados", [])
    if ev["id"] in avisados:
        return []
    est["avisados"] = (avisados + [ev["id"]])[-20:]
    arq = _estado_arq()
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(est, indent=1) + "\n")
    hora = time.strftime("%H:%M", time.gmtime(_ts(ev["utc"]) + BRT))
    return [(f"📅 Em {ev['em_min']} min: {ev['nome']}",
             f"Sai às {hora} (Brasília). Em anúncios assim, o BTC costuma oscilar mais na hora. {CONTEXTO}", 4)]


def linha_resumo(mesa):
    """Frase extra para o resumo das 8h, se houver evento nas próximas 24h."""
    ev = (mesa or {}).get("evento")
    if ev and 0 < ev["em_min"] <= 24 * 60:
        return f"📅 {ev['nome']} {quando(_ts(ev['utc']), _ts(ev['utc']) - ev['em_min'] * 60)} (Brasília)."
    return None
