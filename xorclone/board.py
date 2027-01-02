"""The 32x32 playfield widget: cached board art + lightweight animations."""

from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath,
    QPen, QPixmap, QRadialGradient, QTextDocument,
)
from PySide6.QtWidgets import QWidget

from . import animations, config, level_messages, theme, tiles
from .engine import (
    BALLOON, CHICKEN, CRYSTAL, CUSTOM_TELEPORT, DOLL, EXIT, FENCE, FIREWORK,
    FISH, GLASS, H_BOMB, H_FIELD, ICON_TO_CHAR, MASK, OBSIDIAN, PETARDA,
    PLATE_GATE, PLAYER0, PLAYER1, RAM, RIGHT_BOMB, SPACE, SWIFT, TELEPORT,
    UP_BOMB, V_BOMB, V_FIELD, GameState, W, H,
)
from .fog import (
    FogOfWar, render_fog_main, render_fog_stars,
    render_fog_stars_view, render_fog_view,
)

AMP = Qt.AlignmentFlag
NO_PEN = Qt.PenStyle.NoPen

def _c(color: str | QColor, alpha: float = 1.0) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c

def _ease_out(k: float) -> float:
    k = max(0.0, min(1.0, k))
    return 1.0 - (1.0 - k) ** 2.4

def _blend(c1: str | QColor, c2: str | QColor, t: float) -> QColor:
    a, b = QColor(c1), QColor(c2)
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )

def _particles(seed: int, n: int, speed_lo: float, speed_hi: float,
               size_lo: float, size_hi: float, colors: list[str]):
    rng = random.Random(seed)
    return [(rng.uniform(0.0, math.tau), rng.uniform(speed_lo, speed_hi),
             rng.uniform(size_lo, size_hi), colors[rng.randrange(len(colors))]) for _ in range(n)]

