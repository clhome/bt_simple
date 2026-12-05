<!--
御风运维面板（BtSimple）发布说明模板 / BtSimple Release Notes Template
====================================================================
本文件被 `.github/workflows/release.yml` 作为 GitHub Release 正文模板（body_path）使用。
每次发版必须保留「变更类型 / 升级说明 / 回滚方法 / 完整性校验 / 发布前自检」段落。
-->

<div align="center">

# 🚀 御风运维面板 BtSimple 发布说明

### BtSimple Release Notes

<p>
  <img src="https://img.shields.io/badge/Edition-BtSimple_2.x-blue?style=flat-square&logo=github" alt="Edition" />
  <img src="https://img.shields.io/badge/Security-Zero--Trust-red?style=flat-square&logo=security" alt="Security" />
  <img src="https://img.shields.io/badge/Stability-Self--Healing-orange?style=flat-square" alt="Stability" />
  <img src="https://img.shields.io/badge/i18n-6_Languages-brightgreen?style=flat-square" alt="i18n" />
  <img src="https://img.shields.io/badge/Platform-Linux_x86__64_%7C_aarch64-lightgrey?style=flat-square" alt="Platform" />
</p>

</div>

---

## 变更类型

> 勾选本次发版包含的类型 / Select change types included in this release:

- [x] ✨ 新增功能（Features & Enhancements）
- [x] 🔒 安全加固（Security Hardening）
- [x] 🛠️ 缺陷修复与自愈（Bug Fixes & Self-Healing）
- [x] ⚡ 性能优化（Performance & Stability）
- [x] 🌐 多语言完善（6-Language i18n）
- [ ] ⚠️ 破坏性变更（Breaking Changes）

---

## 升级说明

> 用户升级前须知 / Critical notes before upgrading:

- **升级方式（Upgrade Methods）**：
  - **Web 端**：进入面板 →「设置」→「检查更新」一键平滑升级。
  - **命令行 (CLI)**：在终端执行 `yf update` 完成安全增量更新。
- **数据库结构全自动自愈（Autonomous Database Migration）**：
  - 由内置自愈迁移框架（`web/core/migrations/`）在部署解包后全自动对齐表结构与列定义，**无需任何手工干预**；异常启动时自动重试修复。
- **近期新增功能与重点改进（Recent Highlights）**：
  - **GPU 监控与历史趋势**：系统监控新增 GPU 指标采集与历史记录图表展示。
  - **磁盘清理插件 `journald` 日志治理**：新增独立「日志配置」菜单，支持在线读取与修改 `systemd-journald` 的 `SystemMaxUse` / `MaxRetentionSec` 并实时生效。
  - **首页软件展示扩容至 18 个**：首页快捷软件展示上限由 12 个提升至 18 个，并修正后端计数边界校验。
  - **OP WAF 站点配置可靠性加固**：支持站点级逐条规则开关与配置自检，保存后自动核对运行目录防假成功，停用保留配置平滑重载；内置高危蜜罐联动 F2B 内核级封禁与主流搜索引擎蜘蛛（Google/Bing/百度/字节等）SEO 智能白名单。
  - **单端口 (80/443) 面板与业务站点共存反代**：支持 `yf 33` / `yf proxy`（`status` / `off`），基于 Server 级 `if` + HTTP 418 内部路由 + Cookie 门禁实现零伪静态冲突共存，并豁免 ACME 证书申请与续签路径。
  - **JDK 管理器 Java4Shell (CVE-2026-114938) 防护**：支持指令集暴露面探测、一键全局 `-XX:-UseBASE64Intrinsics` 缓解与 Adoptium 平滑热升级（自动迁移 `cacerts`）。
- **兼容与废弃项（Deprecations & Compatibility）**：
  - 交互式菜单 `yf 0` 严格定义为取消并安全退出；已过时的 PHP 5.2 安装选项（100/101）已废弃移除。

---

## 回滚方法

升级前系统会**全自动**备份至 `/www/backup/yufeng_panel-<时间戳>.tar.gz`（内含面板代码、SQLite 核心数据库 `data/panel.db` 及全部插件）。如需版本回退，直接运行：

