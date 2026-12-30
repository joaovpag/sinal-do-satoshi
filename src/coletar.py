"""Execução de cada 15 minutos: preço + derivativos + signal.json.

Uso: DATA_DIR=dados python -m src.coletar
"""
import time

from src import alertas, backtest, carteira, historico, sinal
from src.coletores import derivativos, diarios, fluxo, preco


def main():
    inicio = time.time()
    agora = int(inicio)
    status_preco = {}
    for nome in ("15m", "1h", "1d"):
        try:
            status_preco[nome] = preco.atualizar(nome, agora)
        except Exception as e:  # nunca deixar uma parte derrubar a execução inteira
            status_preco[nome] = {"novas": 0, "fonte": None, "erros": [f"preco_{nome}: {e}"]}
            historico.registrar_falha("preco", f"preco_{nome}", e, agora)
        print(f"preço {nome}: {status_preco[nome]}")

    linhas, erros = derivativos.coletar(agora)
    print(f"derivativos: {[l['fonte'] for l in linhas]} ok; erros: {erros}")

    erros_diarios = diarios.atualizar(agora)
    print(f"diários: erros {erros_diarios}")
    erros = {**erros, **erros_diarios}

    erros_fluxo = fluxo.coletar(agora)  # seção 25: só contexto, nunca entra no sinal
    print(f"fluxo: erros {erros_fluxo}")
    erros = {**erros, **erros_fluxo}

    if backtest.desatualizada():
        try:
            backtest.main()
        except Exception as e:  # sem calibração nova, segue com a antiga (ou SEGURA)
            historico.registrar_falha("backtest", "calibracao", e, agora)

    anterior = sinal.ler()
    dados = sinal.montar(agora, status_preco, linhas, erros, time.time() - inicio)
    dados["variacao_1h_pct"] = alertas.variacao_1h(agora)
    try:
        from src import painel
        dados["_agora"] = agora
        dados["painel"] = painel.montar(dados)
        w = dados.get("widget") or {}
        w["linhas"] = [painel.linha_widget(dados["painel"])] + (w.get("linhas") or [])
        w["titulo"] = painel.linha_widget(dados["painel"])["texto"]  # widget antigo também mostra o painel
        dados["widget"] = w
    except Exception as e:
        historico.registrar_falha("painel", "montar", e, agora)
        dados["painel"] = None
    finally:
        dados.pop("_agora", None)
    try:  # Mesa do Satoshi (seção 23): só contexto, nunca entra no sinal
        from src import calendario
        dados["mesa"] = calendario.montar(agora)
        lw = dados["mesa"].get("linha_widget")
        if lw:
            w = dados.get("widget") or {}
            w["linhas"] = (w.get("linhas") or [])[:1] + [{"texto": lw, "cor": "cinza"}] + (w.get("linhas") or [])[1:]
            dados["widget"] = w
    except Exception as e:
        historico.registrar_falha("mesa", "calendario", e, agora)
        dados["mesa"] = None
    try:
        dados["mesa"] = {**(dados["mesa"] or {}), "liquidacoes": fluxo.resumo(agora)}
    except Exception as e:
        historico.registrar_falha("mesa", "liquidacoes", e, agora)
    try:
        dados["carteira"] = carteira.estado(carteira.ler(), dados.get("preco_usd"))
        if dados["carteira"] and dados["carteira"].get("preco_medio"):
            r = dados["carteira"]["posicao_resultado_pct"]
            w = dados.get("widget", {})
            w["posicao"] = {"texto": carteira.resumo(dados["carteira"]), "cor": "verde" if r >= 0 else "vermelho"}
            dados["widget"] = w
    except Exception as e:
        historico.registrar_falha("carteira", "estado", e, agora)
        dados["carteira"] = None
    try:
        dados["alertas"] = alertas.processar(dados, agora, anterior)
    except Exception as e:  # alerta nunca derruba a coleta
        historico.registrar_falha("alertas", "alertas", e, agora)
        dados["alertas"] = []
    try:
        from src import previsao
        previsao.registrar(dados.get("previsao"), agora)
    except Exception as e:
        historico.registrar_falha("previsao", "registro", e, agora)
    sinal.salvar(dados)
    print(f"preço atual: {dados['preco_usd']} | fora do ar: {dados['fontes_fora_do_ar']}")


if __name__ == "__main__":
    main()
