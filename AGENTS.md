# 御风面板（`bt_simple`）工程开发与 AI Agent 协作规范

> **生效原则**：本文件为本仓库的最高开发准则。所有新增功能、缺陷修复、重构与插件开发在动工前**必须**首先阅读并严格遵守本规范，提交前必须通过全部门禁检查（Exit Code 0）。

---

## 一、架构基线与基本红线

1. **开发与部署环境**：本地多在 Windows 11 开发，最终部署于主流 Linux 发行版（Debian/Ubuntu/RHEL/CentOS/容器环境）。
   - 严禁硬编码反斜杠 `\` 路径，必须使用 `os.path.join` 或 POSIX `/` 路径语义；文件名、模块导入、URL 严格区分大小写。
   - **编码与换行**：所有源码、配置、Shell 脚本与语言包文件**强制 UTF-8（无 BOM）+ LF 换行**；禁止在终端用 `>` / `>>` 生成文件。
   - **目录洁净**：临时排查脚本、实验数据一律放在根目录 `test/`（已被 `.gitignore` 忽略），严禁在 `web/static/` 等生产目录残留 `.bak` / 调试文件。
2. **运行时模型**：
   - Web 服务默认 `gunicorn` 单 Worker（`workers=1`）+ `gthread`（按 `web/core/resources.py` cgroup 修正后的 CPU 自适应 2~8 线程）+ `simple-websocket`；后台守护进程为独立进程 `panel_task.py`。
   - 必须兼顾低配机器（`1C512M`）与高配机器（`32C64G`），所有并发度、缓存容量、分页/扫描上限均优先复用 `web/core/resources.py`。
3. **代码质量棘轮（`scripts/verify_code_quality.py`，只减不增）**：
   - **禁止裸 `except:`**，必须明确捕获 `Exception as _e` 或具体异常类。
   - **禁止静默 `except ...: pass`**（`silent_except` 基线为 `0`），所有容错捕获必须至少记录 `_log.debug(...)` 或 `yf.writeFileLog(...)`。
   - **禁止在 `web/` 生产代码中新增 `print()`**（必须使用 `logging`）。
   - **禁止新增 `os.system()`、`os.popen()`、`eval()`、`exec()`**。

---

## 二、高安全性开发规范

### 1. 命令执行与配置防注入
- **优先无 Shell 执行**：新代码执行外部命令**必须**优先使用 `yf.safeExecShell([argv...], timeout=...)` 或 `yf.execShell([argv...], shell=False, timeout=...)`；严禁将用户输入直接拼接进字符串命令（遵守 `scripts/shell_concat_baseline*.txt` 棘轮）。
- **防选项注入（Option Injection）**：调用 `tar`、`zip`、`unzip`、`gunzip`、`du`、`7z`、`rar` 等工具时，文件参数前必须加 `--`（或对以 `-` 开头的相对路径加 `./` 前缀）。
- **Nginx / OpenResty 配置防注入**：写入 `vhost`、`proxy`、`redirect`、`security`、`index`、`limit_net` 的参数必须走严格白名单，禁止 `;`、`{`、`}`、`\r`、`\n`、引号、反引号与空白；URL 使用 `urllib.parse.urlparse` 校验 `scheme in ('http', 'https')`；写配置后若 OpenResty 已安装须执行 `yf.checkWebConfig()`，失败立即回滚。
- **白名单正则**：一律使用 `.fullmatch()`（或 `\Z` 锚点），**严禁使用 `$` + `.match()`**（防止末尾 `\n` 绕过）。

### 2. 路径安全与归档防护
- **路径穿越与软链逃逸**：凡由外部入参拼接文件路径（含 `redirect_id`、`proxy_id`、`echo`、插件静态文件 `/plugins/file` 等），必须先过白名单（如 `safeSiteName` / `_cron_safe_name`），再用 `os.path.realpath()` 校验真实路径严格位于目标目录内。
- **递归赋权**：`os.walk(..., followlinks=False)` 中执行 `chmod`/`chown` 必须显式跳过 `os.path.islink(p)`。
- **压缩包解压**：必须先经过 `safeArchiveCheck`（fail-closed）阻断 ZipSlip / TarSlip 与软链逃逸；多文件逗号分隔参数必须逐项校验 `safePath()`。

### 3. 认证、会话、CSRF 与 SSRF
- **鉴权覆盖**：所有管理与写接口必须标注 `@panel_login_required`；任何 `before_request` 前置检查（如 Basic Auth）不得提前 `return` 导致跳过后续全局 CSRF 校验。
- **客户端 IP 识别**：`yf.getClientIp()` 仅信任可信反代来源，优先 `X-Real-IP`，解析 `X-Forwarded-For` 时必须**从右向左**取真实客户端 IP，防止客户端伪造左侧 IP 绕过限流与 API IP 白名单。
- **SSRF 防护**：所有服务端出站探测（`urlguard.py`、`data_query` 等）必须拦截私网、回环、链路本地（`169.254.169.254`）、RFC 6598 共享地址段（`100.64.0.0/10`，含阿里云元数据 `100.100.100.200`）及 IPv4-mapped IPv6。
- **密码与敏感凭据**：
  - 口令与数据加密坚持 fail-closed（缺少 `bcrypt`/`cryptography` 直接报错，严禁降级明文）。
  - **严禁将密码拼入命令行参数**（`ps aux` 本地可见）或打印到日志/stdout；MySQL/MariaDB 统一通过 `MYSQL_PWD` 环境变量传密，`sudo -S` / `psql` 统一通过 `subprocess.run(..., input=..., shell=False)` 的 stdin 管道传密。

### 4. 前端安全（XSS 防护）
- 凡将后端数据、系统日志、文件名、回收站条目渲染到 DOM 时，**禁止直接拼接进 `.html()` 或内联 `onclick="..."`**，必须使用 HTML/JS 属性全量转义（`& < > " '` 与 `\`）或使用 `.text()` 赋值；内联 JSON 注入 `<script>` 时必须转义 `<` 为 `\u003c`。

