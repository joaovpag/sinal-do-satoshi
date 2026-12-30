# Sinal do Satoshi — Documento Base (v0.1)

> Uso pessoal, fechado e não comercial. Tudo roda em ferramentas gratuitas.
> Criado em 25/10/2026. Este documento é a fonte da verdade do projeto: decisões novas entram aqui antes de virar código.

---

## 1. Objetivo

Um sistema que diz **COMPRA, SEGURA ou VENDE** Bitcoin, em **vários horizontes de tempo**, com um **nível de confiança de 1 a 5** em cada sinal, e que mostra o porquê.

Prioridade número 1: **proteger contra quedas**. O erro mais caro do sistema é dizer "compra" ou "segura" logo antes de uma queda forte. Perder parte de uma alta é um erro aceitável; tomar uma queda cheia não é.

### Princípio de honestidade
Nenhum cruzamento de dados torna o mercado previsível com certeza. O sistema não "acha" que tem certeza: ele **mede a própria taxa de acerto histórica** e só exibe nível 5 quando aquele tipo de sinal, naquele tipo de mercado, acertou muito no passado e continua acertando no presente. A confiança é um número testado, não uma opinião.

---

## 2. Decisões já tomadas

| Tema | Decisão |
|---|---|
| Horizontes | Vários: curto, médio e longo (ver seção 3) |
| Definição de acerto | Foco em evitar quedas (ver seção 5) |
| Frequência | Recalcula a cada 15 minutos |
| Infraestrutura | Nuvem gratuita, repositório público no GitHub (minutos ilimitados; senhas nos Secrets) |
| Dados | Coletados: técnico, derivativos, on-chain, macro, sentimento (seção 16). Pendentes: ETFs e notícias |
| Confiança | 5 níveis, cada um com cor |
| Widget iPhone | Preço + sinal (mínimo e limpo) |
| Moeda | Dólar (USD) |
| Dados em conflito | SEGURA por padrão (conservador) |
| Alertas | Push gratuito no iPhone quando o sinal mudar (regra na seção 13) e em movimentos fortes (seção 14) |
| Placar | Taxa de acerto sempre visível na tela |
| Notícias | Lidas e classificadas por IA com plano gratuito |

---

## 3. Horizontes

| Horizonte | Janela | O que mais pesa |
|---|---|---|
| Curto | próximas 24h | Técnico, derivativos (funding, liquidações), notícias |
| Médio | próximos 7 dias | Técnico, derivativos, fluxo de ETFs, sentimento |
| Longo | próximos 30–90 dias | On-chain, macro, ciclo |

Cada horizonte tem seu próprio sinal e sua própria confiança. É normal o curto dizer "vende" e o longo dizer "compra".

---

## 4. Níveis de confiança (5 níveis)

A confiança vem da **probabilidade calibrada**: quantas vezes, no histórico testado, um sinal com aquela força acertou.

| Nível | Nome | Acerto histórico | Cor (proposta) |
|---|---|---|---|
| 5 | Tem certeza | ≥ 80% | Verde-escuro / vermelho-escuro (conforme compra/vende) |
| 4 | Acha forte | 70–80% | Verde / vermelho |
| 3 | Acha | 60–70% | Amarelo |
| 2 | Talvez | 50–60% | Laranja-claro |
| 1 | Talvez nem aconteça | < 50% | Cinza → sinal vira **SEGURA** |

Regras:
- Nível 1 nunca gera compra ou venda.
- Se uma família de dados estiver fora do ar, a confiança máxima cai (ex.: sem dados on-chain, longo prazo limitado a nível 3).
- Faixas de % são provisórias; serão ajustadas depois do primeiro backtest.

---

## 5. Como medir acerto (foco em quedas)

Métrica principal: **queda evitada**.
- Um "VENDE" acerta se o preço cair pelo menos X% dentro do horizonte.
- Um "COMPRA" erra gravemente se o preço cair X% ou mais dentro do horizonte.
- Um "SEGURA" é neutro, mas conta como erro se uma queda forte acontecer e o sistema não avisou.

Valores iniciais de X (a validar):
- Curto: 3%
- Médio: 7%
- Longo: 15%

Métricas secundárias: precisão de cada sinal, drawdown máximo de uma estratégia que segue os sinais, comparação com "comprar e segurar".

---

## 6. Dados (candidatos gratuitos — a validar)

> Planos gratuitos mudam com frequência. Cada fonte será testada antes de entrar no sistema, e toda família terá uma fonte reserva.

| Família | Exemplos de dado | Fontes candidatas |
|---|---|---|
| Preço e volume | OHLCV em 15m, 1h, 1d | Coinbase, Kraken, OKX (APIs públicas) |
| Derivativos | Funding rate, open interest, liquidações, long/short | OKX, Deribit, Hyperliquid (testadas ✅). Bybit bloqueada nos EUA ❌ |
| On-chain | Fluxo para exchanges, MVRV, endereços ativos, hashrate, taxas | CoinMetrics Community, mempool.space, blockchain.com |
| Macro | DXY, juros dos EUA, S&P 500, Nasdaq, ouro | FRED (API gratuita), Yahoo Finance |
| ETFs | Fluxo diário dos ETFs de BTC | Páginas públicas de fluxo (coleta diária) |
| Sentimento | Fear & Greed, volume de buscas | alternative.me, Google Trends |
| Notícias | Manchetes cripto e macro | RSS de portais + IA gratuita para classificar |

Atenção: Binance e Bybit bloqueiam servidores nos EUA, onde roda o GitHub Actions (confirmado: Iowa). Por isso as fontes são outras corretoras.

---

## 7. Como o sinal é calculado

### Fase A — Placar por família (versão 1)
1. Cada família de dados gera uma nota de -100 (muito vendedor) a +100 (muito comprador) para cada horizonte.
2. As notas são combinadas com pesos diferentes por horizonte (seção 3).
3. **Regra de consenso**: compra ou venda só sai se a maioria das famílias concordar. Sem consenso → SEGURA.
4. **Detector de regime**: o sistema identifica se o mercado está em tendência de alta, tendência de baixa, lateral ou em alta volatilidade, e ajusta os pesos para cada regime.
5. **Freio de quedas**: sinais de risco (funding muito alto, alavancagem extrema, entrada forte de BTC em exchanges, macro piorando) podem rebaixar uma compra para segura, mesmo com o resto positivo.

### Fase B — Modelo treinado (versão 2)
- Um modelo de aprendizado de máquina (ex.: gradient boosting) aprende com anos de histórico quais combinações antecederam quedas e altas.
- Treino em **walk-forward**: o modelo sempre aprende só com o passado e é testado no período seguinte, imitando o uso real.
- A saída é **calibrada** para virar probabilidade real, que define o nível de 1 a 5.
- O placar da Fase A continua como "segundo opinião": se os dois discordam, SEGURA.

### Explicação do sinal
Cada sinal vem com os 3 motivos que mais pesaram (ex.: "funding alto", "saída de BTC das exchanges", "dólar caindo").

---

## 8. Validação e placar

- **Backtest** com anos de histórico, sem usar informação do futuro, antes de qualquer sinal ir para a tela.
- **Registro ao vivo desde o dia 1**: todo sinal emitido é salvo com horário, preço e nível, e é conferido automaticamente quando o horizonte vence.
- **Placar visível**: ex. "Nível 5 acertou 81% (últimos 90 dias, 42 sinais)". Se o placar ao vivo piorar muito em relação ao backtest, o sistema rebaixa a confiança sozinho.

---

## 9. Arquitetura (tudo gratuito)

