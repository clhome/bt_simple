# op_waf 项目任务与开发规范

## 项目整体描述
op_waf 是基于 OpenResty 和 Lua 编写的 WAF（Web Application Firewall）插件，集成在面板中。它通过拦截恶意请求、限制 CC 攻击、IP 黑白名单过滤等机制，提供对 Web 站点的安全防护。包含在 Nginx 请求阶段的各种规则匹配以及后端的日志落盘（SQLite）。

## 开发规范描述
1. **简洁至上**：恪守 KISS 原则，强调可维护性，避免过度工程化与不必要的复杂设计。
2. **第一性原理**：基于 First Principles Thinking 拆解问题本质，结合工具提升效率。
3. **事实优先**：以事实为最高准则。
4. **渐进式推进**：通过多轮对话逐步明确需求，在任何设计或编码前，必须完成充分调研与问题澄清。
5. **结构化流程**：严格遵循「构思方案 → 审核确认 → 任务拆解 → 实施执行」的流程。
6. **编码规范**：
   - 统一使用 UTF-8 (无 BOM) 格式。
   - 尽量避免直接使用 PowerShell 修改包含中文的文件，使用内置工具（write_to_file/replace_file_content）以保持编码正确。
   - 不要重复造轮子，尽量使用已有函数，保持编程风格统一。

---

## 需求池与 Task List

### 需求 1：优化 IP 匹配性能 (引入 lua-resty-ipmatcher)
- `[x]` 调研确认 IP 规则存储方式（目前使用的是 json/lua 文件，而非 SQLite）。
- `[x]` 编写 `Implementation Plan` 并与用户确认设计方案。
- `[x]` 在 Lua 中引入并初始化 `lua-resty-ipmatcher`。
- `[x]` 编写工具函数，将现有的 `[[start_ip], [end_ip]]` 或单 IP 转换为 CIDR 格式并输入给 `ipmatcher`。
- `[x]` 替换 `waf_common.lua` 和 `init.lua` 中的旧有线性扫描逻辑。
- `[x]` 实现通过 `ngx.shared.DICT` 进行的心跳或版本检测（预留了 `cache_key .. "_version"` 机制）。

### 需求 2：404 封锁策略容易误伤 (中危)
- `[x]` 在 `log.lua` 中增加对常见静态资源后缀（png, jpg, js, css, woff 等）的过滤。
- `[x]` 实现基于 `URI Hash` 的去重逻辑，防止对同一缺失资源的重试导致阈值虚高。
- `[x]` 构建二级报警机制：
  - 1 分钟内 30 次独立 404 -> 触发 5 分钟的警告拦截页面。
  - 5 分钟内 150 次独立 404 -> 直接拉黑 90 分钟（无提示）。
- `[x]` 编写并集成独立的警告页面 HTML 模板。

### 需求 3：动态信誉系统 (高危)
- `[x]` 设计并建立信誉积分池（`ngx.shared.DICT`中维护）。
- `[x]` 实现基于拦截分类的赋权扣分（例如 CC 扣 10 分，UA 异常扣 20 分，注入扣 50 分）。
- `[x]` 信誉归零时直接调用长效拉黑机制（24小时）并记录独立日志，替代有冲突的 SQLite 写操作。

### 需求 4：自动蜜罐 (中危)
- `[x]` 在全局配置中增加“蜜罐”选项，支持用户自定义路径。
- `[x]` 在拦截处理生命周期中增加蜜罐触发检测。
- `[x]` 与信誉系统对接，触碰蜜罐即扣 100 分秒封。设计并建立信誉积分池（`ngx.shared.DICT`中维护）。

### 需求 5：增加面板界面的“封禁地址”管理及一键释放功能
- `[x]` 增强 Nginx `remove_waf_drop_ip` 接口，同时删除信誉分和警告状态等历史污点。
- `[x]` 在 `index.py` 中增加获取被封禁 IP 列表的后端 API (`getDropIpList`)。
- `[x]` 在 `index.py` 中增加获取被封禁 IP 最近日志的后端 API (`getDropIpLogs`)。
- `[x]` 在 `index.py` 中增加释放被封禁 IP 的后端 API (`removeDropIp`)。
- `[x]` 修改 `index.html`，在左侧菜单栏添加“封禁地址”入口。
- `[x]` 在 `js/op_waf.js` 中编写相应的渲染逻辑、弹窗逻辑和释放逻辑。