### 5. 插件反射与沙箱边界
- `plugin.callback()` 必须先校验 `<plugin_dir>/<name>/<script>.py` 真实存在且 `realpath` 在插件目录内，采用 `importlib.util.spec_from_file_location` 配合独立模块名加载，**严禁直接复用顶层 `sys.modules[script]`**，并禁止调用 `_` 开头私有/魔术方法。
- 官方核心插件受保护名单（`protectPlist`）变更时必须在 `updateZip` 与 `inputZipApi` 双入口同步校验。

---

## 三、高可靠性与高稳定性规范

1. **原子落盘**：重要配置与状态文件必须通过 `yf.writeFile()` 原子写入（临时文件含 `pid + thread_id + 时间戳` → `flush` → `fsync` → `os.replace` → 非空校验），关键路径显式传 `must=True`。
2. **SQLite 并发与事务**：
   - **严禁启用 SQLite WAL 模式或 `mmap_size`**（多进程备份/替换会触发 `-shm` 截断导致 SIGBUS 静默崩溃），统一采用 `journal_mode=DELETE` + `synchronous=NORMAL` + `busy_timeout=30000`。
   - `core.db.Sql` 写操作异常必须执行 `rollback()` 并调用 `__close()` 清理残留查询条件；全局元信息缓存 key 必须包含数据库文件路径，防跨库同名表串列。
3. **多线程并发安全**：
   - 单例服务类（如 `sites`、`ssh_terminal`）**严禁将请求态挂在 `self.*` 属性上**，请求上下文必须使用局部变量或按 `sid` 隔离的字典管理。
   - 多线程进程中派生子进程**禁止使用 `preexec_fn=os.setsid`**（可能导致死锁），必须使用 `start_new_session=True`；所有 `subprocess`、`socket`、`requests`、`urllib.request.urlopen` 调用必须设置明确 `timeout`。
4. **资源防泄漏**：
   - 文件读写一律使用 `with open(...)`；传递日志句柄给 `subprocess.Popen` 后父进程必须立即关闭自身 FD。
   - 数据库连接（MySQL/PG/Mongo/Redis）必须在 `try ... finally` 中释放；连接池新建连接操作必须放在锁外执行。
   - WebSSH / SocketIO 长连接必须按 `sid` 追踪底层 `Transport`/`SSHClient`/`channel`，注册 `@socketio.on('disconnect')` 实时回收；非阻塞 channel 必须设 `setblocking(0)`；心跳线程必须设 `daemon=True` 且循环体内有异常捕获。