```
[Agendador a cada 15 min]
        ↓
[Coleta: preço, derivativos, on-chain, macro, ETFs, sentimento, notícias]
        ↓
[Cálculo: notas por família → regime → consenso → nível de confiança]
        ↓
[Saída: signal.json + histórico]
        ↓                ↓                 ↓
   [Site low poly]  [Widget iPhone]   [Push no celular se mudou]
```

| Peça | Ferramenta proposta |
|---|---|
| Linguagem | Python |
| Execução a cada 15 min | GitHub Actions (com um agendador externo gratuito como reforço, porque o agendamento do GitHub pode atrasar) |
| Histórico | Arquivos CSV no ramo `dados` do próprio repositório |
| Site | GitHub Pages (gratuito em repositório público) |
| Widget iPhone | App Scriptable (gratuito), lendo o signal.json |
| Push | ntfy (app gratuito no iPhone) |
| IA para notícias | Plano gratuito de um modelo de IA, com limite de chamadas respeitado |

Dados que mudam devagar (macro, on-chain, ETFs) são atualizados 1x por dia ou por hora; preço e derivativos, a cada 15 minutos. Isso mantém tudo dentro dos limites gratuitos.

---

## 10. Formato do signal.json (rascunho)

```json
{
  "atualizado_em": "2026-10-25T13:15:00Z",
  "preco_usd": 0,
  "regime": "lateral",
  "sinais": {
    "curto":  { "acao": "SEGURA", "nivel": 2, "motivos": ["..."] },
    "medio":  { "acao": "COMPRA", "nivel": 4, "motivos": ["..."] },
    "longo":  { "acao": "COMPRA", "nivel": 3, "motivos": ["..."] }
  },
  "placar": { "nivel_5": 0.81, "nivel_4": 0.73, "janela_dias": 90 },
  "fontes_fora_do_ar": []
}
```

---

## 11. Riscos conhecidos

- **Excesso de ajuste ao passado**: muitos dados aumentam o risco de o modelo "decorar" o histórico. Defesa: walk-forward, poucos parâmetros, placar ao vivo.
- **Fontes gratuitas instáveis**: APIs mudam ou saem do ar. Defesa: fonte reserva por família e queda automática de confiança.
- **Eventos imprevisíveis** (hacks, decisões políticas repentinas): nenhum dado antecipa. Defesa: o foco em quedas e o padrão SEGURA reduzem o estrago.
- **Limites dos planos gratuitos** com recálculo a cada 15 min. Defesa: frequências diferentes por tipo de dado.

---

## 12. Roteiro

1. **Fundação** — repositório, coleta de preço e derivativos, signal.json simples.
2. **Dados completos** — on-chain, macro, ETFs, sentimento, notícias com IA.
3. **Placar por família** (Fase A) + backtest.
4. **Saídas** — site lendo o JSON, widget no iPhone, push.
5. **Registro ao vivo** e placar na tela.
6. **Modelo treinado** (Fase B) + calibração.
7. **Ajuste contínuo** com base no placar ao vivo.

---

## 13. Pendências e quando serão resolvidas

| Pendência | Problema | Quando resolve |
|---|---|---|
| Valores de queda X% (3% / 7% / 15%) | Muito baixo vira ruído; muito alto deixa poucos exemplos para aprender | Backtest (etapa 3) |
| Cores dos 5 níveis | Tons parecidos ficam ilegíveis no widget; precisa funcionar em modo claro e escuro | Junto com o visual low poly (etapa 4) |
| Fontes gratuitas (primária + reserva) | Planos mudam sem aviso; limites de chamada com recálculo a cada 15 min | Fundação e dados completos (etapas 1–2) |
| Modelo de IA para notícias | Limite diário de chamadas, erro de tom, atraso em relação ao preço; sistema deve funcionar sem ela | Dados completos (etapa 2) |

### Decidido: regra do push
- Mudança para **VENDE**: avisa sempre, em qualquer nível (foco em quedas).
- Mudança para **COMPRA**: avisa só nos níveis 4 e 5.
- Mudança para **SEGURA**: avisa se vier de uma COMPRA ou VENDE de nível 4–5.

---

## 14. Alertas de movimento (antecipados em 04/12/2026)

Antes do sinal calibrado existir, o push do ntfy já avisa **fatos medidos**, nunca previsões:

| Alerta | Regra | Prioridade |
|---|---|---|
| Preço em 1h | A cada 3% de queda ou alta | Queda: alta; alta: normal |
| Preço em 24h | A cada 5% de queda ou alta (5, 10, 15...) | Queda de 10%+: máxima |
| Funding médio | ≥ 0,05% ou ≤ -0,03% por 8h | Alta |
| Open interest total | Variação de 8%+ em ~4h | Alta |

- Um alerta só se repete se o movimento aprofundar para a faixa seguinte, ou depois de 6h.
- Dado com mais de 45 min de atraso não gera alerta (não repetir dado velho como novo).
- Toda mensagem diz que é fato medido, não sinal de compra ou venda.
- Quando o sinal calibrado existir (etapa 3), a regra do push da seção 13 passa a valer junto com estes alertas.

Motivo: em 04/12/2026 o BTC caiu ~10,6% em 24h e o sistema não tinha como avisar. Alertas de fato não exigem backtest e não criam confiança falsa.

---

## 15. Primeiro backtest — modelo A1 (05/12/2026)

**O que foi testado:** placar por família com só duas famílias (técnico + funding da Deribit), regras fixas de antemão (`src/modelo.py`): tendência + momento do preço, funding contra o normal (0,01%/8h), consenso entre famílias e freio de funding ≥ 0,05%/8h. Avaliado a cada 4h, de jun/2019 a nov/2026.

**Como:** walk-forward anual. Para cada ano de 2021 a 2026, a taxa de acerto de cada tipo de sinal foi medida só com o que já tinha acontecido antes, e conferida no ano seguinte (`src/backtest.py`).

**Regra para liberar um nível ao vivo (o "teto"):** fora da amostra, o nível precisa (1) acertar dentro da faixa da seção 4, (2) ter pelo menos 20 janelas sem sobreposição e (3) acertar mais do que o chute "sempre a mesma coisa". O que não passa vira SEGURA.

### Resultado

| Sinal | Fora da amostra | Chute | Liberado? |
|---|---|---|---|
| COMPRA 7 dias, nível 2 | acertou 53% (28 janelas) | 47% | ✅ nível 2 |
| COMPRA 24h, nível 2 | acertou 41% | 48% | ❌ |
| VENDE 24h, nível 2 | acertou 11% (6 janelas) | 24% | ❌ |
| VENDE e longo prazo | poucas janelas ou abaixo de 50% | — | ❌ |

O que o modelo **sabe** medir bem é **risco de queda** (fora da amostra, 2021–2026):

| Horizonte | Queda | Chance normal | Quando o modelo inclina para VENDE | Quando inclina para COMPRA |
|---|---|---|---|---|
| 24h | 3% | 24% | 35% | 22% |
| 7 dias | 7% | 29% | 45% | 22% |
| 30 dias | 15% | 29% | 48% (poucas janelas) | 24% |

Conclusão honesta: VENDE não chega a acertar mais da metade das vezes, então não vira sinal. Mas o risco de queda sobe muito quando o modelo inclina para VENDE, e isso é mostrado na tela como **probabilidade medida**, sem nível de confiança.

**Estratégia simples** (sair para dólar no VENDE 7 dias liberado): idêntica a comprar e segurar, porque nenhum VENDE foi liberado. Pior queda do período: -77%.

