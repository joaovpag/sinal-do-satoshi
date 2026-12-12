"""Testes sem internet da coleta de notícias da Mesa (src/noticias.py)."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>
<item><title>Fed holds rates steady as Bitcoin slips</title>
<link>https://news.example.com/a/?utm_source=rss&amp;id=7</link>
<description>&lt;p&gt;The &lt;b&gt;Fed&lt;/b&gt; kept rates.&lt;/p&gt;</description>
<pubDate>Sat, 12 Dec 2026 14:30:00 +0000</pubDate></item>
<item><title>SEC approves new spot ETF</title><link>https://news.example.com/b</link>
<pubDate>Sat, 12 Dec 2026 13:00:00 GMT</pubDate></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>y</title>
<entry><title>Fed holds rates steady while Bitcoin slips</title>
<link rel="alternate" href="https://other.example.org/fed-holds"/>
<summary>Short.</summary><updated>2026-12-12T14:45:00Z</updated></entry>
</feed>"""

AGORA = datetime(2026, 12, 12, 15, 17, tzinfo=timezone.utc)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["DATA_DIR"] = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()


class TestFeed(Base):
    def test_rss(self):
        from src.noticias import ler_feed
        itens = ler_feed(RSS)
        self.assertEqual(len(itens), 2)
        self.assertEqual(itens[0]["resumo"], "The Fed kept rates.")
        self.assertEqual(itens[0]["publicado"], datetime(2026, 12, 12, 14, 30, tzinfo=timezone.utc))

    def test_atom(self):
        from src.noticias import ler_feed
        it = ler_feed(ATOM)[0]
        self.assertEqual(it["url"], "https://other.example.org/fed-holds")
        self.assertEqual(it["publicado"].hour, 14)

    def test_url_canonica(self):
        from src.noticias import id_item, url_canonica
        self.assertEqual(url_canonica("HTTPS://News.Example.com/a/?utm_source=rss&id=7#x"),
                         "https://news.example.com/a?id=7")
        self.assertEqual(id_item("https://x.com/a/?utm_medium=y"), id_item("https://x.com/a"))


class TestRodada(Base):
    def _baixar(self, mapa):
        def f(nome, url):
            if nome not in mapa:
                raise RuntimeError("HTTP 503")
            return mapa[nome]
        return f

    def test_cluster_e_sem_duplicar(self):
        from src import noticias
        st = noticias.rodar(AGORA, self._baixar({"coindesk": RSS, "decrypt": ATOM}))
        self.assertEqual(st["status"], "ok")
        self.assertEqual(st["novos"], 3)
        arq = os.path.join(self.tmp.name, "mesa", "raw", "2026-12.jsonl")
        with open(arq, encoding="utf-8") as f:
            linhas = [json.loads(l) for l in f]
        fed = [l for l in linhas if "Fed" in l["titulo"]]
        self.assertEqual(fed[0]["cluster_id"], fed[1]["cluster_id"])  # mesma história, 2 veículos
        self.assertEqual(fed[1]["n_fontes"], 2)
        self.assertEqual(fed[0]["lag_min"], 47.0)
        self.assertEqual(fed[0]["fetched_at_utc"], "2026-12-12T15:17:00Z")
        # Segunda rodada: nada novo
        st2 = noticias.rodar(AGORA + timedelta(hours=1), self._baixar({"coindesk": RSS, "decrypt": ATOM}))
        self.assertEqual(st2["novos"], 0)

    def test_sem_dados_nunca_calmo(self):
        from src import noticias
        st = noticias.rodar(AGORA, self._baixar({"coindesk": RSS, "theblock": ATOM}))
        self.assertEqual(st["status"], "sem_dados")
        self.assertEqual(st["texto"], "sem dados de notícias")
        self.assertIn("sec", st["fontes_fora_do_ar"])
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "mesa", "falhas.csv")))

    def test_checar_buraco(self):
        from src import noticias
        for h in range(0, 7 * 24 + 1):
            if 50 <= h < 53:  # buraco de 3h
                continue
            noticias.rodar(AGORA - timedelta(days=7) + timedelta(hours=h), self._baixar({}))
        r = noticias.checar(AGORA + timedelta(minutes=30))
        self.assertFalse(r["pronto"])
        self.assertEqual(r["maior_buraco_h"], 4.0)


if __name__ == "__main__":
    unittest.main()
