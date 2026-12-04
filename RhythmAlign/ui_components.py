"""Shared Fluent presentation; media and catalog services stay independent."""
from pathlib import Path
import sys

from PyQt6.QtCore import Qt, pyqtSignal, QSize, QRectF
from PyQt6.QtGui import (
    QColor, QPainter, QPainterPath, QPixmap, QFont, QFontMetricsF, QPalette,
)
from PyQt6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QSizePolicy, QStyle, QStyleOptionViewItem,
    QStyledItemDelegate, QVBoxLayout, QWidget,
)
from qfluentwidgets import (
    CardWidget, BodyLabel, SubtitleLabel, TransparentPushButton, FluentIcon,
    InfoBar, InfoBarPosition, isDarkTheme, qconfig,
)


DIFFICULTIES = {'basic': 'BASIC', 'advanced': 'ADVANCED', 'expert': 'EXPERT',
                'master': 'MASTER', 'remaster': 'Re:MASTER'}
# dxrating 原站配色：apps/web/src/models/difficulties.tsx
DIFFICULTY_COLORS = {'basic': '#22bb5b', 'advanced': '#fb9c2d', 'expert': '#f64861',
                     'master': '#9e45e2', 'remaster': '#ba67f8'}
TYPES = {'std': '标准 STD', 'dx': 'DX', 'utage': '宴会场', 'utage2p': '宴会场双人'}
TYPE_ICON_WIDTH = 70
TYPE_ICON_HEIGHT = 26
UTAGE_ICON_WIDTH = 96
UTAGE_2P_EXTRA = 64
DIFFICULTY_HEIGHT = 22
BADGES_ROLE = Qt.ItemDataRole.UserRole + 11


def resource_file(path):
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / path


def colors():
    return {'page': '#202020' if isDarkTheme() else '#f0f4f9',
            'text': '#ffffff' if isDarkTheme() else '#111827',
            'muted': '#a0a0a0' if isDarkTheme() else '#5f6b7a',
            'line': '#454545' if isDarkTheme() else '#dce3eb'}


def muted(label):
    label.setStyleSheet(f'color: {colors()["muted"]}; background: transparent;')


class FluentDialog(QDialog):
    """Use Rhythm's page palette and Fluent controls for secondary windows."""
    def __init__(self, parent=None):
        super().__init__(parent)
        qconfig.themeChangedFinished.connect(self.apply_theme_styles)
        self.apply_theme_styles()

    def apply_theme_styles(self):
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(colors()['page']))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(colors()['text']))
        self.setPalette(palette)
        self.setAutoFillBackground(True)
        for label in self.findChildren(BodyLabel):
            if label.property('muted'):
                muted(label)


def secondary_label(text='', parent=None):
    label = BodyLabel(text, parent)
    label.setProperty('muted', True)
    label.setWordWrap(True)
    muted(label)
    return label


class CopyLabel(SubtitleLabel):
    """A heading that copies its own text on click and confirms with a top toast."""

    copied = pyqtSignal(str)

    def __init__(self, text='', parent=None, hint='点击曲名可复制标题',
                 toast='已复制标题至剪贴板', duration=2000):
        super().__init__(text)  # Fluent labels dispatch on one positional argument.
        if parent is not None:
            self.setParent(parent)
        self.copy_value = text
        self.toast_text = toast
        self.toast_duration = duration
        self._toast = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(hint)

    def copy_to_clipboard(self):
        if not self.copy_value:
            return False
        QApplication.clipboard().setText(self.copy_value)
        self.copied.emit(self.copy_value)
        self.show_toast()
        return True

    def show_toast(self):
        """Mirror the dxrating hint: centred bar at the top of the owning window."""
        window = self.window()
        if window is None or not window.isVisible():
            return None
        if self._toast is not None:
            try:
                self._toast.close()
            except RuntimeError:  # already destroyed by its own timer
                pass
        self._toast = InfoBar.success(
            self.toast_text, '', isClosable=True, duration=self.toast_duration,
            position=InfoBarPosition.TOP, parent=window,
        )
        return self._toast

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        if self.copy_to_clipboard():
            event.accept()


