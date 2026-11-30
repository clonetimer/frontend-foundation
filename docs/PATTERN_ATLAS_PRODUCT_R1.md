# Pattern Atlas Studio · 产品化收敛计划 R1

日期：2026-11-30。基准主干：`ee8cdc8212ffdd7fa184a14bb43d075569b74967`。
状态：P0-A 至 P0-D 累计候选已提交独立分支并建立 Draft PR #90；尚未合并 main、未发布 RC2、未取得人工签收。以 PR 当前精确 HEAD 实际门禁为准。

## 1. 产品定义与边界

沿用现有 Pattern Atlas Studio 名称，交付面向工程、科研与数据管理场景的可视化 Web 应用构建工作台。第一版以单机、受控试用为目标；不承诺公网生产、多租户云服务、任意业务接口的鉴权或 exactly-once。保持 Foundation 0.21.0 与 Studio 版本独立，禁止主动增加组件、DSL、Kernel 或 P5 参考能力。

三种产物必须明确区分：

| 产物 | 使用对象 | 内容 |
|---|---|---|
| Studio 编辑器 | 页面设计者 | 已构建的设计器、浏览器运行、项目导入导出；不含业务数据库 |
| 独立应用 ZIP | 应用使用者/管理员 | React 工程，可选七页系统管理模板与 Python/SQLite 管理服务；需要本机运行环境 |
| Foundation npm | 软件开发者 | 已冻结的工程基座，沿用原 registry 晋升流程 |

## 2. 从源码试用（尚非安装包）

需要 Node.js 22.13+（22 系列）或 24 系列，pnpm 11.7.0。先安装受支持工具，再执行：

```sh
git clone https://github.com/clonetimer/frontend-foundation.git
cd frontend-foundation
pnpm install --frozen-lockfile
pnpm dev:studio
```

打开终端给出的本地地址，访问 `/create` 开始建项目，再进入 `/studio` 编辑。重要项目主动导出 `atlas.studio.json` 备份，不把浏览器缓存当唯一副本。

候选生产编辑器包另行提供 Windows/Linux ZIP：解压后 Windows 双击 `start-studio.cmd`，Linux 执行 `bash start-studio.sh`，启动脚本在本机监听成功后尝试自动打开 `http://127.0.0.1:5188/create`，失败可按终端提示手动访问。需要受支持的 Node.js；这个包不要求 pnpm 安装源码依赖，也不包含业务后端。RC2 只有在第 5 节归档完成后才有正式候选包可下载。

## 3. 首个应用：设备记录与任务管理工作台

优先利用既有页面、列表、表单、数据源和系统管理模板，不为试点新增组件。使用合成/脱敏数据与受控的真实代表性业务后端，不使用生产数据库。

1. 创建两页：设备记录、任务记录；绑定已获授权的代表性业务 API，配置详情/表单等已有交互。
2. 添加七个系统管理页面；确认管理服务与外部业务 API 职责分离。系统管理页权限不会自动保护外部业务数据接口。
3. 导出独立 React ZIP。按 `examples/product-r1-pilot/README.md` 执行 `prepare_pilot.py`，使用专用 `start-pilot.bat` 或 `sh start-pilot.sh`（普通 `start-gui.bat` 不加载示范后端）。需要 Python 3.11+、Node/npm，首次依赖安装需联网；已构建版本只需 Python。首次设置管理员，启动应用，后续确认持久化数据及停止服务。
4. 通过本机浏览器登录，创建普通用户、分配角色，验证拒绝访问未授权页面与服务端数据接口；核查登录/操作日志。使用专用 `pilot_maintenance.py` 备份并停机恢复，验证恢复后旧会话失效。示范专用 GUI 操作仍待评估，不宣称已接入原 GUI。
5. 清理 Studio 浏览器存储后重新导入项目，再导出应用，对比页面配置与实际业务行为。测试项目文件/ZIP/日志无凭据；禁止连接生产系统或直接暴露本机服务到公网。

内置管理服务操作参考 `services/management/README.md` R4/R5。实际业务 CRUD 仍需代表性业务后端；内置管理服务不是通用业务数据库生成器。

## 4. R1 里程碑和可复核验收