### Decisões
- Ao vivo, cada horizonte mostra: ação (com teto), inclinação do modelo, risco de queda medido vs normal, e os 3 motivos.
- O backtest roda de novo sozinho a cada 7 dias com os dados novos (`calibracao.json` no ramo `dados`).
- Push de mudança de sinal segue a seção 13. Com o teto atual, só COMPRA 7 dias nível 2 pode aparecer, e ele não gera push (só 4–5).
- Próximo passo para melhorar: famílias novas da etapa 2 (on-chain, macro, ETFs, sentimento) e open interest histórico, que só existe desde 25/10/2026.

---

## 16. Etapa 2 — dados completos e modelo A2 (05/12/2026)

### Fontes novas (testadas no GitHub Actions, todas grátis e sem chave)
| Família | Fonte | Dados | Histórico |
|---|---|---|---|
| On-chain | CoinMetrics Community | MVRV, endereços ativos, hashrate, fluxo de BTC para corretoras, saldo das corretoras | desde 2015 |
| Macro | FRED (CSV público) | dólar amplo, juros de 10 anos, Nasdaq, VIX | desde 2015 |
| Sentimento | alternative.me | Fear & Greed | desde 02/2018 |

Baixadas a cada 6h (`src/coletores/diarios.py`), usadas só depois de publicadas (defasagem em `src/diarios.py`).

**Ficaram de fora, por enquanto:**
- **ETFs:** não há fonte gratuita com API estável, e o histórico só começa em 01/2024 (pouco para validar).
- **Notícias com IA:** exige chave de um modelo de IA e não tem histórico para backtest. Pela regra do projeto, só poderia entrar como contexto, nunca no sinal.

### Modelo A2
Mesmas regras do A1, mais três notas fixadas antes do teste: on-chain (MVRV contra 1,8 e fluxo de 7 dias para corretoras), macro (dólar, juros, Nasdaq em 28 dias e VIX) e sentimento (Fear & Greed, lido ao contrário). Pesos por horizonte em `src/modelo.py`. Consenso por maioria e freio também para macro ou on-chain ≤ -60.

### Resultado (walk-forward 2021–2026, fora da amostra)
| | A1 | A2 |
|---|---|---|
| Níveis liberados | COMPRA 7 dias nível 2 (53%, 28 janelas) | **nenhum** (COMPRA 7 dias 53%, mas só 18 janelas) |
| Chance de queda de 7% em 7 dias quando inclina COMPRA / VENDE | 22% / 45% | 18% / 48% |
| Chance de queda de 15% em 30 dias quando inclina COMPRA | 24% | 19% |

O A2 separa um pouco melhor o risco, mas emite menos sinais e **não liberou nenhum nível**. Pela regra da seção 15, **o sinal ao vivo continua no A1**. As famílias novas aparecem na tela como **contexto** (valores atuais), sem entrar no sinal. O A2 será testado de novo quando houver mais histórico; os pesos **não** serão ajustados olhando este resultado, para não "decorar" o passado.

---

## 17. Plano B1 — probabilidade calibrada (pré-registrado em 05/12/2026, antes de rodar)

### O que a pesquisa indicou
- **Momento/tendência** é o efeito com evidência mais forte no BTC, e regras de tendência reduzem a exposição a grandes quedas.
- **Volatilidade é bem previsível** (modelos HAR: vol de 1, 7 e 30 dias), e dados de blockchain não melhoraram essa previsão. A chance de uma queda de X% depende muito do regime de volatilidade.
- **Alavancagem** (funding, open interest) mostra estresse no mercado como um todo, mas um estudo de 2026 concluiu que não serve de alarme confiável para um crash específico.
- **Excesso de testes** é o maior risco: quanto mais variações testadas nos mesmos dados, maior a chance de achar um "vencedor" por sorte.

### O que muda
Em vez de notas com pesos escolhidos à mão, o B1 estima **probabilidades** com regressão logística (poucos parâmetros, aprendidos só com o passado):
- **P(queda)**: chance de cair X% dentro do horizonte (X = 3%, 7%, 15%).
- **P(sobe)**: chance de terminar acima sem cair X% no caminho.

**Ação:** VENDE se P(queda) ≥ 50%; COMPRA se P(sobe) ≥ 50% e P(queda) abaixo do normal; senão SEGURA. O nível vem da própria probabilidade (seção 4) e continua limitado pelo teto validado.

### Variantes (no máximo 3, decididas agora)
| | Indicadores |
|---|---|
| V1 | Só preço: vol de 1, 7 e 30 dias, retorno de 7 e 30 dias (em unidades de vol), distância da média de 200 dias, queda desde o topo de 30 dias |
| V2 | V1 + funding de 24h |
| V3 | V2 + MVRV, fluxo para corretoras, Fear & Greed, nota macro |

### Como será julgado
1. **Desenvolvimento:** walk-forward anual, de 2021 a jun/2025. Métrica: **Brier skill score** (quanto a probabilidade acerta melhor que a chance normal; > 0 = útil), mais um gráfico de confiabilidade.
2. **Escolha:** a variante com maior Brier skill médio no desenvolvimento. É a única escolha permitida.
3. **Prova final (holdout):** jul/2025 a nov/2026, intocado até aqui para o B1, rodado **uma única vez**.
4. **Vai para o ar** só se, no holdout, o Brier skill for > 0 nos horizontes usados, e cada nível passar no teto da seção 15. Se não passar, o A1 continua e o resultado fica registrado aqui, bom ou ruim.

### Resultado do B1 (05/12/2026)

**Desenvolvimento (2021 a jun/2025), Brier skill médio:** V1 +1,9%, **V2 +2,6% (escolhida)**, V3 -1,4%. Colocar on-chain, sentimento e macro **piorou** a previsão, de novo.

**Holdout (jul/2025 a dez/2026, rodado uma vez, V2):**

| Horizonte | P(queda): Brier skill | P(sobe): Brier skill | Calibração da P(queda) |
|---|---|---|---|
| 24h (queda de 3%) | **+10,4%** ✅ | -0,2% ❌ | boa: previsto 14% → real 15%; 24% → 28%; 34% → 41% |
| 7 dias (queda de 7%) | **+9,8%** ✅ | -2,4% ❌ | razoável: 15% → 10%; 24% → 35%; 34% → 33% |
| 30 dias (queda de 15%) | -4,8% ❌ | -4,9% ❌ | ruim |

Ações do B1 no holdout: a P(queda) nunca chegou a 50%, então o B1 nunca disse VENDE. COMPRA 7 dias acertou 45% (abaixo de 50%). COMPRA 24h acertou 51%, mas a P(sobe) não tem skill. **Nenhuma ação do B1 passou.**

### Decisão
- **O sinal COMPRA/SEGURA/VENDE continua no A1** (seção 15).
- **O risco de queda de 24h e 7 dias passa a vir do B1 V2.** É uma probabilidade calibrada que passou no holdout com skill de ~10% sobre a chance normal, e muda a cada 15 minutos com a volatilidade, a tendência e o funding. O risco de 30 dias continua vindo da tabela do A1.
- O modelo B1 é retreinado a cada 7 dias, junto com o backtest, sempre só com o passado.
- Variantes já testadas nestes dados: A1, A2, V1, V2, V3 (5). Cada teste novo aumenta a chance de achar um "vencedor" por sorte, então novas variantes só depois de pelo menos 6 meses de dados novos, que vão servir de prova.

---

## 18. Modo Acumulação (pré-registrado em 05/12/2026, antes de rodar)

