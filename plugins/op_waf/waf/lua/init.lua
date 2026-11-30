
-- waf-engine-version: 1.7.3
local json = require "cjson"
local ngx_match = ngx.re.find

local __WAF = require "waf_common"

-- print(json.encode(__C))
local C = __WAF:getInstance()

local config = require "waf_config"
local site_config = require "waf_site"
local config_domains = require "waf_domains"


C:setConfData(config, site_config)
C:setDebug(false)

-- C:D("config:"..C:to_json(config))

local get_html = require "html_get"
local post_html = require "html_post"
local other_html = require "html_other"
local user_agent_html = require "html_user_agent"
local cc_safe_js_html = require "html_safe_js"
local cookie_html = require "html_cookie"
local warning_404_html = require "html_404_warning"

local args_rules = require "rule_args"
local ip_white_rules = require "rule_ip_white"
local ip_black_rules = require "rule_ip_black"
local ipv6_black_rules = require "rule_ipv6_black"
local scan_black_rules = require "rule_scan_black"
local user_agent_rules = require "rule_user_agent"
local post_rules = require "rule_post"
local cookie_rules = require "rule_cookie"
local url_rules = require "rule_url"
local url_white_rules = require "rule_url_white"
local ssrf_rules = require "rule_ssrf"
local vuln_rules = require "rule_vuln"

local ok_spider, spider_ip_rules = pcall(require, "rule_spider_ip")
if not ok_spider then spider_ip_rules = {} end

local waf_area_limit = require "waf_area_limit"

-- local server_name = string.gsub(C:get_sn(config_domains),'_','.')
local server_name = C:get_sn(config_domains)
local function initParams()
    local data = {
        server_name = server_name,
        method = ngx.req.get_method(),
        status_code = ngx.status,
        cookie = ngx.var.http_cookie,
        time = ngx.time()
    }

    local mt = {
        __index = function(t, key)
            if key == 'ip' then
                t[key] = C:get_real_ip(server_name)
                return t[key]
            elseif key == 'ipn' then
                t[key] = C:arrip(t['ip'])
                return t[key]
            elseif key == 'request_header' then
                t[key] = ngx.req.get_headers()
                return t[key]
            elseif key == 'uri' then
                local raw_uri = ngx.var.uri
                local decoded = ngx.unescape_uri(raw_uri)
                if string.find(decoded, "%%") then
                    t[key] = tostring(ngx.unescape_uri(decoded))
                else
                    t[key] = tostring(decoded)
                end
                return t[key]
            elseif key == 'uri_request_args' then
                t[key] = ngx.req.get_uri_args()
                return t[key]
            elseif key == 'request_uri' then
                local raw_uri = ngx.var.request_uri
                local decoded = ngx.unescape_uri(raw_uri)
                if string.find(decoded, "%%") then
                    t[key] = tostring(ngx.unescape_uri(decoded))
                else
                    t[key] = tostring(decoded)
                end
                return t[key]
            elseif key == 'user_agent' then
                local headers = t['request_header']
                t[key] = headers['user-agent']
                return t[key]
            end
            return nil
        end
    }
    
    setmetatable(data, mt)
    return data
end

local params = initParams()
-- C:D(C:to_json(params))
C:setParams(params)

local cpu_percent = ngx.shared.waf_limit:get("cpu_usage")
if not cpu_percent then
    cpu_percent = 0 
end

local function get_return_state(rstate,rmsg)
    local result = {}
    result['status'] = rstate
    result['msg'] = rmsg
    return result
end

local function get_waf_drop_ip()
    local keys = ngx.shared.waf_drop_ip:get_keys(0)
    local retry = config['retry']['retry']
    local banned_ips = {}
    for _, ip in ipairs(keys) do
        local count = ngx.shared.waf_drop_ip:get(ip)
        if count and count > retry then
            table.insert(banned_ips, ip)
        end
    end
    return banned_ips
end

local function return_json(status,msg)
    ngx.header.content_type = "application/json"
    local result = {}
    result['status'] = status
    result['msg'] = msg
    ngx.say(json.encode(result))
    ngx.exit(200)
end

local function is_chekc_table(data,strings)
    if type(data) ~= 'table' then return 1 end 
    if not data then return 1 end
    data = chekc_ip_timeout(data)
    for k,v in pairs(data)
    do
        if strings == v['ip'] then
            return 3
        end
    end
    return 2
end

local function remove_waf_drop_ip()
    ngx.header.content_type = "application/json"
    local ip = params['uri_request_args']['ip']

    if not ip or not C:is_ipaddr(ip) then 
        local data = get_return_state(-1, "格式错误")
        ngx.say(json.encode(data))
        ngx.exit(200)
        return true
    end
    
    local sign = "remove_waf_drop_ip"
    if C:is_working(sign) then 
        local data = get_return_state(-1, "fail")
        ngx.say(json.encode(data))
        ngx.exit(200)
        return true
    end

    C:lock_working(sign)
    ngx.shared.waf_drop_ip:delete(ip)
    ngx.shared.waf_drop_sum:delete(ip)
    ngx.shared.waf_limit:delete("reputation_score:" .. ip)
    ngx.shared.waf_limit:delete("404_warning:" .. ip)
    C:unlock_working(sign)

    local data = get_return_state(0, "ok")
    ngx.say(json.encode(data))
    ngx.exit(200)
