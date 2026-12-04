"""Library search, management and export presets for RhythmModified."""
from dataclasses import replace
from pathlib import Path
import sys
from threading import Event

from PyQt6.QtCore import Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QPixmap
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QDialog, QFileDialog,
    QInputDialog, QMessageBox, QTableWidgetItem, QAbstractItemView, QHeaderView,
)
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
from qfluentwidgets import (
    ScrollArea, BodyLabel, SubtitleLabel, PushButton, PrimaryPushButton,
    LineEdit, ComboBox, CheckBox, TableWidget, ProgressBar,
)
from app_paths import data_dir, project_library_candidates
from presets import ExportPreset, PresetStore
from export_naming import resolve_output, validate_destination
from music_selection import MusicSelectionService
from recognition import PLANNED_PROVIDERS
from ui_components import CollapsibleCard, FluentDialog


class Services:
    def __init__(self):
        from library import LibraryRepository
        from catalog import CatalogService
        self.repository = LibraryRepository(data_dir() / 'library.sqlite3')
        self.catalog = CatalogService(data_dir() / 'catalog')
        self.presets = PresetStore(data_dir() / 'presets.json')
        self.search_tracks = None
        self.search_epoch = 0

    def reload_catalog(self):
        from catalog import CatalogService
        self.catalog = CatalogService(data_dir() / 'catalog')

    def invalidate_search(self):
        self.search_tracks = None
        self.search_epoch += 1


_services = None


def services():
    global _services
    if _services is None:
        _services = Services()
    return _services


def show_error(parent, exc):
    QMessageBox.warning(parent, '操作未完成', str(exc))


def _short_name(name, limit=44):
    text = str(name)
    return text if len(text) <= limit else text[:limit - 1] + '…'


def button(text, callback, layout, primary=False):
    control = (PrimaryPushButton if primary else PushButton)(text)
    control.clicked.connect(callback)
    layout.addWidget(control)
    return control


class BackgroundJob(QThread):
    result = pyqtSignal(object)
    failed = pyqtSignal(str)
    progress = pyqtSignal(int, str)

    def __init__(self, operation, parent=None):
        super().__init__(parent)
        self.operation = operation
        self.cancel_event = Event()

    def run(self):
        try:
            self.result.emit(self.operation(self.cancel_event.is_set, self.progress.emit))
        except Exception as exc:
            self.failed.emit(str(exc))


