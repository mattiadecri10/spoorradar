"""Een rit met zijn stops, zoals die live wordt bijgehouden en later wordt vastgelegd."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models import MaterialUnit, series_of

NS_OPERATORS = ("NS", "NS Int", "R-net NS")


@dataclass(slots=True)
class Stop:
    station: str
    name: str
    arr_planned: int | None = None
    arr_actual: int | None = None
    arr_delay: int | None = None
    dep_planned: int | None = None
    dep_actual: int | None = None
    dep_delay: int | None = None
    arr_cancelled: bool = False
    dep_cancelled: bool = False
    passing: bool = False  # geplande doorkomst zonder stop
    arr_platform_planned: str | None = None
    arr_platform_actual: str | None = None
    dep_platform_planned: str | None = None
    dep_platform_actual: str | None = None
    arr_status: int | None = None
    dep_status: int | None = None
    ts_arr: int = 0  # tijdstip van het bericht dat de aankomstvelden zette
    ts_dep: int = 0

    @property
    def t_in(self) -> int | None:
        for value in (self.arr_actual, self.arr_planned, self.dep_actual, self.dep_planned):
            if value is not None:
                return value
        return None

    @property
    def t_out(self) -> int | None:
        for value in (self.dep_actual, self.dep_planned, self.arr_actual, self.arr_planned):
            if value is not None:
                return value
        return None

    @property
    def cancelled(self) -> bool:
        has_arr = self.arr_planned is not None
        has_dep = self.dep_planned is not None
        if has_arr and has_dep:
            return self.arr_cancelled and self.dep_cancelled
        if has_arr:
            return self.arr_cancelled
        return self.dep_cancelled

    @property
    def platform(self) -> str | None:
        return self.dep_platform_actual or self.arr_platform_actual or self.dep_platform_planned or self.arr_platform_planned

    @property
    def platform_changed(self) -> bool:
        planned = self.dep_platform_planned or self.arr_platform_planned
        return bool(planned and self.platform and planned != self.platform)


@dataclass(slots=True)
class Service:
    service_date: str
    train_no: int
    operator: str | None = None
    type_code: str | None = None
    type_name: str | None = None
    line: str | None = None
    stops: list[Stop] = field(default_factory=list)
    material: list[MaterialUnit] = field(default_factory=list)
    has_journey: bool = False
    is_bus: bool = False
    updated: int = 0
    dirty: bool = True
    db_id: int | None = None

    @property
    def key(self) -> tuple[str, int]:
        return (self.service_date, self.train_no)

    @property
    def calls(self) -> list[Stop]:
        """Stations waar de trein volgens plan of in werkelijkheid stopt (geen doorkomsten)."""
        return [s for s in self.stops if not s.passing]

    @property
    def origin(self) -> Stop | None:
        calls = self.calls
        return calls[0] if calls else None

    @property
    def destination(self) -> Stop | None:
        calls = self.calls
        return calls[-1] if calls else None

    @property
    def cancelled_level(self) -> int:
        """0 rijdt, 1 deels uitgevallen, 2 volledig uitgevallen."""
        calls = self.calls
        if not calls:
            return 0
        n = sum(1 for s in calls if s.cancelled)
        if n == 0:
            return 0
        return 2 if n == len(calls) else 1

    @property
    def is_ns(self) -> bool:
        return self.operator in NS_OPERATORS

    @property
    def series(self) -> int:
        return series_of(self.train_no)

    def stop_at(self, station: str) -> Stop | None:
        for stop in self.stops:
            if stop.station == station:
                return stop
        return None

    def window(self) -> tuple[int, int] | None:
        """(eerste vertrek, laatste aankomst) over de stops die echt gereden worden."""
        run = [s for s in self.stops if not s.cancelled and (s.t_in is not None or s.t_out is not None)]
        if len(run) < 2:
            return None
        start, end = run[0].t_out, run[-1].t_in
        if start is None or end is None:
            return None
        return start, end

    def planned_window(self) -> tuple[int, int] | None:
        calls = [s for s in self.calls if s.dep_planned is not None or s.arr_planned is not None]
        if len(calls) < 2:
            return None
        start = calls[0].dep_planned or calls[0].arr_planned
        end = calls[-1].arr_planned or calls[-1].dep_planned
        if start is None or end is None:
            return None
        return start, end
