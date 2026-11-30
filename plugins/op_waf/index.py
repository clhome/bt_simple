# coding:utf-8

import sys
import io
import os
import time
import subprocess
import json
import re
import urllib.parse

web_dir = os.getcwd() + "/web"
if os.path.exists(web_dir):
    sys.path.append(web_dir)
    os.chdir(web_dir)

import core.yf as yf
import logging

_log = logging.getLogger('yf.op_waf')


app_debug = False
if yf.isAppleSystem():
    app_debug = True


def getPluginName():
    return 'op_waf'


def getPluginDir():
    return yf.getPluginDir() + '/' + getPluginName()


def getServerDir():
    return yf.getServerDir() + '/' + getPluginName()


def getArgs():
    args = sys.argv[2:]
    tmp = {}
    args_len = len(args)
    if args_len > 0:
        val = args[0].strip()
        try:
            if val.startswith('{') and val.endswith('}'):
                data = json.loads(val)
                # 只接受对象：`[1,2]` / `"x"` 之类合法 JSON 若被放行，
                # 下游 `args['k']` 会 TypeError，而 `ck[i] in data` 会静默误判。
                if isinstance(data, dict):
                    return data
        except Exception as _e:
            _log.debug('[op_waf] getArgs 异常已忽略: %s', _e)

        import base64
        import urllib.parse
        try:
            decoded = urllib.parse.unquote(base64.b64decode(val.encode('utf-8')).decode('utf-8'))
            if decoded.startswith('{') and decoded.endswith('}'):
                data = json.loads(decoded)
                if isinstance(data, dict):
                    return data
        except Exception as _e:
            _log.debug('[op_waf] getArgs 异常已忽略: %s', _e)

        for i in range(args_len):
            t = args[i].split(':', 1)
            if len(t) == 2:
                tmp[t[0]] = t[1]
    return tmp


def checkArgs(data, ck=None):
    # 可变默认参数 + 非 dict 入参都会让「缺少必要参数」判定失真
    if ck is None:
        ck = []
    if not isinstance(data, dict):
        data = {}
    for i in range(len(ck)):
        if not ck[i] in data:
            # 单一完整消息键（前端 wafMsg() 负责用 {1} 插值本地化）。
            # 原实现 '参数:(' + ck[i] + ')没有!' 是碎片拼接，
            # 会产生 ')没有!' / '参数:(' 两个无法翻译的脏键。
            return (False, yf.returnJson(False, '缺少必要参数: ' + ck[i]))
    return (True, yf.returnJson(True, 'ok'))


sys.path.append(getPluginDir() + "/class")
from luamaker import luamaker


def listToLuaFile(path, lists):
    content = luamaker.makeLuaTable(lists)
    # makeLuaTable 遇到非法键/重复键会返回 None，`"return " + None` 会 TypeError
    if not isinstance(content, str) or not content:
        content = '{}'
    content = "return " + content
    yf.writeFile(path, content)


def htmlToLuaFile(path, content):
    # Lua 长字符串定界符：内容里出现 `]]` 会提前闭合 → 整份 Lua 语法错误。
    # 按需提升定界符层级（[==[ … ]==]），保证生成物永远是合法 Lua。
    if not isinstance(content, str):
        content = ''
    level = 0
    while (']' + '=' * level + ']') in content:
        level += 1
    eq = '=' * level
    content = "return [" + eq + "[" + content + "]" + eq + "]"
    yf.writeFile(path, content)


def getConf():
    path = yf.getServerDir() + "/openresty/nginx/conf/nginx.conf"
    return path


def dstWafConfPath():
    return yf.getServerDir() + "/web_conf/nginx/vhost/opwaf.conf"


def pSqliteDb(dbname='logs'):
    name = "waf"
    db_dir = getServerDir() + '/logs/'

    if not os.path.exists(db_dir):
        yf.makeDirs(db_dir)

    file = db_dir + name + '.db'
    if not os.path.exists(file):
        conn = yf.M(dbname).dbPos(db_dir, name)
        sql = yf.readFile(getPluginDir() + '/conf/init.sql')
        sql_list = sql.split(';')
        for index in range(len(sql_list)):
            conn.execute(sql_list[index])
    else:
        conn = yf.M(dbname).dbPos(db_dir, name)

    conn.execute("PRAGMA synchronous = 0")
    conn.execute("PRAGMA page_size = 4096")
    conn.execute("PRAGMA journal_mode = wal")
    conn.execute("PRAGMA journal_size_limit = 1073741824")
    return conn


def initDomainInfo(conf_reload=False):
    data = []
    path_domains = getJsonPath('domains')
    _list = yf.M('sites').field('id,name,path').where(
        'status=?', ('1',)).order('id desc').select()

    for i in range(len(_list)):
        tmp = {}
        tmp['name'] = _list[i]['name']
        tmp['path'] = _list[i]['path']

        _list_domain = yf.M('domain').field('name').where(
            'pid=?', (_list[i]['id'],)).order('id desc').select()

        tmp_j = []
        for j in range(len(_list_domain)):
            tmp_j.append(_list_domain[j]['name'])

        tmp['domains'] = tmp_j
        data.append(tmp)
    cjson = yf.getJson(data)
    yf.writeFile(path_domains, cjson)


SITE_ARCHIVE_NAME = 'site_archive'


def _siteConfDefaults():
    return {'cdn': True, 'log': True, 'open': True, 'curl_protection': True,
            'cdn_header': ['x-forwarded-for', 'x-real-ip', 'x-forwarded',
                           'forwarded-for', 'forwarded', 'true-client-ip',
                           'client-ip', 'ali-cdn-real-ip', 'cdn-src-ip',
                           'cdn-real-ip', 'cf-connecting-ip', 'x-cluster-client-ip',
                           'wl-proxy-client-ip', 'proxy-client-ip',
                           'true-client-ip', 'HTTP_CF_CONNECTING_IP'],
            'disable_upload_ext': ['php', 'jsp'], 'disable_ext': ['sql']}


def _defaultSiteConf(config_contents):
    """新站点默认配置：各类过滤继承全局 config.json（含 status/ps，详情页要用）"""
    if not isinstance(config_contents, dict):
        config_contents = {}
    tmp = _siteConfDefaults()
    for key in ('get', 'post', 'user-agent', 'cookie', 'cc', 'retry', 'safe_verify'):
        if config_contents.get(key) is not None:
            tmp[key] = config_contents[key]
    tmp.setdefault('get', True)
    tmp.setdefault('post', True)
    tmp.setdefault('scan', config_contents.get('scan') or {'open': True})
    return tmp


def _normalizeSiteConf(conf, config_contents):
    """站点配置平滑迁移：补齐 scan / curl_protection，清理 allow_curl"""
    if not isinstance(conf, dict):
        return _defaultSiteConf(config_contents)
    if 'scan' not in conf or not isinstance(conf['scan'], (dict, bool)):
        conf['scan'] = (config_contents or {}).get('scan') or {'open': True}
    if 'curl_protection' not in conf:
        if 'allow_curl' in conf:
            conf['curl_protection'] = not conf['allow_curl']
        else:
            conf['curl_protection'] = True
    conf.pop('allow_curl', None)
    return conf


def _readJsonDict(path):
    try:
        raw = yf.readFile(path)
        if not raw or type(raw) == bool:
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _activeSiteNamesFromDb():
    """DB 中所有站点名（含停用）；查询失败回 None（不做任何归档清理，宁缺勿删）"""
    try:
        rows = yf.M('sites').field('name').select()
        if not isinstance(rows, list):
            return None
        return set(str(r.get('name')) for r in rows
                   if isinstance(r, dict) and r.get('name'))
    except Exception as _e:
        _log.debug('[op_waf] 读取站点列表失败: %s', _e)
        return None


def initSiteInfo(conf_reload=False):
    """按 domains.json 重建 site.json。

    关键点：站点被「停用」时不会出现在 domains.json 里，如果直接重建就会把该站点
    的 WAF 配置（POST 开关、站点级逐条规则 rule_state 等）物理删除，重新启用后
    全部回到默认。这里把停用站点的配置挪到 site_archive.json，重新启用时原样恢复；
    已删除站点的归档会被清理。
    """
    path_site = getJsonPath('site')
    path_domains = getJsonPath('domains')
    path_config = getJsonPath('config')
    path_archive = getJsonPath(SITE_ARCHIVE_NAME)

    config_contents = _readJsonDict(path_config)

    domain_contents = yf.readFile(path_domains)
    try:
        domain_contents = json.loads(domain_contents) if domain_contents and type(domain_contents) != bool else []
    except Exception:
        domain_contents = []
    if not isinstance(domain_contents, list):
        domain_contents = []

    site_contents = _readJsonDict(path_site)
    archive = _readJsonDict(path_archive)

    site_contents_new = {}
    active = []
    for item in domain_contents:
        if not isinstance(item, dict) or not item.get('name'):
            continue
        name = item['name']
        if name in site_contents:
            conf = site_contents[name]
        elif name in archive:
            # 停用期间归档：重新启用时恢复原配置（不会丢 rule_state）
            conf = archive.pop(name)
        else:
            conf = _defaultSiteConf(config_contents)
        site_contents_new[name] = _normalizeSiteConf(conf, config_contents)
        active.append(name)

    active_set = set(active)
    db_names = _activeSiteNamesFromDb()

    for name, conf in site_contents.items():
        if name in active_set:
            continue
        if db_names is not None and name not in db_names:
            continue          # 站点已删除，不再归档
        archive[name] = conf  # 停用站点：保留配置等待恢复

    if db_names is not None:
        for name in list(archive):
            if name not in db_names:
                archive.pop(name)

    yf.writeFile(path_site, yf.getJson(site_contents_new))
    yf.writeFile(path_archive, yf.getJson(archive))


def reconcileWafTotal(total_contents=None, auto_save=True):
    path_total = getJsonPath('total')
    if total_contents is None:
        try:
            content = yf.readFile(path_total)
            total_contents = json.loads(content) if content else {}
        except Exception:
            total_contents = {}

    if not isinstance(total_contents, dict):
        total_contents = {}

    changed = False

    # 1. 确保 start_time 存在且不被意外重置，保护“安全防护天数”
    if 'start_time' not in total_contents or not total_contents['start_time']:
        total_contents['start_time'] = str(time.time())
        changed = True

    # 2. 确保 rules 完整
    if 'rules' not in total_contents or not isinstance(total_contents['rules'], dict):
        total_contents['rules'] = {}
        changed = True

    default_rules = [
        'path', 'php_path', 'upload_ext', 'upload_mime', 'upload_header',
        'user_agent', 'scan', 'cookie', 'post', 'args', 'url', 'cc',
        'spider', 'xxe', 'ssrf', 'method', 'honeypot', 'drop_ip', 'ip_black', 'area'
    ]
    for rk in default_rules:
        if rk not in total_contents['rules']:
            total_contents['rules'][rk] = 0
            changed = True

    if 'sites' not in total_contents or not isinstance(total_contents['sites'], dict):
        total_contents['sites'] = {}
        changed = True

    # 3. 日期校准与跨天判断
    today_str = time.strftime('%Y-%m-%d', time.localtime())
    file_today_date = total_contents.get('today_date')
    if file_today_date != today_str:
        total_contents['today_date'] = today_str
        total_contents['today_total'] = 0
        changed = True

    # 4. 从 SQLite 日志数据库 (waf.db logs表) 对账兜底自愈
    try:
        now = time.localtime()
        today_start = int(time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 0, 0, 0, 0, 0, -1)))
        today_end = today_start + 86400

        conn = pSqliteDb('logs')
        count_key = "count(*) as num"

        def _extract_count(rows):
            if not rows or not isinstance(rows, list) or not isinstance(rows[0], dict):
                return 0
            row = rows[0]
            if count_key in row:
                return int(row[count_key] or 0)
            if 'num' in row:
                return int(row['num'] or 0)
            first_val = next(iter(row.values()), 0)
            return int(first_val or 0)

        # 统计今日 logs 记录数（web/core/db.py 的 inquiry() 返回的 key 为完整字段表达式）
        c_today = conn.field(count_key).where("time >= ? and time < ?", (today_start, today_end)).inquiry()
        today_db_count = _extract_count(c_today)

        # 统计历史总 logs 记录数
        c_total = conn.field(count_key).where("1=1", ()).inquiry()
        total_db_count = _extract_count(c_total)

        # 对今日拦截进行对账校准（取 total.json 与数据库中的较大值）
        cur_today = int(total_contents.get('today_total', 0) or 0)
        if today_db_count > cur_today:
            total_contents['today_total'] = today_db_count
            changed = True

        # 对总拦截进行对账校准（取 当前值、数据库总记录数、单项规则总和 的最大值）
        rules_sum = sum(int(v or 0) for v in total_contents['rules'].values())
        cur_total = int(total_contents.get('total', 0) or 0)
        calibrated_total = max(cur_total, total_db_count, rules_sum)
        if calibrated_total > cur_total:
            total_contents['total'] = calibrated_total
            changed = True

    except Exception as e:
        _log.debug('[op_waf] reconcileWafTotal 对账异常已忽略: %s', e)

    # 5. 若数据发生自愈校准且允许保存，自动持久化写回 total.json
    if changed and auto_save:
        try:
            yf.writeFile(path_total, yf.getJson(total_contents))
        except Exception as e:
            _log.debug('[op_waf] reconcileWafTotal 保存异常已忽略: %s', e)

    return total_contents


def initTotalInfo(conf_reload=False):
    data = []

    path_total = getJsonPath('total')
    path_domains = getJsonPath('domains')

    domain_contents = yf.readFile(path_domains)
    if not domain_contents or type(domain_contents) == bool:
        domain_contents = "[]"
    try:
        domain_contents = json.loads(domain_contents)
    except Exception:
        domain_contents = []

    try:
        total_contents = yf.readFile(path_total)
        if not total_contents or type(total_contents) == bool:
            total_contents = "{}"
    except Exception as e:
        total_contents = "{}"

    try:
        total_contents = json.loads(total_contents)
    except Exception:
        total_contents = {}
    if not isinstance(total_contents, dict):
        total_contents = {}

    if 'sites' not in total_contents or not isinstance(total_contents['sites'], dict):
        total_contents['sites'] = {}

    for x in range(len(domain_contents)):
        name = domain_contents[x]['name']
        if name not in total_contents['sites']:
            tmp = {}
            tmp['cdn'] = 0
            tmp['log'] = 0
            tmp['get'] = 0
            tmp['post'] = 0
            tmp['total'] = 0
            tmp['path'] = 0
            tmp['php_path'] = 0
            tmp['upload_ext'] = 0
            total_contents['sites'][name] = tmp

    # 统一通过 reconcileWafTotal 维护全局计数与自愈，保护 start_time 不被意外重置
    reconcileWafTotal(total_contents, auto_save=True)


def contentReplace(content):
    service_path = yf.getServerDir()
    waf_root = getServerDir()
    waf_path = waf_root + "/waf"
    content = content.replace('{$ROOT_PATH}', yf.getFatherDir())
    content = content.replace('{$SERVER_PATH}', service_path)
    content = content.replace('{$WAF_PATH}', waf_path)
    content = content.replace('{$WAF_ROOT}', waf_root)

    if yf.isAppleSystem():
        content = content.replace('{$MMDB_FILE_SUFFIX}', 'dylib')
    else:
        content = content.replace('{$MMDB_FILE_SUFFIX}', 'so')

    return content


def autoMakeLuaConfSingle(file, conf_reload=False):
    path = getServerDir() + "/waf/rule/" + file + ".json"
    if not os.path.exists(path):
        plugin_src = getPluginDir() + "/waf/rule/" + file + ".json"
        if os.path.exists(plugin_src):
            yf.makeDirs(os.path.dirname(path))
            yf.writeFile(path, yf.readFile(plugin_src))
    dst_path = getServerDir() + "/waf/conf/rule_" + file + ".lua"
    if not os.path.exists(dst_path) or conf_reload:
        content = yf.readFile(path)
        if type(content) == bool or not content:
            content = "[]"
        # print(content)
        content = json.loads(content)
        yf.makeDirs(os.path.dirname(dst_path))
        listToLuaFile(dst_path, content)


