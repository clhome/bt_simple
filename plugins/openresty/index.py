# coding:utf-8

import sys
import io
import os
import time
import json
import threading
import subprocess
import signal
import re


web_dir = os.getcwd() + "/web"
if os.path.exists(web_dir):
    sys.path.append(web_dir)
    os.chdir(web_dir)

import core.yf as yf
import logging

_log = logging.getLogger('yf.openresty')

app_debug = False
if yf.isAppleSystem():
    app_debug = True


def getPluginName():
    return 'openresty'


def getPluginDir():
    return yf.getPluginDir() + '/' + getPluginName()


def getServerDir():
    return yf.getServerDir() + '/' + getPluginName()


def getRestyBin():
    return getServerDir() + '/nginx/sbin/nginx'


def isInstalled():
    # 判据用主程序 nginx 是否存在，而不是安装目录是否存在：confReplace() 会写出
    # nginx/conf/nginx.conf，让空目录看起来「已安装」，随后 initDreplace 就在没有
    # 二进制的情况下伪造出 init.d 脚本与 systemd unit（与 C01 apache 同源缺陷）。
    return os.path.exists(getRestyBin())


def getInitDFile():
    current_os = yf.getOs()
    if current_os == 'darwin':
        return '/tmp/' + getPluginName()

    if current_os.startswith('freebsd'):
        return '/etc/rc.d/' + getPluginName()

    return '/etc/init.d/' + getPluginName()


def getArgs():
    # utils/plugin.py::run() 把前端序列化后的 args 作为**一个** argv 传进来
    # （cmd_list=[python, path, func, version?, args]），所以必须优先按 JSON 解析；
    # 旧实现的 `k:v` 回退在畸形 argv（无冒号 / 非对象）上直接 IndexError，整段
    # traceback 回给前端；version 单独成 argv 时也会被误当参数。
    args = sys.argv[2:]
    tmp = {}
    for raw in args:
        val = str(raw).strip()
        if not val:
            continue
        if val.startswith('{') and val.endswith('}'):
            try:
                parsed = json.loads(val)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                tmp.update({str(k).strip(): str(v).strip() for k, v in parsed.items()})
                continue
        parts = val.strip('{').strip('}').split(':', 1)
        if len(parts) == 2:
            k = parts[0].strip().strip('"').strip("'").strip('\\')
            v = parts[1].strip().strip('"').strip("'").strip('\\')
            if k:
                tmp[k] = v
    return tmp


def checkArgs(data, ck=[]):
    for i in range(len(ck)):
        if not ck[i] in data:
            return (False, yf.returnJson(False, '缺少必要参数: ' + ck[i]))
    return (True, yf.returnJson(True, 'ok'))


def clearTemp():
    path_bin = getServerDir() + "/nginx"
    yf.removeDir(path_bin + '/client_body_temp')
    yf.removeDir(path_bin + '/fastcgi_temp')
    yf.removeDir(path_bin + '/proxy_temp')
    yf.removeDir(path_bin + '/scgi_temp')
    yf.removeDir(path_bin + '/uwsgi_temp')


def getConf():
    path = getServerDir() + "/nginx/conf/nginx.conf"
    return path


def healGzipConf(content):
    need_write = False
    # 1. 升级/补齐 gzip_proxied any;
    proxied_pattern = r'gzip_proxied\s+[^;\n\r]+;'
    if re.search(proxied_pattern, content):
        if not re.search(r'gzip_proxied\s+any\s*;', content):
            content = re.sub(proxied_pattern, 'gzip_proxied   any;', content)
            need_write = True
    elif re.search(r'\bgzip\s+(on|off)\s*;', content):
        content = re.sub(r'(\bgzip\s+(?:on|off)\s*;)', r'\1\n    gzip_proxied   any;', content, count=1)
        need_write = True

    # 2. 补齐 gzip_static on;
    if not re.search(r'\bgzip_static\s+(on|off|always)\s*;', content):
        if re.search(r'gzip_proxied\s+any\s*;', content):
            content = re.sub(r'(gzip_proxied\s+any\s*;)', r'\1\n    gzip_static    on;', content, count=1)
            need_write = True
        elif re.search(r'\bgzip\s+(on|off)\s*;', content):
            content = re.sub(r'(\bgzip\s+(?:on|off)\s*;)', r'\1\n    gzip_static    on;', content, count=1)
            need_write = True

    return content, need_write


def healServerHeader(content):
    need_write = False
    # 前置守护判断：纯 C 子串快速命中，未包含旧标识时耗时不足 0.01ms，零额外开销
    if 'mdserver-web' in content:
        pattern = r'more_set_headers\s+["\']Server:\s*mdserver-web["\']\s*;'
        if re.search(pattern, content):
            content = re.sub(pattern, 'more_set_headers "Server: Yufeng-Panel";', content)
            need_write = True
    return content, need_write


def _getInstalledVersion():
    try:
        ver_file = getServerDir() + '/version.pl'
        if os.path.exists(ver_file):
            ver = yf.readFile(ver_file)
            if ver:
                return str(ver).strip()
    except Exception as _e:
        _log.debug('[openresty] 读取 version.pl 异常已忽略: %s', _e)
    return ''


def healVhostHttp2Content(content):
    """将已弃用的 `listen 443 ssl http2;` 幂等迁移为 `listen 443 ssl;` + `http2 on;`。

    仅处理非注释行的 443 监听，保留 default_server 等附加选项；未命中时零修改。
    """
    if not content or 'http2' not in content:
        return content, False

    pattern = re.compile(
        r'^([ \t]*listen[ \t]+(?:\[::\]:)?443[ \t]+[^;\n\r]*?\bssl\b)[ \t]+http2\b([^;\n\r]*;)',
        re.MULTILINE,
    )
    new_content, count = pattern.subn(r'\1\2', content)
    if count == 0:
        return content, False

    # 若尚未存在独立的 `http2 on/off;` 指令，则在最后一条 443 ssl 监听行后补一行 `http2 on;`
    if not re.search(r'^[ \t]*http2[ \t]+(?:on|off)[ \t]*;', new_content, re.MULTILINE):
        listen_matches = list(re.finditer(
            r'^([ \t]*)listen[ \t]+(?:\[::\]:)?443[ \t]+[^;\n\r]*?\bssl\b[^;\n\r]*;',
            new_content,
            re.MULTILINE,
        ))
        if listen_matches:
            last_m = listen_matches[-1]
            indent = last_m.group(1) or '\t'
            insert_pos = last_m.end()
            new_content = (
                new_content[:insert_pos]
                + '\n' + indent + 'http2 on;'
                + new_content[insert_pos:]
            )

    return new_content, (new_content != content)


