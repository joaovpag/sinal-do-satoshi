// Sinal do Satoshi — widget para o app Scriptable (iPhone).
// Tudo vem do signal.json: status do painel, preço, gráfico de 7 dias, chances de queda e posição.
// Mudanças no servidor aparecem sozinhas, sem precisar colar este código de novo.
// Tamanhos: pequeno (status, preço e gráfico), médio (+ chances de queda) e grande (+ sinais e faixa provável).
// Funciona no modo claro e no escuro do iPhone.

const URL_SINAL = "https://raw.githubusercontent.com/joaovpag/sinal-do-satoshi/dados/signal.json";
const PAGINA = "https://joaovpag.github.io/sinal-do-satoshi/";

const din = (claro, escuro) => Color.dynamic(new Color(claro), new Color(escuro));
const COR = {
  verde: din("#1a7f37", "#3fb950"), vermelho: din("#cf222e", "#f2555a"), amarelo: din("#9a6700", "#e3b341"),
  cinza: din("#57606a", "#93a0b3"), branco: din("#0a0e15", "#eef2f7"), btc: new Color("#f7931a"),
  trilho: din("#e6e9ee", "#1e2735"), fraco: din("#a3adbb", "#5d6a7e"),
};
// para desenhar: DrawContext não aceita cor dinâmica, então usa tons que leem bem no claro e no escuro
const FIXA = {
  vermelho: new Color("#f2555a"), trilho: new Color("#8b949e", 0.22), fraco: new Color("#8b949e", 0.55),
  normal: new Color("#7d8899"),
};
const FUNDO_TOPO = {
  verde: ["#e3f5e6", "#10261a"], amarelo: ["#fbf1d6", "#2a2312"], vermelho: ["#fde4e4", "#2c1418"], cinza: ["#eef1f5", "#151c27"],
};

async function ler() {
  const req = new Request(URL_SINAL + "?t=" + Date.now());
  req.timeoutInterval = 15;
  return await req.loadJSON();
}

const usd = n => n == null ? "–" : "$" + Math.round(n).toLocaleString("en-US");
const usdK = n => n == null ? "–" : "$" + (n / 1000).toFixed(1).replace(".", ",") + "k";
const pct = (v, casas = 1) => v == null ? "–" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(casas).replace(".", ",") + "%";
const semEmoji = t => (t || "").replace(/^[^\p{L}\p{N}]+/u, "").trim();

function texto(pilha, t, tamanho, cor, peso) {
  const x = pilha.addText(t);
  x.font = peso === "preco" ? Font.boldRoundedSystemFont(tamanho)
    : peso === "bold" ? Font.boldSystemFont(tamanho)
    : peso === "semi" ? Font.semiboldSystemFont(tamanho) : Font.mediumSystemFont(tamanho);
  x.textColor = cor || COR.branco;
  x.minimumScaleFactor = 0.6;
  x.lineLimit = 1;
  return x;
}

// gráfico de 7 dias (linha laranja) com o cone da faixa provável de 24h
function grafico(d, largura, altura, comCone) {
  const mv = d.painel && d.painel.movimento_7d, serie = mv && mv.serie_1h;
  if (!serie || !serie.fechamentos || serie.fechamentos.length < 3) return null;
  const pts = serie.fechamentos.slice();
  if (d.preco_usd) pts.push(d.preco_usd);
  const f = comCone && d.previsao && d.previsao.horizontes && d.previsao.horizontes["24h"];
  const futuro = f ? Math.round(pts.length * 24 / 168) : 0;
  const total = pts.length - 1 + futuro;
  const ys = pts.concat(f ? f.faixa_80 : []);
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const folga = (hi - lo) * 0.08 || 1; lo -= folga; hi += folga;
  const esc = 3; // desenha em 3x para ficar nítido
  const W = largura * esc, H = altura * esc;
  const x = i => i / total * (W - 4 * esc) + 2 * esc;
  const y = v => (hi - v) / (hi - lo) * H;
  const c = new DrawContext();
  c.size = new Size(W, H);
  c.opaque = false;
  c.respectScreenScale = false;
  const ult = pts.length - 1;
  // área suave sob a linha
  const area = new Path();
  area.move(new Point(x(0), H));
  pts.forEach((p, i) => area.addLine(new Point(x(i), y(p))));
  area.addLine(new Point(x(ult), H));
  area.closeSubpath();
  c.addPath(area);
  c.setFillColor(new Color("#f7931a", 0.14));
  c.fillPath();
  if (f) {
    const cone = new Path();
    cone.move(new Point(x(ult), y(pts[ult])));
    cone.addLine(new Point(x(total), y(f.faixa_80[1])));
    cone.addLine(new Point(x(total), y(f.faixa_80[0])));
    cone.closeSubpath();
    c.addPath(cone);
    c.setFillColor(new Color("#f7931a", 0.22));
    c.fillPath();
  }
  const linha = new Path();
  pts.forEach((p, i) => i ? linha.addLine(new Point(x(i), y(p))) : linha.move(new Point(x(i), y(p))));
  c.addPath(linha);
  c.setStrokeColor(COR.btc);
  c.setLineWidth(2 * esc);
  c.strokePath();
  const r = 3.5 * esc;
  c.setFillColor(COR.btc);
  c.fillEllipse(new Rect(x(ult) - r, y(pts[ult]) - r, 2 * r, 2 * r));
  return c.getImage();
}

