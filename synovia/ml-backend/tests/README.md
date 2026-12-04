## Running the tests

```bash
cd synovia/ml-backend
pip install numpy scipy pytest
python -m pytest tests
```

**Covered:** `fdm_solver.py` (output shapes, zero displacement on the boundary, determinism, no load → no displacement,
mirror and axis-swap symmetry for a central load, displacement independent of E with stress linear in E, larger removal →
larger displacement) and `uncertainty.py` (Monte Carlo mean anchored to the solver stress, interval ordering, score ranges,
the Chebyshev formula, reproducibility, recovery-curve shape, ranges and age/eloquence effects).

The solver is a static solve, so there is no time step or CFL condition to test. There is no closed-form solution for
this load, so convergence under grid refinement is not tested.

**Known bug, pinned as strict `xfail`:** `monte_carlo_stress_bounds` ignores its `noise_sigma` argument.

**Not covered:** `segmentation_service.py` / `organ_segmentation_service.py` (need trained models and imaging data),
`gemini_service.py` (external API), `main.py` routes.
