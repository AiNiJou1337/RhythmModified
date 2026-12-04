<!-- updated: 2026-10-24T04:02:00+08:00 | task: v1.6.2 打包依赖与 OCR 冒烟 -->
# 接口历史

## v0 · 规划草案 · [draft]

尚未冻结；用户确认计划、建立可运行基线后，由主线程补齐类型并追加 [frozen] 版本。以下是计划接口，不是已实现 API。

| 接口 | 作用域 | 状态 | 备注 |
| --- | --- | --- | --- |
| LibraryRoot | 本地索引 | draft | library_id 稳定；root_path 可重新定位；适配器 ID 独立于根目录名称 |
| LocalTrack | 本地资源 | draft | root_id、relative_path、audio_path、jacket_path、title、artist、version_folder、variant、availability；原始值不改写 |
| CatalogSong | 外部曲库 | draft | source、source_id、catalog_version、title、artist、aliases；区分当前 dsng_ ID 和旧曲名 ID |
| SongCandidate | 搜索/识别共享 | draft | 歌曲引用、本地资源候选、匹配原因、可选分数；分数不直接宣称概率 |
| MusicSelectionService | UI 到候选服务 | draft | search(query)、select(track_id)；选择前校验实际音源存在；人工绑定优先 |
| LibraryAdapter | 扫描扩展 | draft | 识别目录、解析元数据、列出音源；只读源库，不处理在线别名 |
| CatalogProvider | 数据源适配 | draft | API 与旧快照分别校验并转换；失败保留有效缓存；版本化身份 |
| ExportPreset | 用户配置 | draft | schema_version、混音参数、输出目录、模板、冲突策略；画质/偏移偏好待确认 |
| ExportPlan | 导出任务 | draft | 最终路径与参数快照；实际写入前重新确认冲突策略；不覆写源素材 |
| RecognitionProvider | 后续识别 | draft | 输入视频/区域，输出 SongCandidate 与证据；本期仅能力状态和接口，无算法 |

共享类型拟由 domain_models.py 定义，主线程独占修改。library/ 与 catalog/ 不直接依赖 UI 或互相导入内部实现；music_selection.py 负责组合。历史记录只追加，契约变更由主线程集成时统一升版。

## v1 · [frozen] · 实施接口
共享类型见 RhythmAlign/domain_models.py，只由主线程修改。目录输入均为 str/Path。
- LibraryRepository(db_path): list_roots()->list[LibraryRoot]; add_root(path)->LibraryRoot; relocate_root(root_id,path); remove_root(root_id); list_tracks()->list[LocalTrack]; get_track(track_id)->LocalTrack|None; set_binding(song_id,track_id); get_binding(song_id)->str|None; clear_binding(song_id).
- scan_library(repository, root_id, cancel=lambda:False, progress=lambda count,message:None)->ScanReport。增量、可取消、失败不删除旧索引；实际路径仅在读出时拼接 root_path+relative_path。
- CatalogService(cache_dir, bundled_path=None): songs: list[CatalogSong]; updated_at: str; status: str; search(query,limit=50)->list[CatalogSong]; update(url=DEFAULT_URL)->bool; import_file(path); add_alias(song_id,alias)。update/import 失败保留旧数据。id 使用 dxrating: 或 legacy: 前缀。
- catalog.DEFAULT_URL 由数据适配模块维护；当前 API 与旧快照分别适配。
- LocalTrack.relative_path 为相对音频路径；audio_path/jacket_path 为可直接使用的绝对路径；id 在根目录迁移后稳定。
- 所有服务不导入 Qt，不隐式启动网络；UI 后台线程各自打开数据库连接。
- T1 写入 library/ 与 test_library_*.py；T2 写入 catalog/、data/、test_catalog_*.py；其余共享文件主线程独占。

## v1.1 · [frozen] · 兼容扩展
scan_library 增加可选 force=False；True 强制重新解析元数据。主线程批准，已通知曲库子代理，原有调用不受影响。


