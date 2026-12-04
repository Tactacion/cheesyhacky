# Synovia (cheesyhacky)

Synovia is a surgical-planning demo. A FastAPI backend serves anatomy as STL meshes, and a React + Three.js app draws them and lets you click a structure to simulate removing it. On the brain page each click runs a small finite-difference elasticity solve, a Monte Carlo spread around its peak stress and one LLM call (Kimi K2 through the Moonshot API), and the results stream back over a WebSocket. The same frontend also has three EMR pages (patient lookup, dashboard, 3D assessment) that run on mock patients in the browser.

![Overview: the simulator pages send scans and clicks to one FastAPI app, which runs segmentation, an FDM solver and an LLM client and serves STL meshes back. The EMR pages only read mock patients in the browser.](docs/figures/overview.svg)

*Figure 1 - the simulator pages are the only part of the browser app that talks to the backend. The EMR pages read `mockPatients.ts` and stay in the browser. The repo's own parts all live under `synovia/`.*

## Setup & Run

Backend:
```
cd synovia/ml-backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install openai
cp .env.example .env
python run.py
```
Frontend, in a second terminal:
```
cd synovia/frontend
npm install --legacy-peer-deps
npm run dev
```
The API is on localhost:8001 (`run.py`). `synovia/README.md` puts the Vite dev server on http://localhost:5173 (`vite.config.ts` sets no port). Open `/NeuroSim`, click "Use IXI648 sample scan", then click any structure.

- commands come from `synovia/README.md`, `run.py` and `package.json` and were not re-run for this write-up
- `pip install openai` is the one line that is not in a repo file - `gemini_service.py` imports `openai` and `requirements.txt` does not list it, so no version is pinned
- put a Moonshot key in `KIMI_API_KEY` in `.env` for live LLM text. The backend reads that, or `OPENAI_API_KEY` if it is unset, and nothing else from `.env`. Without a working key both attempts fail and the canned text from `_fallback()` comes back
- the meshes under `synovia/stl/` are Git LFS files (`synovia/.gitattributes`) - a clone without Git LFS gets ~130-byte pointer files instead of meshes, and `git lfs pull` fetches the real ones
- the frontend calls `http://localhost:8001/api` unless `VITE_API_BASE_URL` is set (`api.ts`). `frontend/.env.example` uses port 8000, so set 8001 there if you copy it

## How It Works

### Meshes

Everything in the viewer is an STL file fetched from `GET /api/stl/{case_id}/{filename}`. `list_stl_files()` in `main.py` decides which files a case id has:

- `organ-liver`, `organ-spleen`, `organ-kidney`, `organ-lung`, `organ-bone` - fixed lists from `synovia/stl/organs/` (20 meshes, `ORGAN_STL_MAP`)
- an uploaded case - whatever `stl/<case_id>/_manifest.json` lists (the organ pipeline writes it)
- any other id (`display-all`, `sample-case-001`) - every `.stl` in `synovia/stl/`, which is the 61-mesh sample brain

`STLViewer.tsx` loads 20 meshes first and 10 more every 500 ms, draws each one with a Fresnel shader plus a wireframe pass, and fits the camera to the combined bounding box.

### One click on `/NeuroSim`

![One click: the WebSocket hook sends one request and websocket_fea() answers in stages - FDM solve, stress bounds, LLM analysis, recovery curve - while the viewer and the analysis panel update as the messages arrive.](docs/figures/how-it-works.svg)

*Figure 2 - one click from request to `complete`. The solver result goes out before the LLM is called, so the mesh deforms first and the text fills in after.*

