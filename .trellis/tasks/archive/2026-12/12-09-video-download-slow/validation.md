# 实现与部署验证（2026-12-16）

当前状态：主会话最终核验通过（含独立公网复验），本任务已获授权本地归档并追加journal。此前主会话二次独立核验后，已按授权精确提交/推送6fcf13b，候选验收后正式部署；正式源站及Mac公网解析+完整GET均通过。待主会话最终核验；未归档、未写journal、未发邮件、未再分派代理。以下本地检查和连接阻塞段是历史过程，最新实际状态以末尾“最终部署验收”为准。已批准需求、设计、计划和有效context清单落盘后执行task.py start；session_auto_commit:false，无启动生命周期钩子。

## 本任务文件

- app/services/telemetry.py：上下文局部Trace、单次运行中快照/终态、采样、安全片段/指纹、有界序列化、日志异常隔离。
- app/config.py、.env.example：四个独立观察阈值、正常采样、标题开关。
- app/main.py、app/api/routes.py：caller全生命周期、早期媒体拒绝摘要、内容指纹、发布caller元数据与结果处理。
- app/services/parse_service.py：caller/shared work分离、缓存/独立排队/合并等待。
- app/parser/providers.py、app/parser/client.py、app/parser/adapters.py：提供方尝试、读取/解码/normalize/probe、XHS既有移动回退；不扩native Douyin。
- app/services/media_tickets.py：内部不可变关联元数据、重复URL多角色别名、计入原子容量预算。
- app/services/media_source.py、app/api/media_routes.py：按需读取/前缀计数、源头/首块/校验、排队/读写等待、实际字节、错误/取消终态。
- tests/test_slow_telemetry.py：43项新增离线测试（含参数化，含主会话复核修正）。
- .trellis/spec/backend/logging-guidelines.md：字段/配置/边界与测试契约。
- 本任务prd.md/design.md/implement.md/implement.jsonl/check.jsonl/task.json/validation.md。

## 首版本地质量结果（后续修正最终结果见下）

使用仓库 .venv（Python3.12），全部退出0：

- .venv/bin/ruff format --check app tests scripts：59 files already formatted。
- .venv/bin/ruff check app tests scripts：All checks passed。
- .venv/bin/mypy app：Success，34 source files。
- .venv/bin/pytest -q --tb=short：539 passed in 1.58s。
- .venv/bin/python -m compileall app tests scripts：通过。
- .venv/bin/python -m json.tool docs/openapi.json > /dev/null：通过。
- git diff --check：通过（只读Git）。

测试覆盖：最终补判/单次快照/后续原因/成功恢复、运行中watcher/取消、HEAD/GET字节与关联、null/Unicode/URL/token标题、转义后4KiB和极端fallback、logger异常不改变媒体成功、无效配置、票据容量原子性/别名/复用、共享leader取消仍有follower完成及cache身份、提供方重试/媒体探测聚合、XHS desktop→mobile回退、慢send无预读和未知/领域异常终态、票据拒绝不泄露凭证。原有离线完整测试涵盖截断/未知长度/策略/签名目标/预头断开/transport背压和API契约。

## 限制与配置

无需新增密钥、SMTP、卷或依赖。默认SLOW_PARSE_SECONDS=5、SLOW_FIRST_RESPONSE_SECONDS=5、SLOW_STALL_SECONDS=10、SLOW_MEDIA_SECONDS=30、TELEMETRY_SAMPLE_RATE=0.01、TELEMETRY_TITLES=true；仅改观察，不改业务超时。部署后可单独校准；首次本地阶段尚未部署，最终部署生效配置见末尾。

单次新增JSON事件序列化后<=4096 UTF-8字节；大字段逐级删除且truncated=true，必要时固定fallback。标题可关闭，过滤不是任意手写秘密的完美识别。每HTTP最多一快照/一详细终态；原有完成日志额外保留。shared work不独立输出。日志写入异常尽力丢弃，不递归打印或改业务；同步日志阻塞/CPU阻塞仍可延迟业务和watcher，不承诺硬实时，结束时首次快照有snapshot_at_terminal=true。

