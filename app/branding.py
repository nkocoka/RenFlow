"""Editable application branding stored in SQLite."""

from __future__ import annotations

import sqlite3

from .config import APP_NAME, APP_TAGLINE, Settings
from .database import db


def load_branding(settings: Settings) -> dict[str, str]:
    values = {
        "brand_name": APP_NAME,
        "brand_tagline": APP_TAGLINE,
        "brand_icon": "",
        "brand_icon_version": "",
        "login_title": APP_NAME,
        "login_subtitle": APP_TAGLINE,
    }
    try:
        with db(settings) as connection:
            rows = connection.execute(
                "SELECT key, value FROM app_settings "
                "WHERE key IN ('brand_name', 'brand_tagline', 'brand_icon', "
                "'login_title', 'login_subtitle')"
            ).fetchall()
    except (sqlite3.Error, OSError):
        return values
    for row in rows:
        values[row["key"]] = row["value"]
    values["login_title"] = values.get("login_title") or values["brand_name"]
    values["login_subtitle"] = values.get("login_subtitle") or values["brand_tagline"]
    if values["brand_icon"]:
        icon_file = settings.data_dir / values["brand_icon"]
        try:
            values["brand_icon_version"] = str(icon_file.stat().st_mtime_ns)
        except OSError:
            values["brand_icon_version"] = ""
    return values


def save_branding(
    settings: Settings,
    *,
    name: str,
    tagline: str,
    login_title: str,
    login_subtitle: str,
    icon: str | None = None,
) -> None:
    updates = {
        "brand_name": name,
        "brand_tagline": tagline,
        "login_title": login_title,
        "login_subtitle": login_subtitle,
    }
    if icon is not None:
        updates["brand_icon"] = icon
    with db(settings) as connection:
        for key, value in updates.items():
            connection.execute(
                "INSERT INTO app_settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
        connection.commit()