end

local function clean_waf_drop_ip()
    ngx.header.content_type = "application/json"

    local sign = "clean_waf_drop_ip"
    if C:is_working(sign) then 
        local data = get_return_state(-1, "fail")
        ngx.say(json.encode(data))
        ngx.exit(200)
        return true
    end

    C:lock_working(sign)
    ngx.shared.waf_drop_ip:flush_all()
    C:unlock_working(sign)

    local data = get_return_state(0, "ok")
    ngx.say(json.encode(data))
    ngx.exit(200)
end

local function min_route()
    local remote_ip = ngx.var.remote_addr
    if remote_ip ~= '127.0.0.1' and remote_ip ~= '::1' then return false end
    local uri = params['uri']
    if uri == '/get_waf_drop_ip' then
        ngx.header.content_type = "application/json"
        local data = get_return_state(0, get_waf_drop_ip())
        ngx.say(json.encode(data))
        ngx.exit(200)
    elseif uri == '/remove_waf_drop_ip' then
        remove_waf_drop_ip()
    elseif uri == '/clean_waf_drop_ip' then
        clean_waf_drop_ip()
    end
end

local function waf_method()
    local allowed_methods = {
        GET=true, POST=true, PUT=true, DELETE=true, OPTIONS=true, HEAD=true
    }
    if not allowed_methods[params['method']] then
        C:stats_total('method', '非法请求方法:' .. tostring(params['method']))
        ngx.exit(444)
        return true
    end
    return false
end

local function waf_smuggling()
    local headers = params["request_header"]
    if headers["transfer-encoding"] and headers["content-length"] then
        C:stats_total('scan', 'HTTP请求走私拦截')
        ngx.exit(400)
        return true
    end
    return false
end

local function waf_get_args()
    if not config['get']['open'] or not C:is_site_config('get') then return false end
    -- C:D("waf_get_args:"..C:to_json(args_rules)..":"..json.encode(params['uri_request_args']))
    if C:ngx_match_list(args_rules, params['uri_request_args'], 'args') then
        C:write_log('args','regular')
        C:return_html(config['get']['status'], get_html)
        return true
    end
    if C:ngx_match_list(ssrf_rules, params['uri_request_args'], 'ssrf') then
        C:write_log('ssrf','ssrf_args')
        C:return_html(config['get']['status'], get_html)
        return true
    end
    -- vuln 规则（日志与统计归类为 scan）必须受「常见扫描器」开关控制，
    -- 否则用户关掉 scan 后仍会被 vuln.json 拦截，日志里也持续冒出关不掉的 scan 记录。
    if config['scan']['open'] and C:is_site_config('scan') then
        if C:ngx_match_list(vuln_rules, params['uri_request_args'], 'vuln') then
            C:write_log('scan','vuln_args')
            C:return_html(config['get']['status'], get_html)
            return true
        end
    end
    return false
end


local function waf_ip_white()
    local matcher = C:get_ipmatcher(ip_white_rules, "white_rules")
    if matcher then
        return matcher:match(params['ip'])
    end
    for _,rule in ipairs(ip_white_rules)
    do
        if type(rule) == "string" then
            if rule == params['ip'] then return true end
        elseif type(rule) == "table" and C:compare_ip(rule) then 
            return true 
        end
    end
    return false
end

local function waf_url_white()
    if C:ngx_match_list(url_white_rules, params['uri']) then
        return true
    end
    return false
end

local function waf_spider()
    if not config['spider'] or not config['spider']['open'] then return false end
    
    local ua = params['request_header']['user-agent']
    if not ua or type(ua) ~= "string" then return false end
    
    if not ngx.re.find(ua, "(Baiduspider|Googlebot|Google-InspectionTool|Google-Site-Verification|Feedfetcher-Google|Storebot-Google|bingbot|msnbot|BingPreview|Sogou|360Spider|HaosouSpider|YisouSpider|YandexBot|Bytespider|PetalBot|DuckDuckBot)", "ijo") then
        return false
    end
    
    local matched = false
    local matcher = C:get_ipmatcher(spider_ip_rules, "spider_rules")
    if matcher then
        if matcher:match(params['ip']) then
            matched = true
        end
    else
        for _,rule in ipairs(spider_ip_rules) do
            if type(rule) == "string" then
                if rule == params['ip'] then 
                    matched = true
                    break
                end
            elseif type(rule) == "table" then
                if type(rule[1]) == "string" and rule[1] == params['ip'] then
                    matched = true
                    break
                elseif C:compare_ip(rule) then 
                    matched = true
                    break
                end
            end
        end
    end
    
    if matched then
        -- 命中权威蜘蛛白名单，放行绿色直通通道（直接 bypass 其它安全防御）
        return true
    end

    -- 未在蜘蛛白名单中：根据防护模式决定策略
    local mode = config['spider']['mode'] or 'downgrade'
    if mode == 'block' then
        -- 严格阻断模式：伪造蜘蛛直接拦截
        C:write_log('spider', '伪造蜘蛛已被拦截')
        local status = config['spider']['status'] or 444
        ngx.exit(status)
        return true
    else
        -- 宽松降级模式 (downgrade, 默认推荐)：
        -- 不走绿色通道，但也不直接444断开，降级为普通流量继续进行常规 WAF 检查，防止误杀
        return false
    end