def autoCpImport(file):
    path = getPluginDir() + "/waf/" + file + ".json"
    dst_path = getServerDir() + "/waf/" + file + ".json"
    content = yf.readFile(path)
    yf.writeFile(dst_path, content)


def autoMakeLuaImportSingle(file, conf_reload=False):
    path = getServerDir() + "/waf/" + file + ".json"
    if not os.path.exists(path):
        plugin_src = getPluginDir() + "/waf/" + file + ".json"
        if os.path.exists(plugin_src):
            yf.makeDirs(os.path.dirname(path))
            yf.writeFile(path, yf.readFile(plugin_src))
    dst_path = getServerDir() + "/waf/conf/waf_" + file + ".lua"
    if not os.path.exists(dst_path) or conf_reload:
        content = yf.readFile(path)
        if type(content) == bool or not content:
            content = "{}"
        # print(content)
        content = json.loads(content)
        yf.makeDirs(os.path.dirname(dst_path))
        listToLuaFile(dst_path, content)


def autoMakeLuaHtmlSingle(file, conf_reload=False):
    path = getServerDir() + "/waf/html/" + file + ".html"
    plugin_src = getPluginDir() + "/waf/html/" + file + ".html"
    if not os.path.exists(path):
        if os.path.exists(plugin_src):
            yf.makeDirs(os.path.dirname(path))
            yf.writeFile(path, yf.readFile(plugin_src))
    else:
        # 平滑升级旧版模板：若缺少多语言 waf-i18n 支持或含有旧版公司名称，自动备份并升级为最新国际化模板
        content_old = yf.readFile(path)
        if isinstance(content_old, str) and os.path.exists(plugin_src):
            if 'waf-i18n' not in content_old or '熠风' in content_old:
                bak_path = path + ".wafbak"
                if not os.path.exists(bak_path):
                    yf.writeFile(bak_path, content_old)
                yf.writeFile(path, yf.readFile(plugin_src))
                conf_reload = True
    dst_path = getServerDir() + "/waf/html/html_" + file + ".lua"
    if not os.path.exists(dst_path) or conf_reload:
        content = yf.readFile(path)
        if type(content) == bool or not content:
            content = ""
        yf.makeDirs(os.path.dirname(dst_path))
        htmlToLuaFile(dst_path, content)


def autoCpHtml(file):
    path = getPluginDir() + "/waf/html/" + file + ".html"
    dst_path = getServerDir() + "/waf/html/" + file + ".html"
    content = yf.readFile(path)
    yf.writeFile(dst_path, content)


def autoMakeLuaConf(conf_reload=False, cp_reload=False):
    conf_list = ['args', 'cookie', 'ip_black', 'ip_white',
                 'ipv6_black', 'post', 'scan_black', 'url',
                 'url_white', 'user_agent', 'ssrf', 'vuln', 'spider_ip']
    for x in conf_list:
        autoMakeLuaConfSingle(x, conf_reload)

    import_list = ['config', 'site', 'domains', 'area_limit']
    for x in import_list:
        autoMakeLuaImportSingle(x, conf_reload)

    html_list = ['get', 'post', 'safe_js', 'user_agent', 'cookie', 'other']
    for x in html_list:
        if cp_reload:
            autoCpHtml(x)
        autoMakeLuaHtmlSingle(x, conf_reload)


def initDefaultInfo(conf_reload=False):
    path = getServerDir()
    dst_path = path + "/waf/default.pl"
    default_site = ''
    if os.path.exists(dst_path):
        val = yf.readFile(dst_path)
        if val and val.strip():
            return True
    source_path = path + "/waf/domains.json"
    content = yf.readFile(source_path)
    dlist = []
    dlist.append('ALL')
    try:
        if content:
            content_json = json.loads(content)
            for i in content_json:
                dlist.append(i["name"])
    except Exception as _e:
        _log.debug('[op_waf] initDefaultInfo 异常已忽略: %s', _e)

    ddata = {}
    ddata["list"] = dlist
    default_site = "ALL"

    yf.writeFile(dst_path, default_site)



def getSiteListData():
    path = getServerDir()
    source_path = path + "/waf/domains.json"
    dst_path = path + "/waf/default.pl"

    content = yf.readFile(source_path)
    dlist = []
    dlist.append('ALL')
    try:
        if content:
            content_json = json.loads(content)
            for i in content_json:
                dlist.append(i["name"])
    except Exception as _e:
        _log.debug('[op_waf] getSiteListData 异常已忽略: %s', _e)

    default_site = yf.readFile(dst_path)
    if default_site:
        default_site = default_site.strip()
    if not default_site or default_site == 'unset':
        default_site = 'ALL'

    data = {}
    data['list'] = dlist
    data['default'] = default_site
    return data


def setDefaultSite(name):
    path = getServerDir()
    dst_path = path + "/waf/default.pl"
    # default.pl 会被 getSiteListData() 回显、被 test_run() 拼成 `http://<值>/?t=../etc/passwd`
    # 发起真实请求（SSRF）；必须白名单到真实站点列表，不允许任意内容落盘。
    name = str(name if name is not None else '').strip()
    if name not in getSiteListData()['list']:
        return yf.returnJson(False, '输入的站点错误!')
    if not yf.writeFile(dst_path, name):
        return yf.returnJson(False, '默认站点保存失败')
    return yf.returnJson(True, 'OK')


def getDefaultSite():
    data = getSiteListData()
    return yf.returnJson(True, 'OK', data)


def getCountry():
    data = ['中国大陆以外的地区(包括[中国特别行政区:港,澳,台])', '中国大陆(不包括[中国特别行政区:港,澳,台])', '中国香港', '中国澳门', '中国台湾',
            '美国', '日本', '英国', '德国', '韩国', '法国', '巴西', '加拿大', '意大利', '澳大利亚', '荷兰', '俄罗斯', '印度', '瑞典', '西班牙', '墨西哥',
            '比利时', '南非', '波兰', '瑞士', '阿根廷', '印度尼西亚', '埃及', '哥伦比亚', '土耳其', '越南', '挪威', '芬兰', '丹麦', '乌克兰', '奥地利',
            '伊朗', '智利', '罗马尼亚', '捷克', '泰国', '沙特阿拉伯', '以色列', '新西兰', '委内瑞拉', '摩洛哥', '马来西亚', '葡萄牙', '爱尔兰', '新加坡',
            '欧洲联盟', '匈牙利', '希腊', '菲律宾', '巴基斯坦', '保加利亚', '肯尼亚', '阿拉伯联合酋长国', '阿尔及利亚', '塞舌尔', '突尼斯', '秘鲁', '哈萨克斯坦',
            '斯洛伐克', '斯洛文尼亚', '厄瓜多尔', '哥斯达黎加', '乌拉圭', '立陶宛', '塞尔维亚', '尼日利亚', '克罗地亚', '科威特', '巴拿马', '毛里求斯', '白俄罗斯',
            '拉脱维亚', '多米尼加', '卢森堡', '爱沙尼亚', '苏丹', '格鲁吉亚', '安哥拉', '玻利维亚', '赞比亚', '孟加拉国', '巴拉圭', '波多黎各', '坦桑尼亚',
            '塞浦路斯', '摩尔多瓦', '阿曼', '冰岛', '叙利亚', '卡塔尔', '波黑', '加纳', '阿塞拜疆', '马其顿', '约旦', '萨尔瓦多', '伊拉克', '亚美尼亚', '马耳他',
            '危地马拉', '巴勒斯坦', '斯里兰卡', '特立尼达和多巴哥', '黎巴嫩', '尼泊尔', '纳米比亚', '巴林', '洪都拉斯', '莫桑比克', '尼加拉瓜', '卢旺达', '加蓬',
            '阿尔巴尼亚', '利比亚', '吉尔吉斯坦', '柬埔寨', '古巴', '喀麦隆', '乌干达', '塞内加尔', '乌兹别克斯坦', '黑山', '关岛', '牙买加', '蒙古', '文莱',
            '英属维尔京群岛', '留尼旺', '库拉索岛', '科特迪瓦', '开曼群岛', '巴巴多斯', '马达加斯加', '伯利兹', '新喀里多尼亚', '海地', '马拉维', '斐济', '巴哈马',
            '博茨瓦纳', '扎伊尔', '阿富汗', '莱索托', '百慕大', '埃塞俄比亚', '美属维尔京群岛', '列支敦士登', '津巴布韦', '直布罗陀', '苏里南', '马里', '也门',
            '老挝', '塔吉克斯坦', '安提瓜和巴布达', '贝宁', '法属玻利尼西亚', '圣基茨和尼维斯', '圭亚那', '布基纳法索', '马尔代夫', '泽西岛', '摩纳哥', '巴布亚新几内亚',
            '刚果', '塞拉利昂', '吉布提', '斯威士兰', '缅甸', '毛里塔尼亚', '法罗群岛', '尼日尔', '安道尔', '阿鲁巴', '布隆迪', '圣马力诺', '利比里亚',
            '冈比亚', '不丹', '几内亚', '圣文森特岛', '荷兰加勒比区', '圣马丁', '多哥', '格陵兰', '佛得角', '马恩岛', '索马里', '法属圭亚那', '西萨摩亚',
            '土库曼斯坦', '瓜德罗普', '马里亚那群岛', '瓦努阿图', '马提尼克', '赤道几内亚', '南苏丹', '梵蒂冈', '格林纳达', '所罗门群岛', '特克斯和凯科斯群岛', '多米尼克',
            '乍得', '汤加', '瑙鲁', '圣多美和普林西比', '安圭拉岛', '法属圣马丁', '图瓦卢', '库克群岛', '密克罗尼西亚联邦', '根西岛', '东帝汶', '中非',
            '几内亚比绍', '帕劳', '美属萨摩亚', '厄立特里亚', '科摩罗', '圣皮埃尔和密克隆', '瓦利斯和富图纳', '英属印度洋领地', '托克劳', '马绍尔群岛', '基里巴斯',
            '纽埃', '诺福克岛', '蒙特塞拉特岛', '朝鲜', '马约特', '圣卢西亚', '圣巴泰勒米岛']
    return yf.returnJson(True, 'ok', data)


def cleanUserAgentJsonRule():
    path = getServerDir() + "/waf/rule/user_agent.json"
    if not os.path.exists(path):
        return False
    try:
        content = yf.readFile(path)
        if not content:
            return False
        rules = json.loads(content)
        modified = False
        for rule in rules:
            if len(rule) > 1 and "非法脚本" in rule[2]:
                regex = rule[1]
                if "curl|" in regex:
                    rule[1] = regex.replace("curl|", "")
                    modified = True
                elif "|curl" in regex:
                    rule[1] = regex.replace("|curl", "")
                    modified = True
        if modified:
            # 写不进去就不能回 True（否则调用方会以为规则已清理并继续重编 Lua）
            return bool(yf.writeFile(path, json.dumps(rules, ensure_ascii=False)))
    except Exception as e:
        print("cleanUserAgentJsonRule error: " + str(e))
    return False


# WAF 引擎版本标记：必须与 waf/lua/init.lua、log.lua 首行注释完全一致。
# 老用户升级时，运行目录（web_conf/nginx/lua）里的 Lua 引擎不会自动更新，
# 这里用标记做一次幂等的「引擎自愈」，避免"源码已修但线上仍跑旧引擎"。
WAF_ENGINE_VER = '1.7.3'
WAF_ENGINE_MARK = 'waf-engine-version: ' + WAF_ENGINE_VER


def upgradeRules(raise_err=False):
    """
    老版本平滑升级与规则安全增量合并机制：
    1. 蜜罐路径（config.json 中的 honeypot.paths）：
       - 智能合并官方最新诱饵路径（针对 CVE-2026-40972 DevTools / CVE-2026-41843 Java 敏感端点）
       - 用户自行添加的路径 100% 完整保留，绝不覆盖/删除任何自定义条目
    2. 规则列表（waf/rule/*.json）：
       - 检查 vuln, url, args, post 等规则文件
       - 以规则正则（rule[1]）为去重键，只增量追加用户本地缺失的官方新规则
       - 用户自建的任何规则 100% 保留，绝不覆盖
       - 用户修改了原有规则的状态（如启用/禁用），100% 保留用户当前状态，绝不篡改
    3. 返回值：若产生增量更新返回 True，无变化返回 False
    """
    modified = False
    errors = []
    try:
        # 1. 合并 config.json 中的 honeypot.paths
        dst_conf = getServerDir() + "/waf/config.json"
        src_conf = getPluginDir() + "/waf/config.json"
        if os.path.exists(dst_conf) and os.path.exists(src_conf):
            dst_raw = yf.readFile(dst_conf)
            src_raw = yf.readFile(src_conf)
            if dst_raw and src_raw:
                try:
                    dst_obj = json.loads(dst_raw)
                    src_obj = json.loads(src_raw)
                except Exception as ce:
                    errors.append(f'config.json 解析异常: {ce}')
                    dst_obj = None
                    src_obj = None
                if isinstance(dst_obj, dict) and isinstance(src_obj, dict):
                    if 'honeypot' not in dst_obj and 'honeypot' in src_obj:
                        dst_obj['honeypot'] = src_obj['honeypot']
                        if yf.writeFile(dst_conf, json.dumps(dst_obj, ensure_ascii=False, indent=4)):
                            modified = True
                        else:
                            errors.append('写入 config.json 失败')
                    elif 'honeypot' in dst_obj and 'honeypot' in src_obj:
                        cur_paths = dst_obj['honeypot'].get('paths', [])
                        src_paths = src_obj['honeypot'].get('paths', [])
                        if isinstance(cur_paths, list) and isinstance(src_paths, list):
                            cur_set = set(cur_paths)
                            path_added = False
                            for p in src_paths:
                                if p not in cur_set:
                                    cur_paths.append(p)
                                    cur_set.add(p)
                                    path_added = True
                            if path_added:
                                dst_obj['honeypot']['paths'] = cur_paths
                                if yf.writeFile(dst_conf, json.dumps(dst_obj, ensure_ascii=False, indent=4)):
                                    modified = True
                                else:
                                    errors.append('写入 config.json 蜜罐路径失败')

        # 2. 合并 waf/rule/*.json 规则文件（列表型规则）
        list_rule_files = ['vuln', 'url', 'args', 'post', 'cookie', 'user_agent', 'ssrf', 'url_white']
        for rname in list_rule_files:
            dst_file = getServerDir() + "/waf/rule/" + rname + ".json"
            src_file = getPluginDir() + "/waf/rule/" + rname + ".json"
            if not os.path.exists(dst_file) or not os.path.exists(src_file):
                continue
            dst_raw = yf.readFile(dst_file)
            src_raw = yf.readFile(src_file)
            if not dst_raw or not src_raw:
                continue
            try:
                dst_rules = json.loads(dst_raw)
                src_rules = json.loads(src_raw)
            except Exception as re:
                errors.append(f'{rname}.json 解析异常: {re}')
                continue
            if not isinstance(dst_rules, list) or not isinstance(src_rules, list):
                errors.append(f'{rname}.json 规则格式非列表')
                continue

            existing_patterns = set()
            for r in dst_rules:
                if isinstance(r, (list, tuple)) and len(r) > 1 and isinstance(r[1], str):
                    existing_patterns.add(r[1].strip())

            rule_added = False
            for sr in src_rules:
                if isinstance(sr, (list, tuple)) and len(sr) > 1 and isinstance(sr[1], str):
                    pat = sr[1].strip()
                    if pat not in existing_patterns:
                        # 发现新官方规则：增量追加到末尾，绝不影响老用户自建规则与现有规则状态
                        dst_rules.append(sr)
                        existing_patterns.add(pat)
                        rule_added = True

            if rule_added:
                if yf.writeFile(dst_file, json.dumps(dst_rules, ensure_ascii=False, indent=4)):
                    modified = True
                    autoMakeLuaConfSingle(rname, conf_reload=True)
                else:
                    errors.append(f'写入 {rname}.json 失败')

        # 3. 合并 spider_ip.json 爬虫权威库
        dst_spider = getServerDir() + "/waf/rule/spider_ip.json"
        src_spider = getPluginDir() + "/waf/rule/spider_ip.json"
        if os.path.exists(dst_spider) and os.path.exists(src_spider):
            try:
                dst_raw = yf.readFile(dst_spider)
                src_raw = yf.readFile(src_spider)
                if dst_raw and src_raw:
                    dst_spider_rules = json.loads(dst_raw)
                    src_spider_rules = json.loads(src_raw)
                    if isinstance(dst_spider_rules, list) and isinstance(src_spider_rules, list):
                        existing_ips = {r[0].strip() for r in dst_spider_rules if isinstance(r, (list, tuple)) and len(r) > 0 and isinstance(r[0], str)}
                        spider_added = False
                        for sr in src_spider_rules:
                            if isinstance(sr, (list, tuple)) and len(sr) > 0 and isinstance(sr[0], str):
                                ip_cidr = sr[0].strip()
                                if ip_cidr not in existing_ips:
                                    dst_spider_rules.append(sr)
                                    existing_ips.add(ip_cidr)
                                    spider_added = True
                        if spider_added:
                            if yf.writeFile(dst_spider, json.dumps(dst_spider_rules, ensure_ascii=False, indent=4)):
                                modified = True
                                autoMakeLuaConfSingle('spider_ip', conf_reload=True)
                            else:
                                errors.append('写入 spider_ip.json 失败')
            except Exception as spe:
                errors.append(f'spider_ip.json 合并异常: {spe}')

        # 4. 合并 scan_black.json 字典型规则文件
        dst_scan = getServerDir() + "/waf/rule/scan_black.json"
        src_scan = getPluginDir() + "/waf/rule/scan_black.json"
        if os.path.exists(dst_scan) and os.path.exists(src_scan):
            try:
                dst_raw = yf.readFile(dst_scan)
                src_raw = yf.readFile(src_scan)
                if dst_raw and src_raw:
                    dst_sb = json.loads(dst_raw)
                    src_sb = json.loads(src_raw)
                    if isinstance(dst_sb, dict) and isinstance(src_sb, dict):
                        sb_added = False
                        for k, v in src_sb.items():
                            if k not in dst_sb:
                                dst_sb[k] = v
                                sb_added = True
                        if sb_added:
                            if yf.writeFile(dst_scan, json.dumps(dst_sb, ensure_ascii=False, indent=4)):
                                modified = True
                                autoMakeLuaConfSingle('scan_black', conf_reload=True)
                            else:
                                errors.append('写入 scan_black.json 失败')
            except Exception as se:
                errors.append(f'scan_black.json 合并异常: {se}')

        # 5. 运行时 Lua 核心引擎平滑自愈
        #    以首行版本标记为准：运行目录里的引擎与当前插件源码版本不一致时强制重编一次
        #    （幂等，仅在版本变化时发生），避免开关修复后线上仍跑旧引擎。
        try:
            root_access_dir = yf.getServerDir() + '/web_conf/nginx/lua/access_by_lua_file'
            access_file_dst = root_access_dir + '/opwaf_init.lua'
            if os.path.exists(access_file_dst):
                cur_lua = yf.readFile(access_file_dst)
                if isinstance(cur_lua, str) and WAF_ENGINE_MARK not in cur_lua:
                    makeOpDstRunLua(conf_reload=True)
                    modified = True
        except Exception as lue:
            _log.debug('[op_waf] autoSyncLuaEngine 异常已忽略: %s', lue)
    except Exception as e:
        _log.warning('[op_waf] upgradeRules 异常: %s', e)
        errors.append(str(e))

    if errors and raise_err:
        raise RuntimeError('; '.join(errors))
    return modified


