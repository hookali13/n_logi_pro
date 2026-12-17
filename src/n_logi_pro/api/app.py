from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from n_logi_pro.api.routes import inventory, valuation


def create_app() -> FastAPI:
    app = FastAPI(
        title="n_logi_pro API",
        version="0.1.0",
        description="API HTTP pour l'inventaire et la valorisation des stocks.",
    )
    raw_origins = os.environ.get(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    )
    allowed_origins = [o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(inventory.router)
    app.include_router(valuation.router)

    @app.get("/", response_class=HTMLResponse)
    def home() -> str:
        return """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <title>n_logi_pro API</title>
  <style>
    body { font-family: Segoe UI, Arial, sans-serif; margin: 32px; background: #0f172a; color: #e2e8f0; }
    .card { max-width: 720px; background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 24px; }
    h1 { margin-top: 0; color: #f8fafc; }
    a { color: #7dd3fc; text-decoration: none; }
    a:hover { text-decoration: underline; }
    li { margin: 8px 0; }
    code { background: #0f172a; padding: 2px 6px; border-radius: 4px; color: #93c5fd; }
  </style>
</head>
<body>
  <div class="card">
    <h1>n_logi_pro API</h1>
    <p>Service HTTP actif pour l'inventaire et la valorisation des stocks.</p>
    <ul>
      <li><a href="/docs">Documentation interactive (Swagger UI)</a> - <code>/docs</code></li>
      <li><a href="/health">Verification d'etat</a> - <code>/health</code></li>
      <li><a href="/inventory/warehouses">Synthese des entrepots</a> - <code>/inventory/warehouses</code></li>
      <li><a href="/inventory/batches">Liste des lots</a> - <code>/inventory/batches</code></li>
      <li><a href="/valuation">Rapport de valorisation</a> - <code>/valuation</code></li>
      <li><a href="/valuation/html">Rapport HTML de valorisation</a> - <code>/valuation/html</code></li>
    </ul>
  </div>
</body>
</html>"""

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()