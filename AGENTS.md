# 御风面板（`bt_simple`）AI Agent 工程开发规范

> **生效原则**：本仓库最高开发准则。所有改动提交前**必须**通过静态门禁（Exit Code 0）：
> ```bash
> python testsuite/run_all.py --static
> ```
> 重大改动/发版前在 Linux/CI 运行全量 `python testsuite/run_all.py`，并运行受影响模块的 `testsuite/test_*.py`。

---

## 一、架构基线与代码质量棘轮

- **环境与洁净**：Win11 开发 / Linux 部署；源码、配置、Shell 与语言包强制 **UTF-8 无 BOM + LF**；严禁硬编码 `\`（使用 `os.path.join` 或 POSIX `/`），文件名/导入/URL 严格区分大小写；临时脚本与数据一律放 `test/`，严禁污染 `web/static/` 等生产目录。
- **运行时模型**：Web 默认 `gunicorn` 单 Worker（`workers=1`）+ `gthread`（按 `web/core/resources.py` cgroup 修正 CPU 自适应 2~8 线程）+ `simple-websocket`；后台为独立进程 `panel_task.py`。必须兼顾 `1C512M`~`32C64G`，并发度/缓存/分页/扫描上限优先复用 `web/core/resources.py`。
- **代码质量棘轮（`scripts/verify_code_quality.py`，只减不增）**：
  - 禁裸 `except:`（须捕获 `Exception as _e` 或具体异常）；禁静默 `except ...: pass`（`silent_except` 基线 `0`，至少记录 `_log.debug(...)` 或 `yf.writeFileLog(...)`）。
  - 禁在 `web/` 生产代码新增 `print()`（用 `logging`）；禁新增 `os.system()`、`os.popen()`、`eval()`、`exec()`。

---

## 二、安全红线

1. **命令执行与配置防注入**：
   - 外部命令优先 `yf.safeExecShell([argv...], timeout=...)` 或 `yf.execShell([argv...], shell=False, timeout=...)`；严禁用户输入拼接进字符串命令（遵守 `scripts/shell_concat_baseline*.txt`）。
   - 防选项注入：调用 `tar`/`zip`/`unzip`/`gunzip`/`du`/`7z`/`rar` 时，文件参数前加 `--`（或 `-` 开头相对路径加 `./`）。
   - Nginx/OpenResty（`vhost`/`proxy`/`redirect`/`security`/`index`/`limit_net`）：参数走严格白名单，禁 `;` `{` `}` `\r` `\n` 引号、反引号与空白；URL 用 `urllib.parse.urlparse` 校验 `scheme in ('http', 'https')`；写配置后若 OpenResty 已安装须执行 `yf.checkWebConfig()`，失败立即回滚。
   - 白名单正则一律用 `.fullmatch()`（或 `\Z`），**禁 `$` + `.match()`**（防末尾 `\n` 绕过）。
2. **路径与归档防护**：
   - 外部入参拼路径（`redirect_id`/`proxy_id`/`echo`/`/plugins/file` 等）：先白名单（`safeSiteName`/`_cron_safe_name`），再 `os.path.realpath()` 校验严格在目标目录内。
   - 递归赋权：`os.walk(..., followlinks=False)` 执行 `chmod`/`chown` 须跳过 `os.path.islink(p)`。
   - 压缩包解压先经 `safeArchiveCheck`（fail-closed）；逗号分隔多文件逐项 `safePath()`。
3. **认证、CSRF、SSRF 与凭据**：
   - 管理/写接口必加 `@panel_login_required`；`before_request`（如 Basic Auth）不得提前 `return` 跳过全局 CSRF 校验。
   - `yf.getClientIp()`：仅信可信反代，优先 `X-Real-IP`，解析 `X-Forwarded-For` **从右向左**取值。
   - SSRF（`urlguard.py`/`data_query` 等）：拦截私网、回环、链路本地（`169.254.169.254`）、RFC 6598（`100.64.0.0/10`，含阿里云 `100.100.100.200`）及 IPv4-mapped IPv6。
   - 密码与加密 fail-closed（缺 `bcrypt`/`cryptography` 直接报错，禁降级明文）；**禁将密码拼入命令行参数或打印到日志/stdout**；MySQL/MariaDB 用 `MYSQL_PWD` 环境变量，`sudo -S`/`psql` 用 `subprocess.run(..., input=..., shell=False)` stdin 传密。
4. **前端 XSS**：
   - 后端数据/日志/文件名/回收站渲染到 DOM，禁直接拼 `.html()` 或内联 `onclick="..."`，须全量转义（`& < > " ' \`）或 `.text()`；内联 JSON 进 `<script>` 须转义 `<` 为 `\u003c`。