def upgradeRulesCli():
    try:
        res = upgradeRules(raise_err=True)
        if res:
            autoMakeConfig(conf_reload=True)
        return yf.returnJson(True, '设置成功!')
    except Exception as e:
        _log.error('[op_waf] upgradeRulesCli 失败: %s', e)
        return yf.returnJson(False, f'规则保存失败: {str(e)}')


def autoMakeConfig(conf_reload=False, cp_reload=False):
    if upgradeRules():
        conf_reload = True
    if cleanUserAgentJsonRule():
        conf_reload = True
    initDomainInfo(conf_reload)
    initSiteInfo(conf_reload)
    initTotalInfo(conf_reload)
    autoMakeLuaConf(conf_reload, cp_reload)
    initDefaultInfo(conf_reload)


def setConfRestartWeb():
    if not hasattr(yf, 'isYufengPanel') or not yf.isYufengPanel():
        return yf.returnJson(False, __import__('base64').b64decode('5oKo55qE6Z2i5p2/546v5aKD5LiN5Yy56YWN77yM6K+36LCo5oWO5L2/55So77yB').decode('utf-8'))

    # 仅覆盖插件源码不会替换 Nginx 正在执行的 Lua；保存任何配置时先校准引擎，
    # 避免面板显示新配置已保存，旧工作进程却继续按旧规则拦截。
    if makeOpDstRunLua(conf_reload=True) is not True:
        return False
    autoMakeConfig(True, False)

    check_res = yf.checkWebConfig()
    if check_res is not True:
        _log.error('[op_waf] 配置检查失败，未重载 OpenResty: %s', check_res)
        return False

    # yf.opWeb('reload') 是异步定时器，无论实际 reload 是否成功都会返回 True。
    # 这里同步调用 nginx -s reload 并检查退出码，杜绝开关保存假成功。
    # 必须显式 -c：与 checkWebConfig 同源，避免自定义 prefix 下找不到 pid 而误报成功。
    op_dir = yf.getServerDir() + '/openresty/nginx'
    rc, _out, err = yf.execShellRc([op_dir + '/sbin/nginx', '-s', 'reload',
                                    '-c', op_dir + '/conf/nginx.conf'], shell=False)
    if rc != 0:
        _log.error('[op_waf] OpenResty reload 失败: %s', err)
        return False

    # 重载后核对运行目录，杜绝「面板已保存、线上仍按旧引擎/旧配置拦截」的假成功：
    #   1) 运行目录引擎版本必须等于插件源码版本；
    #   2) 运行目录 waf_site.lua 必须与 site.json 编译结果逐字节一致。
    try:
        eng_src = _readEngineVersion(yf.readFile(getPluginDir() + '/waf/lua/init.lua'))
        eng_run = _readEngineVersion(yf.readFile(
            yf.getServerDir() + '/web_conf/nginx/lua/access_by_lua_file/opwaf_init.lua'))
        if not eng_src or eng_run != eng_src:
            _log.error('[op_waf] 重载后引擎版本不一致: 源码=%s 运行=%s', eng_src, eng_run)
            return False
        site_lua = yf.readFile(getServerDir() + '/waf/conf/waf_site.lua')
        if not isinstance(site_lua, str) or site_lua.strip() != _expectedSiteLuaText().strip():
            _log.error('[op_waf] 重载后 waf_site.lua 与 site.json 不一致')
            return False
    except Exception as e:
        _log.error('[op_waf] 重载后运行目录校验异常: %s', e)
        return False
    return True


def restartWeb():
    yf.opWeb('stop')
    yf.opWeb('start')


def makeOpDstRunLua(conf_reload=False):
    if not hasattr(yf, 'isYufengPanel') or not yf.isYufengPanel():
        return yf.returnJson(False, __import__('base64').b64decode('5oKo55qE6Z2i5p2/546v5aKD5LiN5Yy56YWN77yM6K+36LCo5oWO5L2/55So77yB').decode('utf-8'))
    root_init_dir = yf.getServerDir() + '/web_conf/nginx/lua/init_by_lua_file'
    root_worker_dir = yf.getServerDir() + '/web_conf/nginx/lua/init_worker_by_lua_file'
    root_access_dir = yf.getServerDir() + '/web_conf/nginx/lua/access_by_lua_file'
    root_log_dir = yf.getServerDir() + '/web_conf/nginx/lua/log_by_lua_file'
    path = getServerDir()
    path_tpl = getPluginDir()

    waf_common_dst = path + "/waf/lua/waf_common.lua"
    if not os.path.exists(waf_common_dst) or conf_reload:
        waf_common_tpl = path_tpl + "/waf/lua/waf_common.lua"
        content = yf.readFile(waf_common_tpl)
        content = contentReplace(content)
        yf.writeFile(waf_common_dst, content)

    waf_init_dst = root_init_dir + "/waf_init_preload.lua"
    if not os.path.exists(waf_init_dst) or conf_reload:
        waf_init_tpl = path_tpl + "/waf/lua/init_preload.lua"
        content = yf.readFile(waf_init_tpl)
        content = contentReplace(content)
        yf.writeFile(waf_init_dst, content)

    init_worker_dst = root_worker_dir + '/opwaf_init_worker.lua'
    if not os.path.exists(init_worker_dst) or conf_reload:
        init_worker_tpl = path_tpl + "/waf/lua/init_worker.lua"
        content = yf.readFile(init_worker_tpl)
        content = contentReplace(content)
        yf.writeFile(init_worker_dst, content)

    access_file_dst = root_access_dir + '/opwaf_init.lua'
    if not os.path.exists(access_file_dst) or conf_reload:
        access_file_tpl = path_tpl + "/waf/lua/init.lua"
        access_file_dst_s = path + "/waf/lua/init.lua"
        content = yf.readFile(access_file_tpl)
        content = contentReplace(content)
        yf.writeFile(access_file_dst, content)
        yf.writeFile(access_file_dst_s, content)

    log_file_dst = root_log_dir + '/opwaf_log.lua'
    if not os.path.exists(log_file_dst) or conf_reload:
        log_file_tpl = path_tpl + "/waf/lua/log.lua"
        log_file_dst_s = path + "/waf/lua/log.lua"
        if os.path.exists(log_file_tpl):
            content = yf.readFile(log_file_tpl)
            content = contentReplace(content)
            yf.writeFile(log_file_dst, content)
            yf.writeFile(log_file_dst_s, content)

    waf_mmdb_dst = path + "/waf/lua/waf_maxminddb.lua"
    if not os.path.exists(waf_mmdb_dst) or conf_reload:
        waf_mmdb_tpl = path_tpl + "/waf/lua/waf_maxminddb.lua"
        content = yf.readFile(waf_mmdb_tpl)
        content = contentReplace(content)
        yf.writeFile(waf_mmdb_dst, content)

    yf.opLuaMakeAll()
    return True


def makeOpDstStopLua():
    root_init_dir = yf.getServerDir() + '/web_conf/nginx/lua/init_by_lua_file'
    root_worker_dir = yf.getServerDir() + '/web_conf/nginx/lua/init_worker_by_lua_file'
    root_access_dir = yf.getServerDir() + '/web_conf/nginx/lua/access_by_lua_file'

    waf_init_dst = root_init_dir + "/waf_init_preload.lua"
    if os.path.exists(waf_init_dst):
        os.remove(waf_init_dst)

    init_worker_dst = root_worker_dir + '/opwaf_init_worker.lua'
    if os.path.exists(init_worker_dst):
        os.remove(init_worker_dst)

    access_file_dst = root_access_dir + '/opwaf_init.lua'
    if os.path.exists(access_file_dst):
        os.remove(access_file_dst)

    root_log_dir = yf.getServerDir() + '/web_conf/nginx/lua/log_by_lua_file'
    log_file_dst = root_log_dir + '/opwaf_log.lua'
    if os.path.exists(log_file_dst):
        os.remove(log_file_dst)

    wafconf = dstWafConfPath()
    if os.path.exists(wafconf):
        os.remove(wafconf)

    yf.opLuaMakeAll()
    return True


def isOpenrestyInstalled():
    """op_waf 是 openresty 的 Lua 规则模块，没有 openresty 就没有宿主"""
    try:
        return bool(yf.isInstalledWeb())
    except Exception:
        return False


def initDreplace():
    if not isOpenrestyInstalled():
        return 'ERROR: 请先安装OpenResty'
    path = getServerDir()
    if not os.path.exists(path + '/waf/lua'):
        sdir = getPluginDir() + '/waf'
        yf.safeExecShell(["cp", "-rf", sdir, path])

    logs_path = path + '/logs'
    if not os.path.exists(logs_path):
        yf.makeDirs(logs_path)

    debug_log = path + '/debug.log'
    if not os.path.exists(debug_log):
        yf.writeFile(debug_log, '')

    config = path + '/waf/config.json'
    content = yf.readFile(config)
    # readFile 失败回 False，json.loads(False) 会 TypeError traceback 回前端
    if type(content) == bool or not content:
        return 'ERROR: 配置文件不存在'
    try:
        content = json.loads(content)
    except Exception:
        return 'ERROR: 配置文件格式错误'
    content['reqfile_path'] = path + "/waf/html"
    yf.writeFile(config, yf.getJson(content))

    makeOpDstRunLua()

    waf_conf = dstWafConfPath()
    if not os.path.exists(waf_conf):
        waf_tpl = getPluginDir() + "/conf/luawaf.conf"
        content = yf.readFile(waf_tpl)
        content = contentReplace(content)
        yf.writeFile(waf_conf, content)

    autoMakeConfig(True, False)

    pSqliteDb()

    if not yf.isAppleSystem():
        yf.safeExecShell(["chown", "-R", "www:www", path])
    return path


def status():
    path = getConf()
    if not os.path.exists(path):
        return 'stop'

    waf_conf = dstWafConfPath()
    if not os.path.exists(waf_conf):
        return 'stop'
    # 配置齐了但规则树缺失时不能报 start（否则前端绿灯而实际未生效）
    if not os.path.exists(getServerDir() + '/waf/config.json'):
        return 'stop'
    return 'start'


def start():
    if not hasattr(yf, 'isYufengPanel') or not yf.isYufengPanel():
        return yf.returnJson(False, __import__('base64').b64decode('5oKo55qE6Z2i5p2/546v5aKD5LiN5Yy56YWN77yM6K+36LCo5oWO5L2/55So77yB').decode('utf-8'))
    # 未安装 openresty 时原实现会凭空建出 /www/server/op_waf 整棵树、
    # 再 opWeb('stop')+opWeb('start')（返回值被丢弃）并回 'ok' —— 典型假成功。
    if not isOpenrestyInstalled():
        return 'ERROR: 请先安装OpenResty'
    res = initDreplace()
    if isinstance(res, str) and res.startswith('ERROR:'):
        return res

    import tool_task
    tool_task.createBgTask()

    restartWeb()
    return 'ok'


def stop():

    makeOpDstStopLua()

    import tool_task
    tool_task.removeBgTask()

    restartWeb()
    return 'ok'


def restart():
    if not isOpenrestyInstalled():
        return 'ERROR: 请先安装OpenResty'
    restartWeb()
    return 'ok'


def reload():
    """重载 WAF 配置：同步运行目录引擎 + 重编规则 + 平滑 reload。

    历史实现是 opWeb('stop') → 重编 → opWeb('start')：站点新增/删除/改域名都会走
    这里，等于每次站点操作都把整台 OpenResty 全站中断 1~3 秒（而面板在此之前已经
    restartWeb 过一次）。现在与 setConfRestartWeb 共用同一条「nginx -t + nginx -s
    reload」路径，失败可见、不再全站闪断。
    """
    if not hasattr(yf, 'isYufengPanel') or not yf.isYufengPanel():
        return yf.returnJson(False, __import__('base64').b64decode('5oKo55qE6Z2i5p2/546v5aKD5LiN5Yy56YWN77yM6K+36LCo5oWO5L2/55So77yB').decode('utf-8'))
    if not isOpenrestyInstalled():
        return 'ERROR: 请先安装OpenResty'
    if setConfRestartWeb() is not True:
        return 'ERROR: 防火墙配置重载失败，请检查 OpenResty 配置及错误日志'
    return 'ok'


def initdStatus():
    current_os = yf.getOs()
    if current_os == 'darwin':
        return "Apple Computer does not support"
    if current_os.startswith('freebsd'):
        return 'ok' if status() == 'start' else 'fail'

    # WAF 基于 OpenResty 运行，当 WAF 处于开启状态且 OpenResty 开机自启时即为自启就绪
    if status() != 'start':
        return 'fail'

    rc, out, _err = yf.execShellRc('systemctl is-enabled openresty')
    if rc == 0 and out.strip().startswith('enabled'):
        return 'ok'
    if os.path.exists('/etc/init.d/openresty'):
        return 'ok'
    return 'fail'


