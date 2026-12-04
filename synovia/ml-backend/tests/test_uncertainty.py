"""Unit tests for uncertainty.py: Monte Carlo stress bounds and recovery curves.

Both functions use fixed-seed generators, so outputs are reproducible.
"""
import math

import pytest

from uncertainty import monte_carlo_stress_bounds, recovery_curve


# --- monte_carlo_stress_bounds -----------------------------------------------------------

@pytest.fixture
def bounds():
    return monte_carlo_stress_bounds((0.2, 0.1, 0.0), 0.2, base_stress_kpa=3.0)


def test_mean_is_anchored_to_the_solver_stress(bounds):
    """The samples are rescaled so their mean equals base_stress_kpa."""
    assert bounds["mu_kpa"] == pytest.approx(3.0, abs=1e-3)


def test_interval_and_spread_are_well_formed(bounds):
    assert bounds["sigma_kpa"] >= 0
    assert bounds["ci_95_low"] <= bounds["mu_kpa"] <= bounds["ci_95_high"]
    assert all(math.isfinite(v) for v in bounds.values() if isinstance(v, float))


def test_scores_stay_in_their_documented_ranges(bounds):
    assert 0.0 <= bounds["chebyshev_bound"] <= 1.0
    assert 10.0 <= bounds["confidence_pct"] <= 99.0
    assert 0.0 <= bounds["hallucination_risk_pct"] <= 95.0


def test_chebyshev_bound_matches_its_formula(bounds):
    """bound = min(1, sigma^2 / eps^2) with eps = max(0.5, 0.3 * mu)."""
    eps = max(0.5, bounds["mu_kpa"] * 0.3)
    assert bounds["epsilon_kpa"] == pytest.approx(eps, abs=1e-3)
    assert bounds["chebyshev_bound"] == pytest.approx(min(1.0, bounds["sigma_kpa"] ** 2 / eps ** 2), abs=2e-3)


def test_results_are_reproducible():
    a = monte_carlo_stress_bounds((0.0, 0.3, 0.0), 0.25, 2.0)
    b = monte_carlo_stress_bounds((0.0, 0.3, 0.0), 0.25, 2.0)
    assert a == b


def test_zero_base_stress_gives_zero_spread_not_nan():
    r = monte_carlo_stress_bounds((0.0, 0.0, 0.0), 0.2, 0.0)
    assert r["mu_kpa"] == 0.0 and r["sigma_kpa"] == 0.0 and r["chebyshev_bound"] == 0.0


def test_spread_scales_with_the_base_stress():
    lo = monte_carlo_stress_bounds((0.2, 0.0, 0.0), 0.2, 1.0)
    hi = monte_carlo_stress_bounds((0.2, 0.0, 0.0), 0.2, 10.0)
    assert hi["sigma_kpa"] == pytest.approx(10 * lo["sigma_kpa"], rel=1e-2)


@pytest.mark.xfail(strict=True, reason="BUG: noise_sigma is accepted but never used; the perturbation "
                   "sizes are hard-coded (E ±20%, nu ±0.03, radius ±15%), so more input noise does not "
                   "widen the uncertainty")
def test_more_input_noise_gives_more_uncertainty():
    lo = monte_carlo_stress_bounds((0.2, 0.0, 0.0), 0.2, 3.0, noise_sigma=0.01)
    hi = monte_carlo_stress_bounds((0.2, 0.0, 0.0), 0.2, 3.0, noise_sigma=0.5)
    assert hi["sigma_kpa"] > lo["sigma_kpa"]


# --- recovery_curve ------------------------------------------------------------------------

def test_curve_has_one_point_per_month_including_month_zero():
    curve = recovery_curve(4.0, 40, "occipital")
    assert [p["month"] for p in curve] == list(range(13))
    assert len(recovery_curve(4.0, 40, "occipital", n_points=6)) == 7


def test_values_stay_in_range():
    for p in recovery_curve(4.0, 40, "motor cortex"):
        assert p["stress_kpa"] >= 0
        assert 0 <= p["function_pct"] <= 100
        assert 0 <= p["plasticity_pct"] <= 100


def test_stress_decays_and_function_recovers():
    curve = recovery_curve(5.0, 30, "occipital")
    assert curve[-1]["stress_kpa"] < curve[0]["stress_kpa"]
    assert curve[-1]["function_pct"] > curve[0]["function_pct"]


def test_eloquent_regions_start_with_a_larger_deficit():
    """Motor/language areas start at 35% function versus 60% elsewhere (before noise)."""
    assert recovery_curve(4.0, 40, "Broca area")[0]["function_pct"] < recovery_curve(4.0, 40, "occipital")[0]["function_pct"]


def test_older_patients_recover_less():
    assert recovery_curve(4.0, 80, "occipital")[-1]["function_pct"] < recovery_curve(4.0, 25, "occipital")[-1]["function_pct"]


def test_plasticity_peaks_around_month_three_to_four():
    curve = recovery_curve(4.0, 40, "occipital")
    peak = max(curve, key=lambda p: p["plasticity_pct"])["month"]
    assert peak in (3, 4)