5. **插件反射与沙箱**：
   - `plugin.callback()` 须校验 `<plugin_dir>/<name>/<script>.py` 存在且 `realpath` 在插件目录内，用 `importlib.util.spec_from_file_location` 独立模块名加载，**禁复用 `sys.modules[script]`**，禁调 `_` 开头私有/魔术方法。
   - 官方受保护插件名单（`protectPlist`）变更须在 `updateZip` 与 `inputZipApi` 双入口同步校验。

---

## 三、可靠性与稳定性

- **原子落盘**：重要配置/状态用 `yf.writeFile()`（临时文件含 `pid+thread_id+时间戳` → `flush`/`fsync` → `os.replace` → 非空校验），关键路径显式传 `must=True`。
- **SQLite 并发与事务**：**严禁启用 WAL 或 `mmap_size`**（防多进程备份/替换触发 `-shm` 截断导致 SIGBUS），统一 `journal_mode=DELETE` + `synchronous=NORMAL` + `busy_timeout=30000`；`core.db.Sql` 写异常须 `rollback()` 并 `__close()` 清理残留条件；全局元信息缓存 key 须含数据库文件路径。
- **多线程与子进程**：单例类（`sites`/`ssh_terminal`）禁把请求态挂 `self.*`（用局部变量或按 `sid` 隔离字典）；多线程派生子进程禁 `preexec_fn=os.setsid`，须用 `start_new_session=True`；`subprocess`/`socket`/`requests`/`urllib.request.urlopen` 必设 `timeout`。
- **资源防泄漏**：文件读写用 `with open(...)`；传日志 FD 给 `subprocess.Popen` 后父进程立即关闭自身 FD；数据库连接（MySQL/PG/Mongo/Redis）在 `try...finally` 释放，连接池建连放锁外；WebSSH/SocketIO 按 `sid` 追踪 `Transport`/`SSHClient`/`channel`，`@socketio.on('disconnect')` 实时回收，非阻塞 channel 设 `setblocking(0)`，心跳线程 `daemon=True` 且循环体内捕异常。
- **后台守护与运维脚本**：
  - `panel_task.py` 保持三通道分离（通道 1 高频看门狗 / 通道 2 重型任务 / 通道 3 慢速联网巡检）；注册 `SIGTERM`/`SIGINT` 优雅退出；主线程巡检工作线程 `is_alive()` 自愈；`Event.wait()` 前先 `clear()` 再扫队列防唤醒丢失。
  - 停服/重启脚本（`yf.tpl`/`cli.sh`/`deploy.sh`）：禁杀全系统僵尸父进程、禁宽泛 `grep app:app`；须校验 PID 文件与 `/proc/<pid>/cmdline`，先 `SIGTERM` 等待再 `SIGKILL`。
  - `deploy.sh` 升级前校验剩余磁盘空间，同盘暂存准备后原子 `mv`。
  - 容器兼容：`psutil.disk_io_counters()` 等须判空；`docker/entrypoint.sh` 注册 `SIGTERM` trap 优雅停服。

---

## 四、性能与低资源占用

- **高频路径**：`@app.before_request`/`@app.after_request` 禁无缓存查库或磁盘 `stat`（如 `panelSslState()` 短 TTL+变更失效，`thisdb.option` 哨兵值负缓存）；本地 SQLite 复用连接禁每次 `SELECT 1`；OS 版本/CPU 型号/物理核数等静态信息进程级缓存，优先原生读 `/etc/os-release`、`/proc/cpuinfo`、`platform.machine()` 避免 fork。
- **监控与大查询**：监控落库多表 `INSERT` 合并单事务，建表/MD5 校验进程级一次性标记；历史曲线超 600 点自动等距降采样；`getDirList` 接入 `resources.get_dir_list_limits()` 的 `scan_limit`；目录大小统计 3s 超时快返，禁串联多次 `du` + 全量 `os.walk`。
- **后台与前端减负**：插件状态异步刷新冷却防抖 >=15s，巡检优先 `checkStatusQuick()` 零 fork；`get_panel_resources()` 等禁阻塞 `cpu_percent(interval=0.1)`；生产启动禁全量扫多语种 JSON；前端 `setInterval` 须检查 `yfVisible()` / `document.visibilityState === 'visible'`；无硬件（如 GPU）首次探测失败即熔断停轮询；模板禁引无关大体积业务 JS。

