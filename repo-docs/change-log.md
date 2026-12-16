# 指南变更记录

## 2026-12-16：中央文档站登记新仓库名并迁移 slug

- 触发：GitHub 仓库改名为 `astrbot_plugin_resource_watch` 后，中央文档仓 `cybernova-docs` 的 `projects` 清单仍登记旧 slug/repository，导致中央发布工作流在来源可见性校验处报 `unexpected source visibility: CyberNova2333/astrbot-resource-monitor` 并阻塞所有来源仓库的发布回执；来源仓库固定的中央工作流 SHA 也早于新项目登记，通知任务读线上清单时因旧登记表缺新项目而持续重试失败。
- 中央修复（`cybernova-docs` 提交 `c61d02a`）：`projects.json` 登记 `astrbot_plugin_resource_watch`；契约 `SLUG` 允许下划线（AstrBot 插件仓名约定）；新增显式一次性 slug 迁移（读取已发布旧清单/旧来源指针时等价转换，不批准旧 slug 新上传）；`snapshots.json` 移除旧 slug 种子条目；补测并通过 40 项单测、8 项 JS 测试与 `--validate-only`。
- 本仓同步：`docs-pages.yml` 的中央复用工作流固定 SHA 更新到 `c61d02a`；文档站公开路径随中央 slug 规则改为 `https://docs.cbnv.me/astrbot_plugin_resource_watch/`（README 双语、ASSETS_LICENSES、meta.json、demo 链接与 `tools/build_public_demo.py`、对应演示测试同步）；回放演示域名 `astrbot-resource-monitor.cbnv.me` 保持不变。
- 验证：文档站构建、演示构建测试、地址守卫、分支卫生、compileall、单元测试与 repo-docs 校验通过；其余来源仓库的中央工作流固定 SHA 随后统一更新以恢复发布回执。

Synced through a8e2c73f25eda95f225f1778cf6ee207df849d39（文档站迁移随后续提交落地）

## 2026-12-16：新增发版 Release 工作流（按输入自动同步版本）

- 触发：插件市场（官方源与社区源）会扫描仓库的 GitHub Release 作为版本来源，CI 需要提供统一发版入口；用户要求手动触发时以 Action 输入框的版本号为准，任何合法语义化版本一律放行。
- 变更：新增 `.github/workflows/release.yml`——push `v*` 标签或在分支（main）上手动触发；手动输入版本（`1.0.1` / `v1.0.1`，支持预发布后缀）与仓库内 `metadata.yaml` 的 `version`、`main.py` `@register` 版本参数不一致时，工作流以 `github-actions[bot]` 账号提交一次版本同步并推回当前分支，再以该提交打标签 `v<version>`、打包并发布 GitHub Release；发布前检查复用地址守卫/离线测试/compileall；`git archive` 仅打包受跟踪文件为 `astrbot_plugin_resource_watch-<version>.zip` 并校验 ≤16MB、必备文件（metadata/main/requirements/schema/LICENSE/licenses）以及包内 `metadata.yaml` 与 `main.py @register` 版本与输入一致；附 `SHA256SUMS.txt`。已用于其它提交的标签版本不允许复用；标签触发不改写已推送标签（要求标签与提交内版本一致）。
- 文档：`CONTRIBUTING.md` §五 更新 CI 与发版说明（更正旧的 pytest 描述为 unittest，补上 aiohttp 连接层回归，记录发版机器人提交例外）；`AGENTS.md` 分支与提交一节登记该例外。
- 验证：YAML 解析与脚本语法检查通过；手动触发 `1.0.1` 实测：机器人提交 `9155cad` 自动把 `metadata.yaml`/`main.py` 升为 `1.0.1` 并推送、标签 `v1.0.1` 指向该提交、GitHub Release `v1.0.1` 已发布（zip 953,984 字节 + `SHA256SUMS.txt`，包内版本校验通过）；源仓库元数据核验 `version: "1.0.1"`；地址守卫、分支卫生、compileall、测试、docs-site 构建与 repo-docs 校验通过。
- 补充：后续机器人提交信息补上 `Co-authored-by: github-actions[bot]` trailer 以通过 pre-push 提交信息判据；`1.0.1` 那次机器人提交已在 GitHub 落地且当时缺该 trailer，同步镜像时使用钩子文档化逃生口 `SKIP_MSG_HOOK=1` 放行，再经 dual_push 重放并校验签名。

