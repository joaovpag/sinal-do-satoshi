# Sinal do Satoshi — instruções para o Claude

Projeto pessoal do João. Fale com ele em português do Brasil, em linguagem simples (ele sabe seguir instruções, mas não é programador).

## Leia antes de mudar algo
- `docs/sinal-do-satoshi.md` — documento base, fonte da verdade. Decisões novas entram aqui antes de virar código.
- `docs/fundacao.md` — etapa atual e roteiro.

## Regras do projeto
- Tudo gratuito. Repositório público; segredos só em GitHub Secrets.
- Prioridade é **evitar quedas**. Na dúvida ou com dados em conflito, o sinal é SEGURA.
- Nunca exibir confiança que não foi medida em backtest. O nível ao vivo nunca passa do `teto` validado fora da amostra (`calibracao.json`); abaixo de nível 2, o sinal é SEGURA. Resultado e regras: `docs/sinal-do-satoshi.md`, seção 15.
- `src/modelo.py` é usado no backtest E ao vivo: mudar regra ali exige rodar `python -m src.backtest` de novo.
- Nunca inventar dado nem repetir dado antigo como novo. Fonte que falha vai para `falhas.csv` e `fontes_fora_do_ar`.
- Só biblioteca padrão do Python, a menos que haja motivo forte.
- A Binance bloqueia servidores dos EUA (onde roda o GitHub Actions). Não usar como fonte.

## Ideias novas (seção 24)
- Antes de propor qualquer sinal, modelo, variante ou regra, leia `docs/hipoteses.csv`. Ideia igual a uma morta, ou a mesma regra com outro parâmetro, não volta sem um motivo novo escrito no documento antes.
- Chame o agente `cetico` antes de pré-registrar. As objeções dele entram no pré-registro como testes.
- Toda ideia ganha a próxima linha do `hipoteses.csv` (H-026, H-027...) **antes** de rodar. Depois do teste, atualize resultado e status. Nunca apague nem renumere uma linha. Ideia morta leva o motivo com número (ex.: "acerto 41% abaixo do chute de 48%"), nunca "não funcionou".
- Indicador novo entra em `tests/test_futuro.py`: calculado no histórico inteiro e sem os últimos 100 dias, tem de dar o mesmo valor.
- Sinal julgado por dias também é olhado por episódio, sem o melhor episódio e com os limites ±20% (`src/robustez.py`).
- Número só com cálculo ou fonte. Sem isso, escreva "não calculado".

## Estrutura
- `src/coletar.py` roda a cada 15 min (disparado pelo cron-job.org; o agendamento do GitHub é só reserva) e roda `src/backtest.py` se a calibração tiver mais de 7 dias; `src/baixar_historico.py` roda uma vez; `src/testar_fontes.py` roda a cada push.
- Dados ficam no ramo `dados` (CSV por mês/ano). O código fica no `main`.
- Testes: `python -m unittest discover -s tests -t .` (sem internet).
