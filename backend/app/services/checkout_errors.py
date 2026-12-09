"""Checkout failures with a stable recovery code and legacy-readable detail."""

from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse


class CheckoutError(HTTPException):
    def __init__(self, status: int, code: str, detail: str, *,
                 product_id: UUID | None = None, store_id: UUID | None = None):
        super().__init__(status, detail)
        self.problem = {"code": code}
        if product_id is not None:
            self.problem["product_id"] = str(product_id)
        if store_id is not None:
            self.problem["store_id"] = str(store_id)


async def checkout_error_response(_: Request, exc: CheckoutError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail, "checkout": exc.problem})
