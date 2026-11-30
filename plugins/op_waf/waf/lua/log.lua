-- waf-engine-version: 1.7.2
local json = require "cjson"
local __WAF = require "waf_common"
local C = __WAF:getInstance()

local config = require "waf_config"
local site_config = require "waf_site"
local config_domains = require "waf_domains"

C:setConfData(config, site_config)
local server_name = C:get_sn(config_domains)
-- log_by_lua 阶段没有请求参数表，这里只注入站点名，
-- 使 C:is_site_config() 能在日志阶段正确解析站点级开关
C:setParams({ server_name = server_name })

local ok, err = pcall(function()
    local status = ngx.status
    if status ~= 404 then return end

    if config['open'] == false then return end

    -- 站点级开关必须被尊重：
    -- 1. 站点整体关闭时不做任何 404 统计与封锁；
    -- 2. 404 超阈值属于扫描器防护（日志归类 scan），受 scan 开关控制；
    -- 3. 封锁写入的 waf_drop_ip 是全局按 IP 生效的，会连累同机其它站点，
    --    因此不能绕过站点开关无条件触发。
    if not C:is_site_config('open') then return end
    if not config['scan']['open'] or not C:is_site_config('scan') then return end
    local log_on = (config['log'] == true) and C:is_site_config('log')

    local uri = tostring(ngx.unescape_uri(ngx.var.uri))
    local ext = string.match(uri, "%.([^%.]+)$")
    if ext then
        ext = string.lower(ext)
    end
    local skip = false
    if ext then
        local static_exts = {
            jpg = true, jpeg = true, png = true, gif = true, webp = true,
            ico = true, woff = true, woff2 = true, ttf = true, svg = true,
            css = true, js = true, map = true
        }
        if static_exts[ext] then
            skip = true
        end
    end

    if not skip then
        local ip = C:get_real_ip(server_name)
        local uri_hash = ngx.md5(uri)
        local uri_key = "404:uri:" .. ip .. ":" .. uri_hash
        local is_seen = ngx.shared.waf_limit:get(uri_key)
        
        -- 限制单个 IP 最大记录 100 个独立 URI Key，防止恶意字典扫描挤爆共享内存
        local ucnt_key = "404:ucnt:" .. ip
        local ucnt = ngx.shared.waf_limit:get(ucnt_key) or 0
        local allow_record_key = (ucnt < 100)

        if not is_seen then
            if allow_record_key then
                ngx.shared.waf_limit:set(uri_key, 1, 300)
                ngx.shared.waf_limit:incr(ucnt_key, 1, 0, 300)
            end
            
            local count_1m_key = "404:count:1m:" .. ip
            local count_5m_key = "404:count:5m:" .. ip
            
            local count_1m = ngx.shared.waf_limit:get(count_1m_key)
            if count_1m then
                ngx.shared.waf_limit:incr(count_1m_key, 1)
                count_1m = count_1m + 1
            else
                ngx.shared.waf_limit:set(count_1m_key, 1, 60)
                count_1m = 1
            end
            
            local count_5m = ngx.shared.waf_limit:get(count_5m_key)
            if count_5m then
                ngx.shared.waf_limit:incr(count_5m_key, 1)
                count_5m = count_5m + 1
            else
                ngx.shared.waf_limit:set(count_5m_key, 1, 300)
                count_5m = 1
            end
            
            if count_5m >= 150 then
                local retry = config['retry']['retry']
                C:dict_set("waf_drop_ip", ip, retry + 1, 5400)
                if count_5m == 150 then
                    local reason = '5分钟内产生超过150次独立404错误,封锁5400秒'
                    local params = {
                        server_name = server_name,
                        ip = ip,
                        request_header = ngx.req.get_headers(),
                        uri = uri,
                        method = ngx.req.get_method(),
                        request_uri = tostring(ngx.var.request_uri),
                        status_code = status,
                        user_agent = ngx.var.http_user_agent,
                        time = ngx.time()
                    }
                    if log_on then C:log(params, 'scan', reason) end
                    C:stats_total('scan', reason)
                end
            elseif count_1m >= 30 then
                local warn_key = "404_warning:" .. ip
                if not ngx.shared.waf_limit:get(warn_key) then
                    ngx.shared.waf_limit:set(warn_key, 1, 300)
                    local reason = '1分钟内产生超过30次独立404错误,触发警告页面'
                    local params = {
                        server_name = server_name,
                        ip = ip,
                        request_header = ngx.req.get_headers(),
                        uri = uri,
                        method = ngx.req.get_method(),
                        request_uri = tostring(ngx.var.request_uri),
                        status_code = status,
                        user_agent = ngx.var.http_user_agent,
                        time = ngx.time()
                    }
                    if log_on then C:log(params, 'scan', reason) end
                    C:stats_total('scan', reason)
                end
            end
        end
    end
end)

if not ok and err then
    ngx.log(ngx.ERR, "[op_waf] log.lua error: ", tostring(err))
end
