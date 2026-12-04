# RhythmModified

Automatic audio alignment for rhythm game handcam videos, with a local music library and export presets.

## Overview

RhythmModified 是基于 [RhythmAlign](https://github.com/Daozhu1007/RhythmAlign) 的本地二开版本，面向音游手元视频制作：把嘈杂的手元原声替换为干净音轨，并与画面保持时间对齐。

它保留了上游的多证据对齐引擎和「证据不足就拒绝猜测」的安全策略，同时加入本地曲库、别名选曲、自定义预设与导出规则、视频识别等能力。上游来源与固定基线见 [RhythmAlign/UPSTREAM.md](RhythmAlign/UPSTREAM.md)，原项目 LICENSE 一并保留。

基本流程只有三步：

1. 选择手元视频；
2. 选择干净音源（可从本地曲库按曲名或别名搜索）；
3. 选择输出路径并导出。

默认视频流复制，画质无损，只重建音频。

## Download

当前正式版本为 **1.0**。可在 [Releases](https://github.com/AiNiJou1337/RhythmModified/releases/tag/1.0) 页面下载 Windows 安装包 `RhythmModified_v1.0_Setup.exe`（无需 Python；曲库与音频不随程序发布，也不在仓库内）。也可以按下方 [Run from Source](#run-from-source) 从源码运行，或使用 `RhythmAlign/RhythmModified-v1.0.iss` 自行构建安装包。

## Current Highlights

- 多证据对齐引擎：证据不足或存在歧义时明确停止，而不是导出错误结果
- 本地曲库：扫描项目内或任意位置的曲库，独立索引，支持试听、重新定位与别名搜索
- 自定义预设：保存音量、导出目录、命名规则、同名策略和画质，支持快速预设栏
- 视频识别：从视频识别曲目与成绩，人工确认后预填搜索与命名信息
- 折叠卡片工作台与 dxrating 风格谱面徽章，收起后仍显示关键状态
- 视频流复制默认无损，可选 NVENC 重编码；AAC 320 kbps 音频输出
- 配置、曲库索引、预设与缓存独立存放，不会被上游更新覆盖

## How Alignment Works

原始波形相关很容易被手机麦克风、机台喇叭、敲击声、压缩和背景噪声干扰。RhythmModified 沿用上游的做法：从频谱音乐特征生成候选偏移，再交叉验证证据。

1. **解码为分析音频**：FFmpeg 把两个输入提取为单声道 PCM。
2. **收集多类独立证据**：旋律走向、节奏起音与抗噪频谱纹理共同生成候选位置，原始波形匹配不单独决定结果。
3. **交叉验证候选**：候选需要音乐特征家族之间的一致支持，必要时在已有偏移处用多个波形窗口复核；证据必须在时间上分散，短促的敲击或音效不能单独通过。
4. **不确定时拒绝**：证据太弱、多个位置同样可能或过于集中时，明确停止并给出说明，而不是导出一个自信的错误结果。
5. **安全导出**：FFmpeg 延迟或裁剪替换音乐，按需与原声混音，写出新的 MP4。

正偏移表示替换音乐延后，负偏移表示裁剪替换音乐开头。

## Features

**Alignment**

- 多证据对齐引擎，候选位置需交叉验证
- 证据闸门：只有独立证据一致时才接受偏移
- 安全停止：不可靠、有歧义或只有短片段支持时停止导出
- 分析模式：只查看偏移，不导出视频
- 手动微调：在成功自动对齐后叠加毫秒级偏移

**Local Library**

- 项目内曲库与任意外部曲库，扫描只读取资源，索引独立保存
- 曲名、别名与版本搜索，支持试听；同曲多版本不会自动合并
- 定数浮窗与 dxrating 风格谱面徽章（STD / DX / 宴会谱）
- 新增曲目后刷新所选，全量重建用于重新解析，曲库改名或换盘后重新定位
- 移除索引不会删除音频文件

**Presets & Export**

- 预设保存音量、目录、命名规则、同名策略、视频流复制 / GPU / 码率与完成后打开目录
- 快速预设栏：可显示顺序、更新、改名与删除；内置模板可复制为可编辑副本
- 完整路径预览；默认同名自动编号，低置信度音频对齐继续拒绝执行
- 手动偏移默认只对当前视频生效，勾选「保存当前微调」才写入预设

**Recognition**

- 导入视频后手动触发识别，预填曲目与成绩信息，人工确认后生效
- 一条视频按一首歌处理，不做多曲切分
- 识别只给出候选与证据，不会静默采用

## Run from Source

打包程序不需要 Python。要从源码运行，需要：

- Windows 10 / 11
- Python 3.9+ 64 位
- PowerShell

在项目根目录执行：

```powershell
.\setup.ps1   # 创建 .venv 并安装 RhythmAlign/requirements-lock.txt
.\launch.ps1  # 启动应用
```

运行测试：

```powershell
.\.venv\Scripts\python.exe -m pytest RhythmAlign/tests -q
```

## Usage

### 准备曲库

把曲库放到项目根目录的 `MaimaiChart/`，保留「版本 / 曲名 / maidata.txt、track.mp3、bg.jpg」等内部结构。曲库不进入 Git，也不会随程序发布。

### 选曲

打开「本地曲库」→「项目内曲库」，或通过「添加曲库」选择任意位置。选择视频后点击「曲库搜索」，输入别名或曲名，查看版本与路径并试听，再点击「使用此音源」。搜索按 dxrating 网页默认「配信日新→旧」聚合；未关联网站的本地曲目排在后面。

### 预设与命名

调整混音音量和导出选项，输入模板后查看完整路径预览，点击「保存为预设」。预设管理支持复制、重命名、更新、删除、设为默认和导入导出。预设保存后点击「加入快速预设」即可加入快速栏。

命名支持变量：`{title}`、`{artist}`、`{video_stem}`、`{preset}`、`{date}`、`{time}`、`{version_folder}`、`{achievement}`、`{rank}`、`{clear_badge}`。日期为 `YYYYMMDD`，时间为 `HHmmss`，输出格式为 MP4。例如 `{video_stem}{title}` 可把 `VID20260929213629.mp4` 导出为 `VID20260929213629幽灵东京.mp4`。详见 [文件命名教程](docs/文件命名教程.md)，应用内也有「命名教程」按钮。

手动选择音频时优先使用索引标题；未索引的 track 音源读取谱面标题或曲目文件夹，其他音源使用自身文件名。

### 导出

点击「完整导出」。默认同名自动编号；原有音频对齐的低置信度拒绝机制继续生效。全量重建、重新定位和刷新所选都可在曲库管理中完成。

### 识别

导入视频后点击识别，查看识别出的曲目与成绩候选，人工确认后写入搜索与命名信息。识别结果只作为候选，未确认不会影响导出。

## Reliability Notes

RhythmModified 是固定偏移对齐器，不是通用的音画修复工具。以下情况仍可能失败：

- 参考音乐与视频中播放的版本不同；
- 视频中途被剪接，或存在变速与长期音频漂移；
- 噪声压过音乐，几乎没有可用证据；
- 歌曲的和声与节奏高度重复，存在多个同样合理的位置；
- 干净音源有不同的前奏、淡出或静音填充。

程序停止时不会编造偏移，也不会产出错误视频。可用分析模式、`diagnose_offset.py` 或手动检查后再导出。

用户配置、曲库索引、预设和在线数据缓存默认存于 `%APPDATA%/RhythmModified`，与原版 RhythmAlign 分离。自动安装上游版本已停用，避免二开功能被覆盖。默认内置当前 dxrating 格式离线快照，支持断网搜索；联网更新使用 `miruku.dxrating.net`。数据来源及许可见 `RhythmAlign/data/SOURCES.md`。兼容旧版 JSON 导入；两种数据 ID 不同，跨格式导入后需重新设置歌曲音源绑定及自定义别名。

## Project Layout

```text
.
├── RhythmAlign/            # 应用源码、测试、本地化与打包脚本
├── docs/                   # 设计文档、验收记录、截图与命名教程
├── setup.ps1               # 安装依赖
├── launch.ps1              # 启动应用
├── MaimaiChart/            # 本地曲库（不入库）
└── README.md
```

构建脚本会隔离 PATH，避免误收集其他软件的 DLL。发行目录中的 `_internal` 必须与主程序一起保留，不能只复制 EXE。

## Upstream & License

基于 [Daozhu1007/RhythmAlign](https://github.com/Daozhu1007/RhythmAlign) 二开，保留原项目的 [PolyForm Noncommercial License 1.0.0](RhythmAlign/LICENSE)：个人非商业使用免费，商业使用与盈利性分发需另行授权。

RhythmAlign 与 RhythmModified 是独立的非商业社区工具，与 lowiro 无关联，也未获其背书。曲目、角色及相关 IP 归各自权利人所有。
