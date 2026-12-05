"""Regression tests for descriptive simulation statistics, not clinical validation."""
import json
import unittest
import numpy as np
import uncertainty


class DemoSummaryTests(unittest.TestCase):
    def test_known_percentiles(self):
        s = uncertainty.summarize_demo_samples(np.arange(21), 5)
        self.assertEqual((s['p05_kpa'], s['p95_kpa']), (1., 19.))

    def test_mean_and_population_sd(self):
        s = uncertainty.summarize_demo_samples(np.array([0., 2.]), 1)
        self.assertEqual((s['mean_kpa'], s['std_kpa']), (1., 1.))

    def test_inclusive_deviation_count(self):
        s = uncertainty.summarize_demo_samples(np.arange(5), 2)
        self.assertEqual(s['outside_threshold_count'], 2)
        self.assertEqual(s['outside_threshold_fraction'], 0.4)

    def test_reject_invalid_samples(self):
        for a in ([], [np.nan], [np.inf], [[1, 2]]):
            with self.subTest(a=a), self.assertRaises(ValueError):
                uncertainty.summarize_demo_samples(a, 1)

    def test_reject_invalid_threshold(self):
        for threshold in (0, -1, np.nan, np.inf):
            with self.subTest(threshold=threshold), self.assertRaises(ValueError):
                uncertainty.summarize_demo_samples([1, 2], threshold)

    def test_zero_stress(self):
        s = uncertainty.monte_carlo_stress_bounds((0, 0, 0), 0.2, 0)['sample_summary']
        self.assertEqual(s['std_kpa'], 0)
        self.assertEqual(s['outside_threshold_count'], 0)

    def test_api_legacy_compatibility_and_provenance(self):
        r = uncertainty.monte_carlo_stress_bounds((0.2, 0.1, 0), 0.2, 3, n_samples=20)
        s = r['sample_summary']
        self.assertEqual(s['method'], 'mean_anchored_analytic_demo')
        self.assertIs(s['clinical_validation'], False)
        self.assertEqual(s['n_samples'], 20)
        self.assertAlmostEqual(s['p05_kpa'], r['ci_95_low'], places=3)
        self.assertAlmostEqual(s['p95_kpa'], r['ci_95_high'], places=3)
        self.assertAlmostEqual(s['mean_kpa'], r['mu_kpa'], places=3)
        self.assertAlmostEqual(s['std_kpa'], r['sigma_kpa'], places=3)
        self.assertEqual(s['outside_threshold_fraction'], s['outside_threshold_count']/20)
        json.dumps(r, allow_nan=False)

    def test_seeded_reproducibility(self):
        args = ((0.2, 0.1, 0), 0.2, 3)
        a = uncertainty.monte_carlo_stress_bounds(*args)['sample_summary']
        b = uncertainty.monte_carlo_stress_bounds(*args)['sample_summary']
        self.assertEqual(a, b)


if __name__ == '__main__':
    unittest.main()