class LibraryInterface(ScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('LibraryInterface')
        self.view = QWidget()
        self.box = QVBoxLayout(self.view)
        self.box.setContentsMargins(24,16,24,16)
        self.box.addWidget(SubtitleLabel('本地曲库'))
        hint=BodyLabel('选择现有曲库目录即可接入。保留版本 / 曲目 / 资源结构，后续新增曲目后点击刷新。')
        hint.setWordWrap(True)
        self.box.addWidget(hint)
        actions=QHBoxLayout()
        self.controls=[]
        for label,callback in [('添加曲库',self.add_root),('项目内曲库',self.add_project),('刷新所选',self.scan),('全量重建',self.rebuild),('重新定位',self.relocate),('移除索引',self.remove)]:
            self.controls.append(button(label,callback,actions))
        self.box.addLayout(actions)
        self.roots=TableWidget()
        self.roots.setColumnCount(3)
        self.roots.setHorizontalHeaderLabels(['曲库','根目录','索引音源数'])
        self.roots.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.roots.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.roots.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.roots.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch)
        self.box.addWidget(self.roots)
        self.progress=ProgressBar()
        self.progress.setRange(0,1)
        self.progress.setValue(0)
        self.box.addWidget(self.progress)
        statusrow=QHBoxLayout()
        self.status=BodyLabel('尚未扫描')
        self.status.setWordWrap(True)
        statusrow.addWidget(self.status,1)
        self.cancel=button('取消扫描',self.cancel_job,statusrow)
        self.cancel.setEnabled(False)
        self.box.addLayout(statusrow)
        self.catalog_status=BodyLabel()
        self.catalog_status.setWordWrap(True)
        self.box.addWidget(self.catalog_status)
        row=QHBoxLayout()
        self.controls.append(button('更新 dxrating 数据',self.update_catalog,row))
        self.controls.append(button('导入离线数据',self.import_catalog,row))
        self.box.addLayout(row)
        self.box.addWidget(SubtitleLabel('后续扩展'))
        for name in PLANNED_PROVIDERS:
            control=PushButton(name+' · 规划中')
            control.setEnabled(False)
            self.box.addWidget(control)
        self.box.addStretch()
        self.setWidget(self.view)
        self.setWidgetResizable(True)
        self.job=None
        self.refresh()

    def refresh(self):
        repository=services().repository
        self.root_values=repository.list_roots()
        counts=repository.track_counts()
        self.roots.setRowCount(len(self.root_values))
        for i,root in enumerate(self.root_values):
            for j,value in enumerate((root.name,root.path,str(counts.get(root.id,0)))):
                self.roots.setItem(i,j,QTableWidgetItem(value))
        if self.root_values: self.roots.selectRow(0)
        catalog=services().catalog
        self.catalog_status.setText(f'别名数据：{len(catalog.songs)} 首 · {catalog.updated_at or "未知日期"}\n{catalog.status}')

    def selected_root(self):
        row=self.roots.currentRow()
        if row<0: raise ValueError('请先选择一个曲库')
        return self.root_values[row]

    def add_root(self):
        path=QFileDialog.getExistingDirectory(self,'选择曲库根目录')
        if path: self.register(path)

    def register(self,path):
        try:
            root=services().repository.add_root(path)
            services().invalidate_search()
            self.refresh()
            self.roots.selectRow(next(i for i,r in enumerate(self.root_values) if r.id==root.id))
            self.scan()
        except Exception as exc: show_error(self,exc)

    def add_project(self):
        candidates=project_library_candidates()
        if not candidates:
            QMessageBox.information(self,'项目内曲库','尚未找到 MaimaiChart 或 CIRCLE 目录。移动完成后重试，或使用“添加曲库”选择任意目录。')
        elif len(candidates)==1: self.register(str(candidates[0]))
        else:
            path,ok=QInputDialog.getItem(self,'选择项目曲库','目录',[str(p) for p in candidates],0,False)
            if ok: self.register(path)

    def relocate(self):
        try:
            root=self.selected_root()
            path=QFileDialog.getExistingDirectory(self,'选择移动后的曲库根目录')
            if path:
                services().repository.relocate_root(root.id,path)
                services().invalidate_search()
                self.refresh()
                self.roots.selectRow(next(i for i,r in enumerate(self.root_values) if r.id==root.id))
                self.scan()
        except Exception as exc: show_error(self,exc)

    def remove(self):
        try:
            root=self.selected_root()
            if QMessageBox.question(self,'移除索引',f'从应用移除 {root.name} 的索引和绑定？原文件不会删除。')==QMessageBox.StandardButton.Yes:
                services().repository.remove_root(root.id)
                services().invalidate_search()
                self.refresh()
        except Exception as exc: show_error(self,exc)

    def rebuild(self):
        self.scan(force=True)

    def scan(self, checked=False, *, force=False):
        try:
            root=self.selected_root()
            from library import LibraryRepository, scan_library
            def operation(cancel,progress):
                with LibraryRepository(data_dir()/'library.sqlite3') as repository:
                    return scan_library(repository,root.id,cancel=cancel,progress=progress,force=force)
            self.start_job(operation,True)
        except Exception as exc: show_error(self,exc)

    def start_job(self,operation,cancellable=False):
        if self.job and self.job.isRunning(): return
        self.job=BackgroundJob(operation,self)
        self.job.progress.connect(lambda n,text:self.status.setText(f'{n} · {text}'))
        self.job.result.connect(self.job_result)
        self.job.failed.connect(lambda message:self.status.setText('操作失败，已有数据保留：'+message))
        self.job.finished.connect(self.job_finished)
        for c in self.controls: c.setEnabled(False)
        self.cancel.setEnabled(cancellable)
        self.progress.setRange(0,0)
        self.status.setText('正在处理…')
        self.job.start()

    def job_result(self,result):
        if hasattr(result,'scanned'):
            text=f'扫描 {result.scanned} 项，更新 {result.updated} 项，缺失 {result.missing} 项'
            if result.cancelled: text+=' · 已取消，保留旧索引'
            if result.errors: text+='\n'+'\n'.join(result.errors[:5])
            self.status.setText(text)
        else: self.status.setText(str(result))

    def job_finished(self):
        self.progress.setRange(0,1)
        self.progress.setValue(1)
        self.cancel.setEnabled(False)
        for c in self.controls: c.setEnabled(True)
        services().invalidate_search()
        services().reload_catalog()
        self.refresh()

    def cancel_job(self):
        if self.job: self.job.cancel_event.set()
        self.cancel.setEnabled(False)

    def update_catalog(self):
        def operation(cancel,progress):
            from catalog import CatalogService
            catalog=CatalogService(data_dir()/'catalog')
            catalog.update()
            return catalog.status
        self.start_job(operation)

    def import_catalog(self):
        path,_=QFileDialog.getOpenFileName(self,'选择 dxrating 数据 JSON','','JSON (*.json)')
        if not path: return
        def operation(cancel,progress):
            from catalog import CatalogService
            catalog=CatalogService(data_dir()/'catalog')
            catalog.import_file(path)
            return '离线数据导入完成'
        self.start_job(operation)


