# coding:utf-8

import sys
import io
import os
import time
import subprocess
import re
import json


# reload(sys)
# sys.setdefaultencoding('utf-8')

# python3 plugins/postgresql/index.py start 14.4
# python3 plugins/postgresql/index.py run_info 14.4
# ps -ef | grep -v grep| grep run_info | awk '{print $2}' | xargs kill -9
# vi /etc/sysconfig/network-scripts/ifcfg-eth0

web_dir = os.getcwd() + "/web"
if os.path.exists(web_dir):
    sys.path.append(web_dir)
    os.chdir(web_dir)

import core.yf as yf
import logging

_log = logging.getLogger('yf.postgresql')


if yf.isAppleSystem():
    cmd = 'ls /usr/local/lib/ | grep python  | cut -d \\  -f 1 | awk \'END {print}\''
    info = yf.execShell(cmd)
    p = "/usr/local/lib/" + info[0].strip() + "/site-packages"
    sys.path.append(p)


app_debug = False
if yf.isAppleSystem():
    app_debug = True


def getPluginName():
    return 'postgresql'


def getPluginDir():
    return yf.getPluginDir() + '/' + getPluginName()


def getServerDir():
    return yf.getServerDir() + '/pgsql'


def getInitDFile():
    if app_debug:
        return '/tmp/' + getPluginName()
    return '/etc/init.d/' + getPluginName()


def getArgs():
    args = sys.argv[2:]
    tmp = {}
    if not args:
        return tmp

    # 尝试把所有参数拼接起来，看看是不是一个合法的 JSON 字符串
    full_args_str = " ".join(args).strip()
    try:
        return json.loads(full_args_str)
    except Exception as _e:
        _log.debug('[postgresql] getArgs 异常已忽略: %s', _e)

    try:
        clean_str = full_args_str
        if (clean_str.startswith("'") and clean_str.endswith("'")) or (clean_str.startswith('"') and clean_str.endswith('"')):
            clean_str = clean_str[1:-1]
        return json.loads(clean_str)
    except Exception as _e:
        _log.debug('[postgresql] getArgs 异常已忽略: %s', _e)

    import re
    # 匹配 "key":"value" 或 'key':'value' 或 key:value
    pattern = r'["\']?([^"\'\s,{}]+)["\']?\s*:\s*["\']?([^"\'\s,{}]+)["\']?'
    matches = re.findall(pattern, full_args_str)
    if matches:
        for k, v in matches:
            tmp[k.strip('"').strip("'")] = v.strip('"').strip("'")
        return tmp

    try:
        args_len = len(args)
        if args_len == 1:
            t = args[0].strip('{').strip('}')
            t = t.split(':')
            tmp[t[0].strip('"').strip("'")] = t[1].strip('"').strip("'")
        elif args_len > 1:
            for i in range(len(args)):
                t = args[i].split(':')
                tmp[t[0].strip('"').strip("'")] = t[1].strip('"').strip("'")
    except Exception as _e:
        _log.debug('[postgresql] getArgs 异常已忽略: %s', _e)

    return tmp


# 名称/口令/文件名/访问段的字符白名单。
# 用 `\Z` 而不是 `$`：Python 的 `$` 也匹配「结尾换行之前」，于是 `"1.2.3.4/32\n"`
# 这类带尾随换行的输入会被放行，进而把换行写进 pg_hba.conf（配置注入），
# 或带进拼给 shell/SQL 的值里。`\Z` 只认真正的串尾。
def checkSafeName(name):
    if not name:
        return False
    return bool(re.match(r"^[\w\.-]+\Z", str(name)))


def checkSafePassword(password):
    if not password:
        return False
    return bool(re.match(r"^[\w\.\-@#\$%\^&\*\+=!\?]+\Z", str(password)))


def checkSafeFilename(filename):
    if not filename:
        return False
    return bool(re.match(r"^[\w\.-]+\.gz\Z", str(filename)))


def checkSafeAccess(access):
    if not access:
        return False
    return bool(re.match(r"^[\w\.\-/:]+\Z", str(access)))


def getBackupDir():
    bk_path = yf.getBackupDir() + "/database/postgresql"
    if not os.path.isdir(bk_path):
        yf.makeDirs(bk_path)
    return bk_path


def checkArgs(data, ck=[]):
    for i in range(len(ck)):
        if not ck[i] in data:
            return (False, yf.returnJson(False, '缺少必要参数: ' + ck[i]))
    return (True, yf.returnJson(True, 'ok'))


# postgresql.conf 允许写入的键（与 pgDbStatus 暴露的 9 项一致）。
# 历史缺陷：`pgSetDbStatus` 遍历**全部**入参调 sedConf，任意键、任意值（含换行）
# 都能落进配置文件。
_PG_CONF_KEYS = (
    'shared_buffers', 'work_mem', 'effective_cache_size', 'temp_buffers',
    'max_connections', 'max_prepared_transactions', 'max_stack_depth',
    'bgwriter_lru_maxpages', 'max_worker_processes',
)

# 配置值白名单：纯数字 + 可选单位（MB/GB/KB/kB/s），挡掉换行与 shell/SQL 特殊字符。
_PG_CONF_VALUE_RE = re.compile(r'^[0-9]+[A-Za-z]{0,2}\Z')


def _safeConfValue(val):
    """配置文件值白名单校验；不合法回 None（绝不把原样字符串写进 conf）。"""
    s = str(val).strip()
    if not s or len(s) > 16:
        return None
    if not _PG_CONF_VALUE_RE.match(s):
        return None
    return s


def _parsePageArgs(args, def_page=1, def_size=10, max_size=100):
    """分页参数容错：历史缺陷是裸 `int(args['page'])`，page=abc 直接 ValueError
    traceback（面板 500）。非数字/空/None 回退默认值，负值夹到 1，上限 100。"""
    def _toInt(v, default):
        try:
            if v is None or str(v).strip() == '':
                return default
            return int(str(v).strip())
        except Exception:
            return default

    page = _toInt(args.get('page'), def_page)
    size = _toInt(args.get('page_size'), def_size)
    if page < 1:
        page = 1
    if size < 1:
        size = def_size
    if size > max_size:
        size = max_size
    return page, size


def _isPortValue(val):
    """端口字符串必须是纯数字（配置里读到的端口会被拼进 shell 命令）。"""
    return bool(re.match(r"^[0-9]+\Z", str(val or '').strip()))


def getConf():
    path = getServerDir() + '/data/postgresql.conf'
    return path


def configTpl():

    clist = []

    app_dir = getServerDir()
    clist.append(app_dir + "/data/postgresql.conf")
    clist.append(app_dir + "/data/pg_hba.conf")

    return yf.getJson(clist)


def pgHbaConf():
    return getServerDir() + "/data/pg_hba.conf"


def readConfigTpl():
    args = getArgs()
    data = checkArgs(args, ['file'])
    if not data[0]:
        return data[1]

    # 任意文件读取修复：`file` 直接来自请求参数，历史实现无校验地 readFile →
    # 可读 /etc/shadow 等任意文件。只放行本插件的两个配置文件（realpath 严格限定）。
    target = os.path.realpath(str(args['file']))
    allowed = set([os.path.realpath(getConf()), os.path.realpath(pgHbaConf())])
    if target not in allowed:
        return yf.returnJson(False, '配置文件路径不合法!')

    content = yf.readFile(args['file'])
    if content is False:
        return yf.returnJson(False, '读取postgresql配置失败!')
    return yf.returnJson(True, 'ok', content)


def getDbPort():
    """只返回**纯数字**端口；配置缺失/畸形回空串。

    历史缺陷：`re.search(...).groups()` 未命中时 `tmp` 为 None → AttributeError；
    且返回原样文本（可被塞进 shell 命令）。
    """
    file = getConf()
    if not os.path.exists(file):
        return ""
    content = yf.readFile(file)
    if type(content) == bool or not content:
        return ""
    tmp = re.search(r'^\s*port\s*=\s*([0-9]+)', content, re.M)
    if not tmp:
        return ""
    return tmp.group(1).strip()


def getSocketFile():
    # 历史缺陷：sock_name 被写死成 ''，于是本函数恒返回 '/tmp/'（该目录必然存在），
    # pgDb() 便拿 '/tmp/' 当 unix socket 目录去连 → 永远连不上，所有库操作静默失效。
    sock_name = '.s.PGSQL.' + (getDbPort() or '5432')
    sock_tmp = '/tmp/' + sock_name
    if os.path.exists(sock_tmp):
        return sock_tmp

    sock_app = getServerDir() + "/" + sock_name
    if os.path.exists(sock_app):
        return sock_app
    return sock_app


def getInitdTpl(version=''):
    path = getPluginDir() + '/init.d/postgresql.tpl'
    if not os.path.exists(path):
        path = getPluginDir() + '/init.d/postgresql.tpl'
    return path


def contentReplace(content):
    service_path = yf.getServerDir()
    content = content.replace('{$ROOT_PATH}', yf.getFatherDir())
    content = content.replace('{$SERVER_PATH}', service_path)
    content = content.replace('{$APP_PATH}', getServerDir())
    return content


def pSqliteDb(dbname='databases', name='pgsql'):
    file = getServerDir() + '/' + name + '.db'
    if not os.path.exists(file):
        conn = yf.M(dbname).dbPos(getServerDir(), name)
        csql = yf.readFile(getPluginDir() + '/conf/pgsql.sql')
        csql_list = csql.split(';')
        for index in range(len(csql_list)):
            conn.execute(csql_list[index], ())
    else:
        # 现有run
        # conn = yf.M(dbname).dbPos(getServerDir(), name)
        # csql = yf.readFile(getPluginDir() + '/conf/mysql.sql')
        # csql_list = csql.split(';')
        # for index in range(len(csql_list)):
        #     conn.execute(csql_list[index], ())
        conn = yf.M(dbname).dbPos(getServerDir(), name)
    return conn


def pgDb(dbname='postgres'):

    sys.path.append(getPluginDir() + "/class")
    import pg

    db = pg.ORM()

    db.setPort(getDbPort())
    db.setPwd(pSqliteDb('config').where('id=?', (1,)).getField('pg_root'))
    db.setSocket(getSocketFile())
    db.setDbName(dbname)
    return db


