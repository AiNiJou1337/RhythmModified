"""Background library search with cached index records and incremental table rows."""
from html import escape
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QVBoxLayout, QHBoxLayout, QTableWidgetItem, QFrame,
    QAbstractItemView, QHeaderView, QFileDialog, QInputDialog, QMessageBox,
)
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
from qfluentwidgets import (
    BodyLabel, SubtitleLabel, PushButton, PrimaryPushButton, LineEdit, CheckBox,
    TableWidget, TransparentToolButton, FluentIcon,
)
from library import LibraryRepository
from music_selection import MusicSelectionService
from ui_components import (
    BADGES_ROLE, DIFFICULTIES, TYPES, ChartBadge, ChartBadgeDelegate, CopyLabel,
    FluentDialog, chart_badges_height, chart_groups, chart_summary_text, colors,
    rounded_pixmap, secondary_label,
)


_jobs = set()
BADGE_COLUMN_WIDTH = 360


def background_searches_running():
    return any(job.isRunning() for job in _jobs)


def chart_html(song):
    if not song or not song.charts:
        return '暂无谱面定数数据，可在本地曲库页面更新 dxrating 数据。'
    lines = ['<b>'+escape(song.title)+'</b>', '<table cellspacing="6"><tr><th>谱面</th><th>难度</th><th>等级</th><th>定数</th></tr>']
    for chart in song.charts:
        constant = '—' if chart.constant is None else f'{chart.constant:.1f}'
        lines.append('<tr>'+''.join('<td>'+escape(v)+'</td>' for v in (
            TYPES.get(chart.type,chart.type),DIFFICULTIES.get(chart.difficulty,chart.difficulty),chart.level,constant))+'</tr>')
    lines.append('</table><small>定数来自 dxrating；缺失值显示 —，各谱面分别列出。</small>')
    return '<br>'.join(lines)


def chart_version(song):
    return max((chart.version for chart in song.charts if chart.version), default='')


def chart_release_date(song):
    return max((chart.release_date for chart in song.charts if chart.release_date), default='')


def divider(parent=None):
    line = QFrame(parent)
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFixedHeight(1)
    line.setStyleSheet(f'background: {colors()["line"]}; border: none;')
    return line


class ChartDetailsDialog(FluentDialog):
    """dxrating-style sheet panel: cover, badges, and per-chart constants."""

    def __init__(self, song, parent=None, jacket=None):
        super().__init__(parent)
        self.setWindowTitle('谱面定数 · '+song.title)
        self.resize(680, min(760, max(470, 330 + 34 * len(song.charts))))
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 18)
        box.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(16)
        cover = BodyLabel()
        cover.setFixedSize(88, 88)
        pixmap = rounded_pixmap(jacket, 88, 12) if jacket else QPixmap()
        if pixmap.isNull():
            cover.setText('无曲绘')
            cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cover.setStyleSheet('background: rgba(120,130,150,0.16); border-radius: 12px;')
        else:
            cover.setPixmap(pixmap)
        header.addWidget(cover, 0, Qt.AlignmentFlag.AlignTop)

        info = QVBoxLayout()
        info.setSpacing(6)
        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title = CopyLabel(song.title)
        title.setWordWrap(True)
        self.title_label = title
        title_row.addWidget(title, 1)
        self.copy_button = TransparentToolButton(FluentIcon.COPY, self)
        self.copy_button.setToolTip('复制曲名')
        self.copy_button.setFixedSize(28, 28)
        self.copy_button.clicked.connect(title.copy_to_clipboard)
        title_row.addWidget(self.copy_button, 0, Qt.AlignmentFlag.AlignVCenter)
        info.addLayout(title_row)
        badges = QHBoxLayout()
        badges.setSpacing(6)
        for chart_type, caption, _difficulties in chart_groups(song.charts):
            badges.addWidget(ChartBadge(chart_type, 'type', caption))
        badges.addStretch(1)
        info.addLayout(badges)
        meta = [song.artist]
        release = chart_release_date(song)
        if release:
            meta.append(f'配信日 {release}')
        info.addWidget(secondary_label(' · '.join(part for part in meta if part)))
        if song.aliases:
            info.addWidget(secondary_label('别名：'+' / '.join(song.aliases)))
        version = chart_version(song)
        if version:
            info.addWidget(secondary_label('ver. '+version))
        header.addLayout(info, 1)
        box.addLayout(header)
        box.addWidget(divider(self))

        box.addWidget(SubtitleLabel('谱面定数'))
        box.addWidget(secondary_label('STD / DX / 宴会分别列出；定数来自 dxrating，缺失显示 —。'))

        table = TableWidget(self)
        table.setColumnCount(5)
        table.setHorizontalHeaderLabels(['谱面', '难度', '等级', '定数', '谱面版本'])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        table.setShowGrid(False)
        table.verticalHeader().hide()
        table.setWordWrap(False)
        header_view = table.horizontalHeader()
        header_view.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        table.setItemDelegateForColumn(0, ChartBadgeDelegate('type', table))
        table.setItemDelegateForColumn(1, ChartBadgeDelegate('difficulty', table))
        table.setRowCount(len(song.charts))
        for i, chart in enumerate(song.charts):
            type_item = QTableWidgetItem(TYPES.get(chart.type, chart.type))
            type_item.setData(BADGES_ROLE, [(chart.type, '', ())])
            type_item.setToolTip(TYPES.get(chart.type, chart.type))
            table.setItem(i, 0, type_item)
            difficulty_item = QTableWidgetItem(DIFFICULTIES.get(chart.difficulty, chart.difficulty))
            difficulty_item.setData(BADGES_ROLE, [(chart.type, '', (chart.difficulty,))])
            difficulty_item.setToolTip(DIFFICULTIES.get(chart.difficulty, chart.difficulty))
            table.setItem(i, 1, difficulty_item)
            table.setItem(i, 2, QTableWidgetItem(chart.level))
            table.setItem(i, 3, QTableWidgetItem('—' if chart.constant is None else f'{chart.constant:.1f}'))
            table.setItem(i, 4, QTableWidgetItem(chart.version))
            for column in (2, 3):
                table.item(i, column).setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setRowHeight(i, 34)
        table.setMinimumHeight(40 + 34 * max(1, len(song.charts)))
        self.table = table
        box.addWidget(table)
        box.addStretch(1)

        footer = QHBoxLayout()
        footer.addWidget(secondary_label('来源：dxrating · 不同谱面分别显示；未知定数为 —。'), 1)
        close = PushButton('关闭')
        close.clicked.connect(self.close)
        footer.addWidget(close)
        box.addLayout(footer)


