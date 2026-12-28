# GIS Python Foundation (0.1.0)

This is the initial Python application layer for the existing local PostgreSQL database.

## Important safety notes
- This package does not create, drop, or modify any business tables.
- Do not run `alembic revision --autogenerate` yet. The current database schema was created outside Alembic; first we must baseline its migration history carefully.
- Keep the existing `infrastructure/postgres/.env` intact. Create the project-root `.env` from `.env.example` and copy the database password locally; do not share it.
- Run commands from the project root in PowerShell.

## Install
```powershell
# Activate the existing virtual environment
.\.venv\Scripts\Activate.ps1

# Install dependencies
python -m pip install -r .\requirements.txt
```

## Configure
```powershell
Copy-Item .env.example .env
notepad .env
```
Set `GIS_DB_PASSWORD` to the password already configured in `infrastructure/postgres/.env`.
Do not paste the password into chat or commit `.env`.

## Test the database connection
```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) "src")
python -c "from gis.db import check_database; print(check_database())"
```

Expected: status `ok`, database `gis`, username `gis_admin`, and PostgreSQL version 17.x.

## Start the API
```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) "src")
python -m uvicorn gis.main:app --host 127.0.0.1 --port 8000
```
Then open:
- http://127.0.0.1:8000/health
- http://127.0.0.1:8000/health/database
- http://127.0.0.1:8000/docs

The API binds to localhost only; it is not exposed to the LAN or internet.

## Alembic
Alembic is configured to store its version table in the `system` schema. We will establish a baseline against the existing schema in a separate controlled step. Do not initialize or upgrade Alembic until that baseline plan is provided.
