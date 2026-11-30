from fastapi import FastAPI

from backend.api.routes.health import router as health_router

app = FastAPI(title="Quant Lab API")
app.include_router(health_router)