from search_ui import SearchDialog


JP_MODEL_PATH = Path(__file__).resolve().parent / 'assets' / 'ocr' / 'japan_PP-OCRv4_rec_mobile.onnx'


def install_music_tools(interface):
    row = QHBoxLayout()
    button('曲库搜索', lambda: select_music(interface), row, True)
    recognize_btn = button('识别歌曲', lambda: recognize_music(interface), row)
    interface.btn_recognize = recognize_btn
    row.addStretch()
    interface.layout.insertLayout(2, row)
    interface.selected_track = None

    def detect_track(path):
        interface.selected_track = services().repository.find_audio(path) if path.strip() else None

    interface.music_input.textChanged.connect(detect_track)


def select_music(interface):
    dialog = SearchDialog(interface)
    if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selection:
        interface.music_input.setText(dialog.selection.audio_path)
        interface.selected_track = dialog.selection
        if hasattr(interface, 'export_panel'):
            interface.export_panel.update_preview()


class RecognitionWorker(QThread):
    """后台识别：新开 DB/catalog 连接，避免跨线程复用。失败时写完整日志供排查。"""
    result = pyqtSignal(object)
    failed = pyqtSignal(str)
    progress = pyqtSignal(int, str)

    def __init__(self, video_path, jp_model=''):
        super().__init__()
        self.video_path = video_path
        self.jp_model = jp_model

    def run(self):
        import traceback
        from library import LibraryRepository
        from catalog import CatalogService
        from recognition.provider import RecognitionService
        try:
            repo = LibraryRepository(data_dir() / 'library.sqlite3')
            catalog = CatalogService(data_dir() / 'catalog')
            svc = RecognitionService(repo, catalog)

            def report(pct, msg):
                self.progress.emit(pct, msg)

            self.result.emit(svc.recognize(self.video_path, self.jp_model, progress=report))
            repo.close()
        except Exception as exc:
            try:
                log_dir = data_dir() / 'recognition'
                log_dir.mkdir(parents=True, exist_ok=True)
                (log_dir / 'last_error.txt').write_text(
                    f'video: {self.video_path}\n\n' + traceback.format_exc(),
                    encoding='utf-8')
            except Exception:
                pass
            self.failed.emit(str(exc))


