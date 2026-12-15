import unittest

from app import calculate_severity, heuristic_classify


class SeverityIndicatorTests(unittest.TestCase):
    def setUp(self):
        self.features = {
            "mean_r": 100,
            "mean_g": 100,
            "mean_b": 100,
            "std_r": 20,
            "std_g": 20,
            "std_b": 20,
            "brightness": 100,
            "contrast": 20,
            "blue_dominance": 0,
            "green_dominance": 0,
            "dark_ratio": 0.1,
            "white_ratio": 0.1,
        }

    def test_clear_water_is_low(self):
        score, level = calculate_severity("clear_water", 80, self.features)
        self.assertLess(score, 30)
        self.assertEqual(level, "Low")

    def test_score_can_reach_the_full_range(self):
        extreme_features = {
            **self.features,
            "dark_ratio": 1,
            "contrast": 255,
        }
        score, level = calculate_severity("oil_spills", 100, extreme_features)
        self.assertEqual(score, 100)
        self.assertEqual(level, "Critical")

    def test_score_is_always_bounded(self):
        score, _ = calculate_severity("plastic_debris", 100, {
            **self.features,
            "std_r": 255,
            "std_g": 255,
            "std_b": 255,
        })
        self.assertGreaterEqual(score, 0)
        self.assertLessEqual(score, 100)

    def test_person_image_is_not_classified_as_pollution(self):
        person_features = {
            **self.features,
            "skin_ratio": 0.20,
            "blue_water_ratio": 0.10,
        }
        category, confidence, scores = heuristic_classify(person_features)
        self.assertEqual(category, "uncertain_scene")
        self.assertGreaterEqual(confidence, 90)
        self.assertEqual(scores["plastic_debris"], 0.0)


if __name__ == "__main__":
    unittest.main()
