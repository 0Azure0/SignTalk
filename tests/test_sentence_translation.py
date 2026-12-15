import tempfile
import unittest
from pathlib import Path

from utils.sentence_translation import SentenceTranslator


class SentenceTranslatorTests(unittest.TestCase):
    def setUp(self):
        self.translator = SentenceTranslator(
            [
                ("Tôi 19 tuổi .", "Tôi tuổi 19 ."),
                ("Bạn tên gì ?", "Bạn tên gì ?"),
                ("Tôi học ở trường .", "Tôi học trường ."),
            ]
        )

    def test_translates_an_exact_vsl_sequence(self):
        result = self.translator.translate(["Tôi", "tuổi", "19"])

        self.assertTrue(result["matched"])
        self.assertEqual(result["translation"], "Tôi 19 tuổi.")
        self.assertEqual(result["similarity"], 1.0)

    def test_normalizes_accents_and_underscored_labels(self):
        result = self.translator.translate(["TÔI", "tuổi_19"])

        self.assertEqual(result["translation"], "Tôi 19 tuổi.")

    def test_rejects_a_sequence_with_no_close_corpus_match(self):
        result = self.translator.translate(["mặt trăng", "cửa xanh"])

        self.assertFalse(result["matched"])
        self.assertIsNone(result["translation"])

    def test_skips_pairs_without_lexical_vsl_tokens(self):
        translator = SentenceTranslator(
            [
                ("Câu hợp lệ .", "Câu VSL ."),
                ("Rất đẹp .", "."),
            ]
        )

        self.assertEqual(translator.skipped_pair_count, 1)
        self.assertEqual(
            translator.translate(["Câu", "VSL"])["translation"],
            "Câu hợp lệ.",
        )

    def test_does_not_choose_between_equally_common_translations(self):
        translator = SentenceTranslator(
            [
                ("Tôi mười chín tuổi .", "Tôi tuổi 19 ."),
                ("Tôi 19 năm .", "Tôi tuổi 19 ."),
            ]
        )

        result = translator.translate(["Tôi", "tuổi", "19"])

        self.assertTrue(result["ambiguous"])
        self.assertFalse(result["matched"])
        self.assertIsNone(result["translation"])

    def test_loads_aligned_utf8_text_files(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            vietnamese_path = Path(temporary_directory) / "Vie10k.txt"
            vsl_path = Path(temporary_directory) / "VSL10k.txt"
            vietnamese_path.write_text("Tôi 19 tuổi .\n", encoding="utf-8")
            vsl_path.write_text("Tôi tuổi 19 .\n", encoding="utf-8")

            translator = SentenceTranslator.from_files(
                vietnamese_path,
                vsl_path,
            )

        self.assertEqual(
            translator.translate(["Tôi", "tuổi", "19"])["translation"],
            "Tôi 19 tuổi.",
        )


if __name__ == "__main__":
    unittest.main()