def initConfig(version=''):
    conf_dir = getServerDir()
    init_pl = conf_dir + "/init.pl"
    if not os.path.exists(init_pl):
        yf.writeFile(init_pl, 'ok')

        # postgresql.conf
        pg_conf = conf_dir + '/data/postgresql.conf'
        tpl = getPluginDir() + '/conf/postgresql.conf'
        content = yf.readFile(tpl)
        content = contentReplace(content)
        yf.writeFile(pg_conf, content)

        # pg_hba.conf
        tpl = getPluginDir() + '/conf/pg_hba.conf'
        pg_hba_conf = conf_dir + '/data/pg_hba.conf'
        content = yf.readFile(tpl)
        yf.writeFile(pg_hba_conf, content)

        logfile = runLog()
        if not os.path.exists(logfile):
            yf.writeFile(logfile, '')


def initDreplace(version=''):

    conf_dir = getServerDir()
    conf_list = [
        conf_dir + "/logs",
        conf_dir + "/tmp",
        conf_dir + "/archivelog",
    ]
    for c in conf_list:
        if not os.path.exists(c):
            os.mkdir(c)

    # systemd
    system_dir = yf.systemdCfgDir()
    service = system_dir + '/postgresql.service'
    if os.path.exists(system_dir):
        # 清理旧版本的 init.d 脚本
        if os.path.exists('/etc/init.d/postgresql'):
            yf.execShell('rm -f /etc/init.d/postgresql')
            
        # 清理旧路径下的同名服务，统一使用 /etc/systemd/system 作为标准配置目录
        if os.path.exists('/lib/systemd/system/postgresql.service'):
            yf.execShell('rm -f /lib/systemd/system/postgresql.service')
        if os.path.exists('/usr/lib/systemd/system/postgresql.service'):
            yf.execShell('rm -f /usr/lib/systemd/system/postgresql.service')
            
        tpl = getPluginDir() + '/init.d/postgresql.service.tpl'
        service_path = yf.getServerDir()
        content = yf.readFile(tpl)
        content = contentReplace(content)
        
        # 将标准配置写入优先级最高的 /etc/systemd/system/ 目录，直接覆盖宝塔残留配置
        systemServiceEtc = '/etc/systemd/system/postgresql.service'
        if not os.path.exists(systemServiceEtc) or yf.readFile(systemServiceEtc) != content:
            yf.writeFile(systemServiceEtc, content)
            yf.execShell('systemctl daemon-reload')

    if not yf.isAppleSystem():
        yf.execShell('chown -R postgres:postgres ' + getServerDir())

    initd_path = getServerDir() + '/init.d'
    if not os.path.exists(initd_path):
        os.mkdir(initd_path)

    file_bin = initd_path + '/' + getPluginName()
    if True:
        tpl = getInitdTpl(version)
        content = yf.readFile(tpl)
        content = contentReplace(content)
        yf.writeFile(file_bin, content)
        yf.execShell('chmod +x ' + file_bin)
    return file_bin


def status(version=''):
    if not yf.isAppleSystem():
        # 1. 优先使用 systemctl 精准探测
        state_data = yf.execShell("systemctl is-active postgresql")
        if state_data[0].strip() == "active":
            return 'start'

        # 2. 备用检测：解析 postmaster.pid 文件获取真实 PID 并验证 /proc 状态
        pid_file = getServerDir() + "/data/postmaster.pid"
        if os.path.exists(pid_file):
            try:
                content = yf.readFile(pid_file)
                if content:
                    lines = content.strip().split('\n')
                    if len(lines) > 0:
                        pid = lines[0].strip()
                        if pid.isdigit() and os.path.isdir("/proc/" + pid):
                            return 'start'
            except Exception as _e:
                _log.debug('[postgresql] status 异常已忽略: %s', _e)
        return 'stop'
    else:
        # 历史写死的 `mdserver-web` 已失效（面板目录改名 yufeng_panel，真机实测
        # cmdline 含该串的进程数 = 0），改为运行时面板目录；真正起过滤作用的
        # 是 `grep -v python`（面板以 python 调用本插件）。
        data = yf.execShell(
            "ps -ef|grep postgres |grep -v grep | grep -v python | grep -v "
            + yf.shlexQuote(yf.getPanelDir()) + " | awk '{print $2}'")
        if data[0] == '':
            return 'stop'
        return 'start'


def pgCmd(cmd):
    # cmd 会被塞进 `su - postgres -c "<cmd>"` 的**双引号内**执行：必须转义
    # `\ " $ ` 这四个字符，否则 cmd 里来自配置/参数的值可以闭合引号，
    # 在**面板（root）**身份下执行任意命令。
    safe = str(cmd).replace('\\', '\\\\').replace('"', '\\"')
    safe = safe.replace('$', '\\$').replace('`', '\\`')
    return 'su - postgres -c "' + safe + '"'


def execShellPg(cmd):
    return yf.execShell(pgCmd(cmd))


def execShellPgRc(cmd):
    """与 execShellPg 同语义，但额外返回退出码：(rc, stdout, stderr)。

    备份/导入需要区分「命令真跑成功」与「命令没跑却回成功」（假成功）。
    """
    return yf.execShellRc(pgCmd(cmd))


def pGetDbUser():
    if yf.isAppleSystem():
        user = yf.execShell(
            "who | sed -n '2, 1p' |awk '{print $1}'")[0].strip()
        return user
    return 'postgresql'


def initPgData():
    serverdir = getServerDir()
    if not os.path.exists(serverdir + '/data'):
        cmd = serverdir + '/bin/initdb -D ' + serverdir + "/data"
        if not yf.isAppleSystem():
            execShellPg(cmd)
            return False
        yf.execShell(cmd)
        return False
    return True


def initPgPwd():

    serverdir = getServerDir()
    pwd = yf.getRandomString(16)

    cmd_pass = serverdir + '/bin/createuser -s -r postgres'

    if not yf.isAppleSystem():
        cmd_pass = 'su - postgres -c "' + cmd_pass + '"'
    data = yf.execShell(cmd_pass)

    # 通过 stdin 管道传 SQL 给 psql，避免明文密码暴露在命令行参数中
    import subprocess as _sp
    _sql_pwd = str(pwd).replace("'", "''")
    _alter_sql = f"alter user postgres with password '{_sql_pwd}';\n".encode('utf-8')
    if not yf.isAppleSystem():
        _psql_argv = ['su', '-', 'postgres', '-c', yf.shlexQuote(serverdir + '/bin/psql') + ' -d postgres']
    else:
        _psql_argv = [serverdir + '/bin/psql', '-d', 'postgres']
    _sp.run(_psql_argv, input=_alter_sql, stdout=_sp.PIPE, stderr=_sp.PIPE, timeout=30)

    pSqliteDb('config').where('id=?', (1,)).save('pg_root', (pwd,))
    return True


def pgOp(version, method):
    # import commands
    try:
        # initDreplace() 必须在 try 内：服务未安装时它会在 `os.mkdir` 上抛
        # FileNotFoundError，放在 try 外会把 traceback 直接喷到 stderr。
        init_file = initDreplace()
        cmd = init_file + ' ' + method
        isInited = initPgData()
        initConfig(version)
        if not isInited:
            if yf.isAppleSystem():
                cmd_init_start = [init_file, 'start']
                subprocess.Popen(cmd_init_start, stdout=subprocess.PIPE, shell=False,
                                 bufsize=4096, stderr=subprocess.PIPE)

                time.sleep(6)
            else:
                yf.execShell('systemctl start postgresql')

            initPgPwd()

            if yf.isAppleSystem():
                cmd_init_stop = [init_file, 'stop']
                subprocess.Popen(cmd_init_stop, stdout=subprocess.PIPE, shell=False,
                                 bufsize=4096, stderr=subprocess.PIPE)
                time.sleep(3)
            else:
                yf.execShell('systemctl stop postgresql')

        if yf.isAppleSystem():
            sub = subprocess.Popen([init_file, method], stdout=subprocess.PIPE, shell=False,
                                   bufsize=4096, stderr=subprocess.PIPE)
            sub.wait(5)
        else:
            yf.execShell('systemctl ' + method + ' postgresql')
        return 'ok'
    except Exception as e:
        # raise
        return method + ":" + str(e)


def appCMD(version, action):
    return pgOp(version, action)


def start(version=''):
    # 1. 已在运行就直接返回，避免重复拉起
    if status(version) == 'start':
        return 'ok'

    # 2. 启动并轮询就绪（与 mysql/mariadb 侧同一口径）
    res = appCMD(version, 'start')
    for _ in range(8):
        if status(version) == 'start':
            return 'ok'
        time.sleep(1)
    # 3. 8 秒仍未就绪：如实返回失败，绝不把 'ok' 回给上层造成「已启动」误判
    return 'error: postgresql 启动后未就绪（%s）' % res


def stop(version=''):
    res = appCMD(version, 'stop')
    for _ in range(5):
        if status(version) == 'stop':
            break
        time.sleep(1)
    return res


def restart(version=''):
    # 1. 先停（顺带把「已停」的状态收敛掉）
    stop(version)

    # 2. 重新拉起并轮询就绪
    res = appCMD(version, 'restart')
    for _ in range(8):
        if status(version) == 'start':
            return 'ok'
        time.sleep(1)
    # 3. 8 秒仍未就绪：如实返回失败（上层据此兜底拉起 / 报错）
    return 'error: postgresql 重启后未就绪（%s）' % res


def reload(version=''):
    logfile = runLog()
    if os.path.exists(logfile):
        yf.writeFile(logfile, '')
    return appCMD(version, 'reload')


def initdStatus():
    if yf.isAppleSystem():
        return "Apple Computer does not support"

    shell_cmd = 'systemctl is-enabled postgresql'
    data = yf.execShell(shell_cmd)
    if data[0].strip() == 'enabled':
        return 'ok'
    return 'fail'


def initdInstall():
    if yf.isAppleSystem():
        return "Apple Computer does not support"

    yf.execShell('systemctl enable postgresql')
    return 'ok'


def initdUinstall():
    if yf.isAppleSystem():
        return "Apple Computer does not support"

    yf.execShell('systemctl disable postgresql')
    return 'ok'


