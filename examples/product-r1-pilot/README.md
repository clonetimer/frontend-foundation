# R1 设备与任务管理 · 可编辑示范应用（试用候选）

基准：`ee8cdc8212ffdd7fa184a14bb43d075569b74967`。不是正式产品、不是新组件库，也不是 AAS 实际数据库。应用由 Studio 设计文件生成前端，业务专用 Python 扩展提供真实 SQLite 数据；复用导出包的认证、角色、页面权限、审计和维护。仅本机回环、独立试用库。无需新增 npm/Python 依赖。

## 用户操作（待实际 Studio 验收）

1. 启动当前 Studio 候选包（或仓库 `pnpm install --frozen-lockfile` 后 `pnpm dev:studio`），进入 `/studio`，打开项目 `equipment-task.atlas.studio.json`。保存原有项目后再导入，避免覆盖浏览器草稿。
2. 检查「设备管理」「任务管理」两页，右侧页面设置点击「添加系统管理（7 个固定页面）」。在此试用中不连接生产服务；设计器静态包没有业务 API，体验模式不能代替最终独立应用验证。
3. 导出独立 React ZIP，解压到**新目录**。从本示例目录执行 `python prepare_pilot.py "导出目录的绝对路径"`，自动安装三个业务扩展模块和两个专用启动脚本。不会覆盖已有文件或创建数据库；同一版本重复准备无副作用。不要对来源不可信的导出目录执行构建。
4. Windows 双击导出目录中的 `start-pilot.bat`，Linux 执行 `sh start-pilot.sh`。首次没有 `dist/index.html` 时安装缺失的 npm 依赖并构建（需要 Node 22.13+ 或 24、npm、Python 3.11+，首次联网）；已构建时直接启动。首次在交互终端输入管理员账号及两次密码；浏览器访问 `http://127.0.0.1:8765/`。不要使用原 `start-gui.bat`（不加载示范业务服务）。默认试用 DB 为 `management/instance/pilot-r1.sqlite3`，请勿与其他真实应用共用。无副作用预检：`python management/pilot_server.py --check-only`。
5. 管理员登记设备 `DEV-01`，新增关联此编号的任务，切换设备/任务状态，搜索和分页，查看详情。状态控件复用内置启用/停用：任务中启用对应进行中、停用对应已完成。任务删除后方能删除关联设备；删除、状态更新均要求强 ETag。只读用户在角色管理获得某一业务页面权限后可以查询该页，不能提交业务写入。当前按既有管理服务规则，仅超级管理员写入。无普通任意字段编辑，不绕过 If-Match。
6. 关闭服务、重启并验证数据保留。在线备份：`python management/pilot_maintenance.py backup --file backups/pilot.sqlite3`。停止服务后离线恢复：`python management/pilot_maintenance.py restore --file backups/pilot.sqlite3 --yes-restore`。恢复工具拒绝通用管理库、不完整业务表、无关联约束的备份和仍运行的服务；恢复前保留原数据库，恢复后需重新登录。备份含账号哈希等敏感数据，需加密存储和访问控制。示范专用 GUI 维护尚未交付，不能使用通用恢复命令替代。


## 联合验收（按证据分级，尚未执行的项目保持待验收）

| ID | 场景 | 验收条件 |
|---|---|---|
| C01 | 导入编辑 | 两页、布局、三控件和共享数据源完整保留；导入后另存 JSON，再次打开不丢配置 |
| C02 | 独立导出 | 9 个页面、管理服务及两项业务授权清单；React 构建成功 |
| C03 | 操作主流程 | 登记设备→新增关联任务→状态变更→重启→任务删除→设备删除；后端审计可查询 |
| C04 | 分页/搜索/详情 | 实际 SQL 总数、分页与查询正确；无静态假数据 |
| C05 | 授权 | 无登录 401；跨源写入、无权限页面、只读角色写入 403；撤销权限即时生效 |
| C06 | 并发/引用 | 缺失 ETag 428、旧版本 412、任务引用限制 409；失败不能显示成功 |
| C07 | 恢复 | 隔离库备份恢复；数据一致，旧会话失效 |
| C08 | 实机 | Windows 和 Linux 上分别执行 C01–C07；记录实际截图、环境、操作者、失败及复验 |

自动化命令（仓库根目录）：

```sh
python -m unittest discover -s examples/product-r1-pilot -p 'test_pilot_records.py' -v
python -m unittest discover -s examples/product-r1-pilot -p 'test_design_contract.py' -v
python -m unittest discover -s examples/product-r1-pilot -p 'test_pilot_wsgi.py' -v
python -m unittest discover -s examples/product-r1-pilot -p 'test_pilot_http.py' -v
pnpm --filter @foundation/showcase exec vitest run src/modules/pattern-atlas/tests/product-r1-pilot.test.ts
```

### 第四轮本地证据

基准主干的 `services/management/db.py`、`server.py`、`maintenance.py` 已通过原 Git blob SHA 核对（见交付包 `BASELINE.txt`）。在 Linux/Python 3.13 上执行完整 Python unittest，12/12 通过。实际启动导出目录中的专用 Python HTTP 进程；通过 REST 创建用户/角色、分配与撤销授权、执行带强 ETag 的业务操作、在线备份、停机恢复及旧会话拒绝；静态前端为明确标注的最小 HTTP fixture，并非真实 Studio React 构建。没有操作原始业务库，没有写入 GitHub。`Product R1 pilot contract` 已新增双平台真实 Studio 导出、独立 npm 构建与实际制品 HTTP 验收（尚未运行）；后续必须执行浏览器端的真实操作与人工签收。

本示例专用后端不自动集成到通用导出器、不改变原有产品默认功能；暂不承诺生产 SSO、多租户、外网服务或任意字段编辑。设计文件未保存凭据。试用应用首次管理员创建仍要求人工交互；自动化使用临时生成的测试账号，绝不作为默认凭据发布。
