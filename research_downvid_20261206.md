# DownVid 引入调研

调研日期：2026-12-06。以 v1.14.0 发布源码为主要依据；“已验证”指文档与实现核对，未安装运行、未实测站点成功率或性能。

## 1. 一句话结论

DownVid 是以 yt-dlp、FFmpeg 为核心的跨平台桌面下载工具，价值在于降低下载与依赖管理门槛；建议**小范围试点**，用于有授权内容的人工下载，暂不作为关键业务采集底座。

## 2. 项目事实卡

| 项目 | 核对结果 |
| --- | --- |
| 名称／类型 | DownVid；本地桌面应用，另有源码级 CLI 入口，并非主要面向嵌入的库 |
| License | 项目本体 MIT，须保留版权与许可声明；外部工具单独核验。[LICENSE](https://github.com/Downvid/downvid/blob/v1.14.0/LICENSE) |
| 当前技术栈 | Go 1.27.3、Wails 2.16、Svelte 5、TypeScript、Tailwind 4；仓库 Electron/Vue 标签已不能代表当前版本。[Go 依赖](https://github.com/Downvid/downvid/blob/v1.14.0/app/go.mod)、[前端依赖](https://github.com/Downvid/downvid/blob/v1.14.0/app/frontend/package.json) |
| 部署 | macOS Universal、Windows x64、Linux x64；运行依赖复用本机或应用内下载。[发布包](https://github.com/Downvid/downvid/releases/tag/v1.14.0)、[安装说明](https://github.com/Downvid/downvid/blob/main/docs/installation.md) |
| 版本／日期 | 最新公开 Release 为 v1.14.0，2026-12-05。[Changelog](https://github.com/Downvid/downvid/blob/v1.14.0/CHANGELOG.md) |
| 维护状态 | 近期连续发布，处于活跃迭代期；安全政策注明个人项目、仅维护最新版本，响应目标不构成承诺。[Releases](https://github.com/Downvid/downvid/releases)、[安全政策](https://github.com/Downvid/downvid/blob/v1.14.0/SECURITY.md) |

## 3. 核心作用

解决“知道视频链接，但不熟悉命令行、格式组合与下载依赖”的问题。目标用户是内容运营、研究人员及个人用户；典型用途是授权素材归档、教学视频离线保存、提取音频和已有字幕。其产品价值主要是把成熟下载工具组织成可操作的界面。[README](https://github.com/Downvid/downvid#readme)

## 4. 核心机制

工作流为：**链接输入 → 插件或平台解析／yt-dlp → 选择格式、音轨、字幕 → 下载与合并 → 保存历史**。

- `parse` 调用 yt-dlp 获取 JSON，归一化格式并缓存；抖音另有本机 Chrome/Edge 临时会话兜底。[解析实现](https://github.com/Downvid/downvid/blob/v1.14.0/app/internal/parse/parse.go)、[浏览器兜底](https://github.com/Downvid/downvid/blob/v1.14.0/app/internal/parse/douyin_browser.go)
- `download` 组装 yt-dlp 参数，由 FFmpeg 处理音视频合并或音频转换；支持选择 aria2。平台 CDN 直链另走 Go `fetch` 下载器。[参数实现](https://github.com/Downvid/downvid/blob/v1.14.0/app/internal/download/ytdlp_args.go)、[直链实现](https://github.com/Downvid/downvid/blob/v1.14.0/app/internal/fetch/direct.go)
- 插件返回元数据和直链，下载仍由宿主执行；网络权限由 manifest 声明。[插件协议](https://github.com/Downvid/downvid/blob/v1.14.0/docs/dev/plugins.md)

## 5. 能力与证据

| 能力 | 证据与边界 | 状态 |
| --- | --- | --- |
| 多站点解析与清晰度选择 | 解析代码实际调用 yt-dlp，并整理 formats；不等于 README 所列站点今天全部可用。[代码](https://github.com/Downvid/downvid/blob/v1.14.0/app/internal/parse/parse.go) | 已验证实现；站点覆盖待验证 |
| 音轨、音频与字幕下载 | 有格式选择、MP3 提取、人工／自动字幕参数；自动字幕来自平台，并非本地语音识别。[代码](https://github.com/Downvid/downvid/blob/v1.14.0/app/internal/download/ytdlp_args.go) | 已验证实现 |
| 并发与断点续传 | yt-dlp 使用 continue／aria2 参数；Go 直链下载检查 Range，以 part 文件记录进度，不支持分段时降级。[代码](https://github.com/Downvid/downvid/blob/v1.14.0/app/internal/fetch/direct.go) | 已验证机制；加速收益待验证 |
| 队列、重试与历史 | 前端含队列调度、暂停恢复、任务持久化及历史操作。[状态实现](https://github.com/Downvid/downvid/blob/v1.14.0/app/frontend/src/lib/store.svelte.ts) | 已验证实现 |
| 第三方解析插件 | 有宿主调用与数据转换，配置调用超时和网络权限；不代表插件已通过完整安全审计。[宿主接入](https://github.com/Downvid/downvid/blob/v1.14.0/app/plugins.go) | 已验证实现 |
| 抖音短链解析 | v1.14.0 声称修复，源码存在浏览器兜底；仍受本机浏览器、网络和平台验证影响。[发布说明](https://github.com/Downvid/downvid/releases/tag/v1.14.0) | 已验证修复路径；实际成功率待验证 |

**“全网无水印”不能作为引入承诺。** 根据下载与合并实现，合理推断其价值是获取平台可提供的媒体流；没有证据证明它能普遍消除视频画面中已经烧录的水印，也不能据此认定能绕过 DRM。

## 6. 价值判断

**最值得用：** 非技术用户经常人工保存少量至中等数量的授权内容，需要格式选择、暂停恢复和历史查询。合理推断可减少命令行培训和工具配置成本，但尚无量化收益数据。

**不适合：** 要求稳定 SLA、大规模无人值守采集、统一权限审计，或依赖付费／DRM 内容下载的场景。CLI 虽已存在，但尚不随 Release 分发；文档还明确桌面端与 CLI 并发写历史可能互相覆盖。[CLI 文档](https://github.com/Downvid/downvid/blob/v1.14.0/docs/cli.md)

## 7. 对比与风险

| 方案 | 与 DownVid 的取舍 |
| --- | --- |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | 直接提供 CLI、Python 嵌入方式及丰富参数，更适合脚本和流水线。DownVid 的优势是操作界面与依赖管理；通用站点能力仍依赖上游。 |
| [Parabolic](https://github.com/NickvisionApps/Parabolic) | 同属 yt-dlp 图形前端，支持格式、并发和字幕，提供 Linux Flatpak 等安装方式。DownVid 可重点评估中文工作流与插件路径；未做同机对照，不能宣称更快、更稳定。 |

- **License／内容合规：** MIT 不覆盖外部工具与素材权利。若再分发，应按实际二进制核验依赖许可；例如 FFmpeg 会因构建选项适用 LGPL 或 GPL。[FFmpeg 官方许可](https://ffmpeg.org/legal.html)
- **安全／供应链：** 本地处理减少经过自建云端的环节，但浏览器 Cookie 快照、第三方插件、运行依赖及自更新仍需管理。macOS 未做商业代码签名与公证，企业终端准入需先验证。[安全政策](https://github.com/Downvid/downvid/blob/v1.14.0/SECURITY.md)
- **维护／运维：** 仅最新版本获安全修复，意味着需持续升级与回归。旧版曾有抖音 Cookie 故障；v1.14.0 声称修复相关路径，不能将旧 Issue 直接认定为新版仍然失败。[Issue #104](https://github.com/Downvid/downvid/issues/104)、[修复说明](https://github.com/Downvid/downvid/releases/tag/v1.14.0)
- **集成／锁定：** 普通媒体文件易迁移，供应商锁定较低；插件协议与应用状态属于项目特定接口。CLI 并发历史限制增加自动化集成成本。[CLI 文档](https://github.com/Downvid/downvid/blob/v1.14.0/docs/cli.md)
- **文档一致性：** 故障文档仍含 AppImage、旧系统要求及“抖音无法解析”等旧说明，与新版 README／Release 不一致，部署时应以版本源码和实际包验证。[故障文档](https://github.com/Downvid/downvid/blob/v1.14.0/docs/troubleshooting.md)

## 8. 引入建议

**结论分级：小范围试点。** 前置条件是明确素材授权、允许安装本地工具，并有人负责依赖升级与站点故障处理。

建议选 2—3 个实际目标平台、20—30 条授权链接，覆盖短链、登录内容、分离音视频及字幕；验证安装、文件完整性、暂停／重启恢复、Cookie 清理与升级。试点先只使用内置能力；插件按需要单独审核。以解析／下载成功率、人工处理时间和失败恢复情况决定是否扩大。

信息缺口：未安装执行、未进行跨系统端到端下载与性能测试；未验证全部发布包、插件安全和企业终端策略。GitHub API 本次返回 403，贡献者集中度与完整活动统计未核验。现有代码和发布物足以支持试点判断，尚不足以支持规模化生产承诺。
