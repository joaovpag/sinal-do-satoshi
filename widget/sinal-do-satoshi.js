// Sinal do Satoshi — widget para o app Scriptable (iPhone).
// As linhas vêm prontas do servidor (campo `widget` do signal.json): mudanças futuras
// aparecem sozinhas, sem precisar colar este código de novo.
// Tamanhos: pequeno (preço + 3 chances) e médio (tudo, mais a faixa provável de 24h).

const URL_SINAL = "https://raw.githubusercontent.com/joaovpag/sinal-do-satoshi/dados/signal.json";
const PAGINA = "https://joaovpag.github.io/sinal-do-satoshi/";

const COR = {
  verde: new Color("#3fb950"), vermelho: new Color("#f85149"), amarelo: new Color("#d29922"),
  cinza: new Color("#8b949e"), branco: Color.white(),
};

async function ler() {
  const req = new Request(URL_SINAL + "?t=" + Date.now());
  req.timeoutInterval = 15;
  return await req.loadJSON();
}

const usd = n => n == null ? "–" : "$" + Math.round(n).toLocaleString("en-US");
const pct = v => v == null ? "–" : (v > 0 ? "+" : "") + v.toFixed(1).replace(".", ",") + "%";

function texto(pilha, t, tamanho, cor, peso) {
  const x = pilha.addText(t);
  x.font = peso === "bold" ? Font.boldSystemFont(tamanho) : peso === "semi" ? Font.semiboldSystemFont(tamanho) : Font.mediumSystemFont(tamanho);
  x.textColor = cor || COR.branco;
  x.minimumScaleFactor = 0.6;
  x.lineLimit = 1;
  return x;
}

async function montar() {
  const familia = config.widgetFamily || "medium";
  const w = new ListWidget();
  const fundo = new LinearGradient();
  fundo.colors = [new Color("#1b2230"), new Color("#0d1117")];
  fundo.locations = [0, 1];
  w.backgroundGradient = fundo;
  w.url = PAGINA;
  w.setPadding(12, 14, 12, 14);

  let d;
  try {
    d = await ler();
  } catch (e) {
    texto(w, "Sem conexão com o signal.json", 12, COR.cinza);
    w.refreshAfterDate = new Date(Date.now() + 5 * 60000);
    return w;
  }
  const wd = d.widget || {};

  // topo: preço e variação de 24h
  const topo = w.addStack();
  topo.centerAlignContent();
  texto(topo, usd(d.preco_usd), familia === "small" ? 22 : 24, COR.branco, "bold");
  topo.addSpacer(6);
  texto(topo, pct(d.variacao_24h_pct), 12, d.variacao_24h_pct < 0 ? COR.vermelho : COR.verde, "semi");

  if (wd.posicao) {
    w.addSpacer(2);
    texto(w, wd.posicao.texto, 12, COR[wd.posicao.cor], "semi");
  }

  w.addSpacer(familia === "small" ? 4 : 6);
  if (wd.legenda) texto(w, wd.legenda, 9, COR.cinza);
  const linhas = wd.linhas || [{texto: wd.titulo || "–", cor: "cinza"}];
  for (const l of linhas) {
    w.addSpacer(1);
    texto(w, l.texto, familia === "small" ? 11 : 13, COR[l.cor] || COR.cinza, "semi");
  }

  if (familia !== "small") {
    const f = d.previsao && d.previsao.horizontes && d.previsao.horizontes["24h"];
    if (f) {
      w.addSpacer(3);
      texto(w, "24h provável: " + usd(f.faixa_80[0]) + " – " + usd(f.faixa_80[1]), 11, COR.cinza);
    }
  }

  w.addSpacer();
  const min = Math.round((Date.now() - new Date(d.atualizado_em)) / 60000);
  texto(w, min > 45 ? "dados de " + min + " min atrás" : "há " + min + " min · probabilidade, não certeza", 9, min > 45 ? COR.amarelo : COR.cinza);

  w.refreshAfterDate = new Date(Date.now() + 15 * 60000);
  return w;
}

const widget = await montar();
if (config.runsInWidget) {
  Script.setWidget(widget);
} else {
  await widget.presentMedium();
}
Script.complete();