Synced through 55008e5bd6f45dce8f2ab46d3db4daf6886c5651（发版工作流更新随后续提交落地）

## 2026-12-16：默认状态目录改为 AstrBot 插件数据目录

- 触发：官方源审核拒绝——`watch/config.py` 的 `runtime.state_dir` 默认值为 `"data"`，状态写在 `data/watch-state.json`，未落在 `data/plugin_data/astrbot_plugin_resource_watch/` 下，不符合 AstrBot 插件数据目录约定，影响用户数据迁移与审计。
- 变更：`watch/config.py` 新增单源常量 `DEFAULT_STATE_DIR = "data/plugin_data/astrbot_plugin_resource_watch"`，`RuntimeConfig.state_dir` 与解析默认值同改此路径（`state_path` 随之变为 `data/plugin_data/astrbot_plugin_resource_watch/watch-state.json`，`store.save_text` 会自动创建多级目录）；用户显式配置的 `state_dir` 仍优先。`_conf_schema.json` 的默认值与提示、`config.example.json`、docs-site 中英配置矩阵、repo-docs 投递页同步更新；`tests/test_config.py` 断言新的默认目录与状态文件路径。
- 类似问题排查：插件运行期唯一写盘点是 `<state_dir>/watch-state.json`（`store.save_text`/`load_json`），无其它越界落盘（`RESOURCE_WATCH_CONFIG` 只读、无日志文件/临时文件落盘）；`data/plugin_data` 目录由写盘时自动创建；文档站域名/路径不受影响。已有的旧默认部署升级后若未显式配置 `state_dir`，状态文件位置随默认值迁移（旧 `data/watch-state.json` 可手动移入新目录或显式配置旧路径）。
- 验证：地址守卫、分支卫生、compileall、docs-site 测试与构建、repo-docs 校验通过；单元测试全绿。

Synced through 6b405323ff739c7f6d3efd5d1fb364895fb3dd73（状态目录变更随后续提交落地）

## 2026-12-16：版本号升为 1.0.0

- 触发：插件市场提交反馈——`0.1.0` 版本号已使用过（平台要求版本号不可复用，即使旧版本已删除或撤回），建议直接改为 `1.0.0`。
- 变更：`metadata.yaml` 的 `version` 与 `main.py` `@register` 的版本参数同步改为 `1.0.0`（其余文件无版本号引用）。
- 验证：地址守卫、分支卫生、compileall 与 296 项单元测试通过。

Synced through eb28691326d2233472728fd1f5c41b0811c285d6（版本号变更随后续提交落地）

## 2026-12-16：GitHub 仓库改名为 astrbot_plugin_resource_watch

- 触发：第三方插件市场源（社区 Astrhub）要求插件仓库名以 `astrbot_plugin_` 开头；官方市场不要求仓库名前缀（只认 `metadata.yaml` 的 `name`，已是 `astrbot_plugin_resource_watch`），已提交的官方审核不受影响——GitHub 对旧仓库 URL 做 301 重定向，旧地址的克隆、归档与网页访问继续可用。
- 变更：GitHub 仓库 `CyberNova2333/astrbot-resource-monitor` 改名为 `CyberNova2333/astrbot_plugin_resource_watch`；同步 `metadata.yaml`、`meta.json`（`repository`，`slug` 保持不变）、`README.md`/`README.en.md` 克隆命令、`docs-site/.vitepress/config.mts` GitHub 链接、`tools/build_public_demo.py` 与 `ASSETS_LICENSES.md` 的仓库地址及 PR 模板标签；文档站域名与 `/astrbot-resource-monitor/` 路径（`astrbot-resource-monitor.cbnv.me`）不变。
- 验证：地址守卫、分支卫生、compileall、docs-site 测试与构建、repo-docs 校验通过；单元测试全绿；旧仓库 URL `git ls-remote` 经重定向可用。

