# RhythmModified 开发约定

- 默认中文交流；源曲库只读，不移动、重命名或修改谱面和音源。
- 应用源码在 RhythmAlign/；MaimaiChart/ 是用户资源，禁止提交、打包或清理。
- .context/task.md / progress.md / interfaces.md 记录状态；接口历史只追加，修改头部时间需取系统 UTC+08:00 时间。
- domain_models.py 是冻结共享类型；接口升版由主线程统一处理。
- PyQt6 + PyQt6-Fluent-Widgets；不引入 PyQt5，不改变现有音频对齐决策。
- 测试从 RhythmAlign/ 运行父目录 .venv/Scripts/python.exe -m pytest；测试配置必须隔离用户状态。
- 在功能分支开发，验收后本地集成；未获授权不向 GitHub 推送。当前基线为源码快照，见 UPSTREAM.md。
- 启动使用根目录 launch.ps1；发行目录 release/ 不进入 Git。
- 独立代理仅写分配目录，禁止修改共享 UI/接口或自行提交 Git。
