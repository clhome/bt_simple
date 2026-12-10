# 御风面板（`bt_simple`）全项目五维度优化与修复任务清单

> 来源：2026-12-10 全项目安全性、可靠性、稳定性、资源占用、执行效率五维度深度评估。
> 规则：按 P0 → P1 → P2 优先级逐项修复，每完成一项即打勾 `[x]`，全部完成后运行 `python testsuite/run_all.py` 及静态检查进行全量回归验证，发现问题立即修复直至全绿。

---

## P0 级（致命安全绕过 / 业务误杀 / 核心自愈失效 / 高频性能卡点）

### P0-安全
- [x] **P0-S1** 修复 `web/utils/plugin.py::callback` 任意标准库导入 RCE 与多插件 `index` 串台：校验 `script_file` 存在且在插件目录内，改用 `importlib.util.spec_from_file_location` 独立命名空间加载，禁止调用 `_` 开头私有/魔术方法。
- [x] **P0-S2** 修复 `web/utils/site.py` 多处 Nginx/OpenResty 配置注入（`setProxy` / `setRedirect` / `setSecurity` / `setIndex` / `setLimitNet`）：补齐正则 `$`/`\Z` 锚点、禁止 `;`/`{`/`}`/`\r`/`\n` 等元字符、正整数校验并补充 `checkWebConfig()` 失败回滚。
- [x] **P0-S3** 修复 `web/utils/site.py` 重定向配置 `redirect_id`/`rid` 路径穿越（`getRedirectConf` / `delRedirect` / `saveRedirectConf`）：强制 `safeSiteName()` 校验与目录边界检查。
- [x] **P0-S4** 修复 `web/static/app/logs.js::getAuditFile` 存储型 XSS：渲染审计表格单元格与纯文本日志时统一转义（`logsEsc` / `.text()`）。

### P0-可靠性与稳定性
- [x] **P0-R1** 修复 `scripts/init.d/yf.tpl` 与 `cli.sh` 误杀宿主机无关生产服务：移除对全系统僵尸父进程 `kill -9`/`kill -15` 及宽泛 `grep app:app`，改为基于 PID 文件与 `/proc/<pid>/cmdline` 校验精确匹配面板进程，先 `SIGTERM` 等待再 `SIGKILL`。
- [x] **P0-R2** 修复 `web/core/yf/__init__.py::execShell()` `shell=False` 不兼容 `list`/`tuple` 参数的问题，并修正 `panel_task.py::startPHPVersion()` 异常分支返回 `False`（杜绝 PHP 502 自愈失效并谎报成功）。
- [x] **P0-R3** 修复 `web/utils/site.py::sites` 单例共享可变请求态导致多线程建站串台与误删目录：`add()` 等路径改为局部变量或独立请求上下文传递，禁止在多线程下读写单例 `self.siteName`/`self.sitePath` 等请求态。
- [x] **P0-R4** 修复 `web/utils/task.py::removeTaskRecursion()` 误杀面板自身进程组风险：仅在确认 `pgid == pid` 且非面板自身进程组时才 `os.killpg`，移除宽泛 `ps -ef | grep <pid>` 误匹配。
- [x] **P0-R5** 修复 `web/setting.py` 端口解析 Bug：`panel_port = panel_port.strip()`（原代码漏赋值）。

