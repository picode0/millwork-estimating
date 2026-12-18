"""Estimating rules: the numbers that turn a cabinet list into materials and hardware.

Defaults live here; docs/estimating_rules.toml overrides any of them. Keeping the numbers
in a file the estimator edits (not in code) means RAPI's practice can change without a release.
"""
import tomllib
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

DEFAULTS: dict = {
    "waste": {"default": 10, "laminate": 10, "sheet_goods": 10, "solid_surface": 10, "quartz": 10,
              "veneer": 15, "hardware": 0},
    "sheet": {"width_in": 48, "length_in": 96},
    "cabinet": {
        "base_height_in": 34.5, "base_depth_in": 24, "toe_kick_in": 4,
        "upper_height_in": 30, "upper_depth_in": 12,
        "tall_height_in": 84, "tall_depth_in": 24,
        "shelves_base": 1, "shelves_upper": 2, "shelves_tall": 4,
        "interior_material": "White melamine",
    },
    "laminate_faces": {"fronts": True, "exposed_ends": True, "toe_kick": False, "open_interior": True},
    "hardware": {
        "hinges_per_door_up_to_40in": 2, "hinges_per_door_up_to_60in": 3, "hinges_per_door_taller": 4,
        "slide_pairs_per_drawer": 1, "slide_pairs_per_bin": 1,
        "pulls_per_door": 1, "pulls_per_drawer": 1, "pulls_per_bin": 1,
    },
    "supports": {"counter_bracket_spacing_in": 24, "floating_shelf_bracket_spacing_in": 32},
}

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "docs" / "estimating_rules.toml"


class Rules:
    def __init__(self, data: dict | None = None):
        self.data = deepcopy(DEFAULTS)
        for section, values in (data or {}).items():
            if isinstance(values, dict):
                self.data.setdefault(section, {}).update(values)

    @classmethod
    def load(cls, path: Path | None = None) -> "Rules":
        path = path or DEFAULT_PATH
        if not path.exists():
            return cls()
        with path.open("rb") as f:
            return cls(tomllib.load(f))

    def get(self, section: str, key: str):
        return self.data[section][key]

    def num(self, section: str, key: str) -> Decimal:
        return Decimal(str(self.data[section][key]))

    def waste(self, category: str) -> Decimal:
        w = self.data["waste"]
        return Decimal(str(w.get(category, w["default"])))
