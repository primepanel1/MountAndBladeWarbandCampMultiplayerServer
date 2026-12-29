"""Sürükle-bırak UV düzenleyici — overlay host mixin."""

from __future__ import annotations

from typing import Callable

from PyQt5.QtCore import QEvent, QObject, QPoint, Qt
from PyQt5.QtGui import QColor, QCursor, QPainter, QPen
from PyQt5.QtWidgets import QWidget

from mount_launcher.services.layout_store import load_layout_uv, merge_screen, screen_rects


UvRect = tuple[float, float, float, float]


class DraggableLayoutHost:
    """QWidget overlay'lere karistir: register + edit mode + JSON.

    Kullanım:
        self._init_drag_layout("party", DEFAULTS)
        self._register_layout("skills_btn", self._skills_btn)
        ...
        self._apply_layout_uv(w, h)
    """

    _layout_screen: str
    _layout_defaults: dict[str, UvRect]
    _layout_uv: dict[str, UvRect]
    _layout_widgets: dict[str, QWidget]
    _edit_mode: bool
    _drag_key: str | None
    _drag_offset: QPoint
    _drag_resize: bool
    _drag_origin_geo: tuple[int, int, int, int]
    _drag_origin_mouse: QPoint
    _on_layout_saved: Callable[[str], None] | None

    def _init_drag_layout(
        self,
        screen: str,
        defaults: dict[str, UvRect],
        on_saved: Callable[[str], None] | None = None,
    ) -> None:
        self._layout_screen = screen
        self._layout_defaults = dict(defaults)
        self._layout_widgets = {}
        self._edit_mode = False
        self._drag_key = None
        self._drag_offset = QPoint()
        self._drag_resize = False
        self._drag_origin_geo = (0, 0, 0, 0)
        self._drag_origin_mouse = QPoint()
        self._on_layout_saved = on_saved
        self._reload_layout_uv()

    def _reload_layout_uv(self) -> None:
        saved = screen_rects(load_layout_uv(), self._layout_screen)
        merged = dict(self._layout_defaults)
        merged.update(saved)
        self._layout_uv = merged

    def _register_layout(self, key: str, widget: QWidget) -> None:
        self._layout_widgets[key] = widget
        widget.installEventFilter(self)  # type: ignore[arg-type]
        for child in widget.findChildren(QWidget):
            child.installEventFilter(self)  # type: ignore[arg-type]

    def set_edit_mode(self, on: bool) -> None:
        self._edit_mode = bool(on)
        self._drag_key = None
        for widget in self._layout_widgets.values():
            widget.setCursor(Qt.SizeAllCursor if on else Qt.ArrowCursor)
        if isinstance(self, QWidget):
            self.update()

    def is_edit_mode(self) -> bool:
        return bool(getattr(self, "_edit_mode", False))

    def _uv_for(self, key: str) -> UvRect:
        return self._layout_uv.get(key) or self._layout_defaults[key]

    def _apply_layout_uv(self, widget_w: int, widget_h: int) -> None:
        if widget_w < 10 or widget_h < 10:
            return
        for key, widget in self._layout_widgets.items():
            x, y, bw, bh = self._uv_for(key)
            gx = int(widget_w * x)
            gy = int(widget_h * y)
            gw = max(8, int(widget_w * bw))
            gh = max(8, int(widget_h * bh))
            parent = widget.parentWidget()
            if parent is None or parent is self:
                widget.setGeometry(gx, gy, gw, gh)
            else:
                top = parent.mapFrom(self, QPoint(gx, gy))
                widget.setGeometry(top.x(), top.y(), gw, gh)

    def _capture_widget_uv(self, key: str) -> None:
        widget = self._layout_widgets.get(key)
        if widget is None or not isinstance(self, QWidget):
            return
        pw = max(1, self.width())
        ph = max(1, self.height())
        top = widget.mapTo(self, QPoint(0, 0))
        self._layout_uv[key] = (
            top.x() / pw,
            top.y() / ph,
            widget.width() / pw,
            widget.height() / ph,
        )

    def collect_layout_uv(self) -> dict[str, UvRect]:
        if isinstance(self, QWidget):
            for key in list(self._layout_widgets):
                self._capture_widget_uv(key)
        return dict(self._layout_uv)

    def save_layout_uv(self) -> str:
        rects = self.collect_layout_uv()
        path = merge_screen(self._layout_screen, rects)
        if self._on_layout_saved:
            self._on_layout_saved(str(path))
        return str(path)

    def _hit_layout_key(self, child: QObject | None) -> str | None:
        while child is not None:
            for key, widget in self._layout_widgets.items():
                if child is widget:
                    return key
            if isinstance(child, QWidget):
                child = child.parent()
            else:
                break
        return None

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if not getattr(self, "_edit_mode", False):
            return False
        if not isinstance(self, QWidget):
            return False

        et = event.type()
        if et == QEvent.MouseButtonPress:
            mouse = event  # type: ignore[assignment]
            if mouse.button() != Qt.LeftButton:  # type: ignore[attr-defined]
                return False
            key = self._hit_layout_key(obj)
            if not key:
                return False
            widget = self._layout_widgets[key]
            self._drag_key = key
            self._drag_resize = bool(mouse.modifiers() & Qt.ShiftModifier)  # type: ignore[attr-defined]
            local = mouse.pos()  # type: ignore[attr-defined]
            if hasattr(obj, "mapTo"):
                local = obj.mapTo(widget, mouse.pos())  # type: ignore[attr-defined]
            self._drag_offset = local
            self._drag_origin_geo = (
                widget.x(),
                widget.y(),
                widget.width(),
                widget.height(),
            )
            self._drag_origin_mouse = widget.mapTo(self, local)
            widget.raise_()
            return True

        if et == QEvent.MouseMove and self._drag_key:
            mouse = event  # type: ignore[assignment]
            if not (mouse.buttons() & Qt.LeftButton):  # type: ignore[attr-defined]
                return False
            key = self._drag_key
            widget = self._layout_widgets[key]
            parent = widget.parentWidget() or self
            if self._drag_resize:
                if hasattr(obj, "mapTo"):
                    cur = obj.mapTo(self, mouse.pos())  # type: ignore[attr-defined]
                else:
                    cur = self.mapFromGlobal(QCursor.pos())
                ox, oy, ow, oh = self._drag_origin_geo
                mx, my = self._drag_origin_mouse.x(), self._drag_origin_mouse.y()
                nw = max(16, ow + (cur.x() - mx))
                nh = max(12, oh + (cur.y() - my))
                # origin geo was in parent coords
                widget.setGeometry(ox, oy, nw, nh)
            else:
                if hasattr(obj, "mapTo"):
                    parent_pt = obj.mapTo(parent, mouse.pos())  # type: ignore[attr-defined]
                else:
                    parent_pt = parent.mapFromGlobal(QCursor.pos())
                nx = parent_pt.x() - self._drag_offset.x()
                ny = parent_pt.y() - self._drag_offset.y()
                widget.move(nx, ny)
            self.update()
            return True

        if et == QEvent.MouseButtonRelease and self._drag_key:
            key = self._drag_key
            self._drag_key = None
            self._capture_widget_uv(key)
            self.update()
            return True

        return False

    def paint_edit_overlays(self, painter: QPainter) -> None:
        if not getattr(self, "_edit_mode", False):
            return
        pen = QPen(QColor(255, 70, 70, 220))
        pen.setWidth(1)
        pen.setStyle(Qt.DashLine)
        painter.setPen(pen)
        painter.setBrush(QColor(255, 60, 60, 35))
        for key, widget in self._layout_widgets.items():
            if not widget.isVisible():
                continue
            top = widget.mapTo(self, QPoint(0, 0))
            g = widget.geometry()
            from PyQt5.QtCore import QRect

            rect = QRect(top.x(), top.y(), g.width(), g.height())
            painter.drawRect(rect.adjusted(0, 0, -1, -1))
            painter.fillRect(rect.x(), rect.y(), min(rect.width(), 120), 14, QColor(0, 0, 0, 160))
            painter.setPen(QColor(255, 220, 120))
            painter.drawText(rect.x() + 3, rect.y() + 11, key)
            painter.setPen(pen)
