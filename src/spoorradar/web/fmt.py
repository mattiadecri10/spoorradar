"""Getallen en datums opmaken in het Nederlands en Engels."""

from __future__ import annotations

from datetime import date

MONTHS = {
    "nl": ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
           "november", "december"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
}
WEEKDAYS = {
    "nl": ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}
WEEKDAYS_SHORT = {"nl": ["ma", "di", "wo", "do", "vr", "za", "zo"], "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]}


class Fmt:
    def __init__(self, lang: str) -> None:
        self.lang = lang
        self.weekdays = WEEKDAYS[lang]
        self.weekdays_short = WEEKDAYS_SHORT[lang]

    def _local(self, text: str) -> str:
        """Engelse notatie (1,234.5) naar de Nederlandse (1.234,5)."""
        return text.translate(str.maketrans(",.", ".,")) if self.lang == "nl" else text

    def num(self, value: float | None) -> str:
        return "–" if value is None else self._local(f"{round(value):,}")

    def dec(self, value: float | None, digits: int = 1) -> str:
        return "–" if value is None else self._local(f"{value:,.{digits}f}")

    def pct(self, value: float | None, digits: int = 1) -> str:
        return "–" if value is None else f"{self.dec(value, digits)}%"

    def pp(self, value: float | None) -> str:
        """Verschil in procentpunten, met teken."""
        if value is None:
            return ""
        sign = "+" if value > 0 else ("−" if value < 0 else "±")
        unit = "pp" if self.lang == "en" else "procentpunt"
        return f"{sign}{self.dec(abs(value))} {unit}"

    def big(self, value: int) -> str:
        """Groot aantal in woorden: 19,7 miljoen."""
        if value >= 1_000_000:
            return f"{self.dec(value / 1_000_000)} {'miljoen' if self.lang == 'nl' else 'million'}"
        return self.num(value)

    def month(self, ym: str, short: bool = False) -> str:
        name = MONTHS[self.lang][int(ym[5:7]) - 1]
        return f"{name[:3] if short else name} {ym[:4]}"

    def day(self, iso: str, weekday: bool = False, year: bool = True) -> str:
        d = date.fromisoformat(iso)
        text = f"{d.day} {MONTHS[self.lang][d.month - 1]}" + (f" {d.year}" if year else "")
        return f"{self.weekdays[d.weekday()]} {text}" if weekday else text

    def period(self, key: str) -> str:
        if len(key) == 4:
            return key
        return self.month(key) if len(key) == 7 else self.day(key)

    def delay(self, seconds: int | None) -> str:
        if seconds is None:
            return "–"
        return f"+{max(0, seconds) // 60} min"