## v1.2 · [frozen] · 最终集成
- CatalogService 优先内置 schemaVersion=1 的 dxdata_current.json；DEFAULT_URL 为 https://miruku.dxrating.net/api/v1/dxdata，GitHub旧快照为兼容回退。legacy:/dxrating: 命名空间隔离，跨格式的人工偏好不自动迁移。
- 正式曲名全角空格是合法数据；保留原值。自定义别名单独缓存。
- SearchDialog 结束时停止延迟搜索定时器及试听，避免关闭后访问服务。
- ExportPanel 使用不可变 ExportPreset 参数快照；mix_and_export 新增 overwrite_output=True兼容参数，UI固定False并在最终发布时防止竞态覆盖。
- RecognitionProvider 仅接口，available=False的入口禁用；本期无识别算法。
- --smoke-test 验证窗口启动；--smoke-test-media 仅对临时合成资源执行依赖、选曲、导出和解码，不操作用户曲库。


## v1.3 · [frozen] · 搜索与快捷预设
- ChartInfo(id,type,difficulty,level,constant:float|None,version='',release_date='',server_ids:tuple=())：定数仅来自数据源；未知显示—。
- CatalogSong 增加 charts:tuple[ChartInfo,...]=()；新增字段均默认，旧调用兼容。
- CatalogService.search(query,limit=50) 接口保留；browse(query='',offset=0,limit=50) 返回按网页配信日新→旧分组排序的歌曲；chart详情按STD/DX与BASIC至Re:MASTER。
- CatalogService.get_song(song_id) 返回CatalogSong|None；data/current包含sheets、servers、versions，旧缓存无charts时从内置同ID快照补充。
- PresetStore.quick_ids:list[str]；quick_presets()->list[ExportPreset]；set_quick(id,enabled)、move_quick(id,direction)；编辑内置时创建自定义副本，可从快捷栏移除内置。旧文件无quick_ids时默认三个内置，显式空数组必须保留。
- T-P只写presets.py、tests/test_presets.py、docs/文件命名教程.md；T-C只写domain_models.py中ChartInfo/CatalogSong、catalog/、data/、tests/test_catalog*.py；主线程独占extended_ui.py、ui_main.py、library/、music_selection.py和其余共享文件。


## v1.4 · [frozen] · 验收后的补充契约
- LibraryRepository.list_tracks(*,check_files=True)保留默认文件校验；后台搜索使用False，选择前get_track重新验证。track_counts()按root_id聚合；find_audio(path)定向查询单个音源。
- Services.search_tracks/search_epoch通过invalidate_search()在索引变化后失效；SearchJob各自打开SQLite连接，查询token防止旧结果覆盖。
- SearchDialog.PAGE_SIZE=40；搜索关闭会中断任务、停止延迟查询和试听；主窗口退出保护涵盖后台搜索。
- ChartDetailsDialog以STD/DX/宴会及难度分别展示，难度列按内容宽度；快速栏按钮超过可用宽度时水平滚动。
- --smoke-test-search验证异步首页、网站首曲与各难度定数；所有smoke检查通过RHYTHMMODIFIED_DATA_DIR隔离状态。
- build.ps1接受可选OutputDirectory以独立构建，附文件命名教程；本次发布目录为release/RhythmModified-v1.4.0。


## v1.5 · [frozen] · 界面统一
- CollapsibleCard(title,summary='',parent=None)：content/content_layout为内容；set_expanded(bool)、is_expanded()、expandedChanged(bool)；折叠不销毁控件。
- 谱面类型图标本地打包，难度徽章采用原站配色，未知类型保留文本。
- 搜索保持40条分页及后台查询；ChartDetailsDialog.table保留原有定数读取兼容。
- 组件只依赖Qt/Fluent及本地资源，不导入ui_main；domain_models.py保持不变。