class CollapsibleCard(CardWidget):
    """A Fluent card whose body folds away without destroying any child widget."""
    expandedChanged = pyqtSignal(bool)

    def __init__(self, title, summary='', parent=None):
        super().__init__(parent)
        self._expanded = True
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.outer_layout = QVBoxLayout(self)
        self.outer_layout.setContentsMargins(16, 8, 16, 10)
        self.outer_layout.setSpacing(6)
        header = QHBoxLayout()
        header.setSpacing(8)
        self.toggle = TransparentPushButton(title, self)
        self.toggle.setAccessibleName(title + '，展开或收起')
        self.toggle.setMinimumHeight(34)
        font = self.toggle.font()
        font.setPointSize(11)
        font.setBold(True)
        self.toggle.setFont(font)
        header.addWidget(self.toggle)
        self.summary = secondary_label(summary, self)
        self.summary.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.summary, 1)
        self.outer_layout.addLayout(header)
        self.content = QWidget(self)
        self.content.setObjectName('CollapsibleContent')
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(0, 2, 0, 2)
        self.content_layout.setSpacing(12)
        self.outer_layout.addWidget(self.content)
        self.toggle.clicked.connect(lambda: self.set_expanded(not self._expanded))
        self.toggle.setIcon(FluentIcon.CHEVRON_DOWN_MED)
        self.toggle.setToolTip('收起')
        qconfig.themeChangedFinished.connect(self._restyle)

    def _restyle(self):
        muted(self.summary)

    def set_summary(self, text):
        self.summary.setText(text)
        self.summary.setVisible(bool(text))

    def is_expanded(self):
        return self._expanded

    def set_expanded(self, expanded):
        expanded = bool(expanded)
        changed = self._expanded != expanded
        self._expanded = expanded
        self.content.setVisible(expanded)
        self.toggle.setIcon(FluentIcon.CHEVRON_DOWN_MED if expanded else FluentIcon.CHEVRON_RIGHT)
        self.toggle.setToolTip('收起' if expanded else '展开')
        self.updateGeometry()
        if changed:
            self.expandedChanged.emit(expanded)


# ---------------------------------------------------------------- chart badges

_pixmaps = {}


def _asset_type(chart_type):
    return 'utage' if chart_type in ('utage', 'utage2p') else chart_type


def type_pixmap(chart_type):
    name = _asset_type(chart_type)
    if name not in _pixmaps:
        path = resource_file('assets/chart/' + name + '.png')
        _pixmaps[name] = QPixmap(str(path)) if Path(path).is_file() else QPixmap()
    return _pixmaps[name]


def type_width(chart_type):
    if chart_type == 'utage2p':
        return UTAGE_ICON_WIDTH + UTAGE_2P_EXTRA
    if chart_type == 'utage':
        return UTAGE_ICON_WIDTH
    return TYPE_ICON_WIDTH


def difficulty_label(difficulty, text=None):
    if text:
        return text
    return DIFFICULTIES.get(difficulty, str(difficulty))


def type_caption(chart_type, difficulty=''):
    """dxrating overlays the utage difficulty on the shared utage canvas."""
    if chart_type in ('utage', 'utage2p'):
        return str(difficulty).replace('【', '').replace('】', '')
    return ''


def _badge_font():
    font = QFont()
    font.setPixelSize(11)
    font.setBold(True)
    return font


_badge_metrics = None


def badge_width(label):
    global _badge_metrics
    if _badge_metrics is None:
        _badge_metrics = QFontMetricsF(_badge_font())
    return _badge_metrics.horizontalAdvance(label) + 14