end

local function waf_ip_black()
    local matched = false
    local matcher = C:get_ipmatcher(ip_black_rules, "black_rules")
    if matcher then
        if matcher:match(params['ip']) then
            matched = true
        end
    else
        -- ipv4 and ipv6 mixed ip black fallback
        for _,rule in ipairs(ip_black_rules)
        do
            if type(rule) == "string" then
                if rule == params['ip'] then 
                    matched = true
                    break
                end
            elseif type(rule) == "table" and C:compare_ip(rule) then 
                matched = true
                break
            end
        end
    end

    if matched then
        C:stats_total('ip_black', '黑名单IP拦截')
        ngx.exit(config['cc']['status'])
        return true
    end

    -- legacy ipv6 ip black
    for _,rule in ipairs(ipv6_black_rules)
    do
        if rule == params['ip'] then 
            C:stats_total('ip_black', '黑名单IPv6拦截')
            ngx.exit(config['cc']['status'])
            return true 
        end
    end
    return false
end


local function waf_curl()
    local ua = params['request_header']['user-agent']
    if not ua or type(ua) ~= "string" then return false end
    if not ngx.re.find(ua, "curl", "ijo") then return false end

    -- CURL 是独立于 UA 规则表的站点级防护，只受自己的子开关控制。
    if not C:is_site_config('curl_protection') then return false end

    -- 默认拦截 curl (开启了 curl 保护)
    C:write_log('user_agent', 'curl blocked')
    C:return_html(config['user-agent']['status'], user_agent_html)
    return true
end

local function waf_user_agent()
    -- user_agent 过滤
    -- 开关曾被打上注释 → 面板上的「UA」复选框（全局与站点级）完全无效，
    -- 程序化客户端（python-requests / Go-http-client / okhttp 等）会被无条件拦截。
    -- 这里恢复开关归属：curl 防护由 waf_curl 的 curl_protection 单独控制，不受影响。
    if not config['user-agent']['open'] or not C:is_site_config('user-agent') then return false end

    -- C:D("waf_user_agent;user_agent_rules:"..json.encode(user_agent_rules)..",ua:"..tostring(params['request_header']['user-agent']))
    if C:ngx_match_list(user_agent_rules, params['request_header']['user-agent'], 'user_agent') then
        -- C:D("waf_user_agent........... true")
        C:write_log('user_agent','regular')
        C:return_html(config['user-agent']['status'], user_agent_html)
        return true
    end

    -- C:D("waf_user_agent........... false")
    return false
end


local function get_subnet(ip)
    if string.find(ip, ':') then
        local parts = C:split(ip, ':')
        if #parts >= 4 then
            return parts[1] .. ':' .. parts[2] .. ':' .. parts[3] .. ':' .. parts[4] .. '::/64'
        else
            return ip
        end
    else
        local parts = C:split(ip, '.')
        if #parts == 4 then
            return parts[1] .. '.' .. parts[2] .. '.' .. parts[3] .. '.0/24'
        else
            return ip
        end
    end
end

local function waf_drop_ip()
    local ip = params['ip']
    local count = ngx.shared.waf_drop_ip:get(ip)
    if not count then 
        local subnet = get_subnet(ip)
        count = ngx.shared.waf_drop_ip:get(subnet)
        if not count then return false end
    end

    local retry = config['retry']['retry']
    -- C:D("waf_drop;count:"..tostring(count)..",retry:"..tostring(retry))
    -- C:D("waf_drop;count > retry:"..tostring(count > retry))
    if count >  retry then
        -- C:D("waf_drop_ip........... true")
        C:stats_total('drop_ip', '封禁IP拦截')
        ngx.exit(config['cc']['status'])
        return true
    end
    -- C:D("waf_drop_ip........... false")
    return false
end

