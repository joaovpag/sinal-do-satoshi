"""Backtest walk-forward do placar por família (etapa 3).

Para cada ano de teste, a confiança de cada tipo de sinal é medida SÓ com o que já tinha
acontecido antes daquele ano. Depois conferimos se, no ano seguinte, o sinal acertou tanto
quanto prometeu. Só os níveis que se confirmaram fora da amostra são liberados para uso ao vivo.

Definição de acerto (docs/sinal-do-satoshi.md, seção 5, foco em quedas):
- VENDE acerta se o preço cair pelo menos X% em algum momento dentro do horizonte.
- COMPRA acerta se NÃO houver queda de X% no horizonte E o preço terminar acima do de entrada.

Uso: DATA_DIR=dados python -m src.backtest   (grava dados/calibracao.json)
"""
import calendar
import csv
import json
import time
from collections import deque

import os

from src import diarios, historico, modelo

PASSO_H = 4                 # avalia a cada 4 horas
INICIO_UNIX = 1559347200    # 01/06/2019: funding da Deribit já tem 1 mês de histórico
PRIMEIRO_ANO_TESTE = 2021   # 2019-2020 só servem para a primeira calibração
MIN_INDEPENDENTES = 30      # janelas sem sobreposição para confiar numa taxa (calibração)
MIN_INDEP_VALIDACAO = 20    # idem, para validar um nível fora da amostra


def _ler_pasta(pasta):
    linhas = []
    for arq in historico.arquivos(pasta):
        with open(arq, newline="") as f:
            linhas.extend(csv.DictReader(f))
    return linhas


def carregar_precos():
    """Velas de 1h em grade contínua. Horas sem negociação repetem o último fechamento."""
    velas = {int(r["ts_unix"]): r for r in _ler_pasta("preco_1h")}
    ts0, ts1 = min(velas), max(velas)
    ts, fech, minimas = [], [], []
    ultimo = None
    for t in range(ts0, ts1 + 1, 3600):
        v = velas.get(t)
        if v:
            ultimo = float(v["close"])
            minimas.append(float(v["low"]))
        else:
            minimas.append(ultimo)
        ts.append(t)
        fech.append(ultimo)
    return ts, fech, minimas