### Por que existe
Objetivo real do João: **acumular cada vez mais BTC em ciclos**. Em vez de segurar até o topo e ver o preço voltar (o que aconteceu com o BTC comprado a 60 mil no casamento, que subiu até o topo histórico e voltou sem nenhuma realização), ele quer:
- **realizar parte em USDT na euforia**, para ter caixa;
- **recomprar mais BTC nas quedas** com esse caixa;
- **ter sempre caixa** (USDT ou real), sem ficar 100% exposto nem 100% fora, e nunca "sair" do Bitcoin de vez.

Os sinais de 24h/7d/30d (seções 15–17) respondem outra pergunta ("vai cair agora?") e por isso quase sempre dizem SEGURA. Eles continuam no app como **alerta de risco**; a decisão de compra passa a ser o Modo Acumulação.

### Zonas (avaliadas 1x por semana, com dados de até ontem)
| Zona | O que a regra faz com o caixa em USDT e com o BTC |
|---|---|
| **Acumular forte** | compra com 25% do caixa em USDT por semana |
| **Acumular** | compra com 10% do caixa por semana |
| **Esperar** | não compra nem vende; o caixa cresce com os aportes |
| **Realizar** | vende 10% do BTC por semana para USDT (que volta para o caixa) |

### Variantes (no máximo 3, decididas antes de rodar)
| | Acumular forte | Acumular | Realizar |
|---|---|---|---|
| **Z1 — MVRV fixo ("de livro")** | MVRV < 1,0 | 1,0 a 1,5 | > 3,5 |
| **Z2 — MVRV adaptativo** | entre os 10% mais baixos dos últimos 4 anos | entre os 30% mais baixos | entre os 10% mais altos |
| **Z3 — Múltiplo de Mayer adaptativo** (preço ÷ média de 200 dias) | 10% mais baixos dos últimos 4 anos | 30% mais baixos | 10% mais altos |

**Emenda de 05/12/2026, antes de rodar qualquer simulação:** o plano original usava limites fixos para as três variantes. Ao conferir os dados, o pico do MVRV caiu a cada ciclo (5,9 em 2013; 4,7 em 2017; 4,0 em 2021; 2,8 em 2024). Com o limite fixo de 3,5, a regra **nunca teria realizado nada no último ciclo**, que é justamente o erro que o app quer evitar. Por isso, Z2 e Z3 passaram a usar limites **relativos aos últimos 4 anos**, que acompanham ciclos cada vez mais fracos. O Z1 fixo fica como referência. Olhar esses picos já é usar um pouco do passado, e o resultado deve ser lido com essa ressalva.

### Como será julgado
- **Simulação:** aporte mensal fixo em USDT, por 4 anos, começando em cada trimestre desde 2012 (dados de preço e MVRV da CoinMetrics desde 2010). Comparação com o **DCA simples** (comprar todo mês com o aporte).
- **Métricas:**
  1. **BTC equivalente no fim**: patrimônio (BTC + USDT) dividido pelo preço do último dia. Mede quanto BTC a regra conseguiu, sem depender de onde o preço terminou.
  2. **Preço médio pago.**
  3. **Pior queda do patrimônio.**
  4. **Caixa disponível:** % do tempo com pelo menos 3 aportes em USDT na mão (o objetivo é "sempre ter caixa").
- **Escolha:** a variante com a maior **mediana** da razão (BTC equivalente ÷ BTC do DCA) entre todos os inícios, desde que o **pior caso** não seja abaixo de 0,8 (perder mais de 20% contra o DCA).
- **Vai para o app** se a escolhida ganhar do DCA em pelo menos 60% dos inícios. Se nenhuma passar, o app mostra as zonas só como contexto e registra aqui que o DCA simples ganhou.

### Resultado (05/12/2026), 44 janelas de 4 anos, inícios de 2012 a 2022

| | Mediana vs DCA | Ganha do DCA | Pior caso | Com caixa ≥ 3 aportes |
|---|---|---|---|---|
| Z1 — MVRV fixo | 0,96 | 34% | 0,18 | 62% do tempo |
| Z2 — MVRV adaptativo | 0,80 | 34% | 0,15 | 76% |
| Z3 — Mayer adaptativo | 0,62 | 11% | 0,10 | 75% |

**Nenhuma variante passou. O DCA simples (comprar todo mês) ganhou na maioria das janelas.**

Por quê:
- **Esperar a zona boa custa caro em alta forte.** Começando em 2012–2017, o caixa ficou parado enquanto o BTC subia 10x a 100x. O preço médio das regras ficou 3 a 7 vezes acima do DCA.
- **As regras só ganharam com início entre 2017 e 2021** (até +60%), porque pegaram as quedas de 2018 e 2022 com caixa na mão.
- **Nem a regra adaptativa teria realizado no topo de 2024–25:** o MVRV daquele topo foi baixo perto dos 4 anos anteriores.

### Decisão
- O app mostra as zonas **só como contexto** (MVRV e Mayer, com o percentil dos últimos 4 anos), com o aviso de que essas regras não ganharam do DCA.
- O objetivo do João ("sempre ter caixa, realizar na alta, recomprar na queda") é, na prática, um **rebalanceamento**: manter uma proporção alvo entre BTC e USDT e ajustar quando ela sair da faixa. Ele vende na alta e compra na queda **sem precisar prever nada**. É uma hipótese nova, e só será testada se for registrada aqui antes.

## 19. Minha posição (05/12/2026)

- O João opera em **porcentagens, sem valores**. Começa em **100% USDT**.
- Quando ele avisar uma compra ou venda no chat, o Claude registra em `config/carteira.json` (data, tipo, fração e preço) e marca a primeira compra como **"zona de compra 1"**.
- Plano dele para a primeira entrada: comprar com 100% do caixa e realizar no **alvo de +15%** (scalp). Alerta de queda: **a definir por ele**.
- O app mostra a divisão BTC/USDT, o preço médio, o resultado da posição e da carteira, e a distância até o alvo. Manda push ao atingir o alvo e ao passar do alerta de queda.
- Isso só registra e avisa. Não é sinal validado nem recomendação. O repositório é público, então as porcentagens e os preços das operações ficam visíveis.
- **08/12/2026 — Zona de compra 1:** o João comprou com **50% do caixa**, por volta de **US$ 47.500** (preço aproximado pelo horário), e deixou **50% em USDT** para recomprar mais abaixo. O plano mudou do "100% numa entrada" para entradas em partes.
- **Degraus de recompra:** push quando o preço fica **-5%, -10%, -15%, -20%, -25% e -30%** abaixo do preço médio, enquanto ainda houver USDT. Um aviso por degrau. O alvo de realização de +15% continua valendo.

## 20. Previsão C1 — "vislumbre do futuro" em probabilidades (pré-registrado em 05/12/2026, antes de rodar)

### Pedido do João
Um app que diga, com números, "pode cair nas próximas horas, amanhã, na próxima semana", com push mais agressivo. Ele sabe que o futuro não tem precisão absoluta e quer trabalhar com probabilidades.

### Tese (pesquisa com o scout)
- A **direção** do BTC num dia é quase imprevisível; os melhores modelos ficam perto do "chute".
- O **tamanho do movimento** (volatilidade) é bem previsível. Para o Bitcoin, modelos lineares sobre o log da volatilidade realizada, mais a simulação dos erros, tiveram as melhores previsões em probabilidade.
- A volatilidade tem **horário e dia da semana** (mais alta perto de 00h e 16h UTC; menor no fim de semana).
- **Notícias** mexem mais na volatilidade do que na direção. Ficam para depois, quando houver histórico para testar.

**Então:** o app prevê **quanto o preço pode se mover**, e daí calcula a **chance de cada tamanho de queda** e uma **faixa provável de preço**.

