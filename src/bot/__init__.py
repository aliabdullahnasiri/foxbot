from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles


class App:
    def create(self) -> FastAPI:
        app = FastAPI(title="FoxBot", version="0.1.0")
        self.register_routers(app)
        frontend = Path(__file__).resolve().parents[2] / "frontend" / "dist"
        if frontend.is_dir():
            app.mount(
                "/analytics",
                StaticFiles(directory=frontend, html=True),
                name="analytics",
            )
        return app

    @staticmethod
    def register_routers(app: FastAPI) -> None:
        from bot.api.routes import create_app_router

        app.include_router(create_app_router())


def main() -> FastAPI:
    return App().create()
