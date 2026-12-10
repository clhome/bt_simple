# coding=utf-8
"""core.yf 子模块：system

本文件由 ``scripts/tools/split_yf_module.py`` 从原 ``web/core/yf.py`` 按 AST
行号机械搬迁而来（**未改写任何函数体**）。修改请直接改本文件，不要手工搬回去。
"""



import os
import sys
import time
import threading
import string
import json
import hashlib
import hmac
import shlex
import datetime
import subprocess
import glob
import base64
import re
import logging
from random import Random
import functools


from . import _log, getClientIp, getHost, getHostAddr, getLanguage, getPanelPort, getTracebackInfo, inArray, isVaildIpV6, strfDate


# ---------------------------------------------------------------------------
# 猴补丁兼容层（codemod 生成，勿手改）
# 下面这些符号被 testsuite 用 `yf.X = ...` 替换过，且 yf 内部有调用点。
# 真实定义在 `core/yf/__init__.py`；这里必须**运行时**经包命名空间解析，
# 否则会出现「补丁设了、内部调用仍走原实现」的假绿。
# 注意：这些名字不出现在 __init__ 的重导出清单里，避免自我覆盖成死循环。
# ---------------------------------------------------------------------------
def _pkg():
    """取包命名空间（shim 运行时解析用）。"""
    return sys.modules[__package__]

def execShell(*args, **kwargs):
    return _pkg().execShell(*args, **kwargs)


def getOs(*args, **kwargs):
    return _pkg().getOs(*args, **kwargs)


def getPanelDataDir(*args, **kwargs):
    return _pkg().getPanelDataDir(*args, **kwargs)


def getServerDir(*args, **kwargs):
    return _pkg().getServerDir(*args, **kwargs)


def isAppleSystem(*args, **kwargs):
    return _pkg().isAppleSystem(*args, **kwargs)


def readFile(*args, **kwargs):
    return _pkg().readFile(*args, **kwargs)


def writeFile(*args, **kwargs):
    return _pkg().writeFile(*args, **kwargs)


def writeFileLog(*args, **kwargs):
    return _pkg().writeFileLog(*args, **kwargs)


def isYufengPanel():
    version = 20260606    
    if isinstance(version, int) and version % 2 == 0:
        return True
    else:
        return False


#: 第三方外联总开关对应的面板 option 名（面板设置页可切换）。
#: 默认 'no' = 未禁用 —— 与历史行为一致：IP 归属地 / 国内判定等仍按需外发。
EXT_NET_OPTION = 'disable_ext_net'

#: option 里被视作「已禁用外联」的取值（大小写不敏感）
_EXT_NET_DISABLED_VALUES = ('yes', '1', 'true', 'on')


def extNetDisabled():
    """第三方外联总开关：面板 option `disable_ext_net` 为 yes/1/true/on 时返回 True。

    这是**全仓唯一的判定入口**：所有功能性第三方外联（IP 归属地查询、服务器国内
    判定等）都必须先过这里，返回 True 时调用方要直接给出降级结果（空 / 本地兜底），
    不得再发起任何外发请求 —— 每一处各写一份判断就会出现「开关只关掉一部分」的漏网。

    读取失败（面板库未就绪等）时按默认「未禁用」处理，绝不因开关读不到就改变历史行为。
    """
    try:
        import thisdb
        raw = thisdb.getOption(EXT_NET_OPTION, default='no')
        return str(raw).strip().lower() in _EXT_NET_DISABLED_VALUES
    except Exception as _e:
        _log.debug('[yf] 读取第三方外联开关 disable_ext_net 失败，按默认（未禁用）处理: %s', _e)
        return False


def isChina():
    """
    判断服务器是否在中国境内
    """
    is_china_file = getPanelDataDir() + '/is_china.pl'
    if os.path.exists(is_china_file):
        return readFile(is_china_file).strip() == 'True'

    # 第三方外联开关：关闭时不得外发，直接按「国内」降级（与两个接口都失败时的
    # 兜底一致）；刻意不写 is_china.pl，避免关闭期间的降级结果在重新开启后被当成
    # 真实判定沿用。
    if extNetDisabled():
        return True

    try:
        import urllib.request
        import json
        is_cn = None
        
        # 1. 尝试 ipinfo.io
        try:
            req1 = urllib.request.Request("http://ipinfo.io/json", headers={'User-Agent': 'curl/7.68.0'})
            res1 = urllib.request.urlopen(req1, timeout=3)
            res_json1 = json.loads(res1.read().decode('utf-8'))
            is_cn = res_json1.get('country', '') == 'CN'
        except Exception as e:
            _log.debug('[yf] 国内 IP 判定（接口1）失败: %s', e)
            
        # 2. 尝试 ipwhois.app 作为备用
        if is_cn is None:
            try:
                req2 = urllib.request.Request("https://ipwhois.app/json/?lang=zh-CN", headers={'User-Agent': 'curl/7.68.0'})
                res2 = urllib.request.urlopen(req2, timeout=3)
                res_json2 = json.loads(res2.read().decode('utf-8'))
                is_cn = res_json2.get('country_code', '') == 'CN'
            except Exception as e:
                _log.debug('[yf] 国内 IP 判定（接口2）失败: %s', e)
                
        # 3. 如果全部失败，默认当做国内服务器 (置为 True)
        if is_cn is None:
            is_cn = True
            
        writeFile(is_china_file, 'True' if is_cn else 'False')
        return is_cn
    except Exception:
        # 万一整体发生其他异常，默认置为 True
        writeFile(is_china_file, 'True')
        return True