### 需求 6：优化服务面板交互体验
- `[x]` 在 `index.html` 的服务操作按钮下方，添加关于“重启”和“重载配置”的优雅说明文字。

### 需求 7：防火墙自动放行 SSL 证书申请
- `[x]` 在 `init.lua` 的 `run_app_waf()` 中，所有规则检测之前硬编码放行 `/.well-known/acme-challenge/` 路径，确保 ACME HTTP-01 验证不受 WAF 拦截。

### 需求 8：封禁地址列表增加IP归属及缓存机制
- `[x]` 后端 `index.py` 新增 `getIpLocationBatch` 代理接口。
- `[x]` 后端 `index.py` 新增 `getIpLocation` 代理接口 (单IP查询)。
- `[x]` 前端 `js/op_waf.js` 修改 `wafDropIpList` 表头与布局，增加“IP归属”列。
- `[x]` 前端 `js/op_waf.js` 实现基于 LocalStorage 缓存与批量分片的IP归属获取和渲染逻辑。

### 需求 9：修复恶意 URI 绕过蜜罐问题
- `[x]` 在 `init.lua` 中，修改 `waf_honeypot` 函数以支持对 URI 斜杠的归一化，并放宽路径匹配条件为包含匹配。
- `[x]` 在 `waf/rule/url.json` 中，放宽对敏感文件探测规则的首部限制，允许匹配子目录中的请求。

### 需求 10：修复加入黑名单时 JSON 加载报错问题
- `[x]` 在 `index.py` 的 `autoMakeLuaConfSingle` 和 `autoMakeLuaImportSingle` 方法中增加对读取内容为空或为布尔值（文件不存在）的防御性处理，避免 `json.loads` 抛出 `TypeError` 异常。

### 需求 11：修复黑白名单重复添加的问题
- `[x]` 在 `index.py` 的 `addIpBlack` 和 `addIpWhite` 接口中，增加对传入 IP 规则是否已存在于列表中的校验，拦截重复添加并返回提示信息。

### 需求 12：优化拦截日志详情的“永久拉黑”交互体验
- `[x]` 修改 `op_waf.js` 中的日志详情弹窗逻辑，取消直接点击 IP 即拉黑的隐藏操作。
- `[x]` 在 IP 地址右侧新增红色的“永久拉黑”文字按钮。
- `[x]` 点击“永久拉黑”后弹出专业且详细的二次确认对话框，告知操作影响及后续如何解封（全局配置 ➔ IP黑名单）。

### 需求 13：修复面板 UI 布局与滚动条显示问题
- `[x]` 在 `index.html` 中优化整体 CSS 布局：固定外部容器 `.bt-w-main` 高度，并将滚动条限制在内容区域 `.bt-w-con` 内。彻底解决页面内容过多时滚动条会带动左侧菜单一起滚动，导致左侧下方留白的视觉 Bug。
- `[x]` 为全局页脚水印“衢州御风科技有限公司 出品”添加了 CSS 事件穿透 (`pointer-events: none;`) 并增加半透明白底背景。现在它不仅能完美悬浮在右下角，即便覆盖在如“设置”等按钮上方时，依然能正常阅读，并且鼠标点击动作会直接穿透水印作用于底下的按钮，完美解决了遮挡按键无法点击的问题。