def healVhostHttp2Conf():
    """OpenResty >= 1.25 时自动修复旧站点 vhost 中的 `listen ... http2` 弃用语法。"""
    try:
        version = _getInstalledVersion()
        if not version or not yf.isSupportHttp3(version):
            return
        vhost_dir = os.path.join(yf.getServerDir(), 'web_conf', 'nginx', 'vhost')
        if not os.path.isdir(vhost_dir):
            return
        for fname in os.listdir(vhost_dir):
            if not fname.endswith('.conf'):
                continue
            fpath = os.path.join(vhost_dir, fname)
            if not os.path.isfile(fpath):
                continue
            content = yf.readFile(fpath)
            if not content or 'http2' not in content:
                continue
            healed, changed = healVhostHttp2Content(content)
            if changed:
                yf.writeFile(fpath, healed)
    except Exception as _e:
        _log.debug('[openresty] healVhostHttp2Conf 异常已忽略: %s', _e)


def confSelfHeal():
    try:
        conf_file = getConf()
        if os.path.exists(conf_file):
            content = yf.readFile(conf_file)
            need_write = False
            
            # 智能将 error_log 级别从 cri/crit 修正并升级为通用且利于诊断 of error;，杜绝崩溃日志被高过滤遮蔽
            pattern = r'(error_log\s+[^;;\n\r]+?)\b(cri|crit)\b\s*;?'
            if re.search(pattern, content):
                content = re.sub(pattern, r'\1error;', content)
                need_write = True

            # 智能升级与补齐 Gzip 代理传输及预压缩静态文件优化配置
            content, gzip_healed = healGzipConf(content)
            if gzip_healed:
                need_write = True

            # 智能纠正旧版 mdserver-web 遗留的 Server 响应头，统一替换为 Yufeng-Panel（0 额外 I/O）
            content, header_healed = healServerHeader(content)
            if header_healed:
                need_write = True
                
            if need_write:
                yf.writeFile(conf_file, content)
        
        # 执行目录权限与属主自愈，防止降权到 www 后 worker 进程写入 logs/temp 失败崩溃
        directoryPermissionSelfHeal()

        # OpenResty >= 1.25 时幂等迁移旧 vhost 中的 `listen ... http2` 弃用语法，消除刷屏 warn
        healVhostHttp2Conf()

        # 深度解耦自愈：若 OP 高性能防火墙 (OpenStar) 未安装或已被物理删除，则在此自动清理残留挂载，以杜绝 dofile init.lua 失败导致 OpenResty 启动崩溃
        openstar_dir = yf.getServerDir() + '/openstar'
        lua_conf_dir = yf.getServerDir() + '/web_conf/nginx/lua'
        if not os.path.exists(openstar_dir):
            openstar_removes = [
                os.path.join(lua_conf_dir, 'init_by_lua_file', 'openstar_init_preload.lua'),
                os.path.join(lua_conf_dir, 'init_worker_by_lua_file', 'openstar_init_worker.lua'),
                os.path.join(lua_conf_dir, 'access_by_lua_file', 'openstar_access.lua'),
                yf.getServerDir() + '/web_conf/nginx/vhost/openstar.conf'
            ]
            need_remake = False
            for r_path in openstar_removes:
                if os.path.exists(r_path):
                    try:
                        os.remove(r_path)
                        need_remake = True
                    except Exception as e:
                        _log.debug('[openresty] confSelfHeal 异常已忽略: %s', e)
            if need_remake:
                yf.opLuaMakeAll()
    except Exception as e:
        _log.debug('[openresty] confSelfHeal 异常已忽略: %s', e)


def _dirNeedsPermFix(path, target_uid, target_gid):
    """基于 os.stat 的 O(1) 权限检查，避免每次 reload 递归 chown/chmod 整个缓存与日志目录。"""
    if target_uid is None or target_gid is None:
        return True
    try:
        st = os.stat(path)
        if st.st_uid != target_uid or st.st_gid != target_gid:
            return True
        if (st.st_mode & 0o777) != 0o755:
            return True
        return False
    except OSError:
        return True


def directoryPermissionSelfHeal():
    try:
        user = 'www'
        user_group = 'www'
        
        # 兼容 macOS/FreeBSD 等非 Linux 系统
        current_os = yf.getOs()
        if current_os == 'darwin':
            user = 'root'
            user_group = 'staff'

        target_uid = None
        target_gid = None
        try:
            import pwd
            import grp
            target_uid = pwd.getpwnam(user).pw_uid
            target_gid = grp.getgrnam(user_group).gr_gid
        except Exception as _e:
            _log.debug('[openresty] 解析用户组 uid/gid 异常已回退: %s', _e)
            
        nginx_dir = getServerDir() + "/nginx"
        if os.path.exists(nginx_dir):
            # 定义所有降权后必须可写的 temp 与 log 目录
            target_dirs = [
                nginx_dir + "/logs",
                nginx_dir + "/client_body_temp",
                nginx_dir + "/fastcgi_temp",
                nginx_dir + "/proxy_temp",
                nginx_dir + "/scgi_temp",
                nginx_dir + "/uwsgi_temp",
                nginx_dir + "/proxy_cache_temp",
                nginx_dir + "/fastcgi_cache_temp"
            ]
            for d in target_dirs:
                created = False
                if not os.path.exists(d):
                    os.makedirs(d, exist_ok=True)
                    created = True
                if created or _dirNeedsPermFix(d, target_uid, target_gid):
                    yf.safeExecShell(['chown', '-R', f'{user}:{user_group}', d])
                    yf.safeExecShell(['chmod', '-R', '755', d])

            # 自动计算并加固全局站点日志目录 wwwlogs，防止虚拟主机因无写权限闪退且无 error.log 记录
            try:
                wwwlogs_dir = os.path.abspath(yf.getServerDir() + "/../wwwlogs")
                created = False
                if not os.path.exists(wwwlogs_dir):
                    os.makedirs(wwwlogs_dir, exist_ok=True)
                    created = True
                if created or _dirNeedsPermFix(wwwlogs_dir, target_uid, target_gid):
                    yf.safeExecShell(['chown', '-R', f'{user}:{user_group}', wwwlogs_dir])
                    yf.safeExecShell(['chmod', '-R', '755', wwwlogs_dir])
            except Exception as _e:
                _log.debug('[openresty] directoryPermissionSelfHeal 异常已忽略: %s', _e)
    except Exception as e:
        _log.debug('[openresty] directoryPermissionSelfHeal 异常已忽略: %s', e)


def getPortPids(port=80):
    """返回监听指定端口的所有进程 PID 列表（去重保序），避免单 PID 清理漏掉 worker 孤儿进程。"""
    pids = []
    seen = set()
    try:
        # 优先使用 ss
        res = yf.execShell("ss -tpln")
        if res[0] == '' or res[1] != '':
            res = yf.execShell("netstat -tpln")

        lines = res[0].split('\n')
        port_tokens = (':%s ' % port, ':%s\t' % port, '.:%s ' % port)
        for line in lines:
            if any(tok in line for tok in port_tokens):
                matched = [int(m) for m in re.findall(r'pid=(\d+)', line)]
                if not matched:
                    matched = [int(m) for m in re.findall(r'(\d+)/[\w.-]+', line)]
                for pid in matched:
                    if pid > 1 and pid not in seen:
                        seen.add(pid)
                        pids.append(pid)
    except Exception as e:
        _log.debug('[openresty] getPortPids 异常已忽略: %s', e)
    return pids