def getMyDbPos():
    file = getConf()
    if not os.path.exists(file):
        return ""
    content = yf.readFile(file)
    if type(content) == bool or not content:
        return ""
    rep = r'datadir\s*=\s*(.*)'
    tmp = re.search(rep, content)
    if tmp:
        return tmp.groups()[0].strip()
    return ""


def getPgPort():
    """读取监听端口，只认**行首**的 `port = <数字>`。

    历史缺陷：`re.search(r'port\\s*=\\s*(.*)')` 会把 `port = 5432; touch /tmp/x`
    整串（含命令分隔符）读出来，而该值会被拼进 pg_dump/psql 的 shell 命令。
    """
    file = getConf()
    if not os.path.exists(file):
        return ""
    content = yf.readFile(file)
    if type(content) == bool or not content:
        return ""
    tmp = re.search(r'^\s*port\s*=\s*([0-9]+)', content, re.M)
    if tmp:
        return tmp.group(1).strip()
    return ""


def setPgPort():
    args = getArgs()
    data = checkArgs(args, ['port'])
    if not data[0]:
        return data[1]

    # 端口先白名单校验再落盘：历史缺陷是任意串（abc / 70000 / `5432; touch /tmp/x`）
    # 被写进 postgresql.conf 并重启 → PG 因配置非法起不来，接口却仍回「编辑成功!」。
    port = str(args['port']).strip()
    if not _isPortValue(port) or not (1 <= int(port) <= 65535):
        return yf.returnJson(False, '端口不合法!')

    file = getConf()
    content = yf.readFile(file)
    if type(content) == bool or not content:
        return yf.returnJson(False, '配置文件中未找到端口配置!')
    rep = r"port\s*=\s*([0-9]+)\s*\n"
    if not re.search(rep, content):
        return yf.returnJson(False, '配置文件中未找到端口配置!')
    content = re.sub(rep, 'port = ' + port + '\n', content)
    if not yf.writeFile(file, content):
        return yf.returnJson(False, '配置文件写入失败!')
    res = restart()
    if res != 'ok':
        return yf.returnJson(False, '修改端口后服务未就绪: ' + str(res))
    return yf.returnJson(True, '编辑成功!')


def runInfo():

    if status(version) == 'stop':
        return yf.returnJson(False, 'PG未启动', [])

    db = pgDb()
    data_dir = getServerDir() + "/data"
    port = getPgPort()
    result = {}

    result['uptime'] = yf.execShell(
        '''cat {}/postmaster.pid |sed -n 3p '''.format(data_dir))[0]
    timestamp = result['uptime']
    time_local = time.localtime(int(timestamp))
    dt = time.strftime("%Y-%m-%d %H:%M:%S", time_local)
    result['uptime'] = dt

    result['progress_num'] = yf.execShell(
        "ps -ef |grep postgres |grep -v grep |grep -v python |wc -l")[0].strip()
    result['pid'] = yf.execShell(
        '''cat {}/postmaster.pid |sed -n 1p '''.format(data_dir))[0].strip()
    res = db.query(
        "select count(*) from pg_stat_activity where not pid=pg_backend_pid()")

    # print(res)
    result['connections'] = res[0][0]

    res = db.query("select pg_size_pretty(pg_database_size('postgres'))")
    result['pg_size'] = res[0][0]
    result['pg_mem'] = yf.execShell(
        '''cat /proc/%s/status|grep VmRSS|awk -F: '{print $2}' ''' % (result['pid']))[0]

    result['pg_vm_lock'] = yf.execShell(
        '''cat /proc/%s/status|grep VmLck|awk -F: '{print $2}'  ''' % (result['pid'].strip()))[0]
    result['pg_vm_high'] = yf.execShell(
        '''cat /proc/%s/status|grep VmHWM|awk -F: '{print $2}'  ''' % (result['pid'].strip()))[0]
    result['pg_vm_data_size'] = yf.execShell(
        '''cat /proc/%s/status|grep VmData|awk -F: '{print $2}'  ''' % (result['pid'].strip()))[0]
    result['pg_vm_sk_size'] = yf.execShell(
        '''cat /proc/%s/status|grep VmStk|awk -F: '{print $2}'  ''' % (result['pid'].strip()))[0]
    result['pg_vm_code_size'] = yf.execShell(
        '''cat /proc/%s/status|grep VmExe|awk -F: '{print $2}'  ''' % (result['pid'].strip()))[0]
    result['pg_vm_lib_size'] = yf.execShell(
        '''cat /proc/%s/status|grep VmLib|awk -F: '{print $2}'  ''' % (result['pid'].strip()))[0]
    result['pg_vm_swap_size'] = yf.execShell(
        '''cat /proc/%s/status|grep VmSwap|awk -F: '{print $2}'  ''' % (result['pid'].strip()))[0]
    result['pg_vm_page_size'] = yf.execShell(
        '''cat /proc/%s/status|grep VmPTE|awk -F: '{print $2}'  ''' % (result['pid'].strip()))[0]
    result['pg_sigq'] = yf.execShell(
        '''cat /proc/%s/status|grep SigQ|awk -F: '{print $2}'  ''' % (result['pid'].strip()))[0]

    return yf.getJson(result)


def runLog():
    return getServerDir() + "/logs/server.log"


def getSlowLog():
    # pgsql慢日志查询
    return getServerDir() + "/logs/" + time.strftime("postgresql-%Y-%m-%d.log")


def getUnit(args):
    unit = ''
    if "GB" in args:
        unit = "GB"
    elif "MB" in args:
        unit = "MB"
    elif "KB" in args:
        unit = "KB"
    elif "kB" in args:
        unit = "kB"
    return unit


def _confValue(line):
    """取 `key = value` 的 value；畸形行（无 `=`）回空串，绝不抛异常。"""
    parts = line.split('=', 1)
    if len(parts) < 2:
        return ''
    return parts[1]


def pgDbStatus():

    data_directory = getServerDir() + "/data"
    data = {}
    shared_buffers, work_mem, effective_cache_size, maintence_work_mem, max_connections, temp_buffers, max_prepared_transactions, max_stack_depth, bgwriter_lru_maxpages, max_worker_processes, listen_addresses = '', '', '', '', '', '', '', '', '', '', ''
    
    pg_conf = "{}/postgresql.conf".format(data_directory)
    if not os.path.exists(pg_conf):
        return yf.returnJson(False, 'postgresql配置文件不存在，请先启动或初始化服务!')

    # 历史缺陷：`open(pg_conf)` 直接裸读且用 `i.split("=")[1]` 取值，
    # 配置里有非 UTF-8 字节或任一行缺 `=` 都会抛异常（面板 500）。
    content = yf.readFile(pg_conf)
    if content is False or not content:
        return yf.returnJson(False, '读取postgresql配置失败!')

    # 逐行解析（缺 `=` 的畸形行由 _confValue 兜底为空串）；整体兜底避免解析异常冒成 500。
    try:
        for i in content.splitlines():
            if i.strip().startswith("shared_buffers"):
                shared_buffers = _confValue(i)
            elif i.strip().startswith("#shared_buffers"):
                shared_buffers = _confValue(i)

            shared_buffers_num = re.match(
                r'\d+', shared_buffers.strip()).group() if re.match(r'\d+', shared_buffers.strip()) else ""
            data['shared_buffers'] = [shared_buffers_num, "MB",
                                      "PG通过shared_buffers和内核和磁盘打交道，通常设置为实际内存的10％."]

            if i.strip().startswith("work_mem"):
                work_mem = _confValue(i)
            elif i.strip().startswith("#work_mem"):
                work_mem = _confValue(i)

            work_mem_num = re.match(
                r'\d+', work_mem.strip()).group() if re.match(r'\d+', work_mem.strip()) else ""
            data['work_mem'] = [work_mem_num, "MB",
                                "增加work_mem有助于提高排序的速度。通常设置为实际RAM的2% -4%."]

            if i.strip().startswith("effective_cache_size"):
                effective_cache_size = _confValue(i)
            elif i.strip().startswith("#effective_cache_size"):
                effective_cache_size = _confValue(i)

            effective_cache_size_num = re.match(r'\d+', effective_cache_size.strip(
            )).group() if re.match(r'\d+', effective_cache_size.strip()) else ""
            eff_unit = getUnit(effective_cache_size)
            data['effective_cache_size'] = [effective_cache_size_num,
                                            eff_unit, "PG优化器估算的操作系统可用物理内存缓存大小（建议设置为系统总内存的50%~75%）。"]

            if i.strip().startswith("temp_buffers "):
                temp_buffers = _confValue(i)
            elif i.strip().startswith("#temp_buffers "):
                temp_buffers = _confValue(i)

            temp_buffers_num = re.match(
                r'\d+', temp_buffers.strip()).group() if re.match(r'\d+', temp_buffers.strip()) else ""
            data['temp_buffers'] = [temp_buffers_num, "MB",
                                    "设置每个数据库会话使用的临时缓冲区的最大数目，默认是8MB"]

            if i.strip().startswith("max_connections"):
                max_connections = _confValue(i)
            elif i.strip().startswith("#max_connections"):
                max_connections = _confValue(i)

            max_connections_num = re.match(
                r'\d+', max_connections.strip()).group() if re.match(r'\d+', max_connections.strip()) else ""
            data['max_connections'] = [max_connections_num,
                                       getUnit(max_connections), "最大连接数"]

            if i.strip().startswith("max_prepared_transactions"):
                max_prepared_transactions = _confValue(i)
            elif i.strip().startswith("#max_prepared_transactions"):
                max_prepared_transactions = _confValue(i)

            max_prepared_transactions_num = re.match(r'\d+', max_prepared_transactions.strip(
            )).group() if re.match(r'\d+', max_prepared_transactions.strip()) else ""
            data['max_prepared_transactions'] = [max_prepared_transactions_num, getUnit(
                max_prepared_transactions), "设置可以同时处于 prepared 状态的事务的最大数目"]

            if i.strip().startswith("max_stack_depth "):
                max_stack_depth = _confValue(i)
            elif i.strip().startswith("#max_stack_depth "):
                max_stack_depth = _confValue(i)

            max_stack_depth_num = re.match(
                r'\d+', max_stack_depth.strip()).group() if re.match(r'\d+', max_stack_depth.strip()) else ""
            data['max_stack_depth'] = [max_stack_depth_num,
                                       "MB", "指定服务器的执行堆栈的最大安全深度，默认是2MB"]

            if i.strip().startswith("bgwriter_lru_maxpages "):
                bgwriter_lru_maxpages = _confValue(i)
            elif i.strip().startswith("#bgwriter_lru_maxpages "):
                bgwriter_lru_maxpages = _confValue(i)

            bgwriter_lru_maxpages_num = re.match(r'\d+', bgwriter_lru_maxpages.strip(
            )).group() if re.match(r'\d+', bgwriter_lru_maxpages.strip()) else ""
            data['bgwriter_lru_maxpages'] = [
                bgwriter_lru_maxpages_num, "", "一个周期最多写多少脏页"]

            if i.strip().startswith("max_worker_processes "):
                max_worker_processes = _confValue(i)
            elif i.strip().startswith("#max_worker_processes "):
                max_worker_processes = _confValue(i)

            max_worker_processes_num = re.match(r'\d+', max_worker_processes.strip(
            )).group() if re.match(r'\d+', max_worker_processes.strip()) else ""
            data['max_worker_processes'] = [max_worker_processes_num,
                                            "", "如果要使用worker process, 最多可以允许fork 多少个worker进程."]

            # if i.strip().startswith("listen_addresses"):
            #     listen_addresses = i.split("=")[1]
            # elif i.strip().startswith("#listen_addresses"):
            #     listen_addresses = i.split("=")[1]

            # listen_addresses = re.match(r"\'.*?\'", listen_addresses.strip()).group(
            # ) if re.match(r"\'.*?\'", listen_addresses.strip()) else ""
            # data['listen_addresses'] = [listen_addresses.replace(
            #     "'", '').replace("127.0.0.1", 'localhost'), "", "pgsql监听地址"]
    except Exception as _e:
        _log.debug('[postgresql] pgDbStatus 解析异常已忽略: %s', _e)
        return yf.returnJson(False, '读取postgresql配置失败!')

    # 返回数据到前端
    data['status'] = True
    return yf.getJson(data)