def checkDomainPanel():
    import thisdb
    from flask import Flask, redirect, request, url_for
    
    current_host = getHost()
    domain = thisdb.getOption('panel_domain', default='')
    port = getPanelPort()
    scheme = 'http'

    # 面板 SSL：只把浏览器 302 到 https 当且仅当证书真的可用（与 gunicorn 配置
    # 共用 yf.panelSslState 判定）。配置 open 但证书缺失时 gunicorn 仍在明文 HTTP
    # 上，此时跳 https 就是「无法访问面板」。
    panel_ssl_state = _pkg().panelSslState()
    if panel_ssl_state['ready']:
        scheme = 'https'

    client_ip = getClientIp()
    if client_ip in ['127.0.0.1', 'localhost', '::1']:
        return False

    ip = getHostAddr()
    if isVaildIpV6(ip):
        return False

    # 跳转必须带上安全入口：admin_path 非空时，跳到 `http(s)://ip:port/` 只会看到
    # 「请使用正确的入口登录面板」的死页面（该页本职是把入口藏起来，不会把人导去登录页）。
    admin_path = (thisdb.getOption('admin_path', default='') or '').strip()
    if admin_path and not admin_path.startswith('/'):
        admin_path = '/' + admin_path

    if domain == '':
        if ip in ['127.0.0.1', 'localhost', '::1']:
            return False
        if current_host.strip().lower() != ip.strip().lower():
            to = scheme + "://" + ip + ":" + str(port) + admin_path
            return redirect(to, code=302)
        return False
    else:
        # print(current_host.strip().lower(), domain.strip().lower())
        if current_host.strip().lower() != domain.strip().lower():
            to = scheme + "://" + domain + ":" + str(port) + admin_path
            return redirect(to, code=302)
    return False


def getObjectByJson(data):
    import json
    return json.loads(data)


def getOsName():
    cmd = "cat /etc/*-release | grep PRETTY_NAME |awk -F = '{print $2}' | awk -F '\"' '{print $2}'| awk '{print $1}'"
    data = execShell(cmd)
    return data[0].strip().lower()


def getOsID():
    cmd = "cat /etc/*-release | grep VERSION_ID | awk -F = '{print $2}' | awk -F '\"' '{print $2}'"
    data = execShell(cmd)
    return data[0].strip()


_CPU_TYPE_CACHE = None


def getCpuType():
    global _CPU_TYPE_CACHE
    if _CPU_TYPE_CACHE is not None:
        return _CPU_TYPE_CACHE
    cpuType = ''
    if isAppleSystem():
        cmd = "system_profiler SPHardwareDataType | grep 'Processor Name' | awk -F ':' '{print $2}'"
        cpuinfo = execShell(cmd)
        _CPU_TYPE_CACHE = cpuinfo[0].strip()
        return _CPU_TYPE_CACHE

    current_os = getOs()
    if current_os.startswith('freebsd'):
        cmd = "sysctl -a | egrep -i 'hw.model' | awk -F ':' '{print $2}'"
        cpuinfo = execShell(cmd)
        _CPU_TYPE_CACHE = cpuinfo[0].strip()
        return _CPU_TYPE_CACHE

    # 取CPU类型
    if not os.path.exists('/proc/cpuinfo'):
        _CPU_TYPE_CACHE = 'Intel/AMD CPU'
        return _CPU_TYPE_CACHE
    with open('/proc/cpuinfo', 'r', encoding='utf-8', errors='ignore') as _f:
        cpuinfo = _f.read()
    rep = "model\\s+name\\s+:\\s+(.+)"
    tmp = re.search(rep, cpuinfo, re.I)
    if tmp:
        cpuType = tmp.groups()[0]
    else:
        cpuinfo = execShell('LANG="en_US.UTF-8" && lscpu')[0]
        rep = "Model\\s+name:\\s+(.+)"
        tmp = re.search(rep, cpuinfo, re.I)
        if tmp:
            cpuType = tmp.groups()[0]
    _CPU_TYPE_CACHE = cpuType
    return cpuType


