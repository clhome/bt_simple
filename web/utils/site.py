# coding:utf-8

# ---------------------------------------------------------------------------------
# 御风面板（bt_simple）
# ---------------------------------------------------------------------------------
# copyright (c) 2018-∞(https://github.com/midoks/mdserver-web) All rights reserved.
# copyright (c)2026-∞(https://github.com/clhome/bt_simple) All rights reserved.
# ---------------------------------------------------------------------------------
# Author: midoks &yufeng tec
# ---------------------------------------------------------------------------------

import os
import sys
import shutil
import re
import json
import time
import threading
import multiprocessing

import core.yf as yf
import thisdb
import logging

_log = logging.getLogger('yf.site')


def _sync_panel_proxy():
    """站点 SSL 开/关后，刷新单端口共存反代里的 `$yf_panel_https_port`。

    该变量决定「带 Cookie 的面板流量在 80 上要不要 301 到 https」：
    站点关掉 SSL 后如果不同步，管理员会被 301 到一个已经不存在的 https 入口。
    `panel_proxy.sync()` 自身保证不抛异常，这里再包一层。
    """
    try:
        from utils import panel_proxy
        if panel_proxy.is_enabled():
            panel_proxy.sync()
    except Exception as ex:                # noqa: BLE001
        _log.debug('[site] 同步单端口共存配置失败: %s', ex)

#: 站点名/模板名/证书名会被拼进 vhost、rewrite、pass、proxy、redirect、ssl 的文件路径，
#: 因此必须先过白名单：拒绝空、超长、`..`、路径分隔符、控制字符与空白。
#: （不限制非 ASCII：面板支持 IDN 站点，中文目录/文件名在 Linux 上是合法的。）
_SITE_NAME_BAD_RE = re.compile(r'[/\\\x00-\x1f\x7f]')

#: 同一个名字还会被**直接拼进 shell 命令**（acme.sh 续签 `--renew -d <name>`、
#: chown/chmod 的站点路径等）。命令注入的载荷不必含空白或斜杠也成立
#: （`x;id`、`` x`id` ``、`x|id`、`x$(id)`），所以 shell 元字符必须一并拒绝。
#: `*` 刻意放行：泛域名站点名形如 `*.test.com`，命令侧由 `yf.shlexQuote` 兜底。
_SITE_NAME_SHELL_RE = re.compile(r"[;|&$`()<>{}\'\"]")

#: 域名（与 addDomain 的历史正则保持一致，另允许泛域名前缀）
_DOMAIN_RE = re.compile(r"^([\w\-\*]{1,100}\.){1,4}([\w\-]{1,24}|[\w\-]{1,24}\.[\w\-]{1,24})$")

#: Nginx 配置元字符拦截（防止配置注入 / Lua RCE）
_NGINX_META_RE = re.compile(r'[\s;{}\'"`\\$\r\n\x00-\x1f\x7f]')
_NGINX_EXT_RE = re.compile(r'^[a-zA-Z0-9_.-]+$')
_NGINX_REFERER_ITEM_RE = re.compile(r'^[a-zA-Z0-9.*_:-]+$')
_NGINX_HOST_RE = re.compile(r'^(?:\$host|\$http_host|[a-zA-Z0-9._:-]+)$')
_NGINX_PATH_RE = re.compile(r'^[^\s;{}\'"`\r\n\x00-\x1f\x7f]+$')


def _is_safe_nginx_url(url):
    """严格校验写入 Nginx proxy_pass / rewrite / return 的目标 URL，防止配置注入。"""
    if not isinstance(url, str):
        return False
    u = url.strip()
    if not u or len(u) > 2048:
        return False
    if re.search(r'[\s;{}\'"`\r\n\x00-\x1f\x7f]', u):
        return False
    from urllib.parse import urlparse
    parsed = urlparse(u)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return False
    return True


def _check_web_config_if_installed():
    """仅当 OpenResty 已安装时调用 nginx -t，未安装环境返回 True 以免影响离线/测试环境。"""
    nginx_bin = yf.getServerDir() + '/openresty/nginx/sbin/nginx'
    if not os.path.exists(nginx_bin):
        return True
    return yf.checkWebConfig()

#: 站点可切换的 PHP 版本标识 —— 与各渠道生成的 `enable-php-<标识>.conf` 一一对应：
#:
#:   * `00`           纯静态（不发 PHP 请求）
#:   * `80`/`83`      编译版（`/www/server/php/<NN>`）
#:   * `apt8.3`       sury / 发行版包（socket `/run/php/php8.3-fpm.sock`）
#:   * `yum83`        Remi（socket `/var/opt/remi/php83/run/php-fpm/www.sock`）
#:
#: 旧实现只认 `^[0-9]{2,3}$`，可下拉里明明同时列着 apt/yum 版本 —— 选中它们
#: 必然报「指定PHP版本未安装!」（真机现场：站点改 PHP 版本一直失败），
#: 而前端又把 `<option>` 拼成一段纯文本、确认按钮读了一个不存在的 `#phpVersion`，
#: 于是用户看到的就是「点修改 PHP 版本没反应 / 改不了」。
PHP_SITE_VERSION_RE = re.compile(r'^(?:00|[0-9]{2,3}|apt[0-9]{1,3}\.[0-9]{1,3}|yum[0-9]{2,3})$')


def phpVersionAvailable(version, server_dir=None):
    """该「站点 PHP 版本标识」现在是不是**真的可用**（列表与切换共用这一个判据）。

    刻意**不**拿「`enable-php-*.conf` 还在」当依据 —— 卸载 PHP 不会删这个模板，
    反向拿它当「已安装」就会把死版本列进下拉（真机：apt8.2 已卸载只剩配置，
    却仍出现在「修改 PHP 版本」的下拉里，选了就挂）：

      * 编译版：`/www/server/php/<NN>/bin/php` 必须存在且**非空**
        （真机踩过：`bin/php` 变成 0 字节后 `os.path.exists()` 仍为真，面板
         照样把 PHP-80 列出来，切过去 CLI 全废）；
      * apt：`dpkg` 包状态必须是已安装（`rc` = 已卸载只剩配置，不算）；
      * yum：`rpm -q php<NN>-php-fpm` 能取到版本。

    `server_dir` 可注入（testsuite 用临时目录断言，不碰真机目录）。
    """
    vid = str(version or '').strip()
    if not PHP_SITE_VERSION_RE.match(vid):
        return False
    if vid == '00':
        return True
    base = server_dir or yf.getServerDir()
    try:
        from core import php_sec_scan as scan
    except Exception as ex:            # noqa: BLE001 —— 判存失败不能把面板搞崩
        _log.debug('[site] 导入 php_sec_scan 失败（退化为目录判存）: %s', ex)
        scan = None
    if vid.startswith('apt'):
        xy = vid[3:]
        branch = xy.replace('.', '')
        if scan is not None:
            try:
                info = scan.apt_package_state(branch)
            except Exception as ex:    # noqa: BLE001
                _log.debug('[site] 读 apt 包状态失败: %s', ex)
                info = {}
            if info.get('installed'):
                return True
            if info.get('state'):
                # dpkg 明确给了状态（rc/un/…）⇒ 没装就是没装，别再退回目录判断
                return False
        apt_root = getattr(scan, 'DEFAULT_APT_ROOT', '/etc/php') if scan else '/etc/php'
        return os.path.isdir(os.path.join(apt_root, xy, 'fpm'))
    if vid.startswith('yum'):
        branch = vid[3:]
        if scan is not None:
            try:
                if scan.read_package_version('yum', branch):
                    return True
            except Exception as ex:    # noqa: BLE001
                _log.debug('[site] 读 rpm 包版本失败: %s', ex)
        yum_root = getattr(scan, 'DEFAULT_YUM_ROOT', '/etc/opt/remi') if scan else '/etc/opt/remi'
        return os.path.isdir(os.path.join(yum_root, 'php%s' % branch))
    # 编译版：二进制必须存在且非空
    bin_php = os.path.join(base, 'php', vid, 'bin', 'php')
    try:
        return os.path.getsize(bin_php) > 0
    except OSError:
        return False

#: 邮箱：用于拼接 acme 命令串，只允许安全字符
_EMAIL_RE = re.compile(r'^[A-Za-z0-9_.+@\-]*$')

#: dnsapi 的键会以 `export <key>=<value>` 形式拼进 acme.sh 脚本，必须是合法环境变量名。
#: 键名由 `/site/set_dnsapi` 写入、可任意构造，故读侧按标识符白名单过滤。
_DNSAPI_KEY_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')

#: 证书签发失败（失败次数达上限）的排查指引 —— **文案在语言包，HTML 结构在代码里**。
#:
#: 为什么不把整段带 `<p>` 的文案直接做成一条译文：
#:   1. `.json` 语言包载体有「值不得含 HTML」红线
#:      （`web/core/i18n.py::assert_no_html_in_translations`）；
#:   2. `scripts/tools/export_lang_carriers.py` 派生载体时会把 `<p>`/`<br>` 换成空格，
#:      于是后端 `t()` 取到的是「挤成一行」的文本。
#: 所以译文按「一行一句」（`\n` 分隔、不含任何标签）登记在 `lan.js` 的 `site` 段，
#: 由 `_certFailHelp()` 把第一行之后的行包成 `<p>` 段落 —— 与历史文案结构逐字一致。
_CERT_FAIL_HELP_KEY = 'site.cert_issue_retry_limit_help'
_CERT_FAIL_HELP_SHORT_KEY = 'site.cert_issue_retry_limit_help_short'


def _certFailHelp(key):
    """把多行译文渲染成「首行 + `<p>` 段落」的历史消息结构。

    译文缺键时 `t()` 会回退成键名本身，`splitlines()` 后只剩一行，
    最终仍是一段可读文本（不抛错、不返回空串）。
    """
    from core.i18n import t as _t
    text = _t(key) or ''
    lines = [ln.strip() for ln in str(text).split('\n') if ln.strip()]
    if not lines:
        return ''
    return lines[0] + ''.join('<p>%s</p>' % ln for ln in lines[1:])


def safeSiteName(name):
    """站点名/模板名/证书名的统一白名单校验，不合法返回 ''。

    真实踩坑：`get_host_conf`、`set_rewrite_tpl`、`remove_cert` 等入口都把用户给的
    名字直接拼进路径，`../../` 可读写/删除配置目录之外的任意文件。

    同一个名字也进了 shell 命令（如 `renew_ssl` 的 acme.sh 续签），故 `;` `|` `&`
    `$` 反引号、括号、重定向与引号一并拒绝 —— 校验只此一处，别在调用点各写一份。
    """
    name = str(name or '').strip()
    if not name or len(name) > 100 or '..' in name:
        return ''
    if _SITE_NAME_BAD_RE.search(name):
        return ''
    if _SITE_NAME_SHELL_RE.search(name):
        return ''
    if any(ch.isspace() for ch in name):
        return ''
    return name


def isSafePathInside(base, target):
    """target 的 realpath 是否严格位于 base（realpath）之内（防穿越与软链绕过）。"""
    if not target or not isinstance(target, str):
        return False
    try:
        real_base = os.path.realpath(base).rstrip('/\\')
        real_target = os.path.realpath(target).rstrip('/\\')
        if not real_base or not real_target or real_base == '/':
            return False
        return real_target == real_base or real_target.startswith(real_base + os.sep)
    except Exception as _e:
        return False


def chownR(path, user, group=None):
    if yf.isAppleSystem():
        return True
    if not hasattr(os, 'chown'):
        return True
    try:
        from pwd import getpwnam
        try:
            user_info = getpwnam(user)
            uid = user_info.pw_uid
            gid = getpwnam(group).pw_gid if group else user_info.pw_gid
        except Exception as _e:
            user_info = getpwnam('www')
            uid = user_info.pw_uid
            gid = user_info.pw_gid
            
        os.chown(path, uid, gid)
        if os.path.isdir(path):
            for root, dirs, files in os.walk(path):
                for d in dirs:
                    os.chown(os.path.join(root, d), uid, gid)
                for f in files:
                    os.chown(os.path.join(root, f), uid, gid)
    except Exception as e:
        _log.debug('[site] 递归设置站点目录属主失败: %s', e)
    return True

def chmodR(path, mode):
    try:
        mode_val = int(str(mode), 8)
        os.chmod(path, mode_val)
        if os.path.isdir(path):
            for root, dirs, files in os.walk(path):
                for d in dirs:
                    os.chmod(os.path.join(root, d), mode_val)
                for f in files:
                    os.chmod(os.path.join(root, f), mode_val)
    except Exception as e:
        _log.debug('[site] 递归设置站点目录权限失败: %s', e)
    return True


class sites(object):
    # lock
    _instance_lock = threading.Lock()

    @classmethod
    def instance(cls, *args, **kwargs):
        if not hasattr(sites, "_instance"):
            with sites._instance_lock:
                if not hasattr(sites, "_instance"):
                    sites._instance = sites(*args, **kwargs)
        return sites._instance

    def __init__(self):
        # nginx conf
        self.setupPath = yf.getServerDir() + '/web_conf'
        self.logsPath = yf.getLogsDir()

        self.vhostPath = vhost = self.setupPath + '/nginx/vhost'
        if not os.path.exists(vhost):
            yf.makeDirs(vhost)
            yf.setMode(vhost, '755')
        self.rewritePath = rewrite = self.setupPath + '/nginx/rewrite'
        if not os.path.exists(rewrite):
            yf.makeDirs(rewrite)
            yf.setMode(rewrite, '755')

        self.passPath = passwd = self.setupPath + '/nginx/pass'
        if not os.path.exists(passwd):
            yf.makeDirs(passwd)
            yf.setMode(passwd, '755')

        self.redirectPath = redirect = self.setupPath + '/nginx/redirect'
        if not os.path.exists(redirect):
            yf.makeDirs(redirect)
            yf.setMode(redirect, '755')

        self.proxyPath = proxy = self.setupPath + '/nginx/proxy'
        if not os.path.exists(proxy):
            yf.makeDirs(proxy)
            yf.setMode(proxy, '755')

        # ssl conf
        self.sslDir = self.setupPath + '/ssl'
        self.sslLetsDir = self.setupPath + '/letsencrypt'
        if not os.path.exists(self.sslLetsDir):
            yf.makeDirs(self.sslLetsDir)
            yf.setMode(self.sslLetsDir, '755')


    def runHook(self, hook_name, func_name):
        # 站点操作Hook
        hook_cfg = thisdb.getOptionByJson('hook_site_cb',type='hook',default=[])
        hook_num = len(hook_cfg)
        if hook_num == 0:
            return

        from utils.plugin import plugin as YfPlugin
        pa = YfPlugin.instance()

        for x in range(hook_num):
            hook_data = hook_cfg[x]
            if func_name in hook_data:
                app_name = hook_data["name"]
                run_func = hook_data[func_name]['func']
                pa.run(app_name, run_func)
        return True

    # 域名编码转换
    def toPunycode(self, domain):
        if sys.version_info[0] == 2:
            domain = domain.encode('utf8')
        tmp = domain.split('.')
        newdomain = ''
        for dkey in tmp:
            # 匹配非ascii字符
            match = re.search(u"[\x80-\xff]+", dkey)
            if not match:
                newdomain += dkey + '.'
            else:
                newdomain += 'xn--' + dkey.decode('utf-8').encode('punycode') + '.'
        return newdomain[0:-1]

    # 中文路径处理
    def toPunycodePath(self, path):
        if sys.version_info[0] == 2:
            path = path.encode('utf-8')
        if os.path.exists(path):
            return path
        match = re.search(u"[\x80-\xff]+", path)
        if not match:
            return path
        npath = ''
        for ph in path.split('/'):
            npath += '/' + self.toPunycode(ph)
        return npath.replace('//', '/')

    def getHostConf(self, siteName):
        # 站点名要拼进路径：不合法就直接返回空串（下游 os.path.exists/readFile 均为假，
        # 不会落到 writeFile，避免用 ../../ 逃出 vhost 目录读写任意 *.conf）
        name = safeSiteName(siteName)
        if not name:
            return ''
        return self.vhostPath + '/' + name + '.conf'

    def saveHostConf(self, path, data, encoding):
        import utils.file as file
        # path 由前端回传：只能改本站点 vhost 目录内的文件
        if not isSafePathInside(self.vhostPath, path):
            return yf.returnData(False, 'site.py_msg_af1106')
        yf.backFile(path)
        rdata = file.saveBody(path, data, encoding)

        if rdata['status']:
            isError = yf.checkWebConfig()
            if isError != True:
                yf.restoreFile(path)
                return yf.returnData(False, 'site.py_msg_config_error', None, isError.replace("\n", '<br>'))
            yf.restartWeb()
            yf.removeBackFile(path)
        return rdata

    def getRewriteConf(self, site_name):
        name = safeSiteName(site_name)
        if not name:
            return ''
        return self.rewritePath + '/' + name + '.conf'

    def getRedirectDataPath(self, site_name):
        return "{}/{}/data.json".format(self.redirectPath, site_name)

    def getRedirectPath(self, site_name):
        return "{}/{}".format(self.redirectPath, site_name)

    def getProxyDataPath(self, site_name):
        return "{}/{}/data.json".format(self.proxyPath, site_name)

    def getProxyPath(self, site_name):
        return "{}/{}".format(self.proxyPath, site_name)

    def getDirBindRewrite(self, site_name, dir_name):
        name = safeSiteName(site_name)
        dir_name = safeSiteName(dir_name)
        if not name or not dir_name:
            return ''
        return self.rewritePath + '/' + name + '_' + dir_name + '.conf'

    def getIndexConf(self):
        return yf.getServerDir() + '/openresty/nginx/conf/nginx.conf'


    # 路径处理
    def getPath(self, path):
        if path[-1] == '/':
            return path[0:-1]
        return path

    def getSitePath(self, site_name):
        file = self.getHostConf(site_name)
        if os.path.exists(file):
            conf = yf.readFile(file)
            rep = r'\s*root\s*(.+);'
            find_cnf = re.search(rep, conf)
            if not find_cnf:
                return ''
            path = find_cnf.groups()[0]
            return path
        return ''

    def createRootDir(self, path):
        autoInit = False
        if not os.path.exists(path):
            autoInit = True
            os.makedirs(path)
        if not yf.isAppleSystem():
            chownR(path, 'www', 'www')

        if autoInit:
            default_html = '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>网站搭建成功 | Setup Successful</title>
    <link rel="icon" href="./favicon.ico" type="image/x-icon">
    <link rel="shortcut icon" href="./favicon.ico" type="image/x-icon">
    <style>
        /* 基础样式复位与全局字体设置 */
        body, html {
            margin: 0;
            padding: 0;
            width: 100%;
            height: 100%;
            background-color: #f8f9fa;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            color: #333;
            display: flex;
            justify-content: center;
            align-items: center;
            overflow: hidden;
        }

        /* 核心展示区样式 */
        .main-content {
            text-align: center;
            animation: fadeUp 1.2s cubic-bezier(0.2, 0.8, 0.2, 1) forwards;
            opacity: 0;
            transform: translateY(20px);
        }

        /* 网站 Logo 图标容器 */
        .icon-box {
            width: 64px;
            height: 64px;
            margin: 0 auto 24px;
            display: flex;
            align-items: center;
            justify-content: center;
            background: #ffffff;
            border-radius: 16px;
            box-shadow: 0 8px 24px rgba(0, 0, 0, 0.06);
            transition: transform 0.3s ease, box-shadow 0.3s ease;
        }

        .icon-box:hover {
            transform: translateY(-2px);
            box-shadow: 0 12px 28px rgba(0, 0, 0, 0.1);
        }

        .icon-box img {
            width: 36px;
            height: 36px;
            display: block;
            object-fit: contain;
        }

        /* 中文主标题 */
        .main-content h1 {
            font-size: 3.2rem;
            font-weight: 300;
            color: #2c3e50;
            margin: 0;
            letter-spacing: 4px;
        }

        /* 英文副标题 */
        .en-title {
            font-size: 1.1rem;
            font-weight: 400;
            color: #868e96;
            margin-top: 12px;
            letter-spacing: 3px;
            text-transform: uppercase;
        }

        /* 优雅的装饰线 */
        .divider {
            width: 50px;
            height: 3px;
            background-color: #10b981; /* 成功绿 */
            margin: 30px auto;
            border-radius: 3px;
        }

        /* 中文描述 */
        .desc-cn {
            font-size: 1.1rem;
            color: #495057;
            font-weight: 300;
            letter-spacing: 1px;
            margin: 0 0 6px 0;
        }

        /* 英文描述 */
        .desc-en {
            font-size: 0.95rem;
            color: #adb5bd;
            font-weight: 300;
            letter-spacing: 0.5px;
            margin: 0;
        }

        /* 右下角版权信息 */
        .footer {
            position: absolute;
            right: 40px;
            bottom: 40px;
            text-align: right;
            font-size: 0.85rem;
            color: #adb5bd;
            line-height: 1.8;
            font-weight: 400;
            letter-spacing: 0.5px;
        }

        /* 入场动画 */
        @keyframes fadeUp {
            to {
                opacity: 1;
                transform: translateY(0);
            }
        }

        /* 响应式支持：适配移动端 */
        @media (max-width: 768px) {
            .main-content h1 { font-size: 2.2rem; }
            .en-title { font-size: 0.9rem; letter-spacing: 2px; }
            .icon-box { width: 52px; height: 52px; margin-bottom: 18px; }
            .icon-box img { width: 30px; height: 30px; }
            .footer { right: 20px; bottom: 20px; font-size: 0.75rem; }
        }
    </style>