local function waf_cc()
    if not config['cc']['open'] then return false end
    if not C:is_site_config('cc') then return false end

    local ip = params['ip']
    local subnet = get_subnet(ip)
    local raw_path = params['uri'] or ngx.var.uri or "/"
    local lower_path = string.lower(raw_path)

    local is_sensitive = false
    local waf_limit = config['cc']['limit']
    if string.find(lower_path, "login") or string.find(lower_path, "admin") then
        waf_limit = 20
        is_sensitive = true
    elseif string.find(lower_path, "api") then
        waf_limit = 60
        is_sensitive = true
    end

    local token
    local subnet_token
    if is_sensitive then
        token = "cc_s:" .. ip .. ":" .. lower_path
        subnet_token = "cc_s:" .. subnet .. ":" .. lower_path
    else
        token = "cc_i:" .. ip .. ":" .. server_name
        subnet_token = "cc_i:" .. subnet .. ":" .. server_name
    end

    local count = ngx.shared.waf_limit:get(token)
    local subnet_count = ngx.shared.waf_limit:get(subnet_token)

    local endtime = config['cc']['endtime']
    local cycle = config['cc']['cycle']
    local subnet_limit = waf_limit * 10 -- Allow proxy pool up to 10x single IP limit

    if (count and count > waf_limit) or (subnet_count and subnet_count > subnet_limit) then 
        local block_target = ip
        if subnet_count and subnet_count > subnet_limit then
            block_target = subnet
        end

        local safe_count, _ = ngx.shared.waf_drop_sum:get(block_target)
        if not safe_count then
            C:dict_set("waf_drop_sum", block_target, 1, 86400)
            safe_count = 1
        else
            C:dict_incr("waf_drop_sum", block_target, 1)
        end
        local lock_time = (endtime * safe_count)
        if lock_time > 86400 then lock_time = 86400 end

        local retry = config['retry']['retry']
        C:dict_set("waf_drop_ip", block_target, retry + 1, lock_time)
        local reason = cycle..'秒内累计超过请求限制,封锁' .. lock_time .. '秒'
        C:write_log('cc', reason)
        C:log(params, 'cc',reason)
        -- 御风F2B防火墙情报联动：CC 超限是真实封禁，同步交给内核层持久化。
        -- 注意：内核层只接受单个 IP（fail2ban 的 <HOST> 不支持 CIDR），
        -- 因此即使本插件按 /24 网段封禁，也把发起攻击的**具体 IP** 交出去，
        -- 保证内核层一定能落地一条有效封禁；网段级拦截仍由应用层承担。
        C:push_ban_sync(ip, lock_time, 'cc:' .. server_name)
        ngx.exit(config['cc']['status'])
        return true
    else
        if count then
            C:dict_incr("waf_limit", token, 1)
        else
            C:dict_set("waf_drop_sum", ip, 1, 86400)
            C:dict_set("waf_limit", token, 1, cycle)
        end
        
        if subnet_count then
            C:dict_incr("waf_limit", subnet_token, 1)
        else
            C:dict_set("waf_limit", subnet_token, 1, cycle)
        end
    end
    return false
end

-- 是否符合开强制验证条件
local function is_open_waf_cc_increase()

    if config['safe_verify']['open'] then
        return true
    end

    -- C:D("waf config:"..json.encode(config))
    if config['safe_verify']['auto'] then
        if cpu_percent >= config['safe_verify']['cpu'] then
            return true
        end

        if site_config[server_name] and type(site_config[server_name]['safe_verify']) == 'table' and site_config[server_name]['safe_verify']['open'] then
            if cpu_percent >= site_config[server_name]['safe_verify']['cpu'] then
                return true
            end
        end
    end

    return false
end


--强制验证是否使用正常浏览器访问网站
local function waf_cc_increase()
    -- 强制安全验证属于 CC 防御链，站点关闭 CC 后不能继续弹挑战页。
    if not C:is_site_config('cc') then return false end
    if not is_open_waf_cc_increase() then return false end

    local ip = params['ip']
    local uri = params['uri']
    local secret = config['secret'] or "opwaf_default_secret"
    local cache_token = ngx.md5(secret .. "_" .. ip .. "_" .. server_name)

    --判断是否已经通过验证
    if ngx.shared.waf_limit:get(cache_token) then return false end

    local cache_rand_key = ip..':rand'
    local cache_rand = ngx.shared.waf_limit:get(cache_rand_key)
    if not cache_rand then 
        cache_rand = C:get_random(8)
        C:dict_set("waf_limit", cache_rand_key,cache_rand,30)
    end

    local make_token = "waf_unbind_"..cache_rand.."_"..cache_token
    local make_uri_str = "?token="..make_token
    local make_uri = "/"..make_uri_str

    if params['uri_request_args']['token'] then
        ngx.header.content_type = "application/json"
        local args_token = params['uri_request_args']['token']
        if args_token == make_token then
            local is_valid_fp = true
            if params['method'] == "POST" then
                ngx.req.read_body()
                local post_args = ngx.req.get_post_args()
                if not post_args or not post_args['fp'] or string.len(post_args['fp']) < 4 then
                    is_valid_fp = false
                end
            else
                is_valid_fp = false
            end

            if is_valid_fp then
                C:dict_set("waf_limit", cache_token, 1, tonumber(config['safe_verify']['time']))
                local data = get_return_state(0, "ok")
                ngx.say(json.encode(data))
                ngx.exit(200)
            end
        end
        local data = get_return_state(0, "unset")
        ngx.say(json.encode(data))
        ngx.exit(200)
    end    

    if not config['safe_verify']['mode'] then return false end

    -- C:D(C:to_json(params['uri_request_args']))
    if config['safe_verify']['mode'] == 'url' then
        local page = 'safe_verify_'..cache_token
        local request_uri = params['request_uri']
        local to_url = '/?'..page..'&f='..request_uri

        local cache_url_key = cache_token..':url'
        local cache_url_val = ngx.shared.waf_limit:get(cache_url_key)

        if params['uri_request_args'][page] then
            local cc_html = ngx.re.gsub(cc_safe_js_html, "{uri}", make_uri_str)
            return C:return_html(200, cc_html)
        end

        if not cache_url_val then
            C:dict_set("waf_limit", cache_url_key, request_uri,30)
            return ngx.redirect(to_url)
        end
    end

    if config['safe_verify']['mode'] == 'local' then
        local cc_html = ngx.re.gsub(cc_safe_js_html, "{uri}", make_uri_str)
        C:return_html(200, cc_html)
    end