headers/source_open等不是精确DNS/TCP/TLS拆分；嵌套stage耗时有重叠。回源读取受下游背压影响，send返回不是手机收取/保存完成，不能自动推断运营商/Cloudflare根因。Docker10m×3为所有stdout/stderr共享约30MB容量轮转，不承诺固定天数或最近10条。没有独立慢日志文件，没有邮件。

12月9日测速仅历史记录；本地实现阶段未重测线上，末尾另记2026-12-16实际部署验收，不将两者混为今日现状。

## 无关改动保留

开始时已有archive/2026-11/11-30-douyin-media-any-host的task/validation修改、workspace/codex的index/journal修改，以及archive/2026-12、output、research_downvid_20261206.md等未跟踪内容。本轮未回滚/修改/暂存这些文件，后续提交不得顺带纳入。

## 主会话独立复核后的两项修正

1. snapshot/summary新增reason_details：parse_total、first_response、media_total、no_progress各自记录threshold_ms、observed_ms、over_ms。比较未舍入时间后才输出整数毫秒，over_ms非负。first_response在response-start发送完成后冻结；no_progress取历史read/send最大idle，而非恢复后的当前idle。各峰值保留phase/at_ms；在运行中检查和有效进展重置前均更新，覆盖watcher晚调度。phase是观测时阶段，不代表整个间隔的根因。可选字段裁剪和fallback保留有效事件身份、原因及有界阈值证据。
2. 标题文本过滤增加有界（最多三轮）百分号/JSON斜杠/Unicode冒号斜杠表示处理，过滤http(s)/wxfile/file及其他scheme URI、编码token与Unicode控制。先过滤再解码URL空格，避免访问值变成未匹配的后缀。业务URL、传输及输入指纹来源不变。

本次产品代码范围：app/services/telemetry.py；app/services/media_source.py和app/api/media_routes.py仅将成功进展计数留在原read_wait/send_wait阶段内，以正确保存阶段证据。同步tests/test_slow_telemetry.py、logging-guidelines.md和本任务design/implement/validation/task记录；没有其他产品范围扩展。

新增18项测试：三类非默认阈值snapshot/summary超出量、独立read/send峰值恢复后保持、必要证据裁剪/fallback、晚补判、舍入边界，以及12种URL/token/控制字符形式与序列化上限。专门测试43 passed in0.47s。

最终质量检查全部退出0：
- .venv/bin/ruff format --check app tests scripts：59 files already formatted。
- .venv/bin/ruff check app tests scripts：All checks passed。
- .venv/bin/mypy app：Success，34 source files。
- .venv/bin/pytest -q --tb=short：557 passed in1.61s。
- .venv/bin/python -m compileall app tests scripts：通过。
- .venv/bin/python -m json.tool docs/openapi.json > /dev/null：通过。
- git diff --check：通过（只读）。

仍待主会话对修正独立核验；未提交、推送、部署或归档，未调用线上业务接口、未发邮件，保留无关改动。

## Git交付与部署连接阻塞（主会话二次独立核验通过后）

已按明确授权精确暂存14文件，审核staged diff/secret与合成样本边界，git diff --cached --check通过；暂存前index为空，提交后index为空。没有git add .、-a、amend/rebase/force，没有纳入本任务目录/历史样本/archive/workspace/output/research。

- commit：6fcf13b9f0864c1cd4d9b9445ce0d23988db3689
- subject：feat: add bounded backend slow-request telemetry
- git push origin main：成功，origin/main由d083d5f推进到6fcf13b（普通非强推）。
- 提交正好14文件，1235 insertions /74 deletions；无新依赖、无compose改动。

VPS连接尝试：通过Termius打开既有root主机，连接失败，画面显示Address配置实际是192.129.160.164（vps）而非纯IP，地址解析报unknown node or service。仅打开Host Details核对后关闭，没有修改保存配置，没有显示或导出保存密码。第一次在连接未建立时输入的只读核对命令未执行。

