"""Errores de dominio que pueden mostrarse en la frontera de la aplicación."""

from __future__ import annotations


class AppError(Exception):
    """Error esperado de la aplicación, apto para mostrar al usuario."""