1. `useWebSocketFEA.ts` opens `/ws/fea/<case_id>` and sends the structure name, the clicked point, age, procedure, reason and `removal_radius: 0.18`
2. `websocket_fea()` divides the point by 90 mm (`BRAIN_HALF_EXTENT`) and clamps it to [-1, 1] per axis
3. `solve_fdm_elasticity()` sets up a 12³ grid (1,728 nodes, 5,184 unknowns) over [-1, 1]³, discretises the Navier-Lamé equations with finite differences, pins the boundary at zero displacement, loads the nodes inside the removal sphere and solves the sparse system with `spsolve`. Peak von Mises stress is computed from the strain field
4. the peak is multiplied by a per-organ constant (`scale`, 800 for brain) and reported in kPa. Below 0.05 it is replaced by a distance-based estimate
5. `monte_carlo_stress_bounds()` draws 40 samples of E, ν and radius and evaluates a closed-form stress formula for each (it does not re-run the solver). The samples are rescaled so their mean is the solver value, then summarised as mean, standard deviation, 5th and 95th percentile (the `ci_95_low` / `ci_95_high` fields) and a Chebyshev-based confidence score
6. `displacement_field` is sent. `STLMesh` in `STLViewer.tsx` moves every vertex of the selected mesh by the trilinearly interpolated field (times 80000) over 1.5 s
7. `analyze_brain_removal()` sends one prompt to `kimi-k2-turbo-preview` at `api.moonshot.ai` and asks for a fixed JSON schema (deficits, approach, risks, prognosis). Two attempts, 30 s timeout each, then the canned `_fallback()` response
8. `recovery_curve()` returns 13 monthly points (stress decay, function %, plasticity %) from the stress, the age and whether the structure name contains words like "motor" or "temporal"
9. each LLM section that is present in the answer, then the bounds and the curve, go out as `clinical_text` messages, followed by `complete`

Both random generators are seeded (42 and 7), so the bounds and the curve repeat for the same inputs. The LLM text does not have to (temperature 0.3). If confidence drops below 40 the page shows "Scalpel Locked" and disables Re-run.

### Other paths

