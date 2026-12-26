"""Uvicorn giriş noktası. Çalıştırma: uvicorn onkokkds.asgi:app"""

from .app import create_app

app = create_app()