系统SSH作为已有认证路径：BatchMode=yes、StrictHostKeyChecking=yes、ConnectTimeout=8，不添加密钥/不改认证或known_hosts。首次无输出等待后有界结束；后续受本地20秒上限保护的诊断返回255，确认TCP建立且已收到远端SSH协议版本，但没有Authenticated/Entering interactive session，远端revision未返回。没有取得登录，不能声称已读取VPS状态。

因此本次没有远端git pull/build/tag/容器创建或切换、没有运行配置/旧镜像备份、没有候选/正式源站/公网原样本验收。远端commit/image/health/dirty/日志轮转/实际观察配置均未验证；请求编号与媒体字节均未产生。仅本地557项测试通过，不能替代部署验收。没有修改.env、Termius配置、另仓、Nginx/Cloudflare/网络或SMTP。正式服务未被本次操作改变，不需要本次回滚；后续成功登录后仍必须先保护旧镜像/私有运行配置，再候选验证后切正式。

当前本地dirty仅保留原有archive/2026-11/11-30-douyin-media-any-host task.json/validation.md、workspace/codex index.md/journal-1.md，以及未跟踪的本任务目录、archive/2026-12、output、research_downvid_20261206.md。产品代码与spec均已提交；没有归档/写journal。待主会话核验并处理连接阻塞。

## 已授权连接地址纠正

仅将Termius该保存主机Address从`192.129.160.164（vps）`改为`192.129.160.164`。重新打开Host Details确认All changes saved、Address为纯IP、用户名root、端口22、密码仍遮罩；没有更改Label、认证或其他配置，未显示/复制/导出/重填密码。随后仅重试一次原保存认证，连接日志确认地址解析完成、TCP连接建立，进入Starting SSH session，仍待终端认证结果。

地址纠正后的最终连接结果：Termius用原保存认证仅重试一次，始终停在Starting SSH session（地址解析与TCP建立已成功），未出现认证成功或可用shell。后续只读重新观察仍相同，有界观察后点击Close结束本次未完成连接，主机列表现显示192.129.160.164 ssh, root，纯IP修正已持久保存。没有重填/复制/显示密码、猜测密码或更改验证/代理。

另一次有界系统SSH诊断（BatchMode/StrictHostKeyChecking/ConnectTimeout，保留现有认证配置）退出255，安全错误原文：Connection to 192.129.160.164 port 22 timed out。这是SSH握手/可达性阻塞，不能据此判定保存密码错误。没有请求新权限。未取得root shell，仍未执行远端只读状态检查、拉取、备份、构建、候选或正式切换与下载验收。

最小人工操作：在Termius手动连通已纠正地址的192.129.160.164保存主机，停在可输入命令的root终端；若同样在Starting SSH session超时，先恢复该SSH连接可达性。无需提供密码给代理，也无需重复授权既定部署。连接恢复后仍按回滚保护→候选验收→正式切换流程继续。

## 用户询问连接失败原因：只读分层诊断

没有切换代理/系统网络，没有改SSH配置或验证，没有使用/更换密码，没有修改VPS。所有握手探测均本地有界；后续比较使用PreferredAuthentications=none，不试凭据。

