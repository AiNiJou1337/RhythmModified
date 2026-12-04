<!-- updated: 2026-12-24T02:21:23+08:00 | task: 1.0正式版发布 -->
# 当前任务
Goal：视频导入后手动触发识别曲目（曲名OCR为主+曲绘辅助）与成绩（达成率/DX分数/评级/FC·AP标识），确认后按「原文件名+曲名+成绩」预填命名。
Deliverable：v1.6.0源码、独立程序、识别确认界面、验收记录。
Constraints：曲库只读；离线OCR随包；一条视频一首歌；识别失败走人工不猜；接口升版由主线程统一；对齐与导出决策不变。
完成状态：2026-12-24 以最新 v1.6 代码为正式版重命名为 1.0（单提交 + tag 1.0），README 按上游风格重写，GitHub Release 已上传 1.0 安装包；v1.4/v1.5/v1.6 旧发行包已清理。

| id | deps | files | outputs | acceptance | owner | status |
| --- | --- | --- | --- | --- | --- | --- |
| R0 | 无 | tools/sample_frames.py、tools/make_labels.py、recognition/fixtures/ | 头尾分段抽帧工具+标注骨架+验收集 | B类49视频抽帧完成；曲名映射48/48 | 主线程 | done |
| R1 | R0 | recognition/video.py | 抽帧/上屏条带定位/稳定帧 | load_image/top_screen_crop/find_stable_tail；上屏在顶部22%条带 | 主线程 | done |
| R2 | R1 | recognition/jacket.py | 曲绘pHash索引+匹配 | 端到端验证失败（B类斜拍无区分度），降级辅助证据；catalog联网更新 | 主线程 | done |
| R3 | R1 | recognition/ocr.py | 曲名OCR+检索排序 | 端到端粗评25/48（英文全中、日文弱）；日文模型接入 | 主线程 | done |
| R4 | R1 | recognition/engine.py | 达成率/曲目序号解析 | 达成率42/48；DX/评级标识 A类待补 | 主线程 | done |
| R5 | R2-R4 | domain_models v2、recognition/provider.py、extended_ui.py | RecognitionService+确认UI+识别按钮 | 接口入interfaces.md；字段可改；可回退手动搜索 | 主线程 | done |
| R6 | R5 | export_naming.py、extended_ui.py | 命名模板扩展 | {achievement}/{rank}/{clear_badge}/{dx_score}/{result}可用；默认模板 {video_stem}{title}{result} | 主线程 | done |
| R7 | R6 | tests、docs、release | v1.6→1.0 正式版发布 | 198 项测试通过；1.0 重新打包+安装包；GitHub 单提交 + tag 1.0 + Release 安装包 | 主线程 | done |

关键事实：A类（正在处理/2025年，含结算画面：评级/FC·AP/DX可识别）；B类（已编辑手元，49个主数据源，游玩录像：头部曲目卡片+上屏实时达成率/DX，评级与FC·AP画面不存在需人工补）。曲绘pHash对B类斜拍无效，曲名OCR为主路线。
已确认决策：单视频单曲；DX分数进命名；命名沿用「原文件名+曲名+成绩」；离线OCR随包；手动触发。样本量：无需训练集，仅验收集滚动补充。
计划文档：docs/v1.6-识别歌曲-开发计划.md（草案v2，A/B结构§2、决策§9、路线修正§8.1）。
ready：无；in_progress：无；blocked：无。
