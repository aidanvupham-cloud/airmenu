"""Interactive holographic workspace widgets for the Stark HUD."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class HoloCard:
    card_id: str
    title: str
    x: float
    y: float
    w: float
    h: float
    lines: list[str] = field(default_factory=list)

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px <= self.x + self.w and self.y <= py <= self.y + self.h


@dataclass
class HoloButton:
    button_id: str
    label: str
    x: float
    y: float
    r: float = 34.0

    def contains(self, px: float, py: float) -> bool:
        return (px - self.x) ** 2 + (py - self.y) ** 2 <= self.r ** 2


@dataclass
class MonitorTile:
    index: int
    label: str
    x: float
    y: float
    w: float
    h: float
    active: bool = False

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px <= self.x + self.w and self.y <= py <= self.y + self.h


class HoloPlayground:
    def __init__(self) -> None:
        self.cards = [
            HoloCard("telemetry", "TELEMETRY CORE", 36, 620, 280, 132, ["X  —", "Y  —", "PINCH  —"]),
            HoloCard("quick", "QUICK ACTION PAD", 336, 620, 280, 132, ["PINCH A CARD", "TO SLIDE IT"]),
        ]
        self.buttons = [
            HoloButton("takeover", "OS LINK", 980, 168),
            HoloButton("monitors", "DISPLAY", 980, 268),
            HoloButton("calibrate", "CALIBRATE", 980, 368),
            HoloButton("accuracy", "PINCH TEST", 980, 468),
        ]
        self.tiles: list[MonitorTile] = []
        self.dragging_id: str | None = None
        self._drag_dx = 0.0
        self._drag_dy = 0.0
        self.accuracy_active = False
        self.accuracy_target = (640.0, 250.0)
        self.accuracy_hits = 0
        self.accuracy_shots = 0
        self.last_action = "HUD READY"

    def layout_tiles(self, monitors, active_index: int, origin: tuple[float, float] = (36.0, 392.0)) -> None:
        self.tiles = []
        x, y = origin
        for monitor in monitors:
            self.tiles.append(
                MonitorTile(
                    index=monitor.index,
                    label=monitor.label,
                    x=x,
                    y=y,
                    w=92,
                    h=34,
                    active=monitor.index == active_index,
                )
            )
            x += 102

    def card_at(self, px: float, py: float) -> HoloCard | None:
        for card in reversed(self.cards):
            if card.contains(px, py):
                return card
        return None

    def button_at(self, px: float, py: float) -> HoloButton | None:
        for button in self.buttons:
            if button.contains(px, py):
                return button
        return None

    def tile_at(self, px: float, py: float) -> MonitorTile | None:
        for tile in self.tiles:
            if tile.contains(px, py):
                return tile
        return None

    def begin_drag(self, px: float, py: float) -> bool:
        card = self.card_at(px, py)
        if card is None:
            return False
        self.dragging_id = card.card_id
        self._drag_dx = px - card.x
        self._drag_dy = py - card.y
        self.last_action = f"GRAB {card.title}"
        return True

    def drag_to(self, px: float, py: float, bounds: tuple[float, float, float, float]) -> None:
        if self.dragging_id is None:
            return
        x1, y1, x2, y2 = bounds
        for card in self.cards:
            if card.card_id != self.dragging_id:
                continue
            card.x = min(max(px - self._drag_dx, x1), x2 - card.w)
            card.y = min(max(py - self._drag_dy, y1), y2 - card.h)
            return

    def end_drag(self) -> None:
        if self.dragging_id is not None:
            self.last_action = "CARD RELEASED"
        self.dragging_id = None

    def register_accuracy_shot(self, px: float, py: float) -> str:
        if not self.accuracy_active:
            return ""
        self.accuracy_shots += 1
        tx, ty = self.accuracy_target
        hit = (px - tx) ** 2 + (py - ty) ** 2 <= 28 ** 2
        if hit:
            self.accuracy_hits += 1
            self.last_action = f"PINCH HIT  {self.accuracy_hits}/{self.accuracy_shots}"
        else:
            self.last_action = f"PINCH MISS  {self.accuracy_hits}/{self.accuracy_shots}"
        return self.last_action