def _fit(painter, rect, pixmap):
    scaled = pixmap.scaled(rect.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
    target = QRectF(0, 0, scaled.width(), scaled.height())
    target.moveCenter(rect.center())
    painter.drawPixmap(target.topLeft(), scaled)
    return target


def draw_type(painter, rect, chart_type, caption=''):
    pixmap = type_pixmap(chart_type)
    if pixmap.isNull():
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor('#42a5ff' if chart_type == 'std' else '#007f87'))
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        painter.setPen(QColor('white'))
        font = painter.font()
        font.setBold(True)
        font.setPixelSize(11)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, TYPES.get(chart_type, chart_type))
        return
    target = _fit(painter, rect, pixmap)
    if chart_type == 'utage2p':
        extra_path = resource_file('assets/chart/utage2p.png')
        extra = QPixmap(str(extra_path))
        if Path(extra_path).is_file() and not extra.isNull():
            scaled = extra.scaledToHeight(int(target.height()), Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(int(target.right() - scaled.width() * 0.28), int(target.top()), scaled)
    if caption:
        font = painter.font()
        font.setBold(True)
        font.setPixelSize(10)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255, 90))
        painter.drawText(target.translated(0, 1), Qt.AlignmentFlag.AlignCenter, caption)
        painter.setPen(QColor('white'))
        painter.drawText(target, Qt.AlignmentFlag.AlignCenter, caption)


def draw_difficulty(painter, rect, difficulty, text=None):
    label = difficulty_label(difficulty, text)
    radius = rect.height() / 2
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(11, 56, 113, 46))
    painter.drawRoundedRect(rect.translated(0, 1.5), radius, radius)
    painter.setBrush(QColor(DIFFICULTY_COLORS.get(difficulty, '#667085')))
    painter.drawRoundedRect(rect, radius, radius)
    painter.setPen(QColor('white'))
    painter.setFont(_badge_font())
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)


def chart_groups(charts):
    """Group a song's charts into dxrating rows: one type icon then its difficulties."""
    groups = []
    for chart in charts or ():
        caption = type_caption(chart.type, chart.difficulty)
        difficulty = () if caption else (chart.difficulty,)
        if groups and groups[-1][0] == chart.type:
            groups[-1][2].extend(difficulty)
        else:
            groups.append([chart.type, caption, list(difficulty)])
    return [(chart_type, caption, tuple(difficulties)) for chart_type, caption, difficulties in groups]


def rounded_pixmap(source, size, radius=10):
    """Clip a jacket image to a rounded square with a centre crop."""
    if not isinstance(source, QPixmap):
        source = QPixmap(str(source))
    if source.isNull():
        return QPixmap()
    scaled = source.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                           Qt.TransformationMode.SmoothTransformation)
    canvas = QPixmap(size, size)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(int((size - scaled.width()) / 2), int((size - scaled.height()) / 2), scaled)
    painter.end()
    return canvas


def chart_summary_text(groups):
    """Plain text fallback for tooltips, copying and screen readers."""
    parts = []
    for chart_type, caption, difficulties in groups or ():
        labels = [TYPES.get(chart_type, chart_type)]
        labels.extend(difficulty_label(difficulty) for difficulty in difficulties)
        if caption:
            labels.append(caption)
        parts.append(' '.join(labels))
    return ' · '.join(parts)


def chart_badges_width(groups):
    widest = 0
    for chart_type, _caption, difficulties in groups or ():
        width = type_width(chart_type)
        for difficulty in difficulties:
            width += badge_width(difficulty_label(difficulty)) + 4
        widest = max(widest, width)
    return widest + 4


def chart_lines(groups, max_width=0):
    """Flatten groups into rows, wrapping overflow badges under the same type."""
    lines = []
    for chart_type, caption, difficulties in groups or ():
        icon_width = type_width(chart_type)
        if not max_width:
            lines.append((chart_type, caption, list(difficulties), True, icon_width))
            continue
        current, width, first = [], icon_width + 6, True
        for difficulty in difficulties:
            pill = badge_width(difficulty_label(difficulty)) + 4
            if current and width + pill > max_width:
                lines.append((chart_type, caption, current, first, icon_width))
                current, width, first = [], icon_width + 6, False
            current.append(difficulty)
            width += pill
        lines.append((chart_type, caption, current, first, icon_width))
    return lines


