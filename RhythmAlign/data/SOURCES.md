# dxrating 数据来源

- 上游项目：https://github.com/gekichumai/dxrating
- 许可：MIT，完整原文见 DXRATING-LICENSE.txt。歌曲音源和曲绘不包含在本数据交付中。
- 本地整理时间：2026-10-10T01:01:47+08:00。

## 当前格式：dxdata_current.json

来源：https://miruku.dxrating.net/api/v1/dxdata 。2026-10-10T00:59:00+08:00 下载并验证 schemaVersion=1，1799 首歌曲，7388 张谱面，2017 条别名。上游 updatedAt=2026-10-09T13:00:12.544721673+00:00。
保留歌曲 ID、曲名、作者、searchAcronyms、aliases、servers、versions，以及每张谱面的 ID、type、difficulty、level、internalLevelValue、multiverInternalLevelValue、version、releaseDate、serverIds；移除曲绘、音符统计与标签数据。定数读取最新版本 multiverInternalLevelValue 的有效覆盖值，否则取 internalLevelValue；null/未知保持未知，等级文本不转换为定数。曲名全角空格保留原值。
SHA-256：e3aee005bf6479ab3746f05e0c4375ddadffabd92f0fdf007af039633fff1cfe。

网页默认排序依据公开源码 apps/web/src/components/sheet/SheetSortFilter.tsx、apps/web/src/pages/sheetSorting.ts、packages/maimai-domain/src/song-catalog.ts（https://github.com/gekichumai/dxrating ，本次核对 main Git tree 301fed158b621b060de2e3460f544fd7634959f7）：配信日降序；同日歌曲按曲库原始位置倒序；缺日期使用该版本最晚已知谱面配信日，再回退版本配信日。歌曲展示以其最新谱面日期聚合，所有难度同组。上游当前搜索实现没有 serverIds/regions 过滤；本工具同样保留全部地域谱面，server_ids 仅表达数据源可用区服，不将日语 locale 当作过滤条件。

## 兼容格式：dxdata.json

来源：packages/dxdata/dxdata.json，固定 commit 301fed158b621b060de2e3460f544fd7634959f7，Git blob 4a4ca38a710bcdbfcd9740d8db9d3a4aa10c5cc2。
上游 updateTime=2026-10-07T08:00:13.286825778+00:00；1799 首歌曲，songId 为旧版标题身份。
SHA-256：8e9ab5a567f40c32a90bc3a0817ed5083101b4725e8878d402f51fdb8de3a0a2。

应用优先加载当前快照；在线更新通过当前 API，失败可使用 GitHub 兼容数据，全部失败保留有效缓存。两种 ID 命名空间隔离，跨格式更新后的人工绑定与自定义别名不会自动迁移，应重新绑定。