// barra de chance: preenchimento = chance agora; traço = chance normal
function barra(chance, normal, largura) {
  const esc = 3, W = largura * esc, H = 6 * esc, A = 10 * esc;
  const c = new DrawContext();
  c.size = new Size(W, A);
  c.opaque = false;
  c.respectScreenScale = false;
  const topo = (A - H) / 2;
  const trilho = new Path();
  trilho.addRoundedRect(new Rect(0, topo, W, H), H / 2, H / 2);
  c.addPath(trilho);
  c.setFillColor(FIXA.trilho);
  c.fillPath();
  const w = Math.max(H, Math.min(1, chance) * W);
  const cheio = new Path();
  cheio.addRoundedRect(new Rect(0, topo, w, H), H / 2, H / 2);
  c.addPath(cheio);
  c.setFillColor(chance > normal * 1.05 ? FIXA.vermelho : FIXA.fraco);
  c.fillPath();
  c.setFillColor(FIXA.normal);
  c.fillRect(new Rect(Math.min(W - 2 * esc, normal * W), 0, 2 * esc, A));
  return c.getImage();
}

function chances(d) {
  const hz = d.previsao && d.previsao.horizontes;
  if (!hz) return [];
  // a queda do meio de cada prazo (4h: 2%, 24h: 3%, 7d: 7%), a mesma das linhas do servidor
  return [["4h", hz["4h"]], ["24h", hz["24h"]], ["7d", hz["7d"]]].filter(([, h]) => h && h.quedas && h.quedas.length)
    .map(([nome, h]) => ({nome, q: h.quedas[Math.min(1, h.quedas.length - 1)]}));
}

function linhaChance(pai, item, larguraBarra, fonte) {
  const l = pai.addStack();
  l.centerAlignContent();
  const n = l.addStack();
  n.size = new Size(fonte * 4.6, 0);
  texto(n, item.nome + " −" + item.q.queda_pct + "%", fonte, COR.cinza, "medium");
  n.addSpacer();
  l.addSpacer(6);
  const img = l.addImage(barra(item.q.chance, item.q.normal, larguraBarra));
  img.imageSize = new Size(larguraBarra, 10);
  l.addSpacer(6);
  texto(l, Math.round(item.q.chance * 100) + "%", fonte, item.q.chance > item.q.normal * 1.05 ? COR.vermelho : COR.branco, "semi");
  l.addSpacer();
}

function cabecalho(w, d, pn, fonte) {
  const s = w.addStack();
  s.centerAlignContent();
  const sim = SFSymbol.named("bitcoinsign.circle.fill");
  const ic = s.addImage(sim.image);
  ic.tintColor = COR.btc;
  ic.imageSize = new Size(fonte + 3, fonte + 3);
  s.addSpacer(5);
  const linha0 = (d.widget && d.widget.linhas && d.widget.linhas[0]) || {texto: pn ? pn.status : "–", cor: "cinza"};
  texto(s, semEmoji(linha0.texto), fonte, COR[linha0.cor] || COR.cinza, "bold");
  return s;
}

function precoBloco(pai, d, tamanho) {
  const s = pai.addStack();
  s.layoutVertically();
  texto(s, usd(d.preco_usd), tamanho, COR.branco, "preco");
  const v = s.addStack();
  v.centerAlignContent();
  texto(v, pct(d.variacao_24h_pct) + " 24h", tamanho * 0.48, d.variacao_24h_pct < 0 ? COR.vermelho : COR.verde, "semi");
  const ps = d.widget && d.widget.posicao;
  if (ps) texto(s, ps.texto, tamanho * 0.46, COR[ps.cor] || COR.cinza, "medium");
  return s;
}

