// Sinal do Satoshi — widget para o app Scriptable (iPhone).
// Como instalar: veja README.md, seção "Widget no iPhone".
// Mostra preço, variação em 24h, o sinal calibrado e o risco de queda medido (campo `widget` do signal.json).

const URL_SINAL = "https://raw.githubusercontent.com/joaovpag/sinal-do-satoshi/dados/signal.json";
const PAGINA = "https://joaovpag.github.io/sinal-do-satoshi/";

const VERDE = new Color("#3fb950"), VERMELHO = new Color("#f85149"),
      AMARELO = new Color("#d29922"), CINZA = new Color("#8b949e");

async function ler() {
  const req = new Request(URL_SINAL + "?t=" + Date.now());
  req.timeoutInterval = 15;
  return await req.loadJSON();
}

function fmtUsd(n) {
  return n == null ? "–" : "$" + Math.round(n).toLocaleString("en-US");
}

function fmtPct(v) {
  return v == null ? "–" : (v > 0 ? "+" : "") + v.toFixed(1).replace(".", ",") + "%";
}

async function montar() {
  const w = new ListWidget();
  const fundo = new LinearGradient();
  fundo.colors = [new Color("#1b2230"), new Color("#0d1117")];
  fundo.locations = [0, 1];
  w.backgroundGradient = fundo;
  w.url = PAGINA;
  w.setPadding(14, 14, 14, 14);

  let d;
  try {
    d = await ler();
  } catch (e) {
    const t = w.addText("Sem conexão com o signal.json");
    t.font = Font.mediumSystemFont(12);
    t.textColor = CINZA;
    w.refreshAfterDate = new Date(Date.now() + 5 * 60000);
    return w;
  }

  const titulo = w.addText("₿ BITCOIN");
  titulo.font = Font.semiboldSystemFont(10);
  titulo.textColor = CINZA;

  const preco = w.addText(fmtUsd(d.preco_usd));
  preco.font = Font.boldRoundedSystemFont(24);
  preco.textColor = Color.white();
  preco.minimumScaleFactor = 0.6;

  const v = w.addText("24h " + fmtPct(d.variacao_24h_pct));
  v.font = Font.mediumSystemFont(12);
  v.textColor = d.variacao_24h_pct == null ? CINZA : d.variacao_24h_pct < 0 ? VERMELHO : VERDE;

  w.addSpacer();

  const cores = { COMPRA: VERDE, VENDE: VERMELHO, SEGURA: CINZA };
  const wd = d.widget || { titulo: (d.sinais && d.sinais.curto ? d.sinais.curto.acao : "–"), acao: "SEGURA" };
  const sinal = w.addText(wd.titulo);
  sinal.font = Font.boldSystemFont(12);
  sinal.textColor = cores[wd.acao] || CINZA;
  sinal.minimumScaleFactor = 0.7;
  if (wd.risco) {
    const r = w.addText(wd.risco);
    r.font = Font.mediumSystemFont(10);
    r.textColor = AMARELO;
    r.minimumScaleFactor = 0.7;
  }

  if (!wd.risco && d.alertas && d.alertas.length) {
    const a = w.addText("⚠︎ " + d.alertas[0].titulo);
    a.font = Font.mediumSystemFont(10);
    a.textColor = AMARELO;
    a.lineLimit = 2;
  }

  const min = Math.round((Date.now() - new Date(d.atualizado_em)) / 60000);
  const rod = w.addText(min > 45 ? "dados de " + min + " min atrás" : "há " + min + " min");
  rod.font = Font.systemFont(9);
  rod.textColor = min > 45 ? AMARELO : CINZA;

  w.refreshAfterDate = new Date(Date.now() + 15 * 60000);
  return w;
}

const widget = await montar();
if (config.runsInWidget) {
  Script.setWidget(widget);
} else {
  await widget.presentSmall();
}
Script.complete();
