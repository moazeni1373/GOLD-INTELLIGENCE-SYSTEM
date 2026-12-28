$ErrorActionPreference = 'Stop'

# Run from the GIS project root with the project's .venv activated.
$targets = @(
    '.\tools\inspect_database_models.py',
    '.\tools\validate_generated_models.py',
    '.\documentation\generated_models_preview.py'
)

foreach ($relativePath in $targets) {
    if (Test-Path -LiteralPath $relativePath) {
        Remove-Item -LiteralPath $relativePath -Force
        Write-Host "Removed: $relativePath"
    }
}

# sqlacodegen was installed only for the abandoned model-extraction experiment.
python -m pip uninstall -y sqlacodegen

Write-Host ''
Write-Host 'ORM extraction tooling removed.'
Write-Host 'SQLAlchemy Core, PostgreSQL, FastAPI, and Alembic remain installed.'