### Modelo
1. **Volatilidade das próximas H horas:** regressão no log da volatilidade de 4h, 1, 7 e 30 dias (HAR). Para 4h, entra também o fator de horário e dia da semana.
2. **Distribuição:** a pior queda e o fechamento das próximas H horas, divididos pela volatilidade prevista, viram uma distribuição medida no histórico de treino. Com ela, sai qualquer probabilidade, por exemplo P(queda ≥ 2% em 4h), e a faixa de 80% do preço.
3. **Horizontes e quedas:** 4h (1%, 2%, 3%); 24h (2%, 3%, 5%); 7 dias (5%, 7%, 10%, 15%).

### Variantes (no máximo 2)
| | |
|---|---|
| **C1** | só volatilidade (HAR + horário) |
| **C2** | C1 + funding e tendência (retorno de 7 dias) na volatilidade, e distribuição separada para tendência de alta e de baixa |

### Como será julgado
- **Desenvolvimento:** walk-forward anual, 2021 a jun/2025. **Brier skill** médio em todas as quedas e horizontes, contra a chance normal. A melhor variante é escolhida.
- **Holdout (jul/2025 em diante):** rodado uma vez. Atenção: esse período **já foi visto** no teste do B1 (24h e 7 dias), então não é uma prova totalmente limpa.
- **A prova de verdade passa a ser ao vivo:** toda previsão é gravada a cada 15 minutos e conferida sozinha quando o prazo vence. O placar ao vivo (Brier skill e "previu X%, aconteceu Y%") fica na tela.
- **Vai para o app** cada horizonte com Brier skill > 0 no holdout. Onde houver o B1 (24h/3% e 7d/7%), fica o que tiver maior skill.

### Push mais agressivo
| Aviso | Quando |
|---|---|
| Risco nas próximas 4h | P(queda ≥ 2% em 4h) ≥ 2× o normal, e de novo a cada +10 pontos |
| Risco amanhã | P(queda ≥ 3% em 24h) passa de 40%, 50%, 60%... |
| Risco na semana | P(queda ≥ 7% em 7 dias) passa de 40%, 50%... |
| Alívio | depois de risco alto, a chance volta perto do normal (≤ 1,2× o normal) |
| Resumo diário | 8h de Brasília: chances do dia e da semana e faixa provável de preço |

Toda mensagem diz que é probabilidade, não certeza.

### Resultado (05/12/2026)

**Desenvolvimento (2021 a jun/2025), Brier skill médio:** C1 +12,4%, **C2 +12,5% (escolhida)**. Todos os 10 alvos ficaram positivos nas duas variantes.

**Holdout (jul/2025 a dez/2026, rodado uma vez, C2), Brier skill:**

| | queda 1% | 2% | 3% | 5% | 7% | 10% | 15% |
|---|---|---|---|---|---|---|---|
| 4h | +16% | +17% | +13% | | | | |
| 24h | | +14% | +14% | +19% | | | |
| 7 dias | | | | +9% | +11% | +10% | +7% |

Média: **+13%**. É melhor que o B1 nos dois pontos em comum (24h/3%: +14% vs +10%; 7d/7%: +11% vs +10%).

**Calibração:** boa na maior parte da escala (ex.: 24h/3%: previu 15% → aconteceu 16%; previu 25% → 27%). Nas faixas altas, o modelo é um pouco **conservador** (previu 43–54% → aconteceu 47–68%).

### Decisão
- A previsão C2 vai para o app (4h, 24h e 7 dias), com a faixa provável de preço.
- O risco de queda de 24h e 7 dias dos sinais passa a vir do C2 (substitui o B1).
- Toda previsão é gravada a cada hora em `previsoes/` e conferida sozinha; o placar ao vivo aparece na tela.
- Push mais agressivo conforme a tabela acima, com resumo diário às 8h.
- O C2 é retreinado a cada 7 dias com todo o histórico.

## 21. Sinais de compra e venda — D1 (pré-registrado em 06/12/2026, antes de rodar)

### Por que
Até aqui o app não acendeu nenhum sinal de compra. A régua estava errada para o objetivo do João: ela exigia acertar mais de 50% numa janela de 24h ou 7 dias, o que é quase impossível. O João está 100% em USDT e quer recomprar BTC. A pergunta certa para ele é: **comprar quando o sinal acende costuma dar resultado melhor do que comprar num dia qualquer?**

### Sinais candidatos (decididos agora)
Calculados por dia, com dados de até ontem (preço e MVRV da CoinMetrics desde 2012; funding desde 2019).

| Sinal | Acende quando |
|---|---|
| **C1 — Zona de valor** | MVRV entre os 10% mais baixos dos últimos 4 anos |
| **C2 — Zona de valor + virada** | C1, e o preço fecha acima da média dos últimos 20 dias (o repique começou) |
| **C3 — Zona de valor + capitulação** | C1, e funding médio do dia negativo (alavancados apostando contra) |
| **V1 — Euforia (MVRV)** | MVRV entre os 10% mais altos dos últimos 4 anos |
| **V2 — Euforia (Mayer)** | Múltiplo de Mayer entre os 5% mais altos dos últimos 4 anos |

### Como será julgado
Para cada sinal, o preço de entrada é o do **dia seguinte** ao sinal. Mede-se o retorno 30, 90, 180 e 365 dias depois e a pior queda no caminho, contra a mesma medida num **dia qualquer** do mesmo período. Dias seguidos de sinal (sem intervalo maior que 30 dias) contam como **um episódio**.

- **Sinal de compra passa** se, em 180 dias: (1) subiu em pelo menos **70%** dos dias de sinal; (2) a mediana do retorno é **maior que a de um dia qualquer**; (3) houve pelo menos **4 episódios**.
- **Sinal de venda passa** se, em 180 dias: (1) caiu em pelo menos **60%** dos dias de sinal; (2) a mediana do retorno é **menor que a de um dia qualquer**; (3) houve pelo menos **4 episódios**.
- O que passa acende no app, com o histórico ao lado ("das N vezes, 180 dias depois subiu em X%"). O que não passa não aparece como sinal.
- **Limite honesto:** são poucos ciclos (de 4 a 10 episódios por sinal). Isso mostra o que aconteceu, não garante o que vai acontecer.

### Resultado (06/12/2026), 180 dias depois do sinal

| Sinal | Episódios | Subiu | Mediana | Queda típica no caminho | Pior queda | Passou? |
|---|---|---|---|---|---|---|
| Dia qualquer (base) | — | 65% | +32% | -17% | — | — |
| **C1 — Zona de valor** | 8 | **79%** | **+50%** | -7% | -50% | ✅ |
| **C2 — + virada** | 6 | **80%** | **+51%** | -6% | -27% | ✅ |
| **C3 — + capitulação** | 4 | **85%** | **+58%** | -6% | -30% | ✅ |
| V1 — Euforia (MVRV) | 8 | caiu em 45% | +5% | | | ❌ |
| **V2 — Euforia (Mayer)** | 6 | **caiu em 90%** | **-34%** | | | ✅ |

Em 365 dias, os três sinais de compra subiram em 98% a 100% dos casos (mediana de +93% a +128%).

**Ressalvas:**
- A **zona de valor pode durar meses e cair mais.** O episódio atual começou em 14/11/2026 a US$ 65 mil, e o preço já caiu cerca de 30% depois disso. Em 2022, a zona acendeu a US$ 22 mil e o fundo veio a US$ 16 mil.
- O **C2 (virada)** é o mais "seguro": a pior queda depois dele foi de 27%, contra 50% do C1. Ele acende mais tarde.
- O **V2 (euforia)** não acendeu no ciclo de 2024–25 (o último episódio foi em 2021). Para realizar nesse tipo de ciclo, o João usa o alvo da própria posição (seção 19).

