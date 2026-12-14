"""Left-hand navigation sidebar."""
from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

import customtkinter as ctk

from ui.components import APP_VERSION, COLORS, font


class Sidebar(ctk.CTkFrame):
    def __init__(self, master: tk.Misc, items: list[str], on_select: Callable[[str], None]) -> None:
        super().__init__(master, width=232, corner_radius=0, fg_color=COLORS["sidebar"])
        self._on_select = on_select
        self._buttons: dict[str, ctk.CTkButton] = {}

        brand = ctk.CTkFrame(self, fg_color="transparent")
        brand.pack(fill="x", padx=22, pady=(28, 24))
        ctk.CTkLabel(brand, text="ConnTrace", font=font(22, "bold"), text_color=COLORS["text"], anchor="w").pack(
            fill="x"
        )
        ctk.CTkLabel(brand, text="Network diagnostics", font=font(12), text_color=COLORS["muted"], anchor="w").pack(
            fill="x"
        )

        nav = ctk.CTkFrame(self, fg_color="transparent")
        nav.pack(fill="x", padx=12)
        for name in items:
            button = ctk.CTkButton(
                nav,
                text=name,
                anchor="w",
                height=40,
                corner_radius=10,
                font=font(14),
                fg_color="transparent",
                hover_color=COLORS["surface"],
                text_color=COLORS["muted"],
                command=lambda item=name: self._on_select(item),
            )
            button.pack(fill="x", pady=3)
            self._buttons[name] = button

        ctk.CTkLabel(
            self, text=f"Version {APP_VERSION}", font=font(11), text_color=COLORS["muted"], anchor="w"
        ).pack(side="bottom", fill="x", padx=22, pady=18)

    def set_active(self, name: str) -> None:
        for key, button in self._buttons.items():
            active = key == name
            button.configure(
                fg_color=COLORS["accent"] if active else "transparent",
                hover_color=COLORS["accent_hover"] if active else COLORS["surface"],
                text_color="#FFFFFF" if active else COLORS["muted"],
            )

