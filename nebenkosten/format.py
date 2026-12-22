"""Deutsche Zahlen- und Datumsformate, kaufmännisches Runden."""
from __future__ import annotations

import re

from datetime import date
from decimal import ROUND_HALF_UP, Decimal


def runde(x: float, stellen: int = 2) -> float:
    """Kaufmännisch runden (wie RUNDEN in Excel), nicht wie Pythons round()."""
    q = Decimal(1).scaleb(-stellen)
    # repr mit 12 Stellen entfernt binäres Rauschen wie 2.4999999999999996
    return float(Decimal(f"{x:.12f}").quantize(q, rounding=ROUND_HALF_UP))


def zahl(x: float | None, stellen: int = 2, fest: bool = True) -> str:
    if x is None:
        return "–"
    s = f"{runde(x, stellen):,.{stellen}f}"
    if not fest and "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(",", "#").replace(".", ",").replace("#", ".")


def euro(x: float | None) -> str:
    return "–" if x is None else f"{zahl(x)}\u00a0€"


def prozent(anteil: float, stellen: int = 1) -> str:
    return f"{zahl(anteil * 100, stellen)}\u00a0%"


def datum(d: date | None) -> str:
    return "–" if d is None else d.strftime("%d.%m.%Y")


def lies_zahl(text) -> float | None:
    """'1.234,56', '1234,56', '1234.56' oder '1.234' (deutsche Tausender) -> float.

    Leerer Text ergibt None, unlesbarer Text einen ValueError.
    """
    if text is None or isinstance(text, (int, float)):
        return None if text is None else float(text)
    t = str(text).replace("€", "").replace("\u00a0", "").replace(" ", "").strip()
    if not t:
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?[1-9]\d{0,2}(\.\d{3})+", t):  # 5.741 ist fünftausend…
        t = t.replace(".", "")
    wert = float(t)
    if wert != wert or wert in (float("inf"), float("-inf")):
        raise ValueError("keine gültige Zahl")
    return wert