### Decisão
- C1, C2, C3 e V2 acendem no app, com o histórico ao lado. Push quando acendem ou apagam. O widget mostra a primeira linha "SINAL DE COMPRA" ou "SINAL DE VENDA".
- Em 06/12/2026 estão acesos o **C1** e o **C3**.

## 22. Painel único e alertas na linguagem do João (07/12/2026)

### Análise crítica que motivou a mudança
- Em dois dias foram 6 rodadas de modelos, e cada uma adicionou um quadro. A tela mostrava "SEGURA", "SINAL DE COMPRA", "Acumular forte" e "risco 2x" ao mesmo tempo: tudo correto, mas sem uma decisão clara.
- O objetivo mudou várias vezes sem uma parada para definir **o que o João faz quando o app diz o quê**.
- Os alertas só olhavam janelas de 1h e 24h. Um repique de +16% espalhado em dois dias aparecia como vários "+6% em 24h", e nunca foi confirmado que os avisos chegavam ao iPhone. Em 07/12, o servidor do ntfy mostrou que os avisos **foram enviados**; o problema estava na entrega ao celular.

### O que mudou
- **Painel no topo (página e widget):** uma frase só, que organiza o que já foi testado, sem sinal novo:
  - **SINAL DE VENDA · Euforia** (V2 aceso)
  - **SINAL DE COMPRA ACESO** (C2: zona de valor + virada)
  - **ZONA DE COMPRA · esperando a virada**, com o preço que precisa ser superado e quanto falta
  - **SEM SINAL**
  
  Embaixo: o risco de curto prazo (C2) e a distância da mínima e da máxima de 7 dias.
- **Alertas novos:** +10%, +15%, +20%... desde a mínima de 7 dias; -10%, -15%... desde a máxima; "virada perto de acender" quando faltar 3% ou menos; e um aviso sempre que o status do painel mudar.
- **Push de teste:** `config/push_teste.json`. Mudar o `id` faz o app mandar um aviso de teste na próxima coleta.
- **Pausa nos modelos novos:** o placar ao vivo decide se o que já existe funciona.

### Visual novo do app e do widget (12/12/2026)
Só apresentação: nenhum número, regra ou sinal mudou.
- **App:** o painel virou uma faixa no topo, na cor do status, com facetas low poly. Logo abaixo, o preço com um gráfico de 7 dias (velas de 1h), o cone da faixa provável de 24h e as linhas da virada (média de 20 dias) e do preço médio. Sinais D1 em três números (quanto subiu em 180 dias, mediana, pior queda no caminho); chances de queda em barras com o traço da chance normal (vermelho só quando a chance passa do normal); posição numa régua até o alvo. Motivos e placares ficam em "abrir para ler". Tema escuro com o laranja do Bitcoin; em telas largas, duas colunas.
- **Servidor:** `painel.movimento_7d.serie_1h` leva os fechamentos de 1h dos últimos 7 dias, só para desenhar o gráfico.
- **Widget (Scriptable):** pequeno (status, preço, posição e gráfico), médio (+ chances de queda em barras) e grande (+ frase do painel, faixa provável e sinais acesos). Fundo na cor do status e cores que funcionam no modo claro e no escuro.


## 23. Mesa do Satoshi — notícias e calendário como contexto (pré-registrado em 12/12/2026, antes de rodar)

### Origem
Ideia adaptada do artigo "How to Turn Grok Bot Into Your Own Bloomberg Terminal" (Roan, @RohOnChain, 26/08/2026): bots separados por papel (notícias, macro, alertas, posição, relatório, analista). O artigo não mostra nenhum resultado de trading e a pilha custa de US$ 300 a 500 por mês ou mais. Do artigo, o app aproveita **só a divisão de papéis**, com ferramentas grátis. Alertas, posição, macro e o resumo das 8h já existiam; faltavam **notícias** e um **chefe de mesa**.

### O que a pesquisa indicou (12/12/2026)
- **Eventos agendados** (decisão do Fed, CPI, payroll) aumentam a volatilidade do BTC na hora do anúncio, sem direção consistente. É a evidência mais forte.
- **Sentimento de notícias jornalísticas** quase não prevê direção. Um estudo de 2026 com sentimento gerado por IA a partir de notícias cripto **não melhorou um modelo HAR**, a mesma base do C2.
- Uma IA atual **não pode ser testada com notícias antigas**: ela pode ter "decorado" o que aconteceu depois. O único teste limpo é o **ao vivo**, a partir de um registro gravado no momento da coleta.
- Expectativa honesta: o calendário pode ajudar; a classificação por IA provavelmente não acrescenta nada além do C2.

### Regra
**Nada da Mesa entra no sinal, no nível ou no risco.** Tudo aparece como contexto, com o aviso "não entra no sinal", até passar no teste desta seção.

### Partes
| Parte | O que faz | Quando |
|---|---|---|
| Calendário | Datas de FOMC, CPI e payroll (`config/calendario_macro.json`, em UTC). Linha 📅 no painel, linha no widget nas últimas 24h, push ~1h antes e frase no resumo das 8h | Semana 1 (feito em 12/12/2026) |
| Teste GDELT | Teste retrospectivo abaixo | Semana 1 |
| Coleta de notícias | RSS (CoinDesk, Cointelegraph, Decrypt, Fed, SEC) de hora em hora, sem duplicar a mesma história, log mensal em `mesa/` no ramo `dados`, com o horário em que o app **viu** a notícia | Semana 2 |
| Classificação | Uma chamada por hora para o lote inteiro: tópico, impacto na volatilidade (baixo/médio/alto), direção (com "incerta" como padrão). Ordem: Gemini Flash-Lite grátis → Groq → Cloudflare → regras fixas sem IA | Semana 3 |
| Chefe de mesa | Texto curto que só narra os números do `signal.json`. Um verificador reprova qualquer número que não esteja nos dados e palavras como "compre"/"venda"; se reprovar, entra um texto-modelo fixo. A carteira nunca vai para a IA | Semana 4 |

### Teste retrospectivo GDELT (`src/teste_gdelt.py`, roda uma vez)
- **Pergunta:** num dia com volume anormal de notícias sobre bitcoin, a volatilidade das 24h seguintes fica acima do que o C2 já previa?
- **Dado:** GDELT, busca "bitcoin", participação diária (artigos ÷ total monitorado) desde 2017.
- **Variável:** z = log(participação de ontem ÷ mediana dos 30 dias anteriores).
- **Alvo:** e = log(volatilidade realizada nas 24h seguintes) − log(prevista pelo C2), às 00h UTC, com o C2 treinado só com os anos anteriores. Anos: 2021 a 2026.
- **Critério ("sinal de vida"):** b > 0 em e = a + b·z, com p < 0,05 unilateral (erro de Newey-West), **e** redução do erro fora da amostra em pelo menos 3 dos 5 anos de 2022 a 2026.
- **Qualquer resultado não entra no sinal.** Serve só para calibrar a expectativa do teste ao vivo.