Synced through cd41f2fd58409c1a729eb6a98fac0edff9e4ef47（改名同步随后续提交落地）

## 2026-12-16：第五轮复审确认——混合分组 @全体 边界与过时表述收口

- 触发：第五轮循环审查验证第四轮 2 个提交全部通过，确认 1 项必须修复（`repo-docs/modules/sources-and-degraded.md:17` 仍写「config.example.json 仍含旧示例键」，与已对齐的样例矛盾）及分组边界观察（同组「升级 fire 先到 + 新目标首次 fire」时只看 head 会漏掉首次 P0 @全体）与测试计数陈旧。
- 修复：`render_group` 的 at_all 改为「组内存在任一非 escalated 的 fire」而非只看 head——升级重报不 @、同组有新首次 P0 仍 @；补混合分组回归（升级项先到 + 同组首次 P0）。清掉最后一处旧例键过时表述，测试计数统一为 296（docs-site 中英首页/架构页、repo-docs 走查与质量页）；repo-docs change-log 登记本轮。
- 验证：296 项单元测试全绿（系统 Python 5 项跳过；`.venv` 含 aiohttp 0 跳过）；地址守卫、分支卫生、compileall、docs-site 构建、repo-docs 校验通过。

Synced through 67a363c5a5ead6a652996b20986c4e54b24c237e（本轮修复随后续提交落地）

## 2026-12-16：第四轮复审确认——升级重报不 @全体 与文档残留收口

- 触发：第四轮循环审查验证第三轮 3 个修复提交全部通过，确认 1 项必须修复（`at_all_on_p0` 文档称「升级重报不 @」而 P2→P0 升级的 kind="fire" 通知仍会被 `render_group` 放行 @全体——与 render 注释「只有首次报才 @ 全体」的契约不符）及若干文档残留。
- 修复：`Notification` 增加 `escalated` 标记（state.py 升级路径置位），`render_group` 的 at_all 条件排除升级 fire——首次 P0 fire 仍 @全体，升级重报与提醒不 @；补回归钉住「P2→P0 升级不 @、新目标首次 P0 仍 @」。附带两项小修：慢轮 `guarded` 兜底的 TLS 标签改为与 `probe_tls_expiry` 同格式（`:443` 归一、IPv6 方括号），使异常路径结果也能被退役清理匹配；确认通知落盘失败的回滚按原索引插回条目（不再挪到队尾改变投递顺序）。
- 文档残留清理：架构页 `allow_sessions` 旧表述、中英架构页与 repo-docs 的「样例旧例键」过时提示、repo-docs 两处 QQ 官方「@全体改为文本说明」表述改为「省略提及组件不补文字」、英文契约页补 manifest 顶层映射与安全文件名说明。
- 验证：296 项单元测试全绿（系统 Python 5 项跳过）；地址守卫、分支卫生、compileall、docs-site 构建、repo-docs 校验通过。

Synced through 87622289b81e424fc1ca9aadf924686197292975（本轮修复随后续提交落地）

## 2026-12-16：第三轮复审修复——TLS 退役清理、落盘契约与文档对齐