end


local function waf_url()
    if not config['get']['open'] or not C:is_site_config('get') then return false end
    --正则--
    -- C:D("waf_url:"..json.encode(url_rules)..":uri:"..params["uri"])
    if C:ngx_match_list(url_rules, params["uri"], 'url') then
        C:write_log('url','regular')
        C:return_html(config['get']['status'], get_html)
        return true
    end
    if C:ngx_match_list(ssrf_rules, params["uri"], 'ssrf') then
        C:write_log('ssrf','ssrf_url')
        C:return_html(config['get']['status'], get_html)
        return true
    end
    -- 同上：vuln 规则由 scan 开关统管，与 GET 开关解耦
    if config['scan']['open'] and C:is_site_config('scan') then
        if C:ngx_match_list(vuln_rules, params["uri"], 'vuln') then
            C:write_log('scan','vuln_url')
            C:return_html(config['get']['status'], get_html)
            return true
        end
    end
    return false
end


local function waf_honeypot()
    if not config['honeypot'] or not config['honeypot']['open'] then return false end
    local paths = config['honeypot']['paths']
    if not paths or #paths == 0 then return false end

    local uri = params['uri'] or ""
    if string.find(uri, "//", 1, true) then
        uri = string.gsub(uri, "//+", "/")
    end

    for _, path in ipairs(paths) do
        if string.find(uri, path, 1, true) then
            C:stats_total('honeypot', '触碰蜜罐路径: ' .. path)
            C:add_reputation_penalty(params['ip'], 100, "触碰蜜罐路径: " .. path)
            ngx.exit(config['honeypot']['status'])
            return true
        end
    end
    return false
end

local function waf_scan_black()
    -- 扫描软件禁止
    if not config['scan']['open'] or not C:is_site_config('scan') then return false end
    if not params["cookie"] then
        if C:ngx_match_string(scan_black_rules['cookie'], tostring(params["cookie"]),'scan') then
            C:write_log('scan','regular')
            ngx.exit(config['scan']['status'])
            return true
        end
    end

    if C:ngx_match_string(scan_black_rules['args'], params["request_uri"], 'scan') then
        C:write_log('scan','regular')
        ngx.exit(config['scan']['status'])
        return true
    end

    for key,value in pairs(params["request_header"])
    do
        if C:ngx_match_string(scan_black_rules['header'], key, 'scan') then
            C:write_log('scan','regular')
            ngx.exit(config['scan']['status'])
            return true
        end
    end
    return false
end

