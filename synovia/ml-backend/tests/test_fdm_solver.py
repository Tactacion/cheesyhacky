"""Unit tests for fdm_solver.solve_fdm_elasticity.

The solver is a *static* linear-elasticity solve (Navier-Lame, u = 0 on every
face, one sparse direct solve), so there is no time step and no CFL condition
to test. The tests check properties that follow from the equations instead.
Small grids (N = 6..9) keep each solve well under a second.
"""
import numpy as np
import pytest

from fdm_solver import solve_fdm_elasticity


def solve(centroid=(0.0, 0.0, 0.0), radius=0.5, N=7, **kw):
    r = solve_fdm_elasticity(centroid, radius, grid_size=N, **kw)
    return r, np.array(r["displacements"])


# --- output contract ------------------------------------------------------------------

def test_output_shapes_and_bounds():
    r, u = solve(N=6)
    assert r["grid_size"] == [6, 6, 6]
    assert u.shape == (6, 6, 6, 3)
    assert r["bounds"] == {"min": [-1.0, -1.0, -1.0], "max": [1.0, 1.0, 1.0]}
    assert np.isfinite(u).all()


def test_boundary_displacement_is_zero():
    """Dirichlet u = 0 on all six faces."""
    _, u = solve(N=7)
    for face in (u[0], u[-1], u[:, 0], u[:, -1], u[:, :, 0], u[:, :, -1]):
        assert np.abs(face).max() == 0.0


def test_solver_is_deterministic():
    a, _ = solve(centroid=(0.1, -0.2, 0.0), N=6)
    b, _ = solve(centroid=(0.1, -0.2, 0.0), N=6)
    assert a == b


# --- physics -------------------------------------------------------------------------------

def test_no_load_gives_no_displacement_or_stress():
    """A region entirely outside the domain applies no force, so u = 0 and stress = 0."""
    r, u = solve(centroid=(5.0, 5.0, 5.0), radius=0.5)
    assert np.abs(u).max() == 0.0 and r["max_stress_kpa"] == 0.0


def test_load_produces_nonzero_displacement_and_stress():
    r, u = solve(radius=0.6)
    assert np.abs(u).max() > 0 and r["max_stress_kpa"] > 0


def test_central_load_gives_mirror_symmetric_field():
    """With the removed region at the origin, the problem is symmetric under x -> -x,
    so u_x is odd in x and u_y, u_z are even in x."""
    _, u = solve(radius=0.6, N=9)
    flipped = u[::-1]
    assert np.allclose(u[..., 0], -flipped[..., 0], atol=1e-12)
    assert np.allclose(u[..., 1], flipped[..., 1], atol=1e-12)
    assert np.allclose(u[..., 2], flipped[..., 2], atol=1e-12)


def test_central_load_is_symmetric_under_axis_swap():
    """Swapping x and y (and the u_x, u_y components) leaves the solution unchanged."""
    _, u = solve(radius=0.6, N=7)
    swapped = np.swapaxes(u, 0, 1)[..., [1, 0, 2]]
    assert np.allclose(u, swapped, atol=1e-12)


def test_displacement_is_independent_of_stiffness_and_stress_scales_with_it():
    """Both the operator (lambda, mu) and the load (0.4 * E) are proportional to E,
    so the displacement field does not depend on E while stress grows linearly with E."""
    r1, u1 = solve(radius=0.6, E=2000.0)
    r2, u2 = solve(radius=0.6, E=4000.0)
    assert np.allclose(u1, u2, rtol=1e-9, atol=1e-15)
    assert r2["max_stress_kpa"] == pytest.approx(2 * r1["max_stress_kpa"], rel=1e-3)


def test_larger_removal_region_moves_tissue_more():
    _, small = solve(radius=0.4, N=8)
    _, large = solve(radius=0.8, N=8)
    assert np.abs(large).max() > np.abs(small).max()