- TCP22：271ms连接，577ms内读到SSH-2.0-OpenSSH_9.2p1 Debian-2+deb12u7；TCP443：276ms连接。
- 默认SSH、StrictHostKeyChecking=yes、ConnectTimeout6/存活检测4秒：完成版本交换、发出SSH2_MSG_KEXINIT后超时，未到认证。
- 显式经现有127.0.0.1:7890 SOCKS代理的同一SSH探测：同样在发出KEXINIT后超时。无应用代理路径不等于已排除系统TUN/透明路由，不能因此排除本机隧道。
- 单次限制到现代强算法的小协商列表、无凭据：收到对端KEXINIT，但后续仍超时；没有修改持久配置或降低主机验证。
- 仅发送SSH客户端版本的只读socket探测：2515ms内收到1136字节服务端报文，类型20（KEXINIT）。说明服务端至少间歇能推进密钥交换，不代表SSH全程健康。
- 默认算法、关闭本次探测存活检测、允许20秒建连握手并设本地25秒总上限：版本交换+发KEXINIT后到25秒仍无进展，按上限结束；排除仅4秒短观察窗口导致的表象。
- 公网/healthz：Python默认UA的无应用代理/显式HTTP代理均Cloudflare403，body error code1010，分别AMS/HKG入站。改为描述性应用UA parse-video-deployment-diagnostic/1.0后，无应用代理请求1044ms返回HTTP200及{status:ok}，CF-Ray a6abd09ccfe87c14-AMS。未修改任何Cloudflare规则。依据Cloudflare官方1010说明，这是请求客户端签名拦截，不能把它当成源站宕机或SSH故障。

结论边界：当前可复核证据是SSH在密码认证前的密钥交换阶段不稳定/停顿；不能判定密码错误，也不是VPS所有入口完全不可达。尚不能凭外部测试分清本机TUN/中间线路/服务端sshd或资源问题，包大小/算法对照仅线索不是MTU根因结论。最有区分度的下一步是用户另一路网络对照同一SSH，或从VPS供应商控制台只读查sshd日志、负载和连接情况；不建议据此直接改业务服务。既定部署仍待稳定shell，未切换正式容器。


## 最终部署验收（2026-12-16，用户恢复既有Termius会话后）

本段取代前文“连接阻塞/未部署”的当前状态。没有重新索取部署许可。纯IP纠正后仍出现过SSH KEX阶段停顿，之后用户手动重连成功；最初灰底多行粘贴/回车无执行回显，未将粘贴视为执行成功。稳定root shell后改用短命令、私有脚本分段写入、后台构建并读取退出码推进。不能仅凭这次恢复断言此前是密码或某一网络根因。

### 版本、回滚和部署范围

- 本地/远端准确commit：`6fcf13b9f0864c1cd4d9b9445ce0d23988db3689`；origin/main普通push成功，VPS从`d083d5f835fd80f9d752a4c4b0a64a2f2e7ad5cf`以`git pull --ff-only origin main`更新到该commit。
- 已提交范围仍仅批准14文件。任务目录不提交。未amend/rebase/force/reset/clean/stash，未变动其他分支。
- VPS仓库`/var/ai_project/parse_video`；正式`parse_video-api-1`、项目`parse_video`、`127.0.0.1:8000`；候选独立项目`parse_video_candidate`、容器`parse-video-candidate-6fcf13b`、`127.0.0.1:18001`。
- 先在root私有目录`/root/parse-video-deploy-6fcf13b`（实查0700）保存原docker inspect、resolved Compose、原.env和git状态；原.env/完整inspect/Compose没有打印。旧镜像先加`parser-video:rollback-6fcf13b`标签，私有rollback.json明确引用旧镜像、移除build。
- 旧镜像：`sha256:79baf494da9aaf77fcbec1744a58e1b176da2c08941a39009405fbb48583af37`。
- 新镜像：`parser-video:6fcf13b`，`sha256:c08ffeaea1fcef324cb138b7e7f2fc555b9c57602d8db4f5dda09304c58e5611`；OCI revision label为上述完整commit。docker build退出0。
- 候选首次使用私有Compose路径时相对seccomp路径解析失败，正式容器未变；改为始终指定`--project-directory /var/ai_project/parse_video`，保留原seccomp后候选healthy。没有降低安全约束。
- 候选通过后以私有production.json、原项目名执行`up -d --no-build --pull never --wait --wait-timeout 60 api`；失败分支已准备原rollback.json切回。switch.status实查`healthy`，容器镜像、revision和health再次核对。未触发回滚，未通过真实故障演练回滚。
- 原Compose仓库文件和.env不修改。正式resolved配置显式写入默认观察值；后续运维如仅用仓库Compose重建，代码默认值仍相同。保留私有部署/回滚文件以便准确复现；不能将其提交或直接cat到聊天。