def getStaticJson(name="public"):
    lang = getLanguage()
    file = 'static/language/' + lang + '/' + name + '.json'
    if not os.path.exists(file):
        file = 'static/language/zh-CN/' + name + '.json'
    return file


# 获取系统温度
def getSystemDeviceTemperature():
    import psutil
    if not hasattr(psutil, "sensors_temperatures"):
        return False, "platform not supported"
    temps = psutil.sensors_temperatures()
    if not temps:
        return False, "can't read any temperature"
    for name, entries in temps.items():
        for entry in entries:
            return True, entry.label
            # print("%-20s %s °C (high = %s °C, critical = %s °C)" % (
            #     entry.label or name, entry.current, entry.high,
            #     entry.critical))
    return False, ""


def getPage(args, result='1,2,3,4,5,8'):
    data = getPageObject(args, result)
    return data[0]


def getPageObject(args, result='1,2,3,4,5,8'):
    # 取分页
    from utils import page
    # 实例化分页类
    page = page.Page()
    info = {}

    # 分页参数最终都要 int():旧实现直接 int() 表单原值,任何页面传入 `p=abc`/`row=abc`
    # 都会抛 ValueError -> 500(`/files/get_dir` 的 p=abc 实测过一次)。这里统一容错并夹住
    # 下界(row=0 会在 __GetCountPage 里除零),避免每个调用方各自兜底;页码越界仍由
    # page.Page 夹到 [1, 总页数]。
    def _int_arg(value, default):
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return default

    info['count'] = max(0, _int_arg(args.get('count', 0), 0))
    info['row'] = max(1, _int_arg(args.get('row', 10), 10))
    info['p'] = _int_arg(args.get('p', 1), 1)
    info['uri'] = {}
    info['return_js'] = ''
    if 'tojs' in args:
        # tojs 会被 utils/page.py 原样拼进 onclick='<tojs>(n)' 的 HTML 属性，
        # 带引号/尖括号即可闭合属性注入标签（反射型 XSS），只接受 JS 标识符
        tojs = str(args['tojs'] or '').strip()
        if re.match(r'^[A-Za-z_$][A-Za-z0-9_$]*(\.[A-Za-z_$][A-Za-z0-9_$]*)*$', tojs):
            info['return_js'] = tojs

    if 'args_tpl' in args:
        info['args_tpl'] = args['args_tpl']

    return (page.GetPage(info, result), page)


def isDocker():
    return os.path.exists('/.dockerenv')


def isSupportHttp3(version):
    if not version:
        return False
    ver_str = str(version).strip().lower()
    if ver_str.startswith('rtmp'):
        return True
    # 语义化版本比较：OpenResty >= 1.25（对应 Nginx >= 1.25.1）原生支持 HTTP/3 与独立 `http2 on;` 指令，
    # 避免硬编码 1.25/1.27/1.29 漏掉 1.31.x 及未来所有新版本。
    parts = re.findall(r'\d+', ver_str)
    if len(parts) >= 2:
        try:
            return (int(parts[0]), int(parts[1])) >= (1, 25)
        except ValueError:
            return False
    return False


def isVhostHasReuseport():
    vhost_dir = getServerDir() + '/web_conf/nginx/vhost'
    if not os.path.exists(vhost_dir):
        return False
    try:
        for filename in os.listdir(vhost_dir):
            if filename.endswith('.conf'):
                filepath = os.path.join(vhost_dir, filename)
                content = readFile(filepath)
                if content and 'quic reuseport' in content:
                    return True
    except Exception as _e:
        _log.debug('[yf] 读取 nginx 配置判断 QUIC 失败: %s', _e)
    
    return False


def fileNameCheck(filename):
    f_strs = [';', '&', '<', '>']
    for fs in f_strs:
        if filename.find(fs) != -1:
            return False
    return True