### P0-资源占用与执行效率
- [x] **P0-P1** 消除 `@app.after_request` 每请求无缓存查库与磁盘 stat：`web/core/yf/net.py::panelSslState()` 加短 TTL 缓存并在 SSL 开关处显式失效；`web/thisdb/option.py::getOptionByJson()` 补齐负缓存哨兵值。
- [x] **P0-P2** 移除 `web/core/db.py::__getConn()` 本地 SQLite 连接复用时的 `SELECT 1` 探针（改为仅在连接异常时重连）。
- [x] **P0-P3** 消除高频监控接口每 3s 重复 fork shell/`lscpu`：`web/utils/system/main.py::getSystemStaticInfo()` 改为进程级长缓存并优先读 `/etc/os-release` + `platform.machine()`；`web/core/yf/system.py::getCpuType()` 与物理核数做进程级缓存（且用 `with` 关闭 fd）。
- [x] **P0-P4** 优化监控落库写放大与长周期查询内存尖峰：`web/utils/system/monitor.py::run()` 将 4 条 `INSERT` 合并为单事务并缓存 `initDBFile()` 一次性标记；`web/utils/system/query.py` 4 个 `get*ByDB()` 超过 600 行时启用等距降采样。
- [x] **P0-P5** 修复前端后台标签页空转与无 GPU 持续请求：`web/static/app/public.js` `check_login` 加入 `yfVisible()` 检测；`web/static/app/index.js` `getGpuInfo()` 首次返回 `status: false` 后熔断后续轮询。
- [x] **P0-P6** 修复 `web/utils/file.py::getDirSizeByBash()` 超时三连阻塞（8~10s+）：第一次 `timeout` 触发后直接快速返回，不再顺序重试 `du` 和全量 `os.walk`。

---

## P1 级（高危安全/插件加固 / 守护与事务可靠性 / 内存与首屏优化）

### P1-安全与插件
- [x] **P1-S1** 修复 `web/core/yf/__init__.py::getClientIp()` XFF 信任边界与取值方向：仅信任回环或显式配置的受信任反代，按跳数从右向左取真实客户端 IP。
- [x] **P1-S2** 修复 `web/utils/urlguard.py::is_public_ip()` 遗漏 RFC 6598 共享地址段 `100.64.0.0/10`（阿里云元数据 `100.100.100.200`）；为 `plugins/data_query/common_db.py::testConnection()` 增加云元数据地址黑名单拦截。
- [x] **P1-S3** 修复 `web/admin/__init__.py::requestCheck()` 开启 `BASIC_AUTH_OPEN` 时提前 `return` 跳过全局 CSRF 校验的问题。
- [x] **P1-S4** 修复 `web/utils/file.py` 压缩/解压命令选项注入（参数前加 `--`）、`unzip` 逗号多文件逐项 `safePath` 校验，以及 `os.walk` 递归赋权跳过 `os.path.islink`。
- [x] **P1-S5** 修复 `web/static/app/files.js::getRecycleBin` 回收站渲染未转义 XSS。
- [x] **P1-S6** 修复 `web/utils/plugin.py` `protectPlist` 缺逗号导致 `memcached`/`mongodb` 保护失效的问题，并在 `inputZipApi` 复核。
- [x] **P1-S7** 清理数据库与 OpenResty 插件命令行明文密码暴露：`plugins/mysql/index.py`（含 L2672 `print` 泄露）、`plugins/mariadb/index.py`、`plugins/openresty/index.py`、`plugins/postgresql/index.py` 改用环境变量或 stdin 管道传密。

### P1-可靠性与稳定性
- [x] **P1-R1** 加固 `panel_task.py` 守护进程可靠性：注册 `SIGTERM`/`SIGINT` 优雅退出处理器（清理锁文件与子进程）、主线程定期检查 `t_watchdog`/`t_heavy` 存活（异常即自愈/退出）、修复 `Event.wait()` 唤醒丢失竞态与多线程 `preexec_fn=os.setsid` 改用 `start_new_session=True`、剥离通道 1 中的慢速网络巡检。
- [x] **P1-R2** 加固 `web/core/db.py::Sql` 事务与异常处理：写操作异常自动 `rollback()` 并重置查询状态 `__close()`，修复 `__getConn()` 失败后静默伪装为空集与 `_table_fields_cache` 跨库同名表串列；修复 `web/thisdb/init.py::reinstallPanelData()` MD5 读取路径错误。
- [x] **P1-R3** 加固 `web/utils/ssh/ssh_terminal.py` 与 `web/admin/__init__.py` WebSSH 会话管理：注册 `@socketio.on('disconnect')` 实时回收、按 `sid` 隔离会话对象（修复多会话覆盖 `Transport` 泄漏）、`connectBySocket` 通道设置 `setblocking(0)`、`heartbeat` 设 `daemon=True` 并加异常捕获与强制 `close()`、修复拼写与未定义方法缺陷。
- [x] **P1-R4** 修复 `plugins/data_query/` 数据库连接泄漏：`sql_mysql.py`、`common_db.py`、`nosql_mongodb.py` 统一在 `finally` 中关闭连接。
- [x] **P1-R5** 加固 `deploy.sh::deploy_code()` 升级原子性：增加磁盘剩余空间预检，改用同盘暂存目录准备后再切换，避免中途断电/满盘砖机。

