"""macOS 版本提示和 GitHub 发布说明。"""
import datetime
import html
import re

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from . import APP_NAME, APP_VERSION, icons, ui
from .theme import MONO, c

def fmt_size(n):
    if not n:
        return ''
    mb = n / 1024 / 1024
    return f'{mb:.0f} MB' if mb >= 10 else f'{mb:.1f} MB'


def fmt_date(iso):
    """GitHub 的发布时间（UTC，2026-11-10T08:00:00Z）→ 本地的「11 月 10 日」；不是今年的带上年份。"""
    try:
        t = datetime.datetime.fromisoformat((iso or '').replace('Z', '+00:00')).astimezone()
    except ValueError:
        return ''
    year = f'{t.year} 年 ' if t.year != datetime.datetime.now().year else ''
    return f'{year}{t.month} 月 {t.day} 日'


def _mix(fg, bg, k):
    """两种颜色按比例混合成一个不透明的颜色（富文本里的底色不好用半透明）。"""
    return QColor(round(fg.red() * k + bg.red() * (1 - k)), round(fg.green() * k + bg.green() * (1 - k)),
                  round(fg.blue() * k + bg.blue() * (1 - k))).name()


def rich(text):
    """发布说明里的一条 → 富文本：**粗体**、`行内代码`、[文字](链接) 只留文字。"""
    out = html.escape(text, quote=False)
    out = re.sub(r'\[([^\]]+)\]\((?:[^)]+)\)', r'\1', out)
    code_bg = _mix(c('text'), c('panel'), 0.08)
    out = re.sub(r'`([^`]+)`', lambda m: f'<span style="font-family: {MONO}, monospace; '
                                         f'background-color: {code_bg};">&nbsp;{m.group(1)}&nbsp;</span>', out)
    out = re.sub(r'\*\*([^*]+)\*\*', lambda m: f'<span style="font-weight: 600; color: {c("text").name()};">'
                                               f'{m.group(1)}</span>', out)
    return out


class UpdateHint(ui._HoverButton):
    """侧边栏底部的小条：「新版本 2.5.0 · 查看」。侧边栏收起时只剩一个图标。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.collapsed = False
        self.version = ''
        self.setFixedHeight(34)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFont(ui.px_font(13))

    def set_version(self, version):
        self.version = version
        self.setText(f'新版本 {version} · 查看')        # 文字是自己画的；这里设上是给读屏软件 / 界面自动化用的
        self.setToolTip(f'{APP_NAME} 有新版本 {version}（当前 {APP_VERSION}），点这里查看更新内容')
        self.update()

    def set_collapsed(self, on):
        self.collapsed = on
        self.update()

    def sizeHint(self):
        return QSize(40, 34)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0, 1, 0, -1)
        fill = QColor(c('tint_accent'))
        if self.isDown() or self._hov():
            fill.setAlpha(min(255, round(fill.alpha() * 1.5)))
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawRoundedRect(r, 9, 9)
        if self.collapsed:
            icons.paint(p, 'arrow_up', QRectF((self.width() - 16) / 2, (self.height() - 16) / 2, 16, 16), c('accent'), 2)
            return
        icons.paint(p, 'arrow_up', QRectF(11, (self.height() - 15) / 2, 15, 15), c('accent'), 2)
        p.setPen(c('accent'))
        p.setFont(self.font())
        text = ui.px_metrics(13).elidedText(f'新版本 {self.version} · 查看', Qt.ElideRight, self.width() - 36 - 8)
        p.drawText(QRectF(36, 0, self.width() - 44, self.height()), int(Qt.AlignVCenter | Qt.AlignLeft), text)


class _Notes(ui.SmoothScrollArea):
    """更新内容：不多时有多高就多高，多了最高 MAX_H，在里面滚动。"""
    MAX_H = 340

    def __init__(self, content, inner_width):
        super().__init__()
        self.inner = inner_width
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self.setWidget(content)
        self.verticalScrollBar().setSingleStep(24)
        self.setMinimumHeight(60)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def sizeHint(self):
        w = self.widget()
        lay = w.layout()
        inner = self.inner - ui.SCROLL_LANE         # 右边一直留着滚动条的位置，内容实际只有这么宽
        h = lay.totalHeightForWidth(inner) if lay.hasHeightForWidth() else w.sizeHint().height()
        return QSize(self.inner, min(self.MAX_H, h))


class UpdateDialog(ui.Dialog):
    """显示更新说明并提供该版本的发布页。"""
    WIDTH = 580

    def __init__(self, host, rel):
        super().__init__(host, f'{APP_NAME} {rel["version"]}', width=self.WIDTH)
        self.title.setWordWrap(False)
        self.head.insertWidget(0, ui.Spark(30))
        bits = [f'当前 {APP_VERSION}']
        if fmt_date(rel.get('published')):
            bits.append(f'发布于 {fmt_date(rel["published"])}')
        if rel.get('size'):
            bits.append(f'安装包 {fmt_size(rel["size"])}')
        sub = QLabel(' · '.join(bits))
        sub.setObjectName('dialogSub')
        self.body.setSpacing(0)
        self.body.addWidget(sub)
        self.body.addSpacing(14)
        self.body.addWidget(ui.HLine())
        self.body.addSpacing(4)
        self.notes = _Notes(self._notes_widget(rel.get('sections') or []), self.WIDTH - 52)
        self.body.addWidget(self.notes, 1)
        self.body.addSpacing(4)
        self.body.addWidget(ui.HLine())
        self.body.addSpacing(8)
        self.add_button('跳过此版本', 'skip', 'link', left=True)
        self.add_button('以后再说')
        self.add_button('前往发布页', 'release', 'primary')

    # 更新内容 ----------------------------------------------------------
    def _notes_widget(self, sections):
        w = QWidget()
        w.setObjectName('clear')
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 10, 8)
        v.setSpacing(0)
        text2 = c('text2').name()
        first = True
        for sec in sections:
            if sec.get('title'):
                if not first:
                    v.addSpacing(10)
                t = QLabel(sec['title'])
                t.setObjectName('updGroup')
                v.addWidget(t)
                v.addSpacing(2)
            for item in sec.get('items') or []:
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(0)
                dot = QLabel('•')
                dot.setObjectName('updItem')
                dot.setFixedWidth(16)
                dot.setAlignment(Qt.AlignTop | Qt.AlignLeft)
                row.addWidget(dot, 0, Qt.AlignTop)
                lab = QLabel(f'<span style="color: {text2};">{rich(item)}</span>')
                lab.setObjectName('updItem')
                lab.setTextFormat(Qt.RichText)
                lab.setWordWrap(True)
                lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
                row.addWidget(lab, 1)
                v.addLayout(row)
            first = False
        if first:
            empty = QLabel('这个版本没有写更新说明，可以到 GitHub 上看看。')
            empty.setObjectName('updItem')
            empty.setWordWrap(True)
            v.addWidget(empty)
        v.addStretch(1)
        return w
