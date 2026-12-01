from fastapi import FastAPI

from backend.api.routes.data import router as data_router
from backend.api.routes.health import router as health_router

app = FastAPI(title="Quant Lab API")
app.include_router(health_router)
app.include_router(data_router)