def sedConf(name, val):
    path = getConf()
    if not os.path.exists(path):
        return False
    # 只允许写白名单键 + 白名单值：历史缺陷是任意值原样 `{} = {}` 拼接，
    # 值里带 `\n` 就能往 postgresql.conf 里注入任意配置行。
    if name not in _PG_CONF_KEYS:
        return False
    safe_val = _safeConfValue(val)
    if safe_val is None:
        return False
    content = ''
    with open(path) as f:
        for i in f:
            if i.strip().startswith(name):
                i = "{} = {} \n".format(name, safe_val)
            content += i

    return bool(yf.writeFile(path, content))


def pgSetDbStatus():
    '''
    保存pgsql性能调整信息
    '''
    args = getArgs()
    data = checkArgs(args, list(_PG_CONF_KEYS))
    if not data[0]:
        return data[1]

    # 只遍历白名单键（历史缺陷：遍历全部入参 → 任意键都能落进配置文件）
    for k in _PG_CONF_KEYS:
        if k not in args:
            continue
        if not sedConf(k, args[k]):
            return yf.returnJson(False, '配置文件写入失败!')

    res = restart()
    if res != 'ok':
        return yf.returnJson(False, '服务重启后未就绪: ' + str(res))
    return yf.returnJson(True, '设置成功!')


def setUserPwd(version=''):
    args = getArgs()
    # id 必需：历史缺陷是 `args['id']` 在 checkArgs 之外直接取 → 缺参时 KeyError traceback
    data = checkArgs(args, ['password', 'name', 'id'])
    if not data[0]:
        return data[1]

    newpwd = args['password']
    username = str(args['name']).strip()
    uid = str(args['id']).strip()

    if not checkSafeName(username):
        return yf.returnJson(False, '用户名不合法，不能包含特殊字符！')
    if not checkSafePassword(newpwd):
        return yf.returnJson(False, '密码格式不合法！')

    # 口令进单引号字符串字面量：转义反斜杠与单引号（checkSafePassword 已挡引号，此处兜底）
    safe_pwd = str(newpwd).replace('\\', '\\\\').replace("'", "\\'")

    name = username
    try:
        pdb = pgDb()
        psdb = pSqliteDb('databases')
        row = psdb.where('id=?', (uid,)).field('name').find()
        # 历史缺陷：id 不存在时 getField 回 None，成功消息里就带一个 None
        if not row or not row.get('name'):
            return yf.returnJson(False, '数据库不存在!')
        name = row['name']

        pdb.execute(
            "alter user {} with password '{}'".format(username, safe_pwd))

        psdb.where("id=?", (uid,)).setField('password', newpwd)
        return yf.returnJson(True, yf.getInfo('修改数据库[{1}]密码成功!', (name,)))
    except Exception as ex:
        return yf.returnJson(False, yf.getInfo('修改数据库[{1}]密码失败[{2}]!', (name, str(ex),)))


def getPgVersion():
    version = "14.4"
    version_pl = getServerDir() + "/version.pl"
    if os.path.exists(version_pl):
        version = yf.readFile(version_pl).strip()
    return version


def getDbBackupListFunc(dbname='', is_sync=False):
    bkDir = getBackupDir()
    if not os.path.exists(bkDir):
        return []
    blist = os.listdir(bkDir)
    r = []

    version = getPgVersion()
    parts = version.split('.')
    if len(parts) >= 2:
        ver_str = parts[0] + parts[1]
    elif len(parts) == 1:
        ver_str = parts[0]
    else:
        ver_str = '183'
    postgre_prefix = 'postgre' + ver_str + '_' + dbname + '_'

    for x in blist:
        if not x.endswith('.gz'):
            continue
        if is_sync:
            r.append(x)
        else:
            is_match = False
            # 1. 动态前缀格式: postgre{ver_str}_{dbname}_{cur_time}.gz
            if x.startswith(postgre_prefix):
                is_match = True
            
            # 2. 兼容最新体现版本号的命名格式: pg_backup_v{version}_{dbname}_{cur_time}.gz
            if not is_match:
                if x.startswith('pg_backup_v') and ('_' + dbname + '_') in x:
                    is_match = True
            
            # 3. 兼容 db_dbname_ 和 dbname_ 的历史格式
            if not is_match:
                match_prefixes = ['db_' + dbname + '_', dbname + '_']
                for prefix in match_prefixes:
                    if x.startswith(prefix):
                        is_match = True
                        break
            
            # 4. 兼容直接等于 db_dbname.gz 或 dbname.gz
            if not is_match and (x == 'db_' + dbname + '.gz' or x == dbname + '.gz'):
                is_match = True

            # 5. 兼容直接等于 postgre{ver_str}_{dbname}.gz
            if not is_match and x == 'postgre' + ver_str + '_' + dbname + '.gz':
                is_match = True

            if is_match:
                r.append(x)
    return r


def _gzContentSize(path):
    """解压一次取未压缩字节数；无法解压（损坏/空流）返回 0，异常返回 -1。

    为什么要看未压缩内容：`pg_dump | gzip > f` 的退出码取的是尾端 gzip 的，
    pg_dump 失败时会留下一个**合法的空 gz**（20~62 字节，`gzip -t` 也能过）→ 假成功。
    """
    try:
        _rc, out, _err = yf.execShellRc('gunzip -c ' + yf.shlexQuote(path) + ' | wc -c')
        return int(str(out).strip())
    except Exception:
        return -1


def _pgDumpToFile(dbname, file_path):
    """以 postgres 身份 `pg_dump | gzip` 导出到 file_path；返回 (ok, reason)。

    历史缺陷：① port/dbname/file_path 直接拼进 shell（值来自配置文件与请求参数）；
    ② 管道退出码取的是尾端 gzip 的，pg_dump 失败也会留下一个合法的空 gz
    （size>0）→ 假成功。
    """
    port = getPgPort()
    if not _isPortValue(port):
        return False, '配置文件中未找到端口配置!'

    # 确保 postgres 用户拥有对备份目录的写权限
    if not yf.isAppleSystem() and os.name != 'nt':
        yf.execShell("chown -R postgres:postgres " + yf.shlexQuote(os.path.dirname(file_path)))

    if os.name == 'nt':
        cmd = '"' + getServerDir() + '/bin/pg_dump" -p ' + port + ' ' + dbname + ' | gzip > ' + file_path
        yf.execShell(cmd)
    else:
        cmd = (yf.shlexQuote(getServerDir() + '/bin/pg_dump') + ' -p ' + yf.shlexQuote(port)
               + ' ' + yf.shlexQuote(dbname) + ' | gzip > ' + yf.shlexQuote(file_path))
        execShellPg(cmd)

        # 还原 file_path 的所有权为 root:root 以保持安全性与普通权限
        if os.path.exists(file_path):
            yf.execShell("chown root:root " + yf.shlexQuote(file_path))

    # 产物校验：gzip 完整性 + 非空内容（空输入 gzip 出来约 20~62 字节，
    # 正是 pg_dump 失败时的形态；成功的 pg_dump 至少会输出 dump 头注释）
    ok = os.path.exists(file_path) and os.path.getsize(file_path) > 32
    if ok:
        ok = _gzContentSize(file_path) > 0
    if not ok:
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception as _e:
                _log.debug('[postgresql] _pgDumpToFile 清理失败产物异常已忽略: %s', _e)
        return False, '备份失败! 备份文件未能成功生成，请检查数据库服务和权限。'
    return True, ''


def setDbBackup():
    args = getArgs()
    data = checkArgs(args, ['name'])
    if not data[0]:
        return data[1]

    dbname = args['name']
    if not checkSafeName(dbname):
        return yf.returnJson(False, '数据库名称不合法！')

    cur_time = time.strftime('%Y%m%d_%H%M%S')
    version = getPgVersion()
    parts = version.split('.')
    if len(parts) >= 2:
        ver_str = parts[0] + parts[1]
    elif len(parts) == 1:
        ver_str = parts[0]
    else:
        ver_str = '183'
    filename = "postgre" + ver_str + "_" + dbname + "_" + cur_time + ".gz"
    file_path = getBackupDir() + '/' + filename

    ok, reason = _pgDumpToFile(dbname, file_path)
    if not ok:
        return yf.returnJson(False, reason)
    return yf.returnJson(True, '备份成功!')

