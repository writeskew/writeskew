from fastapi import FastAPI

from .coupons import router as coupons_router
from .payments import router as payments_router
from .points import router as points_router

app = FastAPI(title="couponshop")

app.include_router(coupons_router)
app.include_router(payments_router)
app.include_router(points_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