```bash
yf rollback      # 一键回滚到上一次升级前的稳定版本
```

- **回滚本身亦可回滚（Reversible Rollback）**：执行回滚前，系统会自动将当前工作状态另存为 `/www/backup/yufeng_panel.prerollback.<时间戳>.tar.gz`，避免不可逆状态丢失。
- **向下兼容容灾（Backward Compatible Data Safeguard）**：老版本代码启动若检测到数据库结构版本更高，仅告警并保持只读兼容，**绝不破坏已有核心业务数据**。

---

## 完整性校验

> 本节由发布流水线自动注入，请勿手动编辑。面板自升级采用 **fail-closed** 机制：Release 正文若缺失有效的 SHA-256 签名校验摘要，将拒绝执行升级。  
> Notice: The sha256 entry below is automatically injected by the CI release pipeline. The self-upgrade engine strictly enforces fail-closed verification.

sha256: __SHA256__

- **自升级包校验和 (In-place Upgrade Package SHA-256)**：对应 `temp/yf.zip`，由发布流水线自动生成并纳入 `SHA256SUMS` 签名。
- **全量独立安装包校验和 (Full Standalone Tarball SHA-256)**：

  `__TARBALL_SHA256__  yf-panel-<版本>.tar.gz`

- **离线验签复核（Local Verification）**：
  `python scripts/tools/yf_release_verify.py --pubkey keys/yf-release.pub --sums dist/SHA256SUMS --sig dist/SHA256SUMS.minisig --file <待验包>`

---

## 发布前自检

- [ ] `python testsuite/run_all.py` 自动化测试套件全绿（含静态代码门禁、安全棘轮与 i18n 校验）
- [ ] release tag 与 `web/version.py` 版本号严格一致（CI 自动化断言阻断）
- [ ] **境内多通道加速代理矩阵可用**：`gh-proxy.com` / `cors.zme.ink` / `gh.ddlc.top` / `ghproxy.net` / `gh.con.sh`
- [ ] **SQLite 结构变更可自愈**：通过 `testsuite/test_db_migration_selfheal.py` 验证存量库自动增量升级与兼容容灾
- [ ] 发布包经 Ed25519 签名完成，且生成 CycloneDX SBOM 与带哈希的 `requirements.lock` 依赖锁

---

## 核心架构特性概览

| 维度                | 核心能力                                                                                                                                                                                                            |
| :------------------ | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **🔒 安全与供应链** | 全仓 Shell 参数化与 `shlex.quote` 转义、`safePath`/realpath 边界校验、参数化 SQL 与前端 XSS 转义、Ed25519 + `SHA256SUMS` + SBOM + `requirements.lock`、面板/SSH 全链路登录审计                                      |
| **⚙️ 可靠与自愈**   | `web/core/migrations/` 自动迁移、双向可逆快照 `yf rollback`、PHP-FPM/phpMyAdmin/Redis/MySQL 巡检自愈、Docker 存储一键热迁移、OpenResty 双通道源码构建熔断校验、`[勿删]` 系统任务防误删                              |
| **⚡ 性能与稳定**   | GeoIP/MaxMindDB FFI 内存安全重构、SQLite 异步批量落盘、C 级 MD5 防 CC、全仓 AJAX `.fail()` 闭环与 60s SWR 缓存、非阻塞 CPU/网卡 O(1) 采集与插件暖缓存                                                               |
| **🌐 多语言与生态** | 覆盖简中 (`zh-CN`) / 繁中 (`zh-TW`) / 英语 (`en`) / 法语 (`fr`) / 德语 (`de`) / 意大利语 (`it`)，配套 `testsuite/run_all.py` 自动化门禁；集成 `uv` Python 多版本、JDK 管理器、PostgreSQL 容器化及系统优化等现代插件 |

---

<div align="center">
  <sub>御风运维面板开源团队 · 守护生产服务器的安全与稳定</sub><br>
  <sub>Crafted by the BtSimple Core Team · Safeguarding servers worldwide.</sub>
</div>
