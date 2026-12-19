<!--
御风运维面板（BtSimple）发布说明模板 / BtSimple Release Notes Template
====================================================================
本文件被 `.github/workflows/release.yml` 作为 GitHub Release 正文模板（body_path）使用。
每次发版必须保留「变更类型 / 升级说明 / 回滚方法 / 完整性校验 / 发布前自检」段落及 sha256 注入点。
-->

<div align="center">

# 🚀 御风运维面板 BtSimple 发布说明

### BtSimple Release Notes

<p>
  <img src="https://img.shields.io/badge/Edition-BtSimple_2.x-blue?style=flat-square&logo=github" alt="Edition" />
  <img src="https://img.shields.io/badge/Security-Defense--in--Depth-red?style=flat-square&logo=security" alt="Security" />
  <img src="https://img.shields.io/badge/Stability-Self--Healing-orange?style=flat-square" alt="Stability" />
  <img src="https://img.shields.io/badge/i18n-6_Languages-brightgreen?style=flat-square" alt="i18n" />
  <img src="https://img.shields.io/badge/Platform-Linux_x86__64_%7C_aarch64-lightgrey?style=flat-square" alt="Platform" />
</p>

</div>

---

## 变更类型 / Change Types

- [x] ✨ 新增功能与体验升级（Features & UX Enhancements）
- [x] 🔒 安全加固与漏洞防护（Security Hardening）
- [x] 🛠️ 缺陷修复与服务自愈（Bug Fixes & Self-Healing）
- [x] ⚡ 性能优化与资源减负（Performance & Low Footprint）
- [x] 🌐 多语言完善（6-Language i18n）
- [ ] ⚠️ 破坏性变更（Breaking Changes）

---

## 升级说明 / Upgrade Notes

### 📦 升级方式 / How to Upgrade

- **Web 端（Web UI）**：进入面板 →「设置」→「检查更新」一键平滑升级（Settings → Check for Updates）。
- **命令行（CLI）**：在终端执行 `yf update` 完成安全增量升级。
- **自动数据库自愈（Autonomous DB Migration）**：`web/core/migrations/` 会在部署解包后全自动对齐表结构与列定义，无需手工干预；异常启动时自动重试修复。

### 🌟 本次核心更新亮点 / What's New