| 优先级 | 任务 | 验收标准 | 状态 |
|---|---|---|---|
| P0 | RC2 持久候选交付 | 精确 main SHA；全量适用门禁；双平台编辑器 ZIP；SHA-256；新草稿预发布，不覆盖 RC1 | 工作流待评审/执行 |
| P0 | 普通用户从创建到部署 | 真实 Windows/Linux 操作；环境检查、创建、编辑、保存、导出、启动、登录、停止；记录屏幕证据及实际缺陷 | 待执行 |
| P0 | 独立应用真实业务联调 | GET/POST/PATCH/DELETE、分页、授权、并发冲突、超时/503 不确定写入处理；后端拒绝未授权、凭据不泄漏 | 待执行 |
| P0 | 系统管理和维护 | 用户角色、业务页授权、服务端授权、密码变更、审计、备份/恢复、数据一致性和重启 | 历史自动化有证据；人工试点待执行 |
| P0 | 往返与回退 | 项目导入导出、Studio 与独立应用对照、数据恢复、前一候选回退；保留证据及包 SHA | 待执行 |
| P1 | 使用体验收口 | 只修复试点发现的问题，精简入口、错误反馈和用户文档；复验 | 待执行 |
| P0 | 发布签收 | P0/P1 未解决项为零；显式人工 GO；按 Issue #29 与冻结策略完成候选/正式版流程 | HOLD |

## 5. RC2 候选归档操作（维护者）

- 累计 R1 补丁增加手工触发的 `Pattern Atlas Studio Product RC2 Archive` 工作流及本说明，改进候选编辑器启动脚本、本地服务器诊断和随包用户说明，并在 Studio RC Artifact 的 Windows/Linux 矩阵增加隔离启动合同回归；不修改既有冻结契约、RC1、管理运行时和 npm dist-tags。
- 在 feature 分支审查补丁并通过 PR 后再合并。选择当前 `main` 精确 SHA，确保 CI、Security、Storybook Pages 的门禁通过；手工在同一 main SHA 运行 Pattern Atlas Stable、FF Management Service、Pattern Atlas Studio RC Artifact、Product R1 pilot contract（仅当本次提交未自动触发时）。路径过滤跳过不能视为通过。
- `Pattern Atlas Studio RC Artifact` 必须返回可下载的 Linux/Windows 制品；若历史制品过期，重新手工运行该工作流。记录其 run ID，不使用 PR 合并测试制品。
- 在 `main` 上手工执行新归档工作流，输入上述 `studio_run_id`。它检查精确 SHA、最新同名检查成功、来源工作流与 run 状态、双平台 manifest 的 source/checkout SHA、文件完整性、P0 自动化证据；生成两个 ZIP、`SHA256SUMS` 和来源元数据。
- 只创建 `studio-v1.0.0-rc.2` 的 **draft + prerelease**。如果该版本/tag 已存在，工作流拒绝覆盖。维护者检查草稿、SHA256 和下载包，完成试用后另行决定候选公开与 Stable。若 GitHub API、制品、权限或门禁失败，则 HOLD，不使用其他 SHA 补齐。

当前已核对的历史证据（基准 SHA，不替代新补丁验收）：
- CI: https://github.com/clonetimer/frontend-foundation/actions/runs/39801481716
- Stable: https://github.com/clonetimer/frontend-foundation/actions/runs/39801481772
- Editor RC: https://github.com/clonetimer/frontend-foundation/actions/runs/39801481718
- Management: https://github.com/clonetimer/frontend-foundation/actions/runs/39801481773
- 发布阻塞与人工签收： https://github.com/clonetimer/frontend-foundation/issues/29

## 6. 停止线

保持原有 `docs/FEATURE_FREEZE_DELIVERY_HANDOFF_20261020.md` 的冻结与签收约束。只修复 P0/P1 或试点明确重现的问题。真实后端、人员签收、现行 SHA 门禁未完成时不得宣称 Stable。若需将产品宣称正式缩小至纯本地编辑器，须由维护者显式评审，不自动关闭 #29。

## 7. P0-B 启动体验验证（第二轮）

- 正式候选编辑器入口优先 `/create`；原 `/studio` 路由保留。自动打开浏览器仅发生在本机服务器成功监听后，CI/`ATLAS_STUDIO_NO_OPEN=1` 不打开。
- 缺 Node 时启动脚本提示安装；Node 版本、端口范围、端口占用、缺失完整解压文件均给出行动指引。浏览器打开失败不停止服务。
- 运行 `node --test tooling/scripts/pattern-atlas-studio-rc-launch.test.mjs`：隔离临时 Git 仓库与静态页面 fixture，无需前端依赖；测试打包、哈希、入口、真实回环 HTTP、端口冲突、参数/解压错误、无界面模式以及 Linux opener 调用和失败降级。原生产 Chromium 验收不删除或弱化。
- Linux/Node 22.16.0 本地隔离合同测试通过；真实 Studio 生产构建、Windows `.cmd` 实机、实际浏览器自动打开、真实业务接口及人工签收均需后续复验。本次不是实际 RC2 制品，不可称为产品正式交付。

## 8. P0-C/P0-D 首个示范与运行验证（第三、四轮）