### 需求 14：修复御风OP防火墙封禁地址点击详情报错及IP归属获取不全
- `[x]` 任务 1：修改 `plugins/op_waf/index.py` 中的 `getArgs()` 以直接支持 JSON 字符串反序列化。
- `[x]` 任务 2：在 `plugins/op_waf/index.py` 中添加 `get_location_from_pconline(ip)` fallback 获取函数。
- `[x]` 任务 3：重构 `plugins/op_waf/index.py` 中的 `getIpLocationBatch()`，引入 `pconline` 降级逻辑。
- `[x]` 任务 4：重构 `plugins/op_waf/index.py` 中的 `getIpLocation()`，引入 `pconline` 降级逻辑。
- `[x]` 任务 5：运行测试脚本，验证 WAF CLI 命令无报错。
- `[x]` 任务 6：生成最终的 Walkthrough 文档并清理临时文件。

### 需求 15：修复服务首屏操作说明及规则统计由于前端竞态导致偶尔不显示的问题
- `[x]` 任务 7：在 `plugins/op_waf/index.html` 中注入 `window.pluginSetService` 劫持函数。
- `[x]` 任务 8：在 `plugins/op_waf/index.html` 中剥离并提取 `renderWafAdditionalContent()` 渲染函数。
- `[x]` 任务 9：在 `plugins/op_waf/index.html` 中简化 `renderWafService()`，移去 `setTimeout`。
- `[x]` 任务 10：重新验证页面显示和功能，更新 task.md 与 walkthrough.md。

### 需求 16：扩大 SSL 放行范围至整个 .well-known 目录
- `[x]` 任务 1：修改 `plugins/op_waf/waf/lua/init.lua`，将硬编码放行的 `/.well-known/acme-challenge/` 路径扩大为整个 `/.well-known/` 目录。
- `[x]` 任务 2：验证 Lua 脚本语法及 Nginx 配置。
- `[x]` 任务 3：更新 `task.md` 标记任务完成。

### 需求 17：优化 Curl 拦截控制与平滑迁移
- `[x]` 任务 1：修改 `index.py` 重构站点初始化及配置获取逻辑，全面将 `allow_curl` 改为 `curl_protection` 并支持平滑迁移。
- `[x]` 任务 2：修改 `init.lua` 将 `waf_curl` 挂钩至 `curl_protection` 变量且默认拦截，提供关闭放行逻辑。
- `[x]` 任务 3：修改 `js/op_waf.js` 重构详细配置面板，将 WAF 中的 Curl 开关自表格移至顶栏独立显示。
- `[x]` 任务 4：完成本地功能回归测试。
- `[x]` 任务 5：根据最新用户要求，将 `curl` 开关及统计加回主界面的站点表格配置列表中。
- `[x]` 任务 6：顺带修复并校准主列表各统计项对应的索引错误与数值不显示的 Bug。
- `[x]` 任务 7：配合用户需求，重构 `wafLogs` 以接收 `site` 参数实现点击站点日志时的智能选择与跳转菜单自动激活。

### 需求 18：修复服务面板规则统计的 owPost 未定义报错
- `[x]` 任务 1：修改 `plugins/op_waf/index.html`，将 `renderWafAdditionalContent()` 中的 `owPost` 替换为 `api.postSilent` / `YfPlugin.createApi('op_waf')` 并增加健壮的数据解析。
- `[x]` 任务 2：编写测试用例验证页面逻辑与接口。

### 需求 19：优化服务面板规则统计卡片单行紧凑布局
- `[x]` 任务 1：修改 `plugins/op_waf/index.html`，将 5 个规则卡片改为单行（`flex: 1; min-width: 0;`、`gap: 10px`），缩小卡片尺寸、内边距和字号，防止折行。
- `[x]` 任务 2：更新测试用例并运行测试。

### 需求 20：优化左侧菜单栏灰色底纹及固定弹窗高度
- `[x]` 任务 1：在 `plugins/op_waf/index.html` 中引入 `resetPluginWinHeight(620)`，并为 `.bt-w-main`、`.bt-w-con`、`.bt-w-menu` 锁定固定高度与统一纵向滚动。
- `[x]` 任务 2：在 `plugins/op_waf/index.html` 中优化左侧菜单栏样式（全高灰色底纹 `#f8fafc`，选中项高亮为 `#ffffff` 卡片），并去掉“功能介绍”的 490px 内部滚动。
- `[x]` 任务 3：更新测试用例并运行验证。