### P1-资源占用与执行效率
- [x] **P1-P1** 生产启动移出 `web/admin/__init__.py` 中全量加载 6 语种 JSON 的 `assert_no_html_in_translations` 扫描（立省 15~25MB 常驻内存，保留于测试套件中校验）。
- [x] **P1-P2** 优化前端首屏与静态目录整洁：移除 `web/templates/default/index.html` 不必要的 `site.js` 加载；清理 `web/static/app/index.js.bak`、`site.js.bak` 冗余备份文件；优化 `web/utils/plugin.py` 插件状态缓存刷新冷却防抖与 `autoCachePluginStatus` 复用 `checkStatusQuick()`。

---

## P2 级（纵深防御 / 边界容错 / 细节治理）

- [x] **P2-1** 修复 `web/core/yf/validate.py` 4 处白名单正则（`_DB_NAME_RE`/`_SIGN_RE`/`_SYNC_USER_RE`/`_IDENTIFIER_RE`）改用 `fullmatch()` 防末尾换行符绕过；修复 `web/core/yf/shell.py` `checkBinExist`/`createLinuxUser`/`buildSoftLink` 未转义拼接及 `setOwn()` 传参错误；修复 `web/utils/crontab.py` 4 处日志读删校验 `data['echo']`；`web/admin/plugins/__init__.py::/plugins/file` 改用 `realpath` + `with open()`。
- [x] **P2-2** 补齐无超时阻塞与 FD 泄漏：`panel_tools.py` 3 处 `subprocess.run`、插件 `docker/pull_task.py`、`data_query/sql_postgresql.py`、`op_waf/t/index.py` 补 `timeout`；修复 `web/admin/system/system.py` 测速日志文件 FD 泄漏与僵尸回收、`web/core/yf/shell.py::isOpenPort()`、`web/core/yf/fileio.py::getFileMd5()`、`web/core/orm.py::SimpleMySQLPool` 锁外建连与异常回滚。
- [x] **P2-3** 修复容器与配置细节：`web/core/resources.py` `CACHE_THRESHOLD` 语义修正与 `describe()` 索引 bug、`web/setting.py` 移除无用 `cpu_info` 并用 cgroup 修正线程数、`web/utils/system/monitor.py::getDiskInfo()` 容器空值兼容、`docker/entrypoint.sh` 修正日志路径与 `SIGTERM` 优雅退出、`web/core/yf/__init__.py::writeFile()` 临时文件名加入线程 ID 防碰撞。
- [x] **P2-4** 修复 `web/utils/file.py::getDirList()` 接入 `scan_limit` 截断与复用 `DirEntry.stat()` 减少重复 stat、`web/utils/site.py` / `web/admin/site/site.py` 非 `ssl_days` 排序按页读配置、`web/admin/system/system.py::get_panel_resources()` 消除 100ms 同步阻塞、`plugins/clean/clean_executor.py` 改用 `nginx.pid` 替代 `pkill -USR1 -f nginx`、`plugins/yufeng_systemd/index.py` 改用 `replace(..., 1)`。

---

## 最终全面验收

- [x] **V1** 运行全量静态检查与完整测试门禁（`python testsuite/run_all.py`），逐一修复任何失败项直至退出码为 0。
- [x] **V2** 检查 `git status` / `git diff`，确认无遗留临时文件、编码统一 UTF-8 无 BOM + LF 换行，更新全部任务勾选状态。