def carregar_funding():
    """Funding de 8h da Deribit por hora: histórico baixado + coletas de 15 min depois dele."""
    por_hora = {}
    for r in _ler_pasta("funding_hist/deribit"):
        por_hora[int(r["ts_unix"]) // 3600 * 3600] = float(r["funding_8h"])
    for r in _ler_pasta("derivativos"):
        if r["fonte"] == "deribit" and r["funding_8h"] not in ("", None):
            por_hora.setdefault(int(r["ts_unix"]) // 3600 * 3600, float(r["funding_8h"]))
    return por_hora


def funding_24h(por_hora, t):
    vals = [por_hora[h] for h in range(t - 23 * 3600, t + 1, 3600) if h in por_hora]
    return sum(vals) / len(vals) if len(vals) >= 12 else None


def _min_a_frente(minimas, h):
    """menor mínima nas h horas seguintes (exclui a hora atual)."""
    n = len(minimas)
    saida = [None] * n
    dq = deque()
    for i in range(n - 1, -1, -1):
        # janela (i, i+h]
        j = i + 1
        if j < n:
            while dq and minimas[dq[-1]] >= minimas[j]:
                dq.pop()
            dq.append(j)
        while dq and dq[0] > i + h:
            dq.popleft()
        if i + h < n and dq:
            saida[i] = minimas[dq[0]]
    return saida


def _ano(t):
    return time.gmtime(t).tm_year


def notas_em(serie, i, h, t, fund, dia):
    f24 = funding_24h(fund, t)
    notas = {"tecnico": modelo.nota_tecnica(serie, i, h), "derivativos": modelo.nota_derivativos(f24)}
    if dia is not None:
        notas["onchain"] = modelo.nota_onchain(dia.em("onchain", t))
        notas["macro"] = modelo.nota_macro(dia.em("macro", t))
        notas["sentimento"] = modelo.nota_sentimento(dia.em("sentimento", t))
    return notas, f24


def amostras(versao=None):
    versao = versao or modelo.VERSAO
    ts, fech, minimas = carregar_precos()
    serie = modelo.Serie(fech)
    fund = carregar_funding()
    dia = diarios.Diarios() if versao != "A1" else None
    idx0 = next(i for i, t in enumerate(ts) if t >= INICIO_UNIX)
    saida = []
    for nome, cfg in modelo.HORIZONTES.items():
        h = cfg["h"]
        minfut = _min_a_frente(minimas, h)
        for i in range(idx0, len(ts) - h, PASSO_H):
            notas, f24 = notas_em(serie, i, nome, ts[i], fund, dia)
            acao, nota, _, faltando = modelo.decidir(nome, notas, f24, versao)
            caiu = minfut[i] <= fech[i] * (1 - cfg["queda"])
            subiu = fech[i + h] > fech[i]
            saida.append({
                "h": nome, "t": ts[i], "fim": ts[i + h], "acao": acao, "nota": nota,
                "faixa": modelo.faixa(nota) if nota is not None else None,
                "nivel_max": modelo.nivel_maximo(nome, faltando, versao),
                "caiu": caiu, "sobe_sem_queda": (not caiu) and subiu,
                "acerto": caiu if acao == "VENDE" else (not caiu and subiu),
                "ret": fech[i + PASSO_H] / fech[i] - 1 if i + PASSO_H < len(fech) else 0.0,
            })
    return saida


def _independentes(n, horizonte):
    return n * PASSO_H / modelo.HORIZONTES[horizonte]["h"]


def tabela(amostras_):
    """Taxa de acerto por (horizonte, ação, faixa de força)."""
    tab = {}
    for a in amostras_:
        if a["acao"] == "SEGURA" or a["faixa"] is None:
            continue
        k = (a["h"], a["acao"], a["faixa"])
        n, ok = tab.get(k, (0, 0))
        tab[k] = (n + 1, ok + a["acerto"])
    return tab


def nivel_calibrado(tab, h, acao, fx, nivel_max=5):
    n, ok = tab.get((h, acao, fx), (0, 0))
    if _independentes(n, h) < MIN_INDEPENDENTES:
        return 1
    return min(modelo.nivel_de(ok / n), nivel_max)


def walk_forward(amostras_):
    """Calibra com o passado e mede no ano seguinte. Devolve as amostras de teste com o nível prometido."""
    anos = sorted({_ano(a["t"]) for a in amostras_ if _ano(a["t"]) >= PRIMEIRO_ANO_TESTE})
    teste = []
    for ano in anos:
        inicio = calendar.timegm((ano, 1, 1, 0, 0, 0))
        passado = [a for a in amostras_ if a["fim"] < inicio]  # rótulo já conhecido no início do ano
        tab = tabela(passado)
        for a in amostras_:
            if _ano(a["t"]) != ano:
                continue
            nivel = 1
            if a["acao"] != "SEGURA" and a["faixa"] is not None:
                nivel = nivel_calibrado(tab, a["h"], a["acao"], a["faixa"], a["nivel_max"])
            teste.append({**a, "nivel": nivel})
    return teste


def placar(teste):
    """Acerto real fora da amostra por (horizonte, ação, nível prometido)."""
    res = {}
    for a in teste:
        if a["acao"] == "SEGURA" or a["nivel"] < 2:
            continue
        k = f'{a["h"]}|{a["acao"]}|{a["nivel"]}'
        n, ok = res.get(k, (0, 0))
        res[k] = (n + 1, ok + a["acerto"])
    saida = {}
    for k, (n, ok) in sorted(res.items()):
        h, acao, nivel = k.split("|")
        saida[k] = {"horizonte": h, "acao": acao, "nivel": int(nivel), "amostras": n,
                    "independentes": round(_independentes(n, h), 1), "acerto": round(ok / n, 3)}
    return saida


def tetos(placar_, base_):
    """Maior nível que se confirmou fora da amostra, por horizonte e ação. Nível 1 = nada liberado.

    Para liberar, o nível precisa (1) acertar dentro da faixa prometida, (2) ter janelas
    independentes suficientes e (3) acertar mais do que o chute "sempre a mesma coisa".
    """
    faixa_min = {nivel: minimo for minimo, nivel in modelo.NIVEIS}
    teto = {h: {"COMPRA": 1, "VENDE": 1} for h in modelo.HORIZONTES}
    for p in placar_.values():
        chute = base_[p["horizonte"]]["chance_de_queda" if p["acao"] == "VENDE" else "chance_sem_queda_e_sobe"]
        if (p["independentes"] >= MIN_INDEP_VALIDACAO and p["acerto"] >= faixa_min[p["nivel"]]
                and p["acerto"] > chute):
            atual = teto[p["horizonte"]][p["acao"]]
            teto[p["horizonte"]][p["acao"]] = max(atual, p["nivel"])
    return teto


def base(amostras_):
    """Taxas "de graça": quanto acertaria quem chutasse sempre a mesma coisa."""
    saida = {}
    for h in modelo.HORIZONTES:
        xs = [a for a in amostras_ if a["h"] == h and _ano(a["t"]) >= PRIMEIRO_ANO_TESTE]
        quedas = sum(a["caiu"] for a in xs)
        saida[h] = {"queda_X_pct": round(modelo.HORIZONTES[h]["queda"] * 100),
                    "chance_de_queda": round(quedas / len(xs), 3),
                    "chance_sem_queda_e_sobe": round(sum(a["sobe_sem_queda"] for a in xs) / len(xs), 3)}
    return saida


def risco(teste):
    """Chance real (fora da amostra) de queda de X% no horizonte, conforme o que o modelo dizia."""
    saida = {}
    for h in modelo.HORIZONTES:
        saida[h] = {}
        for acao in ("COMPRA", "SEGURA", "VENDE"):
            xs = [a for a in teste if a["h"] == h and a["acao"] == acao]
            if xs:
                saida[h][acao] = {"chance_de_queda": round(sum(a["caiu"] for a in xs) / len(xs), 3),
                                  "independentes": round(_independentes(len(xs), h), 1)}
    return saida


def estrategia(teste):
    """Fica em BTC, mas vai para dólar quando o médio prazo diz VENDE com nível liberado (>=2)."""
    xs = sorted((a for a in teste if a["h"] == "medio"), key=lambda a: a["t"])
    def rodar(fora):
        v = pico = 1.0
        pior = 0.0
        for a in xs:
            if not fora(a):
                v *= 1 + a["ret"]
            pico = max(pico, v)
            pior = min(pior, v / pico - 1)
        return round(v, 3), round(pior, 3)
    bh = rodar(lambda a: False)
    st = rodar(lambda a: a["acao"] == "VENDE" and a["nivel"] >= 2)
    return {"periodo_inicio": historico.iso(xs[0]["t"]), "periodo_fim": historico.iso(xs[-1]["t"]),
            "comprar_e_segurar": {"multiplicador": bh[0], "pior_queda": bh[1]},
            "seguindo_vende_medio": {"multiplicador": st[0], "pior_queda": st[1]}}


def desatualizada(dias=7):
    arq = historico.raiz() / "calibracao.json"
    try:
        calib = json.loads(arq.read_text())
        gerado = calib["gerado_em"]
    except (FileNotFoundError, KeyError, json.JSONDecodeError):
        return True
    if "b1" not in calib or "c2" not in calib or "d1" not in calib:
        return True
    if calib.get("versao_modelo") != modelo.VERSAO:
        # só troca de modelo quando todas as famílias diárias já tiverem histórico
        return all(historico.arquivos(p) for p in ("onchain", "macro", "sentimento"))
    return time.time() - calendar.timegm(time.strptime(gerado, "%Y-%m-%dT%H:%M:%SZ")) > dias * 86400


def main(versao=None, gravar=True):
    versao = versao or os.environ.get("MODELO") or modelo.VERSAO
    inicio = time.time()
    todas = amostras(versao)
    teste = walk_forward(todas)
    plac = placar(teste)
    base_ = base(todas)
    tab_final = tabela(todas)
    calib = {
        "gerado_em": historico.iso(time.time()),
        "versao_modelo": versao,
        "descricao": "Placar por família, walk-forward anual desde 2021",
        "tabela": {f"{h}|{a}|{fx}": {"amostras": n, "independentes": round(_independentes(n, h), 1),
                                      "acerto": round(ok / n, 3)}
                   for (h, a, fx), (n, ok) in sorted(tab_final.items())},
        "placar_fora_da_amostra": plac,
        "teto": tetos(plac, base_),
        "base": base_,
        "risco": risco(teste),
        "estrategia": estrategia(teste),
    }
    if gravar:
        try:
            from src import probabilidade
            calib["b1"] = probabilidade.treinar_final()
        except Exception as e:
            historico.registrar_falha("b1", "treino", e, int(time.time()))
        try:
            from src import sinais_d1
            calib["d1"] = sinais_d1.avaliar()
        except Exception as e:
            historico.registrar_falha("d1", "avaliar", e, int(time.time()))
        try:
            from src import previsao
            calib["c2"] = previsao.treinar_final()
        except Exception as e:  # sem C2, o risco de queda volta para o B1 / tabela do A1
            historico.registrar_falha("c2", "treino", e, int(time.time()))
        arq = historico.raiz() / "calibracao.json"
        arq.write_text(json.dumps(calib, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: calib[k] for k in ("placar_fora_da_amostra", "teto", "base", "risco", "estrategia")},
                     ensure_ascii=False, indent=1))
    print(f"modelo {versao}: {len(todas)} amostras em {time.time() - inicio:.0f}s")
    return calib


if __name__ == "__main__":
    main()