- 触发：第三轮循环审查确认 6 项问题（TLS 端点退役残留、编码异常契约回归、并发落盘乱序、静态源上游行误导、确认后磁盘空条目、映射去空格冲突）与 6 项文档建议；同时用真实 AstrBot 源码核实两项"未坐实"（`PlatformMetadata.support_proactive_message` 存在且默认 True、`MessageChain.message()` 返回 `self`）均无需改动。
- 修复：`_sync_targets` 退役清理补齐 TLS 端点——结果行按 `(host, port)` 标签清、状态条目 `证书有效期|<标签>` 与 ticker `tls|host|port` 同清，仍被其它线路引用的共享端点保留；`store.save_text` 捕获 `ValueError`（含孤立代理字符的 `UnicodeEncodeError`），恢复「保存失败返回错误串」契约，`render.safe` 的 `INVISIBLE` 补代理字符段；落盘加写者闸 + 序号（`_write_gate`/`_write_seq`/`_written_seq`，同步与 `to_thread` 路径共用），迟到的旧快照直接跳过不再回退新状态；`_notify` 对 `unknown` 的配置源（静态 mirrors 无上游单点）不再渲染「上游配置源：同样失败」；`_confirm_notification` 先移除空条目再落盘（失败回滚），确认最后接收者后磁盘不再残留空 `remaining` 条目；`_packages_from_lines` 映射写法在去空格归一同键不同值时同样报错。
- 文档对齐：`notify.at_all_on_p0` 语义改为「首次 fire 的 P0 @全体（含单条 P0 检查），提醒/升级重报不 @，QQ 官方省略全体提及组件」（schema hint、metadata help、中英配置页）；`allow_sessions` 改为「额外放行命令、仍受管理员/冷却约束」；README 中英删除已过时的旧例键提示；docs-site 契约页修正 `parse_online_config`、`manifest.json` 顶层映射说明（不支持 `files` 包装）与 `_drain_recoveries` 符号；repo-docs 提示页同步；`_sync_targets` 注释说明停用线路保留状态是有意行为。
- 验证：295 项单元测试全绿（系统 Python 5 项因缺 aiohttp 跳过；`.venv` 含 aiohttp 全过 0 跳过）；地址守卫、分支卫生、compileall、docs-site 构建、repo-docs 校验通过；新增 5 条回归钉住本轮修复。

Synced through 98566c10ad9d56391aa1757c66da8ac216b95109（本轮修复随后续提交落地）

## 2026-12-16：第二轮复审修复与市场身份定名

- 触发：第二轮复审（复审五个修复提交本身）确认 1 项高危新引入缺陷、3 项修复自身缺陷与若干观察项；同期按用户决定把市场身份（plugin_id 的 `author`）定为 `CyberNova2333`（首次发布前定名，之后保持稳定）。
- 高危修复：`Mirror.url_for` 的非法文件名校验在 `probe_chunk` 处位于 try 块外——敌意或异形清单条目名（`evil?x=1`、Windows 风格 `dir\x`）会逃逸异常把 `run_cycle` 每轮带崩、游标钉死同一块、告警全盲。现 `FileEntry.is_valid` 统一调用 `is_safe_file_name`，坏条目在清单解析期进入 `skipped`（清单探针响亮报「坏条目被跳过」），`probe_chunk` 的 `url_for` 也收进 try 作纵深防御。
- 修复自身缺陷：`CommandGate.refund` 原弹 `_last[action]` 而 `mark` 记在 `"heavy"` 键——退款从未生效，现同口径并在超时路径真正退还冷却；`token-helper.cpp` 的 SPDX 第二行缺 `//` 前缀打断文档直编译流程（g++ -fsyntax-only 已复验通过）；`last_results` 合并写的两处早退路径也统一走 `_merge_results`，并在换址退休时清掉退役线路的旧结果行；`_slow_round` 残留的未 await 死协程列表已删（消除 RuntimeWarning）。
- 落盘竞态：`to_thread(self._persist)` 原把 `snapshot()` 也已移出事件循环——工作线程遍历 `rotation.seen`/`state.entries` 时事件循环并发改写会偶发 RuntimeError。拆为「事件循环线程完成一致快照+JSON 编码（`_payload_text`/`_persist_async`）→ 工作线程只做 `store.save_text` 写盘+fsync」，并把 mkstemp 的 0600 权限归一为 0644；`_queue_messages` 增异步变体供后台轮使用。`_packages_from_lines` 映射写法拒绝空包名（与行格式统一）。
- 复验：系统 Python 290 项（5 项因缺 aiohttp 跳过）、含 aiohttp 的 `.venv` 290 项全过 0 跳过；`-W error::RuntimeWarning` 下无警告；地址守卫、分支卫生、compileall 通过；新增敌意条目名/退役覆盖保留/refund 三条回归钉住本轮修复。上轮记录的「慢轮先记账后判废窗口」与「大清单性能面」经复审判定为非必须修（低频有界、上限已拆掉最大放大器），保留为已知观察项。
- 市场身份：`metadata.yaml` 与 `main.py` 的 `@register` 作者同步为 `CyberNova2333`，plugin_id 为 `CyberNova2333/astrbot_plugin_resource_watch`；其余市场字段与 §11 自查已于上一轮就绪。