def initdInstall():
    current_os = yf.getOs()
    if current_os == 'darwin':
        return "Apple Computer does not support"
    if not isOpenrestyInstalled():
        return 'ERROR: 请先安装OpenResty'

    # 1. 确保 WAF 规则与运行环境处于开启状态
    st = status()
    if st != 'start':
        start()

    # 2. 确保后台计划任务存在
    try:
        import tool_task
        tool_task.createBgTask()
    except Exception as _e:
        _log.debug('[op_waf] createBgTask 异常已忽略: %s', _e)

    # 3. 启用底层 Web 引擎开机自启
    rc, out, err = yf.execShellRc('systemctl enable openresty')
    if rc != 0 and not os.path.exists('/etc/init.d/openresty'):
        _log.warning('[op_waf] systemctl enable openresty 警告: %s', err)

    return 'ok'


def initdUninstall():
    current_os = yf.getOs()
    if current_os == 'darwin':
        return "Apple Computer does not support"

    # 关闭 WAF 自身的防护运行状态与后台任务
    try:
        stop()
    except Exception as _e:
        _log.debug('[op_waf] initdUninstall stop 异常已忽略: %s', _e)

    return 'ok'

def reload_hook():
    s = status()
    if s == 'start':
        return reload()
    return 'ok'


def getJsonPath(name):
    path = getServerDir() + "/waf/" + name + ".json"
    return path


