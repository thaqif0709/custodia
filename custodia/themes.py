"""Colour themes for Custodia's windows. Each desktop character has a matching one.

Within a theme every colour value is distinct, so the widget can recolour what is
already on screen by mapping old colour -> new colour.
"""

# Keys match the colour constants in custodia.widget; "glass" keys go to custodia.glassui.
THEMES = {
    # the original dark frosted glass (ostrich)
    "dark": dict(
        TEXT="#eef0f3", DIM="#a7afbb", HINT="#7f8796", GRID="#3d434e",
        BTN_BG="#343a48", BTN_EDGE="#4a5264", BTN_HOVER="#424a5b",
        BANNER_BG="#5b2a30", BANNER_EDGE="#8a3b43",
        GOOD="#3ecf8e", WARN="#f5a524", BAD="#f25f5c", PANEL="#1d2027", BG="#15171c",
        ACCENTS={"CPU": "#4ea1ff", "RAM": "#b48cff", "GPU": "#3fd08f", "NET": "#5ad1e6",
                 "DISK": "#e6c15a"},
        glass=dict(TINT=(17, 19, 25), TINT_ALPHA=0.56, FALLBACK_BASE=(44, 48, 58),
                   FALLBACK_BG="#1b1e25", BORDER=(255, 255, 255), BORDER_GAIN=1.0,
                   SHEEN=22),
    ),
    # soft pink and cute (knight kitten)
    "sakura": dict(
        TEXT="#5b2340", DIM="#94597a", HINT="#b8849f", GRID="#eab3c9",
        BTN_BG="#ffd6e5", BTN_EDGE="#f08fb4", BTN_HOVER="#ffc4da",
        BANNER_BG="#ffc9d6", BANNER_EDGE="#e8577f",
        GOOD="#1fa776", WARN="#d97a06", BAD="#e0365e", PANEL="#fde4ee", BG="#fbd9e6",
        ACCENTS={"CPU": "#ec4f93", "RAM": "#9b5de5", "GPU": "#20a99a", "NET": "#3a8ee6",
                 "DISK": "#e0812c"},
        glass=dict(TINT=(255, 222, 235), TINT_ALPHA=0.66, FALLBACK_BASE=(252, 214, 229),
                   FALLBACK_BG="#fcd6e5", BORDER=(255, 255, 255), BORDER_GAIN=2.6,
                   SHEEN=40),
    ),
    # dark glass, neon edges (mecha spider)
    "neon": dict(
        TEXT="#e6fbff", DIM="#7fcfe0", HINT="#4f8597", GRID="#173d4d",
        BTN_BG="#0e2430", BTN_EDGE="#00e5ff", BTN_HOVER="#15384a",
        BANNER_BG="#3a0a2c", BANNER_EDGE="#ff2bd6",
        GOOD="#39ff88", WARN="#ffb000", BAD="#ff3860", PANEL="#0a0e1a", BG="#060912",
        ACCENTS={"CPU": "#00e5ff", "RAM": "#ff4fd8", "GPU": "#b6ff00", "NET": "#ffe600",
                 "DISK": "#ff7a18"},
        glass=dict(TINT=(6, 9, 20), TINT_ALPHA=0.74, FALLBACK_BASE=(10, 14, 28),
                   FALLBACK_BG="#0a0e1c", BORDER=(0, 229, 255), BORDER_GAIN=3.0,
                   SHEEN=10),
    ),
}

FOR_CHARACTER = {"ostrich": "dark", "cat": "sakura", "spider": "neon"}
DEFAULT = "dark"


def for_character(key: str) -> str:
    return FOR_CHARACTER.get(key, DEFAULT)


def colour_keys(theme: dict):
    """(name, value) pairs for every plain colour, accents included as ACCENTS.<key>."""
    for k, v in theme.items():
        if k == "glass":
            continue
        if k == "ACCENTS":
            for ak, av in v.items():
                yield f"ACCENTS.{ak}", av
        else:
            yield k, v