function rodape(w, d, curto) {
  const min = Math.round((Date.now() - new Date(d.atualizado_em)) / 60000);
  const velho = min > 45;
  texto(w, velho ? "dados de " + min + " min atrás" : curto ? "há " + min + " min" : "há " + min + " min · probabilidade, não certeza",
    9, velho ? COR.amarelo : COR.cinza, "medium");
}

async function montar() {
  const familia = config.widgetFamily || "medium";
  const w = new ListWidget();
  w.url = PAGINA;

  let d;
  try {
    d = await ler();
  } catch (e) {
    w.backgroundColor = din("#ffffff", "#0a0e15");
    w.setPadding(14, 14, 14, 14);
    texto(w, "Sem conexão com o signal.json", 12, COR.cinza);
    w.refreshAfterDate = new Date(Date.now() + 5 * 60000);
    return w;
  }
  const pn = d.painel;
  const tom = (pn && pn.cor) || "cinza";
  const fundo = new LinearGradient();
  const [claro, escuro] = FUNDO_TOPO[tom] || FUNDO_TOPO.cinza;
  fundo.colors = [din(claro, escuro), din("#ffffff", "#0a0e15")];
  fundo.locations = [0, 0.75];
  w.backgroundGradient = fundo;

  if (familia === "small") {
    w.setPadding(12, 12, 10, 12);
    cabecalho(w, d, pn, 11);
    w.addSpacer(6);
    precoBloco(w, d, 22);
    w.addSpacer(6);
    const g = grafico(d, 130, 34, false);
    if (g) { const im = w.addImage(g); im.imageSize = new Size(130, 34); }
    w.addSpacer();
    rodape(w, d, true);
  } else if (familia === "large") {
    w.setPadding(16, 16, 14, 16);
    cabecalho(w, d, pn, 14);
    if (pn && pn.frase) {
      w.addSpacer(4);
      const fr = texto(w, pn.frase, 12, COR.cinza, "medium");
      fr.lineLimit = 3;
    }
    w.addSpacer(10);
    precoBloco(w, d, 30);
    w.addSpacer(8);
    const g = grafico(d, 300, 92, true);
    if (g) { const im = w.addImage(g); im.imageSize = new Size(300, 92); }
    const f = d.previsao && d.previsao.horizontes && d.previsao.horizontes["24h"];
    if (f) { w.addSpacer(2); texto(w, "24h provável: " + usd(f.faixa_80[0]) + " a " + usd(f.faixa_80[1]), 11, COR.cinza, "medium"); }
    w.addSpacer(10);
    texto(w, "Chance de cair (traço = normal)", 10, COR.cinza, "semi");
    for (const it of chances(d)) { w.addSpacer(4); linhaChance(w, it, 170, 12); }
    const s1 = d.sinais_d1;
    if (s1 && s1.acesos && s1.acesos.length) {
      w.addSpacer(10);
      for (const a of s1.acesos.slice(0, 2)) {
        const l = w.addStack();
        l.centerAlignContent();
        texto(l, (a.tipo === "compra" ? "● COMPRA · " : "● VENDA · ") + a.nome, 12, a.tipo === "compra" ? COR.verde : COR.vermelho, "semi");
        l.addSpacer(6);
        if (a.subiu_180d != null) texto(l, Math.round((a.tipo === "compra" ? a.subiu_180d : 1 - a.subiu_180d) * 100) + "% em 180d", 11, COR.cinza, "medium");
        w.addSpacer(2);
      }
    }
    w.addSpacer();
    rodape(w, d, false);
  } else {
    w.setPadding(14, 14, 12, 14);
    cabecalho(w, d, pn, 12);
    w.addSpacer(8);
    const corpo = w.addStack();
    const esq = corpo.addStack();
    esq.layoutVertically();
    precoBloco(esq, d, 24);
    esq.addSpacer(6);
    const g = grafico(d, 128, 40, true);
    if (g) { const im = esq.addImage(g); im.imageSize = new Size(128, 40); }
    corpo.addSpacer(12);
    const dir = corpo.addStack();
    dir.layoutVertically();
    texto(dir, "chance de cair", 9, COR.cinza, "semi");
    const lista = chances(d);
    if (lista.length) for (const it of lista) { dir.addSpacer(5); linhaChance(dir, it, 54, 11); }
    else for (const l of ((d.widget && d.widget.linhas) || []).slice(1)) { dir.addSpacer(3); texto(dir, semEmoji(l.texto), 11, COR[l.cor] || COR.cinza, "semi"); }
    const ms = d.mesa && d.mesa.linha_widget;
    if (ms) { dir.addSpacer(5); texto(dir, ms, 10, COR.cinza, "medium"); }
    w.addSpacer();
    rodape(w, d, false);
  }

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
