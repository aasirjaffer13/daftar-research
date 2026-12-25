"""Aggregate API router (mounted under the configurable prefix)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import admin, graph, intelligence, papers, search, system

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(papers.router)
api_router.include_router(search.router)
api_router.include_router(intelligence.router)
api_router.include_router(graph.router)
api_router.include_router(admin.router)