Synced through 7e990812567872d172fe550371ba21fe3113ee5e（本轮修复随后续系列提交落地）

## 2026-12-16：三路循环审查第一轮——安全、并发与许可一致性修复

- 触发：三个独立审查（安全 / 并发与性能 / 新旧代码交互与许可合规）共确认 17 项问题。本轮全部修复并补回归测试（276 → 287 项）。
- 安全面：远端 `client.version`（版本闸门）与本地 `notify.prefix` 现统一过 `safe()` 清洗（原为渲染层唯二未清洗的出群字段，可被伪造告警/CQ 码注入）；`INVISIBLE` 补 `‌`/`؜` 等 bidi 控制字符；`validate_entry_url` 加载期拒绝 userinfo（原为加载成功、探测期一条永远查不完的 P0）；`user_agent`/`state_dir` 加载期拒绝控制字符与 `..` 段；`store.load_json` 补 `RecursionError`（深嵌套损坏状态原来会让插件起不来，违背「坏了就当没有」契约），落盘改用同目录独占临时文件（不再跟随预置软链）；热更包声明尺寸加绝对上限（8 GiB，超出判「版本文件不可信」，封死敌意版本 json 借 2^63 声明把带宽钉满的路径）；`Mirror.url_for` 拒绝 `..`/`?`/`#`/控制字符文件名；SSRF 边界显式拒绝 CGNAT/基准/IETF 指派段（不依赖 stdlib 分类位，未打 CVE-2024-4032 补丁的解释器上原会放行 CGNAT），地址守卫同步登记这些策略常量并补正负例回归。
- 并发与资源：后台慢任务派发补 `_slow_lock` 对称检查（手动慢轮进行中不再双跑慢周期）；同实例二次 `initialize` 重建停止位（terminate→initialize 路径不再「日志报已启动、循环首轮即退」）；`terminate` 有界等待在途命令轮；快轮 `last_results` 改按 key 合并（慢周期结果不再从状态一览里消失）；换址线路只退休自己的覆盖（`Rotation.retire_mirrors`，不再整体清零其余线路的 7 天窗口）；坏包失败重试头两次保持基准节奏、其后指数退避封顶慢周期（恢复确认不受退避拖慢）；清单/慢轮 gather 逐任务隔离（单线路意外异常不再废掉整轮）；慢轮进状态机时取当前时刻（长 digest 不再推迟恢复/提醒时钟）；投递失败按会话指数退避（首次失败仍走基础节奏）；热路径落盘移出事件循环（`to_thread`）；快周期按目标时刻推进（轮耗时不再拉长实际节律）。
- 配置一致性：删除 `alert.mute_command_admin_only` 死开关（真实闸门一直是 `command.privileged_admin_only`，schema 提示与样例已对齐）；`config.example.json` 的 alert 段改用运行时实际读取的三个键名；`packages` 行格式与映射对象在面板扁平写法与本地 JSON `source` 对象**统一接受**（原先对象写法一报错、空列表一静默通过，两路径行为相反）；新增「packages 键必须已在 version_files 声明」的加载期交叉校验（配错对原先会静默跳过整包核对）。
- 许可完整性：`guardrails/` 全部 33 个第一方脚本与 docs-site 第一方主题代码补 `SPDX-License-Identifier: LGPL-3.0-only` 头；ASSETS_LICENSES 覆盖范围补登 `guardrails/` 与主题代码、修正幻影文件索引；README 与 ASSETS 补「迁移不溯及既往」表述（2026-12-15 前的提交仍按当时 AGPL-3.0 及附加条款有效）；仓库内测试计数口径同步（252 → 287）。
- 验证：地址守卫、分支卫生、`compileall`、docs-site 构建、repo-docs 校验全部通过；287 项单元测试（5 项因系统缺 aiohttp 跳过）全绿。守卫/hooks 的 `git fetch` 补 `--` 终结符防远端分支名注入。