# 获取证书名称
def getCertName(certPath):
    if not certPath:
        return None
    cert_content = None
    if isinstance(certPath, str) and '-----BEGIN CERTIFICATE-----' in certPath:
        cert_content = certPath
    elif os.path.exists(certPath):
        cert_content = readFile(certPath)
    if not cert_content:
        return None

    # 1. 优先使用标准权威的 cryptography.x509 解析
    try:
        from cryptography import x509
        from cryptography.x509.oid import NameOID, ExtensionOID
        import datetime

        cert_bytes = cert_content.encode('utf-8') if isinstance(cert_content, str) else cert_content
        cert = x509.load_pem_x509_certificate(cert_bytes)
        result = {}

        cn_attrs = cert.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)
        o_attrs = cert.issuer.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
        result['issuer'] = cn_attrs[0].value if cn_attrs else (o_attrs[0].value if o_attrs else '')
        result['issuer_o'] = o_attrs[0].value if o_attrs else (cn_attrs[0].value if cn_attrs else '')

        if hasattr(cert, 'not_valid_after_utc'):
            not_after = cert.not_valid_after_utc
            not_before = cert.not_valid_before_utc
            now = datetime.datetime.now(datetime.timezone.utc)
        else:
            not_after = cert.not_valid_after
            not_before = cert.not_valid_before
            now = datetime.datetime.utcnow()

        result['notAfter'] = not_after.strftime('%Y-%m-%d')
        result['notBefore'] = not_before.strftime('%Y-%m-%d')

        result['dns'] = []
        try:
            san_ext = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME)
            for name in san_ext.value:
                if isinstance(name, x509.DNSName):
                    result['dns'].append(name.value)
                elif isinstance(name, x509.IPAddress):
                    result['dns'].append(str(name.value))
        except Exception as _e_san:
            writeFileLog('[cert] 解析SAN扩展异常: %s' % _e_san)

        subj_cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
        if subj_cn:
            result['subject'] = subj_cn[0].value
            if not result['dns']:
                result['dns'].append(result['subject'])
        elif result['dns']:
            result['subject'] = result['dns'][0]
        else:
            result['subject'] = ''

        diff_seconds = (not_after - now).total_seconds()
        result['endtime'] = int(diff_seconds / 86400)
        return result
    except Exception as e_crypto:
        writeFileLog('[cert] cryptography解析异常回退: %s' % e_crypto)

    # 2. 兜底回退：使用 OpenSSL.crypto（防御性容错）
    try:
        import OpenSSL
        import re as _re
        result = {}
        cert_data = cert_content.encode('utf-8') if isinstance(cert_content, str) else cert_content
        x509 = OpenSSL.crypto.load_certificate(OpenSSL.crypto.FILETYPE_PEM, cert_data)
        
        # 取产品名称
        issuer = x509.get_issuer()
        result['issuer'] = ''
        if hasattr(issuer, 'CN') and issuer.CN:
            result['issuer'] = issuer.CN
        if not result['issuer']:
            issue_comp = issuer.get_components() or []
            for iss in issue_comp:
                if iss[0] in [b'CN', 'CN']:
                    result['issuer'] = iss[1].decode() if isinstance(iss[1], bytes) else str(iss[1])
                    break
        if not result['issuer'] and hasattr(issuer, 'O') and issuer.O:
            result['issuer'] = issuer.O

        # 取证书分类（Organization）
        result['issuer_o'] = ''
        if hasattr(issuer, 'O') and issuer.O:
            result['issuer_o'] = issuer.O
        if not result['issuer_o']:
            issue_comp = issuer.get_components() or []
            for iss in issue_comp:
                if iss[0] in [b'O', 'O']:
                    result['issuer_o'] = iss[1].decode() if isinstance(iss[1], bytes) else str(iss[1])
                    break

        def _clean_date_str(raw):
            if isinstance(raw, bytes):
                raw = raw.decode('utf-8', errors='ignore')
            raw = str(raw).rstrip('Z')
            m = _re.search(r"(\d{4})(\d{2})(\d{2})", raw)
            if m:
                return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            return ''

        # 取到期时间与申请时间
        result['notAfter'] = _clean_date_str(x509.get_notAfter())
        result['notBefore'] = _clean_date_str(x509.get_notBefore())

        # 取可选名称
        result['dns'] = []
        for i in range(x509.get_extension_count()):
            s_name = x509.get_extension(i)
            if s_name.get_short_name() in [b'subjectAltName', 'subjectAltName']:
                s_dns = str(s_name).split(',')
                for d in s_dns:
                    d_clean = d.strip()
                    if ':' in d_clean:
                        parts = d_clean.split(':', 1)
                        if len(parts) > 1 and parts[1].strip():
                            result['dns'].append(parts[1].strip())

        subject = x509.get_subject().get_components() or []
        subj_dict = {}
        for sub in subject:
            k = sub[0].decode() if isinstance(sub[0], bytes) else str(sub[0])
            v = sub[1].decode() if isinstance(sub[1], bytes) else str(sub[1])
            subj_dict[k] = v

        if 'CN' in subj_dict:
            result['subject'] = subj_dict['CN']
            if not result['dns']:
                result['dns'].append(result['subject'])
        elif result['dns']:
            result['subject'] = result['dns'][0]
        else:
            result['subject'] = ''

        if result['notAfter']:
            target_ts = time.mktime(time.strptime(result['notAfter'], "%Y-%m-%d"))
            result['endtime'] = int((target_ts - time.time()) / 86400)
        else:
            result['endtime'] = -1

        return result
    except Exception as e:
        writeFileLog(getTracebackInfo())
        return None