def getPortPid(port=80):
    pids = getPortPids(port)
    return pids[0] if pids else None


def _isSystemdActive():
    rc, _out, _err = yf.execShellRc('systemctl is-active --quiet openresty')
    return rc == 0


def _findPortConflicts(ports=(80, 443)):
    """检查给定端口占用情况。

    返回三元组 (kind, detail, nginx_pids):
    - kind == 'foreign': 存在非 nginx/openresty 进程占用，detail 为 (port, pname, pid)
    - kind == 'nginx': 仅被 nginx/openresty 进程占用，nginx_pids 为全部监听 PID
    - kind == 'free': 端口均未被占用
    """
    nginx_pids = []
    seen = set()
    for port in ports:
        for pid in getPortPids(port):
            pname = getProcessName(pid)
            if pname not in ('nginx', 'openresty'):
                return 'foreign', (port, pname, pid), []
            if pid not in seen:
                seen.add(pid)
                nginx_pids.append(pid)
    if nginx_pids:
        return 'nginx', None, nginx_pids
    return 'free', None, []


def _stopOrphanOpenresty(pids, ports=(80, 443)):
    """优雅清理脱管残留的 nginx/openresty 进程组（先 SIGTERM 再 SIGKILL，杜绝孤儿 worker）。"""
    if not pids:
        return
    # 尝试补充 master PPID，确保 master 与 worker 同步清理
    all_pids = list(pids)
    seen = set(all_pids)
    for pid in list(all_pids):
        try:
            stat_path = f'/proc/{pid}/stat'
            if os.path.exists(stat_path):
                raw = yf.readFile(stat_path) or ''
                rparen = raw.rfind(')')
                if rparen != -1:
                    fields = raw[rparen + 2:].split()
                    if len(fields) >= 2 and fields[1].isdigit():
                        ppid = int(fields[1])
                        if ppid > 1 and ppid not in seen and getProcessName(ppid) in ('nginx', 'openresty'):
                            seen.add(ppid)
                            all_pids.append(ppid)
        except Exception as _e:
            _log.debug('[openresty] 读取进程 %s stat 异常已忽略: %s', pid, _e)

    def _send_sig(target_pids, sig):
        for target_pid in target_pids:
            try:
                os.kill(target_pid, sig)
            except ProcessLookupError:
                continue
            except Exception as _e:
                _log.debug('[openresty] 向进程 %s 发送信号 %s 异常已忽略: %s', target_pid, sig, _e)

    _send_sig(all_pids, signal.SIGTERM)

    # 最多等待 5 秒让旧进程优雅排空连接并释放 80/443 端口（避免新进程撞上正在退出的旧进程）
    for _ in range(25):
        time.sleep(0.2)
        kind, _detail, remain = _findPortConflicts(ports)
        if kind != 'nginx' or not remain:
            return

    # 仍有残留则整组强制清理
    kind, _detail, remain = _findPortConflicts(ports)
    if kind == 'nginx' and remain:
        sigkill = getattr(signal, 'SIGKILL', signal.SIGTERM)
        _send_sig(sorted(set(remain + all_pids)), sigkill)
        time.sleep(0.3)


def getProcessName(pid):
    try:
        comm_file = f"/proc/{pid}/comm"
        if os.path.exists(comm_file):
            return yf.readFile(comm_file).strip()
    except Exception as _e:
        _log.debug('[openresty] getProcessName 异常已忽略: %s', _e)
    return "unknown"


def getSystemdErrorDetail():
    detail = ""
    try:
        res = yf.execShell("journalctl -n 20 -u openresty --no-pager")
        if res[0] != '':
            detail += "\n[系统服务日志明细]:\n" + res[0]
    except Exception as _e:
        _log.debug('[openresty] getSystemdErrorDetail 异常已忽略: %s', _e)

    try:
        err_log_file = getServerDir() + '/nginx/logs/error.log'
        if os.path.exists(err_log_file):
            log_content = yf.readFile(err_log_file)
            if log_content:
                lines = log_content.strip().split('\n')
                last_lines = lines[-20:]
                detail += "\n[OpenResty 错误日志明细 (error.log)]:\n" + "\n".join(last_lines)
    except Exception as _e:
        _log.debug('[openresty] getSystemdErrorDetail 异常已忽略: %s', _e)

    return detail


def getConfTpl():
    path = getPluginDir() + '/conf/nginx.conf'
    return path