| 模块 / Module | 中文说明 | English Summary |
| --- | --- | --- |
| **🔒 全项目五维度加固** | 完成**安全 / 可靠 / 稳定 / 资源 / 效率**全仓治理：修复插件回调独立命名空间加载、Nginx 站点防配置注入与路径穿越、审计/回收站 XSS、Basic Auth CSRF、SSRF 云元数据拦截、命令行明文密码清理；停服脚本精准校验 PID 防误杀宿主机进程；`panel_task.py` 三通道守护与优雅退出；启动立省 15~25MB 常驻内存。 | Completed full-repo **5-dimension hardening** (Security, Reliability, Stability, Resource, Efficiency): isolated plugin callbacks, Nginx config-injection & traversal fixes, XSS/CSRF/SSRF guards, removal of CLI plaintext passwords, strict PID/cmdline stop scripts, 3-channel `panel_task.py` daemon with graceful shutdown, and 15–25MB startup RAM savings. |
| **🐳 Docker 资源监控与显示优化** | 容器列表新增紧凑型 **CPU / 内存 / 硬盘**实时占用列，详情面板完整展示可写层、虚拟大小、日志大小、网络 I/O 与磁盘 I/O，同步优化表格紧凑排版与视觉层级。 | Added compact live **CPU / RAM / Disk** columns to the Docker container table and detailed writable layer, virtual size, log size, Network I/O, and Disk I/O telemetry in the detail panel with polished layout. |
| **🌐 OpenResty 1.31.9.1 与版本在线同步** | 支持 **OpenResty 1.31.9.1**（含 10 项安全修复）并共享构建配方；新增统一夜间任务 `[勿删]御风软件版本在线同步`（覆盖 JDK + OpenResty），三处入口提示升级且完成后自动刷新界面；内置升级前预检、失败自动回滚、二进制核对、缺失 PHP 占位自愈、`flock` 锁与孤儿 worker 清理；GitHub 测速探针升级为 512KB Range 并行探测 + 30 分钟缓存。 | Added **OpenResty 1.31.9.1** (10 security fixes) with a unified build recipe; introduced nightly task `[勿删]御风软件版本在线同步` (JDK + OpenResty) with 3-place upgrade hints and auto UI refresh; added pre-upgrade checks, auto-rollback, binary verification, PHP stub self-healing, `flock` locking, and fast 512KB Range parallel GitHub mirror probing with 30m cache. |
| **🛡️ OP WAF 1.7.3 站点精细控管** | 支持**站点级逐条规则开关**、独立 `SCAN` 列、页脚内嵌「配置自检 / 一键修复」与忙态防重复点击；保存后核对运行目录防“假成功”，停用站点配置归档不丢失，平滑 `reload` 零中断；内置高危蜜罐联动 F2B 内核封禁与主流搜索引擎 SEO 白名单。 | Added **per-site rule toggles**, standalone `SCAN` column, footer "Config Self-Check / One-Click Repair", busy-state anti-double-click, post-save runtime verification against false successes, stopped-site config archiving, zero-downtime smooth reloads, F2B kernel honeypot co-defense, and official SEO crawler whitelists. |
| **📊 监控图表、日志治理与交互优化** | 新增 **GPU 监控历史采集与趋势图表**；放大并优化首页网络流量与磁盘 I/O 实时图表；首页快捷软件展示上限扩容至 **18 个**；磁盘清理新增独立「日志配置」菜单支持在线管理 `systemd-journald`；`uv` Python 多版本管理器新增内置多语言功能说明。 | Added **GPU historical monitoring & charts**; enlarged and refined dashboard traffic/I/O charts; expanded dashboard quick software slots to **18**; added a standalone "Log Config" menu in Disk Cleaner for live `systemd-journald` tuning; added built-in multilingual guides to the `uv` Python Multi-Version Manager. |
| **🔌 单端口共存与 JDK 防护** | 支持 `yf 33` / `yf proxy` 单端口（80/443）面板与业务站点零冲突共存（豁免 ACME 证书路径）；JDK 管理器支持 **Java4Shell（CVE-2026-114938）**指令集探测、一键全局缓解与 Adoptium 热升级（自动迁移 `cacerts`）。 | Supports `yf 33` / `yf proxy` single-port (80/443) panel & site coexistence (ACME-safe); JDK Manager supports **Java4Shell (CVE-2026-114938)** CPU flag detection, one-click global mitigation, and Adoptium hot upgrades with `cacerts` migration. |

### ⚠️ 兼容与废弃项 / Deprecations & Compatibility

- 交互式菜单 `yf 0` 严格定义为取消并安全退出（`yf 0` strictly cancels and exits cleanly）。
- 低于 PHP 8.2 的 EOL 分支（含 PHP 5.2 菜单项）已下架移除，仅提供活跃维护的 PHP 8.2 / 8.3 / 8.4 / 8.5 安全基线版本（EOL PHP branches below 8.2 have been delisted; only PHP 8.2–8.5 are offered）。

---

## 回滚方法 / Rollback

升级前系统会**全自动**备份至 `/www/backup/yufeng_panel-<时间戳>.tar.gz`（含面板代码、`data/panel.db` 及全部插件）。如需版本回退，直接执行：  
*Before upgrading, the panel automatically creates a full backup under `/www/backup/yufeng_panel-<timestamp>.tar.gz`. To roll back:*

```bash
yf rollback      # 一键回滚到上一次升级前的稳定版本 / Roll back to the previous stable version
```

- **可逆回滚（Reversible Rollback）**：执行回滚前会自动保存当前状态至 `/www/backup/yufeng_panel.prerollback.<时间戳>.tar.gz`，防止不可逆丢失。
- **向下兼容容灾（Backward Compatibility）**：旧版代码若检测到更高版本的数据库结构，仅告警并保持安全兼容，**绝不破坏已有核心业务数据**。

---

## 完整性校验 / Integrity Verification