Synced through b965c0bcdc37a304c2160712be07f9082c23cfe5（本轮修复随后续系列提交落地）

## 2026-12-15：面板补齐静态镜像模式的版本包映射

- 触发：真实 AstrBot 功能实测发现，`mirrors`（静态线路表）模式下 `_conf_schema.json` 没有 `packages` 字段——AstrBot 面板只能表达字符串列表，手加进配置文件的映射也会被宿主按 schema 归一化剥掉，「热更包整包核对」在纯面板配置的静态模式下不可达（入口模式由远端文档 `watch.packages` 声明、本地 JSON `source` 对象两条替代路径不受影响）。
- 变更：`_conf_schema.json` 新增 `packages` 行格式字段（一行一条「版本文件=包名」，如 `version.json=hotfix.txt`，仿 `mirrors` 的行格式）；`watch/config.py` 新增 `_packages_from_lines` 解析器接入面板分支——看不懂的行、空键值、同名不同包一律 `ConfigError` 不猜，格式错误与其它面板输入一样按既有规则回退本地配置文件；对象映射写法继续兼容。
- 验证：新增单元测试覆盖行格式→映射、行/映射两写法等价、空列表、以及七种非法输入的拒绝；docs-site 中英配置页（填写方式、参数矩阵、FAQ Q5）同步改为行格式说明。真实 AstrBot v4.30.4 容器按面板路径填行后，整包核对按预期执行（详见随后的提交说明）。
- 范围：`watch/` 判据层与探针逻辑未改动；入口模式的远端声明路径与本地 JSON 路径行为不变。

Synced through 54628e354ee89185c8df3e6be0b5ca94c52187fe（本次补齐随后续 feat 提交落地）

## 2026-12-15：修复真实 AstrBot 安装时的依赖冲突

- 触发：维护者在真实 AstrBot 上安装本插件时安装失败。用官方 Docker 镜像复现：AstrBot（v4.30.4）在安装时做依赖预检查，宿主环境 aiohttp 低于 `requirements.txt` 旧下限 `>=3.14.5` 时（真实部署常见 3.12.x），版本不匹配被判定为缺失依赖并触发 pip 安装，随后与 AstrBot 核心依赖保护（`aiohttp==3.12.15`）冲突，报 `DependencyConflictError: aiohttp>=3.14.5 vs (constraint) aiohttp==3.12.15`，安装被拒绝；官方容器内 pip 亦实测无法访问 files.pythonhosted.org。
- 变更：`requirements.txt` 下限降为 `aiohttp>=3.8`（代码实际使用的 API 面：`ClientTimeout` / `TCPConnector(resolver=)` / `DummyCookieJar` / `DefaultResolver`，均为 3.8 稳定接口）。插件加载进 AstrBot 宿主同进程，本来就只能在宿主自带并自行管理的 aiohttp 上运行；插件安装时不应强推升级宿主共享依赖。旧版 aiohttp 的响应解析与连接池缺陷由插件自身护栏防住：逐跳重定向校验、单块缓冲硬上限、逐请求超时与内容哈希校验；独立跑判据层时仍建议自选较新 aiohttp。
- 验证：v4.30.4 容器把已安装 aiohttp 元数据改为 3.12.15 模拟真实宿主——旧下限包上传安装复现 `DependencyConflictError` 失败；修复包安装返回成功，日志显示依赖满足跳过 pip，插件加载并按配置启动巡检。v3.5.19 与 v4.3.1 镜像安装亦通过；本机地址守卫、分支卫生、`compileall` 与 274 项单元测试（5 项因系统 Python 缺 aiohttp 跳过）全部通过。README 双语徽章、docs-site 中英首页与 ASSETS_LICENSES 依赖条目同步改为 `>=3.8`。
- 范围：未修改 `watch/` 判据层与 `main.py` 逻辑；安装后未配置入口地址时的 `配置不可用` 错误级日志为既定设计（防“绿着骗人”），不属于安装故障。

