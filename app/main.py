from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings, settings
from app.db.session import create_session_factory
from app.error_handlers import install_error_handlers
from app.logging_config import configure_logging
from app.request_logging import install_request_logging
from app.routers import categories, datasets, uploads
from app.security import (
    BodySizeLimitMiddleware,
    HostCheckMiddleware,
    SameOriginWritesMiddleware,
    SecurityHeadersMiddleware,
)
from app.services.category_service import CategoryService
from app.services.category_store import (
    CategoryStore,
    CategoryStoreBackend,
    DatabaseCategoryStore,
)
from app.services.database_dataset_store import DatabaseDatasetStore
from app.services.dataset_service import DatasetService
from app.services.dataset_store import LedgerStoreBackend
from app.services.expense_history_service import ExpenseHistoryService
from app.services.gemini_service import (
    categorize_dataframe_async,
)
from app.services.rule_engine import determine_who
from app.services.upload_service import (
    Categorizer,
    UploadService,
    WhoResolver,
)

logger = logging.getLogger("expense_tracker")
UI_TEMPLATE_FILE = Path(__file__).parent / "templates" / "index.html"


def create_app(
    app_settings: Settings = settings,
    data_store: LedgerStoreBackend | None = None,
    categorizer: Categorizer | None = None,
    who_resolver: WhoResolver | None = None,
    category_store: CategoryStoreBackend | None = None,
) -> FastAPI:
    """Build the API and its injectable application services."""
    configure_logging(app_settings.log_level, app_settings.log_format)

    if who_resolver is None:

        def configured_who_resolver(description: str) -> str:
            return determine_who(
                description,
                app_settings.who_rules,
                app_settings.unmatched_who,
            )

        who_resolver = configured_who_resolver

    engine = None
    session_factory = None
    if data_store is None:
        engine, session_factory = create_session_factory(app_settings.database_url)
        service_store = DatabaseDatasetStore(session_factory)
    else:
        service_store = data_store

    if category_store is None:
        category_store = (
            CategoryStore(service_store)
            if session_factory is None
            else DatabaseCategoryStore(session_factory)
        )
    category_service = CategoryService(
        category_store,
        app_settings.allowed_categories,
        app_settings.fallback_category,
    )

    if categorizer is None:

        async def configured_categorizer(
            rows: list[dict[str, Any]],
        ) -> list[dict[str, Any]]:
            catalog = await asyncio.to_thread(category_service.catalog)
            return await categorize_dataframe_async(
                rows,
                allowed_categories=catalog.names,
                fallback_category=catalog.fallback,
                api_key=app_settings.gemini_api_key,
            )

        categorizer = configured_categorizer

    @asynccontextmanager
    async def lifespan(_application: FastAPI):
        try:
            yield
        finally:
            if engine is not None:
                engine.dispose()

    application = FastAPI(
        title="Expense Categorizer", version="0.1.0", lifespan=lifespan
    )
    application.state.settings = app_settings
    application.state.db_engine = engine
    application.state.db_session_factory = session_factory
    application.state.category_service = category_service
    application.state.upload_service = UploadService(
        dataset_store=service_store,
        categorize=categorizer,
        determine_who=who_resolver,
        transaction_date_format=app_settings.transaction_date_format,
    )
    application.state.dataset_service = DatasetService(
        dataset_store=service_store,
        categories=category_service,
    )
    application.state.expense_history_service = ExpenseHistoryService(
        ledger_store=service_store,
        categories=category_service,
    )
    application.mount(
        "/static",
        StaticFiles(directory=Path(__file__).parent / "static"),
        name="static",
    )
    # Middleware added later wraps the earlier ones: headers go on every answer,
    # and rejected requests are still logged.
    application.add_middleware(BodySizeLimitMiddleware)
    application.add_middleware(SameOriginWritesMiddleware)
    application.add_middleware(
        HostCheckMiddleware, allowed_hosts=app_settings.allowed_hosts
    )
    install_request_logging(application)
    application.add_middleware(SecurityHeadersMiddleware)
    install_error_handlers(application)

    @application.get("/health")
    def healthcheck() -> dict[str, Any]:
        """Return a liveness payload for process monitoring."""
        configured_settings: Settings = application.state.settings
        logger.info("Health check requested")
        return {
            "status": "ok",
            "service": "expense-categorizer",
            "gemini_api_key_configured": bool(configured_settings.gemini_api_key),
            "allowed_categories": list(configured_settings.allowed_categories),
        }

    @application.get("/ready")
    def readiness_check() -> dict[str, str]:
        """Confirm that configuration is loaded and the ledger can be queried."""
        configured_settings: Settings = application.state.settings
        service_store.check_available()
        return {"status": "ready", "service": configured_settings.app_name}

    @application.get("/")
    @application.get("/ui")
    def get_ui() -> FileResponse:
        return FileResponse(UI_TEMPLATE_FILE)

    application.include_router(uploads.router)
    application.include_router(datasets.router)
    application.include_router(categories.router)
    return application


app = create_app()