### 需求 21：主流搜索引擎优化与防误杀（分步实现三点）
- `[x]` 任务 1：第一步 - 降级防误杀策略与底层引擎修复
  - `[x]` 1.1 修复 `waf/lua/waf_common.lua` 中 `get_ipmatcher` 对字符串/单元素 CIDR 列表的解析支持，确保 Radix 树正确加载所有蜘蛛 IP
  - `[x]` 1.2 在 `waf/config.json` 中增加 `"mode": "downgrade"`
  - `[x]` 1.3 重构 `waf/lua/init.lua` 中 `waf_spider()` 函数，支持 `downgrade`（宽松降级）与 `block`（严格拦截）双模式
- `[x]` 任务 2：第二步 - 扩充并动态同步蜘蛛 IP 库
  - `[x]` 2.1 扩充内置 `waf/rule/spider_ip.json`，补齐字节跳动、华为花瓣、百度、谷歌、必应、360、搜狗等官方最新网段
  - `[x]` 2.2 在 `index.py` 中增加 `getSpiderConf`、`setSpiderMode`、`syncSpiderIp`、`getSpiderIpList`、`addSpiderIp`、`removeSpiderIp` API 接口
  - `[x]` 2.3 在 `tool_task.py` 中增加蜘蛛 IP 定期校验与维护支持
- `[x]` 任务 3：第三步 - 面板前端可视化与交互管理
  - `[x]` 3.1 在 `op_waf.js` 的 `wafGloabl` 全局配置表格中增加“智能蜘蛛白名单”行（开关、状态码、设置按钮）
  - `[x]` 3.2 实现 `setSpiderDialog()` 弹窗：防御模式单选切换（降级防误杀/严格阻断）、IP统计、自定义添加/删除、一键同步官方库
  - `[x]` 3.3 完善语言包国际化词条（zh-CN, zh-TW, en 等）
- `[x]` 任务 4：自动化测试验证与收尾
  - `[x]` 4.1 在 `test/` 编写测试脚本验证 Lua 引擎解析、后端 API 交互及规则重新编译
  - `[x]` 4.2 清理测试阶段临时文件并验收

### 需求 22：御风 OP 防火墙全量多语言适配修复
- `[x]` 任务 1：扩展 6 国语言包字典（`zh-CN.json`, `zh-TW.json`, `en.json`, `de.json`, `fr.json`, `it.json`），补充全局配置防护项描述、服务说明、规则统计及排查出的所有缺失词条。
- `[x]` 任务 2：重构 `plugins/op_waf/index.html` 中的 `renderWafAdditionalContent()`，将服务说明及规则统计全面通过 `pt(...)` 动态生成。
- `[x]` 任务 3：重构 `plugins/op_waf/index.html` 中的 `wafIntro()`，将功能介绍全文各元素全面通过 `pt(...)` 动态生成，并支持原生切换。
- `[x]` 任务 4：修复 `plugins/op_waf/index.html` 中的 `#yufeng-footer` 出品人署名，绑定 `data-i18n` 与 `pt()` 动态国际化。
- `[x]` 任务 5：重构 `plugins/op_waf/js/op_waf.js` 中的 `wafGloabl()` 表格渲染，将所有 `rdata.*.ps` 描述包裹 `pt(...)`，并补全排查出的 30+ 处未包裹 `pt(...)` 的字符串。
- `[x]` 任务 6：编写自动化测试脚本 `test/test_op_waf_full_i18n.py` 进行全面回归验证，清理临时排查文件。