### 运行配置及不变项

生效环境实查：SLOW_PARSE_SECONDS=5、SLOW_FIRST_RESPONSE_SECONDS=5、SLOW_STALL_SECONDS=10、SLOW_MEDIA_SECONDS=30、TELEMETRY_SAMPLE_RATE=0.01、TELEMETRY_TITLES=true。没有新必需env或密钥。候选仅将这四项观察阈值设为0.1秒、正常详细采样设为1；其他业务env继承原配置，没有缩业务deadline或故意限速流量。正式未继承候选阈值。

正式docker log config实查json-file，max-size=10m/max-file=3；未更改，约30MB为所有stdout/stderr共享容量，不是10条或固定天数。业务没有独立慢日志文件或邮件；私有验收日志只是这次运维证据，不是新增应用落盘日志机制。没有调用邮件或另仓上报服务。

部署前后私有inspect自动对比通过：除SLOW_/TELEMETRY_外所有业务环境完全相等；ReadonlyRootfs、Memory、MemorySwap、PidsLimit、SecurityOpt、CapDrop/CapAdd、Privileged、PortBindings、RestartPolicy、Tmpfs相等。user10001:10001、read_only=true、memory536870912、pids256、security_entries1，正式端口保持回环8000。原.env字节与备份相等。最终healthz 200/{status:ok}、Docker healthy。没有更改另仓、Nginx/Cloudflare、系统代理/网络/SSH验证或SMTP。

### 原授权抖音样本验收

所有解析refresh=true，随后读取对应响应中的视频票据完整GET；没有打印/提交返回的原始响应、票据路径/ID、签名URL或API key。仅使用此前授权样本，未扩样本。下表耗时为对应客户端monotonic观察，不能直接与ASGI内部阶段等同。

|位置|解析HTTP / ms|完整GET HTTP / ms|expected / actual bytes|MP4 ftyp|
|---|---|---|---|---|
|候选回环18001|200 / 2692|200 / 2685|41257199 / 41257199|通过|
|正式源站回环8000|200 / 2357|200 / 2226|41257199 / 41257199|通过|
|Mac公网HTTPS|200 / 2647|200 / 18947|41257199 / 41257199|通过|

请求ID（不是票据凭据）：
- 候选parse：`e8a111ce-d810-4ac0-a98e-ed804f7a51f2`；media：`bf09a0a8-77dd-453c-9139-68cd117071cd`。
- 正式源站parse：`6cd0306a-f5c1-4379-9d5e-af9e2522df94`；media：`b3f6022c-85b7-47ce-9f2e-dc9a445ce4f2`。
- Mac公网parse：`834450f3-4efc-44ad-9101-42d5a0fc53e7`；media：`9bf46971-8988-4a57-940d-ccc2a7ced546`；CF-Ray分别`a6ac0170d8a4808a-AMS`和`a6ac017e9ac1907e-AMS`。

Mac使用描述性UA `parse-video-deployment-diagnostic/1.0`，urllib ProxyHandler({})不使用应用代理；并未更改或声称排除系统TUN。先前默认Python UA的Cloudflare HTTP403/1010仍保留历史原始状态，没有改规则来消除它。本次指定UA的原样本解析/完整GET实际均200。

### 遥测验收与边界

候选日志审计通过：上述每个parse/media HTTP各恰1条slow_snapshot及1条slow_summary；匹配请求的最大JSON原始行1483 UTF-8字节，低于4096。parse/media同platform=douyin、input_fingerprint、parse_work_id、可空note_id；media.parse_request_id等于publication caller，bytes_read=bytes_sent=41257199。标题/元数据相关字段不在此复制。

候选终态reason_details准确：parse_total阈值100ms、观察2682ms、超过2582ms；first_response阈值100ms、观察545ms、超过445ms；media_total阈值100ms、观察2686ms、超过2586ms。实际进展正常，未触发no_progress；恢复/历史峰值/晚补判仍由离线测试覆盖，未在线故意制造停顿。

