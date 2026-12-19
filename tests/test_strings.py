import unittest

from utils.strings import ExpressionHandler


class ExpressionHandlerTests(unittest.TestCase):
    def test_temporal_food_labels_have_vietnamese_display_names(self):
        self.assertEqual(ExpressionHandler.MAPPING["Tra_sua"], "Trà sữa")
        self.assertEqual(ExpressionHandler.MAPPING["Trao_tang"], "Trao tặng")


if __name__ == "__main__":
    unittest.main()
