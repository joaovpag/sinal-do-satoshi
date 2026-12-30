# Sinal do Satoshi

Uso pessoal, não comercial. Diz **COMPRA, SEGURA ou VENDE** Bitcoin em três horizontes, com confiança de 1 a 5, e foco em proteger contra quedas.

- Planejamento completo: [`docs/sinal-do-satoshi.md`](docs/sinal-do-satoshi.md)
- Etapa atual (Fundação): [`docs/fundacao.md`](docs/fundacao.md)

## Como funciona agora

O GitHub Actions roda a cada 15 minutos (`.github/workflows/coleta.yml`):

1. Coleta velas de preço (Coinbase, reserva Kraken) em 15m, 1h e 1d.
2. Coleta funding rate e open interest de OKX, Deribit e Hyperliquid, e liquidações e volume agressor da OKX (só contexto, seção 25).
3. Grava tudo em CSV no ramo [`dados`](../../tree/dados) e publica o `signal.json`.
4. Manda alertas de movimento forte para o iPhone (ntfy). São fatos, não sinal.

Na primeira execução, ele também baixa o histórico longo de preço (desde 2015) e de funding.

**signal.json:** https://raw.githubusercontent.com/joaovpag/sinal-do-satoshi/dados/signal.json

O sinal vem do placar por família (técnico + funding), com a confiança limitada ao que passou no backtest fora da amostra. Resultado em [`docs/sinal-do-satoshi.md`](docs/sinal-do-satoshi.md), seção 15. Hoje só **COMPRA 7 dias nível 2** está liberado; o resto aparece como SEGURA com o risco de queda medido. O risco de queda de 24h e 7 dias vem do modelo B1 (probabilidade calibrada, seção 17).

## Configurar (uma vez só)

### 1. Agendador externo (o GitHub sozinho está pulando coletas)
1. GitHub → foto do perfil → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
   - Nome: `cron-sinal`. Validade: 1 ano.
   - Repository access: **Only select repositories** → `sinal-do-satoshi`.
   - Permissions → Repository → **Actions: Read and write**. Nada mais.
   - Copie o token (começa com `github_pat_`).
2. Crie conta grátis em **cron-job.org** → **Create cronjob**:
   - URL: `https://api.github.com/repos/joaovpag/sinal-do-satoshi/actions/workflows/coleta.yml/dispatches`
   - Schedule: a cada 15 minutos.
   - Aba **Advanced**: método **POST**; cabeçalhos `Authorization: Bearer SEU_TOKEN`, `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`; corpo `{"ref":"main"}`.
   - **Test run** deve responder `204`.

### 2. Alertas no iPhone (ntfy)
1. Instale o app **ntfy** e toque em **+** → assine um tópico com um nome difícil de adivinhar (ex.: `satoshi-joao-8k2q9x`). Quem souber o nome lê os alertas.
2. No GitHub: **Settings → Secrets and variables → Actions → New repository secret** → nome `NTFY_TOPICO`, valor = o nome do tópico.

### 3. Página
**Settings → Pages** → Source: *Deploy from a branch* → `main`, pasta `/docs` → Save. Em ~1 min fica em https://joaovpag.github.io/sinal-do-satoshi/ (no Safari: Compartilhar → *Adicionar à Tela de Início*).

### 4. Widget no iPhone
1. Instale o app **Scriptable** → **+** → cole o conteúdo de [`widget/sinal-do-satoshi.js`](widget/sinal-do-satoshi.js) → nomeie "Sinal do Satoshi".
2. Tela de início → segure → **+** → Scriptable → tamanho pequeno → toque no widget → Script: "Sinal do Satoshi".

## Rodar no computador

```bash
DATA_DIR=dados python -m src.testar_fontes     # testa as fontes
DATA_DIR=dados python -m src.coletar           # uma coleta
DATA_DIR=dados python -m src.backtest          # backtest + calibracao.json (inclui o modelo B1)
DATA_DIR=dados python -m src.probabilidade dev # compara variantes do B1 (o holdout já foi usado)
DATA_DIR=dados python -m src.robustez          # robustez dos sinais D1 (roda uma vez, seção 24)
python -m unittest discover -s tests -t .      # testes sem internet
```

Só usa a biblioteca padrão do Python (3.11+).
