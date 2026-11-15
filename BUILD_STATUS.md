# CanineCare build and verification status

This file distinguishes checks that actually ran in the packaging environment from checks that could not run here.

## Completed in this source tree

- Full backend domain model metadata and PostgreSQL/pgvector Alembic initial migration.
- Authentication and three role types; demo seed; dog registry; ownership/consent; clinic membership; access grants; merge requests; audit trail.
- Image and clinical-file upload endpoints, local/Supabase storage adapters, camera and file upload UI.
- Database-backed worker for image processing, identity query and Twin recalculation.
- PetFace adapter matched against the official upstream R50 architecture/checkpoint key and preprocessing source; strict failure if model assets are absent.
- Clinical record endpoints with resource-specific role rules, required-field validation, vital unit normalization and signed-visit amendment workflow.
- Versioned Twin snapshots, persisted baseline/anomaly/prediction records, OLS trend outputs, Isolation Forest outlier flagging and before/after response comparison.
- Owner-facing shared clinical history endpoint and UI.
- Windows setup/start/reset scripts and local-first documentation.

## Checks run successfully

- `python -m compileall -q app migrations`
- `python -m pytest -q` — **23 passed**
- PyTorch/Torchvision are present in the packaging environment at `2.10.0+cpu` / `0.25.0+cpu`.

## Checks blocked by this packaging environment

- PostgreSQL integration, Alembic execution against PostgreSQL, seed execution and full API end-to-end tests: Docker is unavailable here and the environment lacks `psycopg` and `pgvector` packages. The package registry has no DNS/network access, so these dependencies could not be installed in this environment.
- `pip check` against the shared packaging Python: fails on an unrelated preinstalled global-environment conflict (`moviepy` requires Pillow below 12, while the shared environment has Pillow 12.3.0). The project pins Pillow 11.1.0 in its own fresh environment; that fresh environment could not be created here.
- Frontend `npm run typecheck` / `npm run build`: dependencies are not installed. npm registry requests timed out and the npm cache is empty.
- `package-lock.json`: intentionally not fabricated. Run `npm install` in `frontend/` on a network-connected machine to generate the real lockfile, then use `npm ci` for repeatable installs.
- PetFace inference: official model checkpoint, official PetFace repository source and AnyFace alignment assets are not bundled. The app fails closed until the permitted external assets are installed.
- Faster R-CNN pretrained weights may need to download on first use; no model weights are bundled.

## Important PetFace usage condition

The official PetFace repository states its code, dataset and pretrained models are for non-commercial research purposes only. Confirm current upstream terms and obtain permission before any use outside that scope. This ZIP contains no PetFace weights or dataset.

## Final verification still required on the target Windows machine

1. Install Python 3.11.11, Node.js 22 LTS and Docker Desktop.
2. Run `setup-windows.ps1`.
3. Run `docker compose up -d db`.
4. Run migrations and seed with `start-local.ps1` or the commands in README.
5. Start API, worker and frontend in separate terminals.
6. Run backend pytest, frontend typecheck/build, then exercise the acceptance flows with all three demo roles.