class BoardView(QWidget):
    slide_ended = Signal()
    cells_swapped = Signal(int, int, int, int)

    ENABLE_PERFORMANCE_LOGGING = False

    PAD = config.BOARD_PAD
    SLIDE_PER_CELL = config.SLIDE_PER_CELL
    SLIDE_MIN_DUR = config.SLIDE_MIN_DUR
    ZOOM_CELLS = config.ZOOM_CELLS
    ZOOM_LEVELS = config.ZOOM_LEVELS
    ZOOM_MARGIN = config.ZOOM_MARGIN
    ZOOM_EDGE_DISTANCE = config.ZOOM_EDGE_DISTANCE
    ZOOM_PAN_PER_CELL = config.ZOOM_PAN_PER_CELL
    ZOOM_PAN_MAX = config.ZOOM_PAN_MAX
    ANIM_CACHE_INTERVAL = config.ANIM_CACHE_INTERVAL
    DEATH_CAM_HOLD = config.DEATH_CAM_HOLD
    EXIT_ENTRY_DUR = config.EXIT_ENTRY_DUR

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 420)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.state: GameState | None = None
        self._animations_enabled = True

        self._base: QPixmap | None = None
        self._base_key = None
        # (side, dpr, zoomed) поверхности, для которой нарисован _base.
        # Dirty Rect допустим только на той же поверхности: после resize или
        # переключения зума старый pixmap нельзя патчить и выдавать за новый.
        self._base_surface: tuple[float, float, bool] | None = None

        # Для Dirty Rect
        self._prev_grid_bytes: bytes | None = None
        self._prev_wall_vis: bool = True
        self._prev_exit_open: bool = False
        self._prev_cam: tuple[int, int] = (0, 0)
        # Dynamic state of floor devices (levers / pressure plates) changes
        # how gates and levers are drawn even when the grid bytes stay equal.
        self._prev_gate_sig: tuple[bool, bool] = (False, False)

        self._anim_cache: QPixmap | None = None
        self._anim_cache_key = None

        self._fields: list[tuple[int, int, str]] = []
        self._teleports: list[tuple[int, int, str, int, bool]] = []
        self._animated_gates: list[tuple[int, int, bool]] = []
        self._exits: list[tuple[int, int]] = []
        self._effects: list[dict] = []
        self._popups: list[dict] = []
        self._time = 0.0
        self._last_wall = time.monotonic()
        self._seed = 1
        self._win_exit_active = False
        self._win_exit_player: int | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(config.BOARD_TICK_MS)  # ~60 FPS
        self._timer.timeout.connect(self._tick)
        self._animating_cells: set[tuple[int, int]] = set()

        self._fog = FogOfWar()
        self._fog_history: list[bytes] = []
        self._fog_main_pixmap: QPixmap | None = None
        self._fog_main_key = None
        self._fog_stars_pixmap: QPixmap | None = None
        self._fog_stars_key = None

        self._zoomed = False
        self._zoom_cells = 0
        self._cam_x = 0
        self._cam_y = 0
        # Last movement direction of each shield (for zoom look-ahead):
        # +1 = right/down, -1 = left/up.  Default is centred (4, 4).
        self._player_leads: list[list[int]] = [[1, 1], [1, 1]]
        self._manual_camera = False
        self._manual_cam_target: tuple[int, int] | None = None
        self._death_cam_hold: tuple[int, int, float] | None = None
        self._last_cur = 0
        # Плавный переезд окна зума: целевые координаты — _cam_x/_cam_y,
        # отображаемые дробные — _view_x/_view_y, текущий переезд — _cam_anim.
        self._view_x = 0.0
        self._view_y = 0.0
        self._cam_anim: tuple[float, float, float, float, float, float] | None = None

        self._shield_cache: QPixmap | None = None
        self._shield_cache_key = None
        # In-game drag editing (only enabled from maps launched in the editor).
        self._drag_mode = False
        self._drag_source: tuple[int, int] | None = None
        self._drag_hover: tuple[int, int] | None = None
        self._drag_char: str | None = None
        self._fog_overlay_hidden = False
        self._issue_cells: set[tuple[int, int]] = set()

        self._glow_cache: QPixmap | None = None
        self._glow_cache_key = None
        self._border_cache: QPixmap | None = None
        self._border_cache_key = None

        self._perf_frame_count = 0
        self._perf_totals = {
            "frame": 0.0, "base": 0.0, "anim": 0.0,
            "shield": 0.0, "fog": 0.0, "effects": 0.0,
            "border": 0.0, "glow": 0.0
        }
        self._base_hits = 0
        self._base_misses = 0
        self._anim_hits = 0
        self._anim_misses = 0
        self._shield_hits = 0
        self._shield_misses = 0

    def _print_perf_stats(self):
        if not self.ENABLE_PERFORMANCE_LOGGING or self._perf_frame_count == 0:
            return

        count = self._perf_frame_count
        base_total = self._base_hits + self._base_misses
        base_hit_rate = (self._base_hits / base_total * 100) if base_total > 0 else 0.0
        anim_total = self._anim_hits + self._anim_misses
        anim_hit_rate = (self._anim_hits / anim_total * 100) if anim_total > 0 else 0.0
        shield_total = self._shield_hits + self._shield_misses
        shield_hit_rate = (self._shield_hits / shield_total * 100) if shield_total > 0 else 0.0

        print("\n" + "="*70)
        print(f"PERFORMANCE LOG (Last {count} frames)")
        print(f"Base Cache Hit Rate  : {base_hit_rate:5.1f}% (Hits: {self._base_hits:4d}, Misses: {self._base_misses:4d})")
        print(f"Anim Cache Hit Rate  : {anim_hit_rate:5.1f}% (Hits: {self._anim_hits:4d}, Misses: {self._anim_misses:4d})")
        print(f"Shield Cache Hit Rate: {shield_hit_rate:5.1f}% (Hits: {self._shield_hits:4d}, Misses: {self._shield_misses:4d})")
        print(f"Total Frame Avg      : {(self._perf_totals['frame'] / count) * 1000:6.2f} ms")
        print(f"  ├─ Glow    : {(self._perf_totals['glow'] / count) * 1000:6.2f} ms")
        print(f"  ├─ Base    : {(self._perf_totals['base'] / count) * 1000:6.2f} ms")
        print(f"  ├─ Anim    : {(self._perf_totals['anim'] / count) * 1000:6.2f} ms")
        print(f"  ├─ Fog     : {(self._perf_totals['fog'] / count) * 1000:6.2f} ms")
        print(f"  ├─ Effects : {(self._perf_totals['effects'] / count) * 1000:6.2f} ms")
        print(f"  ├─ Shield  : {(self._perf_totals['shield'] / count) * 1000:6.2f} ms")
        print(f"  └─ Border  : {(self._perf_totals['border'] / count) * 1000:6.2f} ms")
        print(f"Zoomed: {self._zoomed} ({self._zoom_cells}), Cam: ({self._cam_x}, {self._cam_y})")
        print(f"Animating cells: {len(self._animating_cells)}, Effects: {len(self._effects)}")
        print("="*70 + "\n")

        self._perf_frame_count = 0
        for k in self._perf_totals:
            self._perf_totals[k] = 0.0
        self._base_hits = 0
        self._base_misses = 0
        self._anim_hits = 0
        self._anim_misses = 0
        self._shield_hits = 0
        self._shield_misses = 0

    def zoomed(self) -> bool: return self._zoomed

    def zoom_cells(self) -> int:
        """Current zoom viewport size in cells: 0 (off), 8 or 16."""
        return self._zoom_cells

    # ------------------------------------------------------------------
    # Animation policy (registry + "disable animations" setting)
    # ------------------------------------------------------------------
    def animations_enabled(self) -> bool:
        return self._animations_enabled

    def _animation_on(self, name: str) -> bool:
        return animations.enabled(name, self._animations_enabled)

    def _effect_animation_on(self, kind: str) -> bool:
        if kind == "slide":
            return self._animation_on("board_slide")
        if kind == "explosion":
            return self._animation_on("board_explosion")
        return self._animation_on("board_effects")

    def _ambient_clock_needed(self) -> bool:
        return (self._animation_on("board_tiles")
                or self._animation_on("board_shield"))

    def _tile_animation_time(self) -> float:
        return self._time if self._animation_on("board_tiles") else 0.0

    def _shield_animation_time(self) -> float:
        return self._time if self._animation_on("board_shield") else 0.0

    def _sync_timer(self) -> None:
        """Run the 60 FPS clock only when something on screen can animate."""
        if not self.isVisible():
            return
        need = (self._ambient_clock_needed() or bool(self._effects)
                or self._cam_anim is not None or bool(self._popups))
        if need:
            if not self._timer.isActive():
                self._last_wall = time.monotonic()
                self._timer.start()
        elif self._timer.isActive():
            self._timer.stop()

    def set_animations_enabled(self, enabled: bool) -> None:
        """Apply the "disable animations" preference without touching state.

        Effects whose registry entry is disabled are removed at once, and the
        board is repainted in its final state.  Game state, undo history and
        the move counter are never modified here; slides that were interrupted
        still emit ``slide_ended`` so pending sound callbacks resolve.
        """
        enabled = bool(enabled)
        if enabled == self._animations_enabled:
            return
        self._animations_enabled = enabled
        if not self._animation_on("board_camera") and self._cam_anim is not None:
            # Finish the pan immediately instead of leaving the camera between cells.
            self._view_x, self._view_y = float(self._cam_x), float(self._cam_y)
            self._cam_anim = None
        removed_slides = sum(
            1 for e in self._effects
            if e["kind"] == "slide" and not self._effect_animation_on("slide")
        )
        self._effects = [e for e in self._effects
                         if self._effect_animation_on(e["kind"])]
        if not self._effect_animation_on("burst"):
            self._death_cam_hold = None
        self._rebuild_animating_cells()
        if removed_slides:
            self._base = None
            self._base_key = None
        self._anim_cache = self._anim_cache_key = None
        self._shield_cache = self._shield_cache_key = None
        self._sync_timer()
        self.update()
        for _ in range(removed_slides):
            self.slide_ended.emit()

    def clear_tile_cache(self) -> None:
        self._base = self._base_key = self._base_surface = None
        self._anim_cache = self._anim_cache_key = None
        self._prev_grid_bytes = None
        self._prev_wall_vis = True
        self._prev_exit_open = False
        self._prev_cam = (0, 0)
        self._prev_gate_sig = (False, False)

    def _set_zoom(self, cells: int) -> None:
        cells = int(cells)
        if cells not in self.ZOOM_LEVELS:
            cells = 0
        if cells == self._zoom_cells and bool(cells) == self._zoomed:
            return
        was_zoomed = self._zoomed
        self._zoomed = bool(cells)
        self._zoom_cells = cells
        self._manual_camera = False
        self._manual_cam_target = None
        self._death_cam_hold = None
        if self._zoomed and not was_zoomed:
            self._player_leads = [[1, 1], [1, 1]]
        # The base pixmap is painted for one exact viewport; switching between
        # 8x8 and 16x16 must never patch it through the dirty-rect shortcut.
        self._base = None
        self._base_key = None
        self._invalidate()
        self._fog_main_pixmap = self._fog_main_key = None
        self._fog_stars_pixmap = self._fog_stars_key = None
        self._shield_cache = self._shield_cache_key = None
        self._center_camera_on_active()
        self._sync_timer()
        self.update()

    def set_zoomed(self, on: bool) -> None:
        on = bool(on)
        if on == self._zoomed:
            return
        self._set_zoom(self.ZOOM_CELLS if on else 0)

    def set_zoom_cells(self, cells: int) -> None:
        """Select a zoom viewport (8 or 16 cells); any other value turns it off."""
        self._set_zoom(cells)

    def cycle_zoom(self) -> int:
        """Cycle the zoom modes: off -> 8x8 -> 16x16 -> off."""
        levels = self.ZOOM_LEVELS
        if self._zoom_cells in levels:
            idx = levels.index(self._zoom_cells)
            nxt = levels[idx + 1] if idx + 1 < len(levels) else 0
        else:
            nxt = levels[0]
        self._set_zoom(nxt)
        return self._zoom_cells

    def manual_camera(self) -> bool:
        return self._manual_camera

    def _target_for_pos(self, px: int, py: int) -> tuple[int, int]:
        win = self._zoom_cells or self.ZOOM_CELLS
        lead_x, lead_y = 1, 1
        if self.state is not None:
            lead_x, lead_y = self._player_leads[self.state.cur]
        # Lead the camera in the direction the active shield is moving:
        # by default the shield stays near the window centre, one cell closer
        # to the edge it moves towards (3 cells from that edge in 8x8, 7 in
        # 16x16).  ``ZOOM_EDGE_DISTANCE`` overrides the distance explicitly.
        edge = self.ZOOM_EDGE_DISTANCE
        if edge is None:
            off_x = win // 2 - 1 if lead_x < 0 else win // 2
            off_y = win // 2 - 1 if lead_y < 0 else win // 2
        else:
            edge = max(0, min(win - 1, int(edge)))
            off_x = win - 1 - edge if lead_x >= 0 else edge
            off_y = win - 1 - edge if lead_y >= 0 else edge
        cx = max(0, min(W - win, px - off_x))
        cy = max(0, min(H - win, py - off_y))
        m = self.ZOOM_MARGIN
        if px - cx < m: cx = max(0, px - m)
        if px - cx > win - 1 - m: cx = min(W - win, px - (win - 1 - m))
        if py - cy < m: cy = max(0, py - m)
        if py - cy > win - 1 - m: cy = min(H - win, py - (win - 1 - m))
        return max(0, min(W - win, cx)), max(0, min(H - win, cy))

    def _camera_target(self) -> tuple[int, int]:
        """Integer camera cell that should be at the top-left of the zoom view."""
        st = self.state
        if st is None or not self._zoomed:
            return 0, 0
        if self._manual_camera and self._manual_cam_target is not None:
            return self._manual_cam_target
        if self._death_cam_hold is not None:
            hx, hy, until = self._death_cam_hold
            if self._time < until:
                return hx, hy
            self._death_cam_hold = None
        pos = st.player_pos(st.cur)
        if pos is None:
            for p in (0, 1):
                if st.alive[p]:
                    pos = st.player_pos(p)
                    if pos is not None: break
        if pos is None:
            return 0, 0
        return self._target_for_pos(pos[0], pos[1])

    def pan_to_map_cell(self, gx: int, gy: int) -> bool:
        """Move the zoomed viewport to a cell clicked on the minimap."""
        if not self._zoomed:
            return False
        win = self._zoom_cells or self.ZOOM_CELLS
        tx = max(0, min(W - win, int(gx) - win // 2))
        ty = max(0, min(H - win, int(gy) - win // 2))
        self._manual_camera = True
        self._manual_cam_target = (tx, ty)
        self._death_cam_hold = None
        self._update_camera()
        self.update()
        return True

    def recenter_on_active(self) -> None:
        """Stop manual minimap navigation and snap the zoom onto the active shield."""
        if not self._zoomed:
            return
        self._manual_camera = False
        self._manual_cam_target = None
        self._death_cam_hold = None
        self._center_camera_on_active()
        self._sync_timer()
        self.update()

    def _center_camera_on_active(self) -> None:
        """Snap the camera (and displayed view) onto the active shield."""
        self._cam_x, self._cam_y = self._camera_target()
        self._view_x = float(self._cam_x)
        self._view_y = float(self._cam_y)
        self._cam_anim = None

    def _camera_view(self) -> tuple[float, float]:
        """Fractional top-left camera position used for rendering and caches."""
        if not self._zoomed:
            return 0.0, 0.0
        return round(self._view_x, 4), round(self._view_y, 4)

    def _camera_pin_active(self) -> bool:
        """True while a zoom pan is in progress (active shield is pinned)."""
        return (self._zoomed and self._cam_anim is not None
                and not self._manual_camera
                and self._animation_on("board_camera"))

    def _pinned_shield_pos(self, pos: tuple[int, int]) -> tuple[float, float]:
        """World cell of the active shield that keeps it fixed on screen.

        The logical position is already the destination cell, while the view
        is still travelling towards the camera target.  Subtracting the
        remaining camera travel cancels the pan for the active shield, so the
        board slides underneath while the shield stays in place.  At map edges
        the camera does not move and the offset is zero.
        """
        vx, vy = self._camera_view()
        return (pos[0] - (self._cam_x - vx),
                pos[1] - (self._cam_y - vy))

    def _shield_visual_pos(self, idx: int, pos: tuple[int, int]) -> tuple[float, float]:
        if (self.state is not None and idx == self.state.cur
                and self._camera_pin_active()):
            return self._pinned_shield_pos(pos)
        return float(pos[0]), float(pos[1])

    def _advance_camera(self, now: float | None = None) -> bool:
        """Advance the smooth zoom pan; returns True while still moving."""
        anim = self._cam_anim
        if anim is None:
            return False
        fx, fy, tx, ty, t0, dur = anim
        now = time.monotonic() if now is None else now
        k = 1.0 if dur <= 0.0 else max(0.0, min(1.0, (now - t0) / dur))
        e = _ease_out(k)
        self._view_x = fx + (tx - fx) * e
        self._view_y = fy + (ty - fy) * e
        if k >= 1.0:
            self._view_x = float(tx)
            self._view_y = float(ty)
            self._cam_anim = None
            return False
        return True

    def _update_camera(self) -> bool:
        now = time.monotonic()
        self._advance_camera(now)
        if not self._zoomed:
            changed = bool(self._cam_x or self._cam_y or self._view_x
                           or self._view_y or self._cam_anim is not None)
            self._cam_x = self._cam_y = 0
            self._view_x = self._view_y = 0.0
            self._cam_anim = None
            return changed
        tx, ty = self._camera_target()
        old = (self._cam_x, self._cam_y)
        if (tx, ty) == old:
            return False
        self._cam_x, self._cam_y = tx, ty
        if self._animation_on("board_camera"):
            fx, fy = self._view_x, self._view_y
            dist = max(abs(tx - fx), abs(ty - fy))
            dur = min(self.ZOOM_PAN_MAX,
                      self.ZOOM_PAN_PER_CELL * max(1.0, dist))
            self._cam_anim = (fx, fy, float(tx), float(ty), now, dur)
            self._sync_timer()
        else:
            # Camera pan animation is disabled: snap to the target cell.
            self._view_x, self._view_y = float(tx), float(ty)
            self._cam_anim = None
        return True

    def _in_view(self, gx: int, gy: int) -> bool:
        if not self._zoomed: return True
        vx, vy = self._camera_view()
        win = self._zoom_cells or self.ZOOM_CELLS
        return (gx + 1 > vx and gx < vx + win
                and gy + 1 > vy and gy < vy + win)

    def _cell_size(self, side: float) -> float:
        return side / self._zoom_cells if self._zoomed else side / W

    def drag_mode(self) -> bool:
        return self._drag_mode

    def fog_hidden(self) -> bool:
        return self._fog_overlay_hidden

    def set_fog_hidden(self, hidden: bool) -> None:
        """Hide only the fog-of-war overlay; fog state stays intact."""
        hidden = bool(hidden)
        if hidden != self._fog_overlay_hidden:
            self._fog_overlay_hidden = hidden
            self.update()

    def issue_cells(self) -> tuple[tuple[int, int], ...]:
        return tuple(sorted(self._issue_cells))

    def set_issue_cells(self, cells) -> None:
        """Highlight cells with invalid gravity support while drag-editing."""
        new = {(int(x), int(y)) for x, y in cells}
        if new != self._issue_cells:
            self._issue_cells = new
            self.update()

    def set_drag_mode(self, enabled: bool) -> None:
        """Toggle in-game dragging of map objects."""
        self._drag_mode = bool(enabled)
        self._drag_source = None
        self._drag_hover = None
        self._drag_char = None
        self.setCursor(Qt.CursorShape.OpenHandCursor if self._drag_mode
                       else Qt.CursorShape.ArrowCursor)
        self.setMouseTracking(self._drag_mode)
        self.update()

    def cell_at_widget_pos(self, pos: QPointF) -> tuple[int, int] | None:
        """Map a widget point to a 0-based map cell (respects zoom/camera)."""
        rect = self.board_rect()
        if not rect.contains(pos):
            return None
        cs = self._cell_size(rect.width())
        if cs <= 0.0:
            return None
        cam_x, cam_y = self._camera_view()
        gx = int((pos.x() - rect.x()) / cs + cam_x)
        gy = int((pos.y() - rect.y()) / cs + cam_y)
        if 0 <= gx < W and 0 <= gy < H:
            return gx, gy
        return None

    def set_state(self, state: GameState | None, reset: bool = False) -> None:
        self.state = state
        if state is not None:
            self._last_cur = state.cur
        if reset:
            self._drag_source = None
            self._drag_hover = None
            self._drag_char = None
            self._effects.clear()
            self._popups.clear()
            self._animating_cells.clear()
            self._fog_history.clear()
            self._manual_camera = False
            self._manual_cam_target = None
            self._death_cam_hold = None
            self._win_exit_active = False
            self._win_exit_player = None
            self._player_leads = [[1, 1], [1, 1]]
            self._shield_cache = self._shield_cache_key = None
        self._invalidate()
        self._reveal_fog_around_players()
        self._update_camera()
        self._sync_timer()
        self.update()

    def _sync_fog_history_to_undo(self) -> None:
        if self.state is None:
            return
        stack = getattr(self.state, "_undo_stack", None)
        if stack is None:
            return
        while len(self._fog_history) > len(stack):
            if not self.pop_fog_undo():
                break

    def refresh(self) -> None:
        if self.state is not None:
            self._last_cur = self.state.cur
        self._sync_fog_history_to_undo()
        self._invalidate()
        self._reveal_fog_around_players()
        self._update_camera()
        self.update()

    def clear_effects(self) -> None:
        self._effects.clear()
        self._popups.clear()
        self._animating_cells.clear()
        self._death_cam_hold = None
        self._win_exit_active = False
        self._win_exit_player = None
        self._shield_cache = self._shield_cache_key = None
        self._invalidate()
        self._reveal_fog_around_players()
        self._update_camera()
        self._sync_timer()
        self.update()

    def reset_fog(self) -> None:
        self._fog.reset()
        self._fog_history.clear()
        self._fog_main_pixmap = self._fog_main_key = None
        self._fog_stars_pixmap = self._fog_stars_key = None
        self._anim_cache = self._anim_cache_key = None
        self._shield_cache = self._shield_cache_key = None
        self.update()

    # ------------------------------------------------------------------
    # Fog of war undo support (sunlight and explored veil)
    # ------------------------------------------------------------------
    def fog_bytes(self) -> bytes:
        return self._fog.revealed_bytes()

    def push_fog_undo(self, revealed: bytes | None = None) -> None:
        if revealed is None:
            revealed = self._fog.revealed_bytes()
        self._fog_history.append(bytes(revealed))

    def pop_fog_undo(self) -> bool:
        if not self._fog_history:
            return False
        self._fog.restore(self._fog_history.pop())
        self._fog_main_pixmap = self._fog_main_key = None
        self._fog_stars_pixmap = self._fog_stars_key = None
        self.update()
        return True

    def fog_snapshot(self) -> tuple[bytes, list[bytes]]:
        return self._fog.revealed_bytes(), list(self._fog_history)

    def restore_fog_snapshot(self, snap: tuple[bytes, list[bytes]]) -> None:
        revealed, history = snap
        self._fog.restore(revealed)
        self._fog_history = list(history)
        self._fog_main_pixmap = self._fog_main_key = None
        self._fog_stars_pixmap = self._fog_stars_key = None
        self.update()

    def _invalidate(self) -> None:
        self._anim_cache = self._anim_cache_key = None
        self._shield_cache = self._shield_cache_key = None
        self._scan_dynamic()

    def _reveal_fog_around_players(self) -> None:
        st = self.state
        if st is None: return
        changed = bool(getattr(st, "sun_found", False) and self._fog.reveal_all())
        for p in range(2):
            if st.alive[p]:
                pos = st.player_pos(p)
                if pos is not None and self._fog.reveal_around(
                        pos[0], pos[1], config.FOG_REVEAL_RADIUS):
                    changed = True
        if changed:
            self._fog_main_pixmap = self._fog_main_key = None
            self._fog_stars_pixmap = self._fog_stars_key = None

    def _scan_dynamic(self) -> None:
        self._fields, self._teleports, self._exits = [], [], []
        self._animated_gates = []
        st = self.state
        if st is None: return
        for idx, icon in enumerate(st.grid):
            if icon == H_FIELD: self._fields.append((idx % W, idx // W, "g"))
            elif icon == V_FIELD: self._fields.append((idx % W, idx // W, "w"))
            elif icon == FENCE: self._fields.append((idx % W, idx // W, "f"))
            elif icon == GLASS: self._fields.append((idx % W, idx // W, "l"))
            elif icon == CRYSTAL: self._fields.append((idx % W, idx // W, "K"))
            elif icon == OBSIDIAN: self._fields.append((idx % W, idx // W, "O"))
            elif icon == PLATE_GATE:
                x, y = idx % W, idx // W
                self._animated_gates.append((x, y, st.gate_open_at(x, y)))
            elif icon in (TELEPORT, CUSTOM_TELEPORT):
                x, y = idx % W, idx // W
                if icon == CUSTOM_TELEPORT:
                    tid, _only = st.settings.teleport_at(x, y)
                    partner = st.teleport_partner.get((x, y))
                    animated = not bool(
                        partner is not None
                        and st.teleport_entry_only.get(partner, False)
                    )
                    self._teleports.append((x, y, "P", int(tid), animated))
                else:
                    self._teleports.append((x, y, "T", 0, True))
            elif icon == EXIT: self._exits.append((idx % W, idx // W))

    def showEvent(self, event):
        self._last_wall = time.monotonic()
        self._sync_timer()
        super().showEvent(event)

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(0.1, now - self._last_wall)
        self._last_wall = now
        self._time += dt
        self._advance_camera(now)
        if self._effects:
            before = len(self._effects)
            slides_before = sum(1 for e in self._effects if e["kind"] == "slide")
            self._effects = [e for e in self._effects if self._time - e["t0"] <= e["dur"]]
            if len(self._effects) != before:
                self._rebuild_animating_cells()
                self._invalidate()
                slides_after = sum(1 for e in self._effects if e["kind"] == "slide")
                if slides_after < slides_before:
                    # Some slide cells are no longer animated and must be
                    # painted back into the base right away (not only when the
                    # very last slide finishes, otherwise objects whose short
                    # slides ended while a long slide continues stay hidden).
                    self._base = None
                    self._base_key = None
                for _ in range(slides_before - slides_after):
                    self.slide_ended.emit()
        if (self._death_cam_hold is not None
                and self._time >= self._death_cam_hold[2]):
            self._death_cam_hold = None
            self._update_camera()
        if self._popups:
            alive = [p for p in self._popups
                     if self._time - p["t0"] <= p["dur"]]
            if len(alive) != len(self._popups):
                self._popups = alive
        self.update()
        if (not self._effects and not self._ambient_clock_needed()
                and self._cam_anim is None and not self._popups):
            self._timer.stop()

    def _rebuild_animating_cells(self) -> None:
        self._animating_cells.clear()
        for e in self._effects:
            if e["kind"] == "slide":
                self._animating_cells.add((e["fx"], e["fy"]))
                self._animating_cells.add((e["tx"], e["ty"]))

    def notify_events(self, events: list[tuple], moves_used: int | None = None) -> list[dict]:
        self._invalidate()
        t0 = self._time
        # Each undoable action mirrors one entry in the engine's undo stack
        # with the fog of war as it was before the action (for undo).
        if any(ev and ev[0] in ("move", "teleport", "swap", "death", "won")
               for ev in events):
            self._fog_history.append(self._fog.revealed_bytes())
        explode_on = self._effect_animation_on("explosion")
        burst_on = self._effect_animation_on("burst")
        slide_on = self._effect_animation_on("slide")
        st_now = self.state
        prev_cur = self._last_cur
        if st_now is not None:
            # Remember the last movement direction of each shield so the zoom
            # camera leads 3 cells towards the edge the active shield moves to.
            for ev in events:
                if not ev:
                    continue
                if ev[0] == "move" and ev[1] in (PLAYER0, PLAYER1):
                    idx = ev[1] - PLAYER0
                    dx, dy = ev[4] - ev[2], ev[5] - ev[3]
                    if dx:
                        self._player_leads[idx][0] = 1 if dx > 0 else -1
                    if dy:
                        self._player_leads[idx][1] = 1 if dy > 0 else -1
                elif ev[0] == "teleport" and ev[1] in (PLAYER0, PLAYER1):
                    idx = ev[1] - PLAYER0
                    dx, dy = ev[4] - ev[2], ev[5] - ev[3]
                    if dx:
                        self._player_leads[idx][0] = 1 if dx > 0 else -1
                    if dy:
                        self._player_leads[idx][1] = 1 if dy > 0 else -1
            # The active shield has just died and the other one took over:
            # keep the zoom on the destruction while its animation is shown,
            # and pan to the survivor only afterwards.
            if (self._zoomed and burst_on and st_now.cur != prev_cur
                    and not st_now.alive[prev_cur] and st_now.alive[st_now.cur]):
                self._death_cam_hold = (self._cam_x, self._cam_y,
                                        t0 + self.DEATH_CAM_HOLD)
            for ev in events:
                if ev and ev[0] == "won":
                    self._win_exit_active = True
                    self._win_exit_player = PLAYER0 + int(ev[1])
                    self._shield_cache = self._shield_cache_key = None
        # An idol that travels several cells before hitting a wall delays the
        # wall reaction until the moment of impact (when its slide ends).
        ram_delay = 0.0
        if slide_on:
            ram_dist = 0
            for ev in events:
                if ev and ev[0] == "move" and ev[1] == RAM:
                    ram_dist += abs(ev[4] - ev[2]) + abs(ev[5] - ev[3])
            if ram_dist > 0:
                ram_delay = max(self.SLIDE_MIN_DUR, ram_dist * self.SLIDE_PER_CELL)
        if ram_delay > 0.0:
            for ev in events:
                if not ev:
                    continue
                if ev[0] == "wall_cracked":
                    self._effects.append({"kind": "hold", "t0": t0, "dur": ram_delay,
                                          "x": ev[1], "y": ev[2], "ch": "#"})
                elif ev[0] == "wall_broken":
                    self._effects.append({"kind": "hold", "t0": t0, "dur": ram_delay,
                                          "x": ev[1], "y": ev[2], "ch": "!"})
        for ev in events:
            if not ev: continue
            kind = ev[0]
            if kind == "explode":
                if not explode_on: continue
            elif not burst_on:
                continue
            self._seed += 1
            seed = self._seed * 7919
            if kind == "explode":
                _, bomb, bx, by, cells, _detdir = ev
                cell_xy = [(c[0], c[1]) for c in cells]
                if not cell_xy and 0 < bx < W and 0 < by < H: cell_xy = [(bx, by)]
                self._effects.append({"kind": "explosion", "t0": t0, "dur": config.BOARD_EFFECT_DUR, "cells": cell_xy,
                                      "bx": bx, "by": by, "has_mask": any(c[2] == MASK for c in cells),
                                      "embers": _particles(seed, 16, 2.0, 6.2, 1.4, 3.4, ["#fff1b8", "#ffd166", "#ff9a4d", "#ff6b3d"])})
            elif kind == "collect":
                _, what, x, y = ev
                if what == "mask":
                    st = self.state
                    final_mask = bool(
                        st is not None
                        and st.masks_collected >= st.mask_goal
                        and st.masks_collected - 1 < st.mask_goal
                    )
                    if final_mask:
                        color, label, pal = (
                            theme.GREEN, "DONE",
                            ["#ffffff", "#b6ffd9", theme.GREEN, "#3ee6ff"],
                        )
                    else:
                        color, label, pal = ("#ffd166", "+1",
                                             ["#fff4c2", "#ffd166", "#ffb347"])
                elif what == "sun":
                    color, label, pal = ("#ffe08a", "LIGHT",
                                         ["#ffffff", "#fff3b0", "#ffe08a", "#ffd166"])
                elif what == "surprise":
                    color, label, pal = ("#f4f7ff", "X",
                                         ["#ffffff", "#dfe6ff", "#8f9bc4", "#3ee6ff"])
                else:
                    color, label, pal = ("#a892ff", "MAP",
                                         ["#ffffff", "#d1c5ff", "#8f7bff", "#3ee6ff"])
                self._effects.append({"kind": "burst", "t0": t0, "dur": 0.75, "x": x, "y": y, "color": color, "label": label, "particles": _particles(seed, 14, 0.7, 2.5, 1.3, 3.2, pal)})
            elif kind == "teleport":
                _, _icon, ox, oy, px, py = ev
                self._effects.extend([
                    {"kind": "beam", "t0": t0, "dur": 0.5, "x": ox, "y": oy, "color": "#3ee6ff"},
                    {"kind": "beam", "t0": t0 + 0.05, "dur": 0.55, "x": px, "y": py, "color": "#b18cff"},
                    {"kind": "burst", "t0": t0 + 0.05, "dur": 0.7, "x": px, "y": py, "color": "#b18cff", "label": None, "particles": _particles(seed, 16, 0.8, 2.8, 1.2, 3.0, ["#ffffff", "#d1c5ff", "#8f7bff", "#3ee6ff"])}
                ])
            elif kind == "teleport_fail":
                _, _icon, x, y, _d = ev
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.3, "x": x, "y": y, "color": "#ff5c7a", "max_cells": 0.75, "width": 0.11})
            elif kind == "death":
                _, _p, x, y = ev
                self._effects.extend([
                    {"kind": "burst", "t0": t0, "dur": 0.65, "x": x, "y": y, "color": "#ff5c7a", "label": None, "particles": _particles(seed, 16, 1.0, 3.4, 1.5, 3.6, ["#ffd6de", "#ff5c7a", "#ff8f6b"])},
                    {"kind": "ring", "t0": t0, "dur": 0.45, "x": x, "y": y, "color": "#ff5c7a", "max_cells": 1.9, "width": 0.14}
                ])
            elif kind == "mask_destroyed":
                _, x, y = ev
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.3, "x": x, "y": y, "color": "#ff9a4d", "max_cells": 0.7, "width": 0.09})
                self._effects.append({
                    "kind": "burst", "t0": t0, "dur": 1.0, "x": x, "y": y,
                    "color": theme.RED, "label": "-1",
                    "label_scale": 1.65, "label_outline": True,
                    "particles": _particles(
                        seed, 14, 0.7, 2.5, 1.3, 3.2,
                        ["#ffd6de", theme.RED, "#ff8f6b"],
                    ),
                })
            elif kind == "field_destroyed":
                _, x, y, icon = ev
                color = "#3ee6ff" if icon == H_FIELD else "#7cff1a"
                self._effects.append({"kind": "burst", "t0": t0, "dur": 0.3, "x": x, "y": y, "color": color, "label": None, "scale": 0.4, "particles": _particles(seed, 4, 0.4, 1.6, 0.7, 1.0, ["#ffffff", color])})
            elif kind == "fence_destroyed":
                _, x, y = ev
                self._effects.append({"kind": "burst", "t0": t0, "dur": 0.4, "x": x, "y": y, "color": "#d9a36a", "label": None, "scale": 0.55, "particles": _particles(seed, 8, 0.5, 2.1, 0.8, 1.5, ["#ffe0b0", "#d9a36a", "#a26b3a"])})
            elif kind == "glass_destroyed":
                _, x, y = ev
                self._effects.append({"kind": "burst", "t0": t0, "dur": 0.45, "x": x, "y": y, "color": "#9fe8ff", "label": None, "scale": 0.6, "particles": _particles(seed, 10, 0.6, 2.4, 0.6, 1.3, ["#ffffff", "#d6f7ff", "#8fe8ff", "#4da6e0"])})
            elif kind == "crystal_destroyed":
                _, x, y = ev
                self._effects.append({"kind": "burst", "t0": t0, "dur": 0.5, "x": x, "y": y, "color": "#9ff3ff", "label": None, "scale": 0.7, "particles": _particles(seed, 14, 0.7, 2.8, 0.6, 1.5, ["#ffffff", "#d9fbff", "#8fe8ff", "#b388ff"])})
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.35, "x": x, "y": y, "color": "#9ff3ff", "max_cells": 0.9, "width": 0.10})
            elif kind == "obsidian_destroyed":
                _, x, y = ev
                self._effects.append({"kind": "burst", "t0": t0, "dur": 0.5, "x": x, "y": y, "color": "#8b5cf6", "label": None, "scale": 0.7, "particles": _particles(seed, 14, 0.7, 2.8, 0.6, 1.5, ["#f3eeff", "#c9b4ff", "#8b5cf6", "#3b1878"])})
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.35, "x": x, "y": y, "color": "#8b5cf6", "max_cells": 0.9, "width": 0.10})
            elif kind == "spikes_destroy":
                _, _icon, fx, fy, tx, ty = ev
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.35, "x": tx, "y": ty, "color": "#ff5c7a", "max_cells": 0.9, "width": 0.11})
                self._effects.append({"kind": "burst", "t0": t0, "dur": 0.4, "x": tx, "y": ty, "color": "#ff7a5c", "label": None, "scale": 0.5, "particles": _particles(seed, 8, 0.5, 2.0, 0.8, 1.5, ["#ffe0c2", "#ff7a5c", "#ff5c7a"])})
            elif kind == "wall_cracked":
                _, x, y = ev
                self._effects.append({"kind": "ring", "t0": t0 + ram_delay, "dur": 0.35, "x": x, "y": y, "color": "#ffc078", "max_cells": 0.9, "width": 0.10})
            elif kind == "wall_broken":
                _, x, y = ev
                self._effects.append({"kind": "burst", "t0": t0 + ram_delay, "dur": 0.5, "x": x, "y": y, "color": "#9fb3df", "label": None, "scale": 0.75, "particles": _particles(seed, 12, 0.7, 2.6, 0.9, 1.7, ["#e2e8f3", "#9fb3df", "#5d6980"])})
            elif kind == "lever":
                _, x, y, on = ev
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.4, "x": x, "y": y, "color": "#7dffb0" if on else "#ffb86b", "max_cells": 1.1, "width": 0.10})
            elif kind == "toggle":
                _, _vis, x, y = ev
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.45, "x": x, "y": y, "color": "#d1c5ff", "max_cells": 1.35, "width": 0.10})
            elif kind == "swap":
                if self.state is not None:
                    pos = self.state.player_pos(self.state.cur)
                    if pos is not None:
                        self._effects.append({"kind": "ring", "t0": t0, "dur": 0.35, "x": pos[0], "y": pos[1], "color": "#3ee6ff", "max_cells": 1.15, "width": 0.10})
            elif kind == "won":
                _, _p, _fx, _fy, tx, ty, _d = ev
                entry_dur = self.EXIT_ENTRY_DUR
                self._effects.append({
                    "kind": "exit_entry", "t0": t0, "dur": entry_dur,
                    "player": int(_p), "fx": _fx, "fy": _fy, "tx": tx, "ty": ty,
                })
                # Portal flare starts once the shield has entered the door.
                portal_t0 = t0 + entry_dur
                self._effects.extend([
                    {"kind": "beam", "t0": portal_t0, "dur": 0.9, "x": tx, "y": ty, "color": "#5dffa0"},
                    {"kind": "burst", "t0": portal_t0, "dur": 1.0, "x": tx, "y": ty, "color": "#5dffa0", "label": None, "particles": _particles(seed, 26, 1.0, 4.2, 1.4, 3.6, ["#ffffff", "#b6ffd9", "#5dffa0", "#ffd166"])},
                    {"kind": "ring", "t0": portal_t0, "dur": 0.75, "x": tx, "y": ty, "color": "#5dffa0", "max_cells": 2.6, "width": 0.14}
                ])

        slides = []
        for ev in events:
            if not ev or ev[0] != "move":
                continue
            _, icon, fx, fy, tx, ty = ev
            if icon not in (FISH, CHICKEN, H_BOMB, V_BOMB, DOLL,
                            PETARDA, FIREWORK, SWIFT, BALLOON, UP_BOMB,
                            RIGHT_BOMB, RAM):
                continue
            # One physical object can move many cells in an action, and its
            # moves may be interleaved with moves of other objects (for
            # example a falling fish triggers chickens).  Continue the path
            # whose end matches this move's start instead of starting a new
            # flash for every event, otherwise different objects of the same
            # kind get fragments of paths and final cells stay hidden.
            for s in reversed(slides):
                if s["icon"] == icon and s["tx"] == fx and s["ty"] == fy:
                    s["tx"], s["ty"] = tx, ty
                    path = s["path"]
                    target = (tx, ty)
                    if path[-1] != target:
                        if (len(path) >= 2
                                and (path[-2][0] == path[-1][0] == tx
                                     or path[-2][1] == path[-1][1] == ty)):
                            path[-1] = target
                        else:
                            path.append(target)
                    break
            else:
                slides.append({"icon": icon, "fx": fx, "fy": fy,
                               "tx": tx, "ty": ty,
                               "path": [(fx, fy), (tx, ty)]})

        for s in slides:
            dist = abs(s["tx"] - s["fx"]) + abs(s["ty"] - s["fy"])
            s["dist"] = dist
            dur = max(self.SLIDE_MIN_DUR, dist * self.SLIDE_PER_CELL)
            if slide_on:
                self._effects.append({"kind": "slide", "t0": t0, "dur": dur, **s})

        if slides and slide_on:
            self._rebuild_animating_cells()
            # Сбрасываем кэши
            self._base = None
            self._base_key = None
            self._shield_cache = None
            self._shield_cache_key = None

            # === СИНХРОНИЗАЦИЯ ДВИЖЕНИЯ ЩИТА С ТОЛКАЕМЫМ ОБЪЕКТОМ ===
            # The shield itself always moves one cell, so its slide duration
            # must not stretch to the long fall/run of a pushed object.
            if self.state is not None:
                active_icon = PLAYER0 if self.state.cur == 0 else PLAYER1
                shield_slide = None
                for ev in events:
                    if ev and ev[0] == "move":
                        _, icon, fx, fy, tx, ty = ev
                        if icon == active_icon:
                            shield_slide = (fx, fy, tx, ty)
                            break

                if shield_slide is not None:
                    shield_dur = max(self.SLIDE_MIN_DUR, self.SLIDE_PER_CELL)
                    self._effects.append({
                        "kind": "slide",
                        "t0": t0,
                        "dur": shield_dur,
                        "icon": active_icon,
                        "fx": shield_slide[0],
                        "fy": shield_slide[1],
                        "tx": shield_slide[2],
                        "ty": shield_slide[3],
                        "dist": 1,
                    })
                    self._animating_cells.add((shield_slide[0], shield_slide[1]))
                    self._animating_cells.add((shield_slide[2], shield_slide[3]))

            # НЕ вызываем _render_base здесь — он вызовется в следующем paintEvent
            # через dirty rect (быстро, ~1-5 мс вместо 30-50 мс)

        if len(self._effects) > 40: self._effects = self._effects[-40:]

        if st_now is not None:
            self._last_cur = st_now.cur
        self._reveal_fog_around_players()
        self._update_camera()
        self._sync_timer()
        self.update()
        return slides

    def _effect_visible(self, eff: dict) -> bool:
        kind = eff["kind"]
        if kind == "explosion":
            if self._fog.is_revealed(eff.get("bx", -1), eff.get("by", -1)): return True
            return any(self._fog.is_revealed(c[0], c[1]) for c in eff.get("cells", ()))
        if kind == "slide":
            return self._fog.is_revealed(eff.get("fx", -1), eff.get("fy", -1)) or self._fog.is_revealed(eff.get("tx", -1), eff.get("ty", -1))
        if kind == "exit_entry":
            return (self._fog.is_revealed(eff.get("fx", -1), eff.get("fy", -1))
                    or self._fog.is_revealed(eff.get("tx", -1), eff.get("ty", -1)))
        return self._fog.is_revealed(eff.get("x", -1), eff.get("y", -1))

    def board_rect(self) -> QRectF:
        side = max(64.0, min(self.width(), self.height()) - 2.0 * self.PAD)
        return QRectF((self.width() - side) / 2.0, (self.height() - side) / 2.0, side, side)

    def _rounded_path(self, rect: QRectF, radius: float) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        return path

    # ------------------------------------------------------------------
    # Floating popups (Surprise activation / custom object messages)
    # ------------------------------------------------------------------
    def show_popup(self, text: str, subtitle: str = "", gx: float = 0.0,
                   gy: float = 0.0, kind: str = "info",
                   big_number: str | None = None) -> None:
        text = str(text or "").strip()
        subtitle = str(subtitle or "").strip()
        big_number = None if big_number is None else str(big_number).strip()
        if not text and not subtitle and not big_number:
            return
        self._popups.append({
            "text": text,
            "subtitle": subtitle,
            "big_number": big_number,
            "gx": float(gx),
            "gy": float(gy),
            "kind": kind,
            "t0": self._time,
            "dur": max(0.3, float(config.POPUP_DURATION_SEC)),
            "fade": max(0.0, float(config.POPUP_FADE_SEC)),
        })
        if len(self._popups) > 4:
            self._popups = self._popups[-4:]
        self._sync_timer()
        self.update()

    def clear_popups(self) -> None:
        if self._popups:
            self._popups.clear()
            self.update()

    def active_popups(self) -> list[dict]:
        return list(self._popups)

    def _popup_text_document(self, text: str, width: float,
                             font: QFont) -> QTextDocument:
        doc = QTextDocument()
        doc.setDocumentMargin(0.0)
        doc.setDefaultFont(font)
        doc.setTextWidth(width)
        body = level_messages.render_message_html(text, icon_px=20)
        doc.setHtml(f'<span style="color:{theme.TEXT};">{body}</span>')
        return doc

    def _popup_metrics(self, popup: dict, rect: QRectF) -> dict:
        font_t = theme.ui_font(12, QFont.Weight.Bold)
        font_s = theme.ui_font(10, QFont.Weight.DemiBold)
        fm_s = QFontMetricsF(font_s)
        max_text_w = min(250.0, max(110.0, rect.width() * 0.42))
        flags_wrap = (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
                      | Qt.TextFlag.TextWordWrap)

        def measure(text: str, fm: QFontMetricsF) -> tuple[float, float]:
            if not text:
                return 0.0, 0.0
            br = fm.boundingRect(QRectF(0.0, 0.0, max_text_w, 1000.0),
                                 int(flags_wrap), text)
            return float(br.width()), float(br.height()) + 2.0

        text = popup.get("text", "")
        if text:
            doc = self._popup_text_document(text, max_text_w, font_t)
            tw = min(max_text_w, max(1.0, float(doc.idealWidth())))
            th = float(doc.size().height()) + 2.0
        else:
            doc = None
            tw = th = 0.0
        subtitle = popup.get("subtitle", "")
        sw, sh = measure(subtitle, fm_s) if subtitle else (0.0, 0.0)
        big_number = popup.get("big_number")
        if big_number:
            big_px = max(12, int(config.POPUP_BIG_NUMBER_PX))
            font_b = theme.mono_font(big_px, QFont.Weight.Bold)
            fm_b = QFontMetricsF(font_b)
            bw = float(fm_b.horizontalAdvance(big_number))
            bh = float(fm_b.height()) + 2.0
        else:
            font_b = None
            bw, bh = 0.0, 0.0
        pad_x, pad_y, gap = 12.0, 8.0, 3.0
        w = max(70.0, max(tw, sw, bw) + 2.0 * pad_x)
        h = pad_y * 2.0 + th
        if big_number:
            h += gap + bh
        if subtitle:
            h += gap + sh
        return {
            "font_t": font_t, "font_s": font_s, "font_b": font_b,
            "doc": doc, "max_text_w": max_text_w,
            "th": th, "sh": sh, "bh": bh,
            "w": w, "h": h, "flags": flags_wrap,
            "pad_x": pad_x, "pad_y": pad_y, "gap": gap,
        }

    def _layout_popups(self, rect: QRectF, cam_x: float, cam_y: float,
                       cs: float) -> list[tuple[dict, dict, QRectF, float, float]]:
        """Place active popup bubbles without overlapping each other."""
        items: list[tuple[dict, dict, QRectF, float, float]] = []
        placed: list[QRectF] = []
        margin = 8.0
        bubble_gap = 6.0
        for popup in self._popups:
            age = self._time - popup["t0"]
            if age < 0.0 or age > popup["dur"]:
                continue
            m = self._popup_metrics(popup, rect)
            w, h = m["w"], m["h"]
            ax = rect.x() + (popup.get("gx", 0.0) + 0.5 - cam_x) * cs
            ay = rect.y() + (popup.get("gy", 0.0) + 0.5 - cam_y) * cs
            bx = ax - w / 2.0
            by = ay - h - cs * 0.55 - 5.0
            min_bx = rect.left() + margin
            max_bx = max(min_bx, rect.right() - margin - w)
            min_by = rect.top() + margin
            max_by = max(min_by, rect.bottom() - margin - h)
            x = max(min_bx, min(bx, max_bx))
            y = max(min_by, min(by, max_by))

            def overlaps(cx: float, cy: float) -> bool:
                return any(
                    cx < b.right() + bubble_gap
                    and cx + w > b.left() - bubble_gap
                    and cy < b.bottom() + bubble_gap
                    and cy + h > b.top() - bubble_gap
                    for b in placed
                )

            if overlaps(x, y):
                candidates: list[tuple[float, float]] = []
                for b in placed:
                    candidates.extend([
                        (b.left(), b.top() - bubble_gap - h),
                        (b.left(), b.bottom() + bubble_gap),
                        (b.right() + bubble_gap, y),
                        (b.left() - bubble_gap - w, y),
                        (x, b.top() - bubble_gap - h),
                        (x, b.bottom() + bubble_gap),
                    ])
                chosen = None
                for cx, cy in candidates:
                    if (min_bx <= cx <= max_bx and min_by <= cy <= max_by
                            and not overlaps(cx, cy)):
                        chosen = (cx, cy)
                        break
                if chosen is None:
                    # Very tight board: keep the first in-board candidate
                    # even if it touches another bubble.
                    for cx, cy in candidates:
                        if min_bx <= cx <= max_bx and min_by <= cy <= max_by:
                            chosen = (cx, cy)
                            break
                if chosen is not None:
                    x, y = chosen
            box = QRectF(x, y, w, h)
            placed.append(box)
            items.append((popup, m, box, ax, ay))
        return items

    def popup_layout(self, popup: dict, rect: QRectF | None = None,
                     cam_x: float | None = None, cam_y: float | None = None,
                     cs: float | None = None) -> QRectF:
        """Base bubble rectangle for ``popup`` (clamped to the board edge)."""
        if rect is None:
            rect = self.board_rect()
        if cam_x is None or cam_y is None:
            cam_x, cam_y = self._camera_view()
        if cs is None:
            cs = self._cell_size(rect.width())
        m = self._popup_metrics(popup, rect)
        w, h = m["w"], m["h"]
        ax = rect.x() + (popup.get("gx", 0.0) + 0.5 - cam_x) * cs
        ay = rect.y() + (popup.get("gy", 0.0) + 0.5 - cam_y) * cs
        bx = ax - w / 2.0
        by = ay - h - cs * 0.55 - 5.0
        margin = 8.0
        min_bx = rect.left() + margin
        max_bx = max(min_bx, rect.right() - margin - w)
        min_by = rect.top() + margin
        max_by = max(min_by, rect.bottom() - margin - h)
        x = max(min_bx, min(bx, max_bx))
        y = max(min_by, min(by, max_by))
        return QRectF(x, y, w, h)

    def popup_layouts(self) -> list[tuple[dict, QRectF]]:
        """Final non-overlapping rectangles for all active popups."""
        rect = self.board_rect()
        cam_x, cam_y = self._camera_view()
        cs = self._cell_size(rect.width())
        return [(popup, box) for popup, _m, box, _ax, _ay
                in self._layout_popups(rect, cam_x, cam_y, cs)]

    def _popup_number_color(self, popup: dict, accent: str) -> str:
        """Negative move changes are highlighted in red."""
        number = str(popup.get("big_number") or "").strip()
        if number.startswith(("-", "\u2212")):
            return theme.RED
        return accent

    def _paint_popups(self, p: QPainter, rect: QRectF, cam_x: float,
                      cam_y: float, cs: float) -> None:
        if not self._popups:
            return
        for popup, m, box, ax, ay in self._layout_popups(rect, cam_x, cam_y, cs):
            age = self._time - popup["t0"]
            dur = popup["dur"]
            fade = popup["fade"]
            alpha = 1.0 if fade <= 0.0 or age <= dur - fade else max(
                0.0, (dur - age) / fade
            )
            if alpha <= 0.0:
                continue
            text = popup["text"]
            subtitle = popup["subtitle"]
            accent = "#ffd166" if popup["kind"] == "surprise" else theme.CYAN
            x, y, w, h = box.x(), box.y(), box.width(), box.height()
            th, sh = m["th"], m["sh"]
            pad_x, pad_y, gap = m["pad_x"], m["pad_y"], m["gap"]
            flags_wrap = m["flags"]

            # Small pointer towards the object (or the screen edge side when
            # the object is outside the zoomed viewport).
            pointer = QPainterPath()
            cx, cy = x + w / 2.0, y + h / 2.0
            if ay > y + h + 2.0 and abs(ax - cx) < w / 2.0 + 12.0:
                tx = max(x + 10.0, min(ax, x + w - 10.0))
                pointer.moveTo(tx - 5.0, y + h - 0.5)
                pointer.lineTo(tx, y + h + 6.0)
                pointer.lineTo(tx + 5.0, y + h - 0.5)
            elif ay < y - 2.0 and abs(ax - cx) < w / 2.0 + 12.0:
                tx = max(x + 10.0, min(ax, x + w - 10.0))
                pointer.moveTo(tx - 5.0, y + 0.5)
                pointer.lineTo(tx, y - 6.0)
                pointer.lineTo(tx + 5.0, y + 0.5)
            elif ax > x + w + 2.0:
                ty = max(y + 8.0, min(ay, y + h - 8.0))
                pointer.moveTo(x + w - 0.5, ty - 5.0)
                pointer.lineTo(x + w + 6.0, ty)
                pointer.lineTo(x + w - 0.5, ty + 5.0)
            elif ax < x - 2.0:
                ty = max(y + 8.0, min(ay, y + h - 8.0))
                pointer.moveTo(x + 0.5, ty - 5.0)
                pointer.lineTo(x - 6.0, ty)
                pointer.lineTo(x + 0.5, ty + 5.0)
            pointer.closeSubpath()

            if not pointer.isEmpty():
                p.setPen(NO_PEN)
                p.setBrush(_c(accent, 0.92 * alpha))
                p.drawPath(pointer)
            shadow = QPainterPath()
            shadow.addRoundedRect(box.adjusted(-1.5, 1.5, 1.5, 3.5), 11.0, 11.0)
            p.setPen(NO_PEN)
            p.setBrush(_c("#02050c", 0.45 * alpha))
            p.drawPath(shadow)
            path = QPainterPath()
            path.addRoundedRect(box, 10.0, 10.0)
            p.setBrush(_c("#0a1326", 0.95 * alpha))
            p.setPen(QPen(_c(accent, 0.85 * alpha), 1.4))
            p.drawPath(path)
            ty = y + pad_y
            doc = m.get("doc")
            if text and doc is not None:
                p.save()
                p.setOpacity(p.opacity() * alpha)
                p.translate(x + pad_x, ty)
                doc.drawContents(
                    p, QRectF(0.0, 0.0, float(m["max_text_w"]),
                              float(doc.size().height()) + 1.0)
                )
                p.restore()
            # Subtitle (e.g. "Теперь нужно собрать:") goes above the big
            # number, not below it.
            if subtitle:
                ty += th + gap
                p.setFont(m["font_s"])
                p.setPen(_c(accent, alpha))
                p.drawText(QRectF(x + pad_x, ty, w - 2.0 * pad_x, sh),
                           flags_wrap, subtitle)
                ty += sh - 2.0
            if popup.get("big_number"):
                if subtitle:
                    ty += gap
                else:
                    ty += th + gap
                p.setFont(m["font_b"])
                p.setPen(_c(self._popup_number_color(popup, accent), alpha))
                p.drawText(QRectF(x + pad_x, ty, w - 2.0 * pad_x, m["bh"]),
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                           str(popup["big_number"]))

    def _render_base(self, side: float, dpr: float) -> QPixmap:
        """Рендерит базу — кэшируется до изменения карты."""
        st = self.state
        grid_bytes = bytes(st.grid) if st is not None else b""
        wall_vis = st.wall_vis if st is not None else True
        exit_open = bool(st is not None and st.masks_collected >= st.mask_goal)
        cam = self._camera_view() if self._zoomed else (0.0, 0.0)
        surface = (round(side, 2), round(dpr, 3), self._zoomed)
        expected_px = max(1, int(round(side * dpr)))
        gate_sig = (st._device_signature() if st is not None else (False, False))

        key = (round(side, 2), round(dpr, 3), grid_bytes, wall_vis, exit_open,
               gate_sig, self._zoom_cells, cam, self._zoomed)
        if (self._base is not None and self._base_key == key
                and self._base.width() == expected_px
                and self._base.height() == expected_px):
            if self.ENABLE_PERFORMANCE_LOGGING:
                self._base_hits += 1
            return self._base

        if self.ENABLE_PERFORMANCE_LOGGING:
            self._base_misses += 1

        # Dirty Rect: только если размер, DPR и режим зума не менялись и
        # изменились лишь клетки карты. При resize/зуме — полная перерисовка.
        if (self._base is not None and
            self._base_surface == surface and
            self._base.width() == expected_px and
            self._base.height() == expected_px and
            self._prev_grid_bytes is not None and
            self._prev_wall_vis == wall_vis and
            self._prev_exit_open == exit_open and
            self._prev_cam == cam and
            self._prev_gate_sig == gate_sig and
            len(self._prev_grid_bytes) == len(grid_bytes)):

            self._update_dirty_cells(self._prev_grid_bytes, grid_bytes, side, dpr, wall_vis, exit_open)
            self._base_key = key
            self._prev_grid_bytes = grid_bytes
            self._prev_wall_vis = wall_vis
            self._prev_exit_open = exit_open
            self._prev_cam = cam
            self._prev_gate_sig = gate_sig
            return self._base

        # Полная перерисовка
        px = QPixmap(expected_px, expected_px)
        px.setDevicePixelRatio(dpr)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = side * 0.024
        p.setClipPath(self._rounded_path(QRectF(0, 0, side, side), radius))

        bg = QLinearGradient(0, 0, side, side)
        bg.setColorAt(0.0, QColor("#091120"))
        bg.setColorAt(0.5, QColor("#070d1a"))
        bg.setColorAt(1.0, QColor("#050913"))
        p.fillRect(QRectF(0, 0, side, side), QBrush(bg))

        cs = self._cell_size(side)
        if self._zoomed:
            vx, vy = cam
            # A fractional camera shows a 9th (or 9x9) partially visible cell.
            x0 = max(0, int(math.floor(vx)))
            y0 = max(0, int(math.floor(vy)))
            x1 = min(W, int(math.ceil(vx + self._zoom_cells)))
            y1 = min(H, int(math.ceil(vy + self._zoom_cells)))
        else:
            vx = vy = 0.0
            x0 = y0 = 0
            x1, y1 = W, H

        for gy in range(y0, y1):
            for gx in range(x0, x1):
                tx, ty = (gx - vx) * cs, (gy - vy) * cs
                tiles.draw_floor_cell(p, tx, ty, cs, gx, gy)

        if st is not None:
            anim_lookup = self._animating_cells
            for gy in range(y0, y1):
                base = gy * W
                for gx in range(x0, x1):
                    if (gx, gy) in anim_lookup:
                        continue
                    ch = ICON_TO_CHAR[st.grid[base + gx]]
                    if ch in (".", "g", "w", "f", "l", "K", "O", "G", "T", "P", "N", "A", "B", "?"):
                        continue
                    tx, ty = (gx - vx) * cs, (gy - vy) * cs
                    tiles.draw_tile(
                        p, tx, ty, cs, ch, t=0.0, wall_vis=wall_vis,
                        exit_open=exit_open,
                        open_=(st.gate_open_at(gx, gy) if ch in ("n", "N") else False),
                        lever_on=(st.lever_state_at(gx, gy) if ch == "L" else False),
                    )
        p.end()
        self._base = px
        self._base_key = key
        self._base_surface = surface
        self._prev_grid_bytes = grid_bytes
        self._prev_wall_vis = wall_vis
        self._prev_exit_open = exit_open
        self._prev_cam = cam
        self._prev_gate_sig = gate_sig
        return px

    def _update_dirty_cells(self, old_grid: bytes, new_grid: bytes, side: float, dpr: float, wall_vis: bool, exit_open: bool):
        """Перерисовывает только изменённые клетки в существующем _base (Dirty Rect)."""
        if self._base is None:
            return

        cs = self._cell_size(side)
        if self._zoomed:
            vx, vy = self._camera_view()
            x0 = max(0, int(math.floor(vx)))
            y0 = max(0, int(math.floor(vy)))
            x1 = min(W, int(math.ceil(vx + self._zoom_cells)))
            y1 = min(H, int(math.ceil(vy + self._zoom_cells)))
        else:
            vx = vy = 0.0
            x0 = y0 = 0
            x1, y1 = W, H

        dirty_cells = []
        for gy in range(y0, y1):
            base_idx = gy * W
            for gx in range(x0, x1):
                idx = base_idx + gx
                if old_grid[idx] != new_grid[idx]:
                    dirty_cells.append((gx, gy))

        if not dirty_cells:
            return

        p = QPainter(self._base)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Рисуем все dirty cells без setClipRect — клетки сетки не перекрываются
        for gx, gy in dirty_cells:
            tx = (gx - vx) * cs
            ty = (gy - vy) * cs

            tiles.draw_floor_cell(p, tx, ty, cs, gx, gy)

            ch = ICON_TO_CHAR[new_grid[gy * W + gx]]
            st = self.state
            if ch not in (".", "g", "w", "f", "l", "K", "O", "G", "T", "P", "N", "A", "B", "?"):
                tiles.draw_tile(
                    p, tx, ty, cs, ch, t=0.0, wall_vis=wall_vis,
                    exit_open=exit_open,
                    open_=(st.gate_open_at(gx, gy)
                           if st is not None and ch in ("n", "N") else False),
                    lever_on=(bool(st is not None
                                  and st.lever_state_at(gx, gy)
                                  and ch == "L")),
                )

        p.end()

    def _render_anim_cache(self, side: float, dpr: float, cs: float, cam_x: float, cam_y: float, t: float, exit_open: bool) -> QPixmap:
        """Рендерит анимированные объекты в pixmap — кэшируется по времени."""
        t_bucket = int(t / self.ANIM_CACHE_INTERVAL)
        key = (round(side, 2), round(dpr, 3), t_bucket, cam_x, cam_y,
               self._zoom_cells, self._zoomed, exit_open,
               tuple(self._fields), tuple(self._teleports),
               tuple(self._animated_gates), tuple(self._exits))
        if self._anim_cache is not None and self._anim_cache_key == key:
            if self.ENABLE_PERFORMANCE_LOGGING:
                self._anim_hits += 1
            return self._anim_cache

        if self.ENABLE_PERFORMANCE_LOGGING:
            self._anim_misses += 1

        px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
        px.setDevicePixelRatio(dpr)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        for gx, gy, ch in self._fields:
            if self._zoomed and not self._in_view(gx, gy): continue
            x, y = (gx - cam_x) * cs, (gy - cam_y) * cs
            tiles.draw_tile(p, x, y, cs, ch, t=t)
        for gx, gy, ch, tid, animated in self._teleports:
            if self._zoomed and not self._in_view(gx, gy): continue
            x, y = (gx - cam_x) * cs, (gy - cam_y) * cs
            tiles.draw_tile(p, x, y, cs, ch, t=t, teleport_id=tid,
                            teleport_animated=animated)
        for gx, gy, gate_open in self._animated_gates:
            if self._zoomed and not self._in_view(gx, gy): continue
            x, y = (gx - cam_x) * cs, (gy - cam_y) * cs
            tiles.draw_tile(p, x, y, cs, "N", t=t, open_=gate_open)
        for gx, gy in self._exits:
            if self._zoomed and not self._in_view(gx, gy): continue
            x, y = (gx - cam_x) * cs, (gy - cam_y) * cs
            tiles.draw_tile(p, x, y, cs, "G", t=t, exit_open=exit_open)

        p.end()
        self._anim_cache = px
        self._anim_cache_key = key
        return px

    def _render_fog(self, side: float, dpr: float) -> tuple[QPixmap | None, QPixmap | None]:
        revealed = self._fog.revealed_bytes()
        # Dense fog overlay: looks like normal fog clouds, but stays over the
        # cell even where the ordinary fog-of-war has already been revealed.
        dense = getattr(self.state, "dense_fog", None)
        if dense:
            mask = bytearray(revealed)
            for gx, gy in dense:
                if 0 <= gx < W and 0 <= gy < H:
                    mask[gy * W + gx] = 0
            revealed = bytes(mask)
        if all(revealed): return None, None

        if self._zoomed:
            cam_x, cam_y = self._camera_view()
            w = float(self._zoom_cells or self.ZOOM_CELLS)
            main_key = (round(side, 2), round(dpr, 3), revealed, self._zoom_cells,
                        "zoom-view", cam_x, cam_y)
            if self._fog_main_pixmap is None or self._fog_main_key != main_key:
                self._fog_main_pixmap = render_fog_view(
                    side, dpr, revealed, cam_x, cam_y, w,
                )
                self._fog_main_key = main_key
            stars_key = (round(side, 2), round(dpr, 3), revealed, 0,
                         self._zoom_cells, "zoom-view", cam_x, cam_y)
            if self._fog_stars_pixmap is None or self._fog_stars_key != stars_key:
                self._fog_stars_pixmap = render_fog_stars_view(
                    side, dpr, revealed, cam_x, cam_y, w, t=self._time,
                )
                self._fog_stars_key = stars_key
        else:
            main_key = (round(side, 2), round(dpr, 3), revealed)
            if self._fog_main_pixmap is None or self._fog_main_key != main_key:
                self._fog_main_pixmap = render_fog_main(side, dpr, revealed)
                self._fog_main_key = main_key
            stars_key = (round(side, 2), round(dpr, 3), revealed, 0)
            if self._fog_stars_pixmap is None or self._fog_stars_key != stars_key:
                self._fog_stars_pixmap = render_fog_stars(side, dpr, revealed, t=self._time)
                self._fog_stars_key = stars_key
        return self._fog_main_pixmap, self._fog_stars_pixmap

    def _render_shield_cache(self, side: float, dpr: float, cs: float, cam_x: float, cam_y: float, t: float) -> QPixmap:
        st = self.state
        if st is None: return QPixmap()
        positions = [st.player_pos(0), st.player_pos(1)]
        active_pos = positions[st.cur] if st.cur in (0, 1) else None

        # Проверяем, есть ли slide-эффект для щита
        has_shield_slide = any(
            eff["kind"] == "slide" and eff["icon"] in (PLAYER0, PLAYER1)
            for eff in self._effects
        )
        pin_active = self._camera_pin_active()
        cam_target = (self._cam_x, self._cam_y) if self._zoomed else (0, 0)

        win_icon = self._win_exit_player if self._win_exit_active else None
        key = (round(side, 2), round(dpr, 3), cs, cam_x, cam_y,
               self._zoom_cells, self._zoomed,
               positions[0], positions[1], st.cur, tuple(st.alive),
               has_shield_slide, pin_active, cam_target, win_icon)
        if self._shield_cache is not None and self._shield_cache_key == key:
            if self.ENABLE_PERFORMANCE_LOGGING:
                self._shield_hits += 1
            return self._shield_cache

        if self.ENABLE_PERFORMANCE_LOGGING:
            self._shield_misses += 1

        px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
        px.setDevicePixelRatio(dpr)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        for idx in (0, 1):
            pos = positions[idx]
            if pos is None: continue
            if win_icon is not None and PLAYER0 + idx == win_icon:
                continue
            if idx == st.cur and (has_shield_slide or pin_active):
                # Active shield is drawn below: pinned in place during a zoom
                # pan, or through its slide effect when no pan is active.
                continue
            if self._zoomed and not self._in_view(*pos): continue
            x, y = (pos[0] - cam_x) * cs, (pos[1] - cam_y) * cs
            p.save()
            p.translate(x + cs / 2.0, y + cs / 2.0)
            p.scale(cs / 24.0, cs / 24.0)
            p.translate(-12.0, -12.0)
            tiles.draw_shield(p, idx, active=False, t=t)
            p.restore()

        if (active_pos is not None and (pin_active or not has_shield_slide)
                and not (win_icon is not None and PLAYER0 + st.cur == win_icon)):
            apos = self._shield_visual_pos(st.cur, active_pos)
            if not self._zoomed or self._in_view(*apos):
                x, y = (apos[0] - cam_x) * cs, (apos[1] - cam_y) * cs
                p.save()
                p.translate(x + cs / 2.0, y + cs / 2.0)
                p.scale(cs / 24.0, cs / 24.0)
                p.translate(-12.0, -12.0)
                tiles.draw_shield(p, st.cur, active=True, t=t)
                p.restore()

        p.end()
        self._shield_cache = px
        self._shield_cache_key = key
        return px

    def _paint_drag_overlay(self, p: QPainter, board_path: QPainterPath,
                            bx: float, by: float, cs: float,
                            cam_x: float, cam_y: float) -> None:
        if not self._drag_mode or self._drag_source is None:
            return
        p.save()
        p.setClipPath(board_path)
        sx, sy = self._drag_source
        src = QRectF(bx + (sx - cam_x) * cs, by + (sy - cam_y) * cs, cs, cs)
        p.setPen(QPen(QColor(255, 196, 86, 235), 2.0, Qt.PenStyle.DashLine))
        p.setBrush(QColor(255, 196, 86, 32))
        p.drawRect(src)
        target = self._drag_hover
        if (target is not None and target != self._drag_source
                and 0 < target[0] < W - 1 and 0 < target[1] < H - 1):
            tx, ty = target
            dst = QRectF(bx + (tx - cam_x) * cs,
                         by + (ty - cam_y) * cs, cs, cs)
            p.setPen(QPen(QColor(125, 243, 255, 240), 2.0))
            p.setBrush(QColor(62, 230, 255, 30))
            p.drawRect(dst)
            if self._drag_char and self._drag_char != ".":
                p.save()
                p.setOpacity(0.78)
                tiles.draw_tile(p, dst.x(), dst.y(), cs, self._drag_char,
                                t=self._tile_animation_time(), wall_vis=True,
                                exit_open=False)
                p.restore()
        p.restore()

    def _paint_issue_overlay(self, p: QPainter, board_path: QPainterPath,
                             bx: float, by: float, cs: float,
                             cam_x: float, cam_y: float) -> None:
        if not self._issue_cells:
            return
        p.save()
        p.setClipPath(board_path)
        for gx, gy in sorted(self._issue_cells):
            if not (0 <= gx < W and 0 <= gy < H):
                continue
            cell = QRectF(bx + (gx - cam_x) * cs, by + (gy - cam_y) * cs,
                          cs, cs)
            p.fillRect(cell, QColor(255, 92, 122, 60))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 92, 122, 235), 2.0))
            p.drawRect(cell.adjusted(1.5, 1.5, -1.5, -1.5))
        p.restore()

    def mousePressEvent(self, event):
        if (self._drag_mode and event.button() == Qt.MouseButton.LeftButton
                and self.state is not None):
            cell = self.cell_at_widget_pos(QPointF(event.position()))
            if (cell is not None and 0 < cell[0] < W - 1
                    and 0 < cell[1] < H - 1):
                idx = cell[1] * W + cell[0]
                icon = self.state.grid[idx]
                if icon != SPACE:
                    self._drag_source = cell
                    self._drag_hover = cell
                    self._drag_char = ICON_TO_CHAR.get(icon, ".")
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                    self.update()
                    event.accept()
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._drag_mode and self._drag_source is not None
                and event.buttons() & Qt.MouseButton.LeftButton):
            self._drag_hover = self.cell_at_widget_pos(QPointF(event.position()))
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if (self._drag_mode and self._drag_source is not None
                and event.button() == Qt.MouseButton.LeftButton):
            source = self._drag_source
            target = self.cell_at_widget_pos(QPointF(event.position()))
            self._drag_source = None
            self._drag_hover = None
            self._drag_char = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.update()
            if (target is not None and target != source
                    and 0 < target[0] < W - 1 and 0 < target[1] < H - 1):
                self.cells_swapped.emit(source[0], source[1],
                                        target[0], target[1])
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        if self.ENABLE_PERFORMANCE_LOGGING:
            frame_start = time.perf_counter()

        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        st = self.state
        if st is None:
            p.end()
            return
        self._advance_camera()
        rect = self.board_rect()
        side = rect.width()
        dpr = self.devicePixelRatioF()
        bx, by = rect.x(), rect.y()
        t = self._time
        t_tiles = self._tile_animation_time()
        t_shield = self._shield_animation_time()
        cs = self._cell_size(side)

        if self.ENABLE_PERFORMANCE_LOGGING: t0 = time.perf_counter()
        glow_key = (round(side, 2), round(dpr, 3))
        if self._glow_cache is None or self._glow_cache_key != glow_key:
            glow_w = side + 20.0
            glow_h = side + 20.0
            glow_px = QPixmap(int(round(glow_w * dpr)), int(round(glow_h * dpr)))
            glow_px.setDevicePixelRatio(dpr)
            glow_px.fill(Qt.GlobalColor.transparent)
            gp = QPainter(glow_px)
            gp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            glow = QRadialGradient(QPointF(glow_w / 2.0, glow_h / 2.0), side * 0.72)
            glow.setColorAt(0.0, QColor(62, 230, 255, 26))
            glow.setColorAt(0.62, QColor(77, 155, 255, 12))
            glow.setColorAt(1.0, QColor(7, 11, 22, 0))
            gp.setPen(NO_PEN)
            gp.setBrush(QBrush(glow))
            gp.drawRoundedRect(QRectF(0, 0, glow_w, glow_h), 26, 26)
            gp.end()
            self._glow_cache = glow_px
            self._glow_cache_key = glow_key
        p.drawPixmap(QPointF(bx - 10, by - 10), self._glow_cache)
        if self.ENABLE_PERFORMANCE_LOGGING: self._perf_totals["glow"] += time.perf_counter() - t0

        board_path = self._rounded_path(rect, side * 0.024)
        p.save()
        p.setClipPath(board_path)

        if self.ENABLE_PERFORMANCE_LOGGING: t0 = time.perf_counter()
        p.drawPixmap(QPointF(bx, by), self._render_base(side, dpr))
        if self.ENABLE_PERFORMANCE_LOGGING: self._perf_totals["base"] += time.perf_counter() - t0

        exit_open = st.masks_collected >= st.mask_goal
        cam_x, cam_y = self._camera_view()

        if self.ENABLE_PERFORMANCE_LOGGING: t0 = time.perf_counter()
        p.drawPixmap(QPointF(bx, by), self._render_anim_cache(side, dpr, cs, cam_x, cam_y, t_tiles, exit_open))
        if self.ENABLE_PERFORMANCE_LOGGING: self._perf_totals["anim"] += time.perf_counter() - t0

        if self.ENABLE_PERFORMANCE_LOGGING: t0 = time.perf_counter()
        for eff in self._effects:
            if eff["kind"] != "slide": continue
            age = t - eff["t0"]
            if age < 0.0 or (k := age / eff["dur"]) > 1.25 or not self._effect_visible(eff): continue
            self._paint_effect(p, eff, min(1.0, k), bx, by, cs, cam_x, cam_y)
        if self.ENABLE_PERFORMANCE_LOGGING: self._perf_totals["effects"] += time.perf_counter() - t0

        if self.ENABLE_PERFORMANCE_LOGGING: t0 = time.perf_counter()
        p.drawPixmap(QPointF(bx, by), self._render_shield_cache(side, dpr, cs, cam_x, cam_y, t_shield))
        if self.ENABLE_PERFORMANCE_LOGGING: self._perf_totals["shield"] += time.perf_counter() - t0

        if self.ENABLE_PERFORMANCE_LOGGING: t0 = time.perf_counter()
        active_effects = []
        for eff in self._effects:
            if eff["kind"] == "slide":
                continue
            age = t - eff["t0"]
            if age < 0.0 or (k := age / eff["dur"]) > 1.25 or not self._effect_visible(eff):
                continue
            active_effects.append((eff, min(1.0, k)))
        # Floating burst labels (numbers / DONE) stay on top of explosions so
        # they do not get visually lost among the other effects.
        for eff, k in active_effects:
            if eff["kind"] == "burst" and eff.get("label"):
                continue
            self._paint_effect(p, eff, k, bx, by, cs, cam_x, cam_y)
        for eff, k in active_effects:
            if eff["kind"] == "burst" and eff.get("label"):
                self._paint_effect(p, eff, k, bx, by, cs, cam_x, cam_y)
        if self.ENABLE_PERFORMANCE_LOGGING: self._perf_totals["effects"] += time.perf_counter() - t0

        # The veil of darkness is the topmost board layer: moving objects,
        # shields and effects are drawn underneath it and stay hidden while
        # they cross unexplored cells.
        if self.ENABLE_PERFORMANCE_LOGGING: t0 = time.perf_counter()
        if not self._fog_overlay_hidden:
            fog_main, fog_stars = self._render_fog(side, dpr)
            if fog_main is not None: p.drawPixmap(QPointF(bx, by), fog_main)
            if fog_stars is not None: p.drawPixmap(QPointF(bx, by), fog_stars)
        if self.ENABLE_PERFORMANCE_LOGGING: self._perf_totals["fog"] += time.perf_counter() - t0

        p.restore()

        if self.ENABLE_PERFORMANCE_LOGGING: t0 = time.perf_counter()
        border_key = (round(side, 2), round(dpr, 3))
        if self._border_cache is None or self._border_cache_key != border_key:
            border_w = side + 6.0
            border_h = side + 6.0
            border_px = QPixmap(int(round(border_w * dpr)), int(round(border_h * dpr)))
            border_px.setDevicePixelRatio(dpr)
            border_px.fill(Qt.GlobalColor.transparent)
            bp = QPainter(border_px)
            bp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            bp.setBrush(Qt.BrushStyle.NoBrush)
            bp.setPen(QPen(_c("#5c7cd0", 0.42), 1.4))
            bp.drawRoundedRect(QRectF(3.7, 3.7, side - 1.4, side - 1.4), side * 0.024, side * 0.024)
            bp.setPen(QPen(_c("#3ee6ff", 0.16), 3.0))
            bp.drawRoundedRect(QRectF(0.5, 0.5, side + 5, side + 5), side * 0.024 + 2, side * 0.024 + 2)
            bp.end()
            self._border_cache = border_px
            self._border_cache_key = border_key
        p.drawPixmap(QPointF(bx - 3, by - 3), self._border_cache)
        if self.ENABLE_PERFORMANCE_LOGGING: self._perf_totals["border"] += time.perf_counter() - t0

        self._paint_drag_overlay(p, board_path, bx, by, cs, cam_x, cam_y)
        self._paint_issue_overlay(p, board_path, bx, by, cs, cam_x, cam_y)
        self._paint_popups(p, rect, cam_x, cam_y, cs)
        p.end()

        if self.ENABLE_PERFORMANCE_LOGGING:
            self._perf_totals["frame"] += time.perf_counter() - frame_start
            self._perf_frame_count += 1
            if self._perf_frame_count >= 60:
                self._print_perf_stats()

    def _slide_position(self, eff: dict, k: float) -> tuple[float, float]:
        """Return the slide's animated cell position at progress ``k``.

        Multi-step paths are walked segment by segment, so a pushed object
        finishes moving onto the cell it falls from before starting the fall
        instead of cutting diagonally across the corner.
        """
        k = max(0.0, min(1.0, float(k)))
        path = eff.get("path")
        if not path or len(path) < 2:
            eo = _ease_out(k)
            return (
                eff["fx"] + (eff["tx"] - eff["fx"]) * eo,
                eff["fy"] + (eff["ty"] - eff["fy"]) * eo,
            )
        lengths = [
            abs(path[i + 1][0] - path[i][0]) + abs(path[i + 1][1] - path[i][1])
            for i in range(len(path) - 1)
        ]
        total = sum(lengths)
        if total <= 0:
            return float(path[-1][0]), float(path[-1][1])
        budget = k * total
        travelled = 0.0
        for i, length in enumerate(lengths):
            if length <= 0:
                continue
            if budget <= travelled + length:
                local = (budget - travelled) / length
                eo = _ease_out(local)
                x0, y0 = path[i]
                x1, y1 = path[i + 1]
                return (
                    x0 + (x1 - x0) * eo,
                    y0 + (y1 - y0) * eo,
                )
            travelled += length
        return float(path[-1][0]), float(path[-1][1])

    def _paint_effect(self, p: QPainter, eff: dict, k: float, bx: float, by: float, cs: float, cam_x: int = 0, cam_y: int = 0) -> None:
        def sx(gx: float) -> float: return bx + (gx - cam_x) * cs
        def sy(gy: float) -> float: return by + (gy - cam_y) * cs

        kind = eff["kind"]
        if kind == "exit_entry":
            # Winning shield animates into the open exit door before the
            # completion window appears.
            if k >= 1.0:
                return
            eo = _ease_out(k)
            x = eff["fx"] + (eff["tx"] - eff["fx"]) * eo
            y = eff["fy"] + (eff["ty"] - eff["fy"]) * eo
            p.save()
            p.translate(sx(x) + cs / 2.0, sy(y) + cs / 2.0)
            p.scale(cs / 24.0, cs / 24.0)
            p.translate(-12.0, -12.0)
            if k > 0.72:
                p.setOpacity(max(0.0, 1.0 - (k - 0.72) / 0.28 * 0.85))
            tiles.draw_shield(p, eff["player"], active=True,
                              t=self._shield_animation_time())
            p.restore()
            return
        if kind == "hold":
            # Old wall tile kept on screen while the idol is still rolling
            # toward it; removed exactly when the slide reaches the wall.
            if k >= 1.0:
                return
            tiles.draw_tile(p, sx(eff["x"]), sy(eff["y"]), cs, eff["ch"],
                            t=0.0, wall_vis=True, exit_open=False)
            return
        fade = max(0.0, 1.0 - k)
        if kind == "ring":
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(eff["color"], 0.85 * fade), max(1.4, cs * eff.get("width", 0.1)), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawEllipse(QPointF(sx(eff["x"] + 0.5), sy(eff["y"] + 0.5)), cs * (0.25 + eff["max_cells"] * _ease_out(k)), cs * (0.25 + eff["max_cells"] * _ease_out(k)))
            return

        if kind == "burst":
            scale = eff.get("scale", 1.0)
            cx, cy = sx(eff["x"] + 0.5), sy(eff["y"] + 0.5)
            radius = cs * (0.2 + 1.15 * _ease_out(k)) * scale
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(eff["color"], 0.75 * fade), max(1.2, cs * 0.085), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawEllipse(QPointF(cx, cy), radius, radius)
            gr = QRadialGradient(QPointF(cx, cy), cs * 1.3 * (0.4 + 0.6 * k) * scale)
            gr.setColorAt(0.0, _c(eff["color"], 0.30 * fade))
            gr.setColorAt(1.0, _c(eff["color"], 0.0))
            p.setPen(NO_PEN)
            p.setBrush(QBrush(gr))
            p.drawEllipse(QPointF(cx, cy), gr.radius(), gr.radius())
            eo = _ease_out(k)
            for ang, speed, size, col in eff.get("particles", ()):
                px, py = cx + math.cos(ang) * cs * speed * eo * scale, cy + math.sin(ang) * cs * speed * eo * scale + cs * 0.35 * k * k
                r = cs * 0.11 * size * (0.45 + 0.55 * fade)
                p.setPen(NO_PEN)
                p.setBrush(_c(col, 0.30 * fade))
                p.drawEllipse(QPointF(px, py), r * 2.1, r * 2.1)
                p.setBrush(_c(col, min(1.0, 0.95 * (0.35 + 0.65 * fade))))
                p.drawEllipse(QPointF(px, py), r, r)
            if (label := eff.get("label")):
                label_scale = max(0.5, float(eff.get("label_scale", 1.0)))
                p.setFont(theme.ui_font(
                    max(11, int(cs * 0.62 * label_scale)), QFont.Weight.Black
                ))
                ly = cy - cs * 0.5 - cs * 0.95 * _ease_out(k) * (0.55 if label == "MAP" else 1.0)
                half_w = cs * 2.0 * max(1.0, label_scale)
                text_rect = QRectF(cx - half_w, ly - cs * 0.55 * label_scale,
                                   cs * 4.0 * max(1.0, label_scale),
                                   cs * 1.2 * label_scale)
                if eff.get("label_outline"):
                    p.setPen(_c("#1a0308", 0.9 * fade))
                    for dx, dy in ((-1.8, 0.0), (1.8, 0.0), (0.0, -1.8), (0.0, 1.8),
                                   (1.5, 1.5), (-1.5, 1.5), (1.5, -1.5), (-1.5, -1.5)):
                        p.drawText(text_rect.translated(dx, dy), AMP.AlignCenter, label)
                p.setPen(_c("#03101d", 0.65 * fade))
                p.drawText(text_rect.translated(1.0, 1.2), AMP.AlignCenter, label)
                p.setPen(_c(eff["color"] if label != "+1" else "#ffe08a", fade))
                p.drawText(text_rect, AMP.AlignCenter, label)
            return

        if kind == "beam":
            cx, cy = sx(eff["x"] + 0.5), sy(eff["y"] + 0.5)
            width = cs * 0.34 * (0.45 + 0.55 * fade)
            top = sy(eff["y"])
            gr = QLinearGradient(0.0, top, 0.0, top + cs)
            col = eff["color"]
            gr.setColorAt(0.0, _c(col, 0.0))
            gr.setColorAt(0.25, _c(col, 0.75 * fade))
            gr.setColorAt(0.5, _c("#ffffff", 0.95 * fade))
            gr.setColorAt(0.75, _c(col, 0.75 * fade))
            gr.setColorAt(1.0, _c(col, 0.0))
            p.save()
            p.setClipRect(QRectF(bx, by, cs * W, cs * H))
            p.setPen(NO_PEN)
            p.setBrush(QBrush(gr))
            p.drawRoundedRect(QRectF(cx - width / 2.0, top - cs * 0.15, width, cs * 1.3), width / 2.0, width / 2.0)
            halo = QRadialGradient(QPointF(cx, cy), cs * 1.6)
            halo.setColorAt(0.0, _c(col, 0.45 * fade))
            halo.setColorAt(1.0, _c(col, 0.0))
            p.setBrush(QBrush(halo))
            p.drawEllipse(QPointF(cx, cy), cs * 1.6, cs * 1.6)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(col, 0.8 * fade), max(1.2, cs * 0.08)))
            p.drawEllipse(QPointF(cx, cy), cs * (0.2 + 1.5 * _ease_out(k)), cs * (0.2 + 1.5 * _ease_out(k)))
            p.restore()
            return

        if kind == "explosion":
            cells = eff["cells"]
            has_mask = eff.get("has_mask", False)
            bcx, bcy = sx(eff["bx"] + 0.5), sy(eff["by"] + 0.5)
            shock = cs * (0.5 + 3.0 * _ease_out(k))
            if has_mask:
                t_red = max(0.0, min(1.0, (k - 0.15) / 0.85))
                col_shock, col_center = _blend("#ffd166", "#ff2244", t_red), _blend("#fffbe8", "#ffe0e0", t_red)
                col_28, col_62, col_inner = _blend("#ffd166", "#ff3355", t_red), _blend("#ff7a3d", "#cc0033", t_red), _blend("#fff1c2", "#ff8899", t_red)
            else:
                col_shock, col_center, col_28, col_62, col_inner = QColor("#ffd166"), QColor("#fffbe8"), QColor("#ffd166"), QColor("#ff7a3d"), QColor("#fff1c2")

            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(col_shock, 0.55 * fade * fade), max(1.2, cs * 0.10)))
            p.drawEllipse(QPointF(bcx, bcy), shock, shock)
            for gx, gy in cells:
                cx, cy = sx(gx + 0.5), sy(gy + 0.5)
                eo = _ease_out(k)
                rad = cs * (0.45 + 1.15 * eo)
                a = fade ** 0.8
                gr = QRadialGradient(QPointF(cx, cy), rad)
                gr.setColorAt(0.0, _c(col_center, 0.95 * a))
                gr.setColorAt(0.28, _c(col_28, 0.88 * a))
                gr.setColorAt(0.62, _c(col_62, 0.55 * a))
                gr.setColorAt(1.0, _c("#ff4d2e", 0.0))
                p.setPen(NO_PEN)
                p.setBrush(QBrush(gr))
                p.drawEllipse(QPointF(cx, cy), rad, rad)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_c(col_inner, 0.65 * a), max(1.0, cs * 0.075)))
                p.drawEllipse(QPointF(cx, cy), cs * (0.25 + 0.95 * eo), cs * (0.25 + 0.95 * eo))
            eo = _ease_out(k)
            for ang, speed, size, col in eff.get("embers", ()):
                px, py = bcx + math.cos(ang) * cs * speed * eo, bcy + math.sin(ang) * cs * speed * eo + cs * 0.6 * k * k
                r = cs * 0.085 * size * (0.4 + 0.6 * fade)
                p.setPen(NO_PEN)
                p.setBrush(_c(col, 0.35 * fade))
                p.drawEllipse(QPointF(px, py), r * 2.0, r * 2.0)
                p.setBrush(_c(col, 0.95 * fade))
                p.drawEllipse(QPointF(px, py), r, r)
            return

        if kind == "slide":
            x, y = self._slide_position(eff, k)
            cx, cy = sx(x), sy(y)
            icon = eff["icon"]
            if icon in (PLAYER0, PLAYER1):
                # Рисуем щит
                idx = 0 if icon == PLAYER0 else 1
                if (self._camera_pin_active() and self.state is not None
                        and idx == self.state.cur):
                    # The shield layer already draws the active shield pinned
                    # to its screen cell during a zoom pan.
                    return
                p.save()
                p.translate(cx + cs / 2.0, cy + cs / 2.0)
                p.scale(cs / 24.0, cs / 24.0)
                p.translate(-12.0, -12.0)
                tiles.draw_shield(p, idx, active=True, t=self._shield_animation_time())
                p.restore()
            else:
                tiles.draw_tile(p, cx, cy, cs, ICON_TO_CHAR.get(icon, "."), t=self._tile_animation_time(), wall_vis=True, exit_open=False)
            return