class RecognitionDialog(FluentDialog):
    """识别结果确认：曲名可改，候选音源可选，未命中可转手动搜索。"""

    def __init__(self, result, parent=None):
        super().__init__(parent)
        self.setWindowTitle('识别结果确认')
        self.resize(620, 380)
        self.selection = None
        self.result = result
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 18)
        box.setSpacing(10)

        box.addWidget(SubtitleLabel('曲名'))
        self.title_edit = LineEdit()
        self.title_edit.setText(result.title_guess)
        self.title_edit.setPlaceholderText('识别曲名（可改）')
        box.addWidget(self.title_edit)

        meta = QHBoxLayout()
        self.ach_label = BodyLabel(f'达成率：{result.achievement or "—"}')
        self.track_label = BodyLabel(f'曲目：{result.track or "—"}')
        self.rank_label = BodyLabel(
            f'评级：{result.rank or "—"}{"　标识：" + result.clear_badge if result.clear_badge else ""}')
        meta.addWidget(self.ach_label)
        meta.addSpacing(18)
        meta.addWidget(self.track_label)
        meta.addSpacing(18)
        meta.addWidget(self.rank_label)
        meta.addStretch(1)
        box.addLayout(meta)

        box.addWidget(SubtitleLabel('本地音源候选'))
        self.candidates = [t for c in result.candidates for t in c.tracks if t.available]
        self.combo = ComboBox()
        if self.candidates:
            for t in self.candidates:
                self.combo.addItem(f'{t.title} · {t.artist} · {t.audio_path}')
        else:
            self.combo.addItem('（未找到匹配音源，可改用曲库搜索）')
        box.addWidget(self.combo)

        box.addStretch(1)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.btn_manual = PushButton('曲库搜索…')
        self.btn_manual.clicked.connect(self.open_search)
        actions.addWidget(self.btn_manual)
        actions.addStretch(1)
        self.btn_cancel = PushButton('取消')
        self.btn_cancel.clicked.connect(self.reject)
        actions.addWidget(self.btn_cancel)
        self.btn_ok = PrimaryPushButton('使用此音源')
        self.btn_ok.clicked.connect(self.accept_selection)
        self.btn_ok.setEnabled(bool(self.candidates))
        actions.addWidget(self.btn_ok)
        box.addLayout(actions)

    def open_search(self):
        from search_ui import SearchDialog
        dialog = SearchDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selection:
            self.selection = dialog.selection
            self.accept()

    def accept_selection(self):
        if self.candidates:
            self.selection = self.candidates[self.combo.currentIndex()]
        self.accept()


def recognize_music(interface):
    v_path = interface.video_input.text().strip()
    if not Path(v_path).is_file():
        from qfluentwidgets import InfoBar, InfoBarPosition
        InfoBar.error(title='未选择视频', content='请先选择要识别的手元视频。',
                      parent=interface, position=InfoBarPosition.TOP)
        return
    btn = getattr(interface, 'btn_recognize', None)
    if btn:
        btn.setEnabled(False)
    jp = str(JP_MODEL_PATH) if JP_MODEL_PATH.is_file() else ''
    worker = RecognitionWorker(v_path, jp_model=jp)
    interface.recognition_worker = worker
    worker.progress.connect(lambda pct, msg: show_recognition_progress(interface, pct, msg))
    worker.result.connect(lambda r: on_recognized(interface, r))
    worker.failed.connect(lambda msg: on_recognize_failed(interface, msg))
    worker.start()


def show_recognition_progress(interface, pct, msg):
    """复用对音的进度行显示识别进度。"""
    lbl = getattr(interface, 'prog_lbl', None)
    bar = getattr(interface, 'prog_bar', None)
    if lbl is not None:
        lbl.setText(f'识别歌曲 {pct}% · {msg}')
    if bar is not None:
        bar.setValue(int(pct))


def finish_recognition_progress(interface):
    lbl = getattr(interface, 'prog_lbl', None)
    bar = getattr(interface, 'prog_bar', None)
    if lbl is not None:
        lbl.setText('识别完成')
    if bar is not None:
        bar.setValue(100)


def on_recognized(interface, result):
    btn = getattr(interface, 'btn_recognize', None)
    if btn:
        btn.setEnabled(True)
    finish_recognition_progress(interface)
    interface.recognition_result = result
    dialog = RecognitionDialog(result, interface)
    if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selection:
        interface.music_input.setText(dialog.selection.audio_path)
        interface.selected_track = dialog.selection
        if hasattr(interface, 'export_panel'):
            interface.export_panel.update_preview()


def on_recognize_failed(interface, message):
    btn = getattr(interface, 'btn_recognize', None)
    if btn:
        btn.setEnabled(True)
    from qfluentwidgets import InfoBar, InfoBarPosition
    detail = (message or '').strip()
    content = '请改用「曲库搜索」手动选择音源。'
    if detail:
        content += '\n错误：' + (detail if len(detail) <= 160 else detail[:157] + '…')
    content += '\n完整日志：' + str(data_dir() / 'recognition' / 'last_error.txt')
    InfoBar.error(title='识别失败，请人工校准', content=content,
                  parent=interface, position=InfoBarPosition.TOP, duration=-1)