#### Resultado (rodado em 12/12/2026, `docs/resultados/teste_gdelt.json`)
- **Passou no critério ("sinal de vida" = sim).** b = 0,060 (erro 0,023; t = 2,62; p = 0,004 unilateral), 2.082 dias de 2021 a 2026.
- **Fora da amostra:** ganho em 4 de 5 anos (2022: +0,2%; 2023: +0,7%; 2024: +0,4%; 2025: −0,6%; 2026: +0,1%).
- **Tamanho do efeito: pequeno.** Num dia com o dobro da atenção normal sobre bitcoin (z ≈ 0,7), a volatilidade do dia seguinte fica, em média, uns 4% acima do que o C2 previa. O erro cai menos de 1% por ano. É real, mas não muda nenhuma decisão.
- **Leitura:** o volume de notícias carrega um pouco de informação que o C2 não tem, o que dá alguma esperança ao H2 do teste ao vivo. Continua valendo a regra: **não entra no sinal**.
- **Como rodou:** a GDELT recusa os servidores do GitHub (HTTP 429). O download de 2020 a 2026 foi feito no computador do João, com o mesmo código (`python -m src.teste_gdelt`); faltam 2 dias na GDELT (01–02/12/2017), e janelas com ≥ 95% dos dias contam como completas.
- **Workflow removido (14/12/2026):** o `mesa_teste.yml` só falhava no GitHub pelo mesmo HTTP 429. Para rodar de novo, use o computador: `DATA_DIR=dados python -m src.teste_gdelt`.

### Coleta de notícias — regras (semana 2, decididas em 12/12/2026)
- **Programa:** `src/noticias.py`, workflow `news.yml`, de hora em hora no minuto 17. Só biblioteca padrão (RSS/Atom lidos com `xml.etree`). Sem chave e sem IA.
- **Fontes primárias:** CoinDesk, Cointelegraph (tag bitcoin), Decrypt, Fed (comunicados de política monetária), SEC (comunicados à imprensa). **Secundárias:** Bitcoin Magazine e The Block. Não usar CryptoPanic, CoinDesk Data/CryptoCompare nem GitHub Models (encerrados em 2026).
- **SEC:** exige um contato no cabeçalho do pedido. O contato fica no segredo `SEC_CONTATO` do GitHub (nunca no código, o repositório é público). Sem o segredo, a SEC pode recusar e isso aparece em `mesa/saude_fontes.csv`.
- **Rede:** 10 s de limite por pedido, 2 tentativas. Falha vai para `mesa/falhas.csv` (mesmo formato do `falhas.csv`; arquivo separado para a Mesa e a coleta de 15 min nunca disputarem o mesmo arquivo).
- **Mesma notícia:** URL limpa (sem `utm_*`, sem `#`, sem barra final) → `item_id` = sha1. Títulos parecidos (Jaccard ≥ 0,6 entre as palavras) vistos nas últimas 12h e publicados com até 12h de diferença = mesma história (`cluster_id`). Cada linha guarda `n_fontes`: quantos veículos diferentes já deram aquela história quando o app a viu.
- **Log:** `mesa/raw/AAAA-MM.jsonl` no ramo `dados`, uma linha por notícia nova: `item_id`, `cluster_id`, `n_fontes`, `fonte`, `url`, `titulo`, `resumo` (no máximo 300 caracteres, sem HTML), `published_at_utc`, `fetched_at_utc`, `lag_min`. **Nunca o texto completo** (repositório público). O carimbo oficial para o teste é `fetched_at_utc`, o momento em que o app viu a notícia.
- **Saúde:** `mesa/saude_fontes.csv` ganha uma linha por fonte a cada rodada (ok, itens, novos, tempo, erro). `mesa/noticias_status.json` guarda a última rodada.
- **Sem dados ≠ calmo:** se menos de 2 fontes primárias responderem, o status é "sem dados de notícias", nunca "calmo".
- **Não atrasa o sinal:** o `news.yml` roda em grupo de concorrência próprio (`mesa`), não no grupo `dados`. Se ficasse no mesmo grupo, a coleta de 15 min teria de esperar a Mesa, e o GitHub cancela uma execução que está na fila quando chega outra. Os dois gravam arquivos diferentes, e o `salvar_dados.sh` já tenta de novo quando o ramo anda no meio do caminho.
- **Pronto quando:** 7 dias seguidos sem buraco maior que 2h no `saude_fontes.csv` (`python -m src.noticias --checar`).

### Teste ao vivo de 6 meses (congelado quando a classificação começar)
- **Período:** do início da classificação (semana 3) até 30/06/2027. Prompt, esquema e limites não mudam; mudança vira "v2" e reinicia o relógio.
- **Alvo:** e = log(volatilidade realizada ÷ prevista pelo C2), em 4h e 24h, com as previsões **gravadas ao vivo** em `previsoes/`.
- **H1 (calendário):** janelas que começam até 4h antes de um evento agendado têm e médio > 0.
- **H2 (IA):** descontado o calendário, horas com pelo menos uma notícia de impacto "alto" têm e > 0.
- **H3 (direção, espera-se nulo):** a direção marcada pela IA acerta o sinal do retorno de 24h em mais de 50%.
- **Método:** regressão de e no calendário, no impacto alto e no número de veículos da mesma história; erro de Newey-West; α = 0,05 com correção para os 2 horizontes. Menos de 30 notícias "alto" fora do calendário → **inconclusivo**, não negativo.
- **Para entrar no sinal:** coeficiente significativo **e** melhora do Brier das chances de queda de 4h/24h ao aplicar um multiplicador simples de volatilidade (ajustado nos meses 1–4, testado nos meses 5–6). Depois, mais 3 meses no placar ao vivo antes de qualquer uso.
- **Robustez:** resultado separado por classificador (Gemini, reserva, regras), sem as horas com menos de 3 fontes no ar, e um placebo com a mesma hora uma semana antes.

### Na tela (sem caixa nova)
- **Página:** uma linha no painel, com "contexto, não entra no sinal".
- **Widget:** uma linha só quando há evento nas próximas 24h.
- **Push:** ~1h antes de cada evento e uma frase no resumo das 8h. Notícia de impacto alto: no máximo 1 push a cada 6h, só se 2 ou mais veículos noticiaram.

### Manutenção
- As datas de 2027 do Fed são provisórias até cada reunião anterior. O calendário vale até 10/12/2027; depois disso a linha avisa que está desatualizado.
- Planos grátis mudam sem aviso (em 2026: GitHub Models, CryptoPanic e CoinDesk Data acabaram; o Groq cai para 100 chamadas/dia em 14/12/2026). A cadeia de reservas existe por isso.

## 24. Disciplina de pesquisa e teste de robustez do D1 (pré-registrado em 12/12/2026, antes de rodar)

### Origem
Ideias aproveitadas de um guia de "mesa de pesquisa quant" com agentes do Claude Code (robô de trading em conta simulada, com kill switch). O projeto já fazia o principal (pré-registro, holdout usado uma vez, no máximo 3 variantes). Do guia entram só quatro coisas, que não criam sinal novo:

1. **Registro de hipóteses** (`docs/hipoteses.csv`): toda ideia testada numa linha, com o motivo da morte **em número**. Ideia morta (ou a mesma regra com outro parâmetro) não volta sem um motivo novo escrito aqui antes. Uma ideia nova ganha linha **antes** de rodar.
2. **Teste de olhar o futuro** (`tests/test_futuro.py`): os indicadores de cada modelo (A1, B1, C2 e D1) calculados no histórico inteiro têm de dar exatamente o mesmo valor que calculados sem os últimos 100 dias.
3. **Agente cético** (`.claude/agents/cetico.md`): antes de pré-registrar uma ideia, ele procura os 8 erros que fazem backtest mentir e as ideias mortas parecidas no registro. Ele só lê, nunca edita.
4. **Teste de robustez ("quebrador") dos sinais D1** (`src/robustez.py`, roda uma vez), descrito abaixo.

