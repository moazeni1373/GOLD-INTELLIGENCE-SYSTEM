from fastapi import FastAPI, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from gis.db import check_database

app = FastAPI(title="Gold Intelligence System API", version="0.1.0")

@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "gis-api"}

@app.get("/health/database")
def database_health() -> dict[str, str]:
    try:
        return check_database()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database connection failed") from exc
