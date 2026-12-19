<p align="center">
  <img src="https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/yflogo.webp" width="360" />
  <h3 align="center">Yufeng Panel (BtSimple)</h3>
  <p align="center">A lightweight, security-hardened Linux server management panel built with Python</p>
  <p align="center">
    <b>English</b> | <a href="README_cn.md">简体中文</a>
  </p>
  <p align="center">
    <img src="https://img.shields.io/badge/License-Apache--2.0-green.svg" />
    <img src="https://img.shields.io/badge/Python-3.7+-blue.svg" />
    <img src="https://img.shields.io/badge/OS-Linux-orange.svg" />
    <img src="https://img.shields.io/badge/i18n-6_Languages-brightgreen.svg" />
  </p>
</p>

---

## 🚀 Introduction

> 💡 **Beginner's Guide**: If you are new to Linux servers and panel operations, we strongly recommend reading our [📖 Illustrated User & Operations Manual (Chinese)](文档/御风面板说明书/说明书.md).

**Yufeng Panel (BtSimple)** is a fully open-source, lightweight Linux server management panel originated from [mdserver-web](https://github.com/midoks/mdserver-web). Adhering to the **KISS (Keep It Simple, Stupid)** principle, it strips away bloatware and ad popups to focus squarely on website hosting, database operations, container management, real-time monitoring, and defense-in-depth security hardening.

The entire codebase has undergone a comprehensive **5-dimension overhaul (Security, Reliability, Stability, Resource Footprint, and Execution Efficiency)**—scaling effortlessly from `1C512M` low-RAM VPS instances to `32C64G` production servers—with full 6-language internationalization (`zh-CN`, `zh-TW`, `en`, `de`, `fr`, `it`).

![Login Page](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260630174158629.png)

### ✨ Feature Overview at a Glance

| Module | Core Capabilities |
| --- | --- |
| **🌐 Websites & Runtimes** | One-click deployment for OpenResty (up to 1.31.9.1 + online version sync), PHP 8.2+ security baseline, MySQL/MariaDB LTS, and Redis series; single-port (80/443) panel & site coexistence, 90-day free ACME SSL auto-renewal, and one-click site takeover/restore |
| **🐳 Containers & Modern Stacks** | Docker Manager (live container CPU/RAM/Disk/Net & Disk I/O stats, visual Mirror accelerator & failover retries, storage breakdown & one-click data-root hot migration); built-in `uv` Python Multi-Version Manager, containerized PostgreSQL, and JDK Manager |
| **🛡️ Defense-in-Depth Security** | Source-level backdoor audit, Ed25519 release signing, bcrypt passwords, minimum TLS 1.2, ED25519 SSH keys, Web/SSH full-link login auditing; coupled with Yufeng OP Firewall 1.7.3 + F2B 1.3.0 kernel-level banning covering Java4Shell / Spring / PHP exploits |
| **📊 Monitoring & Daily Ops** | Real-time & historical charts for CPU, Memory, GPU, Network Traffic, and Disk I/O; multi-tab drag-and-drop File Manager; modal-based Cron Jobs (cloud holiday/workday/trading-day schedules); Disk Cleaner with live `systemd-journald` config; WebSSH terminal |
| **⚡ Ultra-Light & Seamless Migration** | Low resident memory, on-demand lazy loading + CDN/local fallback, non-blocking O(1) telemetry & incremental caching; seamless one-click migration and rollback from **Baota Panel (BT.CN)** and **mdserver-web** |

![Dashboard](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/index.webp)

---

## 🧩 Core Features in Detail

### 🛡️ 1. Enterprise Defense-in-Depth Security

- **Source-Level Audit & Signed Supply Chain**: Thoroughly audited to remove dangerous calls and backdoor risks. Official releases ship with **Ed25519 signatures, `SHA256SUMS`, CycloneDX SBOM, and hashed `requirements.lock`**, enforcing **fail-closed** verification on both fresh installs and self-upgrades.
- **Full-Stack Security Hardening**:
  - Password hashing upgraded to `bcrypt`; panel HTTPS enforces minimum **TLS 1.2** (standard domain ACME certificates recommended).
  - Isolated namespace loading for plugin callbacks; strict whitelist validation & auto-rollback for Nginx/OpenResty proxy/redirect/hotlink/rate-limit configs; global CSRF (enforced even with Basic Auth), SSRF protection (blocking private ranges & cloud metadata `100.64.0.0/10`), `--` option-injection guards for archives, and full XSS escaping in audit logs & recycle bin.
  - Eliminated plaintext CLI password exposure across MySQL, MariaDB, PostgreSQL, and OpenResty plugins in favor of environment variables and stdin pipes.
- **Modern ED25519 SSH Keys**: Upgraded Root SSH key generation to **ED25519** (`ssh-keygen -t ed25519`) with automatic `/root/.ssh/authorized_keys` syncing and `700`/`600` permission enforcement—natively compatible with Debian 12+, Ubuntu 22.04+, and RHEL 9+, plus anti-lockout warnings before disabling password login.
- **Yufeng OP Firewall 1.7.3 + F2B 1.3.0 Kernel Co-Defense**:
  - Supports **per-site individual rule toggles**, a dedicated `SCAN` scanner-blocking column, inline footer **Config Self-Check / One-Click Repair**, and busy-state anti-double-click protection; verifies active runtime files after every save to prevent "false success", archives stopped site rules without loss, and performs zero-downtime smooth reloads.
  - Built-in high-risk honeypots targeting Java/Spring Boot DevTools, Actuator, and path traversal trigger instant reputation blacklisting and kernel-level (iptables/nftables) all-port banning via Fail2ban; includes official search engine spider IP/UA whitelists (Google IPv4/IPv6, Bing, Baidu, ByteDance) to protect SEO rankings; `upgradeRules()` safely merges new rules while 100% preserving custom user rules.
- **JDK Manager 1.3 & Java4Shell (CVE-2026-114938) Hardware-Aware Defense**: Detects exact JDK patch versions and probes `/proc/cpuinfo` instruction sets to distinguish ARM64/non-VBMI immunity vs. x86+VBMI exposure; offers one-click global `-XX:-UseBASE64Intrinsics` mitigation and Adoptium silent hot upgrades with automatic `cacerts` migration, synced with dashboard security checks and the message center.
- **Full-Link Login Auditing & Double-Confirmation Safeguards**: Dashboard "Recent Login Logs" tracks Web and SSH logins (with multi-channel IP geolocation, browser timezone adaptation, and multi-filter audit modal); uninstalling software or deleting MySQL databases requires typing the target name, and plugin removal defaults to packing a backup into `/www/backup`.

![Security Center](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260630174852542.png)

### 🌐 2. Website Hosting, Single-Port Coexistence & Runtimes

- **OpenResty 1.31.9.1 & Unified Online Version Sync**:
  - Unified build recipe with automatic HTTP/3 support, dual-channel source fetching (Official + GitHub Releases) with integrity validation, pre-upgrade config checks, automatic rollback on start failure, binary version cross-checking, missing PHP stub self-healing, and `flock` concurrency locking.
  - Unified nightly task `[勿删]御风软件版本在线同步` tracks upstream JDK and OpenResty releases, surfacing non-intrusive upgrade badges across the App Store, Dashboard cards, and OpenResty page (never auto-restarting production services without consent) with automatic UI refresh upon completion.
- **Single-Port (80/443) Panel & Website Coexistence**: Purpose-built for enterprise intranets or strict security groups where only ports 80/443 are open. `yf 33` / `yf proxy` uses a "Server-level `if` + HTTP 418 internal named routing + Cookie gatekeeper" architecture—leaving existing site `location` blocks untouched, preventing `duplicate location "/"` rewrite conflicts, exempting `/.well-known/acme-challenge/` for ACME renewals, and auto-syncing on panel port/entrance/SSL changes.
- **Rich Website Management & 90-Day Free Panel SSL**: Website tables display daily traffic estimates, active PHP version, and remaining SSL validity days; supports scanning backup `site.db` files for one-click site list migration; panel SSL supports one-click 90-day free Let's Encrypt / ACME issuance and renewal.
- **Curated Runtimes & Safe Upgrades**:
  - Integrates OpenResty, PHP (8.2+ security baseline with one-click force-kill recovery), MySQL / MariaDB (LTS-only catalog with same-major backup-and-rollback upgrades), Redis (3 series: 7.2 / 8.2 / 6.2 with automatic latest patch resolution), and MongoDB.
  - App Store highlights official curated plugins by default, with a top-right toggle to reveal custom/third-party plugins marked with a `(Third-Party)` badge, plus a one-click package cache cleaner.

### 🐳 3. Containers & Modern Development Stacks

- **Smart Docker Container Management**:
  - **Live Resource Telemetry**: Compact container table displays real-time CPU, Memory, and Disk usage; detail panels expose writable layer, virtual size, log size, Network I/O, and Disk I/O.
  - **Storage Control & One-Click Hot Migration**: Visual breakdown of Docker root, image, and container usage with one-click Docker data directory hot migration (pre-flight disk space checks + automatic rollback).
  - **Mirror Accelerator & Pull Failover**: Visual registry mirror management with automatic node failover retries on image pull failures.
- **Yufeng Python Multi-Version Manager (powered by `uv`)**: Ultra-fast multi-version Python installation and isolated `.venv` project environment creation (auto-labeled with project name prompt), complete with built-in multilingual guides and anti-deletion guards.
- **Containerized PostgreSQL Manager**: One-click Docker-isolated PostgreSQL deployment with instant public/local network toggle (`0.0.0.0` / `127.0.0.1`), live CPU/RAM metrics, online password & port reconfiguration (with port-conflict checks), and scheduled lock-free hot backups/restores.
- **Linux System Optimizer & Journald Log Governance**: Visual kernel & sysctl tuning; Disk Cleaner features a standalone "Log Config" menu to inspect and tune `systemd-journald` (`SystemMaxUse` / `MaxRetentionSec`) live.

![System Details](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260630174623767.png)

### 📊 4. Real-Time Monitoring, File Manager & Cron Jobs

- **Comprehensive Telemetry & History**:
  - Tracks CPU, Memory, Load, **GPU status & historical trend charts**, Network Traffic, and Disk I/O; enlarged dashboard traffic/IO charts for clearer visualization, with automatic polling circuit-breaking on non-GPU hosts.
  - Batched single-transaction metric writes and automatic equidistant downsampling (>600 points) keep disk writes minimal and long-range charts smooth.
- **Multi-Tab File Manager**:
  - Browser-style **multi-tab** directory browsing with local state persistence and full-screen recursive drag-and-drop uploads.
  - **Pre-Upload Diff List**: Displays detailed counts, prominent `(Will Overwrite)` alerts, and side-by-side size comparisons (`18.1KB <= 17.56KB`); supports copying full paths, clean long-filename/symlink rendering, and `os.lstat()` protection against symlink loops.

![Multi-Tab](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260605164326823.png)

![File Manager](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260605164605516.png)

- **Modal-Based Scheduled Tasks**:
  - JSON import/export, fuzzy search, multi-field sorting, and cloud calendar policies (holidays, workdays, stock trading days).
  - Critical system tasks (`[勿删]` prefix) are strictly protected from deletion/modification with a green "System Task" badge; log viewer features auto-expanding height, 5s auto-refresh, and instant popup on execution.

![Cron Jobs](https://raw.githubusercontent.com/clhome/bt_simple/master/文档/御风面板说明书/说明书.assets/image-20260605163440643.png)

### ⚡ 5. Peak Performance, Polish & Production Reliability

- **Refined UI & Custom Navigation**: Frosted Glassmorphism dashboard cards with tactile micro-interactions; dashboard quick-launch software grid expanded to 6 columns (**up to 18 tools**); customizable left sidebar drag-and-drop ordering backed by in-memory cache + JSON persistence (zero disk I/O per page load).
- **Lean Resource Footprint**:
  - Modernized to jQuery 3.7.1 & CodeMirror 5.65.16; 336KB ECharts lazy-loaded only on Dashboard & Monitoring pages; Staticfile CDN with millisecond local fallback (fully usable offline/LAN).
  - Non-blocking `getCpuInfo`, O(1) NIC stats extraction, process-level static OS/CPU caching, startup i18n scan removal (saving 15–25MB resident RAM), and incremental API caching (see `scripts/bench/README.md` for reproducible benchmarks).
  - **Upgraded GitHub Mirror Speed Probe**: Switched to 512KB Range probes against fixed Release assets, direct-connection fast-pass, parallel mirror benchmarking, and 30-minute disk caching.
- **Production Reliability & Self-Healing**:
  - `panel_task.py` separates Watchdog / Heavy Tasks / Slow Patrol into 3 independent channels with worker auto-recovery and graceful `SIGTERM` shutdown; service stop scripts verify PID files & `/proc/<pid>/cmdline` to never kill unrelated host services.
  - Per-`sid` WebSSH isolation with instant disconnect cleanup; automatic SQLite rollback on write errors; pre-upgrade disk-space checks and same-filesystem atomic swaps in `deploy.sh`.

---

## 🆕 Latest Updates

> Performance percentages and speedup figures reflect **author benchmark** (author local test) results and are **environment-dependent** (varies by hardware and dataset size); reproducible scripts are available in `scripts/bench/README.md`.

- **Full-Project 5-Dimension Overhaul (2026-12)**: Completed comprehensive P0/P1/P2 hardening across **Security, Reliability, Stability, Resource Footprint, and Efficiency**:
  - **Security**: Isolated plugin callback loading, Nginx/OpenResty config injection & redirect traversal fixes, audit/recycle-bin XSS escaping, CSRF enforcement under Basic Auth, trusted-proxy right-to-left `getClientIp`, SSRF blocking for `100.64.0.0/10`, `--` archive option-injection guards, and removal of CLI plaintext passwords in database/OpenResty plugins.
  - **Reliability & Stability**: Strict PID/cmdline checks in stop scripts preventing host process misfires; removed shared mutable request state from site singleton; hardened 3-channel `panel_task.py` daemon with graceful shutdown; per-`sid` WebSSH cleanup; SQLite write-error rollback; atomic `deploy.sh` upgrades with disk space pre-checks.
  - **Performance & Low Memory**: Eliminated uncached per-request DB/stat calls and `SELECT 1` probes; process-cached OS/CPU static info; single-transaction monitor inserts & >600-point downsampling; removed full i18n JSON scan at startup (saving 15–25MB RAM); background-tab polling pause, non-GPU circuit breaker, and fast-fail directory size calculation.
- **Docker Live Container Resource Telemetry & UI Polish (2026-12)**: Added compact real-time CPU / Memory / Disk columns to the container list and detailed writable layer, virtual size, log size, Network I/O, and Disk I/O metrics in container details.
- **Dashboard Traffic/IO Charts & Python Manager Polish (2026-12)**: Enlarged dashboard Network Traffic and Disk I/O charts for better readability; added built-in multilingual feature guides to the `uv`-powered Python Multi-Version Manager.
- **OpenResty 1.31.9.1, Unified Online Version Sync & Service Self-Healing (2026-11~12)**:
  - Added **OpenResty 1.31.9.1** (10 upstream security fixes) with a single shared build recipe; introduced the unified nightly task `[勿删]御风软件版本在线同步` (JDK + OpenResty) with 3-place upgrade hints and automatic post-upgrade UI refresh.
  - Added pre-upgrade config checks, automatic rollback on start failure, binary version cross-verification, missing PHP stub self-healing, `flock` locking, and graceful orphan worker cleanup.
  - Refactored GitHub mirror speed probes to 512KB Range parallel probing with 30-minute caching and direct-connection bypass.
- **GPU Historical Monitoring, Journald Log Config & 18-Slot Dashboard Grid (2026-12)**:
  - Added GPU metric persistence and historical charts on the Monitor page; added a dedicated "Log Config" menu in Disk Cleaner for live `systemd-journald` tuning; expanded dashboard quick software slots from 12 to 18.
- **Yufeng OP Firewall 1.7.3 & F2B 1.3.0 Granular Site Controls (2026-11~12)**:
  - Added per-site rule toggles, standalone `SCAN` column, footer "Config Self-Check / One-Click Repair", busy-state anti-double-click, post-save runtime verification against false successes, stopped-site config archiving, zero-downtime smooth reloads, Spring/Java/PHP honeypots coupled with F2B kernel banning, and official SEO crawler whitelists.
- **Recent Milestone Plugins & Capabilities**:
  - **Dashboard "Recent Login Logs" Security Audit**: Full-link Web & SSH login tracking with multi-channel IP geolocation, timezone adaptation, multi-filter modal, and 60s SWR instant load.
    ![login_log](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/login_log.webp)
  - **Yufeng Python Multi-Version Manager 1.0 (`uv`)**: Rapid multi-version Python provisioning, project `.venv` isolation, and anti-deletion guards.
    ![python](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/python.webp)
  - **Containerized PostgreSQL Manager 1.0**: Docker-isolated PostgreSQL instances with dynamic network toggles, online password/port edits, live CPU/RAM metrics, and automated hot backups.
    ![pg_docker](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/pg_docker.webp)
  - **Linux System Optimizer 1.0 & Docker Data-Root Hot Migration**: Visual system tuning and safe Docker storage migration with rollback.
    ![System Optimization](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/linux_sys_opt.webp)
    ![docker migration](https://raw.githubusercontent.com/clhome/bt_simple/master/%E6%96%87%E6%A1%A3/%E5%BE%A1%E9%A3%8E%E9%9D%A2%E6%9D%BF%E8%AF%B4%E6%98%8E%E4%B9%A6/%E8%AF%B4%E6%98%8E%E4%B9%A6.assets/一键迁移docker目录.webp)

---

### Functional Outbound Network Request List

BtSimple is **not zero network dependency**. All outbound requests below are strictly functional (updates, runtime provisioning, metadata lookups), with zero covert telemetry or remote control channels. **Air-gapped, intranet, or strict-egress environments should evaluate each item before deployment.** Panel Settings provides a "Disable Third-Party Outbound Requests" toggle (`disable_ext_net`, default `no`); installation counter telemetry can be disabled via `YF_NO_TELEMETRY=1`.

| Scenario | Destination / Target | Description |
| --- | --- | --- |
| Panel Installation / Updates | `panel.yftec.top`, `raw.githubusercontent.com`, `gh-proxy.org` / `ghfast.top` (authoritative list in `scripts/proxies.list`) | `deploy.sh` fetches release archives and code; critical artifacts enforce Ed25519 signature checks |
| Runtime / Plugin / Version Sync | Official distro repos, Aliyun / Tsinghua mirrors, Remi / sury / ondrej, `openresty.org`, `download.redis.io`, Adoptium API | Accessed on demand during environment installs or scheduled version syncs |
| Frontend Static Assets | Staticfile CDN | Core JS/CSS loads from CDN with automatic local server fallback (**offline / LAN compatible**) |
| Cron Holiday / Workday Policy | `timor.tech` Holiday API | Accessed only when cloud calendar policies are enabled |
| Login Logs / Probe Geolocation | `ip-api.com`, `whois.pconline.com.cn`, `ipinfo.io` | Multi-channel fallback; failures never impact authentication |
| Installation Complete Counter | `www.yftec.top` Counter API | Single request on install finish to display user count (no server/panel data sent; origin IP visible). Disable via `YF_NO_TELEMETRY=1`. |

---

## 🐧 System Compatibility

> For the detailed per-component validation matrix (Panel / OpenResty / PHP / MySQL), see [`compatibility.md`](compatibility.md).

### ✅ Verified & Supported

| Distribution Family | Verified Versions | Panel | OpenResty | PHP | MySQL |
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
| Amazon Linux | Detection & installation adapted | ✅ | ✅ | ✅ | ✅ |
| Anolis OS | Mapped to RHEL branch | ✅ | ✅ | ✅ | ✅ |

> Debian derivatives (Deepin, Raspbian, etc.) automatically follow the Debian branch via `ID_LIKE=debian`.

### ⚠️ Pending Adaptation & Component Version Policies

The panel **can be installed and run** on the following distributions, though known gaps remain before full matrix certification.

#### Debian 13 (trixie) — Core System Packages Adapted

| Item | Location | Status & Description |
| --- | --- | --- |
| `libncurses5` / `libncurses5-dev` | ~~`scripts/install/debian.sh:69`~~ ✅ | Adapted: Debian 13 switches to `libncurses-dev` |
| `libpcre3` / `libpcre3-dev` | ~~`scripts/install/debian.sh:73`~~ ✅ | Adapted: Debian 13 switches to `libpcre2-dev` |
| `libaio1` | ~~`scripts/install/debian.sh:69`~~ ✅ | Adapted: Debian 13 switches to `libaio1t64` (symlink fallback preserved) |
| `which` Command Dependency | ~49 calls across repo ✅ | Adapted: Debian 13 explicitly installs `which` (idempotent) |
| Panel Update Detection | ~~`web/utils/system/update.py:34`~~ ✅ | Adapted: Prefers `packaging.version`, falls back to `distutils` |
| Python 3.13 Dependency Branch | `requirements.txt` / `version/` ✅ | Adapted: Added `version/r3.13.txt` |
| Docker Image | `docker/Dockerfile.debian13` ✅ | Adapted: Added `debian:13-slim` variant alongside Debian 12 base |

#### Runtime Component Version Policies (LTS & Security Baseline)

- **MySQL (LTS Only)**: Catalog retains **LTS** releases (`5.7` / `8.0` / `8.4` / `9.7`); EOL (5.5/5.6) and Innovation releases (8.2/8.3/9.0~9.4) are delisted. Existing installs receive a one-click **same-major LTS upgrade** (full `/www/server/mysql` backup first, automatic rollback on start/check failure; cross-major upgrades refused). Guards: `testsuite/test_mysql_min_install_branch.py`, `testsuite/test_mysql_lts_upgrade.py`.
- **MariaDB (LTS Only)**: Catalog retains **LTS** releases (`10.6` / `10.11` / `11.4` / `11.8`); Rolling releases are delisted with one-click nearest-LTS upgrades. `10.6` reached EOL on 2026-07-06 and prompts upgrading to `10.11`. Guard: `testsuite/test_mariadb_lts_upgrade.py`.
- **Redis (3 Series with Auto Patch Resolution)**: Consolidated into **`7.2` (Recommended) / `8.2` (LTS) / `6.2` (Lightweight 512MB)**, dynamically resolved to the latest upstream patch via `web/core/redis_release_index.py` (12h cache + fallback). Same-major upgrades include backup & auto-rollback; downgrades and cross-major jumps are refused. Guard: `testsuite/test_redis_version_series.py`.
- **PHP (Minimum 8.2 Security Baseline)**: To mitigate critical unpatched CVEs (e.g., CVE-2026-109618 / 109619), EOL branches below 8.2 (5.x / 7.x / 8.0 / 8.1) are delisted; only actively supported **`8.2` / `8.3` / `8.4` / `8.5`** are offered. Guards: `testsuite/test_php_cve_version_floor.py`, `testsuite/test_php_security_baseline.py`.

#### Other Pending Distributions

| Distribution | Known Gaps & Notes |
| --- | --- |
| **Debian 14 / Ubuntu 26.04** | Inherits Debian 13 notes; MySQL toolchain branch hardcoded to Debian 13, `libaio1t64` rename in `scripts/install/ubuntu.sh`, sury/ondrej coverage unverified |
| **EL10 (CentOS/Alma/Rocky 10)** | `scripts/install/rhel.sh` hardcodes Remi `el9`; EL10 package lists & third-party repo availability pending |
| **Fedora 33+ / openEuler 24.x+** | Not yet in `compatibility.md` validation matrix; newer Remi repos unverified |
| **Alpine Linux** | `scripts/getos.sh` lacks an `Alpine` branch; plugin ecosystem unverified |
| **Aliyun / Alibaba Cloud Linux** | Anolis-based images map to RHEL automatically; `ID=alinux`/`aliyun` requires `scripts/install/aliyun.sh` (can symlink to `rhel.sh`) |

### ❌ Explicitly Unsupported (EOL)

| Distribution | Enforced Location | Description |
| --- | --- | --- |
| CentOS 6 and older | `deploy.sh:314` | Explicitly rejected |
| Debian 9 and older | `deploy.sh:330` | Explicitly rejected (Requires ≥ Debian 10) |
| Ubuntu 16.04 and older | `deploy.sh:322` | Explicitly rejected (Requires ≥ Ubuntu 16) |
| 32-bit Architectures | `deploy.sh:283` | 64-bit systems only |

### ⏳ Python <3.9 Deprecation Schedule

Transitional Python <3.9 support (for CentOS 7 / Debian 10) is scheduled for **End of Life on 2027-06-30**, when all `python_version < '3.9'` branches in `requirements.txt` will be removed. Please upgrade to **Python ≥3.9** before this date.

> 🧭 **Compatibility Direction**: Transitioning from hardcoded version branches to capability detection + declarative manifests—see [`文档/Debian-Ubuntu全版本适配方案.md`](文档/Debian-Ubuntu全版本适配方案.md).

---

## 🛠️ Usage & Installation

### 1. One-Click Installation / Migration

#### Dedicated Server Installation (Recommended)

Single command to install, upgrade, or migrate with automatic region detection and mirror routing:

```bash
curl https://panel.yftec.top/deploy.sh | bash
```

#### GitHub Direct Installation

```bash
curl https://raw.githubusercontent.com/clhome/bt_simple/refs/heads/master/deploy.sh | bash
```

#### 🇨🇳 Mainland China Mirror Proxy

```bash
curl https://gh-proxy.org/https://raw.githubusercontent.com/clhome/bt_simple/refs/heads/master/deploy.sh | bash
```

#### 🔐 Pre-Installation Verification (Strongly Recommended)

`deploy.sh` runs as **root**. Always verify its SHA-256 checksum before executing:

```bash
# 1) Download without executing
curl -fsSLo deploy.sh https://raw.githubusercontent.com/clhome/bt_simple/refs/heads/master/deploy.sh
# 2) Compute local SHA-256
sha256sum deploy.sh
# 3) Compare against deploy.sh.sha256 from the matching GitHub Release before running
bash deploy.sh
```

> Installation is **fail-closed** by default: `deploy.sh` verifies Ed25519 signatures on signed release packages and aborts if verification fails or the public key is missing. Only in verified signature-free environments should you explicitly bypass with `YF_REQUIRE_SIGNATURE=0 bash deploy.sh` (logged to `/var/log/bt_simple_deploy.log`).

#### Smooth Migration from Baota Panel (BT.CN) 🚀

1. **Intelligent Environment Analysis**: Scans installed `MySQL`, `Redis`, `OpenResty`, `PHP`, and `PostgreSQL` versions before stopping Baota services and installs required utilities (`zstd`, `unzip`).
2. **Safe Isolation & Conflict Prevention**: Cleanly stops old MySQL to avoid locks, backs up conflicting directories (e.g., `mysql_bt_bak`), and cleans blocking `user.ini` files.
3. **Automatic Website List Import**: Parses Baota's database and imports site records (names, paths, notes, timestamps) into BtSimple.
4. **MySQL Database Migration**: Requires **matching source and target MySQL versions**. Run via `[Panel Settings -> Database Migration]` or CLI *(Caution: overwrites current database)*:

   ```bash
   bs migrate_restore
   # Or run `yf` / `bs` and select (30) Restore BT MySQL Data
   ```

### 2. Backup and Rollback

#### Manual Backup (Recommended)

```bash
tar -czf /www/backup/bt_simple_data_$(date +%Y%m%d).tar.gz /www/server/yufeng_panel/data
```

#### Automated Panel Database Backup & Restore

The panel database `data/panel.db` is **automatically backed up daily** by the task daemon (retaining the latest 14 snapshots):

- Directory: `/www/backup/panel_db/` (`panel_db_YYYYmmdd_HHMMSS.db`), created via SQLite Online Backup API.
- Manual trigger: `python3 panel_task.py backup_panel_db`.

Restore steps (**stop the panel before replacing**):

```bash
yf stop                                                      # 1. Stop panel & task daemon
cd /www/server/yufeng_panel/data                             # 2. Clear stale journal/lock files
rm -f panel.db-wal panel.db-shm panel.db-journal
mv panel.db panel.db.broken                                  # 3. Archive broken DB (recommended)
cp /www/backup/panel_db/panel_db_20260101_030000.db panel.db # 4. Restore from snapshot
chown www:www panel.db                                       #    Preserve ownership
yf start                                                     # 5. Start panel & verify
```

#### One-Click Rollback & Uninstallation

```bash
# Roll back to the previous stable panel version (creates a reversible pre-rollback snapshot)
yf rollback

# Roll back to pre-migration mdserver-web / Baota Panel state
bash deploy.sh rollback_mw
bash deploy.sh rollback_bt

# Uninstall panel (preserves website files)
bash deploy.sh uninstall
# Or
yf uninstall
```

### 3. Command Line Interface (`yf`)

The built-in `yf` CLI (aliased to `bs` and `mw`) simplifies SSH administration:

- `yf default`: Display default login credentials, security entrance, and URLs.
- `yf stop / start / restart`: Panel service lifecycle control.
- `yf update` / `yf rollback`: Safe incremental upgrade and one-click rollback.
- `yf proxy` / `yf proxy status` / `yf proxy off`: Single-port (80/443) coexistence wizard, health check, and disable.
- `yf repair`: Self-check and one-click repair (database, services, permissions, proxy coexistence).

```sh
root@debian:/root# yf
======================== Yufeng Panel CLI Tools ========================
(1)    Restart Panel Service            (2)    Stop Panel Service
(3)    Start Panel Service              (4)    Reload Panel Service
(5)    Modify Panel IP                  (6)    Modify Panel Port
(7)    Disable Security Entrance        (9)    Force Kill All Tasks (Fix Stalled)
(10)   View Panel Default Info          (11)   Modify Panel Password
(12)   Modify Panel Username            (13)   Show Panel Error Log
(14)   Disable Panel Access             (15)   Enable Panel Access
(16)   Repair Panel Service             (20)   Disable BasicAuth
(21)   Unbind Domain Name               (22)   Unbind Panel SSL
(23)   Enable IPv6 Support              (24)   Disable IPv6 Support
(25)   Open Firewall SSH Port           (26)   Disable Two-Factor Auth (2FA)
(27)   View Firewall Status             (28)   Auto-Sync Firewall Ports
(29)   Auto-Sync Site Configuration     (30)   Restore BT MySQL Data
(31)   Restore BT Website List          (32)   Switch Panel Language
(33)   Single-Port Panel Coexist        (200)  Switch Linux Software Mirrors
(201)  System Benchmark Test            (202)  SSH Terminal Management
(0)    Cancel
========================================================================
Please enter command number:
```

### 4. Plugin Lossless Upgrade & Version Self-Healing

Core service plugins (MySQL, MariaDB, Redis, PHP, PHP-APT, PHP-YUM) feature a **Single-Pass Self-Healing Migration** engine:

- **Fully Automated**: Runs once automatically on first access/start after a major upgrade—patching SQLite schemas, calibrating Systemd units & PIDs, hardening `LD_LIBRARY_PATH`, and clearing orphan sockets—with zero ongoing overhead.
- **Zero-Touch Data Protection**: Strictly prohibits wiping/renaming existing MySQL/MariaDB data directories or overwriting user `redis.conf`, `php.ini`, `php-fpm.conf`, and pool configs.
- **Manual CLI Trigger**:

  ```bash
  # Check version transition and run single-pass self-healing (0-cost no-op if current)
  python3 plugins/mysql/index.py check_plugin_upgrade
  python3 plugins/mariadb/index.py check_plugin_upgrade
  python3 plugins/redis/index.py check_plugin_upgrade
  python3 plugins/php/index.py check_plugin_upgrade
  python3 plugins/php-apt/index.py check_plugin_upgrade
  python3 plugins/php-yum/index.py check_plugin_upgrade
  # Replace check_plugin_upgrade with upgrade_self_healing for a full manual report
  ```

---

## 👨‍💻 Development Guide

Contributions are welcome! The codebase is modular and easy to navigate.

### Directory Structure

- `web/`: Panel frontend & backend core (Flask + Gunicorn `gthread`).
- `plugins/`: Modular plugins (`info.json`, `install.sh`, `index.py`, UI templates, and 6-language i18n packs).
- `scripts/`: Installation, uninstallation, mirror probing, version sync, and maintenance scripts.
- `testsuite/`: Automated test & static quality gate suite (run `python testsuite/run_all.py --static` before committing).

### Plugin Development Workflow

1. Create a plugin directory referencing `plugins/simple-plugin`.
2. Define metadata and version catalog in `info.json`.
3. Implement installation, upgrade, and removal logic in `install.sh`.
4. Implement backend actions in `index.py` and keep all 6 language files under `lang/` in sync.

### Plugin Major Version Migration Pipeline

For schema updates, config calibrations, or Systemd reloads across major versions, adopt the single-pass migration pattern:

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

Invoke `checkPluginUpgrade()` in `status()`, initialization routines, and `install.sh` upgrade branches; atomically persist the new version marker upon completion.

### Coding Principles

- **Keep It Simple**: Follow KISS and avoid unnecessary abstraction.
- **Fact-First**: Ensure static gates and relevant regression tests pass before submitting PRs.
- **Security First**: Prefer argument-list execution (`shell=False`), validate path boundaries, and sanitize all external inputs.

---

## 📝 Pros & Cons Summary

### Advantages

- **High Transparency**: Fully open-source and clean codebase—administrators retain complete visibility.
- **Outstanding Performance**: Lightweight Python architecture with minimal memory usage and snappy UI response.
- **Smooth Migration**: Best-in-class migration and rollback paths for mdserver-web and Baota Panel users.
- **Hardened Security**: Systematically audited across 5 engineering dimensions for production-grade defense.

### Limitations

- **Ecosystem Breadth**: Fewer third-party plugins than legacy commercial panels, though covering 90%+ of standard hosting and ops workflows.

---

## 🌟 Future Roadmap

1. **Declarative Distro Adaptation**: Evolve from version-specific branches to capability probing and declarative dependency manifests for faster Debian 14 / EL10 support.
2. **Deep Monitoring & Smart Alerts**: Expand granular resource trend analytics and multi-channel anomaly notifications.
3. **Modern App Ecosystem**: Broaden native templates for container orchestration, Node.js, and Go runtimes.
4. **Continuous Security Gates**: Further strengthen CI/CD static analysis, dependency auditing, and zero-trust release pipelines.

---

**Yufeng Panel (BtSimple)** is dedicated to bringing transparency, security, and simplicity back to Linux server management. Thank you to all our users and contributors!

[English Documentation](README.md) | [简体中文文档](README_cn.md) | [GitHub Repository](https://github.com/clhome/bt_simple) | [📖 Beginner's Manual (Chinese)](文档/御风面板说明书/说明书.md) | [Wiki Documentation](https://github.com/clhome/bt_simple/wiki)
