<p align="center">
  <img src="https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/yflogo.webp" width="360" />
  <h3 align="center">御风面板（BtSimple）</h3>
  <p align="center">一款基于 Python 的轻量级、安全增强型 Linux 服务器管理面板</p>
  <p align="center">
    <a href="README.md">English</a> | <b>简体中文</b>
  </p>
  <p align="center">
    <img src="https://img.shields.io/badge/License-Apache--2.0-green.svg" />
    <img src="https://img.shields.io/badge/Python-3.7+-blue.svg" />
    <img src="https://img.shields.io/badge/OS-Linux-orange.svg" />
    <img src="https://img.shields.io/badge/i18n-6_Languages-brightgreen.svg" />
  </p>
</p>

---

## 🚀 软件介绍

> 💡 **新手必看**：如果您是初次接触 Linux 服务器与面板运维，强烈建议先阅读 [📖 御风面板零基础图文使用与运维说明书](文档/御风面板说明书/说明书.md)。

**御风面板（BtSimple）** 是一款完全开源的轻量级 Linux 服务器管理面板，源自 [mdserver-web](https://github.com/midoks/mdserver-web)。项目秉持 **KISS（Keep It Simple, Stupid）** 原则，去除冗余功能与营销弹窗，聚焦网站托管、数据库运维、容器管理、实时监控与纵深安全加固。

面板已完成全项目**安全性、可靠性、稳定性、资源占用、执行效率**五维度深度重构，兼顾 `1C512M` 小内存 VPS 到 `32C64G` 生产主机，并提供完整的 6 语种国际化支持（简体中文、繁体中文、English、Deutsch、Français、Italiano）。

![登录页](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260630174158629.png)

### ✨ 核心能力一览

| 能力模块 | 核心功能亮点 |
| --- | --- |
| **🌐 网站与运行环境** | 一键部署 OpenResty（最新 1.31.9.1 + 在线版本同步）、PHP 8.2+ 安全基线、MySQL / MariaDB LTS、Redis 系列化管理；支持单端口（80/443）面板与业务站点无感共存、90 天免费 ACME SSL 自动续签、网站列表迁移一键接管 |
| **🐳 容器与现代开发** | Docker 管理器（容器实时 CPU/内存/硬盘/网络与磁盘 I/O 监控、可视化 Mirror 加速与容灾重试、存储明细与数据目录一键热迁移）；内置 `uv` Python 多版本管理器、PostgreSQL 容器化管理、JDK 管理器 |
| **🛡️ 企业级纵深安全** | 源码审计去后门、Ed25519 发布验签、bcrypt 密码、最低 TLS 1.2、ED25519 SSH 密钥、Web/SSH 全链路登录审计；联动「御风 OP 防火墙 1.7.3」与「御风 F2B 1.3.0」内核级封禁，覆盖 Java4Shell / Spring / PHP 高危漏洞防护 |
| **📊 监控与高效运维** | 首页与监控页实时追踪 CPU / 内存 / GPU / 网络流量 / 磁盘 I/O 及历史曲线；多标签拖拽文件管理器；模态化计划任务（支持云端节假日/工作日/开盘日策略）；磁盘清理与 `systemd-journald` 在线日志配置；WebSSH 终端 |
| **⚡ 轻量极速与迁移** | 启动低内存占用，核心组件按需懒加载 + CDN/本地自动回退，非阻塞 O(1) 监控采集与增量缓存；完美支持从 **宝塔面板（BT.CN）** 与 **mdserver-web** 一键平滑迁移与回滚 |

![首页](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/index.webp)

---

## 🧩 核心功能详解

### 🛡️ 1. 企业级纵深安全防线

- **源码级安全审计与供应链验签**：全面清理历史危险调用与潜在后门，发布包采用 **Ed25519 数字签名 + `SHA256SUMS` + CycloneDX SBOM + `requirements.lock`**，部署与自升级均实行 **fail-closed** 校验。
- **全项目安全加固**：
  - 密码存储升级为 `bcrypt`，面板 HTTPS 强制最低 **TLS 1.2**（推荐标准域名 ACME 证书）。
  - 插件回调采用独立命名空间加载防越权反射；Nginx/OpenResty 代理、重定向、防盗链与限速参数全量白名单校验并自动语法检测回滚；全局 CSRF（兼容 Basic Auth）+ SSRF 防护（拦截私网与云元数据 `100.64.0.0/10`）+ 归档 `--` 防选项注入 + 审计日志/回收站 XSS 全量转义。
  - 数据库与 OpenResty 插件清理命令行明文密码暴露，统一改用环境变量或 stdin 管道传密。
- **SSH 安全与现代 ED25519 密钥**：Root SSH 密钥生成全面升级为 **ED25519**，自动写入 `/root/.ssh/authorized_keys` 并校正 `700`/`600` 权限，原生兼容 Debian 12+ / Ubuntu 22.04+ / RHEL 9+，关闭密码登录前提供防自锁强提醒。
- **御风 OP 防火墙 1.7.3 + F2B 1.3.0 内核联动**：
  - 支持**站点级逐条规则开关**、独立 `SCAN` 扫描拦截列、页脚内嵌「配置自检 / 一键修复」与防重复点击忙态提示；保存后自动核对运行目录杜绝“假成功”，停用站点配置自动归档不丢失，平滑 `reload` 不中断业务。
  - 内置 Java/Spring Boot DevTools、Actuator、路径遍历等高危蜜罐诱饵，命中即刻拉黑并联动 Fail2ban 在内核层（iptables/nftables）全端口封禁；内置 Google（含 IPv6）/ Bing / 百度 / 字节跳动等官方爬虫 IP 与 UA 智能白名单，防 CC 不误伤 SEO；老用户升级自动增量合并规则，100% 保留自定义规则。
- **JDK 管理器 1.3 & Java4Shell（CVE-2026-114938）硬件级防护**：精准识别 JDK 真实小版本，自动探测 `/proc/cpuinfo` 指令集区分暴露面；支持一键全局 `-XX:-UseBASE64Intrinsics` 缓解与 Adoptium 官方源静默热升级（自动迁移 `cacerts`），并联动首页安全中心与消息盒子。
- **全链路登录审计与防误删双保险**：首页「最近登录记录」实时追踪 Web 面板与 SSH 登录（含 IP 归属地、客户端时区自适应与多维筛选）；软件卸载与删库需输入名称二次确认，插件卸载默认勾选「卸载前打包备份至 `/www/backup`」。

![安全中心](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260630174852542.png)

### 🌐 2. 网站托管、单端口共存与运行环境

- **OpenResty 1.31.9.1 与在线版本同步**：
  - 统一共享构建配方并自动启用 HTTP/3，支持官方源 + GitHub Release 双通道下载与完整度强校验；内置升级前预检、启动失败自动回滚、二进制版本交叉核对、缺失 PHP 占位配置自动自愈以及并发互斥锁。
  - 内置统一夜间任务 `[勿删]御风软件版本在线同步`（覆盖 JDK 与 OpenResty），上游发版后自动在软件商店、首页卡片、服务页顶部提示升级（绝不擅自自动重启线上服务），升级完成后页面自动刷新。
- **单端口（80/443）面板与业务站点无感共存**：针对仅开放 80/443 的政企专网或严格安全组场景，提供 `yf 33` / `yf proxy` 反代共存方案。采用「Server 级 `if` + HTTP 418 内部命名路由 + Cookie 门禁」，不修改站点现有 `location`、零伪静态冲突、完全豁免 `/.well-known/acme-challenge/` 证书验证，并在面板改端口/入口/SSL 时自动联动同步。
- **网站管理与 90 天免费面板 SSL**：网站列表直观展示日流量估算、PHP 版本与 SSL 剩余有效天数；支持扫描备份 `site.db` 一键迁移接管站点；面板 SSL 支持一键申请 90 天免费 Let's Encrypt / ACME 证书并自动续签。
- **标准化运行环境与安全升级**：
  - 集成 OpenResty、PHP（8.2+ 安全基线，支持进程强杀自愈）、MySQL / MariaDB（仅保留 LTS，支持同主版本一键备份升级与失败自动回滚）、Redis（收敛为 7.2 / 8.2 / 6.2 三大系列并自动解析最新补丁版）、MongoDB 等常用环境。
  - 软件商店默认展示官方精选插件，支持右上角一键切换显示第三方/自定义插件并标注 `(第三方)` 警示徽章，内置一键清理安装包缓存。

### 🐳 3. 容器化与现代开发环境

- **Docker 容器智能管理**：
  - **实时资源占用监控**：容器列表紧凑展示 CPU、内存、硬盘实时占用，详情面板完整呈现可写层、虚拟大小、日志大小、网络 I/O 与磁盘 I/O。
  - **存储管控与一键热迁移**：可视化展示根目录与镜像/容器空间占用，支持 Docker 数据目录一键热迁移（前置容量探测 + 容错回滚）。
  - **智能镜像加速与容灾**：可视化 Mirror 管理，镜像拉取失败时自动切换节点容灾重试。
- **御风 Python 多版本管理器（基于 `uv`）**：一键安装与切换多版本 Python，极速创建项目独立 `.venv` 虚拟环境（以项目名作为终端 Prompt），内置功能指引与关联环境防误删保护。
- **PostgreSQL 容器化管理插件**：一键部署 Docker 隔离实例，支持内外网边界（`0.0.0.0` / `127.0.0.1`）动态切换、实时查看 CPU/内存占用、在线修改密码/端口（含端口冲突检测）与定时无锁热备还原。
- **御风系统优化与磁盘清理**：支持一键 Linux 内核与系统参数调优；磁盘清理插件独立集成「日志配置」菜单，支持在线读取与修改 `systemd-journald` 的 `SystemMaxUse` / `MaxRetentionSec` 并实时生效。

![系统详情](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260630174623767.png)

### 📊 4. 实时监控、文件管理与计划任务

- **全维度系统监控**：
  - 首页与监控页支持 CPU、内存、负载、**GPU 状态与历史曲线**、网络流量与磁盘 I/O 实时展示；优化首页流量/IO 图表展示高度与清晰度，无 GPU 主机自动熔断停止无效轮询。
  - 监控数据采用单事务批量落库，长周期历史曲线超过 600 点自动等距降采样，兼顾低写放大与流畅渲染。
- **高效文件管理器**：
  - 浏览器风格**多标签页**并行操作与状态持久化；全屏拖拽递归上传文件与文件夹。
  - **预上传对比清单**：上传前展示统计与同名 `(会覆盖)` 警示，并横向对比远端与本地精确大小（如 `18.1KB <= 17.56KB`）；支持复制完整路径、长文件名/软链接友好展示与 `os.lstat()` 防软链死循环。

![多标签](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260605164326823.png)

![文件管理](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260605164605516.png)

- **模态化计划任务**：
  - 支持任务 JSON 导入/导出、模糊搜索与多字段排序；支持云端节假日、工作日、股票开盘日等智能日期策略。
  - 对 `[勿删]` 系统核心任务实施前后端硬防误删保护并展示绿色「系统任务」徽章；支持日志框自动扩展、5 秒自动刷新与执行后自动弹出日志。

![计划任务](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260605163440643.png)

### ⚡ 5. 极致性能、视觉交互与高可靠性

- **现代视觉与高效交互**：首页核心卡片采用磨砂玻璃拟态（Glassmorphism）与弹性微交互；首页软件网格扩容为 6 列最多展示 **18 个**常用工具；左侧菜单支持动态显隐与自由拖拽排序（进程级内存缓冲 + JSON 持久化，刷新零磁盘 I/O）。
- **低资源占用与极速响应**：
  - 全面升级 jQuery 3.7.1 与 CodeMirror 5.65.16；336KB ECharts 仅在首页与监控页按需懒加载；Staticfile CDN 加速 + 毫秒级本地静态资源自动回退（离线/局域网完全可用）。
  - 非阻塞 `getCpuInfo`、网卡计数器 O(1) 提取、OS/CPU 静态信息进程级缓存、启动移出全量多语种扫描（立省 15~25MB 常驻内存）、高频接口增量缓存与并发执行（商店列表、批量状态接口响应大幅提速，基准复现见 `scripts/bench/README.md`）。
  - **GitHub 加速节点测速探针升级**：采用 Release 固定资产 512KB Range 探测 + 官方直连达标跳过 + 并行测速与 30 分钟本地缓存，显著降低安装与升级时的网络探测耗时与流量消耗。
- **生产级可靠性与自愈**：
  - `panel_task.py` 保持看门狗 / 重型任务 / 慢速巡检三通道分离，支持工作线程异常自愈与 `SIGTERM` 优雅退出；停服脚本精确校验 PID 与 `/proc/<pid>/cmdline` 杜绝误杀宿主机其他服务。
  - WebSSH 按 `sid` 隔离会话并断线实时回收；SQLite 写异常自动回滚；`deploy.sh` 升级前预检磁盘空间并采用同盘原子替换。

---

## 🆕 最新更新

> 本节性能数据均为**作者自测、环境相关**，受机器规格与数据量影响；基准脚本与复现方法见 `scripts/bench/README.md`。

- **全项目五维度深度优化（2026-12）**：围绕**安全性、可靠性、稳定性、资源占用、执行效率**完成 P0/P1/P2 全量治理：
  - **安全**：修复插件回调独立加载、Nginx 站点配置防注入与路径穿越、审计/回收站 XSS 转义、Basic Auth 不绕过 CSRF、`getClientIp` 可信反代修正、SSRF 拦截 `100.64.0.0/10`、归档 `--` 防选项注入、数据库/OpenResty 清理命令行明文密码。
  - **可靠与稳定**：停服脚本精确匹配 PID 防误杀宿主机服务；取消建站单例请求态串台；加固 `panel_task.py` 三通道守护与优雅退出；WebSSH 按 `sid` 隔离与断线回收；SQLite 写异常自动回滚；`deploy.sh` 升级前磁盘预检与原子切换。
  - **性能与低内存**：消除高频请求无缓存查库/stat 与 `SELECT 1`；OS/CPU 静态信息进程级缓存；监控单事务落库与超 600 点降采样；启动移出多语种全量扫描立省 15~25MB 内存；后台标签页暂停轮询与无 GPU 自动熔断；大目录体积统计超时快返。
- **Docker 容器实时资源占用与界面优化（2026-12）**：容器列表新增紧凑型 CPU / 内存 / 硬盘实时占用列，详情面板展示可写层、虚拟大小、日志大小、网络 I/O 与磁盘 I/O，并优化表格排版与视觉层级。
- **首页流量/IO 图表与 Python 多版本管理器优化（2026-12）**：扩大首页网络流量与磁盘 I/O 图表展示区域并优化视觉呈现；御风 Python 多版本管理器（`uv`）新增内置多语言功能说明与使用指引。
- **OpenResty 1.31.9.1、软件版本在线同步与服务自愈（2026-11~12）**：
  - 支持 **OpenResty 1.31.9.1**（含 10 项安全修复），共享构建配方唯一真源；推出统一夜间任务 `[勿删]御风软件版本在线同步`（覆盖 JDK + OpenResty），三处入口提示升级且升级完成后首页与商店自动刷新。
  - 升级前预检 + 启动失败自动回滚 + 二进制版本交叉核对 + 缺失 PHP 占位配置自愈 + `flock` 并发互斥锁与孤儿 worker 优雅清理。
  - 改造 GitHub 测速探针为 Release 资产 512KB Range 并行探测 + 30 分钟缓存 + 直连达标跳过。
- **GPU 监控历史、日志治理与首页 18 快捷软件（2026-12）**：
  - 系统监控新增 GPU 指标历史采集与趋势图表；磁盘清理新增独立「日志配置」菜单支持在线管理 `systemd-journald`；首页软件快捷展示上限扩容至 18 个。
- **御风 OP 防火墙 1.7.3 & F2B 1.3.0 站点级精细控管（2026-11~12）**：
  - 支持站点级逐条规则开关、独立 `SCAN` 拦截列、页脚内嵌「配置自检 / 一键修复」与忙态防重复点击；保存后强制核对运行目录防假成功；停用站点配置归档保留、平滑 `reload` 不中断服务；内置 Spring/Java/PHP 高危蜜罐联动 F2B 内核封禁与主流搜索引擎 SEO 白名单。
- **近期重要里程碑插件与功能**：
  - **首页「最近登录记录」安全审计**：实时记录 Web 与 SSH 登录行为，支持多通道 IP 归属地解析、时区自适应、多维筛选弹窗与 60s SWR 秒开。
    ![login_log](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/login_log.webp)
  - **御风 Python 多版本管理器 1.0（基于 `uv`）**：多版本极速安装、项目 `.venv` 隔离环境与防误删保护。
    ![python](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/python.webp)
  - **PostgreSQL 容器化管理 1.0**：Docker 隔离实例部署、内外网动态切换、在线改密/改端口防冲突、CPU/内存实时统计与定时无锁热备还原。
    ![pg_docker](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/pg_docker.webp)
  - **御风系统优化 1.0 & Docker 数据目录一键热迁移**：可视化系统内核调优与 Docker 数据目录安全迁移回滚。
    ![御风系统优化](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/linux_sys_opt.webp)
    ![docker迁移](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/一键迁移docker目录.webp)

---

### 功能性外联清单（网络依赖说明）

面板**并非零网络依赖**。下列外联均为功能性请求（更新、装环境、取数据），面板代码不含任何远程控制或回传用户隐私数据的通道；**内网、离线或严格出网管控环境请在部署前逐项评估**。面板设置页提供「关闭第三方外联」（option `disable_ext_net`，默认 `no`），开启屏蔽后相关查询直接返回降级结果；安装计数遥测可通过 `YF_NO_TELEMETRY=1` 关闭。

| 场景 | 访问目标 | 说明 |
| --- | --- | --- |
| 安装 / 更新面板 | `panel.yftec.top`、`raw.githubusercontent.com`、`gh-proxy.org` / `ghfast.top` 等加速代理（单一真源以 `scripts/proxies.list` 为准） | `deploy.sh` 拉取发布包与代码；关键产物走 Ed25519 验签（见「安装前校验」） |
| 安装运行环境 / 插件 / 版本同步 | 各发行版官方源、阿里云 / 清华镜像、Remi / sury / ondrej、`openresty.org`、`download.redis.io`、Adoptium API | 安装环境或运行软件版本在线同步任务时按需访问 |
| 前端静态资源 | Staticfile CDN | 核心 JS/CSS 优先走 CDN，失败时自动回退至服务器本地静态文件，**离线 / 局域网可用** |
| 计划任务「节假日 / 工作日」策略 | `timor.tech` 节假日 API | 仅在启用云端日期策略时联网获取 |
| 登录记录 / 探针的 IP 归属地 | `ip-api.com`、`whois.pconline.com.cn`、`ipinfo.io` | 多通道自动降级；全部失败不影响登录 |
| 安装完成提示 | `www.yftec.top` 安装计数接口 | 安装结束请求一次计数，不携带面板或服务器数据（服务端可见来源 IP）；可用 `YF_NO_TELEMETRY=1` 关闭 |

---

## 🐧 系统兼容性

> 完整的分组件验证矩阵（面板 / OpenResty / PHP 各版本 / MySQL 各版本）见 [`compatibility.md`](compatibility.md)。

### ✅ 已验证支持

| 发行版家族 | 已验证版本 | 面板 | OpenResty | PHP | MySQL |
| --- | --- | --- | --- | --- | --- |
| Debian | 10 / 11 / 12 | ✅ | ✅ | ✅ | ✅ |
| Ubuntu | 18.04 / 20.04 / 22.04 / 24.04 | ✅ | ✅ | ✅ | ✅ |
| CentOS | 7.9 / 8.4 / 8 Stream / 9 Stream | ✅ | ✅ | ✅ | ✅ |
| AlmaLinux | 9 | ✅ | ✅ | ✅ | ✅ |
| RockyLinux | 8.6 | ✅ | ✅ | ✅ | ✅ |
| Fedora | 31 / 32 | ✅ | ✅ | ✅ | ✅ |
| Arch Linux | rolling | ✅ | ✅ | ✅ | ✅ |
| openSUSE | 15.4 | ✅ | ✅ | ✅ | ✅ |
| openEuler | 22.03 | ✅ | ✅ | ✅ | ✅ |
| Amazon Linux | 检测与安装已适配 | ✅ | ✅ | ✅ | ✅ |
| Anolis OS | 已映射至 RHEL 分支 | ✅ | ✅ | ✅ | ✅ |

> Deepin、Raspbian 等 Debian 衍生版会通过 `ID_LIKE=debian` 自动走 Debian 分支。

### ⚠️ 待适配 / 未验证与组件版本口径

以下发行版**面板本体可安装运行**，但仍存在已知缺口，尚未纳入完整验证矩阵。

#### Debian 13 (trixie) —— 核心系统包已适配

| 项目 | 位置 | 说明 |
| --- | --- | --- |
| `libncurses5` / `libncurses5-dev` | ~~`scripts/install/debian.sh:69`~~ ✅ | 已适配：Debian 13 分档改用 `libncurses-dev` |
| `libpcre3` / `libpcre3-dev` | ~~`scripts/install/debian.sh:73`~~ ✅ | 已适配：Debian 13 分档改用 `libpcre2-dev` |
| `libaio1` | ~~`scripts/install/debian.sh:69`~~ ✅ | 已适配：Debian 13 分档改用 `libaio1t64`（软链兜底保留） |
| `which` 命令依赖 | 全仓约 49 处调用 ✅ | 已适配：Debian 13 显式补装 `which` 包（幂等） |
| 面板更新检测 | ~~`web/utils/system/update.py:34`~~ ✅ | 已适配：优先 `packaging.version`，回退 `distutils` |
| Python 3.13 依赖分档 | `requirements.txt` / `version/` ✅ | 已适配：新增 `version/r3.13.txt` |
| Docker 镜像 | `docker/Dockerfile.debian13` ✅ | 已适配：新增 `debian:13-slim` 变体，保留 12 主镜像 |

#### 组件运行版本口径（LTS 与安全基线）

- **MySQL（LTS 口径）**：安装列表仅保留 **LTS**（`5.7` / `8.0` / `8.4` / `9.7`），下架 EOL（5.5/5.6）与 Innovation 短期版（8.2/8.3/9.0~9.4）。已装旧版在商店显示「已下架」并提供**同主版本 LTS 一键升级**（先全量备份 `/www/server/mysql`，启动/自检失败自动回滚；拒绝跨主版本升级）。守卫：`testsuite/test_mysql_min_install_branch.py`、`testsuite/test_mysql_lts_upgrade.py`。
- **MariaDB（LTS 口径）**：安装列表仅保留 **LTS**（`10.6` / `10.11` / `11.4` / `11.8`），Rolling 短期版下架并提供同系列最近 LTS 一键升级；`10.6` 已于 2026-07-06 结束维护并标红提示升级至 `10.11`。守卫：`testsuite/test_mariadb_lts_upgrade.py`。
- **Redis（三大系列自动解析）**：收敛为 **`7.2`（默认推荐）/ `8.2`（LTS）/ `6.2`（轻量 512MB）** 三个系列，安装时由 `web/core/redis_release_index.py` 自动解析为该系列最新补丁版（12h 缓存 + 内置兜底）。支持同大版本备份升级与失败自动回滚，严禁降级与跨大版本直升。守卫：`testsuite/test_redis_version_series.py`。
- **PHP（最低 8.2 安全基线）**：为防范高危漏洞（如 CVE-2026-109618 / 109619），低于 8.2 的 EOL 分支（5.x / 7.x / 8.0 / 8.1）已全线下架，仅提供活跃维护的 **`8.2` / `8.3` / `8.4` / `8.5`**。守卫：`testsuite/test_php_cve_version_floor.py`、`testsuite/test_php_security_baseline.py`。

#### 其他待验证发行版缺口

| 发行版 | 已知缺口与说明 |
| --- | --- |
| **Debian 14 / Ubuntu 26.04** | 包含 Debian 13 注意事项；MySQL 仅硬编码 Debian 13 工具链、`scripts/install/ubuntu.sh` `libaio1t64` 库名变更、sury/ondrej 第三方源覆盖待实测 |
| **EL10（CentOS/Alma/Rocky 10）** | `scripts/install/rhel.sh` Remi 源硬编码 `el9`，EL10 包清单与第三方源可用性待确认 |
| **Fedora 33+ / openEuler 24.x+** | 尚未纳入 `compatibility.md` 验证矩阵，新版 Remi 源待实测 |
| **Alpine Linux** | `scripts/getos.sh` 尚无 `Alpine` 分支，插件生态未验证 |
| **Aliyun / Alibaba Cloud Linux** | Anolis 衍生版自动走 RHEL 分支；若 `/etc/os-release` 为 `ID=alinux`/`aliyun`，需补充 `scripts/install/aliyun.sh`（可软链至 `rhel.sh`） |

### ❌ 已明确不支持（EOL）

| 发行版 | 拦截位置 | 说明 |
| --- | --- | --- |
| CentOS 6 及更早 | `deploy.sh:314` | 显式拒绝安装 |
| Debian 9 及更早 | `deploy.sh:330` | 显式拒绝（要求 ≥ Debian 10） |
| Ubuntu 16.04 及更早 | `deploy.sh:322` | 显式拒绝（要求 ≥ Ubuntu 16） |
| 32 位系统 | `deploy.sh:283` | 仅支持 64 位 |

### ⏳ Python <3.9 支持终止时间表

Python <3.9 分支（兼容 CentOS 7 / Debian 10）为过渡兼容保留，计划于 **2027-06-30 停止支持**，届时 `requirements.txt` 中全部 `python_version < '3.9'` 分档将被移除。请仍在使用 Python <3.9 的用户在此日期前升级至 **Python ≥3.9**。

> 🧭 **适配演进方向**：将「按版本号硬编码打补丁」升级为「探测能力 + 声明式清单」，完整方案见 [`文档/Debian-Ubuntu全版本适配方案.md`](文档/Debian-Ubuntu全版本适配方案.md)。

---

## 🛠️ 使用方法

### 1. 一键安装 / 迁移

#### 自建服务器安装（推荐）

一条命令直接安装 / 升级 / 迁移，自动判断所在地区并调度加速节点：

```bash
curl https://panel.yftec.top/deploy.sh | bash
```

#### GitHub 直接安装

```bash
curl https://raw.githubusercontent.com/clhome/bt_simple/refs/heads/master/deploy.sh | bash
```

#### 🇨🇳 中国境内中转节点

```bash
curl https://gh-proxy.org/https://raw.githubusercontent.com/clhome/bt_simple/refs/heads/master/deploy.sh | bash
```

#### 🔐 安装前校验（强烈建议）

`deploy.sh` 以 **root** 身份执行，请先核对 SHA-256 再运行，避免下载链路被篡改：

```bash
# 1) 只下载、不执行
curl -fsSLo deploy.sh https://raw.githubusercontent.com/clhome/bt_simple/refs/heads/master/deploy.sh
# 2) 计算本地 sha256
sha256sum deploy.sh
# 3) 与对应版本 GitHub Release 附件 deploy.sh.sha256 逐字符比对，一致后再执行
bash deploy.sh
```

> 安装流程默认 **fail-closed**：`deploy.sh` 优先下载已签名发布包并做 Ed25519 验签，验签失败或公钥缺失即中止。仅在确知无签名包的特殊环境下，方可用 `YF_REQUIRE_SIGNATURE=0 bash deploy.sh` 显式放行（操作会记入 `/var/log/bt_simple_deploy.log`）。

#### 宝塔面板（BT.CN）平滑迁移与数据接管 🚀

1. **环境智能分析**：停止宝塔前自动扫描记录 `MySQL`、`Redis`、`OpenResty`、`PHP`、`PostgreSQL` 版本，并补全 `zstd`、`unzip` 等还原依赖。
2. **安全隔离与冲突规避**：彻底停止旧 MySQL 避免文件锁冲突，重命名备份冲突目录（如 `mysql_bt_bak`），清理阻碍操作的 `user.ini`。
3. **自动导入网站列表**：自动解析宝塔数据库中的站点记录（站点名、路径、备注、添加时间）并导入御风面板。
4. **MySQL 数据库迁移**：要求**原 MySQL 与新 MySQL 版本一致**。可通过「面板设置 → 数据库迁移」或命令行执行（注意：会覆盖当前数据库，请谨慎操作）：

   ```bash
   bs migrate_restore
   # 或运行 yf / bs 进入菜单，选择 (30) 恢复宝塔MySQL数据
   ```

### 2. 备份与回滚

#### 手动备份（建议）

```bash
tar -czf /www/backup/bt_simple_data_$(date +%Y%m%d).tar.gz /www/server/yufeng_panel/data
```

#### 面板数据库自动备份与恢复

面板自身数据库 `data/panel.db` 由任务守护进程**每天自动在线备份一次**，默认保留最近 14 份：

- 备份目录：`/www/backup/panel_db/`（面板「默认备份目录」下的 `panel_db` 子目录），文件名 `panel_db_YYYYmmdd_HHMMSS.db`。
- 采用 SQLite 在线备份 API 生成一致性快照；手动触发命令：`python3 panel_task.py backup_panel_db`。

恢复步骤（**必须先停止面板服务再替换**）：

```bash
yf stop                                                      # 1. 停止面板与任务进程
cd /www/server/yufeng_panel/data                             # 2. 清理旧库残留的日志/锁文件
rm -f panel.db-wal panel.db-shm panel.db-journal
mv panel.db panel.db.broken                                  # 3. 旧库留档（建议）
cp /www/backup/panel_db/panel_db_20260101_030000.db panel.db # 4. 用备份覆盖
chown www:www panel.db                                       #    保持面板属主
yf start                                                     # 5. 启动面板并核对数据
```

#### 一键回滚与卸载

```bash
# 回滚到上一次面板升级前的稳定版本（回滚前会自动创建可逆快照）
yf rollback

# 回滚到迁移前的 mdserver-web / 宝塔面板状态
bash deploy.sh rollback_mw
bash deploy.sh rollback_bt

# 一键卸载面板（保留网站数据）
bash deploy.sh uninstall
# 或
yf uninstall
```

### 3. 命令行工具（`yf`）

面板内置 `yf`（兼容 `bs`、`mw`）命令行工具，方便 SSH 下快速运维：

- `yf default`：查看面板默认登录信息、安全入口与访问地址。
- `yf stop / start / restart`：面板服务生命周期控制。
- `yf update` / `yf rollback`：安全增量升级与一键回滚。
- `yf proxy` / `yf proxy status` / `yf proxy off`：单端口（80/443）面板共存向导、体检与关闭。
- `yf repair`：面板自检与一键修复（数据库 / 服务脚本 / 权限 / 单端口共存自愈）。

```sh
root@debian:/root# yf
======================== Yufeng Panel CLI Tools ========================
(1)    重启面板服务                     (2)    停止面板服务
(3)    启动面板服务                     (4)    重载面板服务
(5)    修改面板IP                       (6)    修改面板端口
(7)    关闭安全入口                     (9)    强制终止所有任务(处理卡死)
(10)   查看面板默认信息                 (11)   修改面板密码
(12)   修改面板用户名                   (13)   显示面板错误日志
(14)   关闭面板访问                     (15)   开启面板访问
(16)   修复面板                         (20)   关闭BasicAuth认证
(21)   解除域名绑定                     (22)   解除面板SSL绑定
(23)   开启IPV6支持                     (24)   关闭IPV6支持
(25)   开启防火墙SSH端口                (26)   关闭二次验证
(27)   查看防火墙信息                   (28)   自动识别防火墙端口到面板
(29)   自动识别配置站点信息             (30)   恢复宝塔MySQL数据
(31)   恢复宝塔网站列表数据             (32)   切换面板语言
(33)   单端口(80/443)面板共存           (200)  切换Linux系统软件源
(201)  系统性能测试                     (202)  SSH终端管理
(0)    取消
========================================================================
请输入命令编号：
```

### 4. 插件无损升级与版本自愈检测

为核心服务插件（MySQL、MariaDB、Redis、PHP、PHP-APT、PHP-YUM 等）引入 **「大版本跃迁单次自愈迁移」** 机制：

- **全自动触发**：跨版本升级后首次访问或启停服务时自动执行一次结构补齐、Systemd/PID 校准、动态库路径加固与孤儿 Socket 清理，完成后写入版本标记，日常零损耗。
- **零触碰数据保护**：坚决禁止清空/重命名已有 MySQL/MariaDB 数据目录、禁止覆盖已有 `redis.conf`、`php.ini`、`php-fpm.conf` 与站点池配置。
- **命令行主动触发**：

  ```bash
  # 按需检测并执行单次自愈迁移（已是最新则 0 开销放行）
  python3 plugins/mysql/index.py check_plugin_upgrade
  python3 plugins/mariadb/index.py check_plugin_upgrade
  python3 plugins/redis/index.py check_plugin_upgrade
  python3 plugins/php/index.py check_plugin_upgrade
  python3 plugins/php-apt/index.py check_plugin_upgrade
  python3 plugins/php-yum/index.py check_plugin_upgrade
  # 如需手动全量自愈，将 check_plugin_upgrade 替换为 upgrade_self_healing
  ```

---

## 👨‍💻 开发方法

御风面板欢迎开发者参与贡献。代码结构清晰，易于上手。

### 目录结构

- `web/`：面板前后端核心逻辑（Flask + Gunicorn `gthread`）。
- `plugins/`：插件目录，每个插件包含独立的 `info.json`、`install.sh`、`index.py`、前端页面与 6 语种语言包。
- `scripts/`：安装、卸载、测速、版本同步与维护脚本。
- `testsuite/`：自动化测试与静态门禁套件（提交前需通过 `python testsuite/run_all.py --static`）。

### 插件开发步骤

1. 参考 `plugins/simple-plugin` 创建新插件目录。
2. 编写 `info.json` 定义插件元数据与版本清单。
3. 编写 `install.sh` 实现自动化安装、升级与卸载逻辑。
4. 编写 `index.py` 实现后端逻辑，并同步补齐 `lang/` 下 6 语种翻译文件。

### 插件大版本升级迁移规范（Migration Pipeline）

插件涉及配置微调、SQLite 表结构升级或 Systemd 重载时，推荐遵循版本跃迁单次自愈模式：

```python
CURRENT_PLUGIN_VERSION = '2.0'

def getPluginVersionFile():
    return getPluginDir() + '/plugin_version.pl'

def _migrate_1_to_2(version=''):
    return upgradeSelfHealing(version)

PLUGIN_MIGRATION_STEPS = [
    ('2.0', _migrate_1_to_2),
]
```

在 `status()` 入口、初始化函数及 `install.sh` 升级分支中调用 `checkPluginUpgrade()`，迁移成功后原子写入新版本标记，确保跨版本仅执行一次。

### 编码原则

- **保持简单**：遵循 KISS 原则，避免过度工程化。
- **事实优先**：提交 PR 前确保通过静态门禁与受影响模块的回归测试。
- **安全第一**：外部命令优先列表参数传参（`shell=False`），严格校验路径边界与用户输入。

---

## 📝 优缺点总结

### 优点

- **透明度高**：完全开源且代码清晰，用户完全掌握服务器运行细节。
- **性能卓越**：原生 Python 轻量架构，极低常驻内存，响应迅速。
- **迁移友好**：提供业内最完善的 mdserver-web 与宝塔面板平滑迁移及回滚能力。
- **安全性强**：历经五维度系统性安全审计与加固，具备生产级防护基准。

### 缺点

- **生态规模**：第三方插件数量少于老牌商业面板，但已覆盖 90% 以上主流建站与运维场景。

---

## 🌟 未来方向

1. **声明式发行版适配**：从版本硬编码全面演进为能力探测与声明式依赖清单，加速适配 Debian 14 / EL10 等新系统。
2. **深度监控与智能告警**：扩展更细粒度的资源趋势报表与多通道异常预警通知。
3. **现代应用生态拓展**：持续丰富容器编排模板、Node.js / Go 等现代开发运行时支持。
4. **持续自动化安全门禁**：不断强化 CI/CD 静态分析、依赖审计与零信任发布流水线。

---

**御风面板** 致力于成为 Linux 面板界的一股清流，感谢每一位用户的支持！

[English Documentation](README.md) | [GitHub 仓库](https://github.com/clhome/bt_simple) | [📖 零基础图文说明书](文档/御风面板说明书/说明书.md) | [WIKI 文档](https://github.com/clhome/bt_simple/wiki)