## v1.5.1 · [frozen] · 界面统一实施补充
- ui_components.paint_chart_groups / chart_groups(charts)：把图表按 type 聚合成 (chart_type,caption,difficulties元组)，宴会类型把难度叠在类型底图上，不单列徽章。
- ChartBadgeDelegate(mode='summary'|'type'|'difficulty')：单元格通过 BADGES_ROLE 读取上述分组；summary 模式超出列宽自动换行，无数据时回落默认文本绘制。
- ChartDetailsDialog(song,parent=None,jacket=None)：jacket 为可选的曲绘本机路径；table 仍为5列且第3列是定数文本，列0/1改由委托绘制图标与徽章，原有读取兼容。
- ChartBadge(key,kind='type'|'difficulty',caption='')、rounded_pixmap(source,size,radius=10)、chart_summary_text(groups) 供页面复用。
- 资源 assets/chart/{std,dx,utage,utage2p}.png 来自 dxrating（shama.dxrating.net），随 assets 目录打包，离线可用。

## v1.6 · [frozen] · 识别歌曲
- domain_models.py 升版 v2（追加不动既有类型）：RecognitionResult(video_path,title_guess,catalog_songs,candidates,achievement,track,rank,clear_badge,confidence)；识别只给候选与证据，不静默采用，最终由 UI 人工确认。
- recognition 包：video（load_image 中文路径走 PIL、top_screen_crop、find_stable_tail）、ocr（read_texts(image,engine=None) 归一 RapidOCR 返回、make_engine(rec_model_path) 换日文模型、parse_top_screen 规则提取达成率/曲目/难度）、engine（recognize(video_path,catalog,jp_model='') → dict，抽 head/tail 段帧离线识别，失败返回空）、provider（RecognitionService.recognize(video_path,jp_model) → RecognitionResult，曲名候选按匹配质量重排）。
- 曲绘匹配 jacket.py（phash/hamming/build_index/match）为辅助证据，独立 JSON 缓存不动 DB；曲名 OCR 为主路线（B类斜拍 pHash 无区分度，见计划 §8.1）。
- extended_ui：install_music_tools 启用「识别歌曲」按钮（原「规划中」占位）；RecognitionWorker 后台新开 DB/catalog 连接；RecognitionDialog 展示曲名可改、达成率/曲目只读、本地音源候选下拉，未命中可转曲库搜索；确认后设置 interface.selected_track + music_input 并刷新命名预览。
- 日文识别模型 assets/ocr/japan_PP-OCRv4_rec_mobile.onnx 随包；缺省用内置中英模型。

## v1.6.1 · [frozen] · 命名字段扩展（R6）
- export_naming.FIELDS 追加 achievement/rank/clear_badge/dx_score/result；resolve_output 的 metadata 支持上述字段（空则渲染为空串，模板 `{video_stem}{title}{result}` 无识别时干净无空括号）。
- result 为组合字段（如 `[100.9551 SSS+ FC+]`），由 UI 层（ExportPanel.metadata）从 interface.recognition_result 组合；未识别时为空串。
- ExportPanel 默认模板改为 `{video_stem}{title}{result}`，新增「+成绩」快捷按钮与命名教程说明；识别确认后存 interface.recognition_result 并刷新预览。
- dx_score 字段预留（识别结果暂未提取 DX 分数，值为空）。

## v1.6.2 · [frozen] · 打包依赖收集与 OCR 冒烟
- RhythmAlign.spec 的 hiddenimports 改为 `collect_submodules('rapidocr_onnxruntime') + ['pyclipper','shapely','six']`：rapidocr 的 ch_ppocr_v2_cls/v3_det/v3_rec 经 importlib 动态加载，其依赖逃过静态分析（已三次漏打包：pyclipper、shapely、six）；纳入子模块后依赖由分析自动收集，不再逐个补。
- 打包契约新增 runtime_checks.check_ocr()：`--smoke-test-ocr` 在无 QApplication 时执行，强制导入三个动态子模块，并用内置中英模型与随包日文模型各跑一次 detect→recognize，结果写 data_dir()/smoke-ocr.json（status/engines/sample_text），失败以断言抛出。
- check_ocr 与既有 check_search/check_media 同规格：不触碰用户曲库与设置，通过 RHYTHMMODIFIED_DATA_DIR 隔离状态。
