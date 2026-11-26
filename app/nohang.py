"""No hangs-økta i appen: grepene på rundgang og mobilitetsøvelsene i pausene, per bruker.

Treneren kan endre oppsettet (set_nohang_setup). Uten eget oppsett brukes standarden under:
fire fingre først og sist, tofingergrepene i midten når fingrene er varme. Antallet er for den vanlige
varianten (10 s på / 20 s av, 20 heng); varianten med mobilitet (10 s på / 50 s av, 10 heng) bruker samme
rekkefølge med halvparten av hengene.
"""

import json

DEFAULT_GRIPS = [
    {"grip": "Trefinger drag", "reps": 3},
    {"grip": "Half crimp", "reps": 3},
    {"grip": "Front 2 drag", "reps": 2},
    {"grip": "Middle 2 drag", "reps": 2},
    {"grip": "Front 2 half crimp", "reps": 2},
    {"grip": "Middle 2 half crimp", "reps": 2},
    {"grip": "Trefinger drag", "reps": 3},
    {"grip": "Half crimp", "reps": 3},
]

DEFAULT_MOBILITY = [
    "90/90 hofte", "Dyp knebøy (hold)", "Hoftebøyer-tøy (utfall)", "Froskestilling",
    "Cossack squat", "Hamstring (fremoverbøy)", "Sommerfugl", "Due (pigeon)",
]


def setup(raw: str | None) -> dict:
    """Brukerens oppsett, med standard der noe mangler."""
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    return {"grips": data.get("grips") or DEFAULT_GRIPS, "mobility": data.get("mobility") or DEFAULT_MOBILITY}