class ExportPanel(CollapsibleCard):
    def __init__(self,interface,global_settings):
        super().__init__('导出预设','')
        self.setToolTip('导出位置、文件命名与画质；折叠后所有设置仍然有效')
        self.interface=interface
        self.store=services().presets
        self.loaded=None
        self.loading=False
        box=self.content_layout
        box.setContentsMargins(0,4,0,2)
        top=QHBoxLayout()
        top.addWidget(BodyLabel('自定义预设'))
        self.combo=ComboBox()
        top.addWidget(self.combo,1)
        button('保存为预设',self.save_new,top)
        button('管理',self.manage,top)
        button('加入快速预设',self.pin_current,top)
        self.dirty=BodyLabel()
        top.addWidget(self.dirty)
        box.addLayout(top)
        form=QFormLayout()
        self.directory=LineEdit()
        self.directory.setPlaceholderText('留空：使用源视频所在目录')
        directory_row=QHBoxLayout()
        directory_row.addWidget(self.directory)
        button('选择目录',self.browse_directory,directory_row)
        form.addRow('导出位置',directory_row)
        self.template=LineEdit()
        self.template.setText('{video_stem}{title}{result}')
        template_row=QHBoxLayout()
        template_row.addWidget(self.template)
        button('原名+曲名',lambda:self.template.setText('{video_stem}{title}'),template_row)
        button('+成绩',lambda:self.template.setText('{video_stem}{title}{result}'),template_row)
        button('命名教程',self.naming_help,template_row)
        form.addRow('文件命名',template_row)
        self.collision=ComboBox()
        self.collision.addItems(['同名自动编号','同名时另选位置','同名跳过'])
        form.addRow('同名处理',self.collision)
        box.addLayout(form)
        hint=BodyLabel('变量：{title} {artist} {video_stem} {preset} {date} {time} {version_folder} {achievement} {rank} {clear_badge} {result} · 输出 MP4')
        hint.setWordWrap(True)
        box.addWidget(hint)
        options=QHBoxLayout()
        self.stream_copy=CheckBox('视频流复制')
        self.gpu=CheckBox('GPU 转码')
        self.open_folder=CheckBox('完成后打开目录')
        self.save_offset=CheckBox('保存当前微调')
        self.bitrate=ComboBox()
        self.bitrate.addItems(['6000k','10000k','20000k'])
        for c in (self.stream_copy,self.gpu,self.bitrate,self.open_folder,self.save_offset): options.addWidget(c)
        box.addLayout(options)
        self.stream_copy.setChecked(global_settings.stream_copy.value)
        self.gpu.setChecked(global_settings.use_gpu.value)
        self.open_folder.setChecked(global_settings.open_folder.value)
        self.bitrate.setCurrentText(global_settings.bitrate.value)
        self.preview=BodyLabel('选择视频后预览完整导出路径')
        self.preview.setWordWrap(True)
        self.preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self.preview)
        self.refresh_combo()
        self.combo.currentIndexChanged.connect(self.load_selected)
        for control in (self.directory,self.template): control.textChanged.connect(self.update_preview)
        for control in (self.stream_copy,self.gpu,self.open_folder,self.save_offset): control.stateChanged.connect(self.update_preview)
        self.bitrate.currentIndexChanged.connect(self.update_preview)
        self.collision.currentIndexChanged.connect(self.update_preview)
        for slider in (interface.orig_slider,interface.music_slider,interface.offset_slider): slider.valueChanged.connect(self.update_preview)
        interface.video_input.textChanged.connect(self.update_preview)
        interface.music_input.textChanged.connect(self.update_preview)
        if self.store.default_id:
            self.combo.setCurrentIndex(self.ids.index(self.store.default_id))
        if self.store.error: self.preview.setText(self.store.error)
        self.update_preview()
        self.refresh_quick_buttons()

    def refresh_quick_buttons(self):
        layout=getattr(self.interface,'quick_layout',None)
        if layout is None:return
        while layout.count()>1:
            item=layout.takeAt(1)
            if item.widget():item.widget().deleteLater()
        for preset in self.store.quick_presets():
            control=PushButton(preset.name)
            control.setToolTip('应用此预设的音量、导出位置、命名和画质设置')
            control.clicked.connect(lambda checked=False,key=preset.id:self.apply_quick(key))
            layout.addWidget(control)
        if not self.store.quick_presets():layout.addWidget(BodyLabel('暂无快速预设'))
        button('管理快速预设',self.manage,layout)
        layout.addStretch()

    def apply_quick(self,key):
        self.refresh_combo(key)
        self.load_selected()

    def pin_current(self):
        try:
            if not self.loaded:raise ValueError('先点击“保存为预设”，再加入快速预设')
            self.store.set_quick(self.loaded.id,True)
            self.refresh_quick_buttons()
        except Exception as exc:show_error(self,exc)

    def naming_help(self):
        dialog=FluentDialog(self)
        dialog.setWindowTitle('文件命名教程')
        dialog.resize(660,340)
        box=QVBoxLayout(dialog)
        text=BodyLabel('想保留原文件名并加上曲名？在“文件命名”填：\n\n'
                       '{video_stem}{title}\n\n'
                       '例如：VID20260929213629.mp4 → VID20260929213629幽灵东京.mp4\n'
                       '{video_stem} = 原文件名（不带 .mp4）；{title} = 曲目标题。\n'
                       '识别歌曲后可用 {result} 追加成绩，如 {video_stem}{title}{result}\n'
                       '→ 手元ベノム[100.9551 SSS+ FC+].mp4（未识别时 {result} 为空）\n'
                       '也可单用：{achievement} {rank} {clear_badge} {dx_score}\n'
                       '想隔开一点，可以填 {video_stem}_{title}，下划线会原样保留。\n'
                       '先选好纯净音乐再看预览；优先使用“曲库搜索”。\n'
                       '不用加 .mp4，不要填写文件夹；导出位置在上方单独选择。\n'
                       '保存为预设后，下次选择预设就能继续使用。')
        text.setWordWrap(True);text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(text)
        button('关闭',dialog.accept,box)
        dialog.exec()

    def refresh_combo(self,selected=''):
        self.combo.blockSignals(True)
        self.combo.clear()
        self.ids=['']+[p.id for p in self.store.all()]
        self.combo.addItems(['当前参数']+[p.name+(' · 默认' if p.id==self.store.default_id else '') for p in self.store.all()])
        self.combo.setCurrentIndex(self.ids.index(selected) if selected in self.ids else 0)
        self.combo.blockSignals(False)

    def load_selected(self):
        key=self.ids[self.combo.currentIndex()]
        preset=self.store.get(key)
        self.loaded=preset
        if not preset:
            self.update_preview()
            return
        self.loading=True
        self.interface.orig_slider.setValue(preset.original_volume)
        self.interface.music_slider.setValue(preset.music_volume)
        self.interface.offset_slider.setValue(preset.manual_offset_ms or 0)
        self.directory.setText(preset.output_dir)
        self.template.setText(preset.filename_template)
        self.collision.setCurrentIndex(('number','ask','skip').index(preset.collision))
        self.stream_copy.setChecked(preset.stream_copy)
        self.gpu.setChecked(preset.use_gpu)
        self.open_folder.setChecked(preset.open_folder)
        self.save_offset.setChecked(preset.manual_offset_ms is not None)
        self.bitrate.setCurrentText(preset.bitrate)
        self.loading=False
        self.update_preview()

    def snapshot(self):
        return ExportPreset(
            id=self.loaded.id if self.loaded else 'current',name=self.loaded.name if self.loaded else '当前参数',
            original_volume=self.interface.orig_slider.value(),music_volume=self.interface.music_slider.value(),
            output_dir=self.directory.text().strip(),filename_template=self.template.text().strip(),
            collision=('number','ask','skip')[self.collision.currentIndex()],stream_copy=self.stream_copy.isChecked(),
            use_gpu=self.gpu.isChecked(),bitrate=self.bitrate.currentText(),open_folder=self.open_folder.isChecked(),
            manual_offset_ms=self.interface.offset_slider.value() if self.save_offset.isChecked() else None,
        )

    def metadata(self):
        track = getattr(self.interface, 'selected_track', None)
        if not track:
            # Manual browsing may still choose a chart track. Read that folder only.
            audio = Path(self.interface.music_input.text().strip())
            if not audio.is_file():
                base = {}
            else:
                title = audio.parent.name if audio.stem.casefold() == 'track' else audio.stem
                artist = ''
                metadata = audio.parent / 'maidata.txt'
                if metadata.is_file():
                    try:
                        from library.scanner import read_metadata
                        title, artist = read_metadata(metadata, title)
                    except (OSError, UnicodeError):
                        pass
                base = {'title': title, 'artist': artist, 'version_folder': audio.parent.parent.name}
        else:
            base = {'title': track.title, 'artist': track.artist, 'version_folder': track.version_folder}
        # 识别成绩字段（识别结果为空则留空，模板可选引用）
        rec = getattr(self.interface, 'recognition_result', None)
        ach = (getattr(rec, 'achievement', '') or '')
        rank = (getattr(rec, 'rank', '') or '')
        badge = (getattr(rec, 'clear_badge', '') or '')
        base['achievement'] = ach
        base['rank'] = rank
        base['clear_badge'] = badge
        base['dx_score'] = ''
        parts = [p for p in (ach, rank, badge) if p]
        base['result'] = f"[{' '.join(parts)}]" if parts else ''
        return base

    def update_preview(self,*_):
        if self.loading: return
        self.gpu.setEnabled(not self.stream_copy.isChecked())
        self.bitrate.setEnabled(not self.stream_copy.isChecked())
        snapshot=self.snapshot()
        self.dirty.setText('已修改' if self.loaded and snapshot!=self.loaded else '')
        video=self.interface.video_input.text().strip()
        if not video:
            self.preview.setText('选择视频后预览完整导出路径')
            self.set_summary('尚未选择视频')
            return
        try:
            target=resolve_output(video,snapshot,self.metadata())
            self.preview.setText(str(target))
            self.set_summary(_short_name(target.name))
        except Exception as exc:
            self.preview.setText('导出设置：'+str(exc))
            self.set_summary('导出设置待完善')

    def browse_directory(self):
        path=QFileDialog.getExistingDirectory(self,'选择导出目录',self.directory.text())
        if path: self.directory.setText(path)

    def save_new(self):
        name,ok=QInputDialog.getText(self,'保存为预设','预设名称',text=self.loaded.name+' 副本' if self.loaded else '我的预设')
        if not ok: return
        try:
            preset=self.store.save(replace(self.snapshot(),name=name),copy=True)
            self.refresh_combo(preset.id)
            self.load_selected()
            self.refresh_quick_buttons()
        except Exception as exc: show_error(self,exc)

    def manage(self):
        dialog=FluentDialog(self)
        dialog.setWindowTitle('预设与快速预设管理')
        dialog.resize(740,330)
        box=QVBoxLayout(dialog)
        combo=ComboBox()
        box.addWidget(combo)
        hint=BodyLabel('快速预设就是上方的一键按钮。更新会保存当前工作台参数；内置预设会生成可编辑副本。')
        hint.setWordWrap(True);box.addWidget(hint)
        quick=CheckBox('显示在快速预设栏')
        box.addWidget(quick)
        values=[]
        selected_key=self.loaded.id if self.loaded else ''
        workspace_key=selected_key
        apply_saved_key=None
        def reload(selected=''):
            nonlocal values
            values=self.store.all()
            combo.blockSignals(True)
            combo.clear();combo.addItems([p.name for p in values])
            combo.setCurrentIndex(next((i for i,p in enumerate(values) if p.id==selected),0))
            combo.blockSignals(False)
            sync_quick()
        def current():return values[combo.currentIndex()]
        def sync_quick():
            quick.blockSignals(True)
            quick.setChecked(current().id in self.store.quick_ids)
            quick.blockSignals(False)
        def replace_quick(old_id,new_id):
            if old_id not in self.store.quick_ids:return
            position=self.store.quick_ids.index(old_id)
            self.store.set_quick(old_id,False)
            self.store.set_quick(new_id,True)
            while self.store.quick_ids.index(new_id)>position:self.store.move_quick(new_id,-1)
        def execute(action):
            nonlocal selected_key,apply_saved_key
            try:
                preset=current()
                key=preset.id
                if action=='default':self.store.set_default(key)
                elif action=='unpin':self.store.set_quick(key,False)
                elif action=='left':self.store.move_quick(key,-1)
                elif action=='right':self.store.move_quick(key,1)
                elif action=='delete':
                    if preset.id.startswith('builtin:'):
                        self.store.set_quick(key,False)
                    else:
                        if QMessageBox.question(dialog,'删除预设',f'删除 {preset.name} 及它的快速按钮？')!=QMessageBox.StandardButton.Yes:return
                        self.store.delete(key)
                elif action=='rename':
                    name,ok=QInputDialog.getText(dialog,'重命名','名称',text=preset.name)
                    if not ok:return
                    saved=self.store.save(replace(preset,name=name),copy=key.startswith('builtin:'))
                    if saved.id!=key:replace_quick(key,saved.id)
                    if preset.id==workspace_key:apply_saved_key=saved.id
                    key=saved.id
                elif action=='copy':
                    saved=self.store.save(replace(preset,name=preset.name+' 副本'),copy=True);key=saved.id
                elif action=='update':
                    if QMessageBox.question(dialog,'保存当前参数',f'用当前工作台参数更新 {preset.name}？')!=QMessageBox.StandardButton.Yes:return
                    saved=self.store.save(replace(self.snapshot(),id=key,name=preset.name),copy=key.startswith('builtin:'))
                    if saved.id!=key:replace_quick(key,saved.id)
                    if preset.id==workspace_key:apply_saved_key=saved.id
                    key=saved.id
                elif action=='export':
                    path,_=QFileDialog.getSaveFileName(dialog,'导出自定义预设','presets.json','JSON (*.json)')
                    if not path:return
                    self.store.export_file(path)
                elif action=='import':
                    path,_=QFileDialog.getOpenFileName(dialog,'导入预设','','JSON (*.json)')
                    if not path:return
                    self.store.import_file(path)
                selected_key=key
                reload(key)
                self.refresh_quick_buttons()
            except Exception as exc:show_error(dialog,exc)
        def toggle(enabled):
            try:
                self.store.set_quick(current().id,enabled);self.refresh_quick_buttons()
            except Exception as exc:show_error(dialog,exc);sync_quick()
        quick.stateChanged.connect(lambda _:toggle(quick.isChecked()))
        combo.currentIndexChanged.connect(sync_quick)
        reload(selected_key)
        actions=QHBoxLayout()
        for label,action in [('设为默认','default'),('复制','copy'),('重命名','rename'),('更新为当前参数','update'),('删除预设','delete')]:
            button(label,lambda checked=False,a=action:execute(a),actions)
        box.addLayout(actions)
        order=QHBoxLayout()
        for label,action in [('快捷按钮左移','left'),('快捷按钮右移','right'),('从快捷栏移除','unpin')]:
            button(label,lambda checked=False,a=action:execute(a),order)
        box.addLayout(order)
        row=QHBoxLayout()
        button('导入',lambda:execute('import'),row)
        button('导出',lambda:execute('export'),row)
        button('关闭',dialog.accept,row)
        box.addLayout(row)
        dialog.exec()
        self.refresh_combo(apply_saved_key or workspace_key)
        if apply_saved_key:self.load_selected()
        else:
            self.loaded=self.store.get(workspace_key) if workspace_key else None
            self.update_preview()
        self.refresh_quick_buttons()

    def choose_output(self):
        snapshot=self.snapshot().validate()
        target=resolve_output(self.interface.video_input.text().strip(),snapshot,self.metadata())
        if snapshot.collision=='ask' and target.exists():
            path,_=QFileDialog.getSaveFileName(self,'目标已存在，请选择其他文件名',str(target),'MP4 Video (*.mp4)')
            if not path: return None,snapshot
            target=Path(path).with_suffix('.mp4')
        validate_destination(target,[self.interface.video_input.text().strip(),self.interface.music_input.text().strip()])
        if target.exists(): raise FileExistsError('目标已存在，请更换文件名或使用自动编号')
        return str(target),snapshot
