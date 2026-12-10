"""FastAPI entry point for the CrownHaul backend."""

from __future__ import annotations

import os
import oracledb
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.catalog import CatalogProductNotFoundError
from app.context import UserContextNotFoundError
from app.db import DatabaseConfigurationError
from app.fulfillment import CustomerLocationNotFoundError, ProductNotFoundError
from app.matching import MatchingLocationNotFoundError, MatchingProductNotFoundError
from app.orders import InventoryUnavailableError, OrderNotFoundError
from app.admin import AdminNotFoundError, InvalidShipmentTransitionError
from app.api.routes import admin, auth as auth_routes, fulfillment, locations, orders, products, users, vendor
from app.auth import AuthenticationError, PermissionDeniedError


app = FastAPI(title="CrownHaul API", version="0.1.0", description="Oracle-backed fulfillment optimization API")
allowed_origins = os.getenv(
    "CROWNHAUL_CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173",
).split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in allowed_origins if origin.strip()],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)
app.include_router(products.router)
app.include_router(fulfillment.router)
app.include_router(orders.router)
app.include_router(users.router)
app.include_router(locations.router)
app.include_router(locations.network_router)
app.include_router(products.categories_router)
app.include_router(admin.router)
app.include_router(auth_routes.router)
app.include_router(vendor.router)


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}


async def not_found_handler(_request: Request, error: ValueError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(error)})


async def location_not_found_handler(_request: Request, error: ValueError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(error)})


@app.exception_handler(AuthenticationError)
async def authentication_handler(_request: Request, error: AuthenticationError) -> JSONResponse:
    return JSONResponse(status_code=401, content={"detail": str(error)}, headers={"WWW-Authenticate": "Bearer"})


@app.exception_handler(PermissionDeniedError)
async def permission_handler(_request: Request, error: PermissionDeniedError) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": str(error)})


@app.exception_handler(InvalidShipmentTransitionError)
async def shipment_transition_handler(_request: Request, error: InvalidShipmentTransitionError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(error)})


@app.exception_handler(InventoryUnavailableError)
async def inventory_conflict_handler(_request: Request, error: InventoryUnavailableError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(error)})


@app.exception_handler(DatabaseConfigurationError)
async def database_configuration_handler(_request: Request, _error: DatabaseConfigurationError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": "Database configuration is unavailable."})


@app.exception_handler(oracledb.Error)
async def database_error_handler(_request: Request, _error: oracledb.Error) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": "Database service is unavailable."})


@app.exception_handler(ValueError)
async def validation_error_handler(_request: Request, error: ValueError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(error)})


for _error_type in (CatalogProductNotFoundError, ProductNotFoundError, MatchingProductNotFoundError, OrderNotFoundError, UserContextNotFoundError, AdminNotFoundError):
    app.add_exception_handler(_error_type, not_found_handler)
for _error_type in (CustomerLocationNotFoundError, MatchingLocationNotFoundError):
    app.add_exception_handler(_error_type, location_not_found_handler)
