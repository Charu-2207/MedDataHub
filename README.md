# MedDataHub

**An AI-Ready Medical Dataset Repository and Synthetic Data Generation Platform**

MedDataHub is a modular, research-oriented software platform enabling researchers to upload, harmonize, assess, and prepare medical datasets for AI/ML workflows without hardcoded schemas or destructive data loss.

## Modules

1. **Medical Dataset Repository** — Immutable raw dataset storage (CSV/Excel), SHA-256 verification, Parquet caching, dynamic schema profiling, and semantic column-role mapping.
2. **ETL & Data Harmonisation** — Traceable, non-destructive transformations producing versioned dataset snapshots and append-only transformation logs.
3. **4D Data Quality Assessment** — Independent evaluation of Completeness, Uniqueness, Validity, and Consistency.
4. **Population Representation Assessment** — Demographic and intersectional subgroup distribution analysis with underrepresentation flags.
5. **Task-Specific AI Readiness Assessment** — Readiness checks conditioned on prediction task (`binary_classification`, `multiclass_classification`, `regression`) and target column.
6. **SynthMed (Optional)** — Tabular synthetic data generation with pre-flight resource limits and independent Fidelity, Privacy, and Utility evaluation.

> **Disclaimer:** Automated checks in MedDataHub evaluate technical and statistical data properties only. They do **not** establish clinical validity, diagnostic accuracy, or regulatory suitability without domain-expert review.

## Prerequisites (Windows Native Setup)

- **Python 3.11+**
- **Node.js 20+** and **npm**
- **MySQL Server 8.0.43** (Windows service `MySQL80`, port `3306`, InnoDB + `utf8mb4`)

## Quick Start (Local Development)

### 1. Database Setup (MySQL 8.0.43)
Ensure MySQL `MySQL80` is running on port `3306` and create the development and test databases:
```sql
CREATE DATABASE IF NOT EXISTS meddatahub CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS meddatahub_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```
Copy `.env.example` to `.env` in `backend/` (or project root) and set your MySQL credentials.

### 2. Backend API & Worker
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload
```
In a second terminal (with `.venv` activated):
```powershell
cd backend
python -m app.worker
```

### 3. Frontend
```powershell
cd frontend
npm install
npm run dev
```
