-- 站点级逐条规则开关：真机语义自测 + 微基准
--
-- 用法（在服务器上执行，用 OpenResty 自带的 resty CLI）：
--   cd /www/server/yufeng_panel/plugins/op_waf
--   /www/server/openresty/bin/resty t/bench/site_rule_state.lua
--   或：WAF_ROOT=/www/server/op_waf /www/server/openresty/bin/resty t/bench/site_rule_state.lua
--
-- 说明：
-- 1) 直接 require 运行目录里的 waf_common.lua（不是插件模板），
--    所以测的就是 nginx 正在跑的同一份代码；
-- 2) 语义用例通过导出的 is_site_config 间接验证 to_open 的数字/字符串归一化；
-- 3) 基准对比「站点无逐条关闭」与「站点关闭 1 条规则」两种形态，单位 µs/请求。

local WAF_ROOT = os.getenv('WAF_ROOT') or '/www/server/op_waf'
package.path = WAF_ROOT .. '/waf/lua/?.lua;' .. WAF_ROOT .. '/waf/conf/?.lua;'
    .. WAF_ROOT .. '/waf/html/?.lua;' .. package.path
package.cpath = WAF_ROOT .. '/waf/conf/?.so;' .. package.cpath

local ok, W = pcall(require, 'waf_common')
if not ok then
    print('[FAIL] 无法加载 ' .. WAF_ROOT .. '/waf/lua/waf_common.lua: ' .. tostring(W))
    os.exit(1)
end

local failures = 0
local function check(name, got, want)
    if got == want then
        print(string.format('[ OK ] %-52s = %s', name, tostring(got)))
    else
        failures = failures + 1
        print(string.format('[FAIL] %-52s got=%s want=%s', name, tostring(got), tostring(want)))
    end
end

-- 构造一个最小 self：waf_common 的方法都通过 __index 拿到
local SITE = 'token.example.com'
local site_config = {
    [SITE] = {
        post = 0,               -- 数字 0：旧实现会误判为「开启」
        get = '0',              -- 字符串 "0"
        scan = { open = false },
        cookie = 1,
        url = '1',
        args = {},
        ['user-agent'] = false,
    },
}
local C = setmetatable({
    site_config = site_config,
    params = { server_name = SITE },
    config = {},
}, { __index = W })

print('== 语义自测（to_open 归一化，经 is_site_config 间接验证）==')
check("post = 0            -> 关闭", C:is_site_config('post'), false)
check("get = '0'           -> 关闭", C:is_site_config('get'), false)
check("scan = {open=false} -> 关闭", C:is_site_config('scan'), false)
check("cookie = 1          -> 开启", C:is_site_config('cookie'), true)
check("url = '1'           -> 开启", C:is_site_config('url'), true)
check("args = {}           -> 继承默认开启", C:is_site_config('args'), true)
check("user-agent = false  -> 关闭", C:is_site_config('user-agent'), false)
check("未配置站点 -> 保守开启", setmetatable({ site_config = site_config,
    params = { server_name = 'unknown.example.com' } }, { __index = W }):is_site_config('post'), true)

-- 逐条规则索引（模拟 build_rule_off 的产物）
print('\n== site_rule_off 索引 ==')
if W.site_rule_off then
    C.rule_off = { [SITE] = { post = { [3] = true } } }
    local off = C:site_rule_off('post')
    check('关闭 1 条规则后 post 有索引', off ~= nil and off[3] == true, true)
    check('未关闭的规则组返回 nil（零开销）', C:site_rule_off('args'), nil)
    check('is_site_rule_on(3) = false', C:is_site_rule_on('post', 3), false)
    check('is_site_rule_on(4) = true', C:is_site_rule_on('post', 4), true)
else
    failures = failures + 1
    print('[FAIL] 运行目录里的引擎还是旧版（缺少 site_rule_off），请先在面板点「配置自检 → 一键修复」')
end

-- 微基准：用真实 post 规则表 + 一段含 SQL 关键字的 JSON 正文
local rules_ok, rules = pcall(dofile, WAF_ROOT .. '/waf/conf/rule_post.lua')
if not rules_ok or type(rules) ~= 'table' then
    print('\n[WARN] 读取 rule_post.lua 失败，跳过基准: ' .. tostring(rules))
    os.exit(failures == 0 and 0 or 1)
end

local body = '{"model":"gpt","messages":[{"role":"user","content":"' ..
    string.rep('write a query with and = and or = to filter rows. ', 200) .. '"}]}'

local function bench(label, rule_off, n)
    C.rule_off = rule_off
    collectgarbage('collect')
    local t0 = os.clock()
    for _ = 1, n do
        C:ngx_match_list(rules, body, 'post')
    end
    local dt = os.clock() - t0
    print(string.format('%-46s %8.2f us/req  (rules=%d, body=%dB)',
        label, dt * 1e6 / n, #rules, #body))
    return dt * 1e6 / n
end

print('\n== 微基准（同一份代码，同一段正文）==')
local n = 5000
local base = bench('站点未使用逐条关闭（rule_off=nil）', nil, n)
local off1 = bench('站点关闭 1 条规则（rule_off 命中）', { [SITE] = { post = { [3] = true } } }, n)
local off_all = bench('站点关闭全部规则（最坏情况）', { [SITE] = { post = (function()
    local t = {}
    for i = 1, #rules do t[i] = true end
    return t
end)() }, n)
local delta = off1 - base
print(string.format('\n关闭 1 条规则的相对开销: %+.2f us/req (%+.2f%%)',
    delta, base > 0 and delta / base * 100 or 0))
print(string.format('关闭全部规则（跳过全部正则）省下: %+.2f us/req', off_all - base))

print('\n' .. (failures == 0 and '[PASS] 语义自测全部通过' or
    string.format('[FAIL] 语义自测失败 %d 项', failures)))
os.exit(failures == 0 and 0 or 1)