私有审计核对完整媒体URL、票据路径末段/签名、真实已生效API/signing keys均不在候选目标JSON日志中，且无http(s)链接；正式日志审计也通过keys/链接隐私检查、每HTTP详细事件不重复、reason_details阈值默认映射及超过量检查。正式审计时所有JSON最大1084字节，新增详细事件均<=4096。

正式源站fast success未抽中1%详细采样，保留request_complete及media_complete，后者字节41257199/outcome OK。公网媒体恰抽中正常slow_summary：reasons=[]、reason_details={}，没有slow_snapshot（正常采样不是“触发慢”）。summary准确关联公网parse caller，platform douyin、note_id=null、bytes_read/sent均41257199；media_complete duration2689ms、summary duration2691ms。公网客户端完整GET18947ms与服务端完成约2.7秒存在边界/缓冲差异，不能凭此将根因断定为源头、Cloudflare或特定网络；send完成不等于Mac/手机接收保存完成。

候选容器验收后已stop，最终inspect状态exited；私有候选证据、构建/回滚镜像及配置保留，不删除其他容器或网络。

### 交付终态与待核验

本地产品/spec已提交且index空；未提交任务目录或新增真实样本响应。无关dirty保留：archive/2026-11/11-30-douyin-media-any-host的task.json/validation.md、workspace/codex index.md/journal-1.md，以及未跟踪本任务、archive/2026-12、output、research_downvid_20261206.md。VPS原有dirty仍仅workspace/codex/index.md修改、未跟踪archive/2026-11/11-06-vps-xhs-502-evidence及workspace/codex/vps-before-douyin-deploy.md，没有本次产品dirty。

本次部署没有改产品代码，因此未无意义重复此前已独立通过的557测试/质量检查；本地文档JSON和diff检查另做。等待主会话最终核验，task仍in_progress，没有归档或写journal。


## 主会话最终独立复验与审计收尾（2026-12-16）

主会话最终核验通过：核对最终部署段、commit/task、本地dirty范围，并独立使用原授权抖音样本，不扩样本。其Mac请求使用User-Agent `parse-video-deployment-review/1.0`与ProxyHandler({})；不声明排除系统TUN，未保存原始响应或临时URL。

- health：HTTP200、{status:ok}，2977ms。
- refresh解析：HTTP200成功，2674ms，request_id `1e4fd1f4-72ba-4996-b0fb-873057091549`。
- 完整媒体GET：HTTP200，Content-Length与实际均41257199字节，ftyp通过，19266ms（主会话记录2.141MB/s），request_id `35c019be-763f-44c1-908d-90a3c347fa4c`，CF-Ray `a6ac0c323c3530ec-AMS`。
- 执行者仅在已有稳定Termius shell只读筛选以上两个request_id的安全日志字段，无重连、无落盘或改远端。实查解析request_complete：status200、duration_ms1442.38、outcome_code OK；媒体request_complete：status200、duration_ms437.4、outcome_code OK；media_complete：bytes41257199、duration_ms3157、outcome_code OK。以上内部时点与Mac完整接收耗时不同，不据此推断具体网络根因。

收尾仅当前任务：再次通过实际配置加载确认session_auto_commit=false、after_finish=[]、after_archive=[]，检查archive/add_session路径显式--no-commit可跳过Git写入。按trellis-finish-work执行task.py archive当前任务--no-commit，然后add_session.py --no-commit --commit '-'。任务状态completed，清除active current-task；本地journal仅追加本次会话，index仅增加会话行/更新管理元数据，保留既有内容。归档路径为`.trellis/tasks/archive/2026-12/12-09-video-download-slow`。本轮不改产品、不重复Git写操作或部署，不删除私有证据/回滚镜像/容器备份，不更改远端配置；当前任务与journal不stage/commit/push。准确产品commit仍为6fcf13b。