def rootPwd():
    return pSqliteDb('config').where('id=?', (1,)).getField('pg_root')


def getDbBackupList():
    args = getArgs()
    data = checkArgs(args, ['name'])
    if not data[0]:
        return data[1]

    dbname = args['name']
    if not checkSafeName(dbname):
        return yf.returnJson(False, '数据库名称不合法！')

    is_sync = False
    if 'sync' in args and args['sync'] == '1':
        is_sync = True

    r = getDbBackupListFunc(dbname, is_sync)
    bkDir = getBackupDir()
    rr = []
    for x in range(0, len(r)):
        p = bkDir + '/' + r[x]
        if not os.path.exists(p):
            continue
        data_item = {}
        data_item['name'] = r[x]

        rsize = os.path.getsize(p)
        data_item['size'] = yf.toSize(rsize)

        t = os.path.getctime(p)
        t = time.localtime(t)

        data_item['time'] = time.strftime('%Y-%m-%d %H:%M:%S', t)
        data_item['file'] = p
        rr.append(data_item)

    rr.sort(key=lambda x: x['time'], reverse=True)

    res_data = {
        'list': rr,
        'upload_dir': bkDir
    }
    return yf.returnJson(True, 'ok', res_data)


def getDbList():
    args = getArgs()
    search = ''
    data = {}
    # 分页容错：历史缺陷是裸 `int(args['page'])` → page=abc 直接 ValueError traceback（面板 500）
    page, page_size = _parsePageArgs(args)

    if 'search' in args:
        search = args['search']

    conn = pSqliteDb('databases')
    limit = str((page - 1) * page_size) + ',' + str(page_size)
    condition = ''
    params = ()
    if not search == '':
        condition = "name like ?"
        params = ('%' + search + '%',)
    field = 'id,pid,name,username,password,accept,rw,ps,addtime'
    clist = conn.where(condition, params).field(
        field).limit(limit).order('addtime desc, id desc').select()

    for x in range(0, len(clist)):
        dbname = clist[x]['name']
        blist = getDbBackupListFunc(dbname)
        # print(blist)
        clist[x]['is_backup'] = False
        if len(blist) > 0:
            clist[x]['is_backup'] = True

    count = conn.where(condition, params).count()
    _page = {}
    _page['count'] = count
    _page['p'] = page
    _page['row'] = page_size
    _page['tojs'] = 'dbList'
    data['page'] = yf.getPage(_page)
    data['data'] = clist

    info = {}
    info['root_pwd'] = pSqliteDb('config').where(
        'id=?', (1,)).getField('pg_root')
    data['info'] = info

    return yf.getJson(data)


def syncGetDatabases():
    pdb = pgDb()
    psdb = pSqliteDb('databases')
    data = pdb.table('pg_database').field(
        'datname').where("datistemplate=false").select()
    nameArr = ['postgres']
    n = 0

    for value in data:
        vdb_name = value["datname"]
        b = False
        for key in nameArr:
            if vdb_name == key:
                b = True
                break
        if b:
            continue
        if psdb.where("name=?", (vdb_name,)).count() > 0:
            continue
        host = '127.0.0.1/32'
        ps = vdb_name
        addTime = time.strftime('%Y-%m-%d %X', time.localtime())
        if psdb.add('name,username,password,accept,ps,addtime', (vdb_name, vdb_name, '', host, ps, addTime)):
            n += 1

    msg = yf.getInfo('本次共从服务器获取了{1}个数据库!', (str(n),))
    return yf.returnJson(True, msg)


def addDb():
    args = getArgs()
    data = checkArgs(args, ['password', 'name', 'db_user', 'dataAccess'])
    if not data[0]:
        return data[1]

    address = ''
    if 'address' in args:
        address = args['address'].strip()

    dbname = args['name'].strip()
    dbuser = args['db_user'].strip()
    password = args['password'].strip()
    dataAccess = args['dataAccess'].strip()

    listen_ip = "127.0.0.1/32"
    if 'listen_ip' in args:
        listen_ip = args['listen_ip'].strip()

    if not checkSafeName(dbname):
        return yf.returnJson(False, '数据库名称不能带有特殊符号!')

    if not checkSafeName(dbuser):
        return yf.returnJson(False, '数据库用户名称不能带有特殊符号!')

    if password and not checkSafePassword(password):
        return yf.returnJson(False, '密码格式不合法！')

    if listen_ip and not checkSafeAccess(listen_ip):
        return yf.returnJson(False, '监听权限段不合法！')

    if not re.match(r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}/\d+", listen_ip):
        return yf.returnJson(False, "你输入的权限不合法，添加失败！")

    # 修改监听所有地址
    if listen_ip not in ["127.0.0.1/32", "localhost", "127.0.0.1"]:
        sedConf("listen_addresses", "'*'")

    checks = ['root', 'mysql', 'test', 'sys', 'postgres', 'postgresql']
    if dbuser in checks or len(dbuser) < 1:
        return yf.returnJson(False, '数据库用户名不合法!')
    if dbname in checks or len(dbname) < 1:
        return yf.returnJson(False, '数据库名称不合法!')

    if len(password) < 1:
        password = yf.md5(time.time())[0:8]

    pdb = pgDb()
    psdb = pSqliteDb('databases')

    if psdb.where("name=? or username=?", (dbname, dbuser)).count():
        return yf.returnJson(False, '数据库或用户已存在!')

    sql = "select pg_terminate_backend(pid) from pg_stat_activity where DATNAME = 'template1';"
    pdb.execute(sql)
    r = pdb.execute("create database " + dbname)
    # print(r)
    r = pdb.execute("create user " + dbuser)
    # print(r)
    pdb.execute("alter user {} with password '{}'".format(dbuser, password,))
    pdb.execute(
        "GRANT ALL PRIVILEGES ON DATABASE {} TO {}".format(dbname, dbuser,))

    pg_hba = getServerDir() + "/data/pg_hba.conf"

    content = yf.readFile(pg_hba)
    content += "\nhost    {}  {}    {}    md5".format(
        dbname, dbuser, listen_ip)
    yf.writeFile(pg_hba, content)

    addTime = time.strftime('%Y-%m-%d %X', time.localtime())
    psdb.add('pid,name,username,password,accept,ps,addtime',
             (0, dbname, dbuser, password, listen_ip, dbname, addTime))

    restart()
    return yf.returnJson(True, '添加成功!')


def delDb():
    args = getArgs()
    data = checkArgs(args, ['id', 'name'])
    if not data[0]:
        return data[1]

    did = args['id']
    name = str(args['name'])

    if not checkSafeName(name):
        return yf.returnJson(False, '数据库名称不合法！')

    pdb = pgDb()
    psdb = pSqliteDb('databases')

    username = psdb.where('id=?', (did,)).getField('username')
    # 历史缺陷：id 不存在时 getField 回 None → `len(None)` TypeError traceback
    if username is None:
        return yf.returnJson(False, '数据库不存在!')
    if len(str(username)) > 0:
        if not checkSafeName(username):
            return yf.returnJson(False, '用户名不合法！')
        pdb.execute("drop user " + str(username))

    sql = "SELECT pg_terminate_backend(pg_stat_activity.pid) FROM pg_stat_activity WHERE datname='" + \
        name + "' AND pid<>pg_backend_pid();"

    pdb.execute(sql)
    pdb.execute("drop database " + name)

    pg_hba = pgHbaConf()
    old_config = yf.readFile(pg_hba)
    if type(old_config) == bool or not old_config:
        old_config = ''
    # re.escape：库名里的 `.` 等正则元字符不能当通配符用（历史缺陷：a.b 会误删 aXb 的 hba 行）
    new_config = re.sub(r'host\s*' + re.escape(name) + r'.*', '', old_config).strip()
    yf.writeFile(pg_hba, new_config)

    psdb.where("id=?", (did,)).delete()
    return yf.returnJson(True, '删除成功!')


def setDbRw(version=''):
    args = getArgs()
    data = checkArgs(args, ['username', 'id', 'rw'])
    if not data[0]:
        return data[1]

    username = str(args['username'])
    uid = str(args['id'])
    rw = args['rw']

    if not checkSafeName(username):
        return yf.returnJson(False, '用户名不合法！')
    # rw 白名单：历史缺陷是任意 rw 都落到 `GRANT all`（非 rw/r 一律全权限）
    if rw not in ('rw', 'r', 'all'):
        return yf.returnJson(False, '权限类型不合法!')

    pdb = pgDb()
    psdb = pSqliteDb('databases')
    dbname = psdb.where("id=?", (uid,)).getField('name')

    if not dbname or not checkSafeName(dbname):
        return yf.returnJson(False, '数据库不存在!')
    dbname = str(dbname)

    # 按 execute 结果判成败：历史缺陷是 SQL 全失败仍回「切换成功!」（假成功）
    r = pdb.execute("REVOKE ALL ON database " + dbname + " FROM " + username)
    if isinstance(r, Exception):
        return yf.returnJson(False, '切换失败!')

    if rw == 'rw':
        sql = "GRANT SELECT, INSERT, UPDATE, DELETE ON database " + dbname + " TO " + username
    elif rw == 'r':
        sql = "GRANT SELECT ON database " + dbname + " TO " + username
    else:
        sql = "GRANT all ON database " + dbname + " TO " + username

    r = pdb.execute(sql)
    if isinstance(r, Exception):
        return yf.returnJson(False, '切换失败!')
    psdb.where("id=?", (uid,)).setField('rw', rw)
    return yf.returnJson(True, '切换成功!')


def pgBack():
    # 备份数据库
    args = getArgs()
    data = checkArgs(args, ['name'])
    if not data[0]:
        return data[1]

    dbname = args['name']
    if not checkSafeName(dbname):
        return yf.returnJson(False, '数据库名称不合法！')

    cur_time = time.strftime('%Y%m%d_%H%M%S')
    version = getPgVersion()
    parts = version.split('.')
    if len(parts) >= 2:
        ver_str = parts[0] + parts[1]
    elif len(parts) == 1:
        ver_str = parts[0]
    else:
        ver_str = '183'
    filename = "postgre" + ver_str + "_" + dbname + "_" + cur_time + ".gz"
    file_path = getBackupDir() + '/' + filename

    ok, reason = _pgDumpToFile(dbname, file_path)
    if not ok:
        return yf.returnJson(False, reason)
    return yf.returnJson(True, '备份成功!')


