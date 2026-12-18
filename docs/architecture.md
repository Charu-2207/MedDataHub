# MedDataHub Architecture Reference

This repository implements the approved **Modular Monolith** architecture:

- **Backend (`backend/`)**: Python 3.11+ & FastAPI web process + separate MySQL-backed Python worker (`python -m app.worker`).
- **Database**: **MySQL 8.0.43** (`InnoDB`, `utf8mb4`, port `3306`) using PyMySQL, SQLAlchemy 2.0, Alembic migrations, and InnoDB `FOR UPDATE SKIP LOCKED` job claiming.
- **File Storage (`data_storage/`)**: Immutable `raw/` upload directory verified by SHA-256, isolated from `cache/`, `processed/`, `synthetic/`, and `reports/`.
- **Frontend (`frontend/`)**: React 18, TypeScript, Vite, and Tailwind CSS.

Module boundaries are enforced across all six domain modules:
1. `repository` — Ingestion, SHA-256 raw preservation, dynamic profiling, versioning, and ACLs.
2. `etl` — Non-destructive traceable transformations creating derived versions.
3. `quality` — Four independent data quality dimensions (Completeness, Uniqueness, Validity, Consistency).
4. `population` — Demographic and intersectional representation analysis.
5. `ai_readiness` — Task-specific readiness checks (`binary_classification`, `multiclass_classification`, `regression`).
6. `synthmed` — Optional tabular synthesis with configurable pre-flight limits and separate Fidelity, Privacy, and Utility evaluation.