> 本节由发布流水线自动注入，请勿手动编辑。面板自升级采用 **fail-closed** 机制：Release 正文若缺失有效的 SHA-256 校验摘要，将拒绝执行升级。  
> *Notice: The checksums below are automatically injected by the CI release pipeline. The self-upgrade engine strictly enforces fail-closed verification.*

sha256: __SHA256__

- **自升级包校验和（In-place Upgrade Package SHA-256）**：对应 `temp/yf.zip`，由发布流水线自动生成并纳入 `SHA256SUMS` 签名。
- **全量独立安装包校验和（Full Standalone Tarball SHA-256）**：

  `__TARBALL_SHA256__  yf-panel-<版本>.tar.gz`

- **离线验签复核（Local Signature Verification）**：

  ```bash
  python scripts/tools/yf_release_verify.py \
    --pubkey keys/yf-release.pub \
    --sums dist/SHA256SUMS \
    --sig dist/SHA256SUMS.minisig \
    --file <待验包 / target-archive>
  ```

---

## 发布前自检 / Pre-Release Checklist

- [ ] `python testsuite/run_all.py` 自动化测试套件全绿（含静态代码门禁、安全棘轮与 6 语种 i18n 校验）
- [ ] release tag 与 `web/version.py` 版本号严格一致（CI 自动化断言阻断）
- [ ] **境内多通道加速代理矩阵可用**：`gh-proxy.com` / `cors.zme.ink` / `gh.ddlc.top` / `ghproxy.net` / `gh.con.sh`
- [ ] **SQLite 结构变更可自愈**：通过 `testsuite/test_db_migration_selfheal.py` 验证存量库自动增量升级与兼容容灾
- [ ] 发布包经 Ed25519 签名完成，且生成 CycloneDX SBOM 与带哈希的 `requirements.lock` 依赖锁

---

## 核心架构特性概览 / Architecture Overview

| 维度 / Dimension | 核心能力（中文） | Core Capabilities (English) |
| --- | --- | --- |
| **🔒 安全与供应链** | 全仓参数化 Shell 与 `safePath`/`realpath` 边界校验、全量 XSS/CSRF/SSRF 防护、Ed25519 + `SHA256SUMS` + SBOM + `requirements.lock`、Web/SSH 全链路登录审计 | Parameterized shell execution & `realpath` guards, full XSS/CSRF/SSRF defense, Ed25519 + `SHA256SUMS` + SBOM + `requirements.lock`, and Web/SSH full-link login auditing |
| **⚙️ 可靠与自愈** | `web/core/migrations/` 自动迁移、双向可逆快照 `yf rollback`、三通道守护 `panel_task.py`、OpenResty/PHP/DB 巡检自愈、Docker 存储热迁移、`[勿删]` 系统任务保护 | Autonomous DB migrations, reversible `yf rollback`, 3-channel `panel_task.py` daemon, OpenResty/PHP/DB self-healing, Docker data-root hot migration, and protected system tasks |
| **⚡ 性能与稳定** | 进程级静态缓存与启动低内存、非阻塞 CPU / O(1) 网卡采集、监控单事务落库与 600 点降采样、GeoIP FFI 内存安全重构、C 级 MD5 防 CC、60s SWR 秒开 | Process-cached metadata & lean RAM footprint, non-blocking CPU / O(1) NIC stats, single-txn monitoring & 600-point downsampling, safe GeoIP FFI, C-level MD5 CC defense, and 60s SWR cache |
| **🌐 多语言与生态** | 完整支持 6 语种（`zh-CN` / `zh-TW` / `en` / `de` / `fr` / `it`）；集成 Docker 资源监控、`uv` Python 多版本、JDK 管理器、PostgreSQL 容器化及系统优化等现代插件 | Full 6-language i18n (`zh-CN`, `zh-TW`, `en`, `de`, `fr`, `it`); modern plugin ecosystem including Docker telemetry, `uv` Python manager, JDK manager, containerized PostgreSQL, and system optimizer |

---

<div align="center">
  <sub>御风运维面板开源团队 · 守护生产服务器的安全与稳定</sub><br>
  <sub>Crafted by the BtSimple Core Team · Safeguarding production servers worldwide.</sub>
</div>