def pgBackList():
    args = getArgs()
    data = checkArgs(args, ['name'])
    if not data[0]:
        return data[1]

    dbname = args['name']
    if not checkSafeName(dbname):
        return yf.returnJson(False, '数据库名称不合法！')

    is_sync = False
    if 'sync' in args and args['sync'] == '1':
        is_sync = True

    r = getDbBackupListFunc(dbname, is_sync)
    bk_path_upload = getBackupDir()
    rr = []
    for x in range(0, len(r)):
        p = bk_path_upload + '/' + r[x]
        if not os.path.exists(p):
            continue
        data_item = {}
        data_item['name'] = r[x]

        rsize = os.path.getsize(p)
        data_item['size'] = yf.toSize(rsize)

        t = os.path.getctime(p)
        t = time.localtime(t)

        data_item['time'] = time.strftime('%Y-%m-%d %H:%M:%S', t)
        data_item['file'] = p
        rr.append(data_item)

    rr.sort(key=lambda x: x['time'], reverse=True)
    res_data = {
        'list': rr,
        'upload_dir': bk_path_upload
    }
    return yf.getJson(res_data)
def getDbAccess():
    args = getArgs()
    data = checkArgs(args, ['name'])
    if not data[0]:
        return data[1]

    dbname = args['name']
    if not checkSafeName(dbname):
        return yf.returnJson(False, '数据库名称不合法！')

    psdb = pSqliteDb('databases')
    db_info = psdb.where('name=?', (dbname,)).field('username,accept').find()
    
    accept = '127.0.0.1/32'
    dbuser = dbname
    if db_info:
        if 'accept' in db_info and db_info['accept']:
            accept = db_info['accept']
        if 'username' in db_info and db_info['username']:
            dbuser = db_info['username']

    privileges_list = []
    try:
        pdb = pgDb(dbname)
        sql = """SELECT 
            pg_get_userbyid(d.defaclrole) AS grantor,
            COALESCE(n.nspname, 'ALL_SCHEMAS') AS schema,
            CASE d.defaclobjtype
                WHEN 'r' THEN 'TABLES'
                WHEN 'S' THEN 'SEQUENCES'
                WHEN 'f' THEN 'FUNCTIONS'
                WHEN 'T' THEN 'TYPES'
                WHEN 'n' THEN 'SCHEMAS'
            END AS object_type,
            d.defaclacl::text AS privileges
        FROM pg_default_acl d
        LEFT JOIN pg_namespace n 
               ON d.defaclnamespace = n.oid;"""
        res = pdb.query(sql)
        if isinstance(res, list):
            for row in res:
                privileges_list.append({
                    'grantor': str(row[0]),
                    'schema': str(row[1]),
                    'object_type': str(row[2]),
                    'privileges': str(row[3])
                })
    except Exception as e:
        _log.debug('[postgresql] getDbAccess 异常已忽略: %s', e)

    res_data = {
        'accept': accept,
        'username': dbuser,
        'privileges': privileges_list
    }
    return yf.returnJson(True, accept, res_data)


def setDbPrivileges():
    args = getArgs()
    data = checkArgs(args, ['name'])
    if not data[0]:
        return data[1]

    dbname = args['name']
    if not checkSafeName(dbname):
        return yf.returnJson(False, '数据库名称不合法！')

    psdb = pSqliteDb('databases')
    db_info = psdb.where('name=?', (dbname,)).field('username').find()
    if not db_info:
        return yf.returnJson(False, '数据库不存在!')

    dbuser = db_info['username']

    sqls = [
        "GRANT USAGE ON SCHEMA public TO {}".format(dbuser),
        "GRANT CREATE ON SCHEMA public TO {}".format(dbuser),
        "GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO {}".format(dbuser),
        "GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO {}".format(dbuser),
        "GRANT ALL PRIVILEGES ON ALL FUNCTIONS IN SCHEMA public TO {}".format(dbuser),
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL PRIVILEGES ON TABLES TO {}".format(dbuser),
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL PRIVILEGES ON SEQUENCES TO {}".format(dbuser),
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL PRIVILEGES ON FUNCTIONS TO {}".format(dbuser)
    ]

    try:
        pdb = pgDb(dbname)
        for sql in sqls:
            pdb.execute(sql)
    except Exception as e:
        return yf.returnJson(False, '一键赋权失败: ' + str(e))

    return yf.returnJson(True, '一键赋权成功!')


def setDbAccess():
    args = getArgs()
    data = checkArgs(args, ['name', 'access'])
    if not data[0]:
        return data[1]

    dbname = args['name']
    access = args['access']

    if not checkSafeName(dbname):
        return yf.returnJson(False, '数据库名称不合法！')
    if not checkSafeAccess(access):
        return yf.returnJson(False, '访问IP/网络格式不合法！')

    psdb = pSqliteDb('databases')
    db_info = psdb.where('name=?', (dbname,)).field('id,username,accept').find()
    if not db_info:
        return yf.returnJson(False, '数据库不存在!')

    dbuser = db_info['username']

    # 1. 更新 accept
    psdb.where('name=?', (dbname,)).update({'accept': access})

    # 2. 更新 pg_hba.conf
    pg_hba = pgHbaConf()
    content = yf.readFile(pg_hba)
    new_line = "host    {}  {}    {}    md5".format(dbname, dbuser, access)
    
    # 查找并替换
    pattern = r'host\s+{}\s+{}\s+\S+\s+md5'.format(re.escape(dbname), re.escape(dbuser))
    if re.search(pattern, content):
        content = re.sub(pattern, new_line, content)
    else:
        content += "\n" + new_line
        
    yf.writeFile(pg_hba, content)

    # 3. 重启生效
    restart()
    return yf.returnJson(True, '设置成功!')



def importDbBackup():
    args = getArgs()
    data = checkArgs(args, ['file', 'name'])
    if not data[0]:
        return data[1]

    file = args['file']
    name = args['name']

    if not checkSafeName(name):
        return yf.returnJson(False, '数据库名称不合法！')
    if not checkSafeFilename(file):
        return yf.returnJson(False, '备份文件名不合法！')

    # 端口来自配置文件，必须纯数字后才能拼进 shell 命令
    port = getPgPort()
    if not _isPortValue(port):
        return yf.returnJson(False, '配置文件中未找到端口配置!')

    bk_path_upload = getBackupDir()
    file_path = os.path.realpath(os.path.join(bk_path_upload, file))
    # realpath 限定：备份目录内的普通文件才允许（挡软链外逃）
    if os.path.dirname(file_path) != os.path.realpath(bk_path_upload):
        return yf.returnJson(False, '备份文件名不合法！')
    if not os.path.exists(file_path):
        return yf.returnJson(False, '备份文件不存在!')

    # 先验归档可解压且非空：历史缺陷是 `gunzip -c | psql` 管道退出码取 psql 的，
    # 损坏/空的 .gz 也一律回「导入成功!」（假成功）。
    if _gzContentSize(file_path) <= 0:
        return yf.returnJson(False, '导入失败!')

    # 让 postgres 有权限读取备份文件
    if not yf.isAppleSystem() and os.name != 'nt':
        yf.execShell("chown postgres:postgres " + yf.shlexQuote(file_path))

    if os.name == 'nt':
        cmd = 'gunzip -c ' + file_path + ' | "' + getServerDir() + '/bin/psql" -p ' + port + ' -d ' + name
        rc, _o, _e = yf.execShellRc(cmd)
    else:
        psql_bin = getServerDir() + '/bin/psql'
        cmd = ('gunzip -c ' + yf.shlexQuote(file_path) + ' | ' + yf.shlexQuote(psql_bin)
               + ' -p ' + yf.shlexQuote(port) + ' -d ' + yf.shlexQuote(name))
        rc, _o, _e = execShellPgRc(cmd)

    if rc != 0:
        return yf.returnJson(False, '导入失败!')
    return yf.returnJson(True, '导入成功!')


def deleteDbBackup():
    args = getArgs()
    data = checkArgs(args, ['filename'])
    if not data[0]:
        return data[1]

    filename = args['filename']
    if not checkSafeFilename(filename):
        return yf.returnJson(False, '备份文件名不合法！')

    bk_path_upload = getBackupDir()
    file_path = os.path.realpath(os.path.join(bk_path_upload, filename))
    # realpath 限定：只删备份目录内的文件（挡软链外逃）
    if os.path.dirname(file_path) != os.path.realpath(bk_path_upload):
        return yf.returnJson(False, '备份文件名不合法！')
    # 历史缺陷：文件不存在时 os.remove 直接 FileNotFoundError traceback
    if not os.path.exists(file_path):
        return yf.returnJson(False, '备份文件不存在!')
    try:
        os.remove(file_path)
    except Exception as _e:
        _log.debug('[postgresql] deleteDbBackup 异常已忽略: %s', _e)
        return yf.returnJson(False, '删除失败!')
    return yf.returnJson(True, 'ok')


############ 主从功能 ######################
def getMasterStatus(version=''):

    data = {}
    data['mode'] = 'classic'
    data['status'] = False
    data['slave_status'] = False
    pg_conf = getServerDir() + "/data/postgresql.conf"
    
    if not os.path.exists(pg_conf):
        return yf.returnJson(False, 'postgresql配置文件不存在，请先启动或初始化服务!')

    pg_content = yf.readFile(pg_conf)
    if type(pg_content) == bool or not pg_content:
        return yf.returnJson(False, '读取postgresql配置失败!')

    if pg_content.find('#archive_mode') > -1:
        data['status'] = False
    else:
        data['status'] = True

    if pg_content.find('#hot_standby') > -1:
        data['slave_status'] = False
    else:
        data['slave_status'] = True

    return yf.returnJson(True, '设置成功', data)