- no-fly zones - `GET /api/no-fly-zones` returns 10 hardcoded spheres (Broca's area, motor cortex, brainstem, ...) in normalised coordinates. With No-Fly on, `/NeuroSim` draws them, posts the last click to `POST /api/proximity-check` and shows a banner for the nearest zone whose clearance (distance minus radius) is under 0.35. With Audio on, `audio.ts` turns the clearance into Geiger-style clicks and a steady tone inside a zone (Web Audio, no sound files)
- `POST /api/fea` - the one-shot REST path used by `/stl-viewer`. No solver - the "max stress" is looked up from the worst severity in the LLM answer (180 / 120 / 85 / 60 kPa)
- uploads - `POST /api/upload` takes `.nii` / `.nii.gz`, saves it under `uploads/<case_id>/` and starts a background job. `organ_system` (a query parameter) picks the pipeline: brain by default, otherwise TotalSegmentator in fast mode on CPU -> one mask per class -> marching cubes -> Laplacian smoothing -> one STL per class plus `_manifest.json` in `stl/<case_id>/`. `GET /api/status/<case_id>` reports `processing`, `ready` or `error` from a dict in memory
- remaining routes - `POST /api/simulate` (raw LLM analysis), `POST /api/what-if` (recovery curves for up to 3 structure names, no page calls it), `POST /api/segment` (kept for older frontend code, reports whether a case folder has STLs), `GET /`, `GET /api` and `GET /api/health` (fixed status JSON)

### Pages

- `/` - `LandingPage.tsx`, static landing page
- `/NeuroSim` - the brain simulator described above, plus X-ray mode, the no-fly overlay and a resection slider that moves a clipping plane through the meshes
- `/stl-viewer` - viewer with a structure list, on the `POST /api/fea` path. `useSTLViewer.ts` holds back the first two responses as a simulated segmenting delay, so the list appears about 6 s after a case is picked
- `/sim` - whole-body page: a labelled anatomy picture with 6 hotspots (brain, lungs, liver, spleen, kidneys, skeleton) -> that organ's meshes -> EMS / ER view modes, a patient panel with an ESI triage score and an agent terminal
- `/lookup` - search the mock patients by id or name. The "ID Scan" tab opens the camera and, 1.8 s after capture, selects one of the three records at random (`captureAndScan()`)
- `/dashboard` - one patient's chart: demographics, vitals, allergies, medications, notes, ESI score
- `/assess` - a skeleton model (`overview-skeleton.glb`) with 27 clickable body regions and a notes box per region. Typing in "AI Region Analysis" highlights the regions whose names appear in the text (substring match)

## Example

What `useWebSocketFEA.ts` sends for a click on the sample brain with its default parameters (read off the code, not captured from a run):
```
{
  "structure_name": "Left hippocampus proper",
  "structure_label": 0,
  "stl_filename": "Left hippocampus proper.stl",
  "coordinates": {"x": <clicked point>, "y": ..., "z": ...},
  "patient_age": 45,
  "procedure_type": "tumor resection",
  "volume_to_remove": "variable",
  "reason": "low-grade glioma",
  "removal_radius": 0.18
}
```
and what comes back, in order:
```
{"type": "solver_start"}
{"type": "displacement_field", "grid_size": [12, 12, 12], "displacements": [...], "max_stress_kpa": ..., "bounds": {...}, "uncertainty": {...}}
{"type": "clinical_text", "section": "removalSummary", "content": {...}}
   ... then neurologicalDeficits, surgicalApproach, risks, recoveryPrognosis, uncertainty, recoveryCurve
{"type": "complete", "full_analysis": {...}}
```
Adding `"organ_system": "liver"` (or `spleen`, `kidney`, `lung`, `bone`) switches the stiffness constants and the prompt. Constants per organ as E in Pa / ν / `scale` (`ORGAN_PARAMS` in `main.py`): brain 2000 / 0.45 / 800, liver 3000 / 0.49 / 600, spleen 800 / 0.48 / 500, kidney 4000 / 0.44 / 700, lung 1200 / 0.40 / 400, bone 18000 / 0.30 / 2000.

## What's In The Repo

```
synovia/
  ml-backend/
    main.py                        routes, WebSocket handler, no-fly zones
    fdm_solver.py                  finite-difference elasticity solver
    uncertainty.py                 Monte Carlo bounds, recovery curve
    gemini_service.py              prompts, Moonshot client, canned fallbacks
    segmentation_service.py        brain pipeline
    organ_segmentation_service.py  TotalSegmentator pipeline
    run.py, requirements.txt, .env.example
  frontend/
    src/pages/                     7 route components (App.tsx has the routes)
    src/components/                STLViewer.tsx, AgentTerminal.tsx, HybridBodyModel.tsx, ...
    src/hooks/                     useWebSocketFEA.ts, useSTLViewer.ts, useSimulation.ts
    src/data/mockPatients.ts       three mock patient records
    src/utils/                     api.ts, audio.ts, injuryAnalyzer.ts
    public/                        assets/anatomy_body.png, blender_files/ (8 .glb models, about 112 MB)
  scripts/generate_organ_stls.py   builds synthetic organ meshes
  stl/                             61 brain meshes, stl/organs/ has 20 more (Git LFS)
  README.md                        README for the brain-only version
cheese, maddata26                  gitlinks with no .gitmodules (empty)
```

Six of the components in `src/components/` and the `useSimulation.ts` hook are not reached from any of the 7 routes.

## Optimizations Worth Doing Next (not done here)

- `fdm_solver.py` `solve_fdm_elasticity()` - the matrix `K` depends only on `grid_size`, `E` and `nu`, never on the click, but every click assembles it and `spsolve` factorises it again. Factorise once per organ (`scipy.sparse.linalg.splu`) and reuse it, and a click costs one back-substitution. Catch: needs a cache shared across the per-connection worker threads, and the output should be compared against `spsolve` on a real run
- `main.py` `websocket_fea()` - the LLM call uses nothing the solver produces (it gets the name, age, procedure and reason), but it starts only after the solve and the Monte Carlo step. Submit it first and await it after `displacement_field` is out, and the wait becomes max(solver, LLM) instead of the sum. Catch: touches the async flow and needs a run to confirm the message order stays the same
- `scripts/generate_organ_stls.py` `ellipsoid_mask()` - `np.meshgrid(x, y, z, indexing='ij')` builds three dense G³ float32 grids per call (about 768 MB at G = 400) to evaluate one expression. `sparse=True` gives three 1-D axes that broadcast to the same `sdf`, element for element (same float32 operations in the same order). One-argument change, left alone because numpy is not installed here, so old and new could not be compared
- same function - every call also Gaussian-filters the whole G³ grid, even for ellipsoids with radii of roughly 3 to 7 % of it (20 rib segments, 6 renal pyramids per kidney, 4 facets). Working in the ellipsoid's bounding box plus the filter radius cuts that from O(G³) to O(r³) per mask. Catch: the noise field is drawn for the full grid from a global seed, so reproducing the same meshes needs care
- `organ_segmentation_service.py` `segment_organs_from_nifti()` - each mask is loaded and decoded twice, once inside `nifti_mask_to_stl()` (which already counts the nonzero voxels) and again right after to count them for the manifest. Return the count from `nifti_mask_to_stl()`. Not done because it changes that function's return type
- `STLViewer.tsx` `StressVectorField` (TypeScript, could not be checked here) - with the cut plane on, the per-frame loop allocates a `THREE.Vector3` for each of the 2000 instances and decomposes and recomposes every stressed instance's matrix. Keep the base scales in a `Float32Array`, reuse one vector and set `scale = base * pulse`. Catch: the pulse would look different, because the loop today multiplies the already-pulsed scale each frame

## Issues & Special Notes

- `cheese` and `maddata26` at the repo root are gitlinks (submodule pointers to commits `81ee1cf` and `836ac7a`) with no `.gitmodules`, so they are empty in a clone. Comments in `App.tsx` and `mockPatients.ts` label the EMR routes and the patient records as coming from `cheese`. What `maddata26` held is not clear from the code
- uploads - the brain pipeline imports `segment_brain_regions` from `synovia/`, a module that is not in the repo, so a brain upload ends in status `error`. The TotalSegmentator pipeline is there, but the frontend does not send `organ_system`, so from the UI every upload takes the brain path and every solve uses the brain constants and prompt. Organ uploads and organ prompts need a direct API call
- on `/sim` the organ meshes come from the backend, but the Run button sends no request right now (the page does not call the hook's `selectStructure()`, so `rerunFEA()` has no structure to run). The terminal lines (`TERMINAL_SCRIPTS`), the kanban board (`KANBAN_PLANS`), the EMS overlay text and the trauma overlays (`TraumaScene.tsx`) are fixed or procedural
- the "FEA / PINN Metrics" box in the viewer shows the fixed list `ER_METRICS` in `STLViewer.tsx`, and the cone field shown with the resection slider is 2000 random points coloured by distance to the cut plane. The repo has no neural network code, so "PINN" is a label there. The solver's own number is the "Peak Von Mises Stress" card
- the EMR pages have no database - three hardcoded records in `mockPatients.ts`, and notes typed on `/assess` live in React state, so they are gone on reload
- `scripts/generate_organ_stls.py` builds synthetic organ shapes (blurred ellipsoids with seeded noise -> marching cubes). Its `__main__` deletes every `.stl` in `stl/organs/` first and then writes up to 27 files under other names, so after a run at most 6 of the 20 names in `ORGAN_STL_MAP` exist (`Gallbladder.stl` and the five lung lobes)
- `synovia/README.md` describes the brain-only version - it names Gemini as the LLM (the code calls Kimi K2) and lists scripts, sample scans and folders (`scripts/segment.py`, `IXI648-Guys-1107-T1.nii.gz`, `3d_meshes/`, ...) that are not in this repo

## Requirements
- Python 3.10+ (per `synovia/README.md`) with `requirements.txt` plus `openai`
- Node `^20.19.0 || >=22.12.0` - what Vite 7.2.2 in `package-lock.json` asks for (`package.json` pins no engine)
- Git LFS for the 81 `.stl` files
- a Moonshot API key in `KIMI_API_KEY` for live LLM text (optional, there is a canned fallback)
- TotalSegmentator (`totalsegmentator>=2.0.0` in `requirements.txt`) only matters for organ uploads

A demo. `/NeuroSim` on the sample brain is the path that runs the solver and the LLM on every click. The whole-body page shows the organ meshes with scripted text around them, and the EMR pages run on three mock patients.