- 示例 `examples/product-r1-pilot` 复用两张业务页、原系统管理模板和原管理服务，真实 SQLite 业务数据与审计使用同一事务；未修改 Foundation Kernel。仅本地、单实例、隔离数据库，读角色按页授权，业务写入仅超级管理员。普通任意字段编辑不开放，状态修改/删除要求强 ETag。
- 修复业务 API 对页面停用状态与页面注册的检查；专用备份/恢复要求设备表、任务表、外键约束和完整性，拒绝通用管理数据库恢复；准备脚本、启动入口和无数据库副作用的预检已提供。
- Linux 本地实际 WSGI/HTTP + SQLite 12/12 PASS，原管理服务三份源码 Git blob SHA 一致，静态前端为 HTTP 测试 fixture。未执行实际 Studio 生产构建、Windows 实机或真实浏览器交互；没有使用生产数据。
- `Product R1 pilot contract` 双平台新增实际 Studio 解析/导出 ZIP、独立 npm 构建、实际导出管理服务字节一致性、HTTP/备份恢复测试和无测试数据库的候选制品归档；RC2 手动归档检查增加四项 R1 精确 SHA 门禁。工作流在远程执行前不能算 PASS。
- 下一阶段只处理实际构建和浏览器操作发现的 P0/P1 问题，完成用户试用签收。正式 Stable 继续 HOLD，遵循 #29；未授权 GitHub 写入不重复积累与主线无关的功能。

## 9. P1 独立应用操作闭环（第五轮）

- 已入库前四轮累计 19 个文件，创建 [Draft PR #90](https://github.com/clonetimer/frontend-foundation/pull/90)，未合并 main。
- 源码审查发现：导出器把 `management-actions` 渲染成无记录上下文的普通 WidgetPreview，导致依赖当前表格记录的状态/角色/人员操作不可用。复用既有 StudioRecordWidget，不修改底层协议；补充设备任务及系统管理页面的生成源码断言。
- 产品专用 Chromium 验收在现有双平台独立构建任务中执行，使用实际导出并编译的 React、实际随包 Python 服务和随机临时管理员。通过真实页面完成登录、创建设备与关联任务、状态切换、关联删除冲突、按序删除、审计读取和退出；证据独立归档，不发布测试数据库或凭据。浏览器门禁尚待远程执行，不等于人工签收。

## 10. P2 视觉验收纠偏（第六轮）

- `3eb0ef18`：六条工作流 success；PR 测试合并提交 `708fcc0d60fe3da2cb4c508f471279170dfb0636` 与 HEAD 的 Git tree 同为 `4b59591929fbdc4499c8c85a31b43a2bfadddf1f`。双平台各 12 项领域/HTTP 测试、2 项导出合同、4 项真实制品 HTTP、6 项浏览器业务操作均通过。[CI 浏览器日志和证据](https://github.com/clonetimer/frontend-foundation/actions/runs/46391143953)。
- 直接下载并审查浏览器制品截图（Windows 15363716223、Linux 15364930103，SHA-256 与 GitHub digest 一致）发现两端布局严重挤压；Linux 另有缺字问题。功能绿不等于视觉合格，旧制品不作为用户试用包。
- 根因：外层 shell 与实际侧栏共用 atlas-app-sidebar 类，固定宽度 CSS 误作用于整个外层。对已构建 CSS 和对应 DOM 的离线 Chromium 最小复现，1440px 外层宽 188→1440px，表格宽 0→1208px；390px 下表格宽 346px，无文档横向溢出。这里是隔离布局合同验证，不冒充重新构建的完整应用。实际应用本地回环导航被当前执行环境浏览器策略阻止。
- 修复仅收窄侧栏 CSS 选择器；产品浏览器测试新增实际页面 desktop/mobile 尺寸门禁、截图前等待临时反馈消失、布局度量 JSON；Linux CI 安装 CJK 字体。新 HEAD 完整构建和截图复验未通过前保持 Draft/HOLD；不扩充功能，不合并或发布 RC2。

## 11. P2 第二轮截图复核（第七轮）

- `e7178af3` 六条工作流全部成功。双平台桌面 1440px shell/1252px main/1208px table；移动端实际可用视口 375px/table 331px，无文档横向溢出。Linux CJK 已正确安装；下载并核对真实截图制品摘要后确认布局和中文显示改善。[实际业务日志](https://github.com/clonetimer/frontend-foundation/actions/runs/46402077513)。
- **交付仍 HOLD**：截图中表格停用/已完成，状态开关仍然开启。修复管理状态控件，在选中、写入刷新后从同一详情接口独立 GET 核对状态及强 ETag；读取中/失败禁用状态切换，不乐观显示旧值；保持源与独立导出镜像字节一致。真实浏览器门禁新增同一选中设备连续停用、启用、停用及每次开关/表格一致性断言，任务完成后也检查开关。未修改业务接口/底层协议，不降低既有门禁。
- 由于发现真实产品缺陷，保持 Draft；当前版本仅供技术复现，不交付正式候选。待新提交完整 CI 与截图复验后进行审核，人工试用及独立真实业务集成仍按 #29 执行。