def setMasterStatus(version=''):
    pg_conf = getServerDir() + "/data/postgresql.conf"
    if not os.path.exists(pg_conf):
        return yf.returnJson(False, 'postgresql配置文件不存在，请先启动或初始化服务!')
    data = yf.readFile(pg_conf)
    # 历史缺陷：readFile 失败回 False，False.find 直接 AttributeError traceback
    if type(data) == bool or not data:
        return yf.returnJson(False, '读取postgresql配置失败!')

    if data.find('#archive_mode') > -1:
        data = data.replace('#archive_mode', 'archive_mode')
        data = data.replace('#archive_command', 'archive_command')
        data = data.replace('#wal_level', 'wal_level')
        data = data.replace('#max_wal_senders', 'max_wal_senders')
        data = data.replace('#wal_sender_timeout', 'wal_sender_timeout')
    else:
        data = data.replace('archive_mode', '#archive_mode')
        data = data.replace('archive_command', '#archive_command')
        data = data.replace('wal_level', '#wal_level')
        data = data.replace('max_wal_senders', '#max_wal_senders')
        data = data.replace('wal_sender_timeout', '#wal_sender_timeout')

    if not yf.writeFile(pg_conf, data):
        return yf.returnJson(False, '配置文件写入失败!')
    res = restart(version)
    if res != 'ok':
        return yf.returnJson(False, '服务重启后未就绪: ' + str(res))
    return yf.returnJson(True, '设置成功')


def setSlaveStatus(version):
    pg_conf = getServerDir() + "/data/postgresql.conf"
    if not os.path.exists(pg_conf):
        return yf.returnJson(False, 'postgresql配置文件不存在，请先启动或初始化服务!')
    data = yf.readFile(pg_conf)
    if type(data) == bool or not data:
        return yf.returnJson(False, '读取postgresql配置失败!')
    if data.find('#hot_standby') > -1:
        data = data.replace('#hot_standby', 'hot_standby')
        data = data.replace('#primary_conninfo', 'primary_conninfo')
        data = data.replace('#max_standby_streaming_delay',
                            'max_standby_streaming_delay')
        data = data.replace('#wal_receiver_status_interval',
                            'wal_receiver_status_interval')
        data = data.replace('#hot_standby_feedback', 'hot_standby_feedback')
        data = data.replace('#recovery_target_timeline',
                            'recovery_target_timeline')
    else:
        data = data.replace('hot_standby', '#hot_standby')
        data = data.replace('primary_conninfo', '#primary_conninfo')
        data = data.replace('max_standby_streaming_delay',
                            '#max_standby_streaming_delay')
        data = data.replace('wal_receiver_status_interval',
                            '#wal_receiver_status_interval')
        data = data.replace('hot_standby_feedback', '#hot_standby_feedback')
        data = data.replace('#recovery_target_timeline',
                            'recovery_target_timeline')

    if not yf.writeFile(pg_conf, data):
        return yf.returnJson(False, '配置文件写入失败!')

    res = restart(version)
    if res != 'ok':
        return yf.returnJson(False, '服务重启后未就绪: ' + str(res))
    return yf.returnJson(True, '设置成功')


def getSlaveList(version=''):

    db = pgDb()

    # 历史缺陷：这里有一句调试 `print(res)`，把非 JSON 文本写进 stdout，
    # 面板按 JSON 解析插件输出时会失败（整个「从库列表」不可用）。
    db.execute('select * from pg_stat_replication')
    # dlist = db.query('show slave status')
    # ret = []
    # for x in range(0, len(dlist)):
    #     tmp = {}
    #     tmp['Master_User'] = dlist[x]["Master_User"]
    #     tmp['Master_Host'] = dlist[x]["Master_Host"]
    #     tmp['Master_Port'] = dlist[x]["Master_Port"]
    #     tmp['Master_Log_File'] = dlist[x]["Master_Log_File"]
    #     tmp['Slave_IO_Running'] = dlist[x]["Slave_IO_Running"]
    #     tmp['Slave_SQL_Running'] = dlist[x]["Slave_SQL_Running"]
    #     ret.append(tmp)
    data = {}
    data['data'] = []

    return yf.getJson(data)


def getSlaveSSHByIp(version=''):
    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]

    ip = args['ip']
    if not checkSafeAccess(ip):
        return yf.returnJson(False, 'IP格式不合法！')

    conn = pSqliteDb('slave_id_rsa', 'pgsql_slave')
    data = conn.field('ip,port,db_user,id_rsa').where("ip=?", (ip,)).select()
    return yf.returnJson(True, 'ok', data)


def getSlaveSSHList(version=''):
    args = getArgs()
    data = checkArgs(args, ['page', 'page_size'])
    if not data[0]:
        return data[1]

    # 分页容错：历史缺陷是裸 int() → page=abc 直接 ValueError traceback
    page, page_size = _parsePageArgs(args, def_size=5)

    conn = pSqliteDb('slave_id_rsa', 'pgsql_slave')
    limit = str((page - 1) * page_size) + ',' + str(page_size)

    field = 'id,ip,port,db_user,id_rsa,ps,addtime'
    clist = conn.field(field).limit(limit).order('id desc').select()
    count = conn.count()

    data = {}
    _page = {}
    _page['count'] = count
    _page['p'] = page
    _page['row'] = page_size
    # 历史缺陷：`args['tojs']` 缺参时 KeyError traceback
    _page['tojs'] = args.get('tojs', 'getSlaveSSHPage')
    data['page'] = yf.getPage(_page)
    data['data'] = clist

    return yf.getJson(data)


def addSlaveSSH(version=''):
    import base64

    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]

    ip = args['ip']
    if ip == "":
        return yf.returnJson(True, 'ok')

    if not checkSafeAccess(ip):
        return yf.returnJson(False, 'IP格式不合法！')

    data = checkArgs(args, ['port', 'id_rsa'])
    if not data[0]:
        return data[1]

    id_rsa = args['id_rsa']
    port = args['port']
    
    if not str(port).isdigit():
        return yf.returnJson(False, '端口必须是数字！')

    user = 'root'
    addTime = time.strftime('%Y-%m-%d %X', time.localtime())

    conn = pSqliteDb('slave_id_rsa', 'pgsql_slave')
    data = conn.field('ip,id_rsa').where("ip=?", (ip,)).select()
    if len(data) > 0:
        res = conn.where("ip=?", (ip,)).save(
            'port,id_rsa', (port, id_rsa,))
    else:
        conn.add('ip,port,user,id_rsa,ps,addtime',
                 (ip, port, user, id_rsa, '', addTime))

    return yf.returnJson(True, '设置成功!')


def delSlaveSSH(version=''):
    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]

    ip = args['ip']
    if not checkSafeAccess(ip):
        return yf.returnJson(False, 'IP格式不合法！')

    conn = pSqliteDb('slave_id_rsa', 'pgsql_slave')
    conn.where("ip=?", (ip,)).delete()
    return yf.returnJson(True, 'ok')


def updateSlaveSSH(version=''):
    args = getArgs()
    data = checkArgs(args, ['ip', 'id_rsa'])
    if not data[0]:
        return data[1]

    ip = args['ip']
    if not checkSafeAccess(ip):
        return yf.returnJson(False, 'IP格式不合法！')

    id_rsa = args['id_rsa']
    conn = pSqliteDb('slave_id_rsa', 'pgsql_slave')
    conn.where("ip=?", (ip,)).save('id_rsa', (id_rsa,))
    return yf.returnJson(True, 'ok')


def getMasterRepSlaveList(version=''):
    args = getArgs()
    data = checkArgs(args, ['page', 'page_size'])
    if not data[0]:
        return data[1]

    # 分页容错：历史缺陷是裸 int() → page=abc 直接 ValueError traceback
    page, page_size = _parsePageArgs(args)
    data = {}

    conn = pSqliteDb('master_replication_user')
    limit = str((page - 1) * page_size) + ',' + str(page_size)

    field = 'id,username,password,accept,ps,addtime'
    clist = conn.field(field).limit(limit).order('id desc').select()
    count = conn.count()

    _page = {}
    _page['count'] = count
    _page['p'] = page
    _page['row'] = page_size
    _page['tojs'] = 'getMasterRepSlaveList'
    data['page'] = yf.getPage(_page)
    data['data'] = clist

    return yf.getJson(data)


def addMasterRepSlaveUser(version=''):
    args = getArgs()
    data = checkArgs(args, ['username', 'password', 'address'])
    if not data[0]:
        return data[1]

    address = args['address'].strip()
    username = args['username'].strip()
    password = args['password'].strip()

    if not checkSafeName(username):
        return yf.returnJson(False, '用户名不能带有特殊符号!')
    if not checkSafePassword(password):
        return yf.returnJson(False, '密码格式不合法!')
    if not checkSafeAccess(address):
        return yf.returnJson(False, '地址/IP段格式不合法!')

    if len(password) < 1:
        password = yf.md5(time.time())[0:8]

    if not re.match(r"^[\w\.-]+$", username):
        return yf.returnJson(False, '用户名不能带有特殊符号!')
    checks = ['root', 'mysql', 'test', 'sys', 'panel_logs']
    if username in checks or len(username) < 1:
        return yf.returnJson(False, '用户名不合法!')
    if password in checks or len(password) < 1:
        return yf.returnJson(False, '密码不合法!')

    pdb = pgDb()
    psdb = pSqliteDb('master_replication_user')

    if psdb.where("username=?", (username)).count() > 0:
        return yf.returnJson(False, '用户已存在!')

    sql = "CREATE ROLE " + username + " login replication password '" + password.replace("'", "''") + "'"
    pdb.execute(sql)

    pg_conf = pgHbaConf()
    data = yf.readFile(pg_conf)

    data = data + "\nhost   replication  " + \
        username + "   " + address + "     md5"

    yf.writeFile(pg_conf, data)

    addTime = time.strftime('%Y-%m-%d %X', time.localtime())
    psdb.add('username,password,accept,ps,addtime',
             (username, password, address, '', addTime))
    return yf.returnJson(True, '添加成功!')


def delMasterRepSlaveUser(version=''):
    args = getArgs()
    data = checkArgs(args, ['username'])
    if not data[0]:
        return data[1]

    name = args['username']
    if not checkSafeName(name):
        return yf.returnJson(False, '用户名不合法!')

    pdb = pgDb()
    psdb = pSqliteDb('master_replication_user')

    pdb.execute("drop user " + name)

    pg_hba = pgHbaConf()
    old_config = yf.readFile(pg_hba)
    new_config = re.sub(
        r'host\s*replication\s*{}.*'.format(name), '', old_config).strip()
    yf.writeFile(pg_hba, new_config)

    psdb.where("username=?", (args['username'],)).delete()
    return yf.returnJson(True, '删除成功!')