---

## 五、多语言（i18n）红线（`scripts/verify_i18n.py` 12 项）

完整支持 6 语种：**`zh-CN`、`zh-TW`、`en`、`de`、`fr`、`it`**，UI/提示/弹窗/插件改动须遵守：
1. **六语键集同步**：全局（`web/static/language/<lang>/*.json`）与插件（`plugins/<name>/lang/<lang>.json`）增删改键 6 语完全一致。
2. **禁含 HTML**：译文不得含 HTML（`HTML_ALLOWLIST` 除外），样式放模板/JS。
3. **占位符从 `{1}` 起**：`msgTpl()`/`t()` 禁使用 `{0}`。
4. **插件前端约束**：`pt()` 仅单参调用；`msgTpl(...)` 首参必含 `pt(...)`；嵌套 `layer` 二级弹窗必装 i18n 钩子。
5. **后端消息与防泄漏**：后端可翻译中文消息须命中语言包（遵循冒号前缀契约，前缀不含 HTML），禁新增 `scripts/i18n_web_backend_baseline.txt` 外硬编码中文；非中文包（`en`/`de`/`fr`/`it`）禁含未译中文、空串或代码脏键。

---

## 六、插件开发专项

- **Python**：禁 `os.system`/`eval`/`exec`；`requests`/`urllib`/`subprocess` 必设 `timeout` 且禁 `verify=False`；禁模块 `import` 顶层自动装包（`apt`/`yum`/`pip`/`wget`）。
- **Shell（`install.sh` 等）**：变量路径（尤其 `rm -rf "$var"`）加双引号防空变量；下载优先 HTTPS 校验，避免 `--no-check-certificate` 与 `curl | sh`。
- **进程与服务**：刷新 Nginx/服务日志句柄优先读 PID 文件精准发信号，禁宽泛 `pkill -f <name>`；修改 systemd unit 用 `replace(..., 1)` 防重复注入。

---

## 七、回归与守卫用例契约

- 修复新的 P0/P1 安全或稳定性缺陷时，须在 `testsuite/` 补最小回归守卫。
- **守卫用例锁「契约」而非「实现写法」**（优先 AST 或行为断言，如 `test_php_security_baseline` 用 AST 定位 `add_task(...)`，不做脆弱字符串全等）：
  - **调度注册**：断言间隔用正则 `add_task\(<step>,\s*<INTERVAL>`，禁写死 `watchdog_scheduler.` 或连闭括号全等（`initial_delay=` 合法）；锁通道归属时明确断言 `patrol_scheduler`（慢速联网/巡检须在通道 3）并写明原因。
  - **模板静态资源**：只锁「凡引用的本地核心 JS/CSS 必带 `&t={{ asset_v(...) }}`」，不锁「某页面必引某文件」；减负删脚本时同步期望清单并写明依据（如 `site.js` 仅服务 `site.html`）。
  - **反射/插件加载**：`callback()` 走真实路径校验 + `spec_from_file_location` 独立加载；用例禁 patch `importlib.import_module`，须建真实临时插件目录 + `.py` 文件（模板见 `test_plugin_callback_fix._temp_plugin_dir`）。
  - **文档与发布模板**：修改 `README.md` / `README_cn.md` / `RELEASE_TEMPLATE.md` 后，除 `--static` 外**必须同步运行** `test_readme_claims_honesty.py`、`test_docs_hygiene.py`、`test_delivery_engineering.py`、`test_edition_layering.py`。双语 README 须保持互链、声明非零网络依赖与「功能性外联清单」、性能数据附「作者自测 + 环境相关」免责并引用 `scripts/bench/README.md`、禁止夸大/易误导表述（如写“强制 TLS 1.2+ / forced TLS 1.2+”，应表述为开启面板 HTTPS 后约束最低 TLS 1.2）；文中提及服务器运行目录一律写绝对路径（如 `/www/server/mysql`），避免裸写相对路径被死链检查拦截。
  - **同步义务**：搬线程/换加载机制/加默认参数/删页面脚本重构须同提交同步守卫用例；门禁报红先判测试过时还是产品回退，前者改测试写清依据，后者改产品，**严禁删断言绕过**。