5. **后台守护与运维脚本**：
   - `panel_task.py` 必须保持「高频看门狗（通道 1）/ 重型任务（通道 2）/ 慢速联网巡检（通道 3）」分离；注册 `SIGTERM`/`SIGINT` 优雅退出；主线程定期检查工作线程 `is_alive()` 并自愈；`Event.wait()` 前先 `clear()` 再扫队列防唤醒丢失。
   - 停服/重启脚本（`yf.tpl`、`cli.sh`、`deploy.sh`）**严禁对全系统僵尸父进程执行 `kill`**，严禁宽泛 `grep app:app`；必须校验 PID 文件与 `/proc/<pid>/cmdline`，先 `SIGTERM` 等待退出窗口再 `SIGKILL`。
   - 升级覆盖脚本（`deploy.sh`）必须先校验磁盘剩余空间，通过同盘暂存目录准备后再原子 `mv` 切换。
   - 容器环境兼容：`psutil.disk_io_counters()` 等接口必须判空；`docker/entrypoint.sh` 必须注册 `SIGTERM` trap 优雅停服。

---

## 四、高性能与低资源占用规范

1. **高频路径零浪费**：
   - `@app.before_request` / `@app.after_request` 中禁止无缓存查库或磁盘 `stat`（如 `panelSslState()` 走短 TTL 缓存 + 变更失效；`thisdb.option` 必须支持哨兵值负缓存）。
   - 本地 SQLite 线程复用连接禁止每次执行 `SELECT 1` 探针。
   - OS 版本、CPU 型号、物理核数等启动后不变的静态系统信息必须做进程级缓存，且优先原生读取 `/etc/os-release`、`/proc/cpuinfo`、`platform.machine()`，避免高频轮询 fork 子进程。
2. **监控与大数据查询**：
   - 监控周期落库须将多表 `INSERT` 合并为单事务提交，减少磁盘 fsync 写放大；建表/MD5 校验做进程级一次性标记。
   - 历史监控曲线查询超过 600 点时必须自动等距降采样，禁止将十万级原始行直接序列化返回前端。
   - 大目录浏览（`getDirList`）必须接入 `resources.get_dir_list_limits()` 的 `scan_limit` 截断；目录大小统计超时（3s）应立即快速返回，禁止串联多次 `du` + 全量 `os.walk`。
3. **后台与前端减负**：
   - 插件状态缓存异步刷新必须具备冷却防抖（>=15s），后台巡检优先复用 `checkStatusQuick()` 零 fork 探活；`get_panel_resources()` 等接口禁止使用阻塞式 `cpu_percent(interval=0.1)`。
   - 生产启动禁止全量加载多语种 JSON 做红线扫描（该校验仅在调试模式或 CI/测试侧运行）。
   - 前端所有 `setInterval` 轮询必须检查 `yfVisible()` / `document.visibilityState === 'visible'`（后台标签页暂停）；不存在硬件（如无 GPU）首次探测失败后必须熔断停止后续轮询；页面模板严禁引入无关的大体积业务 JS。

---

## 五、多语言（i18n）开发红线

本面板完整支持 6 种语言：**`zh-CN`、`zh-TW`、`en`、`de`、`fr`、`it`**。任何涉及 UI 文本、接口提示、弹窗或插件界面的改动必须严格遵守 `scripts/verify_i18n.py` 的 **12 项静态红线**：

1. **六语言键集完全一致**：全局语言包（`web/static/language/<lang>/*.json`）与插件语言包（`plugins/<name>/lang/<lang>.json`）新增/修改/删除键时，6 个语言文件必须同步更新，严禁漏语种。
2. **译文禁止包含 HTML**：语言包值中不得出现 HTML 标签（`HTML_ALLOWLIST` 明确登记的极少数白名单键除外）；排版样式与标签必须写在模板/JS 代码层，严禁塞进译文。
3. **占位符从 `{1}` 开始**：`msgTpl()` / `t()` 模板占位符从 `{1}` 起编号，**严禁使用 `{0}`**。
4. **`pt()` / `_t()` 与 `msgTpl()` 调用约束**：插件前端 `pt()` 只允许单参调用；`msgTpl(...)` 首参必须包含 `pt(...)`。
5. **后端消息与前端翻译契约**：后端返回给前端的可翻译中文消息必须能在语言包查到对应键（遵循冒号前缀契约，且前缀不含 HTML），不得新增 `scripts/i18n_web_backend_baseline.txt` 棘轮之外的硬编码中文。
6. **严禁空值、脏键与中文泄漏**：非中文语言包（`en`/`de`/`fr`/`it`）中不得出现未翻译的中文字符、空字符串或代码型脏键；插件二级弹窗（嵌套 `layer`）必须安装 i18n 钩子。