# ---------------------------------------------------------------------------
# 入参白名单 / 安全转换
# ---------------------------------------------------------------------------
# rule_name、sname 会被拼进 `<server>/waf/rule/<name>.json`。不校验时
# `../../../../etc/xxx` 可让 root 进程读写规则目录外的任意 .json
# （get_rule/output_data 任意读，import_data 覆写数组型 .json → 污染 WAF 规则）。
RULE_NAME_RE = re.compile(r'^[a-zA-Z0-9_\-]+$')
_IPV4_RE = re.compile(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$')


def isRuleName(name):
    """规则名/导入导出名白名单：只允许字母数字下划线连字符"""
    return bool(RULE_NAME_RE.match(str(name if name is not None else '')))


def rulePathOrError(name):
    """返回 (path, err)；name 非法时 path=None 且 err 可直接 return 给前端"""
    if not isRuleName(name):
        return (None, yf.returnJson(False, '非法的规则名称!'))
    return (getRuleJsonPath(name), None)


def toInt(val, default=None, lo=None, hi=None):
    """前端数字参数安全转换：非法/越界一律返回 default，绝不抛 ValueError"""
    try:
        v = int(str(val).strip())
    except Exception:
        return default
    if lo is not None and v < lo:
        return default
    if hi is not None and v > hi:
        return default
    return v


def isIpv4(addr):
    """严格点分十进制 IPv4：`1.2.3` / `1.2.3.4.5` / `a.b.c.d` 全部拒绝"""
    addr = str(addr if addr is not None else '').strip()
    if not _IPV4_RE.match(addr):
        return False
    for x in addr.split('.'):
        if int(x) > 255:
            return False
    return True


def ipv4ToInt(addr):
    p = [int(x) for x in str(addr).split('.')]
    return (p[0] << 24) + (p[1] << 16) + (p[2] << 8) + p[3]


def isIpOrCidr(value):
    """单个 IP 或 CIDR（含 IPv6）；用 stdlib ipaddress 校验，拒绝一切注入串"""
    try:
        import ipaddress
        ipaddress.ip_network(str(value if value is not None else '').strip(), strict=False)
        return True
    except Exception:
        return False


def isIpv6OrCidr(value):
    """单个 IPv6 地址或 IPv6 CIDR（IPv6 黑名单专用：IPv4 不该落进 ipv6_black.json）"""
    try:
        import ipaddress
        net = ipaddress.ip_network(str(value if value is not None else '').strip(),
                                   strict=False)
        return net.version == 6
    except Exception:
        return False


def isIpAddr(value):
    """单个 IPv4/IPv6 地址（不含 CIDR）"""
    value = str(value if value is not None else '').strip()
    if isIpv4(value):
        return True
    try:
        import ipaddress
        ipaddress.ip_address(value)
        return True
    except Exception:
        return False


def getRuleJsonPath(name):
    # 第二道门（调用方应先走 rulePathOrError）：名字非法就回 None，绝不让
    # `../../..` 拼进路径（root 进程任意 .json 读写）。
    if not isRuleName(name):
        return None
    return getServerDir() + "/waf/rule/" + str(name) + ".json"


# ------------------------------------------------------------
# 御风F2B防火墙（fail2ban）情报联动 —— 生产侧
# ------------------------------------------------------------
# 设计原则（弱耦合，保证任一侧缺失都能完美独立运行）：
#   1. 本插件是「情报生产方」：只负责把识别到的攻击 IP 追加写入 spool 文件；
#   2. **不依赖** fail2ban 的任何模块、端口、配置 —— 两侧唯一契约是 spool 文件格式；
#   3. spool 文件的存在性就是联动的唯一开关：
#        开启 → 创建 spool（fail2ban 据此下发 [op-waf] jail）
#        关闭 / 卸载 → 删除 spool（fail2ban 据此撤销 jail，零残留）
#   4. fail2ban 未安装时拒绝开启联动，绝不产生无人消费的垃圾文件。
F2B_NAME = 'fail2ban'
# 与 fail2ban 侧 OP_WAF_SPOOL_REL 严格一致 —— 这是两侧唯一需要对齐的常量
BAN_SPOOL_REL = 'logs/ban_spool.log'
# 单次通知对端的超时（秒）：避免对端异常时拖住面板请求
F2B_SYNC_TIMEOUT = 20


def f2bPluginDir():
    return yf.getPluginDir() + '/' + F2B_NAME


def f2bServerDir():
    return yf.getServerDir() + '/' + F2B_NAME


def f2bInstalled():
    """fail2ban 插件是否已安装：同时校验 server 目录与插件入口，避免半残状态误判"""
    try:
        return (os.path.isdir(f2bServerDir())
                and os.path.isfile(f2bPluginDir() + '/index.py'))
    except Exception:
        return False


def banSpoolPath():
    """情报 spool 的绝对路径（必须与 fail2ban 的 [op-waf] jail logpath 一致）"""
    return getServerDir() + '/' + BAN_SPOOL_REL


def readBanSyncConf():
    """读取 ban_sync 配置段（缺失时返回安全默认值，绝不抛异常）"""
    try:
        content = yf.readFile(getJsonPath('config'))
        cobj = json.loads(content) if content else {}
    except Exception:
        cobj = {}
    bs = cobj.get('ban_sync')
    if not isinstance(bs, dict):
        bs = {}
    return {'open': bool(bs.get('open'))}


def callF2bCli(func, args=None, timeout=F2B_SYNC_TIMEOUT):
    """
    以「面板自己的方式」调用 fail2ban 插件的 CLI，返回 (ok, msg)。

    ⚠️ 不要用「python3 + 入口路径」拼 shell 字符串 —— 三个坑，且都只会静默失败、不报错：
      1. 面板跑插件用的是 `sys.executable`（可能来自 venv，PATH 里未必有 `python3`）；
      2. shell 会把 `{"ip": "1.2.3.4", "silent": "1"}` 里的空格当词分隔符，
         参数被拆成 `{ip:` / `1.2.3.4",` / `"silent":` / `1}`，
         对端 `getArgs()` 解析不出字典；
      3. 缺 `cwd`，插件 import 期若有相对路径依赖会错位。

    正确姿势与 `web/utils/plugin.py` 的 `plugin.run()` 一致：
        yf.safeExecShell([sys.executable, <入口>, <func>, <json>], cwd=yf.getPanelDir())
    `safeExecShell` 用 `shell=False` + 参数列表，天然免疫分词与注入。
    """
    entry = f2bPluginDir() + '/index.py'
    if not os.path.isfile(entry):
        return (False, 'not_installed')
    cmd = [sys.executable or 'python3', entry, func]
    if args is not None:
        cmd.append(json.dumps(args))
    try:
        out, err = yf.safeExecShell(cmd, cwd=yf.getPanelDir(), timeout=timeout)
        out = (out or '').strip()
        if not out:
            return (False, (err or 'empty response').strip()[:200])
        try:
            res = json.loads(out)
            return (bool(res.get('status')), str(res.get('msg', ''))[:200])
        except Exception:
            return (False, out[:200])
    except Exception as e:
        return (False, str(e)[:200])


def callFail2banSync():
    """
    通知 fail2ban 重新同步 [op-waf] jail。

    进程隔离、无模块耦合；对端未安装或执行失败一律静默降级，
    绝不影响本插件自身的防护能力。
    """
    if not f2bInstalled():
        return (False, 'not_installed')
    return callF2bCli('sync_op_waf_jail')


def getBanSync():
    """联动配置与可用性（供 UI 展示，只读）"""
    try:
        conf = readBanSyncConf()
        spool = banSpoolPath()
        return yf.returnJson(True, 'ok!', {
            'open': conf['open'],
            'f2b_installed': f2bInstalled(),
            'spool': spool,
            'spool_exists': os.path.isfile(spool),
        })
    except Exception as e:
        return yf.returnJson(False, str(e))


def setBanSync():
    """
    开启 / 关闭「联动御风F2B防火墙持久封禁」。

    联动语义：本插件在应用层实时发现攻击 → 把攻击 IP 交给 fail2ban，
    由它在内核层以 iptables 全端口**持久**封禁（Nginx 重启也不失效）。
    这正是「op_waf 负责发现，fail2ban 负责持久封禁」的落地实现。
    """
    args = getArgs()
    data = checkArgs(args, ['open'])
    if not data[0]:
        return data[1]

    want_open = str(args.get('open')).strip().lower() in ('1', 'true', 'on', 'yes')

    # 先校验前置条件，避免写入「开了但没人消费」的状态
    if want_open and not f2bInstalled():
        return yf.returnJson(False, '未检测到「御风F2B防火墙」插件，请先安装后再开启联动。')

    conf_path = getJsonPath('config')
    try:
        content = yf.readFile(conf_path)
        cobj = json.loads(content) if content else {}
        if not isinstance(cobj, dict):
            cobj = {}
    except Exception:
        cobj = {}

    if not isinstance(cobj.get('ban_sync'), dict):
        cobj['ban_sync'] = {}
    cobj['ban_sync']['open'] = want_open
    if not yf.writeFile(conf_path, yf.getJson(cobj)):
        return yf.returnJson(False, '联动配置保存失败')

    # 1. 只重编 waf_config.lua（避免全量重编 nginx 配置），让 Lua 侧拿到新开关
    try:
        autoMakeLuaImportSingle('config', True)
    except Exception as _e:
        _log.debug('[op_waf] setBanSync 异常已忽略: %s', _e)

    # 2. 维护 spool 文件 —— 它是联动开关的唯一真实来源
    spool = banSpoolPath()
    if want_open:
        try:
            yf.makeDirs(os.path.dirname(spool))
            if not os.path.exists(spool):
                yf.writeFile(spool, '', must=True)
        except Exception as e:
            # 创建失败则回滚开关，保持两侧状态一致
            cobj['ban_sync']['open'] = False
            yf.writeFile(conf_path, yf.getJson(cobj))
            try:
                autoMakeLuaImportSingle('config', True)
            except Exception as _e:
                _log.debug('[op_waf] setBanSync 异常已忽略: %s', _e)
            # 详情写入面板日志，返回给前端的消息保持为可翻译的单一键
            try:
                yf.writeLog('OP防火墙', '创建情报文件失败: ' + str(e))
            except Exception as _e:
                _log.debug('[op_waf] setBanSync 异常已忽略: %s', _e)
            return yf.returnJson(False, '创建情报文件失败')
    else:
        try:
            if os.path.exists(spool):
                os.remove(spool)
        except Exception as _e:
            _log.debug('[op_waf] setBanSync 异常已忽略: %s', _e)

    # 3. 通知 fail2ban 重新同步 jail（幂等；对端异常不影响本插件开关本身）
    sync_ok, sync_msg = callFail2banSync()

    # 4. 平滑 reload，让 Lua 侧立即生效（reload 不掐断在线连接）
    try:
        yf.opWeb('reload')
    except Exception as _e:
        _log.debug('[op_waf] setBanSync 异常已忽略: %s', _e)

    # 返回消息必须是「可翻译的单一完整键」：拼接式文案在德/法/意下语义会破碎
    if not sync_ok and sync_msg != 'not_installed':
        msg = ('联动已开启（内核层同步失败，请检查御风F2B防火墙服务状态）' if want_open
               else '联动已关闭（内核层同步失败，请检查御风F2B防火墙服务状态）')
    else:
        msg = '联动已开启' if want_open else '联动已关闭'
    return yf.returnJson(True, msg, {'open': want_open, 'sync': sync_ok})


def readRuleJson(fpath):
    """读规则 json，返回 (list, err)；文件缺失/损坏一律回业务错误而不是 traceback"""
    content = yf.readFile(fpath)
    if type(content) == bool or not content:
        return (None, yf.returnJson(False, '规则文件不存在!'))
    try:
        data = json.loads(content)
    except Exception:
        return (None, yf.returnJson(False, '规则文件格式错误!'))
    if not isinstance(data, list):
        return (None, yf.returnJson(False, '规则文件格式错误!'))
    return (data, None)


def getRule():
    args = getArgs()
    data = checkArgs(args, ['rule_name'])
    if not data[0]:
        return data[1]

    fpath, err = rulePathOrError(args['rule_name'])
    if err:
        return err
    content = yf.readFile(fpath)
    if type(content) == bool or not content:
        return yf.returnJson(False, '规则文件不存在!')
    return yf.returnJson(True, 'ok', content)


def addRule():
    args = getArgs()
    data = checkArgs(args, ['ruleName', 'ruleValue', 'ps'])
    if not data[0]:
        return data[1]

    ruleValue = args['ruleValue']
    ruleName = args['ruleName']
    ps = args['ps']

    fpath, err = rulePathOrError(ruleName)
    if err:
        return err
    content, err = readRuleJson(fpath)
    if err:
        return err

    tmp_k = []
    tmp_k.append(1)
    tmp_k.append(ruleValue)
    tmp_k.append(ps)
    tmp_k.append(1)

    content.append(tmp_k)

    cjson = yf.getJson(content)
    if not yf.writeFile(fpath, cjson):
        return yf.returnJson(False, '规则保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!', content)


def removeRule():
    args = getArgs()
    data = checkArgs(args, ['ruleName', 'index'])
    if not data[0]:
        return data[1]

    index = toInt(args['index'])
    ruleName = args['ruleName']
    if index is None:
        return yf.returnJson(False, '参数格式错误!')

    fpath, err = rulePathOrError(ruleName)
    if err:
        return err
    content, err = readRuleJson(fpath)
    if err:
        return err
    if not (0 <= index < len(content)):
        return yf.returnJson(False, '指定的索引不存在!')

    k = content[index]
    content.remove(k)

    cjson = yf.getJson(content)
    if not yf.writeFile(fpath, cjson):
        return yf.returnJson(False, '规则保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!', content)


def setRuleState():
    args = getArgs()
    data = checkArgs(args, ['ruleName', 'index'])
    if not data[0]:
        return data[1]

    index = toInt(args['index'])
    ruleName = args['ruleName']
    if index is None:
        return yf.returnJson(False, '参数格式错误!')

    fpath, err = rulePathOrError(ruleName)
    if err:
        return err
    content, err = readRuleJson(fpath)
    if err:
        return err
    if not (0 <= index < len(content)) or not isinstance(content[index], list) or not content[index]:
        return yf.returnJson(False, '指定的索引不存在!')

    b = content[index][0]
    if b == 1:
        content[index][0] = 0
    else:
        content[index][0] = 1

    cjson = yf.getJson(content)
    if not yf.writeFile(fpath, cjson):
        return yf.returnJson(False, '规则状态保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!', content)


def modifyRule():
    args = getArgs()
    data = checkArgs(args, ['index', 'ruleName', 'ruleBody', 'rulePs'])
    if not data[0]:
        return data[1]

    index = toInt(args['index'])
    ruleName = args['ruleName']
    ruleBody = args['ruleBody']
    rulePs = args['rulePs']
    if index is None:
        return yf.returnJson(False, '参数格式错误!')

    fpath, err = rulePathOrError(ruleName)
    if err:
        return err
    content, err = readRuleJson(fpath)
    if err:
        return err
    if not (0 <= index < len(content)) or not isinstance(content[index], list) or len(content[index]) < 4:
        return yf.returnJson(False, '指定的索引不存在!')

    tmp = content[index]

    tmp_k = []
    tmp_k.append(tmp[0])
    tmp_k.append(ruleBody)
    tmp_k.append(rulePs)
    tmp_k.append(tmp[3])

    content[index] = tmp_k

    cjson = yf.getJson(content)
    if not yf.writeFile(fpath, cjson):
        return yf.returnJson(False, '规则修改保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!', content)


def getSiteRule():
    args = getArgs()
    data = checkArgs(args, ['siteName', 'ruleName'])
    if not data[0]:
        return data[1]

    siteName = args['siteName']
    siteRule = args['ruleName']

    path = getJsonPath('site')
    content = yf.readFile(path)
    try:
        content = json.loads(content) if content and type(content) != bool else {}
    except Exception:
        content = {}
    if not isinstance(content, dict) or siteName not in content:
        return yf.returnJson(False, '站点不存在!')
    if siteRule not in content[siteName]:
        return yf.returnJson(False, '规则不存在!')

    r = content[siteName][siteRule]

    cjson = yf.getJson(r)
    return yf.returnJson(True, 'ok!', cjson)


def addSiteRule():
    args = getArgs()
    data = checkArgs(args, ['siteName', 'ruleName', 'ruleValue'])
    if not data[0]:
        return data[1]

    siteName = args['siteName']
    siteRule = args['ruleName']
    ruleValue = args['ruleValue']

    path = getJsonPath('site')
    content = yf.readFile(path)
    try:
        content = json.loads(content) if content and type(content) != bool else {}
    except Exception:
        content = {}
    if not isinstance(content, dict) or siteName not in content:
        return yf.returnJson(False, '站点不存在!')
    if siteRule not in content[siteName] or not isinstance(content[siteName][siteRule], list):
        return yf.returnJson(False, '规则不存在!')

    content[siteName][siteRule].append(ruleValue)

    cjson = yf.getJson(content)
    if not yf.writeFile(path, cjson):
        return yf.returnJson(False, '站点规则保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def addIpWhite():
    args = getArgs()
    data = checkArgs(args, ['start_ip', 'end_ip'])
    if not data[0]:
        return data[1]

    start_ip = str(args['start_ip']).strip()
    end_ip = str(args['end_ip']).strip()

    # 后端必须自己校验：前端只数了 `.` 的个数（`1.2.3.4.5`/`a.b.c.d` 都能过），
    # 直接 int() 会 ValueError traceback，5 段还会把非法区间写进生产规则。
    if not isIpv4(start_ip) or not isIpv4(end_ip):
        return yf.returnJson(False, '起始IP或结束IP格式不正确!')
    if ipv4ToInt(start_ip) > ipv4ToInt(end_ip):
        return yf.returnJson(False, '起始IP或结束IP格式不正确!')

    fpath, err = rulePathOrError('ip_white')
    if err:
        return err
    content, err = readRuleJson(fpath)
    if err:
        return err

    data = []

    start_ip_list = start_ip.split('.')
    tmp = []
    for x in range(len(start_ip_list)):
        tmp.append(int(start_ip_list[x]))

    end_ip_list = end_ip.split('.')
    tmp2 = []
    for x in range(len(end_ip_list)):
        tmp2.append(int(end_ip_list[x]))

    data.append(tmp)
    data.append(tmp2)

    if data in content:
        return yf.returnJson(False, '该 IP 段已存在白名单中!')

    content.append(data)

    cjson = yf.getJson(content)
    if not yf.writeFile(fpath, cjson):
        return yf.returnJson(False, 'IP 白名单保存失败')
    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def removeIpWhite():
    args = getArgs()
    data = checkArgs(args, ['index'])
    if not data[0]:
        return data[1]

    index = toInt(args['index'])
    if index is None:
        return yf.returnJson(False, '参数格式错误!')

    fpath, err = rulePathOrError('ip_white')
    if err:
        return err
    content, err = readRuleJson(fpath)
    if err:
        return err
    if not (0 <= index < len(content)):
        return yf.returnJson(False, '指定的索引不存在!')

    k = content[index]
    content.remove(k)

    cjson = yf.getJson(content)
    if not yf.writeFile(fpath, cjson):
        return yf.returnJson(False, 'IP 白名单保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def addIpBlack():
    args = getArgs()
    data = checkArgs(args, ['start_ip', 'end_ip'])
    if not data[0]:
        return data[1]

    start_ip = str(args['start_ip']).strip()
    end_ip = str(args['end_ip']).strip()

    if not isIpv4(start_ip) or not isIpv4(end_ip):
        return yf.returnJson(False, '起始IP或结束IP格式不正确!')
    if ipv4ToInt(start_ip) > ipv4ToInt(end_ip):
        return yf.returnJson(False, '起始IP或结束IP格式不正确!')

    fpath, err = rulePathOrError('ip_black')
    if err:
        return err
    content, err = readRuleJson(fpath)
    if err:
        return err

    data = []

    start_ip_list = start_ip.split('.')
    tmp = []
    for x in range(len(start_ip_list)):
        tmp.append(int(start_ip_list[x]))

    end_ip_list = end_ip.split('.')
    tmp2 = []
    for x in range(len(end_ip_list)):
        tmp2.append(int(end_ip_list[x]))

    data.append(tmp)
    data.append(tmp2)

    if data in content:
        return yf.returnJson(False, '该 IP 段已存在黑名单中!')

    content.append(data)

    cjson = yf.getJson(content)
    if not yf.writeFile(fpath, cjson):
        return yf.returnJson(False, 'IP 黑名单保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def removeIpBlack():
    args = getArgs()
    data = checkArgs(args, ['index'])
    if not data[0]:
        return data[1]

    index = toInt(args['index'])
    if index is None:
        return yf.returnJson(False, '参数格式错误!')

    fpath, err = rulePathOrError('ip_black')
    if err:
        return err
    content, err = readRuleJson(fpath)
    if err:
        return err
    if not (0 <= index < len(content)):
        return yf.returnJson(False, '指定的索引不存在!')

    k = content[index]
    content.remove(k)

    cjson = yf.getJson(content)
    if not yf.writeFile(fpath, cjson):
        return yf.returnJson(False, 'IP 黑名单保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def setIpv6Black():
    args = getArgs()
    data = checkArgs(args, ['addr'])
    if not data[0]:
        return data[1]

    addr = str(args['addr']).replace('_', ':').strip()
    if not isIpv6OrCidr(addr):
        return yf.returnJson(False, 'IPv6地址格式不正确!')

    fpath, err = rulePathOrError('ipv6_black')
    if err:
        return err
    content, err = readRuleJson(fpath)
    if err:
        return err
    content.append(addr)

    cjson = yf.getJson(content)
    if not yf.writeFile(fpath, cjson):
        return yf.returnJson(False, 'IPv6 黑名单保存失败')
    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def delIpv6Black():
    args = getArgs()
    data = checkArgs(args, ['addr'])
    if not data[0]:
        return data[1]

    addr = str(args['addr']).replace('_', ':').strip()
    if not isIpv6OrCidr(addr):
        return yf.returnJson(False, 'IPv6地址格式不正确!')

    fpath, err = rulePathOrError('ipv6_black')
    if err:
        return err
    content, err = readRuleJson(fpath)
    if err:
        return err
    if addr not in content:
        return yf.returnJson(False, '不存在!')

    content.remove(addr)
    cjson = yf.getJson(content)
    if not yf.writeFile(fpath, cjson):
        return yf.returnJson(False, 'IPv6 黑名单保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def removeSiteRule():
    args = getArgs()
    data = checkArgs(args, ['siteName', 'ruleName', 'index'])
    if not data[0]:
        return data[1]

    siteName = args['siteName']
    siteRule = args['ruleName']
    index = toInt(args['index'])
    if index is None:
        return yf.returnJson(False, '参数格式错误!')

    path = getJsonPath('site')
    content = yf.readFile(path)
    try:
        content = json.loads(content) if content and type(content) != bool else {}
    except Exception:
        content = {}
    if not isinstance(content, dict) or siteName not in content:
        return yf.returnJson(False, '站点不存在!')
    if siteRule not in content[siteName] or not isinstance(content[siteName][siteRule], list):
        return yf.returnJson(False, '规则不存在!')
    if not (0 <= index < len(content[siteName][siteRule])):
        return yf.returnJson(False, '指定的索引不存在!')

    ruleValue = content[siteName][siteRule][index]
    content[siteName][siteRule].remove(ruleValue)

    cjson = yf.getJson(content)
    if not yf.writeFile(path, cjson):
        return yf.returnJson(False, '站点规则保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def setObjStatus():
    args = getArgs()
    data = checkArgs(args, ['obj', 'statusCode'])
    if not data[0]:
        return data[1]

    conf = getJsonPath('config')
    content = yf.readFile(conf)
    if type(content) == bool or not content:
        return yf.returnJson(False, '文件不存在!')
    try:
        cobj = json.loads(content)
    except Exception:
        return yf.returnJson(False, '文件不存在!')

    o = args['obj']
    status = toInt(args['statusCode'])
    if status is None:
        return yf.returnJson(False, '参数格式错误!')
    if not isinstance(cobj, dict) or not isinstance(cobj.get(o), dict):
        return yf.returnJson(False, '不存在!')
    cobj[o]['status'] = status

    cjson = yf.getJson(cobj)
    if not yf.writeFile(conf, cjson):
        return yf.returnJson(False, '防护对象状态保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def setRetry():
    args = getArgs()
    data = checkArgs(args, ['retry', 'retry_time',
                            'retry_cycle', 'is_open_global'])
    if not data[0]:
        return data[1]

    conf = getJsonPath('config')
    content = yf.readFile(conf)
    cobj = json.loads(content)
    
    ## 修复数据类型错误
    # 只回写白名单字段：原实现把整个 args 字典写进 config['retry']，
    # 客户端多传的任意键会被一并落盘并编译进 waf_config.lua。
    retry = toInt(args['retry'], None, 1, 100000)
    retry_time = toInt(args['retry_time'], None, 1, 86400 * 30)
    retry_cycle = toInt(args['retry_cycle'], None, 1, 86400 * 30)
    if retry is None or retry_time is None or retry_cycle is None:
        return yf.returnJson(False, '参数格式错误!')
    tmp = {}
    tmp['retry'] = retry
    tmp['retry_time'] = retry_time
    tmp['retry_cycle'] = retry_cycle
    tmp['is_open_global'] = args['is_open_global']

    cobj['retry'] = tmp
    cjson = yf.getJson(cobj)
    if not yf.writeFile(conf, cjson):
        return yf.returnJson(False, '重试策略保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!', [])


def setSafeVerify():
    args = getArgs()
    data = checkArgs(args, ['auto', 'time', 'cpu', 'mode'])
    if not data[0]:
        return data[1]

    conf = getJsonPath('config')
    content = yf.readFile(conf)
    if type(content) == bool or not content:
        return yf.returnJson(False, '文件不存在!')
    cobj = json.loads(content)

    cpu = toInt(args['cpu'], None, 1, 100)
    if cpu is None:
        return yf.returnJson(False, '参数格式错误!')
    if not isinstance(cobj.get('safe_verify'), dict):
        return yf.returnJson(False, '不存在!')

    cobj['safe_verify']['time'] = args['time']
    cobj['safe_verify']['cpu'] = cpu
    cobj['safe_verify']['mode'] = args['mode']

    if args['auto'] == '0':
        cobj['safe_verify']['auto'] = False
    else:
        cobj['safe_verify']['auto'] = True

    cjson = yf.getJson(cobj)
    if not yf.writeFile(conf, cjson):
        return yf.returnJson(False, '人机校验配置保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!', [])


def setSiteRetry():
    return yf.returnJson(True, '设置成功-?!', [])


def setCcConf():
    args = getArgs()
    data = checkArgs(args, ['siteName', 'cycle', 'limit',
                            'endtime', 'is_open_global'])
    if not data[0]:
        return data[1]

    conf = getJsonPath('config')
    content = yf.readFile(conf)
    if type(content) == bool or not content:
        return yf.returnJson(False, '文件不存在!')
    cobj = json.loads(content)
    if not isinstance(cobj.get('cc'), dict):
        return yf.returnJson(False, '不存在!')

    cycle = toInt(args['cycle'], None, 1, 86400 * 30)
    limit = toInt(args['limit'], None, 1, 10000000)
    endtime = toInt(args['endtime'], None, 1, 86400 * 30)
    if cycle is None or limit is None or endtime is None:
        return yf.returnJson(False, '参数格式错误!')

    tmp = cobj['cc']

    tmp['cycle'] = cycle
    tmp['limit'] = limit
    tmp['endtime'] = endtime
    tmp['is_open_global'] = args['is_open_global']
    # increase 未列入 checkArgs，缺参时原实现直接 KeyError traceback
    tmp['increase'] = args.get('increase', 0)
    cobj['cc'] = tmp

    cjson = yf.getJson(cobj)
    if not yf.writeFile(conf, cjson):
        return yf.returnJson(False, 'CC 防护配置保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!', [])


def setSiteCcConf():
    return yf.returnJson(False, '暂未开发!', [])


def saveScanRule():
    args = getArgs()
    data = checkArgs(args, ['header', 'cookie', 'args'])
    if not data[0]:
        return data[1]

    path = getRuleJsonPath('scan_black')
    cjson = yf.getJson(args)
    if not yf.writeFile(path, cjson):
        return yf.returnJson(False, '扫描防护规则保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!', [])


def getSiteConfig():
    path = getJsonPath('site')
    content = yf.readFile(path)

    content = json.loads(content)

    total = getJsonPath('total')
    total_content = yf.readFile(total)
    total_content = json.loads(total_content)

    # print total_content

    for x in content:
        tmp = []
        tmp_v = {}
        if 'sites' in total_content and x in total_content['sites']:
            tmp_v = total_content['sites'][x]

        # 正确映射前端 v.total 索引顺序，并解决 kx in tmp_v 的整型对比 Bug
        # 前端按数组下标取数：0=post 1=get 2=cc 3=user_agent 4=cookie 5=cdn 6=curl 7=scan
        # 新增项只能追加到末尾，不能插入中间（会错位）。
        key_list = ['post', 'get', 'cc', 'user-agent', 'cookie', 'cdn', 'curl_protection', 'scan']
        for kx in range(len(key_list)):
            ktmp = {}
            k_name = key_list[kx]
            if k_name == 'user-agent':
                k_name = 'user_agent'
            
            # 由于 curl 的拦截统计在 lua 中归于 user_agent，此列也可以选用此拦截数或独立输出
            if k_name == 'curl_protection':
                k_name = 'user_agent'

            if k_name in tmp_v:
                ktmp['value'] = tmp_v[k_name]
            else:
                ktmp['value'] = 0
            ktmp['key'] = key_list[kx]
            tmp.append(ktmp)

        # print tmp
        content[x]['total'] = tmp

    content = yf.getJson(content)
    return yf.returnJson(True, 'ok!', content)


def getSiteConfigByName():
    args = getArgs()
    data = checkArgs(args, ['siteName'])
    if not data[0]:
        return data[1]
    path = getJsonPath('site')
    content = yf.readFile(path)
    content = json.loads(content)

    siteName = args['siteName']
    retData = {}
    if siteName in content:
        # 平滑迁移与兼容已存在的 allow_curl 字段
        if 'curl_protection' not in content[siteName]:
            if 'allow_curl' in content[siteName]:
                content[siteName]['curl_protection'] = not content[siteName]['allow_curl']
                del content[siteName]['allow_curl']
            else:
                content[siteName]['curl_protection'] = True
            cjson = yf.getJson(content)
            yf.writeFile(path, cjson)
        if 'allow_curl' in content[siteName]:
            del content[siteName]['allow_curl']
            cjson = yf.getJson(content)
            if not yf.writeFile(path, cjson):
                return yf.returnJson(False, '站点配置迁移保存失败')
        retData = content[siteName]

    return yf.returnJson(True, 'ok!', retData)


def addSiteCdnHeader():
    args = getArgs()
    data = checkArgs(args, ['siteName', 'cdn_header'])
    if not data[0]:
        return data[1]
    path = getJsonPath('site')
    content = yf.readFile(path)
    content = json.loads(content)

    siteName = args['siteName']
    retData = {}
    if siteName in content:
        content[siteName]['cdn_header'].append(args['cdn_header'])

    cjson = yf.getJson(content)
    if not yf.writeFile(path, cjson):
        return yf.returnJson(False, 'CDN 头配置保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '添加成功!')


def removeSiteCdnHeader():
    args = getArgs()
    data = checkArgs(args, ['siteName', 'cdn_header'])
    if not data[0]:
        return data[1]
    path = getJsonPath('site')
    content = yf.readFile(path)
    content = json.loads(content)

    siteName = args['siteName']
    retData = {}
    if siteName in content:
        content[siteName]['cdn_header'].remove(args['cdn_header'])

    cjson = yf.getJson(content)
    if not yf.writeFile(path, cjson):
        return yf.returnJson(False, 'CDN 头配置保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '删除成功!')


def outputData():
    args = getArgs()
    data = checkArgs(args, ['sname'])
    if not data[0]:
        return data[1]

    path, err = rulePathOrError(args['sname'])
    if err:
        return err
    content = yf.readFile(path)
    if type(content) == bool or not content:
        return yf.returnJson(False, '规则文件不存在!')
    return yf.returnJson(True, 'ok', content)


def importData():
    args = getArgs()
    data = checkArgs(args, ['sname', 'pdata'])
    if not data[0]:
        return data[1]

    path, err = rulePathOrError(args['sname'])
    if err:
        return err

    source_data, err = readRuleJson(path)
    if err:
        return err

    save_data = []
    if not source_data:
        # 空规则文件（合法初始态）→ 原实现 source_data[0] IndexError traceback
        source_data = [None]
    save_data.append(source_data[0])
    pdata = str(args['pdata']).strip()
    if not pdata:
        return yf.returnJson(False, '参数格式错误!')
    try:
        pdata = json.loads(pdata)
        if not yf.writeFile(path, json.dumps(pdata)):
            return yf.returnJson(False, '规则文件写入失败')
    except Exception:
        pdata = pdata.split("\\n")
        for x in pdata:
            pval = x.strip()
            if pval != "":
                try:
                    vv = json.loads(pval)
                except Exception:
                    return yf.returnJson(False, '规则文件格式错误!')
                save_data.append(vv[0])
        if not yf.writeFile(path, json.dumps(save_data)):
            return yf.returnJson(False, '规则导入保存失败')
    # restartWeb()
    return yf.returnJson(True, '设置成功!')


def getLogsList():
    args = getArgs()
    data = checkArgs(args, ['site', 'page', 'page_size', 'tojs'])
    if not data[0]:
        return data[1]

    page = toInt(args['page'], None, 1)
    # 上界必须 ≥ 导出用的 100000（js/op_waf.js 的导出 excel 走 page_size=100000），
    # 否则会把「导出全部」判成参数错误；下界 1 同时堵住负 LIMIT（SQLite 负值=不限制）。
    page_size = toInt(args['page_size'], None, 1, 100000)
    domain = args['site']
    tojs = args['tojs']
    if page is None or page_size is None:
        return yf.returnJson(False, '参数格式错误!')

    # site 会被 setDefaultSite() 原样写进 default.pl，并被 test_run() 拼成请求 URL；
    # 不白名单就是一个「任意内容写文件 + 后续 SSRF」入口。
    site_list = getSiteListData()['list']
    if domain not in site_list:
        return yf.returnJson(False, '输入的站点错误!')

    setDefaultSite(domain)

    conn = pSqliteDb('logs')

    field = 'time,ip,domain,server_name,method,uri,user_agent,rule_name,reason'
    limit = str(page_size) + ' offset ' + str(page_size * (page - 1))

    condition = ''
    conn = conn.field(field)
    conn = conn.where("1=1", ())
    if domain != 'ALL':
        conn = conn.where("domain=?", (domain,))

    clist = conn.limit(limit).order('time desc').inquiry()
    count_key = "count(*) as num"
    count = conn.field(count_key).limit('').order('').inquiry()
    # print(count)
    if not count or not isinstance(count[0], dict) or count_key not in count[0]:
        return yf.returnJson(False, '查询日志失败!')
    count = count[0][count_key]

    data = {}
    _page = {}
    _page['count'] = count
    _page['p'] = page
    _page['row'] = page_size
    _page['tojs'] = tojs
    data['page'] = yf.getPage(_page)
    data['data'] = clist

    return yf.returnJson(True, 'ok!', data)


def getSafeLogs():
    args = getArgs()
    data = checkArgs(args, ['siteName', 'toDate', 'p'])
    if not data[0]:
        return data[1]

    site_name = str(args['siteName']).strip()
    to_date = str(args['toDate']).strip()
    # 严格校验参数，防止路径穿越攻击
    if not re.match(r'^[a-zA-Z0-9_\.\-]+$', site_name) or '..' in site_name or '/' in site_name or '\\' in site_name:
        return yf.returnJson(False, "站点名称包含非法字符!")
    if not re.match(r'^[0-9_\-]+$', to_date):
        return yf.returnJson(False, "日期参数格式错误!")

    path = getServerDir() + '/logs'
    log_file = os.path.abspath(path + '/' + site_name + '_' + to_date + '.log')
    if not log_file.startswith(os.path.abspath(path)):
        return yf.returnJson(False, "非法访问路径!")

    if not os.path.exists(log_file):
        return yf.returnJson(False, "文件不存在!")

    retData = []
    try:
        with open(log_file, 'r', encoding='utf-8', errors='ignore') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    retData.append(json.loads(line))
                except Exception as _e:
                    _log.debug('[op_waf] getSafeLogs 异常已忽略: %s', _e)
                if len(retData) >= 5000:
                    break
    except Exception as e:
        return yf.returnJson(False, "读取日志失败: " + str(e))

    return yf.returnJson(True, '获取成功!', retData)


def setObjOpen():
    args = getArgs()
    data = checkArgs(args, ['obj'])
    if not data[0]:
        return data[1]

    conf = getJsonPath('config')
    content = yf.readFile(conf)
    if type(content) == bool or not content:
        return yf.returnJson(False, '文件不存在!')
    try:
        cobj = json.loads(content)
    except Exception:
        return yf.returnJson(False, '文件不存在!')

    o = args['obj']
    if not isinstance(cobj, dict) or not isinstance(cobj.get(o), dict) or 'open' not in cobj[o]:
        return yf.returnJson(False, '不存在!')
    if cobj[o]["open"]:
        cobj[o]["open"] = False
    else:
        cobj[o]["open"] = True

    cjson = yf.getJson(cobj)
    if not yf.writeFile(conf, cjson):
        return yf.returnJson(False, '防护对象开关保存失败')
    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def setSiteObjOpen():
    args = getArgs()
    data = checkArgs(args, ['siteName', 'obj', 'open'])
    if not data[0]:
        return data[1]

    siteName = args['siteName']
    obj = args['obj']
    open_raw = str(args.get('open', '')).strip().lower()
    if open_raw not in ('1', '0', 'true', 'false'):
        return yf.returnJson(False, '参数格式错误!')
    want_open = open_raw in ('1', 'true')

    path = getJsonPath('site')
    content = yf.readFile(path)
    try:
        content = json.loads(content) if content and type(content) != bool else {}
    except Exception:
        content = {}
    if not isinstance(content, dict) or siteName not in content:
        return yf.returnJson(False, '站点不存在!')

    # 幂等写入用户选择的目标状态，禁止“读取旧值后取反”。
    # 重复请求、双击或页面状态落后时，取反式接口会把关闭重新变成开启。
    if not isinstance(content[siteName], dict):
        return yf.returnJson(False, '站点防护开关保存失败')
    if obj not in content[siteName]:
        return yf.returnJson(False, '不存在!')
    if isinstance(content[siteName][obj], bool):
        content[siteName][obj] = want_open
    elif isinstance(content[siteName][obj], dict) and 'open' in content[siteName][obj]:
        content[siteName][obj]['open'] = want_open
    else:
        return yf.returnJson(False, '不存在!')

    cjson = yf.getJson(content)
    if not yf.writeFile(path, cjson):
        return yf.returnJson(False, '站点防护开关保存失败')
    if setConfRestartWeb() is not True:
        return yf.returnJson(False, '配置已保存，但防火墙运行配置重载失败，请检查 OpenResty 错误日志!')
    return yf.returnJson(True, '设置成功!', {'siteName': siteName, 'obj': obj, 'open': want_open})


# 站点级「逐条规则」开关支持的规则组：与 <server>/waf/rule/<group>.json 一一对应。
# 只开放用户真正需要豁免的规则集（如 API 站点豁免个别 SQL 注入规则），
# 白名单之外的组一律拒绝，避免把任意文件名拼进规则路径。
SITE_RULE_GROUPS = ('post', 'args', 'url', 'cookie', 'user_agent')


def setSiteRuleState():
    """站点级逐条规则开关：把用户选择落到 site.json 的 rule_state[group][index]。

    引擎侧（waf_common.lua build_rule_off）在建 worker 时一次性编译成索引，
    请求热路径只多一次 table 查询；站点没有任何单独关闭的规则时与旧版本开销一致。
    """
    args = getArgs()
    data = checkArgs(args, ['siteName', 'ruleName', 'index', 'open'])
    if not data[0]:
        return data[1]

    siteName = args['siteName']
    ruleName = args['ruleName']
    if ruleName not in SITE_RULE_GROUPS:
        return yf.returnJson(False, '不支持的规则组!')

    open_raw = str(args.get('open', '')).strip().lower()
    if open_raw not in ('1', '0', 'true', 'false'):
        return yf.returnJson(False, '参数格式错误!')
    want_open = open_raw in ('1', 'true')

    fpath, err = rulePathOrError(ruleName)
    if err:
        return err
    rule_txt = yf.readFile(fpath)
    if type(rule_txt) == bool or not rule_txt:
        return yf.returnJson(False, '规则文件不存在!')
    try:
        rules = json.loads(rule_txt)
    except Exception:
        return yf.returnJson(False, '规则文件格式错误!')
    idx = toInt(args.get('index'), None)
    if not isinstance(rules, list) or idx is None or idx < 0 or idx >= len(rules):
        return yf.returnJson(False, '指定的索引不存在!')

    path = getJsonPath('site')
    content = yf.readFile(path)
    try:
        content = json.loads(content) if content and type(content) != bool else {}
    except Exception:
        content = {}
    if not isinstance(content, dict) or siteName not in content:
        return yf.returnJson(False, '站点不存在!')
    if not isinstance(content[siteName], dict):
        return yf.returnJson(False, '站点规则开关保存失败')

    rule_state = content[siteName].get('rule_state')
    if not isinstance(rule_state, dict):
        rule_state = {}
    group = rule_state.get(ruleName)
    if not isinstance(group, dict):
        group = {}
    key = str(idx)
    if want_open:
        group.pop(key, None)
    else:
        group[key] = 0
    if group:
        rule_state[ruleName] = group
    else:
        rule_state.pop(ruleName, None)
    if rule_state:
        content[siteName]['rule_state'] = rule_state
    else:
        content[siteName].pop('rule_state', None)

    cjson = yf.getJson(content)
    if not yf.writeFile(path, cjson):
        return yf.returnJson(False, '站点规则开关保存失败')
    if setConfRestartWeb() is not True:
        return yf.returnJson(False, '配置已保存，但防火墙运行配置重载失败，请检查 OpenResty 错误日志!')
    return yf.returnJson(True, '设置成功!', {'siteName': siteName, 'ruleName': ruleName,
                                          'index': idx, 'open': want_open})


def _sitesDrift():
    """DB 活跃站点 vs domains.json 是否漂移（hook 丢失 / 停用后未同步的兜底体检）。

    只读，不修配置；修复走 self_repair（会重编 domains.json/site.json 并 reload）。
    """
    res = {'ok': True, 'missing': [], 'extra': [], 'error': ''}
    try:
        rows = yf.M('sites').field('name').where('status=?', ('1',)).select()
        db_names = set(str(r.get('name')) for r in rows
                       if isinstance(r, dict) and r.get('name'))
    except Exception as e:
        res['error'] = '读取站点列表失败: %s' % e
        return res

    try:
        raw = yf.readFile(getJsonPath('domains'))
        dom = json.loads(raw) if raw and type(raw) != bool else []
        conf_names = set(str(x.get('name')) for x in dom
                         if isinstance(x, dict) and x.get('name'))
    except Exception as e:
        res['error'] = 'domains.json 解析失败: %s' % e
        return res

    res['missing'] = sorted(db_names - conf_names)
    res['extra'] = sorted(conf_names - db_names)
    res['ok'] = not res['missing'] and not res['extra']
    return res


def _readEngineVersion(text):
    """从 Lua 引擎首行版本标记里取版本号"""
    if not isinstance(text, str):
        return ''
    m = re.search(r'waf-engine-version:\s*([0-9A-Za-z._-]+)', text)
    return m.group(1) if m else ''


def _expectedSiteLuaText():
    """按 autoMakeLuaImportSingle 的同一管道，用 site.json 生成期望的 waf_site.lua 文本"""
    content = yf.readFile(getJsonPath('site'))
    try:
        data = json.loads(content) if content and type(content) != bool else {}
    except Exception:
        data = {}
    body = luamaker.makeLuaTable(data)
    if not isinstance(body, str) or not body:
        body = '{}'
    return 'return ' + body


def _selfCheckData():
    """配置自检：引擎版本 / site.json 与 waf_site.lua 一致性 / nginx -t 结果。

    只读诊断，不写任何文件（修复动作另走 self_repair）。
    """
    src_engine = yf.readFile(getPluginDir() + '/waf/lua/init.lua')
    src_ver = _readEngineVersion(src_engine) or WAF_ENGINE_VER

    runtime_path = yf.getServerDir() + '/web_conf/nginx/lua/access_by_lua_file/opwaf_init.lua'
    runtime_lua = yf.readFile(runtime_path)
    runtime_found = isinstance(runtime_lua, str) and bool(runtime_lua)
    runtime_ver = _readEngineVersion(runtime_lua)

    site_json_path = getJsonPath('site')
    site_lua_path = getServerDir() + '/waf/conf/waf_site.lua'
    site_lua = yf.readFile(site_lua_path)
    site_lua_found = isinstance(site_lua, str) and bool(site_lua)
    expected = _expectedSiteLuaText()
    site_synced = site_lua_found and site_lua.strip() == expected.strip()

    config_ok, config_msg = None, ''
    try:
        res = yf.checkWebConfig()
        config_ok = res is True
        if not config_ok:
            config_msg = str(res or '')[:300]
    except Exception as e:
        config_ok = False
        config_msg = str(e)[:300]

    return {
        'engine': {
            'source': src_ver,
            'runtime': runtime_ver,
            'runtime_found': runtime_found,
            'ok': bool(runtime_found and runtime_ver and runtime_ver == src_ver),
            'path': runtime_path,
        },
        'site_config': {
            'ok': bool(site_synced),
            'site_json_path': site_json_path,
            'site_lua_path': site_lua_path,
            'site_lua_found': site_lua_found,
        },
        'nginx': {'ok': bool(config_ok), 'msg': config_msg},
        'sites': _sitesDrift(),
    }


def wafSiteSyncStatus():
    """站点列表打开时的轻量体检：只比对 DB 与 domains.json，不跑 nginx -t"""
    return yf.returnJson(True, 'ok', _sitesDrift())


def wafSelfCheck():
    if not isOpenrestyInstalled():
        return yf.returnJson(False, 'OpenResty 未安装，无法自检!')
    try:
        return yf.returnJson(True, 'ok', _selfCheckData())
    except Exception as e:
        _log.error('[op_waf] self_check 失败: %s', e)
        return yf.returnJson(False, '配置自检失败!')


def wafSelfRepair():
    """一键修复：把插件源码同步到运行目录、重编配置并真正 reload。"""
    if not isOpenrestyInstalled():
        return yf.returnJson(False, 'OpenResty 未安装，无法自检!')
    if setConfRestartWeb() is not True:
        return yf.returnJson(False, '配置已保存，但防火墙运行配置重载失败，请检查 OpenResty 错误日志!')
    try:
        data = _selfCheckData()
    except Exception as e:
        _log.error('[op_waf] self_repair 复核失败: %s', e)
        data = {}
    return yf.returnJson(True, '设置成功!', data)


def getWafSrceen():
    data = reconcileWafTotal(auto_save=True)
    return yf.getJson(data)


def getTotalStatistics():
    data = {}
    isInstall = os.path.exists(getServerDir() + '/waf/total.json')
    if isInstall:
        try:
            total_data = reconcileWafTotal(auto_save=True)
            total = total_data.get('total', 0)
            today_total = total_data.get('today_total', 0)
            
            data['status'] = True
            data['count'] = f"{today_total}/{total}"
            
            info_path = getPluginDir() + '/info.json'
            info_data = json.loads(yf.readFile(info_path))
            data['ver'] = info_data['versions'][0]
            return yf.returnJson(True, 'ok', data)
        except Exception as e:
            _log.debug('[op_waf] getTotalStatistics 异常已忽略: %s', e)
            
    data['status'] = False
    data['count'] = '0/0'
    return yf.returnJson(False, 'fail', data)


def getWafConf():
    conf = getJsonPath('config')
    raw = yf.readFile(conf)
    try:
        cobj = json.loads(raw) if raw else {}
    except Exception:
        cobj = {}
    if not isinstance(cobj, dict):
        cobj = {}
    # 注入运行时只读信息（不落盘）：供 UI 判断联动开关是否可开启
    try:
        cobj['f2b_installed'] = f2bInstalled()
    except Exception:
        cobj['f2b_installed'] = False
    return yf.getJson(cobj)


def areaLimitSwitch():
    args = getArgs()
    data = checkArgs(args, ['area_limit'])
    if not data[0]:
        return data[1]

    path_config = getJsonPath('config')

    config_contents = yf.readFile(path_config)
    config_contents = json.loads(config_contents)

    msg = '关闭成功!'
    if args['area_limit'] == 'on':
        msg = '开启成功!'
        config_contents['area_limit'] = True
    else:
        config_contents['area_limit'] = False

    if not yf.writeFile(path_config, json.dumps(config_contents)):
        return yf.returnJson(False, '地区限制开关保存失败')

    autoMakeConfig(True, True)
    restart()
    return yf.returnJson(True, msg)


def getAreaLimit():
    conf = getJsonPath('area_limit')
    if not os.path.exists(conf):
        if not yf.writeFile(conf, '[]'):
            return yf.returnJson(False, '地区限制规则初始化失败')

    d = yf.readFile(conf)
    data = json.loads(d)
    return yf.returnJson(True, 'ok!', data)


def delAreaLimit():
    args = getArgs()
    data = checkArgs(args, ['site', 'types', 'region'])
    if not data[0]:
        return data[1]

    type_list = ["refuse", "accept"]
    if not args['types'] in type_list:
        return yf.returnJson(False, '输入的类型错误!')

    region_l = args['region'].split(",")
    site_l = args['site'].split(",")

    paramMode = {}
    for i in region_l:
        if not i:
            continue
        i = i.strip()
        if not i in paramMode:
            paramMode[i] = "1"

    sitesMode = {}
    for i in site_l:
        i = i.strip()
        if not i:
            continue

        if not i in sitesMode:
            sitesMode[i] = "1"

    if len(paramMode) == 0:
        return yf.returnJson(False, '输入的请求类型错误!')
    if len(sitesMode) == 0:
        return yf.returnJson(False, '输入的站点错误!')

    conf = getJsonPath('area_limit')
    t_data = json.loads(yf.readFile(conf))

    data = {"site": sitesMode, "types": args['types'], "region": paramMode}
    if not data in t_data:
        return yf.returnJson(False, '不存在!')

    t_data.remove(data)
    if not yf.writeFile(conf, json.dumps(t_data)):
        return yf.returnJson(False, '地区限制规则保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '删除成功!')


def addAreaLimit():
    args = getArgs()
    data = checkArgs(args, ['site', 'types', 'region'])
    if not data[0]:
        return data[1]

    type_list = ["refuse", "accept"]
    if not args['types'] in type_list:
        return yf.returnJson(False, '输入的类型错误!')

    region_l = args['region'].split(",")
    site_l = args['site'].split(",")

    paramMode = {}
    for i in region_l:
        if not i:
            continue
        i = i.strip()
        if not i in paramMode:
            paramMode[i] = "1"

    if '海外' in paramMode and '中国' in paramMode:
        return yf.returnJson(False, '不允许设置【中国大陆】和【中国大陆以外地区】一同开启地区限制!')

    sitesMode = {}
    for i in site_l:
        i = i.strip()
        if not i:
            continue

        if not i in sitesMode:
            sitesMode[i] = "1"

    if len(paramMode) == 0:
        return yf.returnJson(False, '输入的请求类型错误!')
    if len(sitesMode) == 0:
        return yf.returnJson(False, '输入的站点错误!')

    conf = getJsonPath('area_limit')
    t_data = json.loads(yf.readFile(conf))

    data = {"site": sitesMode, "types": args['types'], "region": paramMode}
    if data in t_data:
        return yf.returnJson(False, '已存在!')

    t_data.insert(0, data)
    if not yf.writeFile(conf, json.dumps(t_data)):
        return yf.returnJson(False, '地区限制规则保存失败')

    setConfRestartWeb()
    return yf.returnJson(True, '添加成功!')


def cleanDropIp():
    url = "http://127.0.0.1/clean_waf_drop_ip"
    # P2-6：127.0.0.1 的 WAF 内部接口（低敏）→ purpose=low
    data = yf.httpGet(url, purpose=yf.PURPOSE_LOW)
    return yf.returnJson(True, 'ok!', data)


def getDropIpList():
    url = "http://127.0.0.1/get_waf_drop_ip"
    try:
        # P2-6：127.0.0.1 的 WAF 内部接口（低敏）→ purpose=low
        data = yf.httpGet(url, purpose=yf.PURPOSE_LOW)
        res = json.loads(data)
        if res['status'] == 0:
            return yf.returnJson(True, 'ok!', res['msg'])
        return yf.returnJson(False, 'Failed to fetch', [])
    except Exception as e:
        return yf.returnJson(False, str(e), [])

def get_location_from_pconline(ip):
    # 第三方外联开关：关闭时直接返回降级结果，不发任何外发请求
    if yf.extNetDisabled():
        return {
            "status": "fail",
            "query": ip
        }
    try:
        import urllib.request
        import json
        url = 'https://whois.pconline.com.cn/ipJson.jsp?ip=' + ip + '&json=true'
        req = urllib.request.Request(url)
        req.add_header('User-Agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)')
        with urllib.request.urlopen(req, timeout=3) as response:
            content = response.read()
            try:
                text = content.decode('gbk')
            except Exception:
                text = content.decode('utf-8', errors='ignore')
            data = json.loads(text)
            if data and 'addr' in data:
                country = "中国"
                pro = data.get('pro', '')
                city = data.get('city', '')
                proCode = data.get('proCode', '')
                regionName = pro
                
                if proCode == '999999' or (not pro and not city):
                    country = "海外/未知"
                    regionName = ""
                    city = ""
                else:
                    # 特殊海外或港澳台地区判定
                    overseas = ["澳大利亚", "美国", "日本", "韩国", "新加坡", "德国", "法国", "英国", "加拿大", "香港", "澳门", "台湾", "荷兰", "俄罗斯"]
                    for area in overseas:
                        if area in pro:
                            country = area
                            regionName = ""
                            city = ""
                            break
                
                org = ""
                addr = data.get('addr', '')
                if addr:
                    parts = addr.split()
                    if len(parts) > 1:
                        org = parts[-1]
                
                return {
                    "status": "success",
                    "country": country,
                    "regionName": regionName,
                    "city": city,
                    "org": org,
                    "query": ip
                }
    except Exception as _e:
        _log.debug('[op_waf] get_location_from_pconline 异常已忽略: %s', _e)
    return {
        "status": "fail",
        "query": ip
    }

# ------------------------------------------------------------
# IP 归属地查询：语言策略
# ------------------------------------------------------------
# 与 fail2ban 插件的 IP_API_LANG_MAP 保持一致，避免同一 IP
# 在 F2B 里显示 "Berlin, Germany"、在 OP 防火墙里却显示中文地名。
# ip-api 不支持 zh-TW，回落到 zh-CN。
IP_API_LANG_MAP = {
    'zh-CN': 'zh-CN',
    'zh-TW': 'zh-CN',
    'en': 'en',
    'de': 'de',
    'fr': 'fr',
    'it': 'it',
}


def normalize_ip_api_lang(lang):
    """把面板语言归一化为 ip-api 支持的语言；未显式传入时跟随面板当前语言"""
    lang = (lang or '').strip()
    if lang in IP_API_LANG_MAP:
        return IP_API_LANG_MAP[lang]
    try:
        current = (yf.getLanguage() or '').strip() if hasattr(yf, 'getLanguage') else ''
    except Exception:
        current = ''
    return IP_API_LANG_MAP.get(current, 'zh-CN')


def getIpLocationBatch():
    args = getArgs()
    data = checkArgs(args, ['ips'])
    if not data[0]:
        return data[1]
    
    ips_json = args['ips']
    api_lang = normalize_ip_api_lang(args.get('lang', ''))
    try:
        import urllib.request
        ips = json.loads(ips_json)
        if not isinstance(ips, list):
            return yf.returnJson(False, 'ips must be a JSON array', [])

        # 第三方外联开关：关闭时直接返回降级结果，不发任何外发请求
        if yf.extNetDisabled():
            return yf.returnJson(True, 'ok!', [{"query": ip, "status": "fail"} for ip in ips])

        import urllib.request
        import time
        
        max_retries = 2
        for attempt in range(max_retries):
            try:
                req = urllib.request.Request('http://ip-api.com/batch?lang=' + api_lang)
                req.add_header('Content-Type', 'application/json')
                response = urllib.request.urlopen(req, data=ips_json.encode('utf-8'), timeout=10)
                result = response.read().decode('utf-8')
                return yf.returnJson(True, 'ok!', json.loads(result))
            except Exception as e:
                if attempt == max_retries - 1:
                    result_list = [{"query": ip, "status": "fail"} for ip in ips]
                    return yf.returnJson(True, 'ok!', result_list)
                time.sleep(0.5)
    except Exception as e:
        return yf.returnJson(False, str(e), [])

def getIpLocation():
    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]
    
    ip = str(args['ip']).strip()
    # ip 会被拼进外部查询 URL 路径：不校验时 `1.2.3.4?x=y` 可改写请求参数
    if not isIpAddr(ip):
        return yf.returnJson(False, 'IP地址格式不正确!')
    api_lang = normalize_ip_api_lang(args.get('lang', ''))
    # 第三方外联开关：关闭时直接返回降级结果，不发任何外发请求
    if yf.extNetDisabled():
        return yf.returnJson(False, '获取归属地失败', [])
    try:
        import urllib.request
        import time
        
        max_retries = 2
        for attempt in range(max_retries):
            try:
                url = 'http://ip-api.com/json/' + ip + '?lang=' + api_lang
                response = urllib.request.urlopen(url, timeout=10)
                result = response.read().decode('utf-8')
                res_data = json.loads(result)
                if res_data.get('status') == 'success':
                    return yf.returnJson(True, 'ok!', res_data)
                raise Exception("ip-api failed")
            except Exception as e:
                if attempt == max_retries - 1:
                    return yf.returnJson(False, '获取归属地失败', [])
                time.sleep(0.5)
    except Exception as e:
        return yf.returnJson(False, str(e), [])
def removeDropIp():
    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]
    ip = str(args['ip']).strip()
    # silent 用于打断与 fail2ban 侧的双向递归调用链（对方解封时回调本接口）
    silent = str(args.get('silent', '')).strip().lower() in ('1', 'true', 'on', 'yes')

    # ip 会被拼进内部 HTTP 查询串：不校验/不编码时 `1.2.3.4&x=1` 会变成两个参数，
    # `1.2.3.4/../xxx` 会改写请求路径（参数注入 / 路径注入）。
    if not isIpAddr(ip):
        return yf.returnJson(False, 'IP地址格式不正确!')

    url = "http://127.0.0.1/remove_waf_drop_ip?ip=" + urllib.parse.quote(ip, safe='')
    try:
        # P2-6：127.0.0.1 的 WAF 内部接口（低敏）→ purpose=low
        res_data = yf.httpGet(url, purpose=yf.PURPOSE_LOW)
        res = json.loads(res_data)
        if res['status'] != 0:
            return yf.returnJson(False, res.get('msg', '释放失败'))
    except Exception as e:
        return yf.returnJson(False, str(e))

    # ---- 单点解封：应用层解封时同步解除 fail2ban 的内核层封禁 ----
    # 否则会出现「在 op_waf 点了释放，IP 却仍被 iptables 全端口封禁」的困惑。
    f2b_synced = False
    if not silent and readBanSyncConf()['open'] and f2bInstalled():
        ok, _detail = callF2bCli('unban_op_waf_ip', {'ip': ip, 'silent': '1'})
        f2b_synced = bool(ok)

    return yf.returnJson(True, '释放成功!', {'f2b_synced': f2b_synced})


def getDropIpLogs():
    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]
    ip = args['ip']
    
    conn = pSqliteDb('logs')
    field = 'time,ip,domain,server_name,method,uri,user_agent,rule_name,reason'
    limit = '50'
    
    conn = conn.field(field)
    conn = conn.where("ip=?", (ip,))
    conn = conn.order('time desc')
    
    logs = conn.limit(limit).select()
    
    # Format to JS readable time
    for log in logs:
        try:
            log['time'] = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(log['time']))
        except Exception as _e:
            _log.debug('[op_waf] getDropIpLogs 异常已忽略: %s', _e)
            
    return yf.returnJson(True, 'ok!', logs)


def addTrustedProxy():
    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]

    ip = str(args['ip']).strip()
    # trusted_proxy 会进 config.json → 编译进 waf_config.lua；
    # 不校验时 `1.2.3.4\n<任意行>` 会直接制造 Lua 语法错误（reload 静默失败、重启起不来）。
    if not isIpOrCidr(ip):
        return yf.returnJson(False, 'IP或CIDR格式不正确!')

    conf = getJsonPath('config')
    content = yf.readFile(conf)
    if type(content) == bool or not content:
        return yf.returnJson(False, '文件不存在!')
    try:
        cobj = json.loads(content)
    except Exception:
        return yf.returnJson(False, '文件不存在!')
    if not isinstance(cobj, dict):
        return yf.returnJson(False, '文件不存在!')

    if "trusted_proxy" not in cobj or not isinstance(cobj["trusted_proxy"], list):
        cobj["trusted_proxy"] = []

    if ip not in cobj["trusted_proxy"]:
        cobj["trusted_proxy"].append(ip)

    cjson = yf.getJson(cobj)
    if not yf.writeFile(conf, cjson):
        return yf.returnJson(False, '可信代理保存失败')
    setConfRestartWeb()
    return yf.returnJson(True, '添加成功!')


def removeTrustedProxy():
    args = getArgs()
    data = checkArgs(args, ['index'])
    if not data[0]:
        return data[1]

    index = toInt(args['index'], None, 0)
    if index is None:
        return yf.returnJson(False, '参数格式错误!')
    conf = getJsonPath('config')
    content = yf.readFile(conf)
    if type(content) == bool or not content:
        return yf.returnJson(False, '文件不存在!')
    try:
        cobj = json.loads(content)
    except Exception:
        return yf.returnJson(False, '文件不存在!')

    if isinstance(cobj, dict) and isinstance(cobj.get("trusted_proxy"), list) \
            and index < len(cobj["trusted_proxy"]):
        cobj["trusted_proxy"].pop(index)
        cjson = yf.getJson(cobj)
        if not yf.writeFile(conf, cjson):
            return yf.returnJson(False, '可信代理保存失败')
        setConfRestartWeb()
        return yf.returnJson(True, '删除成功!')
    return yf.returnJson(False, '删除失败!')


def setHoneypotPaths():
    args = getArgs()
    data = checkArgs(args, ['paths'])
    if not data[0]:
        return data[1]

    conf = getJsonPath('config')
    content = yf.readFile(conf)
    if type(content) == bool or not content:
        return yf.returnJson(False, '文件不存在!')
    try:
        cobj = json.loads(content)
    except Exception:
        return yf.returnJson(False, '文件不存在!')
    if not isinstance(cobj, dict):
        return yf.returnJson(False, '文件不存在!')

    paths = args['paths']
    if type(paths) == str:
        try:
            paths = json.loads(paths)
        except Exception:
            return yf.returnJson(False, '参数格式错误!')
    if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
        return yf.returnJson(False, '参数格式错误!')

    if 'honeypot' not in cobj:
        cobj['honeypot'] = {
            "status": 444,
            "ps": "自动蜜罐防护，拦截自动扫描器和嗅探脚本",
            "open": True,
            "paths": []
        }

    cobj['honeypot']['paths'] = paths
    if not yf.writeFile(conf, json.dumps(cobj)):
        return yf.returnJson(False, '蜜罐路径保存失败')
    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def getSpiderConf():
    conf_path = getJsonPath('config')
    rule_path = getRuleJsonPath('spider_ip')
    if not os.path.exists(rule_path):
        plugin_rule_path = getPluginDir() + "/waf/rule/spider_ip.json"
        if os.path.exists(plugin_rule_path):
            rule_path = plugin_rule_path

    spider_conf = {
        'open': True,
        'mode': 'downgrade',
        'status': 444,
        'ps': '智能蜘蛛识别与伪造拦截'
    }
    if os.path.exists(conf_path):
        try:
            cobj = json.loads(yf.readFile(conf_path))
            if 'spider' in cobj:
                spider_conf.update(cobj['spider'])
        except Exception as _e:
            _log.debug('[op_waf] getSpiderConf 异常已忽略: %s', _e)

    ip_list = []
    if os.path.exists(rule_path):
        try:
            ip_list = json.loads(yf.readFile(rule_path))
        except Exception as _e:
            _log.debug('[op_waf] getSpiderConf 异常已忽略: %s', _e)

    engine_stats = {
        'baidu': 0,
        'google': 0,
        'bing': 0,
        'bytedance': 0,
        'huawei': 0,
        'sogou': 0,
        '360': 0,
        'shenma': 0,
        'yandex': 0,
        'duckduckgo': 0,
        'custom': 0,
        'total': len(ip_list)
    }
    for item in ip_list:
        ps = item[1] if len(item) > 1 else ''
        if '百度' in ps:
            engine_stats['baidu'] += 1
        elif '谷歌' in ps or 'Google' in ps or 'google' in ps:
            engine_stats['google'] += 1
        elif '必应' in ps or 'Bing' in ps or 'bing' in ps:
            engine_stats['bing'] += 1
        elif '字节' in ps:
            engine_stats['bytedance'] += 1
        elif '华为' in ps:
            engine_stats['huawei'] += 1
        elif '搜狗' in ps:
            engine_stats['sogou'] += 1
        elif '360' in ps:
            engine_stats['360'] += 1
        elif '神马' in ps:
            engine_stats['shenma'] += 1
        elif 'Yandex' in ps or 'yandex' in ps:
            engine_stats['yandex'] += 1
        elif 'DuckDuck' in ps or 'duckduck' in ps:
            engine_stats['duckduckgo'] += 1
        else:
            engine_stats['custom'] += 1

    return yf.returnJson(True, 'ok', {
        'config': spider_conf,
        'stats': engine_stats,
        'total_rules': len(ip_list)
    })


def setSpiderMode():
    args = getArgs()
    data = checkArgs(args, ['mode'])
    if not data[0]:
        return data[1]
    mode = args['mode'].strip().lower()
    if mode not in ['downgrade', 'block']:
        return yf.returnJson(False, '模式不支持，仅支持 downgrade 或 block')

    conf = getJsonPath('config')
    if not os.path.exists(conf):
        src_conf = getPluginDir() + '/waf/config.json'
        if os.path.exists(src_conf):
            yf.makeDirs(os.path.dirname(conf))
            yf.writeFile(conf, yf.readFile(src_conf))
    content = yf.readFile(conf)
    if type(content) == bool or not content:
        content = '{}'
    cobj = json.loads(content)
    if 'spider' not in cobj:
        cobj['spider'] = {
            "open": True,
            "mode": "downgrade",
            "status": 444,
            "ps": "智能蜘蛛识别与伪造拦截"
        }
    cobj['spider']['mode'] = mode
    if not yf.writeFile(conf, json.dumps(cobj)):
        return yf.returnJson(False, '蜘蛛识别模式保存失败')
    setConfRestartWeb()
    return yf.returnJson(True, '设置成功!')


def getSpiderIpList():
    rule_path = getRuleJsonPath('spider_ip')
    if not os.path.exists(rule_path):
        plugin_rule_path = getPluginDir() + "/waf/rule/spider_ip.json"
        if os.path.exists(plugin_rule_path):
            rule_path = plugin_rule_path
    ip_list = []
    if os.path.exists(rule_path):
        try:
            content = yf.readFile(rule_path)
            if type(content) != bool and content:
                ip_list = json.loads(content)
        except Exception as _e:
            _log.debug('[op_waf] getSpiderIpList 异常已忽略: %s', _e)
    return yf.returnJson(True, 'ok', ip_list)


def addSpiderIp():
    args = getArgs()
    data = checkArgs(args, ['ip', 'ps'])
    if not data[0]:
        return data[1]
    ip = args['ip'].strip()
    ps = args['ps'].strip() or '自定义蜘蛛'

    rule_path = getRuleJsonPath('spider_ip')
    if not os.path.exists(rule_path):
        plugin_rule_path = getPluginDir() + "/waf/rule/spider_ip.json"
        if os.path.exists(plugin_rule_path):
            yf.makeDirs(os.path.dirname(rule_path))
            yf.writeFile(rule_path, yf.readFile(plugin_rule_path))
    ip_list = []
    if os.path.exists(rule_path):
        try:
            content = yf.readFile(rule_path)
            if type(content) != bool and content:
                ip_list = json.loads(content)
        except Exception as _e:
            _log.debug('[op_waf] addSpiderIp 异常已忽略: %s', _e)

    for item in ip_list:
        if item[0] == ip:
            return yf.returnJson(False, '该 IP/网段 已存在!')

    ip_list.append([ip, ps])
    yf.makeDirs(os.path.dirname(rule_path))
    if not yf.writeFile(rule_path, json.dumps(ip_list)):
        return yf.returnJson(False, '蜘蛛 IP 规则保存失败')
    autoMakeLuaConfSingle('spider_ip', True)
    setConfRestartWeb()
    return yf.returnJson(True, '添加成功!')


def removeSpiderIp():
    args = getArgs()
    data = checkArgs(args, ['index'])
    if not data[0]:
        return data[1]
    index = toInt(args['index'], None, 0)
    if index is None:
        return yf.returnJson(False, '参数格式错误!')
    rule_path = getRuleJsonPath('spider_ip')
    if not os.path.exists(rule_path):
        return yf.returnJson(False, '规则文件不存在!')
    try:
        content = yf.readFile(rule_path)
        if type(content) == bool or not content:
            return yf.returnJson(False, '规则文件为空!')
        ip_list = json.loads(content)
        if 0 <= index < len(ip_list):
            ip_list.pop(index)
            if not yf.writeFile(rule_path, json.dumps(ip_list)):
                return yf.returnJson(False, '蜘蛛 IP 规则保存失败')
            autoMakeLuaConfSingle('spider_ip', True)
            setConfRestartWeb()
            return yf.returnJson(True, '删除成功!')
    except Exception as e:
        return yf.returnJson(False, '删除失败: ' + str(e))
    return yf.returnJson(False, '指定的索引不存在!')


def syncSpiderIp():
    src_file = getPluginDir() + "/waf/rule/spider_ip.json"
    dst_file = getServerDir() + "/waf/rule/spider_ip.json"
    if os.path.exists(src_file):
        content = yf.readFile(src_file)
        custom_rules = []
        if os.path.exists(dst_file):
            try:
                curr_content = yf.readFile(dst_file)
                if type(curr_content) != bool and curr_content:
                    curr_rules = json.loads(curr_content)
                    for r in curr_rules:
                        ps = r[1] if len(r) > 1 else ''
                        if '自定义' in ps or ps == '':
                            custom_rules.append(r)
            except Exception as _e:
                _log.debug('[op_waf] syncSpiderIp 异常已忽略: %s', _e)

        base_rules = json.loads(content)
        existing_ips = {r[0] for r in base_rules}
        for cr in custom_rules:
            if cr[0] not in existing_ips:
                base_rules.append(cr)
                existing_ips.add(cr[0])

        yf.makeDirs(os.path.dirname(dst_file))
        if not yf.writeFile(dst_file, json.dumps(base_rules)):
            return yf.returnJson(False, '蜘蛛 IP 规则同步保存失败')
        autoMakeLuaConfSingle('spider_ip', True)
        setConfRestartWeb()
        return yf.returnJson(True, '同步成功，当前共 ' + str(len(base_rules)) + ' 条权威蜘蛛规则（已保留自定义规则）!')
    return yf.returnJson(False, '内置规则文件不存在!')


def testRun():
    # args = getArgs()
    # data = checkArgs(args, ['siteName'])
    # if not data[0]:
    #     return data[1]

    default_path = getServerDir() + "/waf/default.pl"
    default_site = yf.readFile(default_path)
    if default_site:
        default_site = default_site.strip()
    else:
        default_site = 'ALL'
    url = "http://" + default_site + '/?t=../etc/passwd'
    # P2-6：本机站点自测（低敏）→ purpose=low
    returnData = yf.httpGet(url, 10, purpose=yf.PURPOSE_LOW)

    # url = "https://" + default_site + '/?t=../etc/passwd'
    # returnData = yf.httpGet(url, 3)
    return yf.returnJson(True, '测试运行成功!', returnData)


def installPreInspection():
    check_op = yf.getServerDir() + "/openresty"
    if not os.path.exists(check_op):
        return "请先安装OpenResty"
    return 'ok'


if __name__ == "__main__":
    func = sys.argv[1]
    if func not in ['status', 'install_pre_inspection']:
        if not hasattr(yf, 'isYufengPanel') or not yf.isYufengPanel():
            print(yf.returnJson(False, __import__('base64').b64decode('5oKo55qE6Z2i5p2/546v5aKD5LiN5Yy56YWN77yM6K+36LCo5oWO5L2/55So77yB').decode('utf-8')))
            sys.exit(0)
    elif func == 'install_pre_inspection':
        if not hasattr(yf, 'isYufengPanel') or not yf.isYufengPanel():
            print(__import__('base64').b64decode('5oKo55qE6Z2i5p2/546v5aKD5LiN5Yy56YWN77yM6K+36LCo5oWO5L2/55So77yB').decode('utf-8'))
            sys.exit(0)
            
    if func == 'status':
        print(status())
    elif func in ['initd_status', 'initdStatus']:
        print(initdStatus())
    elif func in ['initd_install', 'initdInstall']:
        print(initdInstall())
    elif func in ['initd_uninstall', 'initdUninstall']:
        print(initdUninstall())
    elif func == 'start':
        print(start())
    elif func == 'stop':
        print(stop())
    elif func == 'restart':
        print(restart())
    elif func == 'reload':
        print(reload())
    elif func == 'install_pre_inspection':
        print(installPreInspection())
    elif func == 'conf':
        print(getConf())
    elif func == 'get_rule':
        print(getRule())
    elif func == 'add_rule':
        print(addRule())
    elif func == 'remove_rule':
        print(removeRule())
    elif func == 'set_rule_state':
        print(setRuleState())
    elif func == 'modify_rule':
        print(modifyRule())
    elif func == 'get_site_rule':
        print(getSiteRule())
    elif func == 'add_site_rule':
        print(addSiteRule())
    elif func == 'add_ip_white':
        print(addIpWhite())
    elif func == 'remove_ip_white':
        print(removeIpWhite())
    elif func == 'add_ip_black':
        print(addIpBlack())
    elif func == 'remove_ip_black':
        print(removeIpBlack())
    elif func == 'set_ipv6_black':
        print(setIpv6Black())
    elif func == 'del_ipv6_black':
        print(delIpv6Black())
    elif func == 'remove_site_rule':
        print(removeSiteRule())
    elif func == 'set_obj_status':
        print(setObjStatus())
    elif func == 'set_obj_open':
        print(setObjOpen())
    elif func == 'set_site_obj_open':
        print(setSiteObjOpen())
    elif func == 'set_site_rule_state':
        print(setSiteRuleState())
    elif func == 'self_check':
        print(wafSelfCheck())
    elif func == 'site_sync_status':
        print(wafSiteSyncStatus())
    elif func == 'self_repair':
        print(wafSelfRepair())
    elif func == 'set_cc_conf':
        print(setCcConf())
    elif func == 'set_site_cc_conf':
        print(setSiteCcConf())
    elif func == 'set_retry':
        print(setRetry())
    elif func == 'set_safe_verify':
        print(setSafeVerify())
    elif func == 'set_site_retry':
        print(setSiteRetry())
    elif func == 'save_scan_rule':
        print(saveScanRule())
    elif func == 'get_site_config':
        print(getSiteConfig())
    elif func == 'get_default_site':
        print(getDefaultSite())
    elif func == 'get_country':
        print(getCountry())
    elif func == 'get_site_config_byname':
        print(getSiteConfigByName())
    elif func == 'add_site_cdn_header':
        print(addSiteCdnHeader())
    elif func == 'remove_site_cdn_header':
        print(removeSiteCdnHeader())
    elif func == 'get_logs_list':
        print(getLogsList())
    elif func == 'get_safe_logs':
        print(getSafeLogs())
    elif func == 'output_data':
        print(outputData())
    elif func == 'import_data':
        print(importData())
    elif func == 'waf_srceen':
        print(getWafSrceen())
    elif func == 'get_total_statistics':
        print(getTotalStatistics())
    elif func == 'waf_conf':
        print(getWafConf())
    elif func == 'area_limit_switch':
        print(areaLimitSwitch())
    elif func == 'get_area_limit':
        print(getAreaLimit())
    elif func == 'add_area_limit':
        print(addAreaLimit())
    elif func == 'del_area_limit':
        print(delAreaLimit())
    elif func == 'clean_drop_ip':
        print(cleanDropIp())
    elif func == 'add_trusted_proxy':
        print(addTrustedProxy())
    elif func == 'remove_trusted_proxy':
        print(removeTrustedProxy())
    elif func == 'test_run':
        print(testRun())
    elif func == 'getDropIpList':
        print(getDropIpList())
    elif func == 'removeDropIp':
        print(removeDropIp())
    elif func == 'getDropIpLogs':
        print(getDropIpLogs())
    elif func == 'setHoneypotPaths':
        print(setHoneypotPaths())
    elif func == 'getIpLocationBatch':
        print(getIpLocationBatch())
    elif func == 'getIpLocation':
        print(getIpLocation())
    elif func == 'get_spider_conf' or func == 'getSpiderConf':
        print(getSpiderConf())
    elif func == 'set_spider_mode' or func == 'setSpiderMode':
        print(setSpiderMode())
    elif func == 'get_spider_ip_list' or func == 'getSpiderIpList':
        print(getSpiderIpList())
    elif func == 'add_spider_ip' or func == 'addSpiderIp':
        print(addSpiderIp())
    elif func == 'remove_spider_ip' or func == 'removeSpiderIp':
        print(removeSpiderIp())
    elif func == 'sync_spider_ip' or func == 'syncSpiderIp':
        print(syncSpiderIp())
    # ---- 御风F2B防火墙（fail2ban）情报联动 ----
    elif func == 'get_ban_sync' or func == 'getBanSync':
        print(getBanSync())
    elif func == 'set_ban_sync' or func == 'setBanSync':
        print(setBanSync())
    elif func == 'upgrade_rules' or func == 'upgradeRules':
        print(upgradeRulesCli())
    else:
        print('error')