LINE_HEIGHT = TYPE_ICON_HEIGHT + 4


def chart_badges_height(groups, max_width=0):
    lines = chart_lines(groups, max_width)
    return LINE_HEIGHT * max(1, len(lines)) + 6


def paint_chart_groups(painter, rect, groups, max_width=0):
    """Paint dxrating rows: a type icon followed by its difficulty pills."""
    lines = chart_lines(groups, max_width)
    if not lines:
        return
    offset = max(0.0, (rect.height() - LINE_HEIGHT * len(lines)) / 2)
    for index, (chart_type, caption, difficulties, with_icon, icon_width) in enumerate(lines):
        y = rect.y() + offset + LINE_HEIGHT * index + (LINE_HEIGHT - TYPE_ICON_HEIGHT) / 2
        if with_icon:
            draw_type(painter, QRectF(rect.x(), y, icon_width, TYPE_ICON_HEIGHT), chart_type, caption)
        x = rect.x() + icon_width + 6
        for difficulty in difficulties:
            label = difficulty_label(difficulty)
            pill = QRectF(x, y + (TYPE_ICON_HEIGHT - DIFFICULTY_HEIGHT) / 2,
                          badge_width(label), DIFFICULTY_HEIGHT)
            draw_difficulty(painter, pill, difficulty, label)
            x += pill.width() + 4


class ChartBadge(QWidget):
    """Standalone badge: a dxrating type icon or a difficulty pill."""
    def __init__(self, key, kind='difficulty', caption='', parent=None):
        super().__init__(parent)
        self.key = key
        self.kind = kind
        self.caption = caption
        if kind == 'type':
            self.setFixedSize(type_width(key), TYPE_ICON_HEIGHT)
            label = TYPES.get(key, key)
        else:
            label = difficulty_label(key)
            self.setFixedSize(int(round(badge_width(label))), DIFFICULTY_HEIGHT)
        self.setAccessibleName(label)
        self.setToolTip(label)

    def sizeHint(self):
        return QSize(self.width(), self.height())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(0, 0, self.width(), self.height())
        if self.kind == 'type':
            draw_type(painter, rect, self.key, self.caption)
        else:
            draw_difficulty(painter, rect, self.key)


class ChartBadgeDelegate(QStyledItemDelegate):
    """Paint chart type icons and difficulty pills inside table cells."""
    def __init__(self, mode='summary', parent=None):
        super().__init__(parent)
        self.mode = mode

    def _groups(self, index):
        return index.data(BADGES_ROLE) or ()

    def _item_style(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ''
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)

    def paint(self, painter, option, index):
        groups = self._groups(index)
        if not groups:
            super().paint(painter, option, index)
            return
        self._item_style(painter, option, index)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        area = QRectF(option.rect).adjusted(6, 0, -6, 0)
        if self.mode == 'type':
            chart_type, caption, _ = groups[0]
            draw_type(painter, QRectF(area.x(), area.center().y() - TYPE_ICON_HEIGHT / 2,
                                      type_width(chart_type), TYPE_ICON_HEIGHT), chart_type, caption)
        elif self.mode == 'difficulty':
            label = difficulty_label(groups[0][2][0])
            pill = QRectF(area.x(), area.center().y() - DIFFICULTY_HEIGHT / 2,
                          badge_width(label), DIFFICULTY_HEIGHT)
            draw_difficulty(painter, pill, groups[0][2][0], label)
        else:
            paint_chart_groups(painter, area, groups, int(area.width()))
        painter.restore()

    def sizeHint(self, option, index):
        groups = self._groups(index)
        if self.mode == 'type':
            width = type_width(groups[0][0]) if groups else 0
        elif self.mode == 'difficulty':
            width = badge_width(difficulty_label(groups[0][2][0])) if groups else 0
        else:
            width = chart_badges_width(groups)
        return QSize(int(width) + 12, chart_badges_height(groups))
