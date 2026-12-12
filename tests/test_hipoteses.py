"""O registro de hipóteses (docs/hipoteses.csv, seção 24) continua bem formado.

Toda ideia morta tem o motivo escrito; ids não se repetem nem somem do meio.
"""
import csv
import unittest
from pathlib import Path

ARQ = Path(__file__).resolve().parent.parent / "docs" / "hipoteses.csv"
COLUNAS = ["id", "data", "secao", "ideia", "familia", "regra_principal", "resultado",
           "por_que_morreu", "status", "observacao"]
STATUS = {"proposta", "em_teste", "morta", "ao_vivo", "contexto", "pausada", "substituida"}


class TestHipoteses(unittest.TestCase):
    def setUp(self):
        with open(ARQ, encoding="utf-8-sig", newline="") as f:
            self.leitor = csv.reader(f, delimiter=";")
            self.cab = next(self.leitor)
            self.linhas = list(self.leitor)

    def test_colunas(self):
        self.assertEqual(self.cab, COLUNAS)
        for l in self.linhas:
            self.assertEqual(len(l), len(COLUNAS), f"{l[0]}: {len(l)} colunas (tem ';' dentro do texto?)")

    def test_ids_em_sequencia(self):
        ids = [l[0] for l in self.linhas]
        self.assertEqual(ids, [f"H-{n:03d}" for n in range(1, len(ids) + 1)], "id repetido, fora de ordem ou apagado")

    def test_campos(self):
        for l in self.linhas:
            r = dict(zip(COLUNAS, l))
            self.assertRegex(r["data"], r"^\d{4}-\d{2}-\d{2}$", r["id"])
            self.assertIn(r["status"], STATUS, r["id"])
            self.assertTrue(r["ideia"] and r["regra_principal"], r["id"])
            if r["status"] in ("morta", "substituida"):
                self.assertTrue(r["por_que_morreu"], f'{r["id"]}: morta sem motivo')
                self.assertRegex(r["por_que_morreu"], r"\d", f'{r["id"]}: o motivo tem de ter número')


if __name__ == "__main__":
    unittest.main()
