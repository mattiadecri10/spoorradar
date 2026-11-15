"""Een vastgelegde dag terugkijken: de ritten van die dag in een eigen toestand, zonder GPS."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from ..state.live import LiveState

TZ = ZoneInfo("Europe/Amsterdam")
KEEP_DAYS = 2  # zoveel dagen blijven in het geheugen


class Replay:
    def __init__(self, store, tracks) -> None:
        self.store = store
        self.tracks = tracks
        self._days: OrderedDict[str, LiveState] = OrderedDict()
        self._lock = threading.Lock()
        self._range_cache: tuple[float, tuple[str, str, str] | None] | None = None

    def moment(self, day: str, minute: int) -> int:
        """Het tijdstip `minute` minuten na middernacht (Nederlandse tijd) op die dag. ValueError bij een ongeldige datum."""
        d = date.fromisoformat(day)
        return int(datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp()) + max(0, min(1439, minute)) * 60

    def _range(self) -> tuple[str, str, str] | None:
        """Eerste en laatste vastgelegde dag; tien minuten onthouden, want de vraag leest de hele rittenindex."""
        if self._range_cache is None or self._range_cache[0] < time.monotonic():
            self._range_cache = (time.monotonic() + 600, self.store.day_range("9999-12-31"))
        return self._range_cache[1]

    def state(self, day: str) -> LiveState:
        """De ritten van deze dag en de dag ervoor, want ritten lopen door na middernacht.

        ValueError als de dag ongeldig is of buiten de vastgelegde periode valt.
        """
        date.fromisoformat(day)
        found = self._range()
        if found is None or not found[0] <= day <= found[1]:
            raise ValueError(day)
        with self._lock:
            state = self._days.get(day)
            if state is not None:
                self._days.move_to_end(day)
                return state
            before = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
            state = LiveState(self.tracks, lambda: 0)
            for svc in self.store.load_days([before, day]):
                for stop in svc.stops:
                    station = self.tracks.stations.get(stop.station)
                    if station is not None:
                        stop.name = station.name
                state.services[svc.key] = svc
            self._days[day] = state
            while len(self._days) > KEEP_DAYS:
                self._days.popitem(last=False)
            return state