</head>
<body>

    <!-- 屏幕中央的主体信息 -->
    <div class="main-content">

        <h1>网站搭建成功</h1>
        <div class="en-title">Website Setup Successful</div>
        
        <div class="divider"></div>
        
        <p class="desc-cn">您的专属网络空间已准备就绪</p>
        <p class="desc-en">Your exclusive web space is ready and online</p>
    </div>

    <!-- 右下角的专属版权信息 -->
    <div class="footer">
        衢州御风科技有限公司出品<br>
        Produced by Quzhou Yufeng Technology Co., Ltd
    </div>

</body>
</html>'''
            yf.writeFile(path + '/index.html', default_html)
            favicon_src = os.path.join(yf.getPanelDir(), 'web', 'static', 'favicon.ico')
            if os.path.exists(favicon_src):
                try:
                    shutil.copyfile(favicon_src, os.path.join(path, 'favicon.ico'))
                except Exception as _e:
                    _log.debug('[site] 复制站点 favicon 失败: %s', _e)
            # chmodR 内部按八进制解析（int(str(mode), 8)），因此必须传字符串；
            # 传十进制字面量 755 会被 bandit 误判为 0o1363（B103），行为并未变。
            chmodR(path, '755')
            if not yf.isAppleSystem():
                chownR(path, 'www', 'www')


    def add(self, site_info, port, ps, path, version):
        site_root_dir = yf.getWwwDir()
        if site_root_dir == path.rstrip('/'):
            return yf.returnData(False, 'site.py_msg_a01391')

        try:
            site_info = json.loads(site_info)
        except Exception:
            return yf.returnData(False, 'site.py_msg_799c9d')
        if not isinstance(site_info, dict) or not str(site_info.get('domain') or '').strip():
            return yf.returnData(False, 'site.py_msg_799c9d')

        # 站点名/目录/端口都会进入文件名与 nginx 配置，必须先校验：
        # 不校验时 `../../x` 能把 vhost 配置写到任意路径；非法端口会生成
        # nginx -t 不过的配置，而以前 add() 不校验配置却直接报成功。
        domain = str(site_info.get('domain')).strip().split(':')[0]
        site_name = safeSiteName(self.toPunycode(domain).strip())
        if not site_name:
            return yf.returnData(False, 'site.py_msg_dbd9b9')

        raw_path = str(path or '').replace(' ', '')
        if not raw_path or raw_path.rstrip('/') in ('', '/') or '..' in raw_path:
            return yf.returnData(False, 'site.py_msg_7c7b97')
        site_path = self.toPunycodePath(self.getPath(raw_path))

        site_port = str(port or '').strip().replace(' ', '')
        if not site_port.isdigit() or not yf.checkPort(site_port):
            return yf.returnData(False, 'site.py_msg_68e754')
        php_version = version

        if thisdb.isSitesExist(site_name):
            return yf.returnData(False, 'site.py_msg_005e3b', None, site_name)

        site_id = thisdb.addSites(site_name, site_path, ps)
        if site_id < 1:
            return yf.returnData(False, 'common.add_failed') 

        path_existed = os.path.exists(site_path)
        self.createRootDir(site_path)
        self.nginxAddConf(site_name, site_path, site_port, php_version)

        # 生成的配置必须能过 nginx -t：否则一旦 openresty 重启就是全站故障，
        # 而旧代码只报「添加成功」并把这个坑留给下次 reload。
        isError = yf.checkWebConfig()
        if isError != True:
            yf.deleteFile(self.getHostConf(site_name))
            yf.deleteFile(self.getRewriteConf(site_name))
            thisdb.deleteDomainBySiteId(site_id)
            thisdb.deleteSitesById(site_id)
            if not path_existed:
                yf.removeDir(site_path)
            return yf.returnData(False, 'site.py_msg_error_output', None, str(isError).replace("\n", '<br>'))

        # 如果目录原来有.user.ini,先强制删除
        user_ini = site_path + '/.user.ini'
        if os.path.exists(user_ini):
            yf.safeExecShell(['chattr', '-i', user_ini])
            os.remove(user_ini)
            
        # 创建完成后，调用重新开启防跨站
        self.addDirUserIni(site_path, '')

        # 主域名配置
        thisdb.addDomain(site_id, site_name, site_port)
        # 添加更多域名
        for domain in site_info.get('domainlist') or []:
            self.addDomain(site_id, site_name, domain)

        yf.restartWeb()

        self.runHook('site_cb', 'add')
        return yf.returnData(True, 'common.add_success')

    def stop(self, site_id):
        site_info = thisdb.getSitesById(site_id)

        path = self.setupPath + '/stop'
        if not os.path.exists(path):
            os.makedirs(path)
            default_text = 'The website has been closed!!!'
            yf.writeFile(path + '/index.html', default_text)

        binding = thisdb.getBindingListBySiteId(site_id)
        for b in binding:
            bpath = path + '/' + b['path']
            if not os.path.exists(bpath):
                yf.makeDirs(bpath)
                src_link = path + '/index.html'
                dst_link = bpath + '/index.html'
                if os.path.exists(dst_link) or os.path.islink(dst_link):
                    try:
                        os.remove(dst_link)
                    except Exception as _e:
                        _log.debug('[site] 删除旧软链失败: %s -> %s', dst_link, _e)
                try:
                    os.symlink(src_link, dst_link)
                except Exception as _e:
                    yf.writeFileLog('[site] 创建软链失败: %s -> %s' % (dst_link, _e))


        # nginx
        file = self.getHostConf(site_info['name'])
        conf = yf.readFile(file)
        if conf:
            conf = conf.replace(site_info['path'], path)
            yf.writeFile(file, conf)

        thisdb.setSitesData(site_id, status='0')
        msg = yf.getInfo('网站[{1}]已被停用!', (site_info['name'],))
        yf.writeLog('网站管理', msg)
        yf.restartWeb()
        # 站点启停会改变 domains.json 的生效集合（initDomainInfo 只收 status=1），
        # 必须通知站点 hook（op_waf 等）重新同步，否则停用再启用后防护不生效。
        self.runHook('site_cb', 'update')
        return yf.returnData(True, 'site.py_msg_d1d7e1')

    def start(self, site_id):
        site_info = thisdb.getSitesById(site_id)

        path = self.setupPath + '/stop'
        # nginx
        file = self.getHostConf(site_info['name'])
        conf = yf.readFile(file)
        if conf:
            conf = conf.replace(path, site_info['path'])
            yf.writeFile(file, conf)

        thisdb.setSitesData(site_id, status='1')
        
        msg = yf.getInfo('网站[{1}]已被启用!', (site_info['name'],))
        yf.writeLog('网站管理', msg)
        yf.restartWeb()
        # 与停用对称：重新启用后要让 op_waf 等 hook 重新纳入该站点
        self.runHook('site_cb', 'update')
        return yf.returnData(True, 'site.py_msg_d4219e')

    def nginxAddDomainFilter(self, site_id, site_name, domain, port):
        self.nginxAddDomain(site_name, domain, port)
        return True

    def nginxAddDomain(self, site_name, domain, port):
        file = self.getHostConf(site_name)
        conf = yf.readFile(file)
        if not conf:
            return

        # 添加域名
        rep = r"server_name\s*(.*);"
        tmp = re.search(rep, conf).group()
        domains = tmp.split(' ')
        if not yf.inArray(domains, domain):
            newServerName = tmp.replace(';', ' ' + domain + ';')
            conf = conf.replace(tmp, newServerName)

        # 添加端口
        rep = r"listen\s+([0-9]+)\s*[default_server]*\s*;"
        tmp = re.findall(rep, conf)
        if not yf.inArray(tmp, port):
            listen = re.search(rep, conf).group()
            conf = conf.replace(
                listen, listen + "\n\tlisten " + port + ';')
        # 保存配置文件
        yf.writeFile(file, conf)
        return True

    def addDomain(self, site_id, site_name, domain):
        isError = yf.checkWebConfig()
        if isError != True:
            return yf.returnData(False, 'site.py_msg_config_error', None, isError.replace("\n", '<br>'))

        domains = domain.split(',')
        for d in domains:
            if d == '':
                continue
            d = d.split(':')
            name = self.toPunycode(d[0])
            port = '80'
            if len(d) == 2:
                port = d[1]

            if not yf.checkPort(port):
                return yf.returnData(False, 'site.py_msg_68e754')

            reg = r"^([\w\-\*]{1,100}\.){1,4}([\w\-]{1,24}|[\w\-]{1,24}\.[\w\-]{1,24})$"
            if not re.match(reg, name):
                return yf.returnData(False, 'site.py_msg_dbd9b9')

            if thisdb.checkSitesDomainIsExist(name, port):
                return yf.returnData(False, 'utils.py_msg_a3f9da', None, name, port)

            self.nginxAddDomainFilter(site_id, site_name, name, port)

            msg = yf.getInfo('网站[{1}]添加域名[{2}]成功!', (site_name, name))
            yf.writeLog('网站管理', msg)
            thisdb.addDomain(site_id, name, port)

        yf.restartWeb()
        self.runHook('site_cb', 'add')
        return yf.returnData(True, 'site.py_msg_f17e3d')

    def delDomain(self, site_id, site_name, domain, port):
        domain_nums = thisdb.getDomainCountBySiteId(site_id)
        if domain_nums == 1:
            return yf.returnData(False, 'site.py_msg_9bb5ba')

        info = yf.M('domain').field('id,name').where("pid=? AND name=? AND port=?",(site_id, domain, port)).find()
        if not info:
            # find() 查不到返回 None；旧实现会一路走到底部 `info['id']` 才 TypeError（HTTP 500）。
            return yf.returnData(False, 'site.py_msg_66c149')

        file = self.getHostConf(site_name)
        conf = yf.readFile(file)
        if conf:
            # 删除域名
            rep = r"server_name\s+(.+);"
            tmp = re.search(rep, conf).group()
            newServerName = tmp.replace(' ' + domain + ';', ';')
            newServerName = newServerName.replace(' ' + domain + ' ', ' ')
            conf = conf.replace(tmp, newServerName)

            # 删除端口
            rep = r"listen\s+([0-9]+);"
            tmp = re.findall(rep, conf)
            port_nums = yf.M('domain').where('pid=? AND port=?', (site_id, port)).count()
            if yf.inArray(tmp, port) == True and port_nums < 2:
                rep = r"\n*\s+listen\s+" + port + ";"
                conf = re.sub(rep, '', conf)
            # 保存配置
            yf.writeFile(file, conf)

        thisdb.deleteDomainId(info['id'])
        msg = yf.getInfo('网站[{1}]删除域名[{2}:{3}]成功!', (site_name, domain, port))
        yf.writeLog('网站管理', msg)
        yf.restartWeb()
        # 删域名同样会改变域名→站点的映射，通知站点 hook 同步（避免旧映射残留）
        self.runHook('site_cb', 'update')
        return yf.returnData(True, 'site.py_msg_3f4958')

    def deleteALlLogs(self, webname):
        assLogPath = yf.getLogsDir() + '/' + webname + '.log'
        errLogPath = yf.getLogsDir() + '/' + webname + '.error.log'
        confFile = self.setupPath + '/nginx/vhost/' + webname + '.conf'
        rewriteFile = self.setupPath + '/nginx/rewrite/' + webname + '.conf'
        passFile = self.setupPath + '/nginx/pass/' + webname + '.conf'
        keyPath = self.sslDir + webname + '/privkey.pem'
        certPath = self.sslDir + webname + '/fullchain.pem'
        logs = [assLogPath,
                errLogPath,
                confFile,
                rewriteFile,
                passFile,
                keyPath,
                certPath]
        for i in logs:
            yf.deleteFile(i)

        # 重定向目录
        redirectDir = self.setupPath + '/nginx/redirect/' + webname
        if os.path.exists(redirectDir):
            yf.removeDir(redirectDir)
        # 代理目录
        proxyDir = self.setupPath + '/nginx/proxy/' + webname
        if os.path.exists(proxyDir):
            yf.removeDir(proxyDir)

    def delete(self, site_id, path):
        info = thisdb.getSitesById(site_id)
        if not info:
            return yf.returnData(False, 'common.del_failed')
        webname = info['name']
        self.deleteALlLogs(webname)

        if str(path) in ['1', 'true', 'True']:
            www_dir = os.path.abspath(yf.getWwwDir()).rstrip('/\\')
            paths_to_remove = []

            # 1. 优先获取数据库记录的站点实际目录
            site_path = info.get('path', '')
            if site_path:
                abs_site_path = os.path.abspath(site_path)
                if abs_site_path != www_dir and abs_site_path != os.path.abspath('/') and len(abs_site_path) > 3:
                    paths_to_remove.append(abs_site_path)

            # 2. 默认同名根目录
            default_path = os.path.abspath(www_dir + '/' + webname)
            if default_path not in paths_to_remove and default_path != www_dir and len(default_path) > 3:
                paths_to_remove.append(default_path)

            for p in paths_to_remove:
                if os.path.exists(p):
                    try:
                        self.delUserInI(p)
                    except Exception as _e:
                        yf.writeFileLog('[site] 清理 user.ini 失败: %s -> %s' % (p, _e))
                    yf.removeDir(p)

        # ssl
        ssl_dir = self.sslDir + '/' + webname
        if os.path.exists(ssl_dir):
            yf.removeDir(ssl_dir)

        ssl_lets_dir = self.sslLetsDir + '/' + webname
        if os.path.exists(ssl_lets_dir):
            yf.removeDir(ssl_lets_dir)

        ssl_acme_dir = yf.getAcmeDir() + '/' + webname
        if os.path.exists(ssl_acme_dir):
            yf.removeDir(ssl_acme_dir)

        thisdb.deleteSitesById(site_id)
        thisdb.deleteDomainBySiteId(site_id)

        binding_list = thisdb.getBindingListBySiteId(site_id)
        for x in binding_list:
            tag = yf.getLogsDir() + "/" + webname + "_" + x['domain']
            site_log = tag + ".log"
            site_error = tag + ".error.log"

            if os.path.exists(site_log):
                yf.removeDir(site_log)
            if os.path.exists(site_error):
                yf.removeDir(site_error)

            # 子目录绑定的伪静态文件也要一并清掉，否则删站后在 rewrite 目录留下孤儿配置
            bind_rewrite = self.getDirBindRewrite(webname, x['path'])
            if bind_rewrite and os.path.exists(bind_rewrite):
                yf.deleteFile(bind_rewrite)

        thisdb.deleteBindingBySiteId(site_id)
        yf.restartWeb()

        self.runHook('site_cb', 'delete')
        return yf.returnData(True, 'site.py_msg_ebadba', None, webname)

    def nginxAddConf(self, siteName=None, sitePath=None, sitePort=None, phpVersion=None):
        s_name = siteName if siteName is not None else getattr(self, 'siteName', '')
        s_path = sitePath if sitePath is not None else getattr(self, 'sitePath', '')
        s_port = sitePort if sitePort is not None else getattr(self, 'sitePort', '')
        s_phpver = phpVersion if phpVersion is not None else getattr(self, 'phpVersion', '')

        source_tpl = self.getNgxTplDir() + '/nginx.conf'
        vhost_file = self.getHostConf(s_name)
        content = yf.readFile(source_tpl)

        content = content.replace('{$PORT}', s_port)
        content = content.replace('{$SERVER_NAME}', s_name)
        content = content.replace('{$ROOT_DIR}', s_path)
        content = content.replace('{$PHP_DIR}', self.setupPath + '/php')
        content = content.replace('{$PHPVER}', s_phpver)
        content = content.replace('{$OR_REWRITE}', self.rewritePath)
        # content = content.replace('{$OR_REDIRECT}', self.redirectPath)
        # content = content.replace('{$OR_PROXY}', self.proxyPath)

        logsPath = yf.getLogsDir()
        content = content.replace('{$LOGPATH}', logsPath)
        yf.writeFile(vhost_file, content)

        # 和反代配置冲突 && 默认伪静态为空
#         rewrite_content = '''
# location /{
#     if ($PHP_ENV != "1"){
#         break;
#     }