### 需求 23：阶段一 (P0) 核心安全与可用性加固
- `[x]` 任务 1：重构 `waf/lua/init.lua` 中的 `waf()` 入口函数，废除 `waf_run_status`，实现全请求 `pcall` 保护并确保 Fail-Open 故障放行。
- `[x]` 任务 2：加固 `waf/lua/init.lua` 中的 `min_route()`，将管理路由权限校验改为底层网络 IP `ngx.var.remote_addr == "127.0.0.1"`，封堵通过 X-Forwarded-For 伪造头部绕过。
- `[x]` 任务 3：重构 `waf/lua/init.lua` 中的 `waf_cc()` 频次限制与 Token 算法，废除拼接随机 query/ua/cookie 的高熵哈希，改为基于 IP 及 IP+规范化路径聚合适配，杜绝随机参数绕过与内存耗尽 DoS。
- `[x]` 任务 4：加固 `plugins/op_waf/index.py` 中的 `getSafeLogs()` 接口，增加文件名安全过滤并使用 `with open(...)` 防止路径穿越与 FD 句柄泄露。
- `[x]` 任务 5：编写自动化回归测试脚本 `test/test_op_waf_p0_security.py` 并验证阶段一成果。

### 需求 24：阶段二 (P1) 并发竞态与执行性能重构
- `[x]` 任务 1：清理 `waf/lua/waf_common.lua` 和 `waf/lua/init.lua` 中所有未声明 `local` 的隐式全局变量，消除并发协程污染与竞态。
- `[x]` 任务 2：重构 `waf/lua/waf_common.lua` 中的 `stats_total` 统计逻辑，将每次拦截的整棵 JSON 序列化改为 `dict:incr` 原子累加，由定时器定期落盘。
- `[x]` 任务 3：优化 `plugins/op_waf/index.py` 中的 `setConfRestartWeb()`，将暴力 `stop + start` 改为平滑 `reload` 重载配置。
- `[x]` 任务 4：编写自动化回归测试脚本 `test/test_op_waf_p1_reliability_perf.py` 验证阶段二成果。

### 需求 25：阶段三 (P2) 纵深防御与细节优化
- `[x]` 任务 1：增强 `waf/lua/init.lua` 对 `multipart/form-data` 普通文本字段的安全规则检测与 `max_args` 截断防护。
- `[x]` 任务 2：优化 `waf/lua/log.lua` 中的 404 扫描防线内存占用（限制单 IP 记录的 Hash 数量），并移除 `waf_common.lua` 中获取 CPU 使用率时的 `ngx.sleep(1)` 阻塞。
- `[x]` 任务 3：在 `waf/lua/waf_common.lua` 中外提正则匹配前的 URL 解码，消除规则循环中的重复 unescape。
- `[x]` 任务 4：运行全量回归测试套件，验证全部优化成果并清理临时排查文件。

### 需求 26：御风 OP 防火墙补全多语言适配
- `[x]` 任务 1：扩展 6 国语言包字典（`zh-CN.json`, `zh-TW.json`, `en.json`, `de.json`, `fr.json`, `it.json`），补齐 Dashboard 性能损耗提示、Global 其它非通用过滤、蜘蛛白名单、区域限制及后端消息等全部缺失词条。
- `[x]` 任务 2：重构 `plugins/op_waf/js/op_waf.js`，为 `rdata.other.ps`、区域封锁（`allsite`/`海外`/`中国`等）包裹 `pt()`，优化 `rdata.msg` 的动态国际化翻译。
- `[x]` 任务 3：增强 `plugins/op_waf/index.py` 中的 `autoMakeLuaHtmlSingle` 逻辑，支持对服务器旧版拦截模板（不含 `waf-i18n` 或含旧公司名）的自动备份与平滑升级。
- `[x]` 任务 4：优化 `web/static/app/public.js` 中 `onlineEditFile` 的弹窗标题与底部按钮多语言 fallback 机制。
- `[x]` 任务 5：编写与运行全面的自动化回归测试脚本 `test/test_op_waf_full_i18n_v2.py`，验证 6 国语言包对称性、无中文泄漏及代码集成。
- `[x]` 任务 6：清理测试阶段临时文件，更新 `task.md` 与 `walkthrough.md` 交付成果。