Synced through c0122d981d01bb9c02589f8f07a317ce5042fda1（本次修复在随后的 fix 提交落地）

## 2026-12-15：迁移第一方源码许可证至 LGPL-3.0-only

- 变更：将根目录 `LICENSE` 替换为标准 GNU Lesser General Public License v3.0（`LGPL-3.0-only`）完整原文，并在 `licenses/GPL-3.0.txt` 保存所引用的完整 GNU GPLv3 原文；移除原 AGPLv3 附加条款与实施指南（`LICENSE-ADDITIONAL_TERMS-zh-CN.md`、`LICENSE-ADDITIONAL_TERMS-en.md`、`IMPLEMENTATION-GUIDE.zh-en.md`）。
- 边界与说明：更新 `meta.json`、`README.md`、`README.en.md`、`CONTRIBUTING.md`、`AGENTS.md`、`ASSETS_LICENSES.md`、`.github/pull_request_template.md`、`.github/scripts/sync_assets_licenses.py`、`tools/build_public_demo.py`、`repo-docs/modules/public-replay.md`、`tools/check-no-endpoints.py`、`tests/test_guardrail_regressions.py` 及仓内全部源码/工具/测试/前端脚本 SPDX 头，明确本插件源码独立采用 `LGPL-3.0-only`，加载进 `AstrBot`（`AGPL-3.0`）宿主同进程提供服务时运行组合体仍须遵守 `AstrBot` 的 `AGPL-3.0` 义务，并保留 `docs-site/` 原创文档（`CC BY-SA 4.0`）及字体/前端库（`SIL OFL 1.1` / `MIT`）各自原有许可。
- 说明：保留 `ASSETS_LICENSES.md` 中 `## 一、`、`### 1.1`、`### 1.2`、`## 二、` 与 `### 文档独立许可记录 / Documentation licensing record` 结构供自动化同步与文档快照校验；业务 `watch/` 与 `main.py` 运行逻辑未修改。

Synced through e59600212268c0c7ce3a1ee517e77ec564a50835

## 2026-12-04 01:39 CST：新增真实 Python 固定情景回放与旧文档兼容

- 新增[公开离线回放](modules/public-replay.md)：构建期实际调用现有 probes / AlertState / render，原创 40 字节样例生成 4 场景、21 步；浏览器仅在本页回放，明确不实时监控、不发送通知。业务 `watch/`、`main.py`、运行依赖与原 docs snapshot 工作流没有修改。
- 完整产物包含精确源码回执、逐文件字节与 SHA-256、5 份原始许可/署名、17 条已知文档路径迁移；正式导出拒绝脏树，manual main Pages 在原检查、完整产物与真实浏览器验收后部署。元数据与双语 README 同步回放/中央文档入口。
- 文档主题修复明确 URL 优先、真实 base 与中立根偏好范围，语言菜单保留 query/hash、原路由 veto/reject 和单次 history；13 项语言行为回归在旧版 12 失败 / 1 通过，修复后全部通过并接入 docs:build；本机真实 base 下 10 组语言与桌面/手机菜单来回测试通过，query/hash、单次 history 与后退均核实。未扩修改第三方启动脚本或存储层。
- 已执行：完整 Python 266 项（261 通过、5 项因系统 Python 缺 aiohttp 跳过），包含新增 13 项回放/无网络/产物负向回归；语法检查、地址守卫通过。分支检查首次受 GnuTLS -110 阻断，保留原日志后仅使用设备既有代理重验通过（远端只有 main）。初次 diff check 发现被修改日期行的空格，已局部修正。
- 已执行真实 Edge 7 场景：桌面、390/320 手机、横屏、暗色、中英无 JavaScript；逐步对照全部固定结果，播放/暂停/重置/语言/输入展开通过，无横向溢出、页面错误、响应摘要差异或外部请求。首版截图暴露控制栏与时间线 display 被通用显隐规则覆盖，已最小修复，v3 复验及截图通过；无 JavaScript 时所有操作控件隐藏，21 步正文可读。
- 正常 pre-push 首次把 SVG 的公开 W3C 命名空间误报为部署地址，未推送或跳过钩子。按守卫原有“协议与规范”范围补齐标准主机，并将文本 `.svg` 纳入工作树扫描；标准命名空间正例、同一 SVG 的陌生 href 与伪后缀负例覆盖边界。旧实现稳定红灯后，原守卫回归 30/30 通过，完整工作树和实际未推送提交扫描均通过；其他 URL、凭据与提交历史检查未改变。
- 范围：本条记录发布前本机验证；真实公网、GitHub CI 与中央新快照尚待发布后核对。原真实宿主、DNS/TLS、通知送达、实体设备与持久化部署验收范围不由回放代替。