---

## 六、插件开发专项规范

- **执行与网络**：插件 Python 代码禁止 `os.system`/`eval`/`exec`；所有 `requests`/`urllib`/`subprocess` 必须带 `timeout` 且禁止 `verify=False`；严禁在模块 `import` 顶层自动执行 `apt`/`yum`/`pip`/`wget` 装包。
- **Shell 脚本**：`install.sh` 及版本脚本中所有变量路径（尤其是 `rm -rf "$var"`）必须加双引号并防范空变量；新增下载链接优先使用 HTTPS 校验，避免引入 `--no-check-certificate` 或 `curl | sh`。
- **进程信号**：刷新 Nginx/服务日志句柄时优先读取 PID 文件精准发信号，禁止宽泛 `pkill -f <name>` 误伤无关进程；修改 systemd unit 文本时使用 `replace(..., 1)` 防重复注入。

---

## 七、提交前必跑门禁（Exit Code 0 铁律）

任何代码改动在宣称完成或提交前，必须依次通过以下自检并形成「报错 → 修复 → 重跑直至全绿」闭环：

1. **静态门禁（秒级，每次修改必跑）**：
   ```bash
   python testsuite/run_all.py --static
   ```
   确保 i18n 12 项静态门禁、代码质量棘轮（`bare_except`/`silent_except`/`print_in_web`/`os_system_count`/`writefile_bare_success`）及检测器自证全部 PASS。
2. **回归测试与语法验证**：
   - 运行受影响模块对应的 `testsuite/test_*.py`（安全、稳定性、插件、i18n 守卫测试）；
   - 重大改动或发版前在 Linux/CI 环境运行完整门禁：`python testsuite/run_all.py`。
   - 修复新的 P0/P1 安全或稳定性缺陷时，应在 `testsuite/` 补充对应的最小回归守卫用例。
3. **文件格式核查**：确认本次所有变更文件均为 UTF-8 无 BOM + LF 换行，且工作区无未清理的临时测试文件。
4. **守卫用例锁「契约」而非「实现写法」**：
   
   - **调度注册**：断言「步骤以该间隔注册」用正则 `add_task\(<step>,\s*<INTERVAL>`，禁止写死 `watchdog_scheduler.`，也禁止连闭括号一起字符串全等（`initial_delay=` 是合法追加参数）。要锁通道归属时明确断言 `patrol_scheduler`（慢速联网/巡检必须在通道 3，不得阻塞看门狗）并写明原因，而不是沿用旧变量名。
   - **模板静态资源**：守卫只锁「凡引用的本地核心 JS/CSS 必须带 `&t={{ asset_v(...) }}`」，不锁「某页面必须引用某文件」。页面减负删掉未使用的脚本属正当变更，删除时同步更新期望清单，并在用例里写清依据（如 `site.js` 只服务站点列表页 `site.html`）。
   - **反射/插件加载**：`callback()` 已改为先校验 `<plugin_dir>/<name>/<script>.py` 真实存在（`realpath` 必须落在插件目录内）再用 `importlib.util.spec_from_file_location` 独立加载；用例**禁止**再 patch `importlib.import_module`，必须落真实临时插件目录 + 真实 `.py` 文件来测（模板见 `test_plugin_callback_fix._temp_plugin_dir`）。
   - **同步义务**：任何「搬线程 / 换加载机制 / 加默认参数 / 删页面脚本」的产品重构，必须在**同一次提交**内同步守卫用例。门禁报红先判是「测试过时（已搬走 / 进了另一个命名空间）」还是「产品回退」：前者改测试并写清依据，后者改产品，**严禁只删断言绕过**。
   - 能用 AST 或行为断言就不要做字符串全等（正例：`test_php_security_baseline` 用 AST 定位 `add_task(...)` 调用）。