#     if (!-e $request_filename) {
#        rewrite  ^(.*)$  /index.php/$1  last;
#        break;
#     }
# }
# '''
        rewrite_file = self.getRewriteConf(s_name)
        yf.writeFile(rewrite_file, '')

    # 设置网站过期
    def setEndDate(self, site_id, end_date):
        info = thisdb.getSitesById(site_id)
        thisdb.setSitesData(site_id, edate=end_date)
        yf.writeLog('网站管理', '设置成功,站点【{1}】到期【{2}】后将自动停止!', (info['name'], end_date,))
        return yf.returnData(True, 'site.py_msg_40c79f')

    def setSsl(self, site_name, key, csr):
        site_name = safeSiteName(site_name)
        if not site_name:
            return yf.returnData(False, 'site.py_msg_dbd9b9')
        path = self.sslDir + '/' + site_name
        if not os.path.exists(path):
            yf.makeDirs(path)

        csrpath = path + "/fullchain.pem"  # 生成证书路径
        keypath = path + "/privkey.pem"    # 密钥文件路径

        if(key.find('KEY') == -1):
            return yf.returnJson(False, 'site.py_msg_4b5c24')
        if(csr.find('CERTIFICATE') == -1):
            return yf.returnJson(False, 'site.py_msg_9b03c1')

        tmp_cert = '/tmp/cert.pl'
        yf.writeFile(tmp_cert, csr)
        if not yf.checkCert(tmp_cert):
            os.remove(tmp_cert)
            return yf.returnData(False, 'site.py_msg_23f0ba')
        os.remove(tmp_cert)
        
        yf.backFile(keypath)
        yf.backFile(csrpath)

        yf.writeFile(keypath, key)
        yf.writeFile(csrpath, csr)

        # 写入配置文件
        result = self.setSslConf(site_name)
        if not result['status']:
            return result

        isError = yf.checkWebConfig()
        if(type(isError) == str):
            yf.restoreFile(keypath)
            yf.restoreFile(csrpath)

            return yf.returnData(False, 'site.py_msg_error_output', None, isError.replace("\n", '<br>'))

        yf.writeLog('网站管理', '证书已保存!')
        yf.restartWeb()
        return yf.returnData(True, 'site.cert_saved')

    # ssl相关方法 start
    def setSslConf(self, site_name):
        file = self.getHostConf(site_name)
        conf = yf.readFile(file)
        if not conf:
            return yf.returnData(False, 'utils.py_msg_802376', None, site_name)

        version = yf.getOpVer()
        keyPath = self.sslDir + '/' + site_name + '/privkey.pem'
        certPath = self.sslDir + '/' + site_name + '/fullchain.pem'

        if conf.find('ssl_certificate') == -1:
            # ssl_ciphers ECDHE-RSA-AES128-GCM-SHA256:HIGH:!aNULL:!MD5:!RC4:!DHE;
            # add_header Alt-Svc 'h3=":443";ma=86400,h3-29=":443";ma=86400';
            # add_header Strict-Transport-Security "max-age=63072000" always;
            http3Header = """
    add_header Alt-Svc 'h3=":443";ma=86400' always;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains; preload" always;
"""
            if not yf.isSupportHttp3(version):
                http3Header = '';

            sslStr = """#error_page 404/404.html;
    ssl_certificate    %s;
    ssl_certificate_key  %s;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:DHE-RSA-AES128-GCM-SHA256:DHE-RSA-AES256-GCM-SHA384:DHE-RSA-CHACHA20-POLY1305;
    ssl_prefer_server_ciphers on;
    ssl_session_cache shared:SSL:10m;
    ssl_session_timeout 10m;
    %s
    error_page 497  https://$host$request_uri;""" % (certPath, keyPath, http3Header)
        if(conf.find('ssl_certificate') != -1):
            return yf.returnData(True, 'site.ssl_enabled')

        conf = conf.replace('#error_page 404/404.html;', sslStr)

        rep = r"listen\s+([0-9]+)\s*[default_server|reuseport]*;"
        tmp = re.findall(rep, conf)
        if not yf.inArray(tmp, '443'):
            listen = re.search(rep, conf).group()

            quic_conf = "quic reuseport"
            if yf.isVhostHasReuseport():
                quic_conf = "quic"

            if yf.isSupportHttp3(version):
                http_ssl = "\n\tlisten 443 ssl;"
                http_ssl = http_ssl + "\n\tlisten [::]:443 ssl;"
                http_ssl = http_ssl + "\n\t#listen 443 "+quic_conf+";"
                http_ssl = http_ssl + "\n\t#listen [::]:443 "+quic_conf+";"
                http_ssl = http_ssl + "\n\t#http3 on;"
                http_ssl = http_ssl + "\n\thttp2 on;"
            else:
                http_ssl = "\n\tlisten 443 ssl http2;"
                http_ssl = http_ssl + "\n\tlisten [::]:443 ssl http2;"
            conf = conf.replace(listen, listen + http_ssl)

        yf.backFile(file)
        yf.writeFile(file, conf)
        isError = yf.checkWebConfig()
        if not isError:
            yf.restoreFile(file)
            err_html = '<a style="color:red;">' + isError.replace("\n", '<br>') + '</a>'
            # 可翻译前缀走 t()，NGINX 报错原文（含 HTML）在翻译后拼接，
            # 避开 t() 对插值参数的 HTML 转义（否则报错详情会被转成纯文本）。
            res = yf.returnData(False, 'site.cert_err_detail', None)
            res['msg'] = str(res.get('msg') or '') + err_html
            return res
    
        self.saveCert(site_name, keyPath, certPath)
        msg = yf.getInfo('网站[{1}]开启SSL成功!', (site_name,))
        yf.writeLog('网站管理', msg)

        yf.restartWeb()
        _sync_panel_proxy()
        return yf.returnData(True, 'site.ssl_enabled')

    # 设置网站备注
    def setPs(self, site_id, ps):
        if thisdb.setSitesData(site_id, ps=ps):
            return yf.returnData(True, 'common.edit_success')
        return yf.returnData(False, 'common.edit_failed')

    # 获取默认站点
    def getDefaultSite(self):
        data = {}
        data['sites'] = yf.M('sites').field('name').order('id desc').select()
        data['default_site'] = thisdb.getOption('default_site', default='')
        return data

    # 获取域名列表
    def getDomain(self, site_id):
        data =  thisdb.getDomainBySiteId(site_id)
        return yf.returnData(True, 'ok', data)

    # 获取日志内容
    def getLogs(self, siteName):
        logPath = yf.getLogsDir() + '/' + siteName + '.log'
        if not os.path.exists(logPath):
            return yf.returnData(False, 'common.log_empty')
        return yf.returnData(True, yf.getLastLine(logPath, 100))

    # 获取错误日志内容
    def getErrorLogs(self, siteName):
        logPath = yf.getLogsDir() + '/' + siteName + '.error.log'
        if not os.path.exists(logPath):
            return yf.returnData(False, 'common.log_empty')
        return yf.returnData(True, yf.getLastLine(logPath, 100))

    def getNgxRewriteDir(self):
        return yf.getPanelDir() + '/web/misc/nginx/rewrite'

    def getNgxTplDir(self):
        return yf.getPanelDir() + '/web/misc/nginx/tpl'

    # 获取模版名内容
    def getRewriteTpl(self, name):
        name = safeSiteName(name)
        if not name:
            return yf.returnData(False, 'site.template_not_exists')
        path = self.getNgxRewriteDir() +'/'+ name + ".conf"
        if not os.path.exists(path):
            return yf.returnData(False, 'site.template_not_exists')
        return yf.returnData(True, 'OK', path)

    def setRewrite(self,path,data,encoding):
        # 只能写本站点的伪静态文件：path 由前端回传，不校验就能写任意文件（root 权限）
        if not isSafePathInside(self.rewritePath, path):
            return yf.returnData(False, 'site.py_msg_af1106')
        if not os.path.exists(path):
            yf.writeFile(path, '')

        yf.backFile(path)
        yf.writeFile(path, data)
        isError = yf.checkWebConfig()
        if(type(isError) == str):
            yf.restoreFile(path)
            yf.removeBackFile(path)
            return yf.returnJson(False, 'site.py_msg_error_output', None, isError.replace("\n", '<br>'))
        # 保存成功必须清理 _bak，否则每次保存都会在 rewrite 目录里堆一个副本
        yf.removeBackFile(path)
        yf.restartWeb()
        return yf.returnData(True, 'common.set_success')

    def setRewriteTpl(self,name,data):
        name = safeSiteName(name)
        if not name:
            return yf.returnData(False, 'site.py_msg_dbd9b9')
        path = self.getNgxRewriteDir() +'/'+ name + ".conf"
        if os.path.exists(path):
            return yf.returnData(False, 'site.template_exists')

        if data == "":
            return yf.returnData(False, 'site.template_empty')
        ok = yf.writeFile(path, data)
        if not ok:
            return yf.returnData(False, 'site.py_msg_531fa9')

        return yf.returnData(True, 'site.py_msg_d962ec')

    def getRewriteList(self):
        rewriteList = {}
        rewriteList['rewrite'] = []
        rewriteList['rewrite'].append('0.当前')
        rewrite_nginx_dir = self.getNgxRewriteDir()
        for ds in os.listdir(rewrite_nginx_dir):
            if ds.startswith('.'):
                continue
            if ds.endswith('conf'):
                rewriteList['rewrite'].append(ds[0:len(ds) - 5])
        rewriteList['rewrite'] = sorted(rewriteList['rewrite'])
        return rewriteList

    # 取日志状态
    def getLogsStatus(self, siteName):
        filename = self.getHostConf(siteName)
        conf = yf.readFile(filename)
        if conf.find('#ErrorLog') != -1:
            return False
        if conf.find("access_log  off") != -1:
            return False
        return True

    # 取目录加密状态
    def getHasPwd(self, siteName):
        filename = self.getHostConf(siteName)
        conf = yf.readFile(filename)
        if conf.find('#AUTH_START') != -1:
            return True
        return False

    # 取当站点前运行目录
    def getSiteRunPath(self, site_name, site_path):
        filename = self.getHostConf(site_name)
        if os.path.exists(filename):
            conf = yf.readFile(filename)
            rep = r'\s*root\s*(.+);'
            path = re.search(rep, conf).groups()[0]

        data = {}
        if site_path == path:
            data['path'] = '/'
        else:
            data['path'] = path.replace(site_path, '')

        dirnames = []
        dirnames.append('/')

        if os.path.exists(site_path):
            for filename in os.listdir(site_path):
                try:
                    file_path = site_path + '/' + filename
                    if os.path.islink(file_path):
                        continue
                    if os.path.isdir(file_path):
                        dirnames.append('/' + filename)
                except Exception as _e:
                    _log.debug('[site] 读取目录项失败: %s', _e)

        data['dirs'] = dirnames
        return data

    def getDirUserIni(self, site_id):

        info = thisdb.getSitesById(site_id)

        path = info['path']
        name = info['name']
        data = {}
        data['logs'] = self.getLogsStatus(name)
        data['run_path'] = self.getSiteRunPath(name, path)

        data['user_ini'] = False
        if os.path.exists(path + '/.user.ini'):
            data['user_ini'] = True

        if data['run_path']['path'] != '/':
            user_ini = path + data['run_path']['path'] + '/.user.ini'
            if os.path.exists(user_ini):
                data['userini'] = True

        data['pass'] = self.getHasPwd(name)
        data['path'] = path
        data['name'] = name
        return yf.returnData(True, 'OK', data)

    # 清除多余user.ini
    def delUserInI(self, path, up=0):
        filename = path + '/.user.ini'
        if os.path.exists(filename):
            yf.safeExecShell(['chattr', '-i', filename])
            os.remove(filename)
        
        for f in os.listdir(path):
            try:
                npath = path + '/' + f
                if os.path.isdir(npath):
                    if up < 100:
                        self.delUserInI(npath, up + 1)

                user_ini = npath + '/.user.ini'
                if not os.path.exists(user_ini):
                    continue
                yf.safeExecShell(['chattr', '-i', user_ini])
                os.remove(user_ini)
            except Exception as _e:
                continue
        return True


    # 设置目录防御
    def addDirUserIni(self, site_path, run_path):
        new_path = site_path + run_path
        filename = new_path + '/.user.ini'

        open_path = 'open_basedir={}/:{}/'.format(new_path, site_path)
        if run_path == '/' or run_path == '':
            open_path = 'open_basedir={}/'.format(site_path)

        new_content = open_path + ':/www/server/php:/tmp/:/proc/'

        if os.path.exists(filename):
            content = yf.readFile(filename)
            if content and '/www/server/php' in content:
                return yf.returnData(True, 'site.py_msg_bf9941')
            else:
                yf.safeExecShell(['chattr', '-i', filename])

        yf.writeFile(filename, new_content)
        yf.safeExecShell(['chattr', '+i', filename])
        return yf.returnData(True, 'site.py_msg_bf9941')

    def setDirUserIni(self, site_path, run_path):
        # .user.ini / open_basedir 只能写站点根目录（在 www 目录内），
        # 否则前端回传的 path 可以写到任意位置（root 权限）
        if not isSafePathInside(yf.getWwwDir(), site_path):
            return yf.returnData(False, 'site.py_msg_af1106')
        filename = site_path + '/.user.ini'
        if os.path.exists(filename):
            self.delUserInI(site_path)
            return yf.returnData(True, 'site.py_msg_e9b359')
        self.addDirUserIni(site_path, run_path)
        return yf.returnData(True, 'site.py_msg_bf9941')


    def getDirBinding(self, site_id):
        info = thisdb.getSitesById(site_id)
        path = info['path']
        if not os.path.exists(path):
            checks = ['/', '/usr', '/etc']
            if path in checks:
                data = {}
                data['dirs'] = []
                data['binding'] = []
                return yf.returnData(True, 'OK', data)
            os.makedirs(path, exist_ok=True)
            try:
                os.chmod(path, 0o755)
            except Exception as _e:
                _log.debug('[site] 设置目录权限失败: %s -> %s', path, _e)
            chownR(path, 'www', 'www')
            siteName = info['name']
            yf.writeLog('网站管理', '站点[' + siteName + '],根目录[' + path + ']不存在,已重新创建!')

        dirnames = []
        for filename in os.listdir(path):
            try:
                filePath = path + '/' + filename
                if os.path.islink(filePath):
                    continue
                if os.path.isdir(filePath):
                    dirnames.append(filename)
            except Exception as _e:
                _log.debug('[site] 扫描目录失败: %s', _e)

        data = {}
        data['dirs'] = dirnames
        data['binding'] = thisdb.getBindingListBySiteId(site_id)
        return yf.returnJson(True, 'OK', data)

    def addDirBind(self, site_id, domain, dir_name):
        domain_split = str(domain or '').split(':')
        domain = domain_split[0]
        port = '80'
        if len(domain_split) > 1:
            port = domain_split[1]
        # 历史上这里少了 return：空目录名会继续往下走，把整个站点根目录绑成子目录
        dir_name = safeSiteName(dir_name)
        if not dir_name:
            return yf.returnData(False, 'file.dir_empty')

        reg = r"^([\w\-\*]{1,100}\.){1,4}(\w{1,10}|\w{1,10}\.\w{1,10})$"
        if not re.match(reg, domain):
            return yf.returnData(False, 'site.py_msg_8e31f6')

        info = thisdb.getSitesById(site_id)
        if not info:
            return yf.returnData(False, 'site.py_msg_005e3b')
        webdir = info['path'] + '/' + dir_name

        if thisdb.getBindingCountByDomain(domain):
            return yf.returnData(False, 'site.py_msg_076c04')

        if thisdb.getDomainCountByName(domain) > 0:
            return yf.returnData(False, 'site.py_msg_e491d4')

        filename = self.getHostConf(info['name'])
        conf = yf.readFile(filename)
        if conf:
            rep = r"enable-php-([0-9]{2,3})\.conf"
            domain_split = re.search(rep, conf).groups()
            version = domain_split[0]

            source_dirbind_tpl = self.getNgxTplDir() + '/nginx_dirbind.conf'
            content = yf.readFile(source_dirbind_tpl)
            content = content.replace('{$PORT}', port)
            content = content.replace('{$PHPVER}', version)
            content = content.replace('{$DIRBIND}', domain)
            content = content.replace('{$ROOT_DIR}', webdir)
            content = content.replace('{$SERVER_MAIN}', info['name'])
            content = content.replace('{$OR_REWRITE}', self.rewritePath)
            content = content.replace('{$PHP_DIR}', self.setupPath + '/php')
            content = content.replace('{$LOGPATH}', yf.getLogsDir())

            conf += "\r\n" + content
            yf.backFile(filename)
            yf.writeFile(filename, conf)
        conf = yf.readFile(filename)

        # 检查配置是否有误
        isError = yf.checkWebConfig()
        if isError != True:
            yf.restoreFile(filename)
            return yf.returnData(False, 'site.py_msg_error_output', None, isError.replace("\n", '<br>'))

        thisdb.addBinding(site_id,domain,port,dir_name)
        msg = yf.getInfo('网站[{1}]子目录[{2}]绑定到[{3}]',(info['name'], dir_name, domain))
        yf.writeLog('网站管理', msg)
        yf.restartWeb()
        yf.removeBackFile(filename)
        return yf.returnData(True, 'common.add_success')

    # 取子目录Rewrite
    def getDirBindingRewrite(self, binding_id, add):
        binding_info = thisdb.getBindingById(binding_id)
        info = thisdb.getSitesById(binding_info['pid'])

        filename = self.getDirBindRewrite(info['name'], binding_info['path'])
        if add == '1':
            yf.writeFile(filename, '')
            file = self.getHostConf(info['name'])
            conf = yf.readFile(file)
            domain = binding_info['domain']
            rep = "\n#BINDING-" + domain + "-START(.|\n)+BINDING-" + domain + "-END"
            tmp = re.search(rep, conf).group()
            dirConf = tmp.replace('rewrite/' + info['name'] + '.conf;', 'rewrite/' + info['name'] + '_' + binding_info['path'] + '.conf;')
            conf = conf.replace(tmp, dirConf)
            yf.writeFile(file, conf)
        data = {}
        data['rewrite_dir'] = self.rewritePath
        data['status'] = False
        if os.path.exists(filename):
            data['status'] = True
            data['data'] = yf.readFile(filename)
            data['rlist'] = []
            for ds in os.listdir(self.rewritePath):
                if ds[0:1] == '.':
                    continue
                if ds == 'list.txt':
                    continue
                data['rlist'].append(ds[0:len(ds) - 5])
            data['filename'] = filename
        return data

    def delDirBinding(self, binding_id):

        binding_info = thisdb.getBindingById(binding_id)
        info = thisdb.getSitesById(binding_info['pid'])

        filename = self.getHostConf(info['name'])
        conf = yf.readFile(filename)
        if conf:
            rep = r"\s*.+BINDING-" + binding_info['domain'] + "-START(.|\n)+BINDING-" + binding_info['domain'] + "-END"
            conf = re.sub(rep, '', conf)
            yf.writeFile(filename, conf)

        filename = self.getDirBindRewrite(info['name'],  binding_info['path'])
        if os.path.exists(filename):
            os.remove(filename)
        
        msg = yf.getInfo('删除网站[{1}]子目录[{2}]绑定',(info['name'], binding_info['path']))
        yf.writeLog('网站管理', msg)
        yf.restartWeb()

        thisdb.deleteBindingById(binding_id)
        return yf.returnJson(True, 'common.del_success')


    def logsOpen(self, site_id):
        info = thisdb.getSitesById(site_id)
        name = info['name']

        filename = self.getHostConf(name)
        if os.path.exists(filename):
            conf = yf.readFile(filename)
            rep = self.logsPath + '/' + name + '.log'
            if conf.find(rep) != -1:
                conf = conf.replace(rep + ' main', 'off')
            else:
                conf = conf.replace('access_log  off', 'access_log  ' + rep + ' main')
            yf.writeFile(filename, conf)

        yf.restartWeb()
        return yf.returnData(True, 'common.action_success')

    def setSitePath(self, site_id, path):
        path = self.getPath(path)
        if path == "" or site_id == '0':
            return yf.returnData(False, 'file.dir_empty')

        import utils.file as file
        if not file.checkDir(path):
            return yf.returnData(False, 'site.py_msg_7c7b97')

        info = thisdb.getSitesById(site_id)
        if info['path'] == path:
            return yf.returnData(False, 'site.py_msg_68d301')
        host_conf = self.getHostConf(info['name'])
        content = yf.readFile(host_conf)
        if content:
            content = content.replace(info['path'], path)
            yf.writeFile(host_conf, content)

        thisdb.setSitesData(site_id, path=path)
        msg = yf.getInfo('修改网站[{1}]物理路径成功!', (info['name'],))
        yf.writeLog('网站管理', msg)
        yf.restartWeb()
        return yf.returnData(True, 'common.set_success')

    # 设置当前站点运行目录
    def setSiteRunPath(self, site_id, run_path):
        info = thisdb.getSitesById(site_id)
        site_name = info['name']
        site_path = info['path']

        new_path = site_path + run_path
        # 处理Nginx
        site_host = self.getHostConf(site_name)
        if os.path.exists(site_host):
            content = yf.readFile(site_host)
            rep = r'\s*root\s*(.+);'
            path = re.search(rep, content).groups()[0]
            content = content.replace(path, new_path)
            yf.writeFile(site_host, content)

        yf.restartWeb()
        return yf.returnData(True, 'common.set_success')

    # 设置目录加密
    def setHasPwd(self, site_id, username, password):
        if len(username.strip()) == 0 or len(password.strip()) == 0:
            return yf.returnData(False, 'site.py_msg_dd93d9')

        info = thisdb.getSitesById(site_id)
        siteName = info['name']
        filename = self.passPath + '/' + siteName + '.pass'
        # 缺 bcrypt 时 hasPwd() 抛 PwdCryptoUnavailable（fail-closed）：
        # 必须在改 Nginx 配置/写 .pass 文件**之前**失败，不能留下
        # 「配置已开认证、密码文件里却是弱哈希」的半成品。
        try:
            passconf = username + ':' + yf.hasPwd(password)
        except yf.PwdCryptoUnavailable as _e:
            yf.writeFileLog('[site] 设置目录加密被拒绝: %s' % _e)
            return yf.returnData(
                False, '口令加密组件不可用（缺少 bcrypt），已拒绝保存；请安装 bcrypt 后重试')

        configFile = self.getHostConf(siteName)
        # 处理Nginx配置
        conf = yf.readFile(configFile)
        if conf:
            rep = '#error_page   404   /404.html;'
            if conf.find(rep) == -1:
                rep = '#error_page 404/404.html;'
            data = '''
    #AUTH_START
    auth_basic "Authorization";
    auth_basic_user_file %s;
    #AUTH_END''' % (filename,)
            conf = conf.replace(rep, rep + data)
            yf.writeFile(configFile, conf)
        # 写密码配置
        passDir = self.passPath
        if not os.path.exists(passDir):
            yf.makeDirs(passDir)
        yf.writeFile(filename, passconf)

        msg = yf.getInfo('设置网站[{1}]为需要密码认证!', (siteName,))
        yf.writeLog("网站管理", msg)
        yf.restartWeb()
        return yf.returnData(True, 'common.set_success')

    # 取消目录加密
    def closeHasPwd(self, site_id):
        info = thisdb.getSitesById(site_id)
        siteName = info['name']
        configFile = self.getHostConf(siteName)
        if os.path.exists(configFile):
            conf = yf.readFile(configFile)
            rep = r"\n\s*#AUTH_START(.|\n){1,200}#AUTH_END"
            conf = re.sub(rep, '', conf)
            yf.writeFile(configFile, conf)

        msg = yf.getInfo('清除网站[{1}]的密码认证!', (siteName,))
        yf.writeLog("网站管理", msg)
        yf.restartWeb()
        return yf.returnData(True, 'common.set_success')

    def getSecurity(self, site_id):
        info = thisdb.getSitesById(site_id)
        name = info['name']
        filename = self.getHostConf(name)
        conf = yf.readFile(filename)
        data = {}
        if conf.find('SECURITY-START') != -1:
            rep = "#SECURITY-START(\n|.){1,500}#SECURITY-END"
            tmp = re.search(rep, conf).group()
            data['fix'] = re.search(r"\(.+\)\$", tmp).group().replace('(', '').replace(')$', '').replace('|', ',')

            data['status'] = False
            data['none'] = False

            valid_referers = re.search(r"valid_referers\s+(.+);\n", tmp)
            valid_referers_none = re.search(r"valid_referers\s+none\s+blocked\s+(.+);\n", tmp)

            if valid_referers or valid_referers_none:
                data['status'] = True

            if valid_referers_none:
                domain_t = valid_referers_none.groups()[0].split()
                data['domains'] = ','.join(domain_t)
                data['none'] = True
            elif valid_referers:
                domain_t = valid_referers.groups()[0].split()
                data['domains'] = ','.join(domain_t)
                data['none'] = False
        else:
            data['fix'] = 'gif|jpg|jpeg|png|bmp|swf|js|css|ttf|woff2'
            domains = thisdb.getDomainBySiteId(site_id)
            tmp = []
            for domain in domains:
                tmp.append(domain['name'])
            data['domains'] = ','.join(tmp)
            data['status'] = False
            data['none'] = False
        return data

    def setSecurity(self, site_id, fix, domains, status, none=''):
        info = thisdb.getSitesById(site_id)
        name = info['name']
        if len(fix) < 2:
            return yf.returnData(False, 'site.py_msg_334625')

        fix_items = [x.strip() for x in str(fix).split(',') if x.strip()]
        if not fix_items or any(not _NGINX_EXT_RE.fullmatch(x) for x in fix_items):
            return yf.returnData(False, 'site.py_msg_334625')
        domain_items = [x.strip() for x in str(domains or '').split(',') if x.strip()]
        if any(not _NGINX_REFERER_ITEM_RE.fullmatch(x) for x in domain_items):
            return yf.returnData(False, 'site.py_msg_5a2b21')

        file = self.getHostConf(name)
        if os.path.exists(file):
            old_conf = yf.readFile(file)
            conf = old_conf
            if status == 'false':
                rep = r"\s{0,4}#SECURITY-START(\n|.){1,500}#SECURITY-END\n?"
                conf = re.sub(rep, '', conf)
                yf.writeLog('网站管理', '站点[' + name + ']已关闭防盗链设置!')
            else:
                rep = r"\s{0,4}#SECURITY-START(\n|.){1,500}#SECURITY-END\n?"
                conf = re.sub(rep, '', conf)

                valid_referers = ' '.join(domain_items)
                if none == 'true':
                    valid_referers = ('none blocked ' + valid_referers).strip()

                pre_path = self.setupPath + "/php/conf"
                re_path = r"include\s+" + pre_path + "/enable-php-"
                rconf = r'''#SECURITY-START 防盗链配置
    location ~ .*\.(%s)$
    {
        expires      30d;
        access_log /dev/null;
        valid_referers %s;
        if ($invalid_referer){
           return 404;
        }
    }
    #SECURITY-END
    include %s/enable-php-''' % ('|'.join(fix_items), valid_referers, pre_path)
                conf = re.sub(re_path, rconf, conf)
                yf.writeLog('网站管理', '站点[' + name + ']已开启防盗链!')
            yf.writeFile(file, conf)
            check_res = _check_web_config_if_installed()
            if check_res != True:
                yf.writeFile(file, old_conf)
                return yf.returnData(False, 'utils.py_msg_bba80d', None, check_res)
        yf.restartWeb()
        return yf.returnData(True, 'common.set_success')

    def getSitePhpVersion(self, siteName):
        conf = yf.readFile(self.getHostConf(siteName))
        # getHostConf 对非法站点名返回 ''，readFile 得到 False：以前直接 re.search(bool)
        # 会抛 TypeError（真机实测 /site/get_site_php_version 穿趈名 500）
        if not conf:
            return {'phpversion': '00'}
        rep = r"enable-php-(.*?)\.conf"
        find_php_cnf = re.search(rep, conf)

        def_pver = '00'
        if find_php_cnf:
            tmp = find_php_cnf.groups()
            def_pver = tmp[0]

        # `available=False` = 站点正用一个已经不存在的 PHP（二进制被删/包已卸载）——
        # 前端要把现状显示出来并提示尽快切走，而不是让用户对着下拉框发愣。
        return {'phpversion': def_pver, 'available': phpVersionAvailable(def_pver)}

    def httpToHttps(self, site_name):
        file = self.getHostConf(site_name)
        conf = yf.readFile(file)
        if not conf:
            return yf.returnData(False, 'utils.py_msg_56f152', None, site_name)

        if conf.find('ssl_certificate') == -1:
            return yf.returnData(False, 'site.py_msg_657ea7')
        to = "#error_page 404/404.html;\n\
    #HTTP_TO_HTTPS_START\n\
    set $isRedcert 1;\n\
    if ($server_port != 443) {\n\
        set $isRedcert 2;\n\
    }\n\
    if ($uri ~ /\\.well-known/) {\n\
        set $isRedcert 1;\n\
    }\n\
    if ($isRedcert != 1) {\n\
        rewrite ^(/.*)$ https://$host$1 permanent;\n\
    }\n\
    #HTTP_TO_HTTPS_END"
        conf = conf.replace('#error_page 404/404.html;', to)
        yf.writeFile(file, conf)

        yf.restartWeb()
        return yf.returnData(True, 'common.set_success')

    def closeToHttps(self, site_name):
        file = self.getHostConf(site_name)
        conf = yf.readFile(file)
        if not conf:
            return yf.returnData(False, 'utils.py_msg_56f152', None, site_name)
        rep = r"\n\s*#HTTP_TO_HTTPS_START(.|\n){1,300}#HTTP_TO_HTTPS_END"
        conf = re.sub(rep, '', conf)
        rep = r"\s+if.+server_port.+\n.+\n\s+\s*}"
        conf = re.sub(rep, '', conf)
        yf.writeFile(file, conf)

        yf.restartWeb()
        return yf.returnData(True, 'site.py_msg_88af13')

    def getIndex(self, site_id):
        info = thisdb.getSitesById(site_id)
        file = self.getHostConf(info['name'])
        conf = yf.readFile(file)
        rep = r"\s+index\s+(.+);"
        tmp = re.search(rep, conf).groups()
        return tmp[0].replace(' ', ',')

    def setIndex(self, site_id, index):
        if index.find('.') == -1:
            return yf.returnData(False, 'site.py_msg_ac9a59')

        index = index.replace(' ', '')
        index = index.replace(',,', ',')

        if len(index) < 3:
            return yf.returnData(False, 'site.py_msg_b36bbf')

        index_items = [x.strip() for x in index.split(',') if x.strip()]
        if not index_items or any((not _NGINX_EXT_RE.fullmatch(x)) or '..' in x for x in index_items):
            return yf.returnData(False, 'site.py_msg_ac9a59')

        info = thisdb.getSitesById(site_id)
        siteName = info['name']
        index_l = ' '.join(index_items)
        file = self.getHostConf(siteName)
        conf = yf.readFile(file)
        if conf:
            old_conf = conf
            rep = r"\s+index\s+.+;"
            conf = re.sub(rep, "\n\tindex " + index_l + ";", conf)
            yf.writeFile(file, conf)
            check_res = _check_web_config_if_installed()
            if check_res != True:
                yf.writeFile(file, old_conf)
                return yf.returnData(False, 'utils.py_msg_bba80d', None, check_res)

        yf.writeLog('网站管理', '站点[{1}]设置{2}成功', (siteName, index_l))
        return yf.returnData(True, 'common.set_success')

    def getLimitNet(self, site_id):
        info = thisdb.getSitesById(site_id)
        siteName = info['name']
        filename = self.getHostConf(siteName)
        # 站点总并发
        data = {}
        conf = yf.readFile(filename)
        try:
            rep = r"\s+limit_conn\s+perserver\s+([0-9]+);"
            tmp = re.search(rep, conf).groups()
            data['perserver'] = int(tmp[0])

            # IP并发限制
            rep = r"\s+limit_conn\s+perip\s+([0-9]+);"
            tmp = re.search(rep, conf).groups()
            data['perip'] = int(tmp[0])

            # 请求并发限制
            rep = r"\s+limit_rate\s+([0-9]+)\w+;"
            tmp = re.search(rep, conf).groups()
            data['limit_rate'] = int(tmp[0])
        except Exception as _e:
            data['perserver'] = 0
            data['perip'] = 0
            data['limit_rate'] = 0
        return data

    def setLimitNet(self, site_id, perserver, perip, limit_rate):
        p_server = str(perserver).strip()
        p_ip = str(perip).strip()
        p_rate = str(limit_rate).strip()
        if not (p_server.isdigit() and p_ip.isdigit() and p_rate.isdigit()):
            return yf.returnData(False, 'site.py_msg_5a2b21')

        str_perserver = 'limit_conn perserver ' + p_server + ';'
        str_perip = 'limit_conn perip ' + p_ip + ';'
        str_limit_rate = 'limit_rate ' + p_rate + 'k;'

        info = thisdb.getSitesById(site_id)
        siteName = info['name']

        filename = self.getHostConf(siteName)
        conf = yf.readFile(filename)
        if not conf:
            return yf.returnData(False, 'utils.py_msg_802376', None, siteName)
        old_conf = conf
        if(conf.find('limit_conn perserver') != -1):
            # 替换总并发
            rep = r"limit_conn\s+perserver\s+([0-9]+);"
            conf = re.sub(rep, str_perserver, conf)

            # 替换IP并发限制
            rep = r"limit_conn\s+perip\s+([0-9]+);"
            conf = re.sub(rep, str_perip, conf)

            # 替换请求流量限制
            rep = r"limit_rate\s+([0-9]+)\w+;"
            conf = re.sub(rep, str_limit_rate, conf)
        else:
            conf = conf.replace('#error_page 404/404.html;', "#error_page 404/404.html;\n    "+\
                                str_perserver+"\n    "+\
                                str_perip+"\n    "+\
                                str_limit_rate)

        yf.writeFile(filename, conf)
        check_res = _check_web_config_if_installed()
        if check_res != True:
            yf.writeFile(filename, old_conf)
            return yf.returnData(False, 'utils.py_msg_bba80d', None, check_res)
        yf.restartWeb()
        yf.writeLog('网站管理', '网站[{1}]流量限制已开启!', (siteName,))
        return yf.returnData(True, 'common.set_success')
        
    def closeLimitNet(self, site_id):
        info = thisdb.getSitesById(site_id)
        siteName = info['name']

        filename = self.getHostConf(siteName)
        conf = yf.readFile(filename)
        if not conf:
            return yf.returnData(False, 'utils.py_msg_802376', None, siteName)
        # 清理总并发
        rep = r"\s+limit_conn\s+perserver\s+([0-9]+);"
        conf = re.sub(rep, '', conf)

        # 清理IP并发限制
        rep = r"\s+limit_conn\s+perip\s+([0-9]+);"
        conf = re.sub(rep, '', conf)

        # 清理请求流量限制
        rep = r"\s+limit_rate\s+([0-9]+)\w+;"
        conf = re.sub(rep, '', conf)
        yf.writeFile(filename, conf)
        yf.restartWeb()
        yf.writeLog('网站管理', '网站[{1}]流量限制已关闭!', (siteName,))
        return yf.returnData(True, 'site.py_msg_70d8da')


    # 获取重定向配置
    def getRedirect(self, site_name):
        site_name = safeSiteName(site_name)
        if not site_name:
            return yf.returnData(False, 'site.py_msg_dbd9b9')
        redirect_file = self.getRedirectDataPath(site_name)
        if not os.path.exists(redirect_file):
            yf.makeDirs(self.getRedirectPath(site_name))
            return yf.returnData(True, "no exists!", {"result": [], "count": 0})

        content = yf.readFile(redirect_file)
        data = json.loads(content)

        for i in range(len(data)):
            redirect_dir = self.getRedirectPath(site_name)
            redirect_file = redirect_dir + '/' + data[i]['id'] + '.conf'
            if os.path.exists(redirect_file):
                data[i]['status'] = True
            else:
                data[i]['status'] = False
        return yf.returnData(True, "ok", {"result": data, "count": len(data)})

    def setRedirectStatus(self, site_name, redirect_id, status):
        site_name = safeSiteName(site_name)
        if status == '' or site_name == '' or redirect_id == '':
            return yf.returnData(False, 'site.py_msg_5a2b21')

        conf_file = "{}/{}/{}.conf".format(self.redirectPath, site_name, redirect_id)
        conf_txt = "{}/{}/{}.conf.txt".format(self.redirectPath, site_name, redirect_id)

        if status == '1':
            try:
                os.rename(conf_txt, conf_file)
            except Exception as _e:
                yf.writeFileLog('[site] 启用重定向配置失败: %s -> %s' % (conf_txt, _e))
        else:
            try:
                os.rename(conf_file, conf_txt)
            except Exception as _e:
                yf.writeFileLog('[site] 停用重定向配置失败: %s -> %s' % (conf_file, _e))

        yf.restartWeb()
        return yf.returnData(True, "OK")

    # 操作 重定向配置
    def operateRedirectConf(self, siteName, method='start'):
        vhost_file = self.getHostConf(siteName)
        content = yf.readFile(vhost_file)

        cnf_301 = '''#301-START
    include %s/*.conf;
    #301-END''' % (self.getRedirectPath(siteName,))

        cnf_301_source = '#301-START'
        # print('operateRedirectConf', content.find('#301-END'))
        if content.find('#301-END') != -1:
            if method == 'stop':
                rep = '#301-START(\n|.){1,500}#301-END'
                content = re.sub(rep, '#301-START', content)
        else:
            if method == 'start':
                content = re.sub(cnf_301_source, cnf_301, content)

        yf.writeFile(vhost_file, content)

    # get redirect status
    def setRedirect(self, site_name, site_from, to, type, r_type, keep_path):
        site_name = safeSiteName(site_name)
        site_from = str(site_from or '').strip()
        to = str(to or '').strip()
        if site_name == '' or site_from == '' or to == '' or type == '' or r_type == '':
            return yf.returnData(False, 'site.py_msg_5a2b21')

        if not _is_safe_nginx_url(to):
            return yf.returnData(False, 'site.py_msg_708dcd')
        if not _NGINX_PATH_RE.fullmatch(site_from):
            return yf.returnData(False, 'site.py_msg_5a2b21')

        redirect_file = self.getRedirectDataPath(site_name)
        content = yf.readFile(redirect_file) if os.path.exists(redirect_file) else ""
        data = json.loads(content) if content != "" else []

        _r_type = 0 if r_type == "301" else 1
        _type_code = 0 if type == "path" else 1
        _keep_path = 1 if keep_path == "1" else 0

        # check if domain exists in site
        if _type_code == 1:
            domain_list = yf.M('domain').where("name=?", (site_name,)).field('id,pid,name,port,add_time').select()
            # 站点不存在时 domain_list 为空：旧代码直接取 [0] 会 IndexError -> 500
            if not domain_list:
                return yf.returnData(False, 'site.py_msg_66c149')
            site_domain_lists = yf.M('domain').where("pid=?", (domain_list[0]['pid'],)).field('name').select()
            found = False
            for item in site_domain_lists:
                if item['name'] == site_from:
                    found = True
                    break
            if found == False:
                return yf.returnData(False, 'site.py_msg_66c149')

        file_content = ""
        # path
        if _type_code == 0:
            redirect_type = "permanent" if _r_type == 0 else "redirect"
            if not site_from.startswith("/"):
                site_from = "/{}".format(site_from)
            if _keep_path == 1:
                to = "{}$1".format(to)
                site_from = "{}(.*)".format(site_from)
            file_content = "rewrite ^{} {} {};".format(site_from, to, redirect_type)
        # domain
        else:
            if _keep_path == 1:
                _to = "{}$request_uri".format(to)

            redirect_type = "301" if _r_type == 0 else "302"
            _if = "if ($host ~ '^{}')".format(site_from)
            _return = "return {} {}; ".format(redirect_type, to)
            file_content = _if + "{\r\n    " + _return + "\r\n}"

        _id = yf.md5("{}+{}".format(file_content, site_name))

        # 防止规则重复
        for item in data:
            if item["r_from"] == site_from:
                return yf.returnData(False, 'site.py_msg_c57849')

        # write data json file
        data.append({"r_from": site_from, "type": _type_code, "r_type": _type_code,"r_to": to, 'keep_path': _keep_path, 'id': _id})
        yf.writeFile(redirect_file, json.dumps(data))
        yf.writeFile("{}/{}.conf".format(self.getRedirectPath(site_name), _id), file_content)

        self.operateRedirectConf(site_name, 'start')
        yf.restartWeb()
        return yf.returnData(True, 'common.set_success')

    def getRedirectConf(self, site_name, redirect_id):
        site_name = safeSiteName(site_name)
        redirect_id = safeSiteName(redirect_id)
        if redirect_id == '' or site_name == '':
            return yf.returnData(False, 'site.py_msg_5a2b21')

        path = self.getRedirectPath(site_name)
        conf = "{}/{}.conf".format(path, redirect_id)
        if not os.path.realpath(conf).startswith(os.path.realpath(path) + os.sep):
            return yf.returnData(False, 'site.py_msg_5a2b21')
        data = yf.readFile(conf)
        if data == False:
            return yf.returnData(False, 'site.py_msg_0c62e8')
        return yf.returnData(True, "ok", {"result": data})

        # 删除指定重定向
    def delRedirect(self,siteName, rid):
        siteName = safeSiteName(siteName)
        rid = safeSiteName(rid)
        if rid == '' or siteName == '':
            return yf.returnData(False, 'site.py_msg_5a2b21')

        try:
            data_path = self.getRedirectDataPath(siteName)
            data_content = yf.readFile(data_path) if os.path.exists(data_path) else ""
            data = json.loads(data_content) if data_content != "" else []
            for item in data:
                if item["id"] == rid:
                    data.remove(item)
                    break
            # write database
            yf.writeFile(data_path, json.dumps(data))
            # data is empty ,should stop
            if len(data) == 0:
                self.operateRedirectConf(siteName, 'stop')
            # remove conf file
            r_dir = self.getRedirectPath(siteName)
            target_conf = "{}/{}.conf".format(r_dir, rid)
            if not os.path.realpath(target_conf).startswith(os.path.realpath(r_dir) + os.sep):
                return yf.returnData(False, 'site.py_msg_5a2b21')
            if os.path.exists(target_conf):
                try:
                    os.remove(target_conf)
                except Exception as _e:
                    _log.debug('[site] 删除目标配置失败: %s -> %s', target_conf, _e)
        except Exception as e:
            return yf.returnData(False, 'utils.py_msg_90d0f2', None, str(e))
        # 删掉规则必须 reload，否则 nginx 还拿着旧配置继续做 301（表面看像没删掉）
        yf.restartWeb()
        return yf.returnData(True, 'common.del_success')

    # 读取 网站 反向代理列表
    def getProxyList(self, site_name):
        site_name = safeSiteName(site_name)
        if not site_name:
            return yf.returnData(False, 'site.py_msg_dbd9b9')
        data_path = self.getProxyDataPath(site_name)

        if not os.path.exists(data_path):
            os.makedirs("{}/{}".format(self.proxyPath, site_name), exist_ok=True)
            return yf.returnData(True, "", {"result": [], "count": 0})

        content = yf.readFile(data_path)
        data = json.loads(content)
        tmp = []
        for proxy in data:
            proxy_dir = "{}/{}".format(self.proxyPath, site_name)
            proxy_dir_file = proxy_dir + '/' + proxy['id'] + '.conf'
            if os.path.exists(proxy_dir_file):
                proxy['status'] = True
            else:
                proxy['status'] = False
            tmp.append(proxy)
        return yf.returnData(True, "ok", {"result": data, "count": len(data)})

    # 操作 反向代理配置
    def operateProxyConf(self, site_name, method='start'):
        vhost_file = self.getHostConf(site_name)
        content = yf.readFile(vhost_file)

        proxy_cnf = '''#PROXY-START
    include %s/*.conf;
    #PROXY-END''' % (self.getProxyPath(site_name))

        proxy_cnf_source = '#PROXY-START'

        if content.find('#PROXY-END') != -1:
            if method == 'stop':
                rep = '#PROXY-START(\n|.){1,500}#PROXY-END'
                content = re.sub(rep, '#PROXY-START', content)
        else:
            if method == 'start':
                content = re.sub(proxy_cnf_source, proxy_cnf, content)

        yf.writeFile(vhost_file, content)

    # 自动检查并修复 proxy_cache_path 配置
    def checkAndAddProxyCachePath(self):
        nginx_conf_file = yf.getServerDir() + '/openresty/nginx/conf/nginx.conf'
        if not os.path.exists(nginx_conf_file):
            return
        
        content = yf.readFile(nginx_conf_file)
        if not content:
            return
            
        # 1. 物理目录准备
        cache_dir = yf.getServerDir() + '/openresty/nginx/yf_cache_dir'
        if not os.path.exists(cache_dir):
            os.makedirs(cache_dir, exist_ok=True)
            if not yf.isAppleSystem() and os.name != 'nt':
                try:
                    yf.execShell(f"chown -R www:www {cache_dir}")
                except Exception as _e:
                    _log.debug('[site] 设置缓存目录属主失败: %s', _e)
                    
        # 2. 清理 nginx.conf 中所有旧的或错误的 yf_cache 定义（包括之前错误注入的）
        # 匹配所有形如 proxy_cache_path ... keys_zone=yf_cache:... ; 的行
        content = re.sub(r'^[ \t]*proxy_cache_path[^;]+keys_zone=yf_cache:[^;]+;\n?', '', content, flags=re.MULTILINE)
        
        # 匹配所有使用了 yf_cache_dir 的行（防止之前替换留下的重复路径）
        content = re.sub(r'^[ \t]*proxy_cache_path[ \t]+[^\s]*yf_cache_dir[^;]+;\n?', '', content, flags=re.MULTILINE)

        # 3. 在 http { 下方（以 include mime.types 为锚点）插入唯一的、正确的配置
        add_str = f"\n\tproxy_cache_path {cache_dir} levels=1:2 keys_zone=yf_cache:512m inactive=1d max_size=10g;\n"
        if re.search(r'include\s+mime\.types;', content):
            content = re.sub(r'(include\s+mime\.types;)', add_str + r'\t\1', content, count=1)
            yf.writeFile(nginx_conf_file, content)
            yf.restartWeb()

    # 设置 网站 反向代理列表
    def setProxy(self, site_name, site_from, to, host, name, open_proxy, open_cors, open_http3,open_cache, cache_time, proxy_id):
        from urllib.parse import urlparse
        site_name = safeSiteName(site_name)
        proxy_id = safeSiteName(proxy_id)
        site_from = str(site_from or '').strip()
        to = str(to or '').strip()
        host = str(host or '').strip()
        cache_time = str(cache_time if cache_time is not None else '1').strip() or '1'
        if  site_name == "" or site_from == "" or to == "" or host == "" or name == "":
            return yf.returnData(False, 'site.py_msg_d2a11d')

        if not _is_safe_nginx_url(to):
            return yf.returnData(False, 'site.py_msg_2d613e')
        if not _NGINX_PATH_RE.fullmatch(site_from) or not _NGINX_HOST_RE.fullmatch(host):
            return yf.returnData(False, 'site.py_msg_d2a11d')
        if open_cache == 'on' and not cache_time.isdigit():
            return yf.returnData(False, 'site.py_msg_d2a11d')

        proxy_site_path = self.getProxyDataPath(site_name)
        data_content = yf.readFile(proxy_site_path) if os.path.exists(proxy_site_path) else ""
        data = json.loads(data_content) if data_content != "" else []

        proxy_action = 'add'
        if proxy_id == "":
            proxy_id = yf.md5("{}".format(name))
        else:
            proxy_action = 'edit'

        if proxy_action == "add":
            for item in data:
                if item["name"] == name:
                    return yf.returnData(False, 'site.py_msg_a287a7')
                if item["from"] == site_from:
                    return yf.returnData(False, 'site.py_msg_9b1108')

        if open_cache == 'on':
            self.checkAndAddProxyCachePath()

        tpl = "#PROXY-START\n\
location  {from} {\n\
    #add_header X-Cache $upstream_cache_status;    #缓存状态，用于调试 \n\
    {cors}\n\
    proxy_pass {to};\n\
    # 1. 核心透传头，确保后端获取真实域名和 IP \n\
    proxy_set_header Host {host};\n\
    proxy_ssl_server_name on;\n\
    proxy_set_header X-Real-IP $remote_addr;\n\
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n\
    proxy_set_header REMOTE-HOST $remote_addr;\n\
    # 2.完美兼容WebSocket 和普通HTTP协议  \n\
    proxy_http_version 1.1;\n\
    proxy_set_header Upgrade $http_upgrade;\n\
    proxy_set_header Connection $http_upgrade;\n\
    # 3. 完整的标准 Web 代理透传头\n\
    proxy_set_header User-Agent $http_user_agent;\n\
    proxy_set_header X-Forwarded-Proto $scheme;\n\
    proxy_set_header X-Forwarded-Host $http_host;\n\
    proxy_set_header X-Forwarded-Port $server_port;\n\
    \n\
    # 4. 生产环境大坑防御（网盘大文件上传、长连接超时、流式AI响应）\n\
    client_max_body_size 0;        # 取消上传大小限制（防止413错误）\n\
    proxy_buffering off;           # 关闭缓冲区（支持AI打字机效果、实时进度条）\n\
    proxy_connect_timeout 75s;     # 连接超时\n\
    proxy_read_timeout 3600s;      # 读取超时延长至1小时（防止大文件或长连接断开）\n\
    {proxy_cache}\n\
    {http3}\n\
    {hsts}\n\
}\n\
# PROXY-END"

        tpl_proxy_cache = "\n\
    # 默认跳过缓存（非静态资源）\n\
    set $bypass_cache 1;\n\
    # 匹配静态资源，不跳过缓存，且设定 expires\n\
    if ( $uri ~* \\.(gif|png|jpg|jpeg|css|js|svg|ttf|woff|woff2|ico|webp)$ )\n\
    {\n\
        set $bypass_cache 0;\n\
        expires {cache_time}m;\n\
    }\n\
    proxy_ignore_headers Set-Cookie Cache-Control expires;\n\
    proxy_cache yf_cache;\n\
    proxy_cache_key \"$host$uri$is_args$args\";\n\
    proxy_cache_valid 200 304 301 302 {cache_time}m;\n\
    proxy_no_cache $bypass_cache;\n\
    proxy_cache_bypass $bypass_cache;\n"
        tpl_proxy_nocache_bak = "\n\
    set $static_files_app 0; \n\
    if ( $uri ~* \\.(gif|png|jpg|jpeg|css|js|svg|ttf|woff|woff2)$ )\n\
    {\n\
        set $static_files_app 1;\n\
        expires 12h;\n\
    }\n\
    if ( $static_files_app = 0 )\n\
    {\n\
        add_header Cache-Control no-cache;\n\
    }\n\
"

        tpl_proxy_nocache = "\n\
    # add_header Cache-Control no-cache;\n\
"
        tpl_proxy_cors = "\n\
    # 隐藏后端可能返回的跨域头，防止重复冲突\n\
    proxy_hide_header Access-Control-Allow-Origin;\n\
    proxy_hide_header Access-Control-Allow-Methods;\n\
    proxy_hide_header Access-Control-Allow-Headers;\n\
    # 统一由 Nginx 写入跨域头\n\
    add_header Access-Control-Allow-Origin * always;\n\
    add_header Access-Control-Allow-Headers * always;\n\
    add_header Access-Control-Allow-Methods 'GET, POST, OPTIONS' always;\n\
    if ($request_method = 'OPTIONS') {\n\
        add_header Access-Control-Allow-Origin * always;\n\
        add_header Access-Control-Allow-Headers * always;\n\
        add_header Access-Control-Allow-Methods 'GET, POST, OPTIONS' always;\n\
        return 204;\n\
    }\n"

        tpl_proxy_http3 = "\n\
    add_header Alt-Svc 'h3=\":443\";ma=86400' always;\n\
"

        # replace
        if site_from[0] != '/':
            site_from = '/' + site_from
        tpl = tpl.replace("{from}", site_from, 999)
        tpl = tpl.replace("{to}", to)
        tpl = tpl.replace("{host}", host, 999)
        tpl = tpl.replace("{cache_time}", cache_time, 999)

        if open_cache == 'on':
            tpl_proxy_cache = tpl_proxy_cache.replace("{cache_time}", cache_time, 999)
            tpl = tpl.replace("{proxy_cache}", tpl_proxy_cache, 999)
        else:
            tpl = tpl.replace("{proxy_cache}", tpl_proxy_nocache, 999)

        if open_cors == 'on':
            tpl = tpl.replace("{cors}", tpl_proxy_cors, 999)
        else:
            tpl = tpl.replace("{cors}", '', 999)

        if open_http3 == 'on':
            tpl = tpl.replace("{http3}", tpl_proxy_http3, 999)
        else:
            tpl = tpl.replace("{http3}", '', 999)

        # 只要开启了跨域或HTTP/3（会导致当前 location 产生 add_header），就需要补齐被覆盖的 HSTS 安全头
        hsts_header = ""
        if open_cors == 'on' or open_http3 == 'on':
            try:
                vhost_file = self.getHostConf(site_name)
                if os.path.exists(vhost_file):
                    vhost_content = yf.readFile(vhost_file)
                    if vhost_content and "Strict-Transport-Security" in vhost_content:
                        hsts_header = "\n    add_header Strict-Transport-Security \"max-age=31536000; includeSubDomains; preload\" always;"
            except Exception as _e:
                _log.debug('[site] 读取 HSTS 配置失败: %s', _e)
        tpl = tpl.replace("{hsts}", hsts_header, 999)


        conf_proxy = "{}/{}.conf".format(self.getProxyPath(site_name), proxy_id)
        conf_bk = "{}/{}.conf.txt".format(self.getProxyPath(site_name), proxy_id)
        
        # Read old config if it exists
        old_config = ""
        old_is_txt = False
        if os.path.exists(conf_proxy):
            old_config = yf.readFile(conf_proxy)
        elif os.path.exists(conf_bk):
            old_config = yf.readFile(conf_bk)
            old_is_txt = True
            
        yf.writeFile(conf_proxy, tpl)
        if os.path.exists(conf_bk):
            os.remove(conf_bk)

        # 在校验之前，必须确保 vhost 已经包含了 include 指令，否则校验不到新添加的文件！
        was_stopped = False
        vhost_content = yf.readFile(self.getHostConf(site_name))
        if vhost_content and vhost_content.find('#PROXY-END') == -1:
            was_stopped = True
            self.operateProxyConf(site_name, 'start')

        rule_test = yf.checkWebConfig()
        if rule_test != True:
            if was_stopped:
                self.operateProxyConf(site_name, 'stop')
            # Restore old config
            if old_config != "":
                if old_is_txt:
                    yf.writeFile(conf_bk, old_config)
                    if os.path.exists(conf_proxy):
                        os.remove(conf_proxy)
                else:
                    yf.writeFile(conf_proxy, old_config)
            else:
                if os.path.exists(conf_proxy):
                    os.remove(conf_proxy)
            return yf.returnData(False, 'utils.py_msg_0f08e9', None, rule_test)

        if proxy_action == "add":
            # 添加代理
            proxy_id = yf.md5("{}".format(name))
            for item in data:
                if item["name"] == name:
                    return yf.returnData(False, 'site.py_msg_29f373')
                if item["from"] == site_from:
                    return yf.returnData(False, 'site.py_msg_e02609')
            data.append({
                "name": name,
                "from": site_from,
                "to": to,
                "host": host,
                "open_cache": open_cache,
                "cache_time": cache_time,
                "open_proxy": open_proxy,
                "open_cors": open_cors,
                "open_http3": open_http3,
                "id": proxy_id,
            })
        else:
            # 修改代理
            dindex = -1
            for x in range(len(data)):
                if data[x]["id"] == proxy_id:
                    dindex = x
                    break
            if dindex < 0:
                return yf.returnData(False, 'site.py_msg_3b1e7a')
            data[dindex]['from'] = site_from
            data[dindex]['to'] = to
            data[dindex]['host'] = host
            data[dindex]['open_cache'] = open_cache
            data[dindex]['cache_time'] = cache_time
            data[dindex]['open_proxy'] = open_proxy
            data[dindex]['open_cors'] = open_cors
            data[dindex]['open_http3'] = open_http3

        if open_proxy != 'on':
            os.rename(conf_proxy, conf_bk)

        yf.writeFile(proxy_site_path, json.dumps(data))
        self.operateProxyConf(site_name, 'start')
        yf.restartWeb()
        return yf.returnData(True, "ok", {"hash": proxy_id})

    def setProxyStatus(self, site_name, proxy_id, status):
        site_name = safeSiteName(site_name)
        proxy_id = safeSiteName(proxy_id)
        if status == '' or site_name == '' or proxy_id == '':
            return yf.returnData(False, 'site.py_msg_5a2b21')

        conf_file = "{}/{}/{}.conf".format(self.proxyPath, site_name, proxy_id)
        conf_txt = "{}/{}/{}.conf.txt".format(self.proxyPath, site_name, proxy_id)

        if status == '1':
            try:
                os.rename(conf_txt, conf_file)
            except Exception as _e:
                yf.writeFileLog('[site] 启用反向代理配置失败: %s -> %s' % (conf_txt, _e))
        else:
            try:
                os.rename(conf_file, conf_txt)
            except Exception as _e:
                yf.writeFileLog('[site] 停用反向代理配置失败: %s -> %s' % (conf_file, _e))

        rule_test = yf.checkWebConfig()
        if rule_test != True:
            # Revert the rename
            if status == '1':
                try: os.rename(conf_file, conf_txt)
                except Exception as _e: yf.writeFileLog('[site] nginx 校验失败回退（停用）失败: %s' % _e)
            else:
                try: os.rename(conf_txt, conf_file)
                except Exception as _e: yf.writeFileLog('[site] nginx 校验失败回退（启用）失败: %s' % _e)
            return yf.returnData(False, 'utils.py_msg_8dc310', None, rule_test)

        proxy_site_path = self.getProxyDataPath(site_name)
        data_content = yf.readFile(proxy_site_path) if os.path.exists(proxy_site_path) else ""
        data = json.loads(data_content) if data_content != "" else []
        for x in range(len(data)):
            if data[x]["id"] == proxy_id:
                data[x]["open_proxy"] = "on" if status == '1' else "off"
                break
        yf.writeFile(proxy_site_path, json.dumps(data))

        yf.restartWeb()
        return yf.returnData(True, "OK")


    def closeProxyAll(self, site_name):
        self.close_proxy = []
        proxy_path = self.getProxyDataPath(site_name)
        if os.path.exists(proxy_path):
            content = yf.readFile(proxy_path)
            data = json.loads(content)
            for proxy in data:
                proxy_dir = "{}/{}".format(self.proxyPath, site_name)
                proxy_conf = proxy_dir + '/' + proxy['id'] + '.conf'
                proxy_txt = "{}/{}/{}.conf.txt".format(self.proxyPath, site_name, proxy['id'])
                if os.path.exists(proxy_conf):
                    self.close_proxy.append(proxy['id'])
                    try:
                        os.rename(proxy_conf, proxy_txt)
                    except Exception as _e:
                        yf.writeFileLog('[site] 关闭代理配置失败: %s -> %s' % (proxy_conf, _e))
            yf.restartWeb()
        return True

    def openProxyByOpen(self, site_name):
        for proxy_id in self.close_proxy:
            proxy_dir = "{}/{}".format(self.proxyPath, site_name)
            proxy_conf = proxy_dir + '/' + proxy_id + '.conf'
            proxy_txt = "{}/{}/{}.conf.txt".format(self.proxyPath, site_name, proxy_id)
            if os.path.exists(proxy_txt):
                try:
                    os.rename(proxy_txt, proxy_conf)
                except Exception as _e:
                    yf.writeFileLog('[site] 恢复代理配置失败: %s -> %s' % (proxy_txt, _e))

        if len(self.close_proxy) > 0:
            yf.restartWeb()
            self.close_proxy = []
        return True

    def closeRedirectAll(self, site_name):
        self.close_redirect = []
        redirect_path = self.getRedirectDataPath(site_name)
        if os.path.exists(redirect_path):
            content = yf.readFile(redirect_path)
            data = json.loads(content)
            for redirect_data in data:
                redirect_dir = "{}/{}".format(self.redirectPath, site_name)
                redirect_conf = redirect_dir + '/' + redirect_data['id'] + '.conf'
                redirect_txt = "{}/{}/{}.conf.txt".format(self.redirectPath, site_name, redirect_data['id'])
                if os.path.exists(redirect_conf):
                    self.close_redirect.append(redirect_data['id'])
                    try:
                        os.rename(redirect_conf, redirect_txt)
                    except Exception as _e:
                        yf.writeFileLog('[site] 关闭重定向配置失败: %s -> %s' % (redirect_conf, _e))
            yf.restartWeb()

    def openRedirectByOpen(self, site_name):
        for redirect_id in self.close_redirect:
            redirect_dir = "{}/{}".format(self.redirectPath, site_name)
            redirect_conf = redirect_dir + '/' + redirect_id + '.conf'
            redirect_txt = "{}/{}/{}.conf.txt".format(self.redirectPath, site_name, redirect_id)
            if os.path.exists(redirect_txt):
                try:
                    os.rename(redirect_txt, redirect_conf)
                except Exception as _e:
                    yf.writeFileLog('[site] 恢复重定向配置失败: %s -> %s' % (redirect_txt, _e))

        if len(self.close_redirect) > 0:
            yf.restartWeb()
            self.close_redirect = []
        return True

    def saveRedirectConf(self, site_name, redirect_id, config):
        site_name = safeSiteName(site_name)
        redirect_id = safeSiteName(redirect_id)
        if redirect_id == '' or site_name == '':
            return yf.returnData(False, 'site.py_msg_5a2b21')

        r_dir = os.path.join(self.redirectPath, site_name)
        conf_path = "{}/{}/{}.conf".format(self.redirectPath, site_name, redirect_id)
        if not os.path.realpath(conf_path).startswith(os.path.realpath(r_dir) + os.sep):
            return yf.returnData(False, 'site.py_msg_5a2b21')

        _old_config = yf.readFile(conf_path)
        if _old_config == False:
            return yf.returnData(False, 'site.py_msg_af1106')

        yf.writeFile(conf_path, config)
        rule_test = yf.checkWebConfig()
        if rule_test != True:
            yf.writeFile(conf_path, _old_config)
            return yf.returnData(False, 'utils.py_msg_bba80d', None, rule_test)

        self.operateRedirectConf(site_name, 'start')
        yf.restartWeb()
        return yf.returnData(True, "ok")


    def getProxyConf(self, site_name, proxy_id):
        site_name = safeSiteName(site_name)
        proxy_id = safeSiteName(proxy_id)
        if proxy_id == '' or site_name == '':
            return yf.returnData(False, 'site.py_msg_5a2b21')

        conf_file = "{}/{}/{}.conf".format(self.proxyPath, site_name, proxy_id)
        if not os.path.exists(conf_file):
            conf_file = "{}/{}/{}.conf.txt".format(self.proxyPath, site_name, proxy_id)

        if not os.path.exists(conf_file):
            return yf.returnData(False, 'site.py_msg_0c62e8')

        data = yf.readFile(conf_file)
        return yf.returnData(True, "ok", {"result": data})

    def saveProxyConf(self, site_name, proxy_id, config):
        
        site_name = safeSiteName(site_name)
        proxy_id = safeSiteName(proxy_id)
        if proxy_id == '' or site_name == '':
            return yf.returnData(False, 'site.py_msg_5a2b21')

        proxy_file = "{}/{}/{}.conf".format(self.proxyPath, site_name, proxy_id)
        yf.backFile(proxy_file)
        yf.writeFile(proxy_file, config)
        rule_test = yf.checkWebConfig()
        if rule_test != True:
            yf.restoreFile(proxy_file)
            yf.removeBackFile(proxy_file)
            return yf.returnData(False, 'utils.py_msg_bba80d', None, rule_test)

        yf.removeBackFile(proxy_file)
        self.operateProxyConf(site_name, 'start')
        yf.restartWeb()
        return yf.returnData(True, "ok")

    def delProxy(self, site_name, proxy_id):
        site_name = safeSiteName(site_name)
        proxy_id = safeSiteName(proxy_id)
        if proxy_id == '' or site_name == '':
            return yf.returnData(False, 'site.py_msg_5a2b21')

        try:
            data_path = self.getProxyDataPath(site_name)
            data_content = yf.readFile(data_path) if os.path.exists(data_path) else ""
            data = json.loads(data_content) if data_content != "" else []
            for item in data:
                if item["id"] == proxy_id:
                    data.remove(item)
                    break
            # write database
            yf.writeFile(data_path, json.dumps(data))

            # data is empty,should stop
            if len(data) == 0:
                self.operateProxyConf(site_name, 'stop')
            # remove conf file（不再拼 shell：proxy_id 来自请求，
            # `123; touch /tmp/x` 这类值能在 root 下执行任意命令）
            proxy_dir = self.getProxyPath(site_name)
            for suffix in ('.conf', '.conf.txt', '.conf_bak'):
                target = proxy_dir + '/' + proxy_id + suffix
                if os.path.exists(target):
                    try:
                        os.remove(target)
                    except Exception as _e:
                        yf.writeFileLog('[site] 删除代理配置失败: %s -> %s' % (target, _e))
        except Exception as _e:
            return yf.returnData(False, 'site.py_msg_4adab3')

        yf.restartWeb()
        return yf.returnData(True, 'site.py_msg_c54ec6')

    # 是否跳转到https
    def isToHttps(self, site_name):
        file = self.getHostConf(site_name)
        conf = yf.readFile(file)
        if conf:
            if conf.find('$server_port !~ 443') != -1:
                return True
        return False

    def getSsl(self, site_name, ssl_type):
        file = self.getHostConf(site_name)
        content = yf.readFile(file)
        # 站点不存在/名字非法时 readFile 返回 False，继续 find 会 500
        if not content:
            return yf.returnData(False, 'utils.py_msg_802376', None, site_name)

        key_text = 'ssl_certificate'
        status = True
        stype = 0
        if content.find(key_text) == -1:
            status = False
            stype = -1

        to_https = self.isToHttps(site_name)

        site_info = thisdb.getSitesByName(site_name)
        if not site_info:
            return yf.returnData(False, 'utils.py_msg_802376', None, site_name)
        domains = thisdb.getDomainBySiteId(site_info['id'])

        path = self.sslDir + '/' + site_name
        if ssl_type == 'lets':
            csr_path = self.sslLetsDir + '/' + site_name + '/fullchain.pem' # Let生成证书路径
            key_path = self.sslLetsDir + '/' + site_name + '/privkey.pem'   # Let密钥文件路径
        elif ssl_type == 'acme':
            csr_path = path + '/fullchain.pem' 
            key_path = path + '/privkey.pem'
            # acme_dir = yf.getAcmeDomainDir(site_name)
            # csr_path = acme_dir + '/fullchain.cer'            # ACME生成证书路径
            # key_path = acme_dir + '/' + site_name + '.key'    # ACME密钥文件路径
        else:
            csr_path = path + '/fullchain.pem'                              # 生成证书路径
            key_path = path + '/privkey.pem'                                # 密钥文件路径
            # 若默认路径不存在，但 Nginx 配置中指定了实际证书与私钥路径，则动态适配提取
            if not os.path.exists(csr_path) and content:
                cert_match = re.search(r"ssl_certificate\s+([^;\s]+);", content)
                if cert_match and os.path.exists(cert_match.group(1).strip()):
                    csr_path = cert_match.group(1).strip()
            if not os.path.exists(key_path) and content:
                key_match = re.search(r"ssl_certificate_key\s+([^;\s]+);", content)
                if key_match and os.path.exists(key_match.group(1).strip()):
                    key_path = key_match.group(1).strip()

        key = ''
        if os.path.exists(key_path):
            key = yf.readFile(key_path)

        csr = ''
        if os.path.exists(csr_path):
            csr = yf.readFile(csr_path)

        cert_data = yf.getCertName(csr_path)
        # print(csr_path,cert_data)
        data = {
            'status': status,
            'domain': domains,
            'key': key,
            'csr': csr,
            'type': stype,
            'httpTohttps': to_https,
            'cert_data': cert_data,
        }
        return yf.returnData(True, 'OK', data)

    def saveCert(self, site_name, keyPath, certPath):
        try:
            certInfo = yf.getCertName(certPath)
            if not certInfo:
                return yf.returnData(False, 'site.py_msg_27dc73')
            vpath = self.sslDir + '/' + site_name
            os.makedirs(vpath, exist_ok=True)
            yf.writeFile(vpath + '/privkey.pem', yf.readFile(keyPath))
            yf.writeFile(vpath + '/fullchain.pem', yf.readFile(certPath))
            yf.writeFile(vpath + '/info.json', json.dumps(certInfo))
            return yf.returnData(True, 'site.py_msg_8cd5e1')
        except Exception as e:
            return yf.returnData(False, 'site.py_msg_0d6f7e')

    def getCertList(self):
        try:
            vpath = self.sslDir
            os.makedirs(vpath, exist_ok=True)
            data = []
            for d in os.listdir(vpath):

                # keyPath = self.sslDir + siteName + '/privkey.pem'
                # certPath = self.sslDir + siteName + '/fullchain.pem'

                keyPath = vpath + '/' + d + '/privkey.pem'
                certPath = vpath + '/' + d + '/fullchain.pem'
                if os.path.exists(keyPath) and os.path.exists(certPath):
                    self.saveCert(d, keyPath, certPath)

                mpath = vpath + '/' + d + '/info.json'
                if not os.path.exists(mpath):
                    continue

                tmp = yf.readFile(mpath)
                if not tmp:
                    continue
                tmp1 = json.loads(tmp)
                data.append(tmp1)
            return yf.returnData(True, 'OK', data)
        except Exception as _e:
            return yf.returnData(True, 'OK', [])


    def setPhpVersion(self, siteName, version):
        siteName = safeSiteName(siteName)
        version = str(version or '').strip()
        if not siteName:
            return yf.returnData(False, 'site.py_msg_dbd9b9')
        # 版本标识必须**既在白名单里、又是真的装了**：旧实现只校验
        # `^[0-9]{2,3}$`，而下拉里分明列着 `apt8.3`/`yum83`，选中它们一律报
        # 「指定PHP版本未安装!」；后半句的 conf 存在性也挡不住「PHP 已卸载但
        # 模板还残留」的死版本。
        if not PHP_SITE_VERSION_RE.match(version):
            return yf.returnData(False, 'site.py_msg_b8a2ef')

        # nginx
        file = self.getHostConf(siteName)
        conf = yf.readFile(file)
        if not conf:
            return yf.returnData(False, 'utils.py_msg_802376', None, siteName)
        rep = r"enable-php-(.*?)\.conf"
        find_php = re.search(rep, conf)
        if not find_php:
            return yf.returnData(False, 'utils.py_msg_802376', None, siteName)

        # 目标就是当前版本：**不重写配置**，也不因「该版本已不可用」而报错。
        # 站点正靠已启动的 FPM 跑着，用户很可能只是点开弹窗看了看就点确认；
        # 在这里报错只会让人以为「改不了」（真机上 8.0 的 CLI 二进制已坏但站点仍在跑）。
        if find_php.group(1) == version:
            return yf.returnData(True, yf.getInfo('成功切换网站[{1}]的PHP版本为PHP-{2}',
                                                (siteName, version)))

        if not phpVersionAvailable(version):
            return yf.returnData(False, 'site.py_msg_b8a2ef')
        if not os.path.exists(self.setupPath + '/php/conf/enable-php-' + version
                              + '.conf'):
            return yf.returnData(False, 'site.py_msg_b8a2ef')

        old_conf = conf
        conf = conf.replace(find_php.group(), 'enable-php-' + version + '.conf')
        yf.writeFile(file, conf)

        # 切换后必须过 nginx -t，否则回滚
        isError = yf.checkWebConfig()
        if isError != True:
            yf.writeFile(file, old_conf)
            yf.checkWebConfig()
            return yf.returnData(False, 'site.py_msg_error_output', None, str(isError).replace("\n", '<br>'))

        msg = yf.getInfo('成功切换网站[{1}]的PHP版本为PHP-{2}', (siteName, version))
        yf.writeLog("网站管理", msg)
        yf.restartWeb()
        return yf.returnData(True, msg)


    def setDefaultSite(self, name):
        # 清理旧的
        default_site = thisdb.getOption('default_site', default='')
        if default_site:
            path = self.getHostConf(default_site)
            if os.path.exists(path):
                conf = yf.readFile(path)
                rep = r"listen\s+443\s+quic\s*reuseport default_server"
                conf = re.sub(rep, 'listen 443 quic reuseport;', conf, 1)
                rep = r"listen\s+\[\:\:\]\:443\s+quic\s*reuseport\s*default_server;"
                conf = re.sub(rep, 'listen [::]:443 quic reuseport;', conf, 1)

                rep = r"listen\s+80\s*default_server;"
                conf = re.sub(rep, 'listen 80;', conf, 1)
                rep = r"listen\s+\[\:\:\]\:80\s*default_server;"
                conf = re.sub(rep, 'listen [::]:80;', conf, 1)
                rep = r"listen\s+443\s*ssl\s*default_server;"
                conf = re.sub(rep, 'listen 443 ssl;', conf, 1)
                rep = r"listen\s+443\s*quic\*default_server;"
                conf = re.sub(rep, 'listen 443 quic;', conf, 1)
                rep = r"listen\s+\[\:\:\]\:443\s*ssl\s*default_server;"
                conf = re.sub(rep, 'listen [::]:443 ssl;', conf, 1)
                rep = r"listen\s+\[\:\:\]\:443\s*quic\s*default_server;"
                conf = re.sub(rep, 'listen [::]:443 quic;', conf, 1)
                yf.writeFile(path, conf)

        path = self.getHostConf(name)
        if os.path.exists(path):
            conf = yf.readFile(path)
            rep = r"listen\s+443\s*quic\s*reuseport;"
            conf = re.sub(rep, 'listen 443 quic reuseport default_server;', conf, 1)

            rep = r"listen\s+\[\:\:\]\:443\s*quic\s*reuseport;"
            conf = re.sub(rep, 'listen [::]:443 quic reuseport default_server;', conf, 1)

            rep = r"listen\s+80\s*;"
            conf = re.sub(rep, 'listen 80 default_server;', conf, 1)
            rep = r"listen\s+\[\:\:\]\:80;"
            conf = re.sub(rep, 'listen [::]:80 default_server;', conf, 1)
            rep = r"listen\s+443\s*ssl;"
            conf = re.sub(rep, 'listen 443 ssl default_server;', conf, 1)
            rep = r"listen\s+443\s*quic;"
            conf = re.sub(rep, 'listen 443 quic default_server;', conf, 1)
            rep = r"listen\s+\[\:\:\]\:443\s*ssl;"
            conf = re.sub(rep, 'listen [::]:443 ssl default_server;', conf, 1)
            rep = r"listen\s+\[\:\:\]\:443\s*quic;"
            conf = re.sub(rep, 'listen [::]:443 quic default_server;', conf, 1)
            yf.writeFile(path, conf)

        thisdb.setOption('default_site', name)
        yf.restartWeb()
        return yf.returnData(True, 'common.set_success')

    def setCliPhpVersion(self, version):
        php_bin = '/usr/bin/php'
        php_bin_src = "/www/server/php/%s/bin/php" % version
        php_ize = '/usr/bin/phpize'
        php_ize_src = "/www/server/php/%s/bin/phpize" % version
        php_fpm = '/usr/bin/php-fpm'
        php_fpm_src = "/www/server/php/%s/sbin/php-fpm" % version
        php_pecl = '/usr/bin/pecl'
        php_pecl_src = "/www/server/php/%s/bin/pecl" % version
        php_pear = '/usr/bin/pear'
        php_pear_src = "/www/server/php/%s/bin/pear" % version
        if not os.path.exists(php_bin_src):
            return yf.returnData(False, 'site.py_msg_b8a2ef')

        is_chattr = yf.execShell('lsattr /usr|grep /usr/bin')[0].find('-i-')
        if is_chattr != -1:
            yf.execShell('chattr -i /usr/bin')
        yf.deleteFile(php_bin + ' ' + php_ize + ' ' + php_fpm + ' ' + php_pecl + ' ' + php_pear)
        yf.execShell("ln -sf %s %s" % (php_bin_src, php_bin))
        yf.execShell("ln -sf %s %s" % (php_ize_src, php_ize))
        yf.execShell("ln -sf %s %s" % (php_fpm_src, php_fpm))
        yf.execShell("ln -sf %s %s" % (php_pecl_src, php_pecl))
        yf.execShell("ln -sf %s %s" % (php_pear_src, php_pear))
        if is_chattr != -1:
            yf.execShell('chattr +i /usr/bin')
        yf.writeLog('面板设置', '设置PHP-CLI版本为: %s' % version)
        return yf.returnData(True, 'common.set_success')

    def addSiteTypes(name):
        if not name:
            return yf.returnData(False, 'site.py_msg_8f02db')
        if len(name) > 18:
            return yf.returnData(False, 'site.py_msg_0168e1')

        all_count = thisdb.getSiteTypesCount()
        if all_count >= 10:
            return yf.returnData(False, 'site.py_msg_bd5677')

        name_count = thisdb.getSiteTypesCountByName(name)
        if name_count > 0:
            return yf.returnData(False, 'site.py_msg_e716af')

        thisdb.addSiteTypes(name)
        return yf.returnData(True, 'common.add_success')

    def getDnsapi(self):
        dnsapi_data = thisdb.getOptionByJson('dnsapi', default={})
        dnsapi_option = [
            {"name":"none", "title":'手动解析', 'key':'', 'help':''},
            {"name":"dns_ali", "title":'Aliyun', 'key':'Ali_Key:Ali_Secret', 'help':'阿里云控制台》用户头像》accesskeys按指引获取AccessKey/SecretKey'},
            {"name":"dns_huaweicloud", "title":'华为云', 'key':'HUAWEICLOUD_Username:HUAWEICLOUD_Password:HUAWEICLOUD_DomainName'},
            {"name":"dns_cf", "title":'cloudflare', 'key':'CF_Key:CF_Email:CF_Token:CF_Account_ID:CF_Zone_ID', 'help':'CloudFlare后台获取Global API Key'},
            {"name":"dns_dp", "title":'dnspod/国内', 'key':'DP_Id:DP_Key','help':'DnsPod后台》用户中心》安全设置，开启API Token'},
            {"name":"dns_dpi", "title":'dnspod/国际', 'key':'DPI_Id:DPI_Key','help':'DnsPod后台》用户中心》安全设置，开启API Token'},
            {"name":"dns_tencent", "title":"腾讯云DNS", 'key':'Tencent_SecretId:Tencent_SecretKey', 'help':'腾讯云后台获取通行证'},
            {"name":"dns_gd", "title":'GoDaddy', 'key':'GD_Key:GD_Secret'},
            # {"name":"dns_pdns", "title":'PowerDNS', 'key':'PDNS_Url:PDNS_ServerId:PDNS_Token:PDNS_Ttl'},
            # {"name":"dns_lua", "title":'LuaDNS', 'key':'LUA_Key:LUA_Email'},
            # {"name":"dns_me", "title":'DNSMadeEasy', 'key':'ME_Key:ME_Secret'},
            {"name":"dns_aws", "title":'Amazon Route53', 'key':'AWS_ACCESS_KEY_ID:AWS_SECRET_ACCESS_KEY'},
            # {"name":"dns_ispconfig", "title":'ISPConfig', 'key':'ISPC_User:ISPC_Password:ISPC_Api:ISPC_Api_Insecure'},
            # {"name":"dns_ad", "title":'Alwaysdata', 'key':'AD_API_KEY'},
            {"name":"dns_linode_v4", "title":'Linode', 'key':'LINODE_V4_API_KEY'},
            # {"name":"dns_freedns", "title":'FreeDNS', 'key':'FREEDNS_User:FREEDNS_Password'},
            # {"name":"dns_cyon", "title":'cyon.ch', 'key':'CY_Username:CY_Password:CY_OTP_Secret'},
            # {"name":"dns_gandi_livedns", "title":'LiveDNS', 'key':'GANDI_LIVEDNS_TOKEN'},
            # {"name":"dns_knot", "title":'Knot', 'key':'KNOT_SERVER:KNOT_KEY'},
            {"name":"dns_dgon", "title":'DigitalOcean', 'key':'DO_API_KEY'},
            # {"name":"dns_cloudns", "title":'ClouDNS.net', 'key':'CLOUDNS_SUB_AUTH_ID:CLOUDNS_AUTH_PASSWORD'},
            {"name":"dns_namesilo", "title":'Namesilo', 'key':'Namesilo_Key'},
            {"name":"dns_azure", "title":'Azure', 'key':'AZUREDNS_SUBSCRIPTIONID:AZUREDNS_TENANTID:AZUREDNS_APPID:AZUREDNS_CLIENTSECRET'},
            # {"name":"dns_selectel", "title":'selectel.com', 'key':'SL_Key'},
            # {"name":"dns_zonomi", "title":'zonomi.com', 'key':'ZM_Key'},
            # {"name":"dns_kinghost", "title":'KingHost', 'key':'KINGHOST_Username:KINGHOST_Password'},
            # {"name":"dns_zilore", "title":'Zilore', 'key':'Zilore_Key'},
            {"name":"dns_gcloud", "title":'Google Cloud DNS', 'key':'CLOUDSDK_ACTIVE_CONFIG_NAME'},
            # {"name":"dns_mydnsjp", "title":'MyDNS.JP', 'key':'MYDNSJP_MasterID:MYDNSJP_Password'},
            # {"name":"dns_doapi", "title":'do.de', 'key':'DO_LETOKEN'},
            # {"name":"dns_online", "title":'Online', 'key':'ONLINE_API_KEY'},
            # {"name":"dns_cn", "title":'Core-Networks', 'key':'CN_User:CN_Password'},
            # {"name":"dns_ultra", "title":'UltraDNS', 'key':'ULTRA_USR:ULTRA_PWD'},
            # {"name":"dns_hetzner", "title":'Hetzner', 'key':'HETZNER_Token'},
            # {"name":"dns_ddnss", "title":'DDNSS.de', 'key':'DDNSS_Token'},
        ];

        for i in range(len(dnsapi_option)):
            dval = dnsapi_option[i]['key']
            dname = dnsapi_option[i]['name']
            if dname == 'none':
                continue

            keys = dval.split(':')
            data = {}
            if dname in dnsapi_data:
                dnsapi_option[i]['data'] = dnsapi_data[dname]
                dnsapi_option[i]['title'] = dnsapi_option[i]['title'] + ' - [已配置]'
            else:
                t = {}
                for field in keys:
                    t[field] = ''
                dnsapi_option[i]['data'] = t
        return dnsapi_option

    def setDnsapi(self, type, data):
        dnsapi_data = thisdb.getOptionByJson('dnsapi', default={})
        dnsapi_data[type] = json.loads(data)
        thisdb.setOption('dnsapi',json.dumps(dnsapi_data))
        return yf.returnData(True, 'common.set_success')

    def acmeLogFile(self):
        return yf.getPanelDir() + '/logs/acme.log'

    def writeAcmeLog(self,msg):
        log_file = self.acmeLogFile()
        yf.writeFile(log_file, msg+"\n", 'w+')
        return True

    def letLogFile(self):
        return yf.getPanelDir() + '/logs/letsencrypt.log'

    def writeLetLog(self,msg):
        log_file = self.letLogFile()
        yf.writeFile(log_file, msg+"\n", "wb+")
        return True

    def closeSslConf(self, site_name):
        site_name = safeSiteName(site_name)
        if not site_name:
            return yf.returnData(False, 'site.py_msg_dbd9b9')
        file = self.getHostConf(site_name)
        conf = yf.readFile(file)

        if conf:
            rep = "\n\\s*#HTTP_TO_HTTPS_START(.|\n){1,300}#HTTP_TO_HTTPS_END"
            conf = re.sub(rep, '', conf)
            rep = "\\s+ssl_certificate\\s+.+;\\s+ssl_certificate_key\\s+.+;"
            conf = re.sub(rep, '', conf)
            rep = "\\s+ssl_protocols\\s+.+;\n"
            conf = re.sub(rep, '', conf)
            rep = "\\s+ssl_ciphers\\s+.+;\n"
            conf = re.sub(rep, '', conf)
            rep = "\\s+ssl_prefer_server_ciphers\\s+.+;\n"
            conf = re.sub(rep, '', conf)
            rep = "\\s+ssl_session_cache\\s+.+;\n"
            conf = re.sub(rep, '', conf)
            rep = r"\s+ssl_session_timeout\s+.+;\n"
            conf = re.sub(rep, '', conf)
            rep = r"\s+ssl_ecdh_curve\s+.+;\n"
            conf = re.sub(rep, '', conf)
            rep = r"\s+ssl_session_tickets\s+.+;\n"
            conf = re.sub(rep, '', conf)
            rep = r"\s+ssl_stapling\s+.+;\n"
            conf = re.sub(rep, '', conf)
            rep = r"\s+ssl_stapling_verify\s+.+;\n"
            conf = re.sub(rep, '', conf)
            rep = r"\s+add_header\s+.+;\n"
            conf = re.sub(rep, '', conf)
            rep = r"\s+add_header\s+.+;\n"
            conf = re.sub(rep, '', conf)
            rep = r"\s+ssl\s+on;"
            conf = re.sub(rep, '', conf)
            rep = r"\s+error_page\s497.+;"
            conf = re.sub(rep, '', conf)
            rep = r"\s+if.+server_port.+\n.+\n\s+\s*}"
            conf = re.sub(rep, '', conf)
            rep = r"\s+listen\s+443.*;"
            conf = re.sub(rep, '', conf)
            rep = r"\s+listen\s+\[\:\:\]\:443.*;"
            conf = re.sub(rep, '', conf)
            rep = r"\s+http2\s+on;"
            conf = re.sub(rep, '', conf)
            rep = r"\s+http3\s+on;"
            conf = re.sub(rep, '', conf)
            yf.writeFile(file, conf)

        msg = yf.getInfo('网站[{1}]关闭SSL成功!', (site_name,))
        yf.writeLog('网站管理', msg)
        yf.restartWeb()
        _sync_panel_proxy()
        return yf.returnData(True, 'site.py_msg_a28e94')

    def deleteSsl(self,site_name,ssl_type):
        site_name = safeSiteName(site_name)
        if not site_name:
            return yf.returnData(False, 'site.py_msg_dbd9b9')
        path = self.sslDir + '/' + site_name
        csr_path = path + '/fullchain.pem'

        file = self.getHostConf(site_name)
        content = yf.readFile(file)
        key_text = 'ssl_certificate'
        status = True
        if content.find(key_text) == -1:
            status = False

        if ssl_type == 'now':
            if status:
                return yf.returnData(False, 'site.py_msg_b8ab87')
            if os.path.exists(path):
                yf.removeDir(path)
            else:
                return yf.returnData(False, 'site.py_msg_881e41')
        elif ssl_type == 'lets':
            ssl_lets_dir = self.sslLetsDir + '/' + site_name
            csr_lets_path = ssl_lets_dir + '/fullchain.pem'  # 生成证书路径
            if yf.md5(yf.readFile(csr_lets_path)) == yf.md5(yf.readFile(csr_path)):
                return yf.returnData(False, 'site.py_msg_b8ab87')
            yf.removeDir(ssl_lets_dir)
        elif ssl_type == 'acme':
            ssl_acme_dir = yf.getAcmeDomainDir(site_name)
            csr_acme_path = ssl_acme_dir + '/fullchain.cer'  # 生成证书路径
            if yf.md5(yf.readFile(csr_acme_path)) == yf.md5(yf.readFile(csr_path)):
                return yf.returnData(False, 'site.py_msg_b8ab87')
            yf.removeDir(ssl_acme_dir)

        yf.restartWeb()
        return yf.returnData(True, 'common.del_success')

    def createAcmeFile(self, site_name, apply_ca, domains, email, force, renew):
        site_conf = self.getHostConf(site_name)
        if not os.path.exists(site_conf):
            return yf.returnData(False, 'site.py_msg_2e9b6f')

        # 关闭反向代理
        self.closeProxyAll(site_name)
        # 关闭重定向
        self.closeRedirectAll(site_name)

        site_info = thisdb.getSitesByName(site_name)
        path = self.getSitePath(site_name)
        if path == '':
            return yf.returnData(False, 'site.py_msg_1996a1')

        src_path = site_info['path']
        acme_dir = yf.getAcmeDir()

        if force == 'true':
            force_bool = True

        if renew == 'true':
            cmd = acme_dir + "/acme.sh --renew --yes-I-know-dns-manual-mode-enough-go-ahead-please"
        else:
            cmd = acme_dir + "/acme.sh --issue --force"

        # 确定主域名顺序
        t = []
        if site_name in domains:
            t.append(site_name)
        for dd in domains:
            if dd == site_name:
                continue
            t.append(dd)
        domains = t

        domain_nums = 0
        for d in domains:
            if yf.checkIp(d):
                continue
            if d.find('*.') != -1:
                return yf.returnData(False, 'site.py_msg_07c2dd')
            cmd += ' -w ' + path
            cmd += ' -d ' + d
            domain_nums += 1
        if domain_nums == 0:
            return yf.returnData(False, 'site.py_msg_02824b')

        self.writeAcmeLog('开始ACME申请...')
        log_file = self.acmeLogFile()

        if apply_ca == "let" or apply_ca == "default": 
            cmd = cmd + " --server letsencrypt "
        elif apply_ca == "zerossl":
            cmd = cmd + " --server zerossl "
        elif apply_ca == "buypass":
            cmd = cmd + " --server buypass "

        src_path = yf.getAcmeDomainDir(domains[0])
        src_cert = src_path + '/fullchain.cer'
        src_key = src_path + '/' + domains[0] + '.key'
        src_cert.replace("\\*", "*")

        old_mtime = 0
        if os.path.exists(src_cert):
            old_mtime = os.path.getmtime(src_cert)

        cmd = 'export ACCOUNT_EMAIL=' + email + ' && ' + cmd + ' >> ' + log_file
        # print(cmd)
        # 证书签发走网络（DNS/CA 交互），可能远超默认 60s
        result = yf.execShell(cmd, timeout=yf.EXEC_DOWNLOAD_TIMEOUT)

        # 开启代理
        self.openProxyByOpen(site_name)
        # 开启重定向
        self.openRedirectByOpen(site_name)

        # 重新获取路径，因为如果是首次申请，acme.sh 可能会生成 _ecc 目录
        src_path = yf.getAcmeDomainDir(domains[0])
        src_cert = src_path + '/fullchain.cer'
        src_key = src_path + '/' + domains[0] + '.key'

        # 文案见语言包 `site.cert_issue_retry_limit_help`（多行译文），
        # `<p>` 段落结构由 `_certFailHelp()` 拼装。
        msg = _certFailHelp(_CERT_FAIL_HELP_KEY)
        if not os.path.exists(src_cert) or (old_mtime > 0 and os.path.getmtime(src_cert) == old_mtime):
            data = {}
            data['err'] = result
            data['out'] = result[0]
            data['msg'] = msg
            data['result'] = {}
            if result[1].find('new-authz error:') != -1:
                data['result'] = json.loads(re.search("{.+}", result[1]).group())
                if data['result']['status'] == 429:
                    data['msg'] = msg
            data['status'] = False
            return data

        dst_path = self.sslDir + '/' + site_name
        dst_cert = dst_path + "/fullchain.pem"  # 生成证书路径
        dst_key = dst_path + "/privkey.pem"  # 密钥文件路径

        if not os.path.exists(dst_path):
            yf.makeDirs(dst_path)

        yf.buildSoftLink(src_cert, dst_cert, True)
        yf.buildSoftLink(src_key, dst_key, True)
        yf.writeFile(dst_path + '/README', 'acme')

        # 写入配置文件
        result = self.setSslConf(site_name)
        if not result['status']:
            return result
        result['csr'] = yf.readFile(src_cert)
        result['key'] = yf.readFile(src_key)

        yf.restartWeb()
        return yf.returnData(True, 'site.py_msg_ee600b', result)

    def getDnsapiExportVar(self, data):
        """把 dnsapi 键值渲染成 `export <key>=<value>` 行。

        键走标识符白名单（非环境变量名直接丢弃，acme.sh 也用不到），值走
        `yf.shlexQuote` 单引号引用：原实现是 `export k="v"`，双引号内 `$(...)`
        与反引号仍会展开，而这段脚本由 acme.sh 以 root 执行 —— 等价 root RCE。
        """
        def_var = ''
        for k in data:
            if not _DNSAPI_KEY_RE.match(str(k)):
                continue
            def_var += 'export ' + str(k) + '=' + yf.shlexQuote(str(data[k])) + '\n'
        return def_var

    # def getDomainRootName(self, domain):
    #     s = domain.split('.',1)
    #     return s[1]

    def getDomainRootName(self, domain):
        import tldextract
        extracted = tldextract.extract(domain)
        # 组合注册域名和顶级域名
        return f"{extracted.domain}.{extracted.suffix}"

    def getDomainRootName_Old(self, domain):
        s = domain.split('.')
        count = len(s)
        last_index = count - 1
        top_domain =  s[last_index-1]+'.'+s[last_index]
        return top_domain

    # 查找手动验证,需要改动域名dns的配置
    # nslookup -q=txt _acme-challenge.xx.com
    def findAcmeHandDnsNotice(self, top_domain):
        log_file = self.acmeLogFile()
        info = yf.readFile(log_file)
        txt_rep = r"TXT value: \'(.*)\'"
        txt_value = re.finditer(txt_rep, info)

        rdata = []
        for text in txt_value:
            t = {}
            t['domain'] = '_acme-challenge.'+top_domain
            t['val'] = text.groups()[0]
            t['type'] = 'TXT'
            t['must'] = True
            rdata.append(t)
        return rdata

    # acme手动申请方式
    # https://github.com/acmesh-official/acme.sh/wiki/dns-manual-mode
    def createAcmeDnsTypeNone(self, site_name, apply_ca, domains, email, dnspai, wildcard_domain, force, renew, dns_alias):
        # print(site_name, domains, email, dnspai, wildcard_domain, force, renew)
        acme_dir = yf.getAcmeDir()
        log_file = self.acmeLogFile()

        for d in domains:
            top_domain = self.getDomainRootName(d)
            cmd = '''
#!/bin/bash
PATH=/bin:/sbin:/usr/bin:/usr/sbin:/usr/local/bin:/usr/local/sbin:~/bin:/opt/homebrew/bin:%s
export PATH
''' % (acme_dir,)
            cmd += "acme.sh --register-account -m " + email + " \n"
            if wildcard_domain == 'true':
                cmd += 'acme.sh --issue -d '+top_domain+' -d "*.'+top_domain+'"'
                d = top_domain
            else:
                cmd += "acme.sh --issue -d " + d + " "
            cmd += " --dns --yes-I-know-dns-manual-mode-enough-go-ahead-please"

            if apply_ca == "let" or apply_ca == "default": 
                cmd += " --server letsencrypt "
            elif apply_ca == "zerossl":
                cmd += " --server zerossl "
            elif apply_ca == "buypass":
                cmd += " --server buypass "

            if dns_alias != '':
                cmd += ' --domain-alias '+str(dns_alias)

            if renew == 'true':
                cmd += " --renew"
            cmd +=  ' > ' + log_file
            
            # acme源的ssl证书
            src_path = yf.getAcmeDomainDir(d)
            src_cert = src_path + '/fullchain.cer'
            src_key = src_path + '/' + d + '.key'

            old_mtime = 0
            if os.path.exists(src_cert):
                old_mtime = os.path.getmtime(src_cert)

            # print(cmd)
            result = yf.execShell(cmd, timeout=yf.EXEC_DOWNLOAD_TIMEOUT)
            # print(result)

            # 重新获取路径，因为如果是首次申请，acme.sh 可能会生成 _ecc 目录
            src_path = yf.getAcmeDomainDir(d)
            src_cert = src_path + '/fullchain.cer'
            src_key = src_path + '/' + d + '.key'

            if not os.path.exists(src_cert) or (old_mtime > 0 and os.path.getmtime(src_cert) == old_mtime):
                info = self.findAcmeHandDnsNotice(top_domain)
                if len(info) != 0:
                    return yf.returnData(True, 'site.py_msg_5f3c9f', info)

            # acme源建立软链接(目标)
            dst_path = self.sslDir + '/' + site_name
            dst_cert = dst_path + "/fullchain.pem"  # 生成证书路径
            dst_key = dst_path + "/privkey.pem"  # 密钥文件路径

            if not os.path.exists(dst_path):
                yf.makeDirs(dst_path)

            yf.buildSoftLink(src_cert, dst_cert, True)
            yf.buildSoftLink(src_key, dst_key, True)
            yf.writeFile(dst_path + '/README', 'acme')

            # 写入配置文件
            result = self.setSslConf(site_name)
            if not result['status']:
                return result
            result['csr'] = yf.readFile(src_cert)
            result['key'] = yf.readFile(src_key)

        yf.restartWeb()
        return yf.returnData(True, 'site.py_msg_ee600b', result)

    def createAcmeDns(self, site_name, apply_ca, domains, email, dnspai, wildcard_domain, force, renew, dns_alias):
        dnsapi_option = thisdb.getOptionByJson('dnsapi', default={})
        log_file = self.acmeLogFile()
        cmd = 'echo "..." > '+ log_file
        yf.execShell(cmd)

        # 手动方式申请
        if dnspai == 'none':
            return self.createAcmeDnsTypeNone(site_name, apply_ca, domains, email, dnspai, wildcard_domain, force, renew, dns_alias)

        if not dnspai in dnsapi_option:
            return yf.returnData(False, 'site.py_msg_c0c683')

        dnsapi_data = dnsapi_option[dnspai]
        for k in dnsapi_data:
            if dnsapi_data[k] == '':
                return yf.returnData(False, k+'为空!')

        acme_dir = yf.getAcmeDir()
        
        for d in domains:
            cmd = '''
#!/bin/bash
PATH=/bin:/sbin:/usr/bin:/usr/sbin:/usr/local/bin:/usr/local/sbin:~/bin:/opt/homebrew/bin:%s
export PATH
''' % (acme_dir,)
            cmd += "acme.sh --register-account -m "+email+" \n"
            cmd += self.getDnsapiExportVar(dnsapi_data)
            if wildcard_domain == 'true':
                top_domain = self.getDomainRootName(d)
                cmd += 'acme.sh --issue --dns '+yf.shlexQuote(str(dnspai))+' -d '+top_domain+' -d "*.'+top_domain+'"'
                d = top_domain
            else:
                cmd += 'acme.sh --issue --dns '+yf.shlexQuote(str(dnspai))+' -d '+d

            if dns_alias != '':
                cmd += ' --domain-alias '+str(dns_alias)


            if apply_ca == "let" or apply_ca == "default": 
                cmd = cmd + " --server letsencrypt "
            elif apply_ca == "zerossl":
                cmd = cmd + " --server zerossl "
            elif apply_ca == "buypass":
                cmd = cmd + " --server buypass "
                
            cmd +=  ' > ' + log_file

            # acme源的ssl证书
            src_path = yf.getAcmeDomainDir(d)
            src_cert = src_path + '/fullchain.cer'
            src_key = src_path + '/' + d + '.key'

            old_mtime = 0
            if os.path.exists(src_cert):
                old_mtime = os.path.getmtime(src_cert)

            # print(cmd)
            result = yf.execShell(cmd, timeout=yf.EXEC_DOWNLOAD_TIMEOUT)
            # print(result)
            
            # 重新获取路径，因为如果是首次申请，acme.sh 可能会生成 _ecc 目录
            src_path = yf.getAcmeDomainDir(d)
            src_cert = src_path + '/fullchain.cer'
            src_key = src_path + '/' + d + '.key'

            # 文案见语言包 `site.cert_issue_retry_limit_help_short`（多行译文），
            # `<p>` 段落结构由 `_certFailHelp()` 拼装。
            msg = _certFailHelp(_CERT_FAIL_HELP_SHORT_KEY)
            if not os.path.exists(src_cert) or (old_mtime > 0 and os.path.getmtime(src_cert) == old_mtime):
                data = {}
                data['err'] = result
                data['out'] = result[0]
                data['msg'] = msg
                data['result'] = {}
                if result[1].find('new-authz error:') != -1:
                    data['result'] = json.loads(re.search("{.+}", result[1]).group())
                    if data['result']['status'] == 429:
                        data['msg'] = msg
                data['status'] = False
                return data

            # acme源建立软链接(目标)
            dst_path = self.sslDir + '/' + site_name
            dst_cert = dst_path + "/fullchain.pem"  # 生成证书路径
            dst_key = dst_path + "/privkey.pem"  # 密钥文件路径

            if not os.path.exists(dst_path):
                yf.makeDirs(dst_path)

            yf.buildSoftLink(src_cert, dst_cert, True)
            yf.buildSoftLink(src_key, dst_key, True)
            yf.writeFile(dst_path + '/README', 'acme')

            # 写入配置文件
            result = self.setSslConf(site_name)
            if not result['status']:
                return result
            result['csr'] = yf.readFile(src_cert)
            result['key'] = yf.readFile(src_key)

        yf.restartWeb()
        return yf.returnData(True, 'site.py_msg_ee600b', result)

    def _sslApplyArgs(self, site_name, domains, email, dns_alias=''):
        """SSL 申请入口的输入校验（site_name/domains/email/dns_alias 都会拼进 acme 命令串）。

        返回 (site_name, domains, email, dns_alias)；不合法时首项为 None。
        """
        site_name = safeSiteName(site_name)
        if not site_name:
            return None, domains, email, dns_alias
        if not _EMAIL_RE.match(str(email or '').strip()):
            return None, domains, email, dns_alias
        dns_alias = str(dns_alias or '').strip()
        if dns_alias and not _DOMAIN_RE.match(dns_alias):
            return None, domains, email, dns_alias
        for d in domains or []:
            if not isinstance(d, str) or not (_DOMAIN_RE.match(d) or yf.checkIp(d)):
                return None, domains, email, dns_alias
        return site_name, domains, email, dns_alias

    def createAcme(self, site_name, domains, force, renew, apply_type, apply_ca, dnspai, email, wildcard_domain, dns_alias):
        try:
            domains = json.loads(domains)
        except Exception:
            return yf.returnData(False, 'site.py_msg_9e0c0d')
        if not isinstance(domains, list) or len(domains) < 1:
            return yf.returnData(False, 'site.py_msg_9e0c0d')
        site_name, domains, email, dns_alias = self._sslApplyArgs(site_name, domains, email, dns_alias)
        if not site_name:
            return yf.returnData(False, 'site.py_msg_dbd9b9')
        if str(email).strip() != '':
            thisdb.setOption('ssl_email', email)

        if str(email).strip() == '':
            email = yf.getRandomString(10)+"."+yf.getRandomString(3) + '@gmail.com'

        # 检测acme是否安装
        acme_dir = yf.getAcmeDir()
        if not os.path.exists(acme_dir):
            try:
                yf.execShell("curl -fsSL https://get.acme.sh | sh", timeout=yf.EXEC_DOWNLOAD_TIMEOUT)
            except Exception as _e:
                yf.writeFileLog('[site] 安装 acme.sh 失败: %s' % _e)
        if not os.path.exists(acme_dir):
            return yf.returnData(False, 'site.py_msg_448940')

        # 确保全局默认 CA 设置为 letsencrypt，避免使用不稳定的 ZeroSSL
        yf.safeExecShell([acme_dir + '/acme.sh', '--set-default-ca', '--server', 'letsencrypt'])

        # 避免频繁执行
        checkAcmeRun = yf.execShell('ps -ef|grep acme.sh |grep -v grep')
        if checkAcmeRun[0] != '':
            return yf.returnData(False, 'site.py_msg_79c0cc')

        if apply_type == 'file':
            return self.createAcmeFile(site_name, apply_ca, domains, email,force,renew)
        elif apply_type == 'dns':
            return self.createAcmeDns(site_name, apply_ca,domains, email, dnspai, wildcard_domain,force, renew, dns_alias)
        return yf.returnData(False, 'site.py_msg_3b1e7a')

    def createLet(self, site_name, domains, force, renew, apply_type, dnspai, email, wildcard_domain):
        try:
            domains = json.loads(domains)
        except Exception:
            return yf.returnData(False, 'site.py_msg_9e0c0d')
        if not isinstance(domains, list) or len(domains) < 1:
            return yf.returnData(False, 'site.py_msg_9e0c0d')
        site_name, domains, email, _ = self._sslApplyArgs(site_name, domains, email)
        if not site_name:
            return yf.returnData(False, 'site.py_msg_dbd9b9')
        if str(email).strip() != '':
            thisdb.setOption('ssl_email', email)


        host_conf_file = self.getHostConf(site_name)
        if os.path.exists(host_conf_file):
            siteConf = yf.readFile(host_conf_file)
            if siteConf.find('301-END') != -1:
                return yf.returnJson(False, 'site.py_msg_a150ae')

            # 检测存在反向代理
            data_path = self.getProxyDataPath(site_name)
            data_content = yf.readFile(data_path)
            if data_content != False:
                try:
                    data = json.loads(data_content)
                except Exception as _e:
                    _log.debug('[site] 解析代理数据失败: %s', _e)
                for proxy in data:
                    proxy_dir = "{}/{}".format(self.proxyPath, site_name)
                    proxy_dir_file = proxy_dir + '/' + proxy['id'] + '.conf'
                    if os.path.exists(proxy_dir_file):
                        return yf.returnJson(False, 'site.py_msg_0b6cb4')

            # fix binddir domain ssl apply question
            yf.backFile(host_conf_file)
            auth_to = self.getSitePath(site_name)
            rep = r"\s*root\s*(.+);"
            replace_root = "\n\troot " + auth_to + ";"
            siteConf = re.sub(rep, replace_root, siteConf)
            yf.writeFile(host_conf_file, siteConf)
            yf.restartWeb()

        to_args = {
            'domains': domains,
            'auth_type': 'http',
            'auth_to': auth_to,
        }

        src_letpath = yf.getServerDir() + '/web_conf/letsencrypt/' + site_name
        src_csrpath = src_letpath + "/fullchain.pem"  # 生成证书路径
        src_keypath = src_letpath + "/privkey.pem"  # 密钥文件路径

        dst_letpath = self.sslDir + '/' + site_name
        dst_csrpath = dst_letpath + '/fullchain.pem'
        dst_keypath = dst_letpath + '/privkey.pem'

        if not os.path.exists(src_letpath):
            import cert_api
            data = cert_api.cert_api().applyCertApi(to_args)
            yf.restoreFile(host_conf_file)
            if not data['status']:
                msg = data['msg']
                if type(data['msg']) != str:
                    msg = data['msg'][0]
                    emsg = data['msg'][1]['challenges'][0]['error']
                    msg = msg + '<p><span>响应状态:</span>' + str(emsg['status']) + '</p><p><span>错误类型:</span>' + emsg[
                        'type'] + '</p><p><span>错误代码:</span>' + emsg['detail'] + '</p>'
                return yf.returnData(data['status'], msg, data['msg'])

        yf.makeDirs(dst_letpath)
        yf.buildSoftLink(src_csrpath, dst_csrpath, True)
        yf.buildSoftLink(src_keypath, dst_keypath, True)
        yf.writeFile(dst_letpath + '/README', 'lets')

        # 写入配置文件
        result = self.setSslConf(site_name)
        if not result['status']:
            return result

        result['csr'] = yf.readFile(src_csrpath)
        result['key'] = yf.readFile(src_keypath)

        yf.restartWeb()
        return yf.returnData(data['status'], data['msg'], result)

    def setCertToSite(self, site_name, cert_name):
        site_name = safeSiteName(site_name)
        if not site_name:
            return yf.returnData(False, 'site.py_msg_dbd9b9')
        try:
            path = self.sslDir + '/' + site_name.strip()
            if not os.path.exists(path):
                return yf.returnData(False, 'site.py_msg_63400f')

            result = self.setSslConf(site_name)
            if not result['status']:
                return result

            yf.restartWeb()
            yf.writeLog('网站管理', '证书已部署!')
            return yf.returnData(True, 'site.py_msg_80bc62')
        except Exception as ex:
            return yf.returnData(False, 'utils.py_msg_6ab613', None, str(ex))

    def removeCert(self, cert_name):
        # cert_name 直接拼进路径后又走 rmtree：不校验就能删掉任意目录
        cert_name = safeSiteName(cert_name)
        if not cert_name:
            return yf.returnData(False, 'site.py_msg_6a6606')
        try:
            path = self.sslDir + '/' + cert_name
            if not isSafePathInside(self.sslDir, path):
                return yf.returnData(False, 'site.py_msg_6a6606')
            if not os.path.exists(path):
                return yf.returnData(False, 'site.py_msg_6a6606')
            if os.path.isdir(path):
                shutil.rmtree(path, ignore_errors=True)
            elif os.path.isfile(path) or os.path.islink(path):
                try:
                    os.remove(path)
                except Exception as _e:
                    _log.debug('[site] 删除文件失败: %s -> %s', path, _e)
            return yf.returnData(True, 'site.py_msg_1e0d6d')
        except Exception as ex:
            return yf.returnData(False, 'utils.py_msg_b82765', None, str(ex))

    def getBackup(self,site_id,page=1,size=10):
        try:
            page = int(page)
        except Exception:
            page = 1
        try:
            size = int(size)
        except Exception:
            size = 10
        if page < 1:
            page = 1
        if size < 1:
            size = 10
        if size > 200:
            size = 200

        site_info = thisdb.getSitesById(site_id)
        info = thisdb.getBackupPage(site_id, page, size)
        
        data = {}
        data['data'] = info['list']
        data['site'] = site_info
        data['page'] = yf.getPage({'count':info['count'],'tojs':'getBackup','p':page, 'row':size})
        return data

    def toBackup(self, site_id):
        site_info = thisdb.getSitesById(site_id)
        if not site_info:
            return yf.returnData(False, 'site.py_msg_005e3b')

        site_path = site_info.get('path') or ''
        if not os.path.isdir(site_path):
            return yf.returnData(False, 'site.py_msg_7c7b97')

        filename = site_info['name'] + '_' + time.strftime('%Y%m%d_%H%M%S', time.localtime()) + '.zip'
        backup_path = yf.getBackupDir() + '/site'
        zip_name = backup_path + '/' + filename
        if not (os.path.exists(backup_path)):
            os.makedirs(backup_path)
        # 不再拼 shell（站点路径可控，单引号也拦不住）；顺带补上此前缺失的超时
        yf.safeExecShell(['zip', '-r', '-q', zip_name, '.'], cwd=site_path, timeout=1800)

        if not os.path.exists(zip_name):
            return yf.returnData(False, 'utils.py_msg_90d0f2', None, site_info['name'])
        fsize = os.path.getsize(zip_name)

        thisdb.addBackup(site_id,filename,zip_name,fsize)

        msg = yf.getInfo('备份网站[{1}]成功!', (site_info['name'],))
        yf.writeLog('网站管理', msg)
        return yf.returnData(True, 'site.py_msg_06cf1a')

    def delBackup(self,backup_id):
        info = thisdb.getBackupById(backup_id)
        # 不存在的备份 id 以前会 AttributeError -> 500
        if not info:
            return yf.returnData(False, 'site.py_msg_0c62e8')
        if info['filename'] and os.path.exists(info['filename']):
            os.remove(info['filename'])
        msg = yf.getInfo('删除网站[{1}]的备份[{2}]成功!', (info['name'], info['filename']))
        yf.writeLog('网站管理', msg)

        thisdb.deleteBackupById(backup_id)
        return yf.returnData(True, 'site.py_msg_3f4958')


    def getPhpVersion(self):
        """站点可选的 PHP 版本列表（只列**真的可用**的）。

        旧实现的两道漏洞（真机现场都撞上了）：
          1. 编译版只判 `bin/php` 存在——`bin/php` 变 0 字节时仍会列出 PHP-80；
          2. “其他渠道”拿 `enable-php-*.conf` 存在当已安装——卸过的 PHP
            （`rc` 残留，如 apt8.2）依旧被列进下拉，选了就报“指定PHP版本未安装!”。
        现在两者都走 `phpVersionAvailable()`（编译版看非空二进制、apt 看 dpkg 包
        状态、yum 看 rpm），并且**必须同时有 enable 模板**（没模板就切不过去）。
        """
        data = [{'version': '00', 'name': '纯静态'}]
        seen = {'00'}
        conf_dir = self.setupPath + '/php/conf'

        def _enable_conf_ok(vid):
            return os.path.exists(os.path.join(conf_dir, 'enable-php-%s.conf' % vid))

        # ① 编译版：以安装目录为准（不靠 conf 残留）
        php_root = yf.getServerDir() + '/php'
        try:
            names = sorted(os.listdir(php_root))
        except OSError:
            names = []
        for name in names:
            if not re.match(r'^[0-9]{2}$', name) or name in seen:
                continue
            if not _enable_conf_ok(name) or not phpVersionAvailable(name):
                continue
            data.append({'version': name, 'name': 'PHP-' + name})
            seen.add(name)

        # ② apt / yum 渠道：模板驱动候选，但由包状态定生死
        try:
            conf_list = sorted(os.listdir(conf_dir))
        except OSError:
            return yf.returnData(True, 'ok', data)
        for name in conf_list:
            m = re.match(r'^enable-php-(.+)\.conf$', name)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen or not PHP_SITE_VERSION_RE.match(vid) or vid == '00':
                continue
            if not (vid.startswith('apt') or vid.startswith('yum')):
                # 形态怪异的模板（历史手写/已废弃命名）不往下拉里放
                continue
            if not phpVersionAvailable(vid):
                _log.debug('[site] 跳过不可用的 PHP 版本模板 %s（对应包已不存在）', name)
                continue
            data.append({'version': vid, 'name': 'PHP-' + vid})
            seen.add(vid)
        return yf.returnData(True, 'ok', data)