class SearchJob(QThread):
    result=pyqtSignal(object)
    failed=pyqtSignal(str)

    def __init__(self,owner,query,token):
        super().__init__(QApplication.instance())
        self.owner=owner
        self.query=query
        self.token=token
        self.epoch=getattr(owner,'search_epoch',0)
        self.catalog=owner.catalog
        self.db_path=owner.repository.db_path
        self.tracks=getattr(owner,'search_tracks',None)

    def run(self):
        try:
            with LibraryRepository(self.db_path) as repository:
                tracks=self.tracks if self.tracks is not None else repository.list_tracks(check_files=False)
                if self.isInterruptionRequested():return
                service=MusicSelectionService(repository,self.catalog,tracks=tracks)
                candidates=service.search(self.query,limit=len(tracks)+len(self.catalog.songs))
                if not self.isInterruptionRequested():
                    self.result.emit((self.token,self.epoch,self.catalog,tracks,candidates))
        except Exception as exc:
            if not self.isInterruptionRequested():self.failed.emit(str(exc))


class SearchDialog(FluentDialog):
    PAGE_SIZE=40

    def __init__(self,parent=None):
        super().__init__(parent)
        from extended_ui import services
        self.owner=services()
        self.setWindowTitle('曲库搜索 · 按歌曲配信日排序')
        self.resize(1280,740)
        self.selection=None
        self.service=None
        self.rows=[]
        self.pending_rows=[]
        self._token=0
        self._closed=False
        self.job=None
        box=QVBoxLayout(self)
        box.setContentsMargins(24,20,24,18)
        box.setSpacing(10)

        head=QHBoxLayout()
        head.addWidget(SubtitleLabel('曲库搜索'))
        head.addStretch(1)
        hint=secondary_label('配信日 新 → 旧 · 谱面列显示 STD / DX 与难度')
        hint.setWordWrap(False)
        head.addWidget(hint)
        box.addLayout(head)

        self.query=LineEdit()
        self.query.setPlaceholderText('输入别名 / 曲名 / 作者；留空浏览歌曲（配信日 新→旧）')
        box.addWidget(self.query)
        self.summary=secondary_label('正在读取索引…')
        box.addWidget(self.summary)
        self.table=TableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(['曲名','作者','版本目录','音源路径','谱面'])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        header_view=self.table.horizontalHeader()
        header_view.setSectionResizeMode(0,QHeaderView.ResizeMode.Interactive)
        header_view.setSectionResizeMode(1,QHeaderView.ResizeMode.Interactive)
        header_view.setSectionResizeMode(2,QHeaderView.ResizeMode.Interactive)
        header_view.setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(4,QHeaderView.ResizeMode.Fixed)
        for column,column_width in ((0,250),(1,120),(2,120)):
            self.table.setColumnWidth(column,column_width)
        self.table.setColumnWidth(4,BADGE_COLUMN_WIDTH)
        self.table.setItemDelegateForColumn(4,ChartBadgeDelegate('summary',self.table))
        box.addWidget(self.table,1)
        self.more=PushButton('加载更多')
        self.more.clicked.connect(self.load_more)
        box.addWidget(self.more)
        self.table.verticalScrollBar().valueChanged.connect(self.on_scroll)
        detail=QHBoxLayout()
        detail.setSpacing(12)
        self.art=BodyLabel();self.art.setFixedSize(96,96);detail.addWidget(self.art)
        self.path_label=secondary_label('选择候选，悬停“谱面”查看各难度，点击可打开浮窗。')
        detail.addWidget(self.path_label,1);box.addLayout(detail)
        actions=QHBoxLayout()
        actions.setSpacing(8)
        def add(text,callback,primary=False):
            control=(PrimaryPushButton if primary else PushButton)(text)
            control.clicked.connect(callback);actions.addWidget(control);return control
        self.preview=add('试听',self.play)
        add('停止',lambda:self.player.stop())
        add('打开目录',self.open_folder)
        add('补充别名',self.add_alias)
        add('绑定音源',self.link_audio)
        add('清除偏好',self.clear_binding)
        self.charts=add('谱面定数',self.show_charts)
        self.remember=CheckBox('记住此歌曲的音源');actions.addWidget(self.remember)
        actions.addStretch(1)
        self.use=add('使用此音源',self.choose,True)
        box.addLayout(actions)
        self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.audio.setVolume(.6);self.player.setAudioOutput(self.audio)
        self.player.errorOccurred.connect(lambda *_:self.path_label.setText('试听失败：'+self.player.errorString()))
        self.table.itemSelectionChanged.connect(self.details)
        self.table.cellDoubleClicked.connect(lambda row,col:self.show_charts() if col==4 else self.choose())
        self.table.cellClicked.connect(lambda row,col:self.show_charts() if col==4 else None)
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.setInterval(180)
        self.timer.timeout.connect(self.search);self.query.textChanged.connect(lambda:self.timer.start())
        self.finished.connect(self.finish_search)
        self.search()

    def finish_search(self,*_):
        self._closed=True
        self.timer.stop();self.player.stop()
        if self.job:self.job.requestInterruption()

    def closeEvent(self,event):
        self.finish_search()
        super().closeEvent(event)

    def done(self,result):
        self.finish_search()
        super().done(result)

    def search(self):
        if self._closed:return
        self.timer.stop();self.player.stop()
        self._token+=1
        if self.job:self.job.requestInterruption()
        self.rows=[];self.pending_rows=[];self.table.setRowCount(0)
        self.use.setEnabled(False);self.more.setEnabled(False);self.charts.setEnabled(False)
        self.summary.setText('正在搜索…（可继续输入）')
        job=SearchJob(self.owner,self.query.text(),self._token)
        self.job=job
        _jobs.add(job)
        job.result.connect(self.search_ready)
        job.failed.connect(lambda message,t=self._token:self.search_failed(t,message))
        job.finished.connect(lambda j=job:self.job_finished(j))
        job.start()

    def job_finished(self,job):
        if self.job is job:self.job=None
        _jobs.discard(job)
        job.deleteLater()

    def search_failed(self,token,message):
        if not self._closed and token==self._token:self.summary.setText('搜索失败：'+message)

    def search_ready(self,payload):
        token,epoch,catalog,tracks,candidates=payload
        if self._closed or token!=self._token:return
        if epoch!=getattr(self.owner,'search_epoch',0) or catalog is not self.owner.catalog:
            self.search();return
        self.owner.search_tracks=tracks
        self.service=MusicSelectionService(self.owner.repository,catalog,tracks=tracks)
        self.pending_rows=[(candidate,track) for candidate in candidates for track in candidate.tracks or (None,)]
        self.load_more()

    def load_more(self,*_):
        if self._closed:return
        first=len(self.rows)
        batch=self.pending_rows[first:first+self.PAGE_SIZE]
        self.rows.extend(batch)
        self.table.blockSignals(True);self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(self.rows))
        for i,(candidate,track) in enumerate(batch,first):
            song=self.owner.catalog.get_song(candidate.song_id) if candidate.song_id else None
            groups=chart_groups(song.charts) if song else ()
            values=(track.title if track else candidate.title,candidate.artist,track.version_folder if track else '—',
                    track.audio_path if track else '本地未找到',
                    chart_summary_text(groups) if groups else '暂无数据')
            for j,value in enumerate(values):
                item=QTableWidgetItem(value)
                if j==0:
                    item.setToolTip(f'{candidate.reason}\n{value}')
                elif j==3:
                    item.setToolTip(value)
                else:
                    item.setToolTip(chart_html(song) if j==4 else value)
                if j==4:
                    item.setData(BADGES_ROLE,groups)
                self.table.setItem(i,j,item)
            self.table.setRowHeight(i,chart_badges_height(groups,BADGE_COLUMN_WIDTH-12) if groups else 32)
        self.table.setUpdatesEnabled(True);self.table.blockSignals(False)
        self.more.setEnabled(len(self.rows)<len(self.pending_rows))
        self.summary.setText(f'已显示 {len(self.rows)} / {len(self.pending_rows)} 个候选 · {len(self.service.tracks) if self.service else 0} 个本地音源 · 歌曲配信日 新→旧')
        if first==0 and self.rows:self.table.selectRow(0);self.details()

    def on_scroll(self,value):
        bar=self.table.verticalScrollBar()
        if value and value>=bar.maximum()-2 and self.more.isEnabled():self.load_more()

    def current(self):
        row=self.table.currentRow()
        if row<0 or row>=len(self.rows):raise ValueError('请先选择候选')
        return self.rows[row]

    def details(self):
        self.art.clear()
        try:
            candidate,track=self.current()
            song=self.owner.catalog.get_song(candidate.song_id) if candidate.song_id else None
            self.charts.setEnabled(bool(song and song.charts))
            if track:
                track=self.owner.repository.get_track(track.id)
                available=bool(track and track.available)
                self.use.setEnabled(available);self.preview.setEnabled(available)
                self.remember.setEnabled(bool(candidate.song_id and available))
                self.path_label.setText(track.audio_path+'\n'+('可用' if available else '音源失效，请刷新或重新定位曲库') if track else '索引已更新，请重新搜索')
                if track and track.jacket_path and available:
                    cover=rounded_pixmap(track.jacket_path,96,12)
                    if not cover.isNull():self.art.setPixmap(cover)
            else:
                self.use.setEnabled(False);self.preview.setEnabled(False);self.remember.setEnabled(False)
                self.path_label.setText('本地未找到音源。添加/刷新曲库，或绑定已索引的音源。')
        except ValueError:self.use.setEnabled(False);self.charts.setEnabled(False)

    def show_charts(self):
        try:
            candidate,track=self.current()
            song=self.owner.catalog.get_song(candidate.song_id)
            if not song or not song.charts:raise ValueError('该歌曲暂无定数数据，请更新 dxrating 数据')
            jacket=track.jacket_path if track else None
            self.chart_dialog=ChartDetailsDialog(song,self,jacket=jacket);self.chart_dialog.show()
        except Exception as exc:self.error(exc)

    def error(self,exc):QMessageBox.warning(self,'操作未完成',str(exc))

    def choose(self):
        try:
            candidate,track=self.current()
            if not track:raise ValueError('该歌曲没有本地音源')
            selected=self.service.select(track.id)
            if self.remember.isChecked() and candidate.song_id:self.owner.repository.set_binding(candidate.song_id,track.id)
            self.selection=selected;self.accept()
        except Exception as exc:self.error(exc)

    def play(self):
        try:
            _,track=self.current()
            if track:
                selected=self.service.select(track.id);self.player.setSource(QUrl.fromLocalFile(selected.audio_path));self.player.play()
        except Exception as exc:self.error(exc)

    def open_folder(self):
        try:
            _,track=self.current()
            if track:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(track.audio_path).parent)))
        except Exception as exc:self.error(exc)

    def add_alias(self):
        try:
            candidate,_=self.current()
            if not candidate.song_id:raise ValueError('请先找到 dxrating 歌曲')
            alias,ok=QInputDialog.getText(self,'补充别名',candidate.title)
            if ok and alias.strip():self.owner.catalog.add_alias(candidate.song_id,alias.strip());self.search()
        except Exception as exc:self.error(exc)

    def link_audio(self):
        try:
            candidate,_=self.current()
            if not candidate.song_id:raise ValueError('请先找到 dxrating 歌曲')
            path,_=QFileDialog.getOpenFileName(self,'选择曲库中要绑定的音源','','Audio (*.mp3 *.wav *.flac *.ogg *.m4a *.aac *.opus)')
            if not path:return
            track=self.owner.repository.find_audio(path)
            if not track or not track.available:raise ValueError('该音源尚未登记或已失效，请先添加曲库并刷新')
            self.owner.repository.set_binding(candidate.song_id,track.id);self.search()
        except Exception as exc:self.error(exc)

    def clear_binding(self):
        try:
            candidate,_=self.current()
            if candidate.song_id:self.owner.repository.clear_binding(candidate.song_id);self.search()
        except Exception as exc:self.error(exc)
