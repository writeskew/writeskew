from fastapi import FastAPI

from .routers.accounts import router as accounts_router
from .routers.invoices import router as invoices_router
from .routers.notifications import router as notifications_router
from .routers.payouts import router as payouts_router
from .routers.transfers import router as transfers_router
from .routers.withdrawals import router as withdrawals_router

app = FastAPI(title="RaceBench Ledger")

app.include_router(accounts_router)
app.include_router(withdrawals_router)
app.include_router(transfers_router)
app.include_router(invoices_router)
app.include_router(payouts_router)
app.include_router(notifications_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
