"""Monta o signal.json com o sinal calibrado (src/ao_vivo.py)."""
import json

from src import ao_vivo, historico


def _num(x):
    return None if x in (None, "") else float(x)


def montar(agora, status_preco, linhas_deriv, erros_deriv, duracao_s):
    velas = historico.ler_desde("preco_15m", agora - 26 * 3600)
    preco = variacao = ultima = fonte_preco = None
    if velas:
        v = velas[-1]
        preco, ultima, fonte_preco = _num(v["close"]), v["ts"], v["fonte"]
        alvo = int(v["ts_unix"]) - 86400
        antiga = next((x for x in velas if int(x["ts_unix"]) >= alvo), None)
        if antiga and int(antiga["ts_unix"]) <= alvo + 900:
            variacao = round((preco / _num(antiga["close"]) - 1) * 100, 2)

    deriv = {l["fonte"]: {"funding_8h": l["funding_8h"], "oi_btc": l["oi_btc"], "oi_usd": l["oi_usd"]}
             for l in linhas_deriv}
    fundings = [l["funding_8h"] for l in linhas_deriv]
    atraso_min = round((agora - historico.ultimo_ts("preco_15m")) / 60) if velas else None

    fora = sorted(set(erros_deriv) | {e.split(":")[0] for s in status_preco.values() for e in s["erros"]})
    prev = _previsao(agora)
    sinais, placar, _ = ao_vivo.calcular(agora, prev)
    return {
        "versao": "0.2-placar",
        "status": "calibrado" if placar else "sem_calibracao",
        "atualizado_em": historico.iso(agora),
        "preco_usd": preco,
        "preco_fonte": fonte_preco,
        "ultima_vela_15m": ultima,
        "atraso_dados_min": atraso_min,
        "variacao_24h_pct": variacao,
        "regime": None,
        "sinais": sinais,
        "widget": ao_vivo.resumo_widget(sinais, prev),  # recebe o sinal D1 em coletar.py
        "previsao": prev,
        "placar_previsao": _placar_prev(agora),
        "derivativos": {
            "por_fonte": deriv,
            "funding_8h_medio": round(sum(fundings) / len(fundings), 8) if fundings else None,
            "oi_btc_total": round(sum(l["oi_btc"] or 0 for l in linhas_deriv), 2) if linhas_deriv else None,
        },
        "placar": placar,
        "contexto": ao_vivo.contexto(agora),
        "acumulacao": _acumulacao(agora),
        "sinais_d1": _d1(agora),
        "fontes_fora_do_ar": fora,
        "execucao": {"duracao_s": round(duracao_s, 1),
                     "velas_novas": {k: s["novas"] for k, s in status_preco.items()}},
    }


def salvar(dados):
    arquivo = historico.raiz() / "signal.json"
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n")


def ler():
    try:
        return json.loads((historico.raiz() / "signal.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _acumulacao(agora):
    try:
        from src import acumulacao
        return acumulacao.contexto_ao_vivo(agora)
    except Exception as e:
        historico.registrar_falha("acumulacao", "contexto", e, agora)
        return None


def _previsao(agora):
    calib = ao_vivo._calibracao()
    if not calib or "c2" not in calib:
        return None
    try:
        from src import previsao
        return previsao.prever_ao_vivo(calib["c2"], agora)
    except Exception as e:
        historico.registrar_falha("previsao", "ao_vivo", e, agora)
        return None


def _placar_prev(agora):
    try:
        from src import previsao
        return previsao.placar_ao_vivo(agora)
    except Exception as e:
        historico.registrar_falha("previsao", "placar", e, agora)
        return None


def _d1(agora):
    calib = ao_vivo._calibracao()
    if not calib or "d1" not in calib:
        return None
    try:
        from src import sinais_d1
        return sinais_d1.ao_vivo(agora, calib["d1"])
    except Exception as e:
        historico.registrar_falha("d1", "ao_vivo", e, agora)
        return None
