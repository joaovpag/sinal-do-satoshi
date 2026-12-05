"""Sinal ao vivo: o mesmo placar do backtest, com a confiança limitada ao que foi validado.

Regras (docs/sinal-do-satoshi.md, seções 4 e 15):
- O nível vem da taxa de acerto histórica daquele tipo de sinal (calibracao.json).
- Nenhum nível passa do "teto": o maior nível que se confirmou fora da amostra.
- Nível 1 nunca gera COMPRA ou VENDE: vira SEGURA.
"""
import json

from src import backtest, diarios, historico, modelo, previsao, probabilidade

HORAS_PRECO = 24 * 215  # 200 dias de média longa + folga


def _calibracao():
    try:
        return json.loads((historico.raiz() / "calibracao.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _precos_recentes(agora):
    velas = historico.ler_desde("preco_1h", agora - HORAS_PRECO * 3600)
    if not velas:
        return None, None
    por_ts = {int(v["ts_unix"]): float(v["close"]) for v in velas}
    t0, t1 = min(por_ts), max(por_ts)
    fech, ultimo = [], None
    for t in range(t0, t1 + 3600, 3600):
        ultimo = por_ts.get(t, ultimo)
        fech.append(ultimo)
    return fech, t1


def _funding_24h(agora):
    por_hora = {}
    for r in historico.ler_desde("derivativos", agora - 26 * 3600):
        if r["fonte"] == "deribit" and r["funding_8h"] not in ("", None):
            por_hora.setdefault(int(r["ts_unix"]) // 3600 * 3600, float(r["funding_8h"]))
    if not por_hora:
        return None
    return backtest.funding_24h(por_hora, max(por_hora))


def calcular(agora, prev=None):
    calib = _calibracao()
    fech, ultimo_ts = _precos_recentes(agora)
    if calib is None or fech is None or agora - ultimo_ts > 3 * 3600:
        motivo = "Calibração indisponível" if calib is None else "Preço horário atrasado"
        sinal = {"acao": "SEGURA", "nivel": 1, "motivos": [motivo]}
        return {h: dict(sinal) for h in modelo.HORIZONTES}, None, None

    versao = calib.get("versao_modelo", "A1")
    serie = modelo.Serie(fech)
    f24 = _funding_24h(agora)
    dia = diarios.Diarios() if versao != "A1" else None
    tab = {tuple(k.split("|")[:2]) + (int(k.split("|")[2]),): (v["amostras"], round(v["acerto"] * v["amostras"]))
           for k, v in calib["tabela"].items()}
    p_b1 = {}
    if calib.get("b1") and f24 is not None:
        try:
            p_b1 = probabilidade.prob_queda_ao_vivo(calib["b1"], fech, agora, f24)
        except Exception as e:
            historico.registrar_falha("b1", "ao_vivo", e, agora)
    sinais = {}
    for h, cfg in modelo.HORIZONTES.items():
        notas = {"tecnico": modelo.nota_tecnica(serie, len(fech) - 1, h), "derivativos": modelo.nota_derivativos(f24)}
        if dia is not None:
            notas["onchain"] = modelo.nota_onchain(dia.em("onchain", agora))
            notas["macro"] = modelo.nota_macro(dia.em("macro", agora))
            notas["sentimento"] = modelo.nota_sentimento(dia.em("sentimento", agora))
        acao_modelo, nota, motivos, faltando = modelo.decidir(h, notas, f24, versao)
        nivel, acerto = 1, None
        fx = modelo.faixa(nota) if nota is not None else None
        if acao_modelo != "SEGURA" and fx is not None:
            nivel = backtest.nivel_calibrado(tab, h, acao_modelo, fx, modelo.nivel_maximo(h, faltando, versao))
            nivel = min(nivel, calib["teto"][h][acao_modelo])
            dado = calib["tabela"].get(f"{h}|{acao_modelo}|{fx}")
            acerto = dado["acerto"] if dado else None
        acao = acao_modelo if nivel >= 2 else "SEGURA"
        if acao == "SEGURA" and acao_modelo != "SEGURA":
            motivos = [f"O modelo inclina para {acao_modelo}, mas esse sinal ainda não tem acerto validado"] + motivos
        if faltando:
            motivos = motivos[:2] + ["Sem dados de " + ", ".join(modelo.NOMES_FAMILIA[f] for f in faltando)]
        sinal = {"acao": acao, "nivel": nivel if acao != "SEGURA" else 1, "motivos": motivos[:3],
                 "nota": nota, "inclinacao": acao_modelo,
                 "familias": {f: n for f, n in notas.items() if n is not None}}
        if acao != "SEGURA" and acerto is not None:
            sinal["acerto_historico"] = acerto
        r = calib["risco"][h].get(acao_modelo)
        hc = {"curto": "24h", "medio": "7d"}.get(h)
        qc = previsao.chance(prev, hc) if (prev and hc) else None
        if qc:
            sinal["risco_queda"] = {"queda_pct": qc["queda_pct"], "janela": _janela(h), "chance": qc["chance"],
                                    "normal": qc["normal"], "fonte": "C2 (probabilidade validada fora da amostra)"}
        elif h in p_b1:
            sinal["risco_queda"] = {"queda_pct": round(cfg["queda"] * 100), "janela": _janela(h),
                                    "chance": p_b1[h], "normal": calib["b1"]["normal"][h],
                                    "fonte": "B1 (probabilidade calibrada, validada fora da amostra)"}
            if p_b1[h] > probabilidade.FAIXA_VALIDADA:
                sinal["risco_queda"]["acima_da_faixa_validada"] = True
        elif r and r["independentes"] >= 10:
            sinal["risco_queda"] = {"queda_pct": round(cfg["queda"] * 100), "janela": _janela(h),
                                    "chance": r["chance_de_queda"],
                                    "normal": calib["base"][h]["chance_de_queda"]}
        sinais[h] = sinal
    return sinais, _placar(calib), f24


def contexto(agora):
    """Valores atuais das famílias diárias. Só informação: no modelo A1 (o validado) elas não entram no sinal."""
    try:
        dia = diarios.Diarios()
    except Exception:
        return None
    oc, mc, st = dia.em("onchain", agora), dia.em("macro", agora), dia.em("sentimento", agora)
    def r(x, n=4):
        return None if x is None else round(x, n)
    return {
        "onchain": oc and {"mvrv": r(oc["mvrv"], 3), "fluxo_corretoras_7d_pct": r(oc["fluxo_7d_pct"] and oc["fluxo_7d_pct"] * 100, 2),
                           "nota": modelo.nota_onchain(oc)},
        "macro": mc and {"dolar_28d_pct": r(mc["dolar_28d"] and mc["dolar_28d"] * 100, 2),
                         "juros_10a_28d_pp": r(mc["juros_28d"], 2),
                         "nasdaq_28d_pct": r(mc["nasdaq_28d"] and mc["nasdaq_28d"] * 100, 2),
                         "vix": r(mc["vix"], 1), "nota": modelo.nota_macro(mc)},
        "sentimento": st and {"fear_greed": st["fear_greed"], "nota": modelo.nota_sentimento(st)},
    }


def _janela(h):
    return {"curto": "24h", "medio": "7 dias", "longo": "30 dias"}[h]


def _placar(calib):
    """Resumo para a tela: o que foi validado e quanto acertou fora da amostra."""
    validados = [p for p in calib["placar_fora_da_amostra"].values()
                 if p["nivel"] <= calib["teto"][p["horizonte"]][p["acao"]] and p["nivel"] >= 2]
    return {
        "modelo": calib["versao_modelo"],
        "calibrado_em": calib["gerado_em"],
        "metodo": "walk-forward anual, 2021 até hoje, fora da amostra",
        "validados": validados,
        "teto": calib["teto"],
    }


def resumo_widget(sinais, prev=None):
    """Linha curta para o widget. Com previsão: as chances de queda; sem: o sinal."""
    q24, q4 = previsao.chance(prev, "24h"), previsao.chance(prev, "4h")
    linhas = []
    for h, rot in (("4h", "4h"), ("24h", "24h"), ("7d", "7d")):
        q = previsao.chance(prev, h)
        if q:
            x = q["vezes_o_normal"] or 1
            linhas.append({"texto": f'{rot} · cair {q["queda_pct"]}%: {round(q["chance"] * 100)}% ({round(q["normal"] * 100)}%)',
                           "cor": "vermelho" if x >= 1.5 else "amarelo" if x >= 1.2 else "cinza"})
    if q24:
        alto = q24["vezes_o_normal"] and q24["vezes_o_normal"] >= 1.5
        return {"titulo": f'Queda {q24["queda_pct"]}% em 24h: {round(q24["chance"] * 100)}%',
                "acao": "VENDE" if alto else "SEGURA",
                "risco": (f'4h: cair {q4["queda_pct"]}% = {round(q4["chance"] * 100)}% (normal {round(q4["normal"] * 100)}%)'
                          if q4 else f'normal: {round(q24["normal"] * 100)}%'),
                "linhas": linhas, "legenda": "chance de cair (normal)"}
    return _resumo_sinal(sinais)


def _resumo_sinal(sinais):
    melhor = max(sinais.items(), key=lambda kv: (kv[1]["acao"] != "SEGURA", kv[1]["nivel"], kv[0] == "medio"))
    h, s = melhor
    texto = f'{s["acao"]} {_janela(h)}' + (f' · nível {s["nivel"]}' if s["acao"] != "SEGURA" else "")
    r = s.get("risco_queda")
    risco = None
    if r:
        risco = f'Queda {r["queda_pct"]}%/{r["janela"]}: {round(r["chance"] * 100)}%' + ("+" if r.get("acima_da_faixa_validada") else "")
    return {"titulo": texto, "acao": s["acao"], "risco": risco}