def getMasterRepSlaveUserCmd(version=''):
    args = getArgs()
    data = checkArgs(args, ['username', 'db'])
    if not data[0]:
        return data[1]

    username = args['username']
    db = args['db']
    
    if username != '' and not checkSafeName(username):
        return yf.returnJson(False, '用户名不合法!')
    if db != '' and not checkSafeName(db):
        return yf.returnJson(False, '数据库名不合法!')

    psdb = pSqliteDb('master_replication_user')
    mdir = getServerDir()
    port = getPgPort()
    localIp = yf.getLocalIp()
    f = 'username,password'
    if username == '':
        clist = psdb.field(f).limit('1').order('id desc').select()
    else:
        clist = psdb.field(f).where(
            "username=?", (username,)).order('id desc').select()

    if len(clist) == 0:
        return yf.returnJson(False, '请添加同步账户!')

    cmd = 'echo "' + clist[0]['password'].replace('"', '\\"') + '" | ' + mdir + '/bin/pg_basebackup -Fp --progress -D ' + mdir + \
        '/postgresql/data -h ' + localIp + ' -p ' + port + \
        ' -U ' + clist[0]['username'] + ' --password'

    data = {}
    data['cmd'] = cmd
    data['info'] = clist
    return yf.returnJson(True, 'ok!', data)


def slaveSyncCmd(version=''):
    data = {}
    data['cmd'] = 'cd ' + yf.shlexQuote(yf.getPanelDir()) + ' && python3 ' + \
        yf.shlexQuote(yf.getPanelDir() + '/plugins/postgresql/index.py') + ' do_full_sync'
    return yf.returnJson(True, 'ok!', data)


def writeDbSyncStatus(data):
    path = '/tmp/db_async_status.txt'
    yf.writeFile(path, json.dumps(data))


def doFullSync(version=''):

    db = pgDb()

    id_rsa_conn = pSqliteDb('slave_id_rsa', 'pgsql_slave')
    data = id_rsa_conn.field('ip,port,db_user,id_rsa').find()

    SSH_PRIVATE_KEY = getPluginDir() + "/pg_sync_id_rsa.txt"
    id_rsa = data['id_rsa'].replace('\\n', '\n')
    yf.writeFile(SSH_PRIVATE_KEY, id_rsa)
    if os.path.exists(SSH_PRIVATE_KEY):
        try:
            os.chmod(SSH_PRIVATE_KEY, 0o600)
        except Exception as _e:
            _log.debug('[postgresql] doFullSync 异常已忽略: %s', _e)

    ip = data["ip"]
    master_port = data['port']
    print("master ip:", ip)

    writeDbSyncStatus({'code': 0, 'msg': '开始同步...', 'progress': 0})

    import paramiko
    paramiko.util.log_to_file('paramiko.log')
    ssh = paramiko.SSHClient()

    print(SSH_PRIVATE_KEY)
    if not os.path.exists(SSH_PRIVATE_KEY):
        writeDbSyncStatus({'code': 0, 'msg': '需要配置SSH......', 'progress': 0})
        return 'fail'

    try:
        # ssh.load_system_host_keys()
        key = paramiko.RSAKey.from_private_key_file(SSH_PRIVATE_KEY)
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        print(ip, master_port)

        # pkey=key
        # key_filename=SSH_PRIVATE_KEY
        ssh.connect(hostname=ip, port=int(master_port),
                    username='root', pkey=key)
    except Exception as e:
        print(str(e))
        writeDbSyncStatus(
            {'code': 0, 'msg': 'SSH配置错误:' + str(e), 'progress': 0})
        return 'fail'

    writeDbSyncStatus({'code': 0, 'msg': '登录Master成功...', 'progress': 5})

    print("同步文件", "start")
    t = ssh.get_transport()
    sftp = paramiko.SFTPClient.from_transport(t)
    copy_status = sftp.get(
        "/www/server/pgsql/pgsql.db", getServerDir() + "/pgsql.db")
    print("同步信息:", copy_status)
    print("同步文件", "end")
    if copy_status == None:
        writeDbSyncStatus({'code': 2, 'msg': '数据库信息同步本地完成...', 'progress': 40})

    cmd = 'cd ' + yf.shlexQuote(yf.getPanelDir()) + ' && python3 ' + \
        yf.shlexQuote(yf.getPanelDir() + '/plugins/postgresql/index.py') + \
        ' get_master_rep_slave_user_cmd ' + yf.shlexQuote(json.dumps({'username': '', 'db': ''}))
    stdin, stdout, stderr = ssh.exec_command(cmd)
    result = stdout.read()
    result = result.decode('utf-8')
    cmd_data = json.loads(result)

    print(cmd_data)
    username = cmd_data['data']['info'][0]['username']
    password = cmd_data['data']['info'][0]['password']

    writeDbSyncStatus({'code': 3, 'msg': '数据库获取完成...', 'progress': 45})

    mdir = getServerDir()
    port = getPgPort()

    cmd = mdir + '/bin/pg_basebackup -Fp --progress -D ' + mdir + \
        '/postgresql/data -h ' + ip + ' -p ' + port + \
        ' -U ' + username + ' --password'
    print(cmd)

    cmd_tmp = getPluginDir() + "/cmd_run.sh"

    cmd_tmp_data = """#!/bin/expect
spawn %s
expect "Password:"
 
send "%s\r"

interact
""" % (cmd, password)

    yf.writeFile(cmd_tmp, cmd_tmp_data)
    if os.path.exists(cmd_tmp):
        try:
            os.chmod(cmd_tmp, 0o600)
        except Exception as _e:
            _log.debug('[postgresql] doFullSync 异常已忽略: %s', _e)

    yf.safeExecShell(['expect', cmd_tmp])

    writeDbSyncStatus({'code': 6, 'msg': '从库重启完成...', 'progress': 100})

    if os.path.exists(SSH_PRIVATE_KEY):
        try:
            os.remove(SSH_PRIVATE_KEY)
        except Exception as _e:
            _log.debug('[postgresql] doFullSync 异常已忽略: %s', _e)
    if os.path.exists(cmd_tmp):
        try:
            os.remove(cmd_tmp)
        except Exception as _e:
            _log.debug('[postgresql] doFullSync 异常已忽略: %s', _e)
    return True


def installPreInspection(version):
    return 'ok'


def uninstallPreInspection(version):
    return 'ok'

if __name__ == "__main__":
    func = sys.argv[1]

    version = "14.4"
    version_pl = getServerDir() + "/version.pl"
    if os.path.exists(version_pl):
        version = yf.readFile(version_pl).strip()

    if func == 'status':
        print(status(version))
    elif func == 'start':
        print(start(version))
    elif func == 'stop':
        print(stop(version))
    elif func == 'restart':
        print(restart(version))
    elif func == 'reload':
        print(reload(version))
    elif func == 'initd_status':
        print(initdStatus())
    elif func == 'initd_install':
        print(initdInstall())
    elif func == 'initd_uninstall':
        print(initdUinstall())
    elif func == 'install_pre_inspection':
        print(installPreInspection(version))
    elif func == 'uninstall_pre_inspection':
        print(uninstallPreInspection(version))
    elif func == 'conf':
        print(getConf())
    elif func == 'pg_hba_conf':
        print(pgHbaConf())
    elif func == 'config_tpl':
        print(configTpl())
    elif func == 'read_config_tpl':
        print(readConfigTpl())
    elif func == 'run_info':
        print(runInfo())
    elif func == 'run_log':
        print(runLog())
    elif func == 'slow_log':
        print(getSlowLog())
    elif func == 'db_status':
        print(pgDbStatus())
    elif func == 'set_db_status':
        print(pgSetDbStatus())
    elif func == 'set_user_pwd':
        print(setUserPwd())
    elif func == 'pg_port':
        print(getPgPort())
    elif func == 'set_pg_port':
        print(setPgPort())
    elif func == 'root_pwd':
        print(rootPwd())
    elif func == 'get_db_list':
        print(getDbList())
    elif func == 'add_db':
        print(addDb())
    elif func == 'del_db':
        print(delDb())
    elif func == 'set_db_rw':
        print(setDbRw(version))
    elif func == 'get_db_access':
        print(getDbAccess())
    elif func == 'set_db_access':
        print(setDbAccess())
    elif func == 'set_db_privileges':
        print(setDbPrivileges())
    elif func == 'pg_back':
        print(pgBack())
    elif func == 'pg_back_list':
        print(pgBackList())
    elif func == 'import_db_backup':
        print(importDbBackup())
    elif func == 'delete_db_backup':
        print(deleteDbBackup())
    elif func == 'sync_get_databases':
        print(syncGetDatabases())
    elif func == 'add_slave_ssh':
        print(addSlaveSSH(version))
    elif func == 'get_slave_list':
        print(getSlaveList(version))
    elif func == 'del_slave_ssh':
        print(delSlaveSSH(version))
    elif func == 'update_slave_ssh':
        print(updateSlaveSSH(version))
    elif func == 'get_slave_ssh_list':
        print(getSlaveSSHList(version))
    elif func == 'get_slave_ssh_by_ip':
        print(getSlaveSSHByIp(version))
    elif func == 'get_master_status':
        print(getMasterStatus(version))
    elif func == 'set_master_status':
        print(setMasterStatus(version))
    elif func == 'set_slave_status':
        print(setSlaveStatus(version))
    elif func == 'get_master_rep_slave_list':
        print(getMasterRepSlaveList(version))
    elif func == 'add_master_rep_slave_user':
        print(addMasterRepSlaveUser(version))
    elif func == 'del_master_rep_slave_user':
        print(delMasterRepSlaveUser(version))
    elif func == 'get_master_rep_slave_user_cmd':
        print(getMasterRepSlaveUserCmd(version))
    elif func == 'slave_sync_cmd':
        print(slaveSyncCmd(version))
    elif func == 'do_full_sync':
        print(doFullSync(version))
    else:
        print('error')