local function waf_post()
    if not config['post']['open'] or not C:is_site_config('post') then return false end   
    if params['method'] ~= "POST" then return false end
    local content_length = tonumber(params["request_header"]['content-length'])
    local max_len = 640 * 1020000
    if content_length and content_length > max_len then return false end
    ngx.req.read_body()

    local data_str = ""
    local content_type = params["request_header"]["content-type"]
    if type(content_type) == "table" then content_type = content_type[1] end
    local boundary = C:get_boundary()

    if boundary then
        -- 针对 multipart/form-data，提取前 64KB 中的普通表单字段内容进行规则过滤，防止以此绕过 POST 检测
        local body_data = ngx.req.get_body_data()
        if not body_data then
            local file_name = ngx.req.get_body_file()
            if file_name then
                local f = io.open(file_name, "r")
                if f then
                    body_data = f:read(65536)
                    f:close()
                end
            end
        end
        if body_data then
            local form_values = {}
            -- 匹配普通表单字段 (排除包含 filename 的文件上传字段)
            local iter = ngx.re.gmatch(body_data, [[name=\"([^\"]+)\"(?:(?!filename=)[^\r\n])*\r\n\r\n([^\r\n]+)]], "ijo")
            if iter then
                while true do
                    local m, err = iter()
                    if not m then break end
                    if m[2] then
                        table.insert(form_values, m[2])
                    end
                end
            end
            if #form_values > 0 then
                data_str = table.concat(form_values, ", ")
            end
        end
    elseif content_type and (string.find(string.lower(content_type), "xml", 1, true)) then
        local body_data = ngx.req.get_body_data()
        if body_data then
            if ngx.re.find(body_data, "(<!DOCTYPE|<!ENTITY|SYSTEM|PUBLIC)", "ijo") then
                C:write_log('xxe','xxe_match')
                C:return_html(config['post']['status'], post_html)
                return true
            end
        end
    elseif content_type and string.find(string.lower(content_type), "application/json", 1, true) then
        local body_data = ngx.req.get_body_data()
        if not body_data then
            local file_name = ngx.req.get_body_file()
            if file_name then
                local f = io.open(file_name, "r")
                if f then
                    body_data = f:read(65536)
                    f:close()
                end
            end
        end
        if body_data then
            local ok, json_data = pcall(json.decode, body_data)
            if ok and type(json_data) == "table" then
                local values = {}
                local function extract_values(t, depth)
                    if depth > 10 then return end
                    for k, v in pairs(t) do
                        if type(v) == "table" then
                            extract_values(v, depth + 1)
                        elseif type(v) == "string" or type(v) == "number" then
                            table.insert(values, tostring(v))
                        end
                    end
                end
                extract_values(json_data, 1)
                data_str = table.concat(values, ", ")
            else
                data_str = body_data
            end
        end
    else
        -- max_args 设为 0，防止超过 100 个参数被截断绕过
        local post_args, err = ngx.req.get_post_args(0)
        if post_args then
            local values = {}
            for key, val in pairs(post_args) do
                if type(val) == "table" then
                    table.insert(values, table.concat(val, ", "))
                else
                    table.insert(values, tostring(val))
                end
            end
            data_str = table.concat(values, ", ")
        end
        -- 若发生截断，读取原始 body 进行全文兜底匹配
        if err == "truncated" then
            local raw_body = ngx.req.get_body_data()
            if raw_body then
                data_str = data_str .. " " .. raw_body
            end
        end
    end

    if data_str == "" then return false end

    -- C:D("post:"..json.encode(data_str))
    if C:ngx_match_list(post_rules, data_str, 'post') then
        C:write_log('post','regular')
        C:return_html(config['post']['status'], post_html)
        return true
    end
    if C:ngx_match_list(ssrf_rules, data_str, 'ssrf') then
        C:write_log('ssrf','ssrf_post')
        C:return_html(config['post']['status'], post_html)
        return true
    end
    -- 同上：POST 正文中的 vuln 规则由 scan 开关统管
    if config['scan']['open'] and C:is_site_config('scan') then
        if C:ngx_match_list(vuln_rules, data_str, 'vuln') then
            C:write_log('scan','vuln_post')
            C:return_html(config['post']['status'], post_html)
            return true
        end
    end
    return false
end

local function X_Forwarded()

    if params['method'] ~= "GET" then return false end
    if not config['get']['open'] or not C:is_site_config('get') then return false end 
    if not params["request_header"]['X-forwarded-For'] then return false end

    if C:ngx_match_list(args_rules, params["request_header"]['X-forwarded-For'], 'args') then
        C:write_log('args','regular')
        C:return_html(config['get']['status'], get_html)
        return true
    end
    return false
end


local function post_X_Forwarded()
    if not config['post']['open'] or not C:is_site_config('post') then return false end   
    if params['method'] ~= "POST" then return false end
    if not params["request_header"]['X-forwarded-For'] then return false end
    if C:ngx_match_list(post_rules, params["request_header"]['X-forwarded-For'], 'post') then
        C:write_log('post','regular')
        C:return_html(config['post']['status'], post_html)
        return true
    end
    return false
end

local function url_ext()
    local sc = site_config[server_name]
    if type(sc) ~= 'table' or type(sc['disable_ext']) ~= 'table' then return false end
    for _,rule in ipairs(sc['disable_ext'])
    do
        if C:ngx_match_string("\\."..rule.."$", params['uri'],'url_ext') then
            if rule == "php" then
                C:write_log('php_path','regular')
            else
                C:write_log('path','regular')
            end
            C:return_html(config['other']['status'], other_html)
            return true
        end
    end
    return false
end

local function disable_upload_ext(ext)
    if not ext then return false end
    local ext = string.lower(ext)
    local sc = site_config[server_name]
    if type(sc) ~= 'table' then return false end
    if C:is_key(sc['disable_upload_ext'], ext) then
        C:write_log('upload_ext', '上传扩展名黑名单')
        C:return_html(config['other']['status'],other_html)
        return true
    end
    return false
end

local function post_data()
    if params["method"] ~= "POST" then return false end
    local content_length = tonumber(params["request_header"]['content-length'])
    if not content_length then return false end
    local max_len = 2560 * 1024000
    if content_length > max_len then return false end
    local boundary = C:get_boundary()
    if boundary then
        ngx.req.read_body()
        local data = ngx.req.get_body_data()
        if not data then
            local file_name = ngx.req.get_body_file()
            if file_name then
                local f = io.open(file_name, "r")
                if f then
                    data = f:read(65536)
                    f:close()
                end
            end
        end
        if not data then return false end
        local tmp = ngx.re.match(data,[[filename=\"(.+)\.(.*)\"]], "jo")
        if tmp and tmp[2] then
            if disable_upload_ext(tmp[2]) then return true end
            local ext_full = string.lower(tmp[1] .. "." .. tmp[2])
            if ngx.re.find(ext_full, "\\.(php|jsp|asp|aspx|sh|exe|dll)\\.", "ijo") then
                C:write_log('upload_ext', '上传双扩展名黑名单')
                C:return_html(config['other']['status'],other_html)
                return true
            end
        end

        local tmp_mime = ngx.re.match(data, [[Content-Type:\s*([^\r\n]+)]], "jo")
        if tmp_mime and tmp_mime[1] then
            local mime = string.lower(tmp_mime[1])
            if string.find(mime, "php") or string.find(mime, "jsp") or string.find(mime, "x-httpd") then
                C:write_log('upload_mime', '上传MIME黑名单拦截')
                C:return_html(config['other']['status'], other_html)
                return true
            end
        end

        local start_idx = string.find(data, "\r\n\r\n", string.find(data, "filename=") or 1)
        if start_idx then
            local header_data = string.sub(data, start_idx + 4, start_idx + 24)
            if string.find(header_data, "<%?php") or string.find(header_data, "<%%") or string.sub(header_data, 1, 2) == "MZ" or string.sub(header_data, 1, 4) == "\x7fELF" then
                C:write_log('upload_header', '上传恶意的可执行文件头拦截')
                C:return_html(config['other']['status'], other_html)
                return true
            end
        end
    end
    return false
end

local function waf_cookie()
    if not config['cookie']['open'] or not C:is_site_config('cookie') then return false end
    if not params["request_header"]['cookie'] then return false end
    if type(params["request_header"]['cookie']) ~= "string" then return false end
    local request_cookie = string.lower(params["request_header"]['cookie'])
    if C:ngx_match_list(cookie_rules,request_cookie,'cookie') then
        C:write_log('cookie','regular')
        C:return_html(config['cookie']['status'],cookie_html)
        return true
    end
    return false
end

local geo=nil 
local waf_country=""

local function initmaxminddb()
    if geo==nil then 
        local maxminddb
        maxminddb, geo = pcall(function() return require 'waf_maxminddb' end)
        if not maxminddb then
            C:D("debug waf error on :"..tostring(geo))
            return nil
        end
    end
    if type(geo)=='number' then return nil end
    local ok2,data=pcall(function()
        if not geo.initted() then
            geo.init("{$WAF_ROOT}/GeoLite2-City.mmdb")
        end
    end )
    if not ok2 then
        geo=nil
    end
end


local function  get_ip_country(ip)
    initmaxminddb()
    if type(geo)=='number' then return "2" end
    if geo==nil then return "2" end 
    if geo.lookup==nil then return "2" end 
    local ok, res, err = pcall(geo.lookup, ip or ngx.var.remote_addr)
    if not ok or not res then
        return "2"
    else
        -- C:D("res:"..tostring(res))
        return res
    end
end

local function get_country()
    local ip = params['ip']
    local ip_local = ngx.shared.waf_limit:get("get_country"..ip)
    if ip_local then 
        return ip_local
    end
    local ip_postion=get_ip_country(ip)
    if ip_postion=="2" then return false end 
    if ip_postion["country"]==nil then return false end 
    if ip_postion["country"]["names"]==nil then return false end 
    if ip_postion["country"]["names"]["zh-CN"]==nil then return false end 
    C:dict_set("waf_limit", "get_country"..ip,ip_postion["country"]["names"]["zh-CN"],600)
    return ip_postion["country"]["names"]["zh-CN"]
end 

local function area_limit(overall_country, server_name, status)

    if not status then
        return false
    end

    if overall_country and overall_country~="" and C:count_size(waf_area_limit)>=1 then
        for k, val in pairs(waf_area_limit) do
            -- C:D(tostring(k)..':'..tostring(val['site']['allsite']) ..':'.. tostring(val['site']['allsite'] == '1') ..':'.. tostring(val['site']['allsite']))
            if val['site']['allsite'] and val['site']['allsite'] == '1' and val['types'] == 'refuse' then
                for rk, reg_val in pairs(val['region']) do
                    if rk == overall_country then
                        C:stats_total('area', '地区限制拦截:' .. tostring(overall_country))
                        ngx.exit(403)
                        return true
                    end
                end
            end

            if val['site'][server_name] and val['site'][server_name] == '1' and val['types'] == 'refuse' then
                for rk, reg_val in pairs(val['region']) do
                    if rk == overall_country then
                        C:stats_total('area', '地区限制拦截:' .. tostring(overall_country))
                        ngx.exit(403)
                        return true
                    end
                end
            end

            if val['site']['allsite'] and val['site']['allsite'] == '1' and val['types'] == 'accept' then
                for rk, reg_val in pairs(val['region']) do
                    if rk == overall_country then
                        return false
                    end
                end
                C:stats_total('area', '非允许地区拦截:' .. tostring(overall_country))
                ngx.exit(403)
                return true
            end

            if val['site'][server_name] and val['site'][server_name] == '1' and val['types'] == 'accept' then
                for rk, reg_val in pairs(val['region']) do
                    if rk == overall_country then
                        return false
                    end
                end
                C:stats_total('area', '非允许地区拦截:' .. tostring(overall_country))
                ngx.exit(403)
                return true
            end
        end
    end
    return false
end

local function waf_404_warning()
    -- 404 超阈值警告页属于扫描器防护（日志归类 scan），必须受 scan 开关控制
    if not config['scan']['open'] or not C:is_site_config('scan') then return false end
    local warn_key = "404_warning:" .. params['ip']
    local is_warn = ngx.shared.waf_limit:get(warn_key)
    if is_warn then
        C:stats_total('scan', '404警告页面拦截')
        C:return_html(403, warning_404_html)
        return true
    end
    return false
end

local function waf_seo_white()
    local method = params['method']
    -- 仅放行安全的只读方法（GET / HEAD）
    if method ~= "GET" and method ~= "HEAD" then
        return false
    end

    local uri = params['uri'] or ngx.var.uri or ""
    local lower_uri = string.lower(uri)

    -- 校验是否命中核心 SEO 元文件白名单：
    -- 1. /robots.txt
    -- 2. /favicon.ico
    -- 3. /sitemap.xml 及其分卷与变体（/sitemap_index.xml, /sitemap*.xml, /sitemap*.txt, /sitemap*.xml.gz 等）
    local is_seo_path = false
    if lower_uri == "/robots.txt" or lower_uri == "/favicon.ico" then
        is_seo_path = true
    elseif ngx.re.find(lower_uri, "^/sitemap([-_a-z0-9]*)?\\.(xml|txt|xml\\.gz)$", "ijo") then
        is_seo_path = true
    end

    if not is_seo_path then
        return false
    end

    -- 安全防线：严防黑客利用 SEO 白名单路径携带恶意参数发起注入/漏洞攻击
    -- 参数侧检查同样尊重站点开关，否则已关闭 GET/扫描器 检测的站点仍会被拦截
    local get_on = config['get']['open'] and C:is_site_config('get')
    local scan_on = config['scan']['open'] and C:is_site_config('scan')
    if params['uri_request_args'] and next(params['uri_request_args']) ~= nil then
        if get_on and C:ngx_match_list(args_rules, params['uri_request_args'], 'args') then
            C:write_log('args', 'regular')
            C:return_html(config['get']['status'], get_html)
            return true
        end
        if get_on and C:ngx_match_list(ssrf_rules, params['uri_request_args'], 'ssrf') then
            C:write_log('ssrf', 'ssrf_args')
            C:return_html(config['get']['status'], get_html)
            return true
        end
        if scan_on and C:ngx_match_list(vuln_rules, params['uri_request_args'], 'vuln') then
            C:write_log('scan', 'vuln_args')
            C:return_html(config['get']['status'], get_html)
            return true
        end
    end

    -- 验证通过：安全放行（豁免海外地区限制、curl保护拦截、User-Agent过滤、强制JS挑战和CC频控拦截）
    return true
end

function run_app_waf()
    -- 内部管理路由与站点防护开关无关，保留面板解封能力。
    min_route()

    -- 总开关必须覆盖所有访问阶段拦截，包括请求方法、请求走私、IP 黑名单、
    -- 地区限制和上传检查；不能只包住后面的常规规则链。
    if config['open'] == false then return false end
    if type(site_config[server_name]) ~= 'table' or not C:is_site_config('open') then
        return false
    end

    if waf_method() then return true end
    if waf_smuggling() then return true end

    -- 自动放行 ACME SSL 证书验证请求 (Let's Encrypt / ZeroSSL 等)
    -- 放行整个 /.well-known/ 文件夹默认作为白名单
    local raw_uri = ngx.var.uri
    if raw_uri and (raw_uri == "/.well-known" or string.sub(raw_uri, 1, 13) == "/.well-known/") then
        return false
    end
    
    -- C:D("min_route")

    if site_config[server_name] and site_config[server_name]['open'] then
        

        -- white ip
        if waf_ip_white() then return true end
        -- C:D("waf_ip_white")


        -- url white
        if waf_url_white() then return true end
        -- C:D("waf_url_white")

        -- spider verify
        if waf_spider() then return true end

        -- black ip
        if waf_ip_black() then return true end
        -- C:D("waf_ip_black")

        -- 封禁ip返回
        if waf_drop_ip() then return true end
        -- C:D("waf_drop_ip")

        -- 404 警告拦截
        if waf_404_warning() then return true end

        -- underlying seo white (内置底层 SEO 白名单放行)
        if waf_seo_white() then return true end

        -- country limit
        if config['area_limit'] then
            local waf_country = get_country()
            if waf_country then
                if area_limit(waf_country, server_name, site_config[server_name]['open']) then return true end
            end
        end

        -- curl check
        if waf_curl() then return true end
        -- ua check
        if waf_user_agent() then return true end
        -- C:D("waf_user_agent")
        -- 蜜罐路径强拦截 (必须在常规URL检测之前)
        if waf_honeypot() then return true end

        if waf_url() then return true end
        -- C:D("waf_url")

        -- cc setting
        if waf_cc_increase() then return true end
        -- C:D("waf_cc_increase")
        if waf_cc() then return true end
        -- C:D("waf_cc")

        -- cookie检查
        if waf_cookie() then return true end
        -- C:D("waf_cookie")
        
        -- args参数拦截
        if waf_get_args() then return true end
        -- C:D("waf_get_args")

        -- 扫描软件禁止
        if waf_scan_black() then return true end
        -- C:D("waf_scan_black")
        if waf_post() then return true end
        -- C:D("waf_post")
        --------------------------------------------------------
        --------------------------------------------------------
        if X_Forwarded() then return true end
        -- C:D("X_Forwarded")
        if post_X_Forwarded() then return true end
        -- C:D("post_X_Forwarded")
        if url_ext() then return true end
        -- C:D("url_ext")
        if post_data() then return true end 
        -- C:D("post_data")
    end
end


local function waf()
    local ok, waf_err = pcall(run_app_waf)
    if not ok and waf_err ~= nil then
        ngx.log(ngx.ERR, "[op_waf] run_app_waf error: ", tostring(waf_err))
        C:D("----waf error----- " .. tostring(waf_err))
        -- Fail-Open: 出现异常时优雅放行，避免全站 500
    end
end

waf()