### 需求 27：修复今日拦截与总拦截计数异常及漏记问题
- `[x]` 任务 1：在 `waf/lua/init.lua` 中补全所有缺失计数的拦截点（`waf_drop_ip`, `waf_ip_black`, `waf_honeypot`, `add_reputation_penalty`, `waf_method`, `area_limit`, `waf_smuggling`, `waf_404_warning`）。
- `[x]` 任务 2：在 `waf/lua/waf_common.lua` 中扩充 `rule_keys`（纳入 `method`, `honeypot`, `drop_ip`, `ip_black`, `area`），修复 `timer_stats_total` 跨天更新与增量合并逻辑。
- `[x]` 任务 3：在 `index.py` 中修复 `initTotalInfo()`，防止 `start_time` 反复被覆盖，初始化 `today_total` 与新增字段。
- `[x]` 任务 4：在 `index.py` 中重构 `getWafSrceen()` 与 `getTotalStatistics()`，引入 SQLite `logs` 数据库对账兜底与自动写回自愈机制。
- `[x]` 任务 5：在 `js/op_waf.js` 中优化 `wafScreen()`，优先使用后端权威统计并绑定 `rules.method`。
- `[x]` 任务 6：编写自动化测试并执行项目质量门禁验证。

### 需求 28：站点级「逐条规则」开关 + 配置自检（token API 反代被误拦）
- `[x]` 任务 1：定位根因 —— 站点「规则」弹窗每行开关调用的 `set_site_rule_state()` 全仓不存在（前端 undefined 死链接、后端无 action、Lua 无站点级逐条规则层），点击等于没点。
- `[x]` 任务 2：修复 `waf_common.lua` 的 `to_open()`：数字 `0`/字符串 `"0"` 不再被当作真值（历史 site.json 导入/老版本会导致「面板显示关、引擎按开拦截」）。
- `[x]` 任务 3：Lua 引擎新增站点级逐条规则关闭索引 `build_rule_off` / `site_rule_off` / `is_site_rule_on`，`ngx_match_list` 支持 `group` 参数并跳过被站点关闭的规则；未使用该功能的站点零开销（建 worker 时一次性预构建）。
- `[x]` 任务 4：`init.lua` 全部规则匹配调用点补规则组名（post/args/url/cookie/user_agent/ssrf/vuln）。
- `[x]` 任务 5：`index.py` 新增 `set_site_rule_state` 后端接口（站点/规则组白名单/下标范围/open 归一化全部校验，并复用 `setConfRestartWeb`，reload 失败必须回错误）。
- `[x]` 任务 6：`index.py` 新增 `self_check` / `self_repair` 配置自检与一键修复（引擎版本 vs 运行目录、site.json vs waf_site.lua、nginx -t 结果）。
- `[x]` 任务 7：前端 `op_waf.js` 实现 `set_site_rule_state()`、按站点 `rule_state` 渲染规则弹窗、新增「配置自检 / 一键修复」入口。
- `[x]` 任务 8：引擎版本 1.7.2 → 1.7.3（`index.py` / `init.lua` / `log.lua` 三处同步，保证老部署升级后自动落新引擎）。
- `[x]` 任务 9：6 国语言包补齐新增词条（保持 key 集合完全对称）。
- `[x]` 任务 10：新增 `testsuite/test_op_waf_site_rule_state.py`（16 用例，走真实写盘 + reload 桩），并回归 op_waf 全量用例。
- `[x]` 任务 11：提供真机语义自测 + 微基准脚本 `t/bench/site_rule_state.lua`（resty 运行）用于实测热路径开销。

### 需求 29：站点列表 POST 右侧新增独立 SCAN 列（站点级扫描器/vuln 探测开关）
- `[x]` 任务 1：`index.py::getSiteConfig()` 的 `key_list` 末尾追加 `scan`（下标固定为 7，不影响 0~6 的既有取值），列表可直接读取 `v.total[7]` 计数。
- `[x]` 任务 2：`initSiteInfo()` 为老站点平滑补齐 `scan` 键（缺失时从全局 `config.json` 拷贝），否则列表/详情访问 `rdata.scan` 会报错、开关也写不进去。
- `[x]` 任务 3：`js/op_waf.js::wafSite()` 在 POST 列右侧新增 `SCAN` 列（开关 + 拦截计数 + 颜色提示），复用 `setSiteObjState(k,'scan',this,'list')` 与详情页同一接口。
- `[x]` 任务 4：6 国语言包补充 `拦截扫描器次数:` 词条（key 集合保持对称）。
- `[x]` 任务 5：新增 4 个回归用例（开关独立生效、列表第 8 项为 scan、老站点补键、前端/语言断言）。
- `[x]` 说明：该开关与 POST 完全同机制 —— 站点整体关、扫描器黑名单（`scan_black`）、vuln 规则（`vuln.json`）与 404 扫描自愈都统一受 `is_site_config('scan')` 控制；引擎侧无新增热路径开销（Lua 早就有该门禁，本次只是把它暴露到列表）。