Ficou de fora: corretora, ordens e kill switch (o app não opera, só avisa), os 7 agentes (custo alto para um projeto com pausa em modelos novos) e o sandbox, que não roda no Windows.

### Por que testar o D1 de novo
O critério da seção 21 conta **dias**, não episódios. Um episódio longo (ex.: 110 dias em 2014–15) pesa 110 vezes mais que um de 3 dias. O João recebe o push no **primeiro dia** em que o sinal acende, então a pergunta prática é: comprar no dia em que acendeu deu certo em quantos episódios?

### Testes (fixados agora, com os mesmos limites da seção 21: compra ≥ 70% subiu e mediana acima do dia qualquer; venda ≥ 60% caiu e mediana abaixo)
| | O que faz | Passa se |
|---|---|---|
| **R1 — por episódio** | cada episódio vale 1: retorno de 180 dias comprando no dia seguinte ao 1º dia do episódio | os limites da seção 21 valem contando episódios |
| **R2 — sem o melhor episódio** | tira o episódio mais favorável (maior mediana de 180 dias para compra, menor para venda) e refaz a conta por dias | os limites da seção 21 continuam valendo (a regra dos 4 episódios não é reaplicada aqui) |
| **R3 — limites ±20%** | zona de valor nos 8% e 12% mais baixos (em vez de 10%); euforia MVRV nos 8% e 12% mais altos; euforia Mayer nos 4% e 6% mais altos (em vez de 5%); virada com média de 16 e 24 dias (em vez de 20) | o sinal passa na seção 21 (com os 4 episódios) em todas as variações |

**Robusto** = passa em R1, R2 e R3. Senão, **frágil**, com o teste que falhou.

### O que acontece com o resultado (decidido antes)
- Vai para esta seção, para `docs/resultados/robustez_d1.json` e para o registro de hipóteses.
- **Nada muda no app automaticamente.** Se algum sinal aceso no app sair frágil, o João decide se o app ganha um aviso. Nenhuma variante nova de sinal nasce deste teste: R3 só mede fragilidade, e o limite que der melhor **não** substitui o atual.

### Resultado (12/12/2026, `docs/resultados/robustez_d1.json`)
Antes de rodar, conferido que a regra com os limites originais dá exatamente o mesmo resultado da seção 21. Dia qualquer: mediana de **+32%** em 180 dias.

| Sinal | R1: por episódio (1º dia) | R2: sem o melhor episódio | R3: limites ±20% | Veredito |
|---|---|---|---|---|
| **C1 — Zona de valor** | subiu em 4 de 7 (57%), mediana **+14%** ❌ | sem 11/2018: subiu 74%, mediana +30% ❌ | ok | **frágil** |
| **C2 — + virada** | subiu em 5 de 6 (83%), mediana +47% ✅ | sem 02/2019: subiu 77%, mediana +46% ✅ | ok nas 4 | **robusto** |
| **C3 — + capitulação** | subiu em 2 de 3 (67%), mediana +14% ❌ | sem 03/2020: subiu 83%, mediana +55% ✅ | ok | **frágil** (só 3 episódios medidos) |
| V1 — Euforia (MVRV) | — | — | — | já não tinha passado |
| **V2 — Euforia (Mayer)** | caiu em 4 de 6 (67%), mediana -14% ✅ | sem 11/2017: caiu 83%, mediana -14% ✅ | ok | **robusto** |

**Leitura:**
- O **C1 sozinho engana.** Os 79% da seção 21 vêm de episódios longos (110 dias em 2014–15, 90 dias em 2022). Comprando no dia em que acendeu, deu certo em só 4 de 7 vezes, com mediana **pior que comprar num dia qualquer** (+14% contra +32%). Os episódios de 10/2014, 12/2014 e 06/2022 caíram uns 22% em 180 dias.
- O **C3** tem só 3 episódios com 180 dias de futuro; um deles (06/2022) caiu 23%. Pouco para confiar.
- O **C2 (virada)** e o **V2 (euforia)** aguentaram tudo. São os dois que o painel da seção 22 já usa como "SINAL DE COMPRA ACESO" e "SINAL DE VENDA".
- O painel trata a zona de valor (C1) como "esperando a virada", não como compra, então ele já estava do lado certo. O que fica enganoso é a linha do C1 e do C3 na lista de sinais acesos, com "subiu em 79%/85%".

**Decisão:** nada mudou no app. Fica com o João decidir se o C1 e o C3 ganham o aviso "frágil: comprando no 1º dia, deu certo em 4 de 7 (C1) / 2 de 3 (C3)" ou saem da lista de sinais acesos.

## 25. Mesa — liquidações e fluxo de compra e venda como contexto (decidido em 30/12/2026, antes de programar)

### Origem
Vídeo do @radaropensource sobre o **11Charts**, um terminal grátis de fluxo de ordens. O programa em si **não será usado**: só roda em Windows/Mac, não achamos no site uma forma de o robô puxar os dados, o GitHub não detecta código no repositório (parece só distribuir o app pronto) e o app não é assinado e se atualiza sozinho. Aproveitamos só a ideia, com os dados públicos da OKX, que já é fonte nossa.

### Dados (conferidos na API em 30/12/2026)
| Dado | Histórico grátis | Pasta no ramo `dados` |
|---|---|---|
| Liquidações do BTC-USDT-SWAP | só ~24h: o que não for gravado se perde | `liquidacoes/` (soma por janela de 15 min) |
| Volume agressor de compra e de venda, por hora | ~60 dias (1.440 horas) | `fluxo_1h/` |
| Volume agressor de compra e de venda, por dia (UTC) | Desde 03/02/2024 (1.061 dias em 30/12/2026). Antes disso a API devolve zero, que tratamos como falta de dado | `fluxo_1d/` |

### Regras
- **Nada disto entra no sinal, no nível ou no risco.** Só contexto, com o aviso na tela.
- Valores em BTC. "Comprados" = posições compradas (long) liquidadas; "vendidos" = posições vendidas (short) liquidadas.
- **Zero ≠ sem dado:** uma janela só é gravada (mesmo com zero) quando a API foi lida até o começo dela. Janela não lida fica em falta e é tentada de novo nas coletas seguintes, enquanto a OKX ainda tiver o dado (o app busca até 23h para trás).
- A tela só mostra o total de 24h com as 96 janelas completas. Faltando alguma, diz que está incompleto; nunca mostra soma parcial como se fosse o total.
- É **só a OKX**, não o mercado inteiro, e a tela diz isso.
- Falha vai para `falhas.csv` e `fontes_fora_do_ar` e não derruba a coleta. A leitura tem limite de tempo para não atrasar o sinal num dia de queda forte.

### Na tela
Uma linha na página, abaixo do calendário. Sem push e sem mudança no widget.

### Próximo passo (não feito)
Nenhuma hipótese foi testada. Qualquer teste (por exemplo, "liquidações altas aumentam a chance de queda") passa antes pelo agente cético, ganha a próxima linha do `hipoteses.csv` e é pré-registrado aqui. Expectativa honesta: ganho pequeno ou nulo.

---

*Versão base v0.1 fechada em 25/10/2026. Backtest A1 e etapa 2 (A2) em 05/12/2026. B1 pré-registrado e testado em 05/12/2026. Modo Acumulação pré-registrado e testado em 05/12/2026. Mesa do Satoshi pré-registrada em 12/12/2026. Seção 24 (registro de hipóteses e robustez do D1) em 12/12/2026. Seção 25 (liquidações e fluxo como contexto) em 30/12/2026.*
