import unittest

from tests.skills.wallet._wallet import part

invoice, problem = part("engine.invoice"), part("problem")
MARK = "0001020304050607080900010203040506070809000102030405060708090102"
SPECIFIED = (
    "lnbc2500u1pvjluezsp5zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zygspp5qqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqypqdq5xysxxatsyp3k7enxv4jsxqzpu"
    "9qrsgquk0rl77nj30yxdy8j9vdx85fkpmdla2087ne0xh8nhedh8w27kyke0lp53ut353s06fv3qfegext0eh0ymjpf39tuven09sam30g4vgpfna3rh"
)


class Invoice(unittest.TestCase):
    def test_the_example_of_the_specification_is_read(self):
        self.assertEqual((250_000_000, MARK), invoice.read_invoice(SPECIFIED))

    def test_one_wrong_letter_is_refused(self):
        for place in (6, 30, 90, len(SPECIFIED) - 1):
            letter = "q" if SPECIFIED[place] != "q" else "p"
            with self.subTest(place=place), self.assertRaises(problem.Refused):
                invoice.read_invoice(SPECIFIED[:place] + letter + SPECIFIED[place + 1 :])

    def test_an_invoice_without_an_amount_is_refused(self):
        with self.assertRaises(problem.Refused):
            invoice.read_invoice(SPECIFIED.replace("lnbc2500u", "lnbc"))
        with self.assertRaises(problem.Refused):
            invoice.read_invoice("lnbc")


if __name__ == "__main__":
    unittest.main()