def checkModuleSupport(module_name):
    ng_exe = getServerDir() + "/nginx/sbin/nginx"
    if not os.path.exists(ng_exe):
        return False
    try:
        import subprocess
        p = subprocess.Popen([ng_exe, "-V"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, err = p.communicate()
        conf_str = (out.decode('utf-8', errors='ignore') + err.decode('utf-8', errors='ignore')).lower()
        return module_name.lower() in conf_str
    except Exception as e:
        return False


def getOs():
    data = {}
    data['os'] = yf.getOs()
    ng_exe_bin = getServerDir() + "/nginx/sbin/nginx"

    # if yf.isAppleSystem():
    #     data['auth'] = True
    #     return yf.getJson(data)

    if checkAuthEq(ng_exe_bin, 'root'):
        data['auth'] = True
    else:
        data['auth'] = False
    return yf.getJson(data)


def getInitDTpl():
    path = getPluginDir() + "/init.d/nginx.tpl"
    return path


def getPidFile():
    file = getConf()
    content = yf.readFile(file)
    # yf.readFile 读不到返回 False（不是空串），且配置里可能没有 pid 指令，
    # 旧实现两处都会抛异常（TypeError / AttributeError）回给前端。
    if not content:
        return None
    rep = r'(?:^|\n)\s*pid\s+([^;\r\n]+);'
    tmp = re.search(rep, content)
    if not tmp:
        return None
    return tmp.groups()[0].strip()


def getFileOwner(filename):
    import pwd
    stat = os.lstat(filename)
    uid = stat.st_uid
    pw = pwd.getpwuid(uid)
    return pw.pw_name


def checkAuthEq(file, owner='root'):
    fowner = getFileOwner(file)
    if (fowner == owner):
        return True
    return False


def confReplace():
    service_path = yf.getServerDir()
    content = yf.readFile(getConfTpl())
    # yf.readFile 读不到返回 False（不是空串），直接 .replace() 会 AttributeError
    if not content:
        return False
    content = content.replace('{$SERVER_PATH}', service_path)

    user = 'www'
    user_group = 'www'

    current_os = yf.getOs()
    if current_os == 'darwin':
        # macosx do
        import getpass
        try:
            user = os.environ.get('SUDO_USER') or getpass.getuser()
        except Exception:
            user = 'root'
        user_group = 'staff'
        content = content.replace('{$EVENT_MODEL}', 'kqueue')
    elif current_os.startswith('freebsd'):
        content = content.replace('{$EVENT_MODEL}', 'kqueue')
    else:
        content = content.replace('{$EVENT_MODEL}', 'epoll')

    content = content.replace('{$OS_USER}', user)
    content = content.replace('{$OS_USER_GROUP}', user_group)

    # 模块支持自适应安全检测：若当前二进制未编译 brotli 或 zstd 模块，自动安全降级为 off，防启动崩溃
    if not checkModuleSupport('brotli'):
        content = re.sub(r'brotli\s+on\s*;', 'brotli off;', content)
    if not checkModuleSupport('zstd'):
        content = re.sub(r'zstd\s+on\s*;', 'zstd off;', content)

    # 主配置文件
    nconf = getServerDir() + '/nginx/conf/nginx.conf'
    yf.writeFile(nconf, content)

    # lua配置
    lua_conf_dir = yf.getServerDir() + '/web_conf/nginx/lua'
    if not os.path.exists(lua_conf_dir):
        yf.makeDirs(lua_conf_dir)

    lua_conf = lua_conf_dir + '/lua.conf'
    lua_conf_tpl = getPluginDir() + '/conf/lua.conf'
    lua_content = yf.readFile(lua_conf_tpl)
    lua_content = lua_content.replace('{$SERVER_PATH}', service_path)
    yf.writeFile(lua_conf, lua_content)

    empty_lua = lua_conf_dir + '/empty.lua'
    if not os.path.exists(empty_lua):
        yf.writeFile(empty_lua, '')

    # 物理清除废弃防火墙 op_waf 残留挂载文件及配置，防止未物理清理彻底时失效的 require 模块阻碍正常启动
    opwaf_removes = [
        os.path.join(lua_conf_dir, 'access_by_lua_file', 'opwaf_init.lua'),
        os.path.join(lua_conf_dir, 'init_worker_by_lua_file', 'opwaf_init_worker.lua'),
        os.path.join(lua_conf_dir, 'init_by_lua_file', 'waf_init_preload.lua'),
        yf.getServerDir() + '/web_conf/nginx/vhost/opwaf.conf'
    ]
    for r_path in opwaf_removes:
        if os.path.exists(r_path):
            try:
                os.remove(r_path)
            except Exception as e:
                _log.debug('[openresty] confReplace 异常已忽略: %s', e)

    # 深度解耦自愈：若 OP 高性能防火墙 (OpenStar) 未安装或已被物理删除，则在此自动清理残留挂载，以杜绝 dofile init.lua 失败导致 OpenResty 启动崩溃
    openstar_dir = yf.getServerDir() + '/openstar'
    if not os.path.exists(openstar_dir):
        openstar_removes = [
            os.path.join(lua_conf_dir, 'init_by_lua_file', 'openstar_init_preload.lua'),
            os.path.join(lua_conf_dir, 'init_worker_by_lua_file', 'openstar_init_worker.lua'),
            os.path.join(lua_conf_dir, 'access_by_lua_file', 'openstar_access.lua'),
            yf.getServerDir() + '/web_conf/nginx/vhost/openstar.conf'
        ]
        for r_path in openstar_removes:
            if os.path.exists(r_path):
                try:
                    os.remove(r_path)
                except Exception as e:
                    _log.debug('[openresty] confReplace 异常已忽略: %s', e)

    yf.opLuaMakeAll()

    # 静态配置
    php_conf = yf.getServerDir() + '/web_conf/php/conf'
    if not os.path.exists(php_conf):
        yf.makeDirs(php_conf)
    static_conf = yf.getServerDir() + '/web_conf/php/conf/enable-php-00.conf'
    if not os.path.exists(static_conf):
        yf.writeFile(static_conf, 'set $PHP_ENV 0;')

    # 修复孤儿 PHP 配置引用，杜绝历史站点因删除了 PHP 版本导致 Nginx 启动失败
    if hasattr(yf, 'repairMissingPhpConfStubs'):
        yf.repairMissingPhpConfStubs()

    # vhost
    vhost_dir = yf.getServerDir() + '/web_conf/nginx/vhost'
    vhost_tpl_dir = getPluginDir() + '/conf/vhost'
    if not os.path.exists(vhost_dir):
        yf.makeDirs(vhost_dir)

    vhost_list = ['0.websocket.conf', '0.nginx_status.conf']
    for f in vhost_list:
        a_conf = vhost_dir + '/' + f
        a_conf_tpl = vhost_tpl_dir + '/' + f
        if not os.path.exists(a_conf):
            yf.writeFile(a_conf, yf.readFile(a_conf_tpl))

    # copy resty lib
    src_resty_dir = getPluginDir()+'/resty/*'
    dst_resty_dir = getServerDir()+'/lualib/resty'
    yf.execShell('cp -rf ' + src_resty_dir + ' ' + dst_resty_dir)
    return True


def initDreplace():

    file_tpl = getInitDTpl()
    service_path = yf.getServerDir()

    initD_path = getServerDir() + '/init.d'

    # openresty 未安装：不得伪造安装产物（init.d 脚本 / systemd unit）。旧实现在这里
    # `print("ok"); exit(0)` —— start/stop/restart 对未安装的 openresty 也回 ok（假启动），
    # 而 reload 会先经 confReplace 建出 nginx/conf 目录，再一路生成 systemd unit。
    if not isInstalled():
        return None

    # init.d
    file_bin = initD_path + '/' + getPluginName()
    if not os.path.exists(initD_path):
        os.mkdir(initD_path)

        # initd replace
        content = yf.readFile(file_tpl)
        if not content:
            return None
        content = content.replace('{$SERVER_PATH}', service_path)
        yf.writeFile(file_bin, content)
        yf.execShell('chmod +x ' + file_bin)

        # config replace
        confReplace()

    # give nginx root permission
    ng_exe_bin = getRestyBin()
    if not checkAuthEq(ng_exe_bin, 'root'):
        user = 'www'
        user_group = 'www'
        current_os = yf.getOs()
        if current_os == 'darwin':
            user = 'root'
            user_group = 'staff'
        args = getArgs()
        if not 'pwd' in args:
            print("权限不足，需要认证启动!")
            exit(0)

        sudoPwd = args['pwd']
        # 通过 stdin 管道传递 sudo 密码，禁止将密码拼入命令行参数（防 ps aux 泄露与命令注入）
        import subprocess as _sp
        _sudo_input = (str(sudoPwd) + '\n').encode('utf-8')
        _sp.run(['sudo', '-S', 'chown', '-R', f'{user}:{user_group}', ng_exe_bin],
                input=_sudo_input, stdout=_sp.PIPE, stderr=_sp.PIPE, timeout=30)
        _sp.run(['sudo', '-S', 'chmod', '755', ng_exe_bin],
                input=_sudo_input, stdout=_sp.PIPE, stderr=_sp.PIPE, timeout=30)
        _sp.run(['sudo', '-S', 'chmod', 'u+s', ng_exe_bin],
                input=_sudo_input, stdout=_sp.PIPE, stderr=_sp.PIPE, timeout=30)

    # systemd
    # /usr/lib/systemd/system
    systemDir = yf.systemdCfgDir()
    systemService = systemDir + '/openresty.service'
    if os.path.exists(systemDir):
        need_write_unit = not os.path.exists(systemService)
        if not need_write_unit:
            existing_unit = yf.readFile(systemService) or ''
            # 旧版 unit 存在 KillMode=process、缺少 PIDFile / StartLimitBurst，
            # 或使用异步 `openresty -s quit`（会在旧进程未退出时就放行 ExecStart 触发 98 端口冲突）时自动升级；
            # 已加固则零写入、零 daemon-reload。
            if (
                'KillMode=process' in existing_unit
                or 'PIDFile=' not in existing_unit
                or 'StartLimitBurst=' not in existing_unit
                or 'openresty -s quit' in existing_unit
            ):
                need_write_unit = True
        if need_write_unit:
            systemServiceTpl = getPluginDir() + '/init.d/openresty.service.tpl'
            se_content = yf.readFile(systemServiceTpl)
            if not se_content:
                return None
            se_content = se_content.replace('{$SERVER_PATH}', service_path)
            yf.writeFile(systemService, se_content)
            yf.execShell('systemctl daemon-reload')

    return file_bin


def status():
    pid_file = getPidFile()
    if not pid_file or not os.path.exists(pid_file):
        return 'stop'
    # pid 文件在进程被强杀后会残留：必须确认该 pid 真的还活着，否则界面会显示
    # 「运行中」而实际已停（假阳性），用户也无法再启动。
    try:
        pid = int(str(yf.readFile(pid_file)).strip())
    except (TypeError, ValueError):
        return 'stop'
    if pid <= 0:
        return 'stop'
    if os.path.isdir('/proc'):
        return 'start' if os.path.exists('/proc/%d' % pid) else 'stop'
    rc, _out, _err = yf.execShellRc('kill -0 %d' % pid)
    return 'start' if rc == 0 else 'stop'


def restyOp(method):
    if not isInstalled():
        return 'ERROR: openresty 未安装'

    # 执行配置语法自愈，杜绝常见语法损坏阻碍启动
    confSelfHeal()

    # 在启动或重启时检查 80/443 端口冲突并自愈：
    # - reload 绝不杀进程（旧实现把 reload 也纳入 kill -9，会强杀 master 制造孤儿 worker）；
    # - 仅当 systemd 未托管（脱管残留）时才优雅清理整组 nginx/openresty 进程，杜绝孤儿进程霸占端口。
    if method in ('start', 'restart'):
        kind, detail, nginx_pids = _findPortConflicts((80, 443))
        if kind == 'foreign' and detail:
            port, pname, pid = detail
            return f"ERROR: 端口 {port} 已被服务 [{pname}] (PID: {pid}) 占用。请先停用该服务后再启动 OpenResty！"
        if kind == 'nginx' and nginx_pids:
            current_os_check = yf.getOs()
            is_systemd_host = current_os_check != 'darwin' and not current_os_check.startswith('freebsd')
            if not is_systemd_host or not _isSystemdActive():
                _stopOrphanOpenresty(nginx_pids, (80, 443))

    file = initDreplace()
    if not file:
        return 'ERROR: openresty 初始化脚本模板缺失'

    # 启动前：配置检测 + 「缺失 PHP 占位配置」自愈（与面板站点管理同一套逻辑）。
    # 为什么不能用裸 `nginx -t`：用户卸载/降级 PHP 之后，站点 vhost 里的
    # `include .../web_conf/php/conf/enable-php-<ver>.conf` 仍指向已不存在的文件。
    # 旧进程带着旧配置还能跑，一旦停服/升级重新读配置，nginx 就直接起不来
    # （真机 2026-11-27：`enable-php-apt7.1.conf` 缺失 → 整站不可用）。
    # checkWebConfig() 会先扫 vhost 补 stub（PHP 已卸载的站点返回 503，而不拖垮全局），
    # 再按 `nginx -t` 报错动态补，最多重试 5 次。
    check_res = yf.checkWebConfig()
    if check_res is not True:
        return str(check_res)

    current_os = yf.getOs()
    if current_os == "darwin":
        data = yf.execShell(file + ' ' + method)
        if data[1] == '':
            return 'ok'
        return data[1]

    if current_os.startswith("freebsd"):
        data = yf.execShell('service openresty ' + method)
        if data[1] == '':
            return 'ok'
        return data[1]

    if method in ('start', 'restart'):
        # 清除可能残留的 StartLimitBurst 熔断失败状态，确保手动启动/重启不被历史计数锁死
        yf.execShell('systemctl reset-failed openresty')

    data = yf.execShell('systemctl ' + method + ' openresty')
    if data[1] == '':
        # systemctl 退出码 0 不等于「nginx 真起来了」（unit 先返回、worker 再因
        # 配置/端口问题退出）。start/restart 必须拿 pid + 进程存活复核一遍，
        # 否则升级任务会报「成功」而站点其实是 down 的。
        if method in ('start', 'restart'):
            for _i in range(6):
                if status() == 'start':
                    return 'ok'
                time.sleep(0.5)
            err_detail = getSystemdErrorDetail()
            return ('ERROR: OpenResty 已下发启动命令，但进程未保持运行（请查看下方日志）'
                    + "\n" + err_detail)
        return 'ok'

    # 启动失败时追加最详尽的日志细节，让用户秒懂错误原因
    err_detail = getSystemdErrorDetail()
    return data[1] + "\n" + err_detail


def op_submit_systemctl_restart():
    current_os = yf.getOs()
    if current_os.startswith("freebsd"):
        yf.execShell('service openresty restart')
        return True

    # 若 systemd 当前未托管但 80/443 仍有脱管/正在退出的 nginx 进程，先等待其释放端口再重启
    kind, _detail, nginx_pids = _findPortConflicts((80, 443))
    if kind == 'nginx' and nginx_pids and not _isSystemdActive():
        _stopOrphanOpenresty(nginx_pids, (80, 443))

    yf.execShell('systemctl reset-failed openresty')
    yf.execShell('systemctl restart openresty')
    return True


def op_submit_init_restart(file):
    yf.execShell(file + ' restart')


def restyOp_restart():
    if not isInstalled():
        return 'ERROR: openresty 未安装'

    # 执行配置语法自愈，杜绝常见语法损坏阻碍启动
    confSelfHeal()
    file = initDreplace()
    if not file:
        return 'ERROR: openresty 初始化脚本模板缺失'

    # 启动前：配置语法 + 缺失 PHP 占位自愈（与 start 同一套逻辑，避免重启才暴露问题）
    check_res = yf.checkWebConfig()
    if check_res is not True:
        return 'ERROR: 配置出错<br><a style="color:red;">' + str(check_res).replace("\n", '<br>') + '</a>'

    if not yf.isAppleSystem():
        threading.Timer(2, op_submit_systemctl_restart).start()
        return 'ok'

    threading.Timer(2, op_submit_init_restart, args=(file,)).start()
    return 'ok'


def start():
    return restyOp('start')


def stop():
    r = restyOp('stop')
    # 仅在进程确认已退出时清理残留 pid 文件，避免抢在优雅退出中的旧 master 之前删除导致 unlink 报错
    pid_file = getPidFile()
    if pid_file and os.path.exists(pid_file) and status() == 'stop':
        try:
            os.remove(pid_file)
        except OSError as _e:
            _log.debug('[openresty] 清理残留 pid 文件异常已忽略: %s', _e)
    return r


def restart():
    return restyOp_restart()


def reload():
    if not isInstalled():
        return 'ERROR: openresty 未安装'
    if not confReplace():
        return 'ERROR: openresty 配置文件模板缺失'
    return restyOp('reload')


def initdStatus():
    current_os = yf.getOs()
    if current_os == 'darwin':
        return "Apple Computer does not support"

    if current_os.startswith('freebsd'):
        initd_bin = getInitDFile()
        if os.path.exists(initd_bin):
            return 'ok'

    # `systemctl status | grep loaded | grep "enabled;"` 依赖人类可读输出（语言/格式一变
    # 就误判），改用 systemctl is-enabled 的退出码 + 单字输出判定开机自启。
    rc, out, _err = yf.execShellRc('systemctl is-enabled openresty')
    if rc == 0 and out.strip().startswith('enabled'):
        return 'ok'
    return 'fail'


def initdInstall():
    current_os = yf.getOs()
    if current_os == 'darwin':
        return "Apple Computer does not support"

    if not isInstalled():
        return 'ERROR: openresty 未安装'

    # freebsd initd install
    if current_os.startswith('freebsd'):
        import shutil
        source_bin = initDreplace()
        if not source_bin:
            return 'ERROR: openresty 初始化脚本模板缺失'
        initd_bin = getInitDFile()
        shutil.copyfile(source_bin, initd_bin)
        yf.execShell('chmod +x ' + initd_bin)
        yf.execShell('sysrc ' + getPluginName() + '_enable="YES"')
        return 'ok'

    rc, out, err = yf.execShellRc('systemctl enable openresty')
    if rc != 0:
        return 'ERROR: 设置开机自启失败: ' + (err or out)
    return 'ok'


def initdUinstall():
    current_os = yf.getOs()
    if current_os == 'darwin':
        return "Apple Computer does not support"

    if current_os.startswith('freebsd'):
        initd_bin = getInitDFile()
        os.remove(initd_bin)
        yf.execShell('sysrc ' + getPluginName() + '_enable="NO"')
        return 'ok'

    rc, out, err = yf.execShellRc('systemctl disable openresty')
    if rc != 0:
        return 'ERROR: 取消开机自启失败: ' + (err or out)
    return 'ok'

def getNgxStatusPort():
    ngx_status_file = yf.getServerDir() + '/web_conf/nginx/vhost/0.nginx_status.conf'
    content = yf.readFile(ngx_status_file)
    if not content:
        return None
    rep = r'(?:^|\n)\s*listen\s+([^;\r\n]+);'
    tmp = re.search(rep, content)
    if not tmp:
        return None
    port = tmp.groups()[0].strip()
    return port


def runInfo():
    op_status = status()
    if op_status == 'stop':
        return yf.returnJson(False, "未启动!")

    port = getNgxStatusPort()
    if not port:
        return yf.returnJson(False, "oprenresty异常!")
    # 取Openresty负载状态
    try:
        url = 'http://127.0.0.1:%s/nginx_status' % port
        # P2-6：本机 nginx_status 探测（低敏）→ purpose=low
        result = yf.httpGet(url, timeout=3, purpose=yf.PURPOSE_LOW)
        tmp = result.split()
        data = {}
        data['active'] = tmp[2]
        data['accepts'] = tmp[9]
        data['handled'] = tmp[7]
        data['requests'] = tmp[8]
        data['Reading'] = tmp[11]
        data['Writing'] = tmp[13]
        data['Waiting'] = tmp[15]
        return yf.getJson(data)
    except Exception as e:
        try:
            url = 'http://' + yf.getHostAddr() + ':%s/nginx_status' % port
            result = yf.httpGet(url, purpose=yf.PURPOSE_LOW)
            tmp = result.split()
            data = {}
            data['active'] = tmp[2]
            data['accepts'] = tmp[9]
            data['handled'] = tmp[7]
            data['requests'] = tmp[8]
            data['Reading'] = tmp[11]
            data['Writing'] = tmp[13]
            data['Waiting'] = tmp[15]
            return yf.getJson(data)
        except Exception as e:
            return yf.returnJson(False, "oprenresty异常!")
        
    except Exception as e:
        return yf.returnJson(False, "oprenresty not started!")


def errorLogPath():
    return getServerDir() + '/nginx/logs/error.log'


def getCfg():
    cfg = getConf()
    content = yf.readFile(cfg)
    # yf.readFile 读不到返回 False（不是空串），旧实现直接 re.search(pattern, False)
    # → TypeError，整段 traceback 回给前端。
    if not content:
        return yf.returnJson(False, 'openresty 未安装或配置文件不存在!')

    # 检测模块支持情况
    has_zstd = checkModuleSupport('zstd')
    has_brotli = checkModuleSupport('brotli')

    unitrep = "[kmgKMG]"
    cfg_args = [
        {"name": "worker_processes", "ps": "处理进程,auto表示自动,数字表示进程数", 'type': 2, 'default': 'auto'},
        {"name": "worker_connections", "ps": "最大并发链接数", 'type': 2, 'default': '51200'},
        {"name": "keepalive_timeout", "ps": "连接超时时间", 'type': 2, 'default': '60'},
        {"name": "zstd", "ps": "是否开启zstd压缩传输" + ("" if has_zstd else "(当前OpenResty未编译此模块，不支持)"), 'type': 1, 'default': 'off'},
        {"name": "brotli", "ps": "是否开启brotli压缩传输" + ("" if has_brotli else "(当前OpenResty未编译此模块，不支持)"), 'type': 1, 'default': 'on'},
        {"name": "gzip", "ps": "是否开启gzip压缩传输", 'type': 1, 'default': 'on'},
        {"name": "gzip_min_length", "ps": "最小压缩文件", 'type': 2, 'default': '1k'},
        {"name": "gzip_comp_level", "ps": "压缩率", 'type': 2, 'default': '6'},
        {"name": "client_max_body_size", "ps": "最大上传文件", 'type': 2, 'default': '20m'},
        {"name": "server_names_hash_bucket_size",
            "ps": "服务器名字的hash表大小", 'type': 2, 'default': '64'},
        {"name": "client_header_buffer_size", "ps": "客户端请求头buffer大小", 'type': 2, 'default': '32k'},
    ]

    # {"name": "client_body_buffer_size", "ps": "请求主体缓冲区"}
    rdata = []
    for i in cfg_args:
        rep = r"(%s)\s+(\w+)" % i["name"]
        k = re.search(rep, content)
        if not k:
            k_val = i["name"]
            v_val = i.get('default', '')
        else:
            k_val = k.group(1)
            v_val = k.group(2)

        if re.search(unitrep, v_val):
            u = str.upper(v_val[-1])
            v_show = v_val[:-1]
            if len(u) == 1:
                psstr = u + "B，" + i["ps"]
            else:
                psstr = u + "，" + i["ps"]
        else:
            u = ""
            v_show = v_val

        kv = {"name": k_val, "value": v_show, "unit": u,
              "ps": i["ps"], "type": i["type"]}
        rdata.append(kv)

    return yf.returnJson(True, "ok", rdata)

def replaceChar(value, index, new_char):
    return value[:index] + new_char + value[index+1:]

def makeWorkerCpuAffinity(val):
    if val == "auto":
        return "auto"

    if yf.isNumber(val):
        core_num = int(val)
        default_core_str = "0"*core_num
        core_num_arr = []
        for x in range(core_num):
            t = replaceChar(default_core_str, x , "1")
            core_num_arr.append(t)
        return " ".join(core_num_arr)

    return 'auto'

def setCfg():

    args = getArgs()
    data = checkArgs(args, [
        'worker_processes', 'worker_connections', 'keepalive_timeout','zstd','brotli',
        'gzip', 'gzip_min_length', 'gzip_comp_level', 'client_max_body_size',
        'server_names_hash_bucket_size', 'client_header_buffer_size'
    ])
    if not data[0]:
        return data[1]

    cfg = getConf()
    content = yf.readFile(cfg)
    if not content:
        return yf.returnJson(False, 'openresty 未安装或配置文件不存在!')
    yf.backFile(cfg)

    unitrep = "[kmgKMG]"
    cfg_args = [
        {"name": "worker_processes", "ps": "处理进程,auto表示自动,数字表示进程数", 'type': 2},
        {"name": "worker_connections", "ps": "最大并发链接数", 'type': 2},
        {"name": "keepalive_timeout", "ps": "连接超时时间", 'type': 2},
        {"name": "zstd", "ps": "是否开启zstd压缩传输", 'type': 1},
        {"name": "brotli", "ps": "是否开启brotli压缩传输", 'type': 1},
        {"name": "gzip", "ps": "是否开启压缩传输", 'type': 1},
        {"name": "gzip_min_length", "ps": "最小压缩文件", 'type': 2},
        {"name": "gzip_comp_level", "ps": "压缩率", 'type': 2},
        {"name": "client_max_body_size", "ps": "最大上传文件", 'type': 2},
        {"name": "server_names_hash_bucket_size",
            "ps": "服务器名字的hash表大小", 'type': 2},
        {"name": "client_header_buffer_size", "ps": "客户端请求头buffer大小", 'type': 2},
    ]

    # 每个调优项的值形态：worker_processes 允许 auto，压缩开关只允许 on/off，
    # 其余一律纯数字（单位由前端单独展示，不进值里）。
    value_rules = {
        'worker_processes': r'^(auto|\d+)$',
        'worker_connections': r'^\d+$',
        'keepalive_timeout': r'^\d+$',
        'zstd': r'^(on|off)$',
        'brotli': r'^(on|off)$',
        'gzip': r'^(on|off)$',
        'gzip_min_length': r'^\d+$',
        'gzip_comp_level': r'^\d+$',
        'client_max_body_size': r'^\d+$',
        'server_names_hash_bucket_size': r'^\d+$',
        'client_header_buffer_size': r'^\d+$',
    }
    switch_keys = ('worker_processes', 'gzip', 'zstd', 'brotli')

    # print(args)
    for k, v in args.items():
        k = str(k).strip()
        v = str(v).strip()
        # 参数名白名单：旧实现把任意键直接拼进 re.sub 的正则（正则注入面），
        # 未知键还会被无脑写进配置。
        if k not in value_rules:
            continue
        # 值必须匹配该项的严格形态：旧实现只要求「含数字」，放行 `60;\n# ...`
        # 这类换行注入（真机实测被原样写进 nginx.conf 并 reload）。
        if not re.match(value_rules[k], v):
            if k in switch_keys:
                return yf.returnJson(False, '参数值错误')
            return yf.returnJson(False, '参数值错误,请输入数字整数')

        rep = r"%s\s+[^kKmMgG\;\n]+" % re.escape(k)

        # 如果是 zstd 或 brotli，且当前 OpenResty 没有编译对应的模块，且原配置文件里没有这一项，直接忽略不处理，杜绝 Nginx 无法启动报错
        if k == "zstd" and not checkModuleSupport('zstd'):
            if not re.search(rep, content):
                continue
        if k == "brotli" and not checkModuleSupport('brotli'):
            if not re.search(rep, content):
                continue

        if k == "worker_processes" :
            k_wca = "worker_cpu_affinity"
            rep_wca = r"%s\s+[^\;\n]+" % k_wca
            v_wca = makeWorkerCpuAffinity(v)
            if re.search(rep_wca, content):
                newconf = "%s %s" % (k_wca, v_wca)
                content = re.sub(rep_wca, newconf, content)
            else:
                content = "worker_cpu_affinity %s;\n" % v_wca + content

        if re.search(rep, content):
            newconf = "%s %s" % (k, v)
            content = re.sub(rep, newconf, content)
        else:
            # 原配置文件不存在此项，自动按区域优雅补齐
            if k == "worker_processes":
                content = "worker_processes %s;\n" % v + content
            elif k == "worker_connections":
                # 写入 events 块中
                content = re.sub(r'(events\s*\{)', r'\1\n    worker_connections %s;' % v, content, 1)
            else:
                # 其他参数（如 zstd, brotli, gzip等）写入 http 块中
                content = re.sub(r'(http\s*\{)', r'\1\n    %s %s;' % (k, v), content, 1)

    # 智能检查与优化 Gzip 代理响应和静态预压缩配置
    content, _ = healGzipConf(content)

    yf.writeFile(cfg, content)
    isError = yf.checkWebConfig()
    if (isError != True):
        yf.restoreFile(cfg)
        # 后端消息契约：可翻译前缀必须是「纯文本 + 冒号」且位于消息开头，
        # HTML 只能出现在前缀之后（否则键会含 HTML，违反红线）。
        return yf.returnJson(False, '配置出错: ' + '<span style="color:red;">' + isError.replace("\n", '<br>') + '</span>')

    yf.restartWeb()
    return yf.returnJson(True, '设置成功')


def cronAddCheck():
    try:
        import tool_task
        tool_task.createBgTask()
        return yf.returnJson(True, '添加检查任务成功')
    except Exception as e:
        return yf.returnJson(False, '添加检查任务失败: ' + str(e))


def cronDelCheck():
    try:
        import tool_task
        tool_task.removeBgTask()
        return yf.returnJson(True, '删除检查任务成功')
    except Exception as e:
        return yf.returnJson(False, '删除检查任务失败: ' + str(e))


def cronStatus():
    try:
        import tool_task
        is_active, task_id, status = tool_task.checkBgTaskStatus()
        return yf.returnJson(True, 'ok', {
            'is_active': is_active,
            'task_id': task_id,
            'status': status
        })
    except Exception as e:
        return yf.returnJson(False, str(e), {
            'is_active': False,
            'task_id': -1,
            'status': 0
        })


def cronCheck():
    return cronStatus()


def installPreInspection():
    return 'ok'


def confPrecheck():
    """升级/安装前预检：配置语法 + 缺失 PHP 占位自愈（**不启动服务**）。

    用**当前已装**的二进制跑 `nginx -t`，只回答一个问题：「这套站点配置换完二进制
    能不能起来」。核心目的是先落实 enable-php-*.conf 占位自愈，而不是等编译 20 分钟
    之后才发现 nginx 起不来（真机 2026-11-27）。未安装时直接返回 ok（无配置可检）。

    返回 'ok' 或 'ERROR: ...'（install.sh 根据前缀判定）。
    """
    if not isInstalled():
        return 'ok'
    try:
        res = yf.checkWebConfig()
    except Exception as e:                     # noqa: BLE001 —— 预检失败要如实输出，不能静默
        _log.debug('[openresty] confPrecheck 异常: %s', e)
        return 'ERROR: ' + str(e)
    if res is not True:
        return 'ERROR: ' + str(res)
    return 'ok'


def getInstalledVersion():
    """已装版本（完整上游号优先：1.31.9.1 / 1.31.1.1）。

    旧安装的 version.pl 只有三段（1.31.1），也要原样返回 —— 版本比较与
    「同系列三段号视为同版本」的兼容逻辑在 `core.openresty_release_index` 里。
    """
    version_pl = getServerDir() + "/version.pl"
    if os.path.exists(version_pl):
        try:
            ver = (yf.readFile(version_pl) or '').strip()
            if ver:
                return ver
        except Exception as _e:
            _log.debug('[openresty] 读取 version.pl 失败: %s', _e)
    return ''


def ensureVersionSyncTask():
    """确保「御风软件版本在线同步」系统任务存在（打开本页即自愈一次）。

    统一任务同时负责 JDK 与 OpenResty；`core.version_sync.ensure_task()` 自带
    进程内节流，并会把历史 `[勿删]御风JDK在线版本同步` 平滑迁移过来。
    """
    try:
        from core.version_sync import ensure_task
        return bool(ensure_task())
    except Exception as _e:
        _log.debug('[openresty] ensureVersionSyncTask: %s', _e)
        return False


def getBinaryVersion():
    """当前 nginx 二进制真实版本（`nginx -v` → `openresty/1.31.9.1`）。

    为何需要：`version.pl` 只是**记录**，可能与实际二进制不一致（装错目录 /
    编译失败却写了版本号）。不一致时面板会“显示已升级、实际还在跑旧版”，
    这是安全修复能否落地的事实层面问题 —— 必须让界面能看出来。
    """
    try:
        if not os.path.exists(getRestyBin()):
            return ''
        rc, out, err = yf.execShellRc([getRestyBin(), '-v'])
        text = (out or '') + (err or '')
        m = re.search(r'(?:openresty|nginx)/([0-9][0-9A-Za-z.\-]*)', text)
        return m.group(1).strip() if m else ''
    except Exception as _e:                      # noqa: BLE001 —— 探测失败不影响页面
        _log.debug('[openresty] getBinaryVersion 异常: %s', _e)
        return ''


def versionInfo():
    """服务页顶部「有新版本」提示条的数据源（**不联网**，只读缓存/内置表）。

    不联网是有意的：每次进插件页都等上游 10 秒不可接受，且列表/首页也都走
    同一份离线索引；真正的联网刷新由夜间同步任务负责。
    """
    installed = getInstalledVersion()
    ensureVersionSyncTask()

    data = {
        'installed': installed,
        'latest': '',
        'needs_update': False,
        'release_date': '',
        'changelog': '',
        'source': '',
        'source_date': '',
        'script_ready': False,
        'binary_version': '',
        'version_mismatch': False,
    }
    if not installed:
        return yf.getJson(data)

    # 记录值与二进制实际版本交叉核对（只比前 3 段：OpenResty 的 version.pl 可能写
    # 1.31.9.1 而 `nginx -v` 报 1.31.9，同属一个 nginx 核心版本）。
    bin_ver = getBinaryVersion()
    data['binary_version'] = bin_ver
    if bin_ver:
        def _core3(v):
            return '.'.join(str(v).split('.')[:3])
        if _core3(bin_ver) != _core3(installed):
            data['version_mismatch'] = True
            _log.warning('[openresty] 版本记录与二进制不一致: version.pl=%s binary=%s',
                         installed, bin_ver)

    try:
        from core import openresty_release_index as idx
        hint = idx.panel_hint(installed, yf.getPanelDataDir())
        if hint:
            data.update({
                'latest': hint.get('latest') or '',
                'needs_update': True,
                'release_date': hint.get('release_date') or '',
                'changelog': hint.get('changelog') or '',
                'source': hint.get('source') or '',
                'source_date': hint.get('source_date') or '',
            })
            # 顺手补齐新版本的安装脚本：否则用户点「更新」会落成一个缺脚本的失败任务
            data['script_ready'] = bool(idx.ensure_version_script(getPluginDir(), data['latest']))
    except Exception as _e:
        _log.debug('[openresty] versionInfo 异常已忽略: %s', _e)
        data['needs_update'] = False

    return yf.getJson(data)


if __name__ == "__main__":

    func = sys.argv[1]
    if func == 'status':
        print(status())
    elif func == 'start':
        print(start())
    elif func == 'stop':
        print(stop())
    elif func == 'restart':
        print(restart())
    elif func == 'reload':
        print(reload())
    elif func == 'initd_status':
        print(initdStatus())
    elif func == 'initd_install':
        print(initdInstall())
    elif func == 'initd_uninstall':
        print(initdUinstall())
    elif func == 'install_pre_inspection':
        print(installPreInspection())
    elif func == 'version_info':
        print(versionInfo())
    elif func == 'conf_precheck':
        print(confPrecheck())
    elif func == 'conf':
        print(getConf())
    elif func == 'get_os':
        print(getOs())
    elif func == 'run_info':
        print(runInfo())
    elif func == 'error_log':
        print(errorLogPath())
    elif func == 'get_cfg':
        print(getCfg())
    elif func == 'set_cfg':
        print(setCfg())
    elif func == 'check':
        print(cronCheck())
    elif func == 'cron_status':
        print(cronStatus())
    elif func == 'cron_add_check':
        print(cronAddCheck())
    elif func == 'cron_del_check':
        print(cronDelCheck())
    else:
        print('error')