### 需求 30：站点变更同步链路加固（新建/停用/删域名/hook 丢失）
- `[x]` 任务 1（A）：`reload()` 由 `opWeb('stop') → 重编 → opWeb('start')` 改为复用
  `setConfRestartWeb()`（引擎同步 + nginx -t + `nginx -s reload`，失败可见），
  站点新增/删除/改域名不再导致全站 1~3 秒中断。
- `[x]` 任务 2（B）：`initSiteInfo()` 引入 `site_archive.json`：停用站点（status=0，
  不在 domains.json 里）的配置不再被物理删除，重新启用时原样恢复（含 post 开关、
  站点级 `rule_state`）；站点彻底删除后归档自动清理。
- `[x]` 任务 3（C）：`web/utils/site.py` 的 `stop()` / `start()` / `delDomain()`
  补 `runHook('site_cb','update')`（`info.json` 已声明 update→reload_hook），
  停用再启用、删域名后 WAF 立即与面板一致。
- `[x]` 任务 4（D）：新增轻量 `site_sync_status`（DB 活跃站点 vs domains.json 漂移），
  站点列表打开时显示红条提示；`self_check` 增加「站点列表」行，一键修复即消除漂移。
- `[x]` 任务 5：新增 11 个回归用例（平滑 reload / reload 失败可见 / 归档与恢复 /
  已删站点归档清理 / 漂移检测 / 自检 / 修复 / site.py hook 覆盖 / info.json 绑定），
  全量门禁 361 用例 / 4651 test 方法全绿。

### 需求 31：保存开关后核对运行目录（禁止假成功）
- `[x]` 任务 1：`setConfRestartWeb()` 在 `nginx -s reload` 之后新增两项运行目录核对：
  ① 运行目录引擎版本必须等于插件源码版本；② 运行目录 `waf_site.lua` 必须与
  site.json 的编译结果逐字节一致。任一不符即返回失败，前端不再提示「设置成功」。
- `[x]` 任务 2：新增 2 个回归用例（模拟引擎未同步 / waf_site.lua 未重编，保存必须报错）。
- `[x]` 背景：真机上出现「列表开关已关、拦截日志仍按 post 规则拦截」，根因是
  运行目录引擎/配置没跟上（老版本引擎的 `is_site_config` 恒回 true），而旧实现
  无论 reload 实际结果如何都回成功，用户完全无从发现。

### 需求 32：站点配置页 UI 紧凑化 + 开关忙态
- `[x]` 任务 1：移除站点列表顶部独立的「配置自检」工具条行；按钮放到弹窗底部、
  与「衢州御风科技有限公司 出品」同一行并**靠内容区左边缘对齐**（`left=140px`
  = 菜单 120px + 内容内边距 20px，`bottom=10px` 与页脚同行），仅站点配置页显示。
- `[x]` 任务 2：站点开关（POST/SCAN/状态及同类的 CURL/GET/UA/COOKIE/CDN/CC）
  点击后立即回到旧态并显示转圈忙碌图标，后端确认成功后才切换到新态；
  失败保持旧态；请求在飞时忽略重复点击。
- `[x]` 任务 3：站点「规则」弹窗里的逐条规则开关同样使用忙态 + 旧态保持。
- `[x]` 任务 4：新增 5 个 UI 回归用例（页脚按钮位置/无独立工具条/忙态与旧态保持/
  规则开关忙态/转圈 CSS），全量门禁保持全绿。

