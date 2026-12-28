"""User-facing copy. `/new` is always the first command listed."""

from __future__ import annotations

import li_i18n

WELCOME_TEXT = li_i18n.t("welcome", lang="en-US")
HELP_TEXT = li_i18n.t("help", lang="en-US")


def get_welcome_text(lang: str | None = None) -> str:
    return li_i18n.t("welcome", lang=lang)


def get_help_text(lang: str | None = None) -> str:
    return li_i18n.t("help", lang=lang)