Synced through 7f4276c4399b6a430d7569398521c06d990961ff

## 2026-12-03：补审 HTML 架构图与项目元数据

- 触发：补齐前轮正文审查未覆盖的生成 HTML，采用 `foreground patch`；本节只涉及图示、生成源和项目元数据。
- 内容校准：将主机性能采集及运行时端点过滤图改为只读资源线路检查：当前依据、内容探针、告警状态机、JSON 持久化和待发通知。区分仓库维护脚本、HTTP 运行层与消息 submitted/确认状态。
- 可维护来源：新增 `docs-site/diagrams/architecture.json` 保存项目节点、连线、详情及源码定位；使用 `python3 docs-site/scripts/render-architecture.py` 更新图示，`--check` 检查同步。保留原 HTML 中所有第三方脚本与样式的原始字节。
- 元数据：核对定位、能力与标签，将正式文档及架构图链接指向 `docs.cbnv.me`；保留项目体验入口，不设置重定向。远端仓库简介与标签由统一维护步骤另行处理，本节不宣称已同步。
- 已执行验证：生成器 --check、SVG 解析、节点和连线端点校验通过；独立临时页面在已有浏览器中逐一验证全部节点详情和路径探查，无页面脚本错误。 图示验证不代替业务全量测试、真实上游联调或设备验收。
- 交付边界：2026-12-03 本地整理后，于 2026-12-15 与 `github/main`（`f18d45d`）最新基线合流并并入守卫全文本扫描与 SVG 命名空间校验。

Synced through f18d45d4f0c7340050abb8b4fbe7a87066ecfa22

## 2026-11-15 20:50 CST：全面重置文档体系并升级 Standard 源码指南

- 触发：全工作区文档重置，彻底清除此前面向主机性能监控的模板幻觉文本，并将分散在旧版 `docs/PROBES.md` 中的全部技术事实并入 `docs-site/` 与 `repo-docs/` 后移除冗余散页。
- 扩展为 Standard 包：新增 4 篇概念模块（[配置源、分层与过期降级](modules/sources-and-degraded.md)、[十项探针判据、多数共识与分块轮转](modules/probes-and-rotation.md)、[告警抑制窗口、持久化队列与人工确认](modules/alert-state-and-delivery.md)、[目标校验、响应上限与命令闸门](modules/security-and-gates.md)）及[术语表](glossary.md)，同步更新主入口、真实运行主流程、代码地图与两份审计记录。
- 纠偏与补充：依据 `main.py`、`watch/` 源码、`_conf_schema.json`、`config.example.json` 与 `tests/` 全部 20 个测试文件，补全 10 项探针全表、两级抑制键、7 天轮转覆盖、`PublicResolver` / `64 MiB` / `render.safe()` 防护边界，以及 `config.example.json` 与运行期告警键名差异说明。
- 验证：本轮运行 `validate_repo_docs.py`（Standard 模式）、`python3 tools/check-no-endpoints.py --verbose`、`python3 -m unittest discover -s tests -t . -v`、`python3 -m compileall -q tools watch main.py` 及 VitePress 站点构建。

Synced through 8777215a96373c8b67299a0ce8955469b905f37b

## 2026-10-29 22:00 CST：文档站迁移为 VitePress 默认主题

按维护任务统一切换站点工具链至 VitePress 1.6.4 默认主题并补充锁文件守卫检验；早期构建与审计基线保留作历史参照（原 Lite 范围已由本轮 Standard 重置覆盖）。
