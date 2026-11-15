# CanineCare

**AI-powered canine identity registry, multi-clinic veterinary records and longitudinal clinical Digital Twin.** This repository is a local-first modular monolith: Next.js frontend, FastAPI API, PostgreSQL 16 + pgvector, local file storage and a database-backed worker.

> **Research/model notice:** the official PetFace authors state that their code, dataset and pretrained models are for **non-commercial research purposes only**. See the official [PetFace repository](https://github.com/mapooon/PetFace). Do not use or redistribute those assets commercially without written permission or a separately licensed model. The checkpoint is not bundled. The app never fabricates embeddings or match scores. Clinical outputs are decision-support summaries, not veterinary diagnoses.

## Implemented application areas

- Three roles only: `OWNER`, `CLINIC`, `ADMIN`; Argon2 password hashing, JWT auth, role-aware API dependencies and owner/clinic access checks.
- Permanent Global Dog Code, microchip uniqueness, dog registry, historical ownership links, owner consent, identity merge requests and audit events.
- Camera capture (browser permission, preview, capture, retake, camera switching) and multi-file image upload from the profile; identification supports both camera and file upload. Both use the same backend validation/storage/job path.
- Local filesystem storage by default; optional Supabase Storage adapter. No Supabase Auth/DB, email, SMS, payments, OpenAI or map APIs.
- Secure image and clinical file upload validation (content type, signature, size, path containment, per-dog authorization).
- Real PetFace ResNet-50 checkpoint adapter and pgvector retrieval with strict fail-closed behavior. Requires official weights, official source layout, and AnyFace five-keypoint alignment; no fake vectors. Human verification is separate from medical-record authorization.
- Veterinary record domains: appointments, visits and signed/amended visit workflow, vitals with unit conversion and numeric validation, diagnoses, conditions, allergies, surgeries, medications, prescriptions, administrations, vaccines, vaccination records, lab orders/results, imaging orders/files/reports.
- Owner daily check-ins, source provenance, timeline, versioned Digital Twin states, individual baselines, anomaly evidence, transparent OLS trend projections and treatment-response comparisons.
- Durable PostgreSQL job queue for image processing, identity search and Twin recalculation; separate worker process with retry/failure states.
- Admin clinic/user/catalogue/model metadata/merge/ownership/audit screens and APIs.
- Alembic migration, idempotent demo seed, reset command, API docs, and automated unit tests.

Some functionality is conditional on external assets: genuine PetFace inference requires the separately obtained official checkpoint and AnyFace alignment assets. The Faster R-CNN detector uses Torchvision's official COCO weights and may download them on first initialization if not already cached. All non-AI registry, owner, clinic, clinical-record and Digital Twin workflows run without those weights.

## Technology and compatibility

- Windows 10/11, Python **3.11.11**, Node.js **22 LTS**, npm 10+
- FastAPI 0.115.12, SQLAlchemy 2.0.40, Pydantic 2.11.3, Alembic 1.15.2, Psycopg 3.2.6
- PostgreSQL 16 with `pgvector/pgvector:pg16`
- CPU PyTorch 2.10.0 + Torchvision 0.25.0 (separate requirements file)
- Next.js 15.1.6, React 19, TypeScript 5.7, Tailwind 3

## Quick start (Windows PowerShell)

1. Install Docker Desktop, Python 3.11.11, and Node.js 22 LTS.
2. Open PowerShell in the extracted `caninecare` folder.
3. Start PostgreSQL:

```powershell
docker compose up -d db
```

4. Create the backend environment and install pinned requirements:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend/requirements.txt
pip install -r backend/requirements-ai-cpu.txt
pip install -r backend/requirements-dev.txt
python -m pip check
```

5. Configure backend environment:

```powershell
Copy-Item backend/.env.example backend/.env
```

Edit `backend/.env` if required. The defaults target the local Compose database and local storage. Change `JWT_SECRET` before using anything other than local demo data.

6. Apply migrations and seed the three demo accounts and demo records:

```powershell
Set-Location backend
alembic upgrade head
python -m app.seed
```

7. Start API (keep this terminal running):

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

8. In a second PowerShell terminal, from the project root, start the worker:

```powershell
.\.venv\Scripts\Activate.ps1
Set-Location backend
python -m app.workers.run
```

9. In a third terminal, install frontend dependencies and start Next.js:

```powershell
Set-Location frontend
Copy-Item .env.local.example .env.local
npm install
npm run dev
```

Browser camera capture is supported on `http://localhost` or an HTTPS origin; browsers will prompt for camera permission. If permission is denied or no camera exists, use the file-upload fallback.

Open:
- Frontend: http://localhost:3000
- API health: http://127.0.0.1:8000/health
- Swagger: http://127.0.0.1:8000/docs

After npm has generated and checked in `package-lock.json`, use `npm ci` for subsequent clean installs. If your network blocks npm registry access, `npm install` cannot resolve the lockfile until connectivity is restored; do not hand-edit a fake lockfile.

## Demo accounts

| Role | Email | Password |
|---|---|---|
| Owner | `owner@demo.local` | `OwnerDemo@123` |
| Clinic | `clinic@demo.local` | `ClinicDemo@123` |
| Admin | `admin@demo.local` | `AdminDemo@123` |

The seed creates a demo clinic, two demo dogs, a demo owner relationship, demo appointment, sample clinical timeline entries, demo owner observations and a Twin snapshot. Every seeded record is marked or labelled as demo data and must not be treated as a real clinical record or prescription.

## AI setup

### PetFace

1. Read the official [PetFace README](https://github.com/mapooon/PetFace) and its current licence/terms.
2. Request/obtain the permitted checkpoint from the authors. The official README describes the checkpoint as a Google Drive download and states non-commercial research-only usage.
3. Place the official repository checkout at `vendor/PetFace` so `vendor/PetFace/src/backbones/resnet.py` exists.
4. Place the official dog checkpoint at `model/checkpoints/dog.pt`, or set `PETFACE_CHECKPOINT` in `backend/.env`.
5. Install the AnyFace keypoint detector and official dog source-keypoint template as described by PetFace. Align each image with the official five-keypoint workflow before selecting the “already aligned” option.
6. Restart the worker. It loads `state_dict_backbone` into the official PetFace R50 architecture and records the checkpoint SHA-256 and embedding dimension. Embeddings are unverified until a clinic user verifies them.

The official PetFace R50 implementation replaces the torchvision ResNet-50 FC with `Linear(2048, 512) + BatchNorm1d(512)`. The adapter mirrors that architecture and the official RGB `ToTensor` + ImageNet normalization pipeline. It intentionally does not resize the aligned crop. See official source: [backbones/resnet.py](https://github.com/mapooon/PetFace/blob/master/src/backbones/resnet.py), [reidentification.py](https://github.com/mapooon/PetFace/blob/master/src/reidentification.py), and [dataset.py](https://github.com/mapooon/PetFace/blob/master/src/dataset.py).

### Dog detection

Faster R-CNN ResNet50 FPN is configured with Torchvision's default COCO weights and the COCO dog class. Its weights may be downloaded by Torchvision at first use. If the model is unavailable, image processing reports detector unavailability; it does not invent detections.

## Storage

Default local storage:

```env
STORAGE_BACKEND=local
LOCAL_STORAGE_PATH=../storage
```

Optional Supabase Storage only (never required):

```env
STORAGE_BACKEND=supabase
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_SERVICE_ROLE_KEY=your-server-only-key
SUPABASE_STORAGE_BUCKET=caninecare
```

Keep Supabase credentials only in `backend/.env`. Never add them to `frontend/.env.local` or commit them.

## Tests and quality checks

```powershell
Set-Location backend
.\.venv\Scripts\Activate.ps1
python -m pip check
python -m compileall -q app migrations
pytest -q
```

Frontend checks:

```powershell
Set-Location frontend
npm run typecheck
npm run build
```

## Reset local development data

**Destructive:** this command truncates all application tables in the configured database (except Alembic's migration version table) and re-seeds the three demo accounts. Run only against your local development database.

```powershell
Set-Location backend
python -m app.reset_dev --yes
```

## Important operational/security notes

- A photo match is not proof of ownership and does not grant medical-record access. Identity verification and record authorization are separate.
- Owner-submitted observations and clinic-recorded observations retain separate provenance.
- Missing measurements are not treated as zero. Individual baselines require enough observations; projections are labelled as trends, not clinical forecasts.
- Signed visit records are not silently overwritten; amendments are separately recorded with a reason.
- Local demo credentials and default database password are development-only. Do not expose the API/database to the public internet with these values.
- Before real-world clinical deployment, add HTTPS, secrets management, backups, retention policy, threat modelling, independent security review, jurisdiction-specific privacy review and clinical validation.

## Project layout

```text
caninecare/
  backend/app/{api,ai,core,digital_twin,workers}/
  backend/migrations/
  backend/tests/
  frontend/app/
  frontend/components/
  model/checkpoints/
  storage/
  docker-compose.yml
```
