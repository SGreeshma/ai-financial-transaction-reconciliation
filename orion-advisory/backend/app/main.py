"""FastAPI application. Run from backend/: uvicorn app.main:app --reload"""
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import operations, rules_ai, system, workspace
from .repositories.core import DomainError

app = FastAPI(title="AI Reconciliation", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(DomainError)
def domain_error(_request: Request, exc: DomainError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


for module in (system, operations, rules_ai, workspace):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health")
def health():
    return {"status": "ok"}
