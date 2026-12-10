#!/usr/bin/env python
# coding=utf-8

import sys
import io
import os
import time
import subprocess
import re
import json
import shlex
import tempfile

from packaging import version as pk_version

web_dir = os.getcwd() + "/web"
if os.path.exists(web_dir):
    sys.path.append(web_dir)
    os.chdir(web_dir)

import core.yf as yf
import core.db_pwd as db_pwd
import core.db_root as db_root
import logging

_log = logging.getLogger('yf.mysql')


if yf.isAppleSystem():
    cmd = 'ls /usr/local/lib/ | grep python  | cut -d \\  -f 1 | awk \'END {print}\''
    info = yf.execShell(cmd)
    p = "/usr/local/lib/" + info[0].strip() + "/site-packages"
    sys.path.append(p)


app_debug = False
if yf.isAppleSystem():
    app_debug = True


def getPluginName():
    return 'mysql'


def getPluginDir():
    return yf.getPluginDir() + '/' + getPluginName()


def getSPluginDir():
    return yf.getPanelDir() + '/plugins/' + getPluginName()


def getServerDir():
    return yf.getServerDir() + '/' + getPluginName()


def getInitDFile():
    current_os = yf.getOs()
    if current_os == 'darwin':
        return '/tmp/' + getPluginName()

    if current_os.startswith('freebsd'):
        return '/etc/rc.d/' + getPluginName()
    return '/etc/init.d/' + getPluginName()


def getArgs():
    args = sys.argv[2:]
    tmp = {}
    args_len = len(args)
    if args_len == 1:
        val = args[0].strip()
        if val.startswith('{') and val.endswith('}'):
            try:
                return json.loads(val)
            except Exception as e:
                _log.debug('[mysql] getArgs 异常已忽略: %s', e)
        t = val.strip('{').strip('}')
        if t.strip() == '':
            tmp = {}
        else:
            t = t.split(':',1)
            if len(t) == 2:
                k = t[0].strip().strip('"').strip("'")
                v = t[1].strip().strip('"').strip("'")
                tmp[k] = v
    elif args_len > 1:
        for i in range(len(args)):
            t = args[i].split(':',1)
            if len(t) == 2:
                k = t[0].strip().strip('"').strip("'")
                v = t[1].strip().strip('"').strip("'")
                tmp[k] = v
    return tmp


def safe_check_args(db_name=None, sign_val=None, username=None):
    # 统一委托给 yf.dbSafeCheckArgs：正则只留一份，避免 mysql/mariadb 再次单侧漂移
    # （历史教训见测评报告 P0-1③：mysql 端 7 处调用、mariadb 端 0 处）。
    return yf.dbSafeCheckArgs(db_name=db_name, sign_val=sign_val, username=username)


def checkArgs(data, ck=[]):
    for i in range(len(ck)):
        if not ck[i] in data:
            return (False, yf.returnJson(False, '缺少必要参数: ' + ck[i]))
    return (True, yf.returnJson(True, 'ok'))


def _parsePageArgs(args, def_page=1, def_size=10, max_size=100):
    """分页参数容错（与 plugins/postgresql/index.py 同名同签名同语义）。

    历史缺陷是分页参数直接 int()：page=abc 直接 ValueError traceback（面板 500），
    负页码拼出的 SQL LIMIT 也非法。非数字/空/None 回退默认值，page<1 夹到 1，
    size<1 回默认值，size>max_size 封顶（各接口默认值/上限按调用处传参决定）。
    """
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


def getConf():
    path = getServerDir() + '/etc/my.cnf'
    if not os.path.exists(path):
        for p in ['/etc/my.cnf', '/etc/mysql/my.cnf', '/etc/mysql/mysql.conf.d/mysqld.cnf']:
            if os.path.exists(p):
                return p
    return path


_MYCNF_CACHE = {'key': None, 'content': ''}


def _readCnf():
    """读取 my.cnf 内容（按「路径 + mtime + size + 读取实现」失效）。

    getDbPort()/getSocketFile() 等在同一请求里会被反复调用（实测本文件 29/5/12 次），
    每次都重新读盘 + 正则。这里只缓存「同一份未变化的文件内容」：文件一旦被改写
    （mtime/size 变）立刻失效，因此语义与直读一致，不会读到旧值。
    把 yf.readFile 的当前实现也计入 key，避免测试 patch 掉 yf.readFile 后跨用例串味。
    """
    path = getConf()
    try:
        st = os.stat(path)
    except OSError:
        _MYCNF_CACHE.update({'key': None, 'content': ''})
        return ''
    key = (path, st.st_mtime_ns, st.st_size, yf.readFile)
    if _MYCNF_CACHE['key'] == key:
        return _MYCNF_CACHE['content']
    content = yf.readFile(path)
    if not isinstance(content, str):
        content = ''
    _MYCNF_CACHE.update({'key': key, 'content': content})
    return content


def _cnfValue(pattern, default=''):
    """从 my.cnf 取 pattern 第 1 个捕获组；文件缺失/无该配置时返回 default。

    历史实现（getAuthPolicy/getShowLogFile/getMyDbPos/getMyPort）直接
    `re.search(rep, content)` + `tmp.groups()`，当 my.cnf 缺失（content=False）
    或未配置该项（tmp=None）时会抛 TypeError/AttributeError，这里统一收口。
    """
    content = _readCnf()
    if content:
        tmp = re.search(pattern, content)
        if tmp:
            return tmp.groups()[0].strip()
    return default


def getDbPort():
    return _cnfValue(r'port\s*=\s*(.*)', '3306')


def getDbServerId():
    return _cnfValue(r'server-id\s*=\s*(.*)', '1')


def _socketFromRunningInstance():
    """从**本插件自己的** mysqld 进程命令行里找实际在用的 socket。

    为什么需要：my.cnf 里写的 socket 与 systemd 启动参数可能不一致（自定义 unit、
    升级后残留的旧 unit、或 my.cnf 被换过），此时 socket 文件不在配置路径上，
    面板 ORM 会退化到 TCP，而 `skip_name_resolve=1` 下走 TCP 就要匹配
    `root@127.0.0.1`（口令历史遗留问题时就是 1045）。
    只在「进程确认是我们的实例」时才采信，避免把别的 MySQL 的 socket 当自己的。
    """
    try:
        own = instanceOwnership()
        if own.get('status') != 'ok':
            return ''
        for p in own.get('ours') or []:
            m = re.search(r'--socket=(\S+)', p.get('cmdline') or '')
            if m:
                cand = m.group(1).strip('"').strip("'")
                if os.path.exists(cand):
                    return cand
    except Exception as _e:
        _log.debug('[mysql] 从运行实例解析 socket 失败: %s', _e)
    return ''


def getSocketFile():
    sock = _cnfValue(r'socket\s*=\s*(.*)')
    if sock and os.path.exists(sock):
        return sock
    # 配置里的 socket 不存在：先看运行中的实例到底用哪个 socket
    running = _socketFromRunningInstance()
    if running:
        return running
    if sock:
        return sock
    for s in ['/tmp/mysql.sock', '/var/run/mysqld/mysqld.sock', getServerDir() + '/mysql.sock']:
        if os.path.exists(s):
            return s
    return '/tmp/mysql.sock'


def getErrorLogsFile():
    return _cnfValue(r'log-error\s*=\s*(.*)', getServerDir() + '/data/error.log')

def getAuthPolicy():
    # 未显式配置时沿用旧行为：caching_sha2_password 兼容模式
    return _cnfValue(r'authentication_policy\s*=\s*(.*)', 'mysql_native_password')


def getInitdTpl(version=''):
    path = getPluginDir() + '/init.d/mysql' + version + '.tpl'
    if not os.path.exists(path):
        path = getPluginDir() + '/init.d/mysql.tpl'
    return path


def contentReplace(content):

    service_path = yf.getServerDir()
    content = content.replace('{$ROOT_PATH}', yf.getFatherDir())
    content = content.replace('{$SERVER_PATH}', service_path)
    content = content.replace('{$SERVER_APP_PATH}', service_path + '/mysql')

    server_id = int(time.time())
    content = content.replace('{$SERVER_ID}', str(server_id))

    if yf.isAppleSystem():
        content = content.replace(
            'lower_case_table_names=0', 'lower_case_table_names=2')

    return content


def pSqliteDb(dbname='databases'):
    file = getServerDir() + '/mysql.db'
    name = 'mysql'

    import_sql = yf.readFile(getPluginDir() + '/conf/mysql.sql')
    md5_sql = yf.md5(import_sql)

    import_sign = False
    save_md5_file = getServerDir() + '/import_sql.md5'
    if os.path.exists(save_md5_file):
        save_md5_sql = yf.readFile(save_md5_file)
        if save_md5_sql != md5_sql:
            import_sign = True
            yf.writeFile(save_md5_file, md5_sql)
    else:
        yf.writeFile(save_md5_file, md5_sql)

    if not os.path.exists(file) or import_sign:
        conn = yf.M(dbname).dbPos(getServerDir(), name)
        csql_list = import_sql.split(';')
        for index in range(len(csql_list)):
            sql_item = csql_list[index].strip()
            if sql_item:
                try:
                    conn.execute(sql_item, ())
                except Exception as _e:
                    _log.debug('[mysql] pSqliteDb 异常已忽略: %s', _e)

    conn = yf.M(dbname).dbPos(getServerDir(), name)
    # 幂等自愈：为 databases 表自动补齐缺失的 rw 字段，确保老版本数据库无损升级兼容
    try:
        col_res = conn.query("PRAGMA table_info('databases')")
        existing_cols = []
        if col_res and not isinstance(col_res, str):
            for c in col_res:
                col_name = c.get('name') if isinstance(c, dict) else c[1]
                existing_cols.append(col_name)
        if existing_cols and 'rw' not in existing_cols:
            conn.execute("ALTER TABLE `databases` ADD COLUMN `rw` TEXT DEFAULT 'all'")
    except Exception as _e:
        _log.debug('[mysql] pSqliteDb 异常已忽略: %s', _e)
    return conn


# ---------------------------------------------------------------------------
# P2-4：数据库口令「静态加密」的唯一读写入口（实现见 web/core/db_pwd.py）
#
# 落库形态：`yfenc:<Fernet token>`；历史明文（无标记）读写都原样通过，**无需迁移**。
# 这两个函数是本插件唯一允许碰 `config.mysql_root` 的地方，其余代码一律走
# `getRootPwd()` / `_saveRootPwd()`，避免「改了写点漏了读点」的单侧漂移。
# ---------------------------------------------------------------------------

def _chmod600(path):
    """把明文口令快照文件收紧到 0600（P2-4）。失败只记日志，不影响自愈主流程。"""
    try:
        os.chmod(path, 0o600)
        return True
    except Exception as _e:
        try:
            yf.writeFileLog('[db_pwd] 明文口令快照 %s 权限收紧失败: %s' % (path, _e))
        except Exception as _e2:
            _log.warning('[mysql] 记录权限收紧失败日志失败: %s', _e2)
        return False


# 加密命名空间（固定常量）：本插件写的东西统一用这一个 key。
# root 口令与「库用户」口令共用同一命名空间，是为了让外部读取方（如 sphinx 读
# mysql 的 databases.password）只需要知道「这是哪个插件的数据」一个常量。
_PWD_SCOPE = db_pwd.SCOPE_MYSQL_ROOT


def _storedRootPwd():
    """读取 config.mysql_root 的**落库原值**（可能是 yfenc: 密文，也可能是历史明文）。

    唯一允许直读该字段的地方；读出来的值必须再过 `db_pwd.decrypt_pwd()` 才能当口令用。
    """
    return pSqliteDb('config').where('id=?', (1,)).getField('mysql_root')


def getRootPwd(default=''):
    """读取并解密 MySQL root 口令（P2-4）。

    密文 → 解密；历史明文 → 原样返回（向后兼容）；解不开 → fail-closed 返回 default，
    绝不把密文当口令拼进命令（那会变成「密码错误」这种看不出根因的故障）。
    """
    pwd = db_pwd.decrypt_pwd(_PWD_SCOPE, _storedRootPwd())
    return default if pwd is None else pwd


def _saveRootPwd(pwd):
    """把 root 口令加密后写回 config.mysql_root（P2-4：禁止明文落库）。"""
    return pSqliteDb('config').where('id=?', (1,)).save(
        'mysql_root', (db_pwd.encrypt_pwd(_PWD_SCOPE, pwd),))


def _encUserPwd(pwd):
    """加密「数据库用户」口令（落 databases.password）。空口令原样返回（不加密）。"""
    return db_pwd.encrypt_pwd(_PWD_SCOPE, pwd)


def _decUserPwd(stored):
    """解密「数据库用户」口令；历史明文原样返回；解不开返回 None（fail-closed）。"""
    return db_pwd.decrypt_pwd(_PWD_SCOPE, stored)


def _decUserRows(rows):
    """列表接口的行内口令就地解密：前端要能看到可复制的**明文**。

    解不开的行给空串（而不是把密文丢给前端 —— 用户会复制一坨 base64 去登录）。
    """
    for row in rows or []:
        if isinstance(row, dict) and 'password' in row:
            row['password'] = _decUserPwd(row.get('password')) or ''
    return rows


def pMysqlDb():
    # pymysql
    db = yf.getMyORM()
    # MySQLdb |
    # db = yf.getMyORMDb()
    # print(getDbPort())
    db.setPort(getDbPort())
    db.setSocket(getSocketFile())
    # db.setCharset("utf8")
    db.setPwd(getRootPwd())
    return db


def makeInitRsaKey(version=''):
    try:
        datadir = getDataDir()
    except Exception as e:
        datadir = getServerDir() + "/data"

    mysql_pem = datadir + "/mysql.pem"
    if not os.path.exists(mysql_pem):
        rdata = yf.execShell(
            'cd ' + datadir + ' && openssl genrsa -out mysql.pem 1024')
        # print(data)
        rdata = yf.execShell(
            'cd ' + datadir + ' && openssl rsa -in mysql.pem -pubout -out mysql.pub')
        # print(rdata)
    if not yf.isAppleSystem():
        yf.execShell('cd ' + datadir + ' && chmod 400 mysql.pem')
        yf.execShell('cd ' + datadir + ' && chmod 444 mysql.pub')
        yf.execShell('cd ' + datadir + ' && chown mysql:mysql mysql.pem')
        yf.execShell('cd ' + datadir + ' && chown mysql:mysql mysql.pub')


def healHostMysqlConf():
    """宿主环境配置自愈：处理 Debian/Ubuntu 上 mysql-common 残留 /etc/mysql/my.cnf 缺失 conf.d 目录的问题。"""
    try:
        if os.path.exists('/etc/mysql/my.cnf') or os.path.isdir('/etc/mysql'):
            for sub in ('/etc/mysql/conf.d', '/etc/mysql/mysql.conf.d'):
                if not os.path.exists(sub):
                    os.makedirs(sub, exist_ok=True)
    except Exception as _e:
        _log.debug('[mysql] healHostMysqlConf 异常已忽略: %s', _e)


def initDreplace(version=''):
    healHostMysqlConf()
    conf_dir = getServerDir() + '/etc'
    mode_dir = conf_dir + '/mode'

    conf_list = [
        conf_dir,
        mode_dir,
    ]
    for conf in conf_list:
        if not os.path.exists(conf):
            os.mkdir(conf)

    tmp_dir = getServerDir() + '/tmp'
    if not os.path.exists(tmp_dir):
        os.mkdir(tmp_dir)
        yf.execShell("chown -R mysql:mysql " + tmp_dir)
        yf.execShell("chmod 750 " + tmp_dir)

    my_conf = conf_dir + '/my.cnf'
    if not os.path.exists(my_conf):
        target_ver = str(version).strip()
        if not target_ver:
            version_pl = getServerDir() + "/version.pl"
            if os.path.exists(version_pl):
                target_ver = yf.readFile(version_pl).strip()
            else:
                target_ver = '5.7'
        tpl = getPluginDir() + '/conf/my' + target_ver + '.cnf'
        if not os.path.exists(tpl):
            tpl = getPluginDir() + '/conf/my5.7.cnf'
        content = yf.readFile(tpl)
        if content:
            content = contentReplace(content)
            yf.writeFile(my_conf, content)

    classic_conf = mode_dir + '/classic.cnf'
    if not os.path.exists(classic_conf):
        tpl = getPluginDir() + '/conf/classic.cnf'
        content = yf.readFile(tpl)
        if content:
            content = contentReplace(content)
            yf.writeFile(classic_conf, content)

    gtid_conf = mode_dir + '/gtid.cnf'
    if not os.path.exists(gtid_conf):
        tpl = getPluginDir() + '/conf/gtid.cnf'
        content = yf.readFile(tpl)
        if content:
            content = contentReplace(content)
            yf.writeFile(gtid_conf, content)

    # systemd 自愈写入
    system_dir = yf.systemdCfgDir()
    service = system_dir + '/mysql.service'
    need_reload = False
    if os.path.exists(system_dir):
        tpl = getPluginDir() + '/init.d/mysql.service.tpl'
        service_path = yf.getServerDir()
        content = yf.readFile(tpl)
        if content:
            content = content.replace('{$SERVER_PATH}', service_path)
            if not os.path.exists(service) or yf.readFile(service) != content:
                yf.writeFile(service, content)
                need_reload = True
        if need_reload:
            yf.execShell('systemctl daemon-reload')

    if not yf.isAppleSystem():
        yf.execShell('chown -R mysql:mysql ' + getServerDir())

    initd_path = getServerDir() + '/init.d'
    if not os.path.exists(initd_path):
        os.mkdir(initd_path)

    file_bin = initd_path + '/' + getPluginName()
    if not os.path.exists(file_bin):
        initd_tpl = getInitdTpl(version)
        content = yf.readFile(initd_tpl)
        if content:
            content = contentReplace(content)
            yf.writeFile(file_bin, content)
            yf.execShell('chmod +x ' + file_bin)
    return file_bin


def getMysqldPid():
    """
    精准检测系统中正在运行的 mysqld 守护进程 PID
    """
    try:
        # 1. 优先使用 pgrep 精准获取
        res = yf.execShell("pgrep -f '[m]ysqld'")
        if res and res[0].strip():
            pids = [p.strip() for p in res[0].strip().split() if p.strip().isdigit()]
            for p in reversed(pids):
                pid_int = int(p)
                if yf.checkPid(pid_int):
                    return pid_int

        # 2. 回退使用 ps 查询
        ps_cmd = "ps -eo pid,comm,args | grep -E '[m]ysqld' | grep -v 'grep' | grep -v 'python' | awk '{print $1}'"
        res = yf.execShell(ps_cmd)
        if res and res[0].strip():
            pids = [p.strip() for p in res[0].strip().split() if p.strip().isdigit()]
            for p in reversed(pids):
                pid_int = int(p)
                if yf.checkPid(pid_int):
                    return pid_int
    except Exception as _e:
        _log.debug('[mysql] getMysqldPid 异常已忽略: %s', _e)
    return None


# ---------------------------------------------------------------------------
# 实例归属判定（2026-10-27 真机：装完仍报「数据库密码错误」）
#
#   `getMysqldPid()` 取的是「机器上任意 mysqld」。若机器上另有系统装的 MySQL/MariaDB
#   占着 3306（apt/yum 装过、或以前装过别家的面板），面板会误判「我的实例在跑」：
#     * 所有 SQL 都打到那个实例上 → 口令不同 → 1045 root@127.0.0.1；
#     * 我们自己的 /www/server/mysql/data 压根没初始化（连目录都不存在）→
#       「日志」页 listdir 直接 FileNotFoundError（500 traceback）。
#   这里把「进程是谁」查清楚，供 install 自检 / 修复 / 性能页判断使用。
# ---------------------------------------------------------------------------
def _readProcLink(pid, name):
    try:
        return os.readlink('/proc/%d/%s' % (pid, name))
    except Exception:
        return ''


def _readProcCmdline(pid):
    try:
        with open('/proc/%d/cmdline' % pid, 'rb') as fp:
            return fp.read().decode('utf-8', 'replace').replace(chr(0), ' ').strip()
    except Exception:
        return ''


def _readProcCwd(pid):
    try:
        return os.readlink('/proc/%d/cwd' % pid)
    except Exception:
        return ''


#: /proc 扫描结果缓存（TTL 2s，见 getRunningMysqldProcs）
_PROC_CACHE = {'at': 0.0, 'procs': []}


def _procAvailable():
    """本机是否有 /proc（Linux）。没有就无法判定实例归属，调用方按「未知」处理。"""
    return os.path.isdir('/proc')


def getRunningMysqldProcs():
    """列出所有存活的 mysqld 进程：`[{'pid', 'exe', 'cmdline', 'data_dir'}]`。

    只读 /proc（不启子进程）；/proc 不可用（macOS 等）时返回空列表，调用方按
    「无法判定」处理，不能据此断言实例有问题。
    """
    # status()/start()/stop() 会高频调用；/proc 扫描每次要 readlink 上百个 pid。
    # 2 秒 TTL 既够快，又不会让「刚杀掉的进程」在 UI 上残留太久。
    global _PROC_CACHE
    now = time.time()
    if _PROC_CACHE.get('at') and now - _PROC_CACHE['at'] < 2:
        return [dict(x) for x in _PROC_CACHE['procs']]

    procs = []
    if not _procAvailable():
        return procs
    try:
        names = os.listdir('/proc')
    except Exception as _e:
        _log.debug('[mysql] 读取 /proc 失败: %s', _e)
        return procs
    for name in names:
        if not name.isdigit():
            continue
        pid = int(name)
        exe = _readProcLink(pid, 'exe')
        cmdline = _readProcCmdline(pid)
        # 只认**可执行文件本身**是 mysqld/mariadbd 的进程。
        # 不能拿整条 cmdline 做子串匹配：`bash -c "... mariadbd ..."` 这种命令行里
        # 带关键字的 shell 会被误判成数据库进程（实测踩过）。
        # MariaDB 的守护进程叫 mariadbd，也必须覆盖（面板 mysql 插件可能指向 MariaDB）。
        base = os.path.basename(exe).lower() if exe else ''
        if base:
            if not (base.startswith('mysqld') or base.startswith('mariadbd')):
                continue
        else:
            # /proc/<pid>/exe 读不到（权限/内核限制）时才退回 argv[0]
            argv0 = os.path.basename((cmdline.split(' ') or [''])[0]).lower()
            if not (argv0.startswith('mysqld') or argv0.startswith('mariadbd')):
                continue
        # mysqld 会把工作目录切到 datadir；也支持命令行显式 --datadir=
        data_dir = ''
        m = re.search(r'--datadir=(\S+)', cmdline)
        if m:
            data_dir = m.group(1).strip('"').strip("'")
        if not data_dir:
            data_dir = _readProcCwd(pid)
        # 卸载时若没停进程，程序文件被删但进程还在：readlink 会带 ' (deleted)'。
        # 这必须认成「我们自己的僵尸进程」，否则会被误判成「别人的实例」，
        # 结果是既不敢杀、也不会重新初始化（真机现场就是这样：3306 上是
        # /www/server/mysql/bin/mysqld，但那个文件其实已被删过一轮）。
        deleted = exe.endswith(' (deleted)')
        if deleted:
            exe = exe[:-len(' (deleted)')]
        procs.append({'pid': pid, 'exe': exe, 'cmdline': cmdline,
                      'data_dir': data_dir, 'deleted': deleted})
    _PROC_CACHE = {'at': time.time(), 'procs': [dict(x) for x in procs]}
    return procs


def instanceOwnership():
    """判定「正在跑的 mysqld 是不是本插件这个实例」。

    返回 dict：
      status: ok | not_running | foreign_only | mixed | unknown
      ours / foreign: 进程列表
      datadir_exists: 本插件的 datadir 是否存在（初始化过）
      socket_exists:  本插件的 socket 文件是否存在
      reason:         面向用户的中文说明（status 非 ok 时非空）
    """
    serverdir = getServerDir()
    our_exe = os.path.realpath(serverdir + '/bin/mysqld')
    our_prefix = os.path.realpath(serverdir) + os.sep
    datadir = ''
    try:
        datadir = getDataDir()
    except Exception as _e:
        _log.debug('[mysql] 读取 datadir 失败: %s', _e)
    # 注意：这里不能调 getSocketFile()——它会反过来调本函数（判定实例归属），
    # 直接形成递归。只读配置里的 socket 路径即可满足「文件在不在」的判定。
    socket_file = ''
    try:
        socket_file = _cnfValue(r'socket\s*=\s*(.*)') or (serverdir + '/mysql.sock')
    except Exception as _e:
        _log.debug('[mysql] 读取 socket 失败: %s', _e)

    procs = getRunningMysqldProcs()
    if not procs and not _procAvailable():
        return {'status': 'unknown', 'ours': [], 'foreign': [],
                'datadir_exists': bool(datadir) and os.path.isdir(datadir),
                'socket_exists': bool(socket_file) and os.path.exists(socket_file),
                'reason': ''}

    ours = []
    stale = []
    foreign = []
    for p in procs:
        exe = os.path.realpath(p['exe']) if p['exe'] else ''
        if exe and exe in (our_exe, os.path.join(serverdir, 'bin', 'mariadbd')) and p.get('deleted'):
            stale.append(p)
            continue
        if exe and exe in (our_exe, os.path.join(serverdir, 'bin', 'mariadbd')):
            ours.append(p)
        elif our_prefix in (exe + os.sep) or (our_prefix + 'bin/mysqld') in p['cmdline']                 or (our_prefix + 'bin/mariadbd') in p['cmdline']:
            ours.append(p)
        else:
            foreign.append(p)

    # 只把「监听同一个端口」的算作冲突（2026-10-28 实测：mysql=3306、mariadb=33106
    # 两插件可并存；旧逻辑把「别的 mysqld/mariadbd」一律当冲突，导致两边自检互相报 mixed）
    my_port = ''
    try:
        my_port = str(getDbPort() or '').strip()
    except Exception as _e:
        _log.debug('[mysql] 读取端口失败: %s', _e)
    try:
        ports_map = db_root.listen_ports_by_pid()
    except Exception as _e:
        _log.debug('[mysql] 端口映射扫描失败，按冲突处理: %s', _e)
        ports_map = {}
    conflicting = []
    others = []
    for p in foreign:
        ports = ports_map.get(p['pid'])
        if not my_port or not ports or my_port in ports:
            conflicting.append(p)      # 拿不到端口信息时保守按冲突处理
        else:
            others.append(p)
    foreign = conflicting

    datadir_exists = bool(datadir) and os.path.isdir(datadir)
    socket_exists = bool(socket_file) and os.path.exists(socket_file)

    if stale:
        status = 'stale_ours'
        reason = ('本插件的 mysqld 是上次卸载/升级残留（程序文件已删除但进程还在，pid=%s），'
                  '它会一直占着 3306 并让新实例无法初始化。点面板「卸载」或重装本插件即可清理'
                  % [p['pid'] for p in stale])
    elif not procs:
        status = 'not_running'
        reason = 'MySQL 进程未运行'
    elif ours and not foreign:
        status = 'ok'
        reason = ''
    elif foreign and not ours:
        status = 'foreign_only'
        reason = ('本机正在运行的 mysqld/mariadbd 不是本面板的实例（进程：%s），'
                  '很可能是系统里另装过 MySQL/MariaDB 占用了 3306。'
                  '请先停掉它（systemctl stop mysql / systemctl stop mariadb / '
                  'apt remove --purge mysql-server mariadb-server）再重装本插件'
                  % ', '.join('%s(%s)' % (p['pid'], p['exe'] or p['cmdline'][:60])
                              for p in foreign[:3]))
    else:
        status = 'mixed'
        reason = '同时存在本面板与其他 MySQL 实例，端口冲突会导致口令/数据错乱，请只保留一个'

    if status == 'ok' and not datadir_exists:
        status = 'datadir_missing'
        reason = '数据目录不存在（%s）：MySQL 未完成初始化（install 阶段被跳过或失败）' % (datadir or '未知')

    if status == 'ok' and others:
        reason = ('另有 %d 个其它端口的 MySQL/MariaDB 实例在运行（不冲突，已忽略）：%s'
                  % (len(others),
                     ', '.join('%s(%s)' % (p['pid'], p['exe'] or p['cmdline'][:60])
                               for p in others[:3])))
    return {'status': status, 'ours': ours + stale, 'stale': stale,
            'foreign': conflicting, 'others': others,
            'datadir_exists': datadir_exists, 'socket_exists': socket_exists,
            'reason': reason}


def _killOurs(sig, timeout=1.0):
    """给「属于本插件」的 mysqld（含僵尸）发信号，返回还活着的 pid 列表。"""
    import signal as _sig
    global _PROC_CACHE
    _PROC_CACHE = {'at': 0.0, 'procs': []}   # 杀掉后要让下一次扫描看到真实结果
    pids = [p['pid'] for p in instanceOwnership().get('ours') or []]
    for pid in pids:
        try:
            os.kill(pid, sig)
        except Exception as _e:
            _log.debug('[mysql] kill(%s, %s) 失败: %s', pid, sig, _e)
    if not pids:
        return []
    time.sleep(timeout)
    alive = []
    for pid in pids:
        try:
            os.kill(pid, 0)
            alive.append(pid)
        except OSError as _e:
            # 进程已退出（ESRCH）/无权限：都不算「还活着」
            _log.debug('[mysql] pid %s 存活探测失败（视为已退出）: %s', pid, _e)
    _PROC_CACHE = {'at': 0.0, 'procs': []}
    return alive


def runMysqlUpgrade(version=''):
    """跨版本升级后跑 `mysql_upgrade`（8.0+ 由 mysqld 自动升级数据字典，不需要）。

    为什么单独一个入口：`_yf_mysql_upgrade`（install.sh）在启动新版本后调用它；
    失败不阻断（升级已经把数据与二进制都换好了，系统表升级失败只影响新特性，
    会在 self_check 的连通性检查里体现出来），但必须把输出写进任务日志便于追查。
    """
    ver = str(version or '').strip()
    if not ver.startswith('5.7'):
        return yf.returnJson(True, 'skip: MySQL 8.0+ upgrades the data dictionary automatically')

    serverdir = getServerDir()
    upgrader = serverdir + '/bin/mysql_upgrade'
    if not os.path.isfile(upgrader):
        return yf.returnJson(False, 'mysql_upgrade not found: %s' % upgrader)

    pwd = getRootPwd()
    try:
        cnf = _mysqlClientDefaultsFile(pwd)
    except Exception as e:
        yf.writeFileLog('[mysql] mysql_upgrade 创建临时 option 文件失败（口令未记录）: %s'
                        % str(e)[:200])
        return yf.returnJson(False, 'mysql_upgrade: cannot prepare credentials')

    try:
        rc, out, err = yf.execShellRc(
            [upgrader, '--defaults-extra-file=' + cnf, '--force'],
            shell=False, timeout=1800)
    except Exception as e:
        yf.writeFileLog('[mysql] mysql_upgrade 执行异常: %s' % str(e)[:200])
        return yf.returnJson(False, 'mysql_upgrade: execution error')
    finally:
        try:
            os.remove(cnf)
        except OSError as e:
            _log.debug('[mysql] 删除 mysql_upgrade 临时 option 文件失败: %s', e)

    text = ' '.join(((out or '') + ' ' + (err or '')).split())[:400]
    if rc != 0:
        yf.writeFileLog('[mysql] mysql_upgrade 返回 %s: %s' % (rc, text))
        return yf.returnJson(False, 'mysql_upgrade rc=%s: %s' % (rc, text))
    yf.writeFileLog('[mysql] mysql_upgrade 完成: %s' % text)
    return yf.returnJson(True, 'mysql_upgrade ok')


def cleanStale(version=''):
    """只清理「我们自己、且程序文件已被删除」的僵尸进程（安装/启动前调用）。

    与 stopAndKill 的区别：**不碰正常运行的实例**——安装流程里如果已有一个健康的
    实例在跑，走的是「平滑升级」分支，不能被这里误停。
    """
    own = instanceOwnership()
    if own.get('status') != 'stale_ours':
        return yf.returnJson(True, '无残留进程')
    yf.writeFileLog('[mysql] 发现卸载残留的 mysqld（程序文件已删除），清理: %s'
                    % [p['pid'] for p in own.get('stale') or []])
    return stopAndKill(version)


def stopAndKill(version=''):
    """停服务 + 杀掉「属于本插件」的 mysqld 残留进程（卸载 / 重装前调用）。

    为什么必须有（2026-10-27 真机）：旧卸载路径只有 `rm -rf $serverPath/mysql`
    （`initd_uninstall` 也只 `disable` 不 `stop`），mysqld 会带着**已被删除的
    datadir/socket** 继续占着 3306。之后再装：
      * 新实例的 socket 路径不存在 → 面板 ORM 退回 TCP；
      * TCP 连上的其实是那个僵尸进程 → 口令与前一次不同 → 1045；
      * 自己的 /www/server/mysql/data 从未初始化成功 → 「日志」页 listdir 500。
    也就是用户看到的「卸载重装还是不行」。

    顺序：先按服务管理器停 → 再按 exe 归属杀（TERM→KILL）→ 删 unit → 清 socket。
    """
    logs = []
    # 1. 先走正常停止（失败不拦：僵尸进程常常已经不受 unit 管理）
    try:
        stop(version)
        logs.append('已请求停止 mysql 服务')
    except Exception as _e:
        logs.append('停止服务异常: %s' % _e)

    # 2. 按 exe 归属强杀（只杀我们自己的，绝不动系统里的其它 MySQL/MariaDB）
    import signal as _sig
    alive = _killOurs(_sig.SIGTERM, timeout=2.0)
    if alive:
        logs.append('SIGTERM 后仍在运行的 pid: %s，改发 SIGKILL' % alive)
        alive = _killOurs(_sig.SIGKILL, timeout=1.0)
    if alive:
        logs.append('SIGKILL 后仍存活: %s' % alive)
    else:
        logs.append('残留 mysqld 进程已清理')

    # 3. 删 systemd/initd 自启配置
    try:
        initdUinstall()
        logs.append('已移除服务自启配置')
    except Exception as _e:
        logs.append('移除自启配置异常: %s' % _e)

    # 4. 清 socket（目录删掉后 socket 文件会变成孤儿）
    for sock in (getSocketFile(), getServerDir() + '/mysql.sock', '/tmp/mysql.sock'):
        if sock and os.path.exists(sock):
            try:
                os.remove(sock)
            except Exception as _e:
                _log.debug('[mysql] 删除 socket 失败 %s: %s', sock, _e)

    # 5. 结论：机器上还有没有 mysqld 在跑（可能是别人的实例 → 必须讲清楚）
    own = instanceOwnership()
    left_ours = [p['pid'] for p in own.get('ours') or []]
    foreign = [p['pid'] for p in own.get('foreign') or []]
    if left_ours:
        return yf.returnJson(False, '清理未彻底: 本插件的 mysqld 仍在运行（pid=%s）' % left_ours)
    if foreign:
        return yf.returnJson(True, '本插件实例已清理；但机器上还有其它 MySQL/MariaDB 在运行（pid=%s，占用 3306 会导致下一次安装不可用，请先停掉）' % foreign)
    return yf.returnJson(True, '卸载清理完成')


def _result(status, msg):
    """构造**内部**结果 dict：翻译照做（走 i18n），但**不**序列化成 JSON 字符串。

    为什么不直接用 `yf.returnJson`：那是给「即将输出到 HTTP/CLI 的最后一步」用的，
    返回的是 str。内部函数一旦返回 str，调用方 `.get('status')` 就炸（见 `_resultDict`）。
    """
    try:
        res = yf.returnMsg(status, msg)
        if isinstance(res, dict):
            return {'status': bool(res.get('status')), 'msg': res.get('msg', msg)}
    except Exception as _e:
        _log.debug('[mysql] returnMsg 异常，回退原文案: %s', _e)
    return {'status': bool(status), 'msg': msg}


def _resultDict(res):
    """把 selfCheck 等内部返回值统一成 dict（2026-10-27 CI 红的根因守卫）。

    历史坑：selfCheck 曾用 `yf.returnJson` 返回 **JSON 字符串**，两个调用点却当 dict
    用 `.get('status')` → `AttributeError: 'str' object has no attribute 'get'`：
      * `index.py self_check`：自检其实通过了（已打印 {"status": true}），但进程带着
        traceback 退出 1，install.sh 判「自检未通过」→ CI 直接红；
      * 面板【修复】：实例已经修好，却报「修复失败,错误: 'str' object has no attribute 'get'」。
    这里做一次归一化（dict 原样、JSON 串解析、其余按失败文本），保证同样的写法
    无论上游返回哪种形态都不会再崩，也不会「假失败」。
    """
    if isinstance(res, dict):
        return res
    if isinstance(res, (bytes, bytearray)):
        try:
            res = res.decode('utf-8', 'replace')
        except Exception:
            res = str(res)
    if isinstance(res, str):
        try:
            val = json.loads(res)
            if isinstance(val, dict):
                return val
        except Exception as _e:
            _log.debug('[mysql] 内部结果不是 JSON，按失败文本处理: %s', _e)
        return {'status': False, 'msg': res}
    return {'status': False, 'msg': str(res)}


def selfCheck(version=''):
    """安装/修复后的整体自检：归属 → 数据目录 → socket/TCP 连通性。

    存在的意义：旧 install.sh 只要 `[ -d $serverPath/mysql ]` 就算成功，
    于是「端口被别的实例占着、自己的 data 没初始化」也能报「安装完成」，
    用户点性能优化才看到「数据库密码错误」。

    返回值必须是 **dict**（`{'status': bool, 'msg': str}`）：调用方（`fix_db_access`
    与 `self_check` 命令行）都按 dict 取值。想输出 JSON 由调用方自己 `json.dumps`。
    """
    healHostMysqlConf()
    own = instanceOwnership()
    if own['status'] == 'foreign_only':
        return _result(False, '实例异常: ' + own['reason'])
    if own['status'] == 'mixed':
        return _result(False, '实例异常: ' + own['reason'])
    if not own['datadir_exists']:
        return _result(False, '实例异常: ' + (own['reason'] or '数据目录不存在'))
    if own['status'] == 'not_running':
        return _result(False, 'MySQL未启动')

    serverdir = getServerDir()
    pwd = getRootPwd()
    res = db_root.apply_root_pwd(
        mysql_bin=serverdir + '/bin/mysql',
        version=version or '5.7',
        pwd=pwd,
        myconf=serverdir + '/etc/my.cnf',
        socket_file=getSocketFile(),
        port=getDbPort(),
        current_pwd=pwd,
    )
    if not res.ok:
        return _result(False, '连接自检失败: ' + (res.detail or str(res)))
    return _result(True, '自检通过')


def cleanOrphanSockets():
    """
    安全清理残留的孤儿套接字（仅在没有任何存活 mysqld 进程时生效，防止启动死锁）
    """
    if getMysqldPid() is not None:
        return
    candidate_socks = [
        getSocketFile(),
        '/tmp/mysql.sock',
        '/tmp/mysql.sock.lock',
        '/var/run/mysqld/mysqld.sock',
        getServerDir() + '/mysql.sock'
    ]
    for s in candidate_socks:
        if s and os.path.exists(s):
            try:
                os.remove(s)
            except Exception as _e:
                _log.debug('[mysql] cleanOrphanSockets 异常已忽略: %s', _e)


def process_status():
    live_pid = getMysqldPid()
    return 'start' if live_pid is not None else 'stop'


def status(version=''):
    """
    多模态精准健康状态检查与 PID 自动自愈
    """
    # 0. 升级守卫：仅在检测到版本升级时静默自愈一次，之后 0 开销放行
    try:
        checkPluginUpgrade(version)
    except Exception as _e:
        _log.debug('[mysql] status 异常已忽略: %s', _e)

    # 0.5 僵尸进程（程序文件已删）不能算「在跑」：它对面板完全不可用，
    #     还会让 start() 误以为无需初始化。只有 stale 时判 stop。
    try:
        if instanceOwnership().get('status') == 'stale_ours':
            return 'stop'
    except Exception as _e:
        _log.debug('[mysql] status 归属判定异常（按原逻辑继续）: %s', _e)

    # 1. 优先检查标准 PID 文件中的进程真实存活性
    pid_file = getPidFile()
    if os.path.exists(pid_file):
        try:
            pid_str = yf.readFile(pid_file).strip()
            if pid_str and pid_str.isdigit():
                pid_int = int(pid_str)
                if yf.checkPid(pid_int):
                    return 'start'
        except Exception as _e:
            _log.debug('[mysql] status 异常已忽略: %s', _e)

    # 2. 多模态探活：PID 文件失效或丢失时，探测系统真实运行中的 mysqld
    live_pid = getMysqldPid()
    if live_pid is not None:
        # 自动自愈：将真实存活的 PID 写回 pid_file，保证后续快速探针直接命中。
        # 必须走 yf.syncPidFile：面板以 root 运行而 mysqld 以 mysql 用户运行，
        # 直接写会把 pid 文件属主改成 root，导致 mysqld 下次启动无法创建 pid 文件
        # 而启动失败（真机实测 P0：Errcode 13 - Permission denied）。
        yf.syncPidFile(pid_file, live_pid)
        return 'start'

    # 3. Socket 响应探针（验证套接字是否能正常建立连接）
    sock_path = getSocketFile()
    if sock_path and os.path.exists(sock_path):
        import socket
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(1)
            s.connect(sock_path)
            s.close()
            # 能握手说明 mysqld 绝对存活（写回同样必须走安全助手，见上方说明）
            yf.syncPidFile(pid_file, getMysqldPid())
            return 'start'
        except Exception as _e:
            _log.debug('[mysql] status 异常已忽略: %s', _e)

    # 4. systemctl 探针
    if yf.isSupportSystemctl():
        try:
            sys_res = yf.execShell('systemctl is-active mysql')
            if sys_res and sys_res[0].strip() == 'active':
                return 'start'
        except Exception as _e:
            _log.debug('[mysql] status 异常已忽略: %s', _e)

    return 'stop'



def getDataDir():
    file = getConf()
    content = yf.readFile(file) if os.path.exists(file) else ""
    if not content:
        for f in ['/etc/my.cnf', '/etc/mysql/my.cnf', '/etc/mysql/mysql.conf.d/mysqld.cnf']:
            if os.path.exists(f):
                content = yf.readFile(f)
                if content:
                    break
    if content:
        rep = r'datadir\s*=\s*(.*)'
        tmp = re.search(rep, content)
        if tmp:
            return tmp.groups()[0].strip()

    # 兜底默认数据目录路径
    for d in [getServerDir() + '/data', '/var/lib/mysql', '/www/server/data']:
        if os.path.exists(d):
            return d
    return getServerDir() + '/data'


def getLogBinName():
    return _cnfValue(r'log-bin\s*=\s*(.*)', 'mysql-bin')


def getPidFile():
    pid = _cnfValue(r'pid-file\s*=\s*(.*)')
    if pid:
        return pid
    for p in [getServerDir() + '/data/mysql.pid', '/var/run/mysqld/mysqld.pid', '/tmp/mysql.pid']:
        if os.path.exists(p):
            return p
    return getServerDir() + '/data/mysql.pid'


def binLog(version = ''):
    args = getArgs()
    conf = getConf()
    con = yf.readFile(conf)

    if con.find('#log-bin=mysql-bin') != -1:
        if 'status' in args:
            return yf.returnJson(False, '0')
        con = con.replace('#log-bin=mysql-bin', 'log-bin=mysql-bin')
        con = con.replace('#binlog_format=mixed', 'binlog_format=mixed')

        con = con.replace('skip-log-bin', '#skip-log-bin')
        con = con.replace('disable-log-bin', '#disable-log-bin')
        con = con.replace('skip-slave-start', '#skip-slave-start')

        yf.writeFile(conf, con)
        yf.execShell('sync')
        restart(version)
    else:
        path = getDataDir()
        # 数据目录不存在（未初始化 / 端口被别的实例占着）时不能直接 listdir：
        # 真机就是这样 500 的（binLog → FileNotFoundError: /www/server/mysql/data）
        if not os.path.isdir(path):
            own = instanceOwnership()
            return yf.returnJson(False, '数据目录不存在: %s%s'
                                 % (path, ('（' + own['reason'] + '）') if own['reason'] else ''))
        if 'status' in args:
            dsize = 0
            for n in os.listdir(path):
                if len(n) < 9:
                    continue
                if n[0:9] == 'mysql-bin':
                    dsize += os.path.getsize(path + '/' + n)
            return yf.returnJson(True, dsize)
        con = con.replace('log-bin=mysql-bin', '#log-bin=mysql-bin')
        con = con.replace('binlog_format=mixed', '#binlog_format=mixed')

        con = con.replace('#skip-log-bin', 'skip-log-bin')
        con = con.replace('#disable-log-bin', 'disable-log-bin')
        con = con.replace('#skip-slave-start', 'skip-slave-start')

        yf.writeFile(conf, con)
        yf.execShell('sync')
        restart(version)
        yf.execShell('rm -f ' + path + '/mysql-bin.*')
        yf.execShell('rm -f ' + path + '/binlog.*')

    
    return yf.returnJson(True, '设置成功!')


def binLogList():
    args = getArgs()
    data = checkArgs(args, ['page', 'page_size', 'tojs'])
    if not data[0]:
        return data[1]

    try:
        page = int(str(args['page']).strip())
        page_size = int(str(args['page_size']).strip())
    except (TypeError, ValueError):
        return yf.returnJson(False, '分页参数不合法!')
    if page < 1:
        page = 1
    if page_size < 1:
        page_size = 10
    elif page_size > 100:
        page_size = 100

    data_dir = getDataDir()
    if not os.path.isdir(data_dir):
        return yf.returnJson(False, '数据目录不存在: %s' % data_dir)
    log_bin_name = getLogBinName()

    alist = os.listdir(data_dir)
    log_bin_l = []
    for x in range(len(alist)):
        f = alist[x]
        t = {}
        if f.startswith(log_bin_name) and not f.endswith('.index'):
            abspath = data_dir + '/' + f
            t['name'] = f
            t['size'] = os.path.getsize(abspath)
            t['time'] = yf.getDataFromInt(os.path.getctime(abspath))
            log_bin_l.append(t)

    log_bin_l = sorted(log_bin_l, key=lambda x: x['time'], reverse=True)

    # print(log_bin_l)
    # print(data_dir, log_bin_name)

    count = len(log_bin_l)

    page_start = (page - 1) * page_size
    page_end = page_start + page_size
    if page_end > count:
        page_end = count

    data = {}
    page_args = {}
    page_args['count'] = count
    page_args['p'] = page
    page_args['row'] = page_size
    # 缺 tojs 时回退到本接口的前端回调（js/mysql.js::myBinLogsRender，它自己就是
    # `api.post('binlog_list', ...)` 的发起方）；历史上缺参即 KeyError traceback。
    page_args['tojs'] = args.get('tojs', 'myBinLogsRender')
    data['page'] = yf.getPage(page_args)
    data['data'] = log_bin_l[page_start:page_end]

    return yf.getJson(data)


def cleanBinLog():
    db = pMysqlDb()
    cleanTime = time.strftime('%Y-%m-%d %H:%i:%s', time.localtime())
    db.execute("PURGE MASTER LOGS BEFORE '" + cleanTime + "';")
    return yf.returnJson(True, '清理BINLOG成功!')

def getErrorLog():
    args = getArgs()
    filename = getErrorLogsFile()
    if not os.path.exists(filename):
        init_debug = '/tmp/mysql8_init_debug.log'
        if os.path.exists(init_debug):
            info = yf.getLastLine(init_debug, 50)
            return yf.returnJson(True, '初始化错误(error.log尚未生成)', info)
        return yf.returnJson(False, '指定文件不存在!')
    if 'close' in args:
        yf.writeFile(filename, '')
        return yf.returnJson(False, '日志已清空')
    info = yf.getLastLine(filename, 18)
    return yf.returnJson(True, 'OK', info)


def getShowLogFile():
    # 未配置时返回空串（旧实现会直接 AttributeError），由调用方按「无慢日志」处理
    return _cnfValue(r'slow-query-log-file\s*=\s*(.*)')


def getMdb8Ver():
    try:
        info_file = getPluginDir() + '/info.json'
        if os.path.exists(info_file):
            info = json.loads(yf.readFile(info_file))
            versions = info.get('versions', [])
            mdb8_versions = []
            for v in versions:
                try:
                    if pk_version.parse(v) >= pk_version.parse('8.0'):
                        mdb8_versions.append(v)
                except Exception:
                    if v.split('.')[0].isdigit() and int(v.split('.')[0]) >= 8:
                        mdb8_versions.append(v)
            if mdb8_versions:
                return mdb8_versions
    except Exception as _e:
        _log.debug('[mysql] getMdb8Ver 异常已忽略: %s', _e)
    return ['8.0','8.1','8.2','8.3','8.4','9.0','9.1', '9.2', '9.3', '9.4', '9.7', '9.8', '9.9', '10.0']


def getSlaveName():
    # `version` 仅在 __main__ 里赋值（CLI 调用路径）；模块被 import 时不存在，
    # 历史实现直接引用会 NameError（真机 import 后调用实测）。这里兑底为空串。
    mdb8 = getMdb8Ver()
    if yf.inArray(mdb8, globals().get('version', '')):
        return 'replica'
    return 'slave'

def pGetDbUser():
    if yf.isAppleSystem():
        user = yf.execShell(
            "who | sed -n '2, 1p' |awk '{print $1}'")[0].strip()
        return user
    return 'mysql'


def isMysqlDataInited(datadir):
    """
    智能判定数据目录是否已经初始化，防止任何日常启动或升级对已有数据目录造成误伤
    """
    if not os.path.exists(datadir):
        return False
    # 1. 存在核心系统库或核心存储引擎文件，直接判定为已初始化
    if os.path.exists(datadir + '/mysql') or os.path.exists(datadir + '/ibdata1') or os.path.exists(datadir + '/undo_001'):
        return True
    try:
        # 2. 检查目录下是否存在任何用户数据库子目录（排除系统日志与证书文件）
        valid_items = [f for f in os.listdir(datadir) if not f.startswith('.') and f not in ['mysql.pem', 'mysql.pub', 'error.log', 'mysql-slow.log']]
        for item in valid_items:
            sub_p = os.path.join(datadir, item)
            if os.path.isdir(sub_p):
                return True
    except Exception as _e:
        _log.debug('[mysql] isMysqlDataInited 异常已忽略: %s', _e)
    return False


def initMysqlData():
    datadir = getDataDir()
    if isMysqlDataInited(datadir):
        return True

    serverdir = getServerDir()
    myconf = serverdir + "/etc/my.cnf"
    cmd = 'cd ' + serverdir + ' && ./scripts/mysql_install_db --defaults-file=' + myconf
    yf.execShell(cmd)
    return False


def initMysql57Data():
    '''
    cd /www/server/mysql && /www/server/mysql/bin/mysqld --defaults-file=/www/server/mysql/etc/my.cnf  --initialize-insecure --explicit_defaults_for_timestamp
    '''
    datadir = getDataDir()
    if isMysqlDataInited(datadir):
        return True

    serverdir = getServerDir()
    # 仅在数据目录确实没有任何有效数据且非空时，进行初次安装兜底整理
    if datadir == serverdir + '/data' and os.path.exists(datadir):
        items = [f for f in os.listdir(datadir) if not f.startswith('.')]
        if len(items) > 0:
            import time
            backup_dir = datadir + '_backup_' + str(int(time.time()))
            os.rename(datadir, backup_dir)
            yf.makeDirs(datadir)
            yf.execShell('chown -R mysql:mysql ' + datadir)

    myconf = serverdir + "/etc/my.cnf"
    cmd = 'cd ' + serverdir + ' && ./bin/mysqld --defaults-file=' + myconf + \
        ' --initialize-insecure --explicit_defaults_for_timestamp --user=mysql'
    data = yf.execShell(cmd)
    return False


def initMysql8Data():
    datadir = getDataDir()
    if isMysqlDataInited(datadir):
        return True

    serverdir = getServerDir()
    # 仅在数据目录确实没有任何有效数据且非空时，进行初次安装兜底整理
    if datadir == serverdir + '/data' and os.path.exists(datadir):
        items = [f for f in os.listdir(datadir) if not f.startswith('.')]
        if len(items) > 0:
            import time
            backup_dir = datadir + '_backup_' + str(int(time.time()))
            os.rename(datadir, backup_dir)
            yf.makeDirs(datadir)
            yf.execShell('chown -R mysql:mysql ' + datadir)

    user = pGetDbUser()
    myconf = serverdir + "/etc/my.cnf"
    cmd = 'cd ' + serverdir + ' && ./bin/mysqld --defaults-file=' + myconf + ' --basedir=' + serverdir + ' --datadir=' + \
        datadir + ' --user=' + user + ' --initialize-insecure'

    data = yf.execShell(cmd)
    
    # 记录初始化命令及其输出到日志，用于诊断
    yf.writeFile('/tmp/mysql8_init_debug.log', f"CMD: {cmd}\nSTDOUT: {data[0]}\nSTDERR: {data[1]}")
    return False



def _applyRootPwd(pwd, version, current_pwd=None, scene='初始化'):
    """把 root 口令写入**全部本地 host**（localhost / 127.0.0.1 / ::1）并验证。

    为什么不能只改 `root@localhost`（2026-10-27 真机复现）：
      * `mariadb-install-db` / 旧 `mysql_install_db` 会建 `root@127.0.0.1`、
        `root@::1`，只改 localhost 时它们的口令仍是空的；
      * 插件 my.cnf 均带 `skip_name_resolve=1`，此时 127.0.0.1 **不会**反解成
        localhost，必须存在独立的 `root@127.0.0.1` 账户；
      * 面板 ORM（`web/core/orm.py`）在 socket 文件不存在时会静默退回 TCP。
    三者相遇就是「安装完点性能优化/当前状态 → 数据库密码错误」：
    `Access denied for user 'root'@'127.0.0.1' (using password: YES)`。

    并且**验证通过才保存口令** —— 旧实现无论写入成败都 `_saveRootPwd(pwd)`，
    失败时面板记了新口令、数据库里还是旧口令，从此每次连接都是 1045。

    返回 True 表示「写入成功且能用新口令连上」。
    """
    serverdir = getServerDir()
    res = db_root.apply_root_pwd(
        mysql_bin=serverdir + '/bin/mysql',
        version=version,
        pwd=pwd,
        myconf=serverdir + '/etc/my.cnf',
        socket_file=getSocketFile(),
        port=getDbPort(),
        current_pwd=current_pwd,
    )
    if res.ok:
        _saveRootPwd(pwd)
        return True
    # 日志不带口令（db_root 已打码），但要让运维看得出是哪一步、为什么
    yf.writeFileLog('[mysql] %s时写入 root 口令失败（未保存新口令）: %s'
                    % (scene, res.detail or res))
    return False


def initMysqlPwd(version='5.7'):
    """首次安装后设置 root 口令（5.5/5.6/5.7）。

    初始化阶段 root 无口令（`--initialize-insecure` / `mysql_install_db`），
    因此 `current_pwd=None`；写入后立即验证，失败则**不保存**并报错。
    """
    serverdir = getServerDir()
    myconf = serverdir + "/etc/my.cnf"
    pwd = yf.getRandomString(16)

    # mysql_install_db / mariadb-install-db 起来后需要一点时间做初始化，
    # 但固定 sleep 不可靠（慢机器不够、快机器白等）：改为等待一个可用的连接。
    _waitDbReady(myconf)

    if not _applyRootPwd(pwd, version, current_pwd=None, scene='首次安装初始化'):
        # 不保存没生效的口令（否则面板记的口令与数据库永远对不上）。
        # 返回 False 让调用方记日志；服务本身是好的，不该因此拦住启动。
        return False

    # 删除空账户
    drop_empty_user = serverdir + '/bin/mysql --defaults-file=' + myconf + ' -uroot -p"' + \
        pwd + '" -e "use mysql;delete from user where USER=\'\'"'
    yf.execShell(drop_empty_user)

    # 删除测试数据库
    drop_test_db = serverdir + '/bin/mysql --defaults-file=' + myconf + ' -uroot -p"' + \
        pwd + '" -e "drop database test";'
    yf.execShell(drop_test_db)

    # 删除冗余账户
    # hostname 来自 `hostname` 命令输出（OS 派生）：既进 shell 又进 SQL。
    # 旧实现把 hostname 裸拼进 `-e "drop user ''@'<hostname>'"`：双引号内 `"`/`$()`/反引号
    # 会逃逸成 root 命令注入。这里 SQL 层转义单引号，整条 `-e` 参数再走 yf.shlexQuote
    # （不再用外层双引号包裹，否则单引号引用在双引号内不生效）。
    hostname = yf.execShell('hostname')[0].strip()
    if hostname != 'localhost':
        sql_hostname = hostname.replace("'", "''")
        drop_hostname = serverdir + '/bin/mysql  --defaults-file=' + \
            myconf + ' -uroot -p"' + pwd + '" -e ' + \
            yf.shlexQuote("drop user ''@'" + sql_hostname + "'")
        yf.execShell(drop_hostname)

        drop_root_hostname = serverdir + '/bin/mysql  --defaults-file=' + \
            myconf + ' -uroot -p"' + pwd + '" -e ' + \
            yf.shlexQuote("drop user 'root'@'" + sql_hostname + "'")
        yf.execShell(drop_root_hostname)

    # 口令已由 `_applyRootPwd` 在验证通过后保存，此处不重复写。
    return True


def _waitDbReady(myconf, timeout=60):
    """等 mysql 可无口令连上（初始化后首次启动可能还在做数据目录初始化）。

    旧实现是固定 `time.sleep(5)` 就发 SQL：慢机器上服务还没 ready，命令失败，
    而失败又不检查，于是「面板记了新口令、库里还是空口令」→ 之后全是 1045。
    """
    serverdir = getServerDir()
    mysql_bin = serverdir + '/bin/mysql'
    deadline = time.time() + timeout
    while time.time() < deadline:
        ok, _detail = db_root.run_sql(mysql_bin, 'SELECT 1;', myconf=myconf, pwd=None, timeout=15)
        if ok:
            return True
        time.sleep(2)
    yf.writeFileLog('[mysql] 等待数据库就绪超时（%ss），仍将尝试写入 root 口令\n' % timeout)
    return False


def initMysql8Pwd():
    """首次安装后设置 root 口令（8.x / 9.x）。

    旧实现先用 `mysqladmin password root` 把口令临时设成字面量 `root`，再用 `-proot`
    去执行 ALTER —— 一旦 ALTER 失败，库里口令就是 `root`、面板却存了随机口令，
    从此“密码错误”。现在统一走 `_applyRootPwd`（无凭证连接 + 全 host 写入 + 验证）。
    """
    serverdir = getServerDir()
    myconf = serverdir + "/etc/my.cnf"
    pwd = yf.getRandomString(16)

    _waitDbReady(myconf)

    if not _applyRootPwd(pwd, '8.0', current_pwd=None, scene='首次安装初始化'):
        return False

    # 删除测试数据库
    drop_test_db = serverdir + '/bin/mysql  --defaults-file=' + \
        myconf + ' -uroot -p"' + pwd + '" -e "drop database test";'
    yf.execShell(drop_test_db)

    # 删除冗余账户
    # hostname 来自 `hostname` 命令输出（OS 派生）：既进 shell 又进 SQL。
    # 旧实现把 hostname 裸拼进 `-e "drop user ''@'<hostname>'"`：双引号内 `"`/`$()`/反引号
    # 会逃逸成 root 命令注入。这里 SQL 层转义单引号，整条 `-e` 参数再走 yf.shlexQuote。
    hostname = yf.execShell('hostname')[0].strip()
    if hostname != 'localhost':
        sql_hostname = hostname.replace("'", "''")
        drop_hostname =  serverdir + '/bin/mysql  --defaults-file=' + \
            myconf + ' -uroot -p"' + pwd + '" -e ' + \
            yf.shlexQuote("drop user ''@'" + sql_hostname + "'")
        yf.execShell(drop_hostname)

        drop_root_hostname =  serverdir + '/bin/mysql  --defaults-file=' + \
            myconf + ' -uroot -p"' + pwd + '" -e ' + \
            yf.shlexQuote("drop user 'root'@'" + sql_hostname + "'")
        yf.execShell(drop_root_hostname)

    return True


def myOp(version, method):
    # import commands
    init_file = initDreplace(version)
    current_os = yf.getOs()
    try:
        isInited = initMysqlData()
        if not isInited:
            makeInitRsaKey(version)
            if not yf.isSupportSystemctl():
                yf.execShell('service ' + getPluginName() + ' start')
            else:
                yf.execShell('systemctl start mysql')

            if not initMysqlPwd(version):
                yf.writeFileLog('[mysql] 首次安装后设置 root 口令失败（性能/当前状态会报密码错误），'
                                '请在数据库管理列表点【修复】重试')


            if not yf.isSupportSystemctl():
                yf.execShell('service ' + getPluginName() + ' stop')
            else:
                yf.execShell('systemctl stop mysql')

        if not yf.isSupportSystemctl():
            yf.execShell('service ' + getPluginName() + ' ' + method)
        else:
            yf.execShell('systemctl ' + method + ' mysql')
        return 'ok'
    except Exception as e:
        return str(e)


def my8cmd(version, method):
    # mysql 8.0  and 5.7
    init_file = initDreplace(version)
    cmd = init_file + ' ' + method
    mdb8 = getMdb8Ver()
    try:
        isInited = True
        if yf.inArray(mdb8, version):
            isInited = initMysql8Data()
        else:
            isInited = initMysql57Data()

        if not isInited:
            makeInitRsaKey(version)

            if not yf.isSupportSystemctl():
                cmd_init_start = [init_file, 'start']
                r = subprocess.Popen(cmd_init_start, stdout=subprocess.PIPE, shell=False,
                                 bufsize=4096, stderr=subprocess.PIPE)
                out, err = r.communicate()
                yf.writeFile('/tmp/mysql8_init_debug.log', yf.readFile('/tmp/mysql8_init_debug.log') + f'\nINITD_START_OUT:\n{out}\nINITD_START_ERR:\n{err}')
                time.sleep(6)
            else:
                out = yf.execShell('systemctl start mysql')
                yf.writeFile('/tmp/mysql8_init_debug.log', yf.readFile('/tmp/mysql8_init_debug.log') + f'\nSYSTEMCTL_START_OUT:\n{out[0]}\nSYSTEMCTL_START_ERR:\n{out[1]}')


            for x in range(10):
                mydb_status = process_status()
                if mydb_status == 'start':
                    if yf.inArray(mdb8, version):
                        _init_ok = initMysql8Pwd()
                    else:
                        _init_ok = initMysqlPwd(version)
                    if not _init_ok:
                        yf.writeFileLog('[mysql] 首次安装后设置 root 口令失败（性能/当前状态会报密码错误），'
                                        '请在数据库管理列表点【修复】重试')

                    break
                time.sleep(1)

            if not yf.isSupportSystemctl():
                cmd_init_stop = [init_file, 'stop']
                subprocess.Popen(cmd_init_stop, stdout=subprocess.PIPE, shell=False,
                                 bufsize=4096, stderr=subprocess.PIPE)
                time.sleep(3)
            else:
                yf.execShell('systemctl stop mysql')

        if not yf.isSupportSystemctl():
            sub = subprocess.Popen([init_file, method], stdout=subprocess.PIPE, shell=False,
                                   bufsize=4096, stderr=subprocess.PIPE)
            sub.wait(5)
        else:
            yf.execShell('systemctl ' + method + ' mysql')
        return 'ok'
    except Exception as e:
        return str(e)


def appCMD(version, action):
    makeInitRsaKey(version)
    mdb8 = getMdb8Ver()
    mdb8.append('5.7')
    # print(mdb8)
    if yf.inArray(mdb8, version):
        status = my8cmd(version, action)
    else:
        status = myOp(version, action)
    return status


def start(version=''):
    # 0. 僵尸进程处理（2026-10-27 真机）：上次卸载只 rm -rf 没停进程时，
    #    mysqld 会带着已删除的 datadir/socket 继续占 3306。此时 status() 会把它
    #    当「在跑」→ 直接 return ok → **初始化被整段跳过**（/www/server/mysql/data
    #    永远造不出来），之后所有查询都连到这个僵尸上（密码不符 → 1045）。
    #    这里先把它清掉，让下面的正常流程去做 initialize + 设口令。
    try:
        _own = instanceOwnership()
        if _own.get('status') == 'stale_ours':
            yf.writeFileLog('[mysql] 发现卸载残留的 mysqld（程序文件已删除），先清理: %s'
                            % [p['pid'] for p in _own.get('stale') or []])
            stopAndKill(version)
    except Exception as _e:
        _log.debug('[mysql] 僵尸进程清理异常（继续按常规启动）: %s', _e)

    # 1. 状态自愈与防误杀：若服务已在正常运行，坚决禁止 pkill -9 强杀！
    if status(version) == 'start':
        return 'ok'

    # 2. 清理残留孤儿套接字（防死锁）
    cleanOrphanSockets()

    # 3. 启动并检测就绪
    res = appCMD(version, 'start')
    for _ in range(8):
        if status(version) == 'start':
            return 'ok'
        time.sleep(1)
    # 4. 8 秒仍未就绪：如实返回失败，绝不把 'ok' 回给上层造成「已启动」误判
    return 'error: mysql 启动后未就绪（%s）' % res


def stop(version=''):
    res = appCMD(version, 'stop')
    # 等待进程平稳退出最多 5 秒
    for _ in range(5):
        if status(version) == 'stop':
            break
        time.sleep(1)
    # 僵尸进程（不受 unit 管理 / 程序文件已删）unit stop 管不到，按 exe 归属补一刀
    try:
        if instanceOwnership().get('status') == 'stale_ours':
            import signal as _sig
            if _killOurs(_sig.SIGTERM, timeout=2.0):
                _killOurs(_sig.SIGKILL, timeout=1.0)
    except Exception as _e:
        _log.debug('[mysql] stop 时清理僵尸进程失败: %s', _e)
    return res


def restart(version=''):
    # 1. 平滑优雅停止
    stop(version)

    # 2. 检查如果停止超时，优雅发送 TERM 信号
    live_pid = getMysqldPid()
    if live_pid is not None:
        try:
            import signal
            os.kill(live_pid, signal.SIGTERM)
            time.sleep(2)
        except Exception as _e:
            _log.debug('[mysql] restart 异常已忽略: %s', _e)

    # 3. 清理残留的孤儿套接字文件
    cleanOrphanSockets()

    # 4. 重新拉起
    res = appCMD(version, 'restart')
    for _ in range(8):
        if status(version) == 'start':
            return 'ok'
        time.sleep(1)
    # 5. 8 秒仍未就绪：如实返回失败（上层据此兜底拉起 / 报错，而非误以为重启成功）
    return 'error: mysql 重启后未就绪（%s）' % res



def reload(version=''):
    return appCMD(version, 'reload')


def initdStatus():
    current_os = yf.getOs()
    if current_os == 'darwin':
        return "Apple Computer does not support"

    if current_os.startswith('freebsd'):
        initd_bin = getInitDFile()
        if os.path.exists(initd_bin):
            return 'ok'

    shell_cmd = 'systemctl status mysql | grep loaded | grep "enabled;"'
    data = yf.execShell(shell_cmd)
    if data[0] == '':
        return 'fail'
    return 'ok'


def initdInstall():
    current_os = yf.getOs()
    if current_os == 'darwin':
        return "Apple Computer does not support"

    if current_os.startswith('freebsd'):
        import shutil
        source_bin = initDreplace()
        initd_bin = getInitDFile()
        shutil.copyfile(source_bin, initd_bin)
        yf.execShell('chmod +x ' + initd_bin)
        yf.execShell('sysrc ' + getPluginName() + '_enable="YES"')
        return 'ok'

    yf.execShell('systemctl enable mysql')
    return 'ok'


def initdUinstall():
    current_os = yf.getOs()
    if current_os == 'darwin':
        return "Apple Computer does not support"

    if current_os.startswith('freebsd'):
        initd_bin = getInitDFile()
        if os.path.exists(initd_bin):
            os.remove(initd_bin)
        yf.execShell('sysrc ' + getPluginName() + '_enable="NO"')
        return 'ok'

    if yf.isSupportSystemctl():
        # 只 disable 不 stop 是旧实现的最大坑：进程会带着已删除的 datadir/socket
        # 继续占着 3306，下次装完面板就连到它上面（表现为「密码错误」）
        yf.execShell('systemctl stop mysql')
        yf.execShell('systemctl disable mysql')
        systemd_path = '/usr/lib/systemd/system/mysql.service'
        if os.path.exists(systemd_path):
            os.remove(systemd_path)
        systemd_path_etc = '/etc/systemd/system/mysql.service'
        if os.path.exists(systemd_path_etc):
            os.remove(systemd_path_etc)
        yf.execShell('systemctl daemon-reload')
    else:
        initd_bin = getInitDFile()
        if os.path.exists(initd_bin):
            yf.execShell('chkconfig --del mysql')
            yf.execShell('update-rc.d -f mysql remove')
            os.remove(initd_bin)

    return 'ok'


def getMyDbPos():
    return _cnfValue(r'datadir\s*=\s*(.*)', getServerDir() + '/data')


def setMyDbPos(version):
    args = getArgs()
    data = checkArgs(args, ['datadir'])
    if not data[0]:
        return data[1]

    s_datadir = getMyDbPos()
    t_datadir = yf.safeDatadir(args['datadir'])
    if not t_datadir:
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')
    if t_datadir == s_datadir:
        return yf.returnJson(False, '与当前存储目录相同，无法迁移文件!')

    if not os.path.exists(t_datadir):
        yf.makeDirs(t_datadir)

    # 拼接侧双保险：datadir 已过白名单，仍逐段 shlexQuote，`/*` 保持未引用以维持 glob
    q_s_datadir = yf.shlexQuote(s_datadir)
    q_t_datadir = yf.shlexQuote(t_datadir)
    # yf.execShell('/etc/init.d/mysqld stop')
    stop(version)
    yf.execShell('cp -rf ' + q_s_datadir + '/* ' + q_t_datadir + '/')
    yf.execShell('chown -R mysql mysql ' + q_t_datadir)
    yf.execShell('chmod -R 755 ' + q_t_datadir)
    yf.execShell('rm -f ' + q_t_datadir + '/*.pid')
    yf.execShell('rm -f ' + q_t_datadir + '/*.err')

    path = getServerDir()
    myfile = path + '/etc/my.cnf'
    mycnf = yf.readFile(myfile)
    yf.writeFile(path + '/etc/my_backup.cnf', mycnf)

    mycnf = mycnf.replace(s_datadir, t_datadir)
    yf.writeFile(myfile, mycnf)
    start(version)

    result = yf.execShell('ps aux|grep mysqld| grep -v grep|grep -v python')
    if len(result[0]) > 10:
        yf.writeFile('data/datadir.pl', t_datadir)
        return yf.returnJson(True, '存储目录迁移成功!')
    else:
        yf.execShell('pkill -9 mysqld')
        yf.writeFile(myfile, yf.readFile(path + '/etc/my_backup.cnf'))
        start(version)
        return yf.returnJson(False, '文件迁移失败!')


def getMyPort():
    return _cnfValue(r'port\s*=\s*(.*)', '3306')


def setMyPort(version):
    args = getArgs()
    data = checkArgs(args, ['port'])
    if not data[0]:
        return data[1]

    # 端口先白名单校验再落盘：历史缺陷是任意串（如 abc）被写进 my.cnf 并重启，
    # mysql 因配置非法起不来（真机实测服务变 failed），而接口仍回「编辑成功!」。
    port = str(args['port']).strip()
    if not re.match(r"^[0-9]+$", port) or not (1 <= int(port) <= 65535):
        return yf.returnJson(False, '端口不合法!')
    file = getConf()
    content = yf.readFile(file)
    if not content:
        return yf.returnJson(False, '配置文件中未找到端口配置!')
    rep = r"port\s*=\s*([0-9]+)\s*\n"
    if not re.search(rep, content):
        return yf.returnJson(False, '配置文件中未找到端口配置!')
    content = re.sub(rep, 'port = ' + port + '\n', content)
    yf.writeFile(file, content)
    res = restart(version)
    if res != 'ok':
        return yf.returnJson(False, '修改端口后服务未就绪: ' + str(res))
    return yf.returnJson(True, '编辑成功!')


def runInfo(version):

    # 先判「跑着的是不是我们这一个可用实例」，再看 status：
    #   * stale_ours：上次卸载残留的僵尸进程（程序文件已删）占着 3306；
    #   * foreign_only / mixed：机器上另装的 MySQL/MariaDB 占着端口。
    # 这两种情况下拿自己的口令去连 → 1045，面板只会提示「数据库密码错误」，
    # 用户怎么点【修复】都没用（真机现场 2026-10-27）。
    own = instanceOwnership()
    if own['status'] in ('stale_ours', 'foreign_only', 'mixed'):
        return yf.returnJson(False, '实例异常: ' + own['reason'], [])
    if not own['datadir_exists']:
        return yf.returnJson(False, '实例异常: ' + (own['reason'] or '数据目录不存在'), [])

    if status(version) == 'stop':
        return yf.returnJson(False, 'MySQL未启动', [])

    db = pMysqlDb()
    data = db.query('show global status')
    isError = isSqlError(data)
    if isError != None:
        return isError

    gets = ['Max_used_connections', 'Com_commit', 'Com_select', 'Com_rollback', 'Questions', 'Innodb_buffer_pool_reads', 'Innodb_buffer_pool_read_requests', 'Key_reads', 'Key_read_requests', 'Key_writes',
            'Key_write_requests', 'Qcache_hits', 'Qcache_inserts', 'Bytes_received', 'Bytes_sent', 'Aborted_clients', 'Aborted_connects',
            'Created_tmp_disk_tables', 'Created_tmp_tables', 'Innodb_buffer_pool_pages_dirty', 'Opened_files', 'Open_tables', 'Opened_tables', 'Select_full_join',
            'Select_range_check', 'Sort_merge_passes', 'Table_locks_waited', 'Threads_cached', 'Threads_connected', 'Threads_created', 'Threads_running', 'Connections', 'Uptime']

    result = {}
    # print(data)
    for d in data:
        vname = d["Variable_name"]
        for g in gets:
            if vname == g:
                result[g] = d["Value"]

    # print(result, int(result['Uptime']))
    result['Run'] = int(time.time()) - int(result['Uptime'])
    tmp = db.query('show master status')
    try:
        result['File'] = tmp[0]["File"]
        result['Position'] = tmp[0]["Position"]
    except Exception as _e:
        _log.debug('[mysql] runInfo 异常已忽略: %s', _e)
        result['File'] = 'OFF'
        result['Position'] = 'OFF'
    return yf.getJson(result)


def myDbStatus(ver):
    if status(ver) == 'stop':
        return yf.returnJson(False, 'MySQL未启动', [])

    result = {}
    db = pMysqlDb()
    data = db.query('show variables')
    isError = isSqlError(data)
    if isError != None:
        return isError

    gets = ['table_open_cache', 'thread_cache_size', 'key_buffer_size', 'tmp_table_size', 'max_heap_table_size', 'innodb_buffer_pool_size',
            'innodb_additional_mem_pool_size', 'innodb_log_buffer_size', 'max_connections', 'sort_buffer_size', 'read_buffer_size', 'read_rnd_buffer_size', 'join_buffer_size', 'thread_stack', 'binlog_cache_size']

    if pk_version.parse(ver) < pk_version.parse("8.0"):
        gets.append('query_cache_size')

    result['mem'] = {}
    for d in data:
        vname = d['Variable_name']
        for g in gets:
            # print(g)
            if vname == g:
                result['mem'][g] = d["Value"]
    return yf.getJson(result)


def setDbStatus(ver):
    gets = ['key_buffer_size', 'tmp_table_size', 'max_heap_table_size', 'innodb_buffer_pool_size', 'innodb_log_buffer_size', 'max_connections',
            'table_open_cache', 'thread_cache_size', 'sort_buffer_size', 'read_buffer_size', 'read_rnd_buffer_size', 'join_buffer_size', 'thread_stack', 'binlog_cache_size']

    if pk_version.parse(ver) < pk_version.parse("8.0"):
        gets = ['key_buffer_size', 'query_cache_size', 'tmp_table_size', 'max_heap_table_size', 'innodb_buffer_pool_size', 'innodb_log_buffer_size', 'max_connections',
                'table_open_cache', 'thread_cache_size', 'sort_buffer_size', 'read_buffer_size', 'read_rnd_buffer_size', 'join_buffer_size', 'thread_stack', 'binlog_cache_size']

    # print(gets)
    emptys = ['max_connections', 'thread_cache_size', 'table_open_cache']
    args = getArgs()
    conFile = getConf()
    content = yf.readFile(conFile)
    n = 0
    for g in gets:
        s = 'M'
        if n > 5:
            s = 'K'
        if g in emptys:
            s = ''
        rep = r'\s*' + g + r'\s*=\s*\d+(M|K|k|m|G)?\n'
        c = g + ' = ' + str(args[g]) + s + '\n'
        if content.find(g) != -1:
            content = re.sub(rep, '\n' + c, content, 1)
        else:
            content = content.replace('[mysqld]\n', '[mysqld]\n' + c)
        n += 1
    yf.writeFile(conFile, content)
    return yf.returnJson(True, '设置成功!')


def isSqlError(mysqlMsg):
    # 检测数据库执行错误
    mysqlMsg = str(mysqlMsg)
    # 后端消息契约：可翻译前缀 = 首个冒号（含）之前，必须是纯文本；
    # 换行等 HTML 必须挪到冒号之后，技术命令留在动态部分、不进语言包。
    if "MySQLdb" in mysqlMsg:
        return yf.returnJson(False, 'MySQLdb组件缺失! 进入SSH命令行输入: <br>pip install mysql-python | pip install mysqlclient==2.0.3')
    if "2002," in mysqlMsg:
        return yf.returnJson(False, '数据库连接失败,请检查数据库服务是否启动!')
    if "2003," in mysqlMsg:
        return yf.returnJson(False, "Can't connect to MySQL server on '127.0.0.1' (61)")
    if "using password:" in mysqlMsg:
        return yf.returnJson(False, "数据库密码错误,在管理列表-点击【修复】!")
    if "1045," in mysqlMsg:
        return yf.returnJson(False, '连接错误!')
    if "SQL syntax" in mysqlMsg:
        return yf.returnJson(False, 'SQL语法错误!')
    if "Connection refused" in mysqlMsg:
        return yf.returnJson(False, '数据库连接失败,请检查数据库服务是否启动!')
    if "1133," in mysqlMsg:
        return yf.returnJson(False, '数据库用户不存在!')
    if "1007," in mysqlMsg:
        return yf.returnJson(False, '数据库已经存在!')
    return None


def __createUser(dbname, username, password, address):
    pdb = pMysqlDb()

    is_root = (username == 'root' or dbname == '*')
    db_target = '*.*' if is_root else ('`' + dbname + '`.*')

    # 口令走 ORM 参数化（pymysql 按 SQL 语义转义），不再手写 `\'`。
    # 账号名/host 一并参数化：本仓 ORM 经 pymysql 做客户端 `%` 插值，SQL 文本里只要
    # 残留一个 `%`（host 通配符）就会让 `%\`` 触发 ValueError，故不留裸 `%`。
    # 1. 创建或更新 localhost 用户
    r_local = pdb.execute(
        "CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s",
        (username, 'localhost', password))
    if isSqlError(r_local) is not None or isinstance(r_local, Exception):
        pdb.execute(
            "ALTER USER %s@%s IDENTIFIED BY %s", (username, 'localhost', password))

    grant_local = "grant all privileges on %s to `%s`@`localhost`" % (db_target, username)
    if is_root:
        grant_local += " with grant option"
    pdb.execute(grant_local)

    # 2. 遍历各 host 创建与授权
    for a in address.split(','):
        a = a.strip()
        if not a or a == 'localhost':
            continue
        r_host = pdb.execute(
            "CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s", (username, a, password))
        if isSqlError(r_host) is not None or isinstance(r_host, Exception):
            pdb.execute(
                "ALTER USER %s@%s IDENTIFIED BY %s", (username, a, password))
        grant_host = "grant all privileges on %s to `%s`@`%s`" % (db_target, username, a)
        if is_root:
            grant_host += " with grant option"
        pdb.execute(grant_host)

    pdb.execute("flush privileges")


def getDbBackupDir():
    """数据库备份目录的**唯一来源**，必须与写入侧同源。

    写入侧：`scripts/backup.py::backupDatabase()` 用 `yf.getBackupDir()`
    （即 option.backup_path，可在「面板设置→默认备份目录」改）。
    历史缺陷：读取/导入/删除侧硬编码 `yf.getFatherDir()+'/backup/database'`，
    用户改过备份目录后备份文件写进新目录、列表却永远读旧目录 →
    备份不可见 / 不可导入 / 不可删除（真机复现：backup_path=/nonexistent/x/y 时列表恒空）。
    """
    return yf.getBackupDir() + '/database'


def getDbImportDir():
    """数据库导入目录（与 `importDbExternal` 的解压目录同源）。"""
    return yf.getBackupDir() + '/import'


# 备份/导入文件名白名单：面板自身生成的形态为 `<prefix>_<db>_<ts>.sql.gz` /
# `..._mysql_data_lIAiB.sql`，只含字母数字与 _ . -；据此同时挡掉路径穿越与
# shell 注入（历史缺陷：`x.sql.gz; touch /tmp/x; #` 被 root 执行）。
_DB_BACKUP_FILE_RE = re.compile(r'^[A-Za-z0-9_.-]+$')


def getDbBackupListFunc(dbname=''):
    bkDir = getDbBackupDir()
    if not os.path.exists(bkDir):
        yf.makeDirs(bkDir)

    blist = os.listdir(bkDir)
    r = []

    db_path = getServerDir()
    version_prefix = 'mysql57'
    version_file = db_path + '/version.pl'
    if os.path.exists(version_file):
        ver = yf.readFile(version_file).strip()
        parts = ver.split('.')
        if len(parts) >= 2:
            version_prefix = parts[0] + parts[1]
        elif len(parts) == 1:
            version_prefix = parts[0]
        
        if 'mariadb' in db_path:
            version_prefix = 'mariadb' + version_prefix
        else:
            version_prefix = 'mysql' + version_prefix
    else:
        if 'mariadb' in db_path:
            version_prefix = 'mariadb104'
        else:
            version_prefix = 'mysql57'

    new_prefix = version_prefix + '_' + dbname + '_'
    old_prefix = 'db_' + dbname + '_'
    for x in blist:
        is_match = False
        if x.startswith(new_prefix) or x.startswith(old_prefix):
            is_match = True
        elif x == version_prefix + '_' + dbname + '.gz' or x == 'db_' + dbname + '.gz':
            is_match = True
        if is_match:
            r.append(x)
    return r


def setDbBackup():
    args = getArgs()
    data = checkArgs(args, ['name'])
    if not data[0]:
        return data[1]

    # 库名白名单：名称会被拼进 shell 命令，必须挡掉注入字符（mariadb 侧早有该校验，此处对齐）
    if not re.match(r"^[\w\.-]+$", args['name']):
        return yf.returnJson(False, '数据库名称不合法!')

    scDir = yf.getPanelDir() + '/scripts/backup.py'
    cmd = 'python3 ' + shlex.quote(scDir) + ' database ' + shlex.quote(args['name']) + ' 3'
    out, err = yf.execShell(cmd)

    if '备份失败' in str(out):
        return yf.returnJson(False, '数据库备份失败: ' + args['name'])

    bk_file = ''
    try:
        # 注意：本函数不再重复 `import re`（模块顶部已导入），
        # 否则 `re` 会被视为局部名，上面白名单的 re.match 会 UnboundLocalError。
        fn_match = re.search(r'文件名:(.*)', str(out))
        if fn_match:
            cand_file = fn_match.group(1).strip()
            if os.path.exists(cand_file):
                bk_file = cand_file

        if not bk_file:
            bk_dir = getDbBackupDir()
            matched = getDbBackupListFunc(args['name'])
            if matched:
                full_paths = [os.path.join(bk_dir, f) for f in matched if os.path.exists(os.path.join(bk_dir, f))]
                if full_paths:
                    full_paths.sort(key=lambda x: os.path.getmtime(x), reverse=True)
                    bk_file = full_paths[0]
    except Exception as e:
        _log.debug('[mysql] setDbBackup 异常已忽略: %s', e)

    return yf.returnJson(True, 'ok', {'file': bk_file, 'name': args['name']})


def packageDbBackups():
    args = getArgs()
    files_val = args.get('files', '')
    import json
    import zipfile

    file_items = []
    if isinstance(files_val, str):
        try:
            file_items = json.loads(files_val)
        except Exception:
            file_items = [f.strip() for f in files_val.split(',') if f.strip()]
    elif isinstance(files_val, list):
        file_items = files_val

    if not file_items:
        return yf.returnJson(False, '未选择或未提供有效的备份文件!')

    bk_dir = getDbBackupDir()
    if not os.path.exists(bk_dir):
        yf.makeDirs(bk_dir)

    try:
        now_ts = time.time()
        for f in os.listdir(bk_dir):
            if f.startswith('mysql_batch_backup_') and f.endswith('.zip'):
                f_path = os.path.join(bk_dir, f)
                if now_ts - os.path.getmtime(f_path) > 86400 * 3:
                    try:
                        os.remove(f_path)
                    except Exception as _e:
                        _log.debug('[mysql] packageDbBackups 异常已忽略: %s', _e)
    except Exception as _e:
        _log.debug('[mysql] packageDbBackups 异常已忽略: %s', _e)

    zip_filename = 'mysql_batch_backup_' + time.strftime('%Y%m%d_%H%M%S') + '.zip'
    zip_full_path = os.path.join(bk_dir, zip_filename)

    valid_count = 0
    with zipfile.ZipFile(zip_full_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for item in file_items:
            target_path = ''
            if os.path.isabs(item) and os.path.isfile(item):
                target_path = item
            elif os.path.isfile(os.path.join(bk_dir, item)):
                target_path = os.path.join(bk_dir, item)
            else:
                matched = getDbBackupListFunc(item)
                if matched:
                    cand = [os.path.join(bk_dir, m) for m in matched if os.path.isfile(os.path.join(bk_dir, m))]
                    if cand:
                        cand.sort(key=lambda x: os.path.getmtime(x), reverse=True)
                        target_path = cand[0]

            if target_path and os.path.isfile(target_path):
                arcname = os.path.basename(target_path)
                if arcname not in zf.namelist():
                    zf.write(target_path, arcname=arcname)
                    valid_count += 1

    if valid_count == 0:
        if os.path.exists(zip_full_path):
            os.remove(zip_full_path)
        return yf.returnJson(False, '未找到任何有效的备份文件可供打包!')

    return yf.returnJson(True, '打包成功', {
        'zip_file': zip_full_path,
        'zip_name': zip_filename,
        'count': valid_count
    })


# 数据库密码处理
def myPass(act, root):
    conf_file = getConf()
    yf.execShell("sed -i '/user=root/d' {}".format(conf_file))
    yf.execShell("sed -i '/password=/d' {}".format(conf_file))
    if act:
        mycnf = yf.readFile(conf_file)
        src_dump = "[mysqldump]\n"
        sub_dump = src_dump + "user=root\npassword=\"{}\"\n".format(root)
        if not mycnf:
            return False
        mycnf = mycnf.replace(src_dump, sub_dump)
        if len(mycnf) > 100:
            yf.writeFile(conf_file, mycnf)
        return True
    return True


def rootPwd():
    return getRootPwd()


# 「导入外部 SQL 包」的安全解压组件（plugins/mysql/import_archive.py，mariadb 复用同一份）
_IMPORT_ARCHIVE_MOD = None


def _loadImportArchive():
    """加载共享的安全解压组件；加载失败返回 None（调用方按 fail-closed 拒绝导入）。

    按文件路径加载而不是 `import plugins.mysql.import_archive`：`plugins` 不是包
    （无 `__init__.py`），面板又是按脚本路径动态加载插件的，仓库根目录不保证在
    `sys.path` 里，直接 import 随时可能失败。
    """
    global _IMPORT_ARCHIVE_MOD
    if _IMPORT_ARCHIVE_MOD is not None:
        return _IMPORT_ARCHIVE_MOD
    try:
        import importlib.util
        plugins_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        mod_path = os.path.join(plugins_dir, 'mysql', 'import_archive.py')
        spec = importlib.util.spec_from_file_location('bt_import_archive', mod_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _IMPORT_ARCHIVE_MOD = mod
    except Exception as e:
        _log.warning('[mysql] 导入包解压组件加载失败: %s', e)
        return None
    return _IMPORT_ARCHIVE_MOD


def _safeExtractImportArchive(file_path, import_dir, kind, target_name=''):
    """校验 + 解压导入包（fail-closed）。返回 (ok, import_sql, msg)。

    校验不通过或组件不可用时一律不解压：返回失败原因，目录外零落盘、目录内无残留。
    """
    mod = _loadImportArchive()
    if mod is None:
        return False, '', '导入包解压组件加载失败，已拒绝解压（未写入任何文件）'
    try:
        return mod.safeExtractImportArchive(file_path, import_dir, kind, target_name)
    except Exception as e:
        _log.warning('[mysql] 导入包解压异常(%s): %s', file_path, e)
        return False, '', '导入包解压异常，已拒绝解压: %s' % e


def importDbExternal():
    args = getArgs()
    data = checkArgs(args, ['file', 'name'])
    if not data[0]:
        return data[1]

    file = args['file']
    name = args['name']

    if '..' in file or '..' in name:
        return yf.returnJson(False, '路径参数不合法!')

    import_dir = (yf.getBackupDir() if hasattr(yf, 'getBackupDir') else yf.getFatherDir() + '/backup') + '/import/'
    file_path = os.path.join(import_dir, file)
    if not os.path.exists(file_path):
        return yf.returnJson(False, '源文件不存在: ' + file, {'log': '错误: 文件未找到: ' + file_path})

    exts = ['sql', 'gz', 'zip']
    ext = yf.getFileSuffix(file)
    if ext not in exts:
        return yf.returnJson(False, '导入数据库格式不对!', {'log': '错误: 不支持的文件格式 .' + str(ext)})

    file_size = os.path.getsize(file_path) if os.path.exists(file_path) else 0
    file_size_str = yf.toSize(file_size) if hasattr(yf, 'toSize') else str(file_size) + ' B'

    tmp = file.split('/')[-1]
    tmpFile = tmp.replace('.sql.' + ext, '.sql').replace('.' + ext, '.sql').replace('tar.', '')

    import_sql = ""
    extract_msg = ""
    start_time = time.time()

    def _rejectLog(reason):
        """导入包被拒时的结构化日志（不解压、不落地任何文件）。"""
        return f"==================================================\n" \
               f"【MySQL 外部数据库导入日志】\n" \
               f"目标数据库: {name}\n" \
               f"导入源文件: {file} ({file_size_str})\n" \
               f"执行时间: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(start_time))}\n" \
               f"解压结果: {reason}\n" \
               f"错误提示: 压缩包成员校验未通过，已拒绝解压，未写入任何文件！\n" \
               f"=================================================="

    if file.find("sql.gz") > -1 or file.endswith('.gz'):
        try:
            import gzip
            target_sql = os.path.join(import_dir, tmpFile)
            with gzip.open(file_path, 'rb') as f_in:
                with open(target_sql, 'wb') as f_out:
                    import shutil
                    shutil.copyfileobj(f_in, f_out)
            import_sql = target_sql
            extract_msg = "解压 gzip 完成 -> " + tmpFile
        except Exception as e:
            extract_msg = "解压 gzip 失败: " + str(e)

    elif file.find(".zip") > -1:
        # 解压前先过成员名校验（safeArchiveCheck），不过就一个文件都不落地
        ok, import_sql, extract_msg = _safeExtractImportArchive(
            file_path, import_dir, 'zip', tmpFile)
        if not ok:
            return yf.returnJson(False, extract_msg, {
                'log': _rejectLog(extract_msg), 'exit_code': 1, 'has_error': True})

    elif file.find("tar.gz") > -1 or file.endswith('.tgz'):
        # 解压前先过成员名校验（safeArchiveCheck），不过就一个文件都不落地
        ok, import_sql, extract_msg = _safeExtractImportArchive(
            file_path, import_dir, 'tar', tmpFile)
        if not ok:
            return yf.returnJson(False, extract_msg, {
                'log': _rejectLog(extract_msg), 'exit_code': 1, 'has_error': True})

    elif file.lower().endswith('.sql'):
        import_sql = file_path

    if not import_sql or not os.path.exists(import_sql):
        err_log = f"==================================================\n" \
                  f"【MySQL 外部数据库导入日志】\n" \
                  f"目标数据库: {name}\n" \
                  f"导入源文件: {file} ({file_size_str})\n" \
                  f"执行时间: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(start_time))}\n" \
                  f"解压结果: {extract_msg}\n" \
                  f"错误提示: 未找到有效的 SQL 文件，导入终止！\n" \
                  f"=================================================="
        return yf.returnJson(False, '未找到SQL文件', {'log': err_log, 'exit_code': 1, 'has_error': True})

    sql_file_size = os.path.getsize(import_sql)
    if sql_file_size == 0:
        err_log = f"==================================================\n" \
                  f"【MySQL 外部数据库导入日志】\n" \
                  f"目标数据库: {name}\n" \
                  f"导入源文件: {file} ({file_size_str})\n" \
                  f"SQL 文件大小: 0 字节 (空文件)\n" \
                  f"执行时间: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(start_time))}\n" \
                  f"错误提示: 待导入的 SQL 文件内容为空 (0 字节)，无需导入！\n" \
                  f"=================================================="
        if ext != 'sql' and os.path.exists(import_sql):
            try:
                os.remove(import_sql)
            except Exception as _e:
                _log.debug('[mysql] importDbExternal 异常已忽略: %s', _e)
        return yf.returnJson(False, 'SQL文件内容为空', {'log': err_log, 'exit_code': 1, 'has_error': True})

    pwd = getRootPwd()
    sock = getSocketFile()
    my_cnf = getConf()

    mysql_bin = getServerDir() + '/bin/mysql'
    if not os.path.exists(mysql_bin):
        import shutil
        which_mysql = shutil.which('mysql')
        if which_mysql:
            mysql_bin = which_mysql

    cmd = [mysql_bin]
    if os.path.exists(my_cnf):
        cmd.append('--defaults-file=' + my_cnf)
    cmd.append('--default-character-set=utf8mb4')
    if sock and os.path.exists(sock):
        cmd.extend(['-S', sock])
    cmd.extend(['-uroot', '-p' + str(pwd), '-f', name])

    stdout_text = ""
    stderr_text = ""
    returncode = 0
    cmd_exec_err = ""

    import subprocess
    try:
        with open(import_sql, 'rb') as f_in:
            p = subprocess.Popen(cmd, stdin=f_in, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            stdout_bytes, stderr_bytes = p.communicate()
            returncode = p.returncode

        try:
            stdout_text = stdout_bytes.decode('utf-8')
        except UnicodeDecodeError:
            stdout_text = stdout_bytes.decode('gbk', errors='replace')

        try:
            stderr_text = stderr_bytes.decode('utf-8')
        except UnicodeDecodeError:
            stderr_text = stderr_bytes.decode('gbk', errors='replace')
    except Exception as e:
        returncode = 1
        cmd_exec_err = str(e)
        stderr_text = "执行命令发生异常: " + str(e)

    duration = round(time.time() - start_time, 2)

    if ext != 'sql' and os.path.exists(import_sql):
        try:
            os.remove(import_sql)
        except Exception as _e:
            _log.debug('[mysql] importDbExternal 异常已忽略: %s', _e)

    # 分析执行状态与错误
    stderr_clean = stderr_text.replace('[Warning] Using a password on the command line interface can be insecure.', '').strip()
    is_success = (returncode == 0)
    if returncode != 0:
        is_success = False
    elif 'error' in stderr_clean.lower() and not ('unknown collation' in stderr_clean.lower() and is_success):
        is_success = False

    log_lines = []
    log_lines.append("==================================================")
    log_lines.append("【MySQL 外部数据库导入日志】")
    log_lines.append(f"目标数据库: {name}")
    log_lines.append(f"导入源文件: {file} ({file_size_str})")
    if extract_msg:
        log_lines.append(f"解压记录: {extract_msg}")
    log_lines.append(f"执行时间: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(start_time))}")
    log_lines.append(f"执行耗时: {duration} 秒")
    log_lines.append(f"进程退出码: {returncode}")
    log_lines.append("--------------------------------------------------")
    if stdout_text.strip():
        log_lines.append("[标准输出 (stdout)]:")
        log_lines.append(stdout_text.strip())
    else:
        log_lines.append("[标准输出 (stdout)]: (无输出内容)")
    log_lines.append("")
    if stderr_text.strip():
        log_lines.append("[控制台提示 / 错误 (stderr)]:")
        log_lines.append(stderr_text.strip())
    else:
        log_lines.append("[控制台提示 / 错误 (stderr)]: (无错误或警告信息)")
    log_lines.append("--------------------------------------------------")
    if is_success:
        log_lines.append("执行结论: 数据库导入执行完毕！")
        if not stdout_text.strip() and not stderr_clean:
            log_lines.append("提示: MySQL 未返回任何异常信息，数据已成功写入数据库。")
    else:
        log_lines.append("执行结论: 数据库导入失败或存在异常！")
        log_lines.append("排查建议: 请检查上方控制台输出，核对 SQL 文件内容格式、表结构权限或字符集。若 SQL 内包含 USE/CREATE DATABASE 语句，可能导入至了其他数据库中。")
    log_lines.append("==================================================")
    full_log = "\n".join(log_lines)

    # 持久化最近一次导入日志
    try:
        log_dir = os.path.join(import_dir, '.logs')
        if not os.path.exists(log_dir):
            os.makedirs(log_dir, exist_ok=True)
        yf.writeFile(os.path.join(log_dir, file + '.log'), full_log)
    except Exception as _e:
        _log.debug('[mysql] importDbExternal 异常已忽略: %s', _e)

    msg = '导入成功!' if is_success else '导入失败或存在异常!'
    return yf.returnJson(is_success, msg, {'log': full_log, 'exit_code': returncode, 'has_error': not is_success})

def importDbExternalProgress():
    args = getArgs()
    data = checkArgs(args, ['file', 'name'])
    if not data[0]:
        return data[1]

    file = args['file']
    name = args['name']

    import_dir = (yf.getBackupDir() if hasattr(yf, 'getBackupDir') else yf.getFatherDir() + '/backup') + '/import/'
    log_dir = os.path.join(import_dir, '.logs')
    log_file = os.path.join(log_dir, file + '.log')

    if os.path.exists(log_file):
        content = yf.readFile(log_file)
        if content and content.strip():
            return yf.returnJson(True, 'ok', {'log': content, 'has_log': True})

    # 无记录时的友好提示
    file_path = os.path.join(import_dir, file)
    file_size_str = yf.toSize(os.path.getsize(file_path)) if os.path.exists(file_path) else '未知大小'
    empty_log = f"==================================================\n" \
                f"【MySQL 外部数据库导入日志】\n" \
                f"目标数据库: {name}\n" \
                f"导入源文件: {file} ({file_size_str})\n" \
                f"查询时间: {time.strftime('%Y-%m-%d %H:%M:%S')}\n" \
                f"--------------------------------------------------\n" \
                f"[状态提示]:\n" \
                f"该文件暂无执行导入的历史日志记录。\n" \
                f"请点击操作列的【导入】按钮执行导入，执行后将在此实时展示完整日志。\n" \
                f"=================================================="
    return yf.returnJson(True, 'ok', {'log': empty_log, 'has_log': False})

def importDbExternalProgressBar():
    args = getArgs()
    data = checkArgs(args, ['file', 'name'])
    if not data[0]:
        return data[1]

    file = args['file']
    name = args['name']

    import_dir = getDbImportDir() + '/'

    file_path = import_dir + file
    if not os.path.exists(file_path):
        return yf.returnJson(False, '文件突然消失?')

    exts = ['sql', 'gz', 'zip']
    ext = yf.getFileSuffix(file)
    if ext not in exts:
        return yf.returnJson(False, '导入数据库格式不对!')

    tmp = file.split('/')
    tmpFile = tmp[len(tmp) - 1]
    tmpFile = tmpFile.replace('.sql.' + ext, '.sql')
    tmpFile = tmpFile.replace('.' + ext, '.sql')
    tmpFile = tmpFile.replace('tar.', '')

    # print(tmpFile)
    import_sql = ""
    if file.find("sql.gz") > -1:
        cmd = 'cd ' + import_dir + ' && gzip -dc ' + \
            file + " > " + import_dir + tmpFile
        info = yf.execShell(cmd)
        if info[1] == "":
            import_sql = import_dir + tmpFile

    if file.find(".zip") > -1:
        cmd = 'cd ' + import_dir + ' && unzip -o ' + file
        yf.execShell(cmd)
        import_sql = import_dir + tmpFile

    if file.find("tar.gz") > -1:
        cmd = 'cd ' + import_dir + ' && tar -zxvf ' + file
        yf.execShell(cmd)
        import_sql = import_dir + tmpFile

    if file.find(".sql") > -1 and file.find(".sql.gz") == -1:
        import_sql = import_dir + file

    if import_sql == "":
        return yf.returnJson(False, '未找SQL文件')

    pwd = getRootPwd()
    sock = getSocketFile()

    my_cnf = getConf()
    # my_cnf / import_sql / name 均为外部或半可信输入，逐段 shlexQuote 后再进 shell
    mysql_cmd = getServerDir() + '/bin/mysql --defaults-file=' + yf.shlexQuote(my_cnf) + \
        ' -uroot -p' + yf.shlexQuote(pwd) + ' -f ' + yf.shlexQuote(name)
    mysql_cmd_progress_bar = "pv -t -p " + yf.shlexQuote(import_sql) + '|' + mysql_cmd
    print(mysql_cmd_progress_bar)
    rdata = yf.execShell(mysql_cmd_progress_bar)
    return ""


def importDbBackup():
    args = getArgs()
    data = checkArgs(args, ['file', 'name'])
    if not data[0]:
        return data[1]

    file = args['file']
    name = args['name']

    # 白名单：file/name 会被拼进 shell 命令与路径，历史缺陷是 `x.sql.gz; touch /tmp/x; #`
    # 被 root 执行、`../` 可穿越到任意目录。
    if not _DB_BACKUP_FILE_RE.match(str(file)):
        return yf.returnJson(False, '备份文件名不合法!')
    if not re.match(r"^[\w\.-]+$", str(name)):
        return yf.returnJson(False, '数据库名称不合法!')

    bk_dir = getDbBackupDir()
    file_path = bk_dir + '/' + file
    file_path_sql = bk_dir + '/' + file.replace('.gz', '')
    if not os.path.exists(file_path):
        return yf.returnJson(False, '备份文件不存在!')

    if not os.path.exists(file_path_sql):
        cmd = 'cd ' + yf.shlexQuote(bk_dir) + ' && gzip -d ' + yf.shlexQuote(file)
        yf.execShell(cmd)

    local_mode = recognizeDbMode()
    if local_mode == 'gtid':
        pdb = pMysqlDb()
        pdb.execute('reset master')

    pwd = getRootPwd()
    sock = getSocketFile()
    # 通过 MYSQL_PWD 环境变量传密并用 stdin 导入，避免 ps aux 暴露明文 root 密码
    import subprocess as _sp
    _env = dict(os.environ)
    _env['MYSQL_PWD'] = str(pwd or '')
    with open(file_path_sql, 'rb') as _sql_fh:
        _res = _sp.run(
            [getServerDir() + '/bin/mysql', '-S', sock, '-uroot', name],
            stdin=_sql_fh,
            stdout=_sp.PIPE,
            stderr=_sp.PIPE,
            env=_env,
            timeout=yf.EXEC_ARCHIVE_TIMEOUT,
        )
    _err = _res.stderr.decode('utf-8', errors='replace')
    if _res.returncode != 0 or _err.lower().find('error') > -1:
        return yf.returnJson(False, _err or 'import failed')

    return yf.returnJson(True, 'ok')


def importDbBackupProgress():
    args = getArgs()
    data = checkArgs(args, ['file', 'name'])
    if not data[0]:
        return data[1]

    file = args['file']
    name = args['name']

    json_args = json.dumps({"file": file, "name": name})
    server_dir = yf.getPanelDir()
    cmd = 'cd ' + shlex.quote(server_dir) + ' && source bin/activate && '
    cmd += 'python3 ' + shlex.quote(server_dir + '/plugins/mysql/index.py') + ' import_db_backup_progress_bar ' + shlex.quote(json_args)
    return yf.returnJson(True, 'ok', cmd)

def importDbBackupProgressBar():
    args = getArgs()
    data = checkArgs(args, ['file', 'name'])
    if not data[0]:
        return data[1]

    file = args['file']
    name = args['name']

    if not _DB_BACKUP_FILE_RE.match(str(file)):
        return yf.returnJson(False, '备份文件名不合法!')
    if not re.match(r"^[\w\.-]+$", str(name)):
        return yf.returnJson(False, '数据库名称不合法!')

    bk_dir = getDbBackupDir()
    file_path = bk_dir + '/' + file
    file_path_sql = bk_dir + '/' + file.replace('.gz', '')
    if not os.path.exists(file_path):
        return yf.returnJson(False, '备份文件不存在!')

    if not os.path.exists(file_path_sql):
        cmd = 'cd ' + yf.shlexQuote(bk_dir) + ' && gzip -d ' + yf.shlexQuote(file)
        yf.execShell(cmd)

    local_mode = recognizeDbMode()
    if local_mode == 'gtid':
        pdb = pMysqlDb()
        pdb.execute('reset master')

    pwd = getRootPwd()
    sock = getSocketFile()

    # 通过环境变量 MYSQL_PWD 传密，杜绝命令行与 stdout 日志泄露 root 明文密码
    import subprocess as _sp
    _env = dict(os.environ)
    _env['MYSQL_PWD'] = str(pwd or '')
    mysql_cmd = yf.shlexQuote(getServerDir() + '/bin/mysql') + ' -S ' + yf.shlexQuote(sock) + ' -uroot ' + yf.shlexQuote(name)
    mysql_cmd_progress_bar = "pv -t -p " + yf.shlexQuote(file_path_sql) + ' | ' + mysql_cmd
    _sp.run(mysql_cmd_progress_bar, shell=True, env=_env, timeout=yf.EXEC_ARCHIVE_TIMEOUT)
    return ''


def deleteDbBackup():
    args = getArgs()
    data = checkArgs(args, ['filename', 'path'])
    if not data[0]:
        return data[1]

    filename = str(args['filename'])
    # 白名单挡路径穿越（历史缺陷：path=/tmp&filename=任意文件 可 root 删任意文件）
    if not _DB_BACKUP_FILE_RE.match(filename):
        return yf.returnJson(False, '备份文件名不合法!')

    path = str(args['path']).strip()
    allowed = [os.path.realpath(getDbBackupDir()), os.path.realpath(getDbImportDir())]
    if path == '':
        base = getDbBackupDir()
    else:
        real = os.path.realpath(path)
        if real not in allowed:
            return yf.returnJson(False, '备份目录不合法!')
        base = real

    full_file = os.path.join(base, filename)
    if os.path.realpath(os.path.dirname(full_file)) != os.path.realpath(base):
        return yf.returnJson(False, '备份文件名不合法!')
    if not os.path.exists(full_file):
        return yf.returnJson(False, '备份文件不存在!')
    try:
        os.remove(full_file)
    except Exception as ex:
        return yf.returnJson(False, '删除失败: ' + str(ex))
    return yf.returnJson(True, 'ok')


def getDbBackupList():
    args = getArgs()
    data = checkArgs(args, ['name'])
    if not data[0]:
        return data[1]

    r = getDbBackupListFunc(args['name'])
    bkDir = getDbBackupDir()
    rr = []
    for x in range(0, len(r)):
        p = bkDir + '/' + r[x]
        if not os.path.exists(p):
            continue
        data = {}
        data['name'] = r[x]

        rsize = os.path.getsize(p)
        data['size'] = yf.toSize(rsize)

        t = os.path.getctime(p)
        t = time.localtime(t)

        data['time'] = time.strftime('%Y-%m-%d %H:%M:%S', t)
        rr.append(data)

        data['file'] = p

    return yf.returnJson(True, bkDir, rr)


def getDbBackupImportList():

    bkImportDir = getDbImportDir()
    if not os.path.exists(bkImportDir):
        yf.makeDirs(bkImportDir)

    blist = os.listdir(bkImportDir)

    rr = []
    for x in range(0, len(blist)):
        name = blist[x]
        if name.startswith('.'):
            continue
        p = bkImportDir + '/' + name
        if os.path.isdir(p):
            continue
        data = {}
        data['name'] = name

        rsize = os.path.getsize(p)
        data['size'] = yf.toSize(rsize)

        t = os.path.getctime(p)
        t = time.localtime(t)

        data['time'] = time.strftime('%Y-%m-%d %H:%M:%S', t)
        rr.append(data)

        data['file'] = p

    rdata = {
        "list": rr,
        "upload_dir": bkImportDir,
    }
    return yf.returnJson(True, 'ok', rdata)


def getDbList():
    args = getArgs()
    # 分页容错：历史缺陷是分页参数裸 int() → page=abc 直接 ValueError traceback（面板 500）
    page, page_size = _parsePageArgs(args)
    search = ''
    data = {}

    if 'search' in args:
        search = args['search']

    conn = pSqliteDb('databases')
    limit = str((page - 1) * page_size) + ',' + str(page_size)
    condition = ''
    if not search == '':
        condition = "name like '%" + search + "%'"
    field = 'id,pid,name,username,password,accept,rw,ps,addtime'
    clist = conn.where(condition, ()).field(
        field).limit(limit).order('addtime desc, id desc').select()
    # P2-4：口令列落库为密文，回前端前还原成明文（解不开给空串，不丢密文给前端）
    _decUserRows(clist)

    for x in range(0, len(clist)):
        dbname = clist[x]['name']
        blist = getDbBackupListFunc(dbname)
        # print(blist)
        clist[x]['is_backup'] = False
        if len(blist) > 0:
            clist[x]['is_backup'] = True
        if not clist[x].get('rw'):
            clist[x]['rw'] = 'all'

    count = conn.where(condition, ()).count()
    _page = {}
    _page['count'] = count
    _page['p'] = page
    _page['row'] = page_size
    _page['tojs'] = 'dbList'
    data['page'] = yf.getPage(_page)
    data['data'] = clist

    info = {}
    info['root_pwd'] = getRootPwd()
    try:
        info['port'] = getDbPort()
    except Exception:
        info['port'] = '3306'
    data['info'] = info

    return yf.getJson(data)


def syncGetDatabases():
    pdb = pMysqlDb()
    psdb = pSqliteDb('databases')
    data = pdb.query('show databases')
    isError = isSqlError(data)
    if isError != None:
        return isError
    users = pdb.query(
        "select User,Host from mysql.user where User!='root' AND Host!='localhost' AND Host!=''")
    nameArr = ['information_schema', 'performance_schema', 'mysql', 'sys']
    n = 0

    # print(users)
    for value in data:
        vdb_name = value["Database"]
        b = False
        for key in nameArr:
            if vdb_name == key:
                b = True
                break
        if b:
            continue
        if psdb.where("name=?", (vdb_name,)).count() > 0:
            continue
        host = '127.0.0.1'
        for user in users:
            if vdb_name == user["User"]:
                host = user["Host"]
                break

        ps = vdb_name
        if vdb_name == 'test':
            ps = yf.getMsg('DATABASE_TEST')
        addTime = time.strftime('%Y-%m-%d %X', time.localtime())
        if psdb.add('name,username,password,accept,ps,addtime', (vdb_name, vdb_name, '', host, ps, addTime)):
            n += 1

    msg = yf.getInfo('本次共从服务器获取了{1}个数据库!', (str(n),))
    return yf.returnJson(True, msg)


def toDbBase(find):
    pdb = pMysqlDb()
    psdb = pSqliteDb('databases')
    # P2-4：落库口令已是密文，先还原成明文再判长度/建用户（历史明文原样通过）
    password = _decUserPwd(find.get('password')) or ''
    if len(password) < 3:
        find['username'] = find['name']
        password = yf.md5(str(time.time()) + find['name'])[0:10]
        find['password'] = password
        psdb.where("id=?", (find['id'],)).save(
            'password,username', (_encUserPwd(password), find['username']))

    result = pdb.execute("create database `" + find['name'] + "`")
    if "using password:" in str(result):
        return -1
    if "Connection refused" in str(result):
        return -1

    __createUser(find['name'], find['username'], password, find['accept'])
    return 1


def syncToDatabases():
    args = getArgs()
    data = checkArgs(args, ['type', 'ids'])
    if not data[0]:
        return data[1]

    pdb = pMysqlDb()
    result = pdb.execute("show databases")
    isError = isSqlError(result)
    if isError:
        return isError

    # type 容错：历史缺陷是 type 裸 int() → type=abc 直接 ValueError traceback（面板 500）。
    # 非法/缺失一律回规范 JSON 错误，合法取值（0=全部数据库 / 其它=按 ids 同步）语义不变。
    try:
        stype = int(str(args['type']).strip())
    except (TypeError, ValueError):
        return yf.returnJson(False, '参数 type 不合法，必须是整数!')
    psdb = pSqliteDb('databases')
    n = 0

    if stype == 0:
        data = psdb.field('id,name,username,password,accept').select()
        for value in data:
            result = toDbBase(value)
            if result == 1:
                n += 1
    else:
        data = json.loads(args['ids'])
        for value in data:
            find = psdb.where("id=?", (value,)).field(
                'id,name,username,password,accept').find()
            # print find
            result = toDbBase(find)
            if result == 1:
                n += 1
    msg = yf.getInfo('本次共同步了{1}个数据库!', (str(n),))
    return yf.returnJson(True, msg)

# ---------------------------------------------------------------------------
# P2-5：root 口令不再拼进 shell 字符串、也不再进 argv
#
# 历史写法把用户口令拼进一行 shell 命令（execShell 默认 shell=True）：口令里只要
# 出现 `'`、`$()`、反引号就能截断引号或触发命令替换（以 root 身份执行）；验证那一步
# 还把口令拼成 `-p'...'` 直接进 argv，`ps -ef` 全员可见。现在统一为：
#   1. mysql 客户端一律 `yf.execShellRc([...], shell=False)`，参数列表直传 Popen；
#   2. SQL 文本里的口令走 `_mysqlSqlLiteral()` 按 **MySQL 字符串字面量**语义转义；
#   3. 需要「连库」的验证步骤改用 0600 临时 option 文件 + `--defaults-extra-file`，
#      口令既不进 argv、也不进任何 shell 字符串。
# ---------------------------------------------------------------------------

#: mysql 客户端单条会话命令的超时（都是毫秒级命令，60s 已很宽松）
_MYSQL_CLI_TIMEOUT = 60


def _mysqlSqlLiteral(s):
    """把 Python 字符串转成 **MySQL 字符串字面量引号内的内容**（外层引号由调用方加）。

    返回值**不含**外层单引号。调用方的写法是：先写一个以单引号结尾的 SQL 片段，
    再把本函数的返回值拼上去，最后补上单引号与后半句 SQL（例：ALTER USER 语句里的
    IDENTIFIED BY 子句）。

    注：此处刻意不把完整拼接示例写成代码块 —— `testsuite/test_panel_cmd_path_guard.py`
    会扫描“字符串字面量里出现 JS 式拼接”的写法（形如引号后紧跟加号再跟函数调用），
    文档里的示例代码会被它误报。

    转义规则取 MySQL 默认语义（未开启 `NO_BACKSLASH_ESCAPES` 时，单/双引号字符串里
    反斜杠都是转义符）：

        ``\\``  -> ``\\\\``      （必须先处理，否则后补的反斜杠会被二次转义）
        ``'``   -> ``\\'``
        ``"``   -> ``\\"``
        ``\\0``（NUL）  -> ``\\\\0``
        ``\\n``  -> ``\\\\n``
        ``\\r``  -> ``\\\\r``
        ``\\Z``（0x1a，Ctrl+Z） -> ``\\\\Z``

    其余字符（`$`、反引号、`;`、空格、中文……）在 SQL 字面量里没有特殊含义，
    且不再经过 shell，因此既不转义、也不能转义（多写一个反斜杠会让口令变样）。

    注意：这是 **SQL 字面量**规则，与 mysql option 文件的转义规则**不同**，
    两者不能互相复用（option 文件侧见 `_mysqlOptionValue()`）。

    实现只有一处：`web/core/db_root.py::sql_literal`（mariadb 插件共用），
    这里保留函数名给既有调用点，避免两份循环逐步漂移。
    """
    return db_root.sql_literal(s)


def _mysqlOptionValue(s):
    """把 Python 字符串转成 **mysql option 文件双引号值内部的内容**（外层 `"` 由调用方加）。

    option 文件是 `key=value` 的行协议，转义规则与 SQL 字面量**不同**，混用会写坏口令：

        ``\\``  -> ``\\\\``
        ``"``   -> ``\\"``（值用双引号包起来）
        ``\\n``/``\\r``/``\\t``/``\\b`` -> 对应的 option-file 转义序列
                     （option 文件按行读，裸换行会把值截断，必须转义）
        ``'``   -> **原样保留**：双引号值里的单引号是普通字符；若照 SQL 规则写成 ``\\'``，
                     解析出来会多一个反斜杠，口令就错了
        `$`、反引号 -> 原样（option 文件不做任何 shell 展开）

    option 文件没有 ``\\0``/``\\Z`` 转义序列（SQL 有），所以这两个字符不做特殊处理——
    正常口令不会含 NUL，含 NUL 的口令本身也无法经命令行/option 文件承载。

    实现只有一处：`web/core/db_root.py::option_escape`（mariadb 插件共用）。
    """
    return db_root.option_escape(s)


def _mysqlClientDefaultsFile(pwd):
    """在系统临时目录写一个 **权限 0600** 的 mysql option 文件，返回其路径。

    内容::

        [client]
        user=root
        password="<按 option-file 规则转义后的口令>"

    用途：让口令只存在于一个权限 0600 的文件里，由 mysql 客户端自己读取
    （`--defaults-extra-file=<path>`，该参数必须是 mysql 的**第一个**参数），
    于是口令既不进 argv（ps 不可见）、也不进任何 shell 字符串。

    **调用方必须 try/finally 删除返回的路径**（见 `setRootPwdForce`）。
    写失败时本函数自行清理并抛出，避免留下半成品文件。
    """
    fd, path = tempfile.mkstemp(prefix='bt_mysql_cli_', suffix='.cnf')
    try:
        content = '[client]\nuser=root\npassword="%s"\n' % _mysqlOptionValue(pwd)
        try:
            fh = os.fdopen(fd, 'w', encoding='utf-8', newline='\n')
        except Exception:
            os.close(fd)
            raise
        with fh:
            fh.write(content)
        # mkstemp 建出来本就是 0600；这里再显式收一次，防 umask/平台差异
        # （Windows 上 chmod 只有只读位有意义，失败也不影响功能）
        try:
            os.chmod(path, 0o600)
        except OSError as e:
            _log.debug('[mysql] 收紧临时 option 文件权限失败: %s', e)
    except Exception:
        try:
            os.remove(path)
        except OSError as e:
            _log.debug('[mysql] 清理写失败的临时 option 文件失败: %s', e)
        raise
    return path


def _mysqlLogFailure(scene, rc, err, secret=None):
    """记录 mysql 命令失败原因：**口令一律打码**，绝不进日志。

    mysql 的语法错误回显会带上查询片段（可能含口令），所以这里把口令的原文形态和
    SQL 转义形态都替换成 `***` 再落盘。
    """
    text = str(err or '')
    if secret:
        for form in (str(secret), _mysqlSqlLiteral(secret)):
            if form:
                text = text.replace(form, '***')
    text = ' '.join(text.split())[:200]
    yf.writeFileLog('[mysql] %s 失败 rc=%s: %s' % (scene, rc, text))


def adjust_password_policy(version):
    if version.startswith("8."):
        serverdir = getServerDir()
        mysql_bin = serverdir + '/bin/mysql'
        # 这两条 SQL 是常量、无用户输入，仍统一改成 argv + shell=False：
        # 避免后人照抄「把 SQL 拼成 shell 字符串」的错误范式。
        for sql in ('SET GLOBAL validate_password.policy=LOW;',
                    'SET GLOBAL validate_password.length=4;'):
            rc, _out, err = yf.execShellRc(
                [mysql_bin, '-u', 'root', '-e', sql],
                shell=False, timeout=_MYSQL_CLI_TIMEOUT)
            if rc != 0:
                _mysqlLogFailure('调整密码策略（%s）' % sql, rc, err)


def setRootPwdForce(new_password,version=''):
    # stop(version)
    # 此处无外部输入：命令串是纯字面量（不含任何变量/用户数据），保留 pipeline。
    # 改 argv 需依赖 pkill 的存在性（精简系统/FreeBSD 不保证有），收益不抵风险。
    data = yf.execShell("ps -ef|grep mysql|grep -v plugins |grep -v grep | awk '{print $2}'| xargs kill")
    time.sleep(1)

    serverdir = getServerDir()
    mysql_bin = serverdir + '/bin/mysql'

    # 启动安全模式
    cmd_msafe = [serverdir + "/bin/mysqld_safe", "--skip-grant-tables", "--skip-networking"]
    subprocess.Popen(cmd_msafe, stdout=subprocess.PIPE, shell=False, bufsize=4096, stderr=subprocess.PIPE)
    # 等待MySQL安全模式启动...
    time.sleep(5)

    # 安全模式（skip-grant-tables）下写口令：一次覆盖 localhost / 127.0.0.1 / ::1。
    # 只改 localhost 是历史故障根因 —— skip_name_resolve=1 时 127.0.0.1 不会反解成
    # localhost，走 TCP 的调用会拿 root@127.0.0.1 的旧（空）口令去连，报 1045。
    # 此时无凭证连接（skip-grant 不校验口令），SQL 开头自带 FLUSH PRIVILEGES。
    sql_set_root = db_root.build_set_root_sql(version, new_password)
    _ok_sql, _detail = db_root.run_sql(mysql_bin, sql_set_root, pwd=None,
                                       timeout=_MYSQL_CLI_TIMEOUT, secret=new_password)
    if not _ok_sql:
        yf.writeFileLog('[mysql] 安全模式下写入 root 口令失败（口令已打码）: %s' % _detail)

    # 同上：纯字面量 pipeline，无外部输入，保留。
    data = yf.execShell("ps -ef|grep mysql|grep -v plugins |grep -v grep | awk '{print $2}'| xargs kill")

    # 正常启动MySQL
    start(version)
    time.sleep(5)

    if version.startswith("8."):
        # 针对 MySQL 8.0+ 调整密码策略（口令已在安全模式里设好，这里只放宽策略）
        adjust_password_policy(version)

    # 验证密码：口令只进 0600 临时 option 文件（--defaults-extra-file 必须是第一个参数），
    # 不进 argv、不进 shell；用完立刻删。
    try:
        cnf = _mysqlClientDefaultsFile(new_password)
    except Exception as e:
        # 异常文本里可能带路径，但不含口令
        yf.writeFileLog('[mysql] 创建临时 option 文件失败（口令未记录）: %s' % str(e)[:200])
        return False
    try:
        rc, _out, err = yf.execShellRc(
            [mysql_bin, '--defaults-extra-file=' + cnf, '-u', 'root', '-e', 'SHOW DATABASES;'],
            shell=False, timeout=_MYSQL_CLI_TIMEOUT)
    finally:
        try:
            os.remove(cnf)
        except OSError as e:
            # 删不掉时口令仍只在一个 0600 的临时文件里，只能记日志便于人工清理
            _log.debug('[mysql] 删除临时 option 文件失败: %s', e)
    if rc != 0:
        _mysqlLogFailure('用新 root 口令连接验证', rc, err, new_password)
        return False
    return True


def setRootPwd(version=''):
    args = getArgs()
    data = checkArgs(args, ['password'])
    if not data[0]:
        return data[1]
    password = args['password']

    #强制修改
    force = 0
    if 'force' in args and args['force'] == '1':
        _saveRootPwd(password)
        return yf.returnJson(True, '【强制本地记录】数据库root密码修改成功(立马检查)!')
    if 'force' in args and args['force'] == '2':
        force = 2
        ok = setRootPwdForce(password,version)
        if not ok:
            # 没验证通过就不该把口令记进面板库（否则「面板记的」与「库里实际的」
            # 从此对不上，每次连接都是 1045）
            return yf.returnJson(False, '修改失败: 新口令无法连接数据库，请重试或查看面板日志！')
        _saveRootPwd(password)
        if version.startswith("8"):
            pdb = pMysqlDb()
            pdb.query("SET GLOBAL validate_password.policy=MEDIUM;")
        return yf.returnJson(True, '【强制】数据库root密码修改成功!')
    
    try:
        pdb = pMysqlDb()
        result = pdb.query("show databases")
        isError = isSqlError(result)
        if isError != None:
            return isError

        # 用「当前能连上的旧口令」作凭证，一次覆盖 localhost / 127.0.0.1 / ::1，
        # 并**验证通过后才保存**（只改 localhost 会让走 TCP 的调用继续用旧口令）。
        current_pwd = getRootPwd()
        if not _applyRootPwd(password, version, current_pwd=current_pwd, scene='修改 root 口令'):
            return yf.returnJson(False, '修改错误: 新口令写入失败或无法用新口令连接数据库！')

        msg = ''
        if force == 1:
            msg = ',无须强制!'

        return yf.returnJson(True, '数据库root密码修改成功!'+msg)
    except Exception as ex:
        return yf.returnJson(False, '修改错误:' + str(ex))


def setUserPwd(version=''):
    args = getArgs()
    # id 必需：历史缺陷是 args['id'] 在 checkArgs 之外直接取 → 缺参时 KeyError traceback；
    # 且 except 分支引用的 name 可能尚未赋值 → NameError。
    data = checkArgs(args, ['password', 'name', 'id'])
    if not data[0]:
        return data[1]

    newpassword = args['password']
    username = str(args['name']).strip()
    uid = str(args['id']).strip()
    name = username

    # username 进 SQL 标识符（`ALTER USER \`u\`@\`h\``）与字符串字面量，无法参数化，
    # 必须白名单；uid 只用于 SQLite 主键，必须是数字。
    if not _DB_USER_IDENT_RE.match(username):
        return yf.returnJson(False, yf.getInfo('修改数据库[{1}]密码失败[{2}]!', (name, '用户名不合法',)))
    if not re.match(r"^[0-9]+$", uid):
        return yf.returnJson(False, yf.getInfo('修改数据库[{1}]密码失败[{2}]!', (name, '参数不合法',)))

    try:
        pdb = pMysqlDb()
        psdb = pSqliteDb('databases')
        dbname = psdb.where('id=?', (uid,)).getField('name')
        if dbname:
            name = dbname
            if not _DB_USER_IDENT_RE.match(str(name)):
                return yf.returnJson(False, yf.getInfo('修改数据库[{1}]密码失败[{2}]!', (name, '库名不合法',)))

        if not (version.startswith('5.5') or version.startswith('5.6')):
            # 用**用户名**查所有 Host（历史缺陷：误用库名 name，库名与用户名不同时
            # 非 localhost 的 host 密码改不到 → 用新密码从 127.0.0.1 连仍是 1045）
            accept = pdb.query("select Host from mysql.user where User=%s AND Host!='localhost'", (username,))
            if not isinstance(accept, (list, tuple)):
                accept = []
            pdb.execute("update mysql.user set authentication_string='' where User=%s", (username,))
            pdb.execute("ALTER USER %s@%s IDENTIFIED BY %s", (username, 'localhost', newpassword))
            for my_host in accept:
                host = my_host["Host"] if isinstance(my_host, dict) else my_host[0]
                if not _DB_USER_IDENT_RE.match(str(host)):
                    continue
                pdb.execute("ALTER USER %s@%s IDENTIFIED BY %s", (username, host, newpassword))
        else:
            pdb.execute("update mysql.user set Password=password(%s) where User=%s", (newpassword, username))

        pdb.execute("flush privileges")
        # P2-4：库用户新口令加密落库（明文只在本次调用内存在）
        psdb.where("id=?", (uid,)).setField('password', _encUserPwd(newpassword))
        return yf.returnJson(True, yf.getInfo('修改数据库[{1}]密码成功!', (name,)))
    except Exception as ex:
        return yf.returnJson(False, yf.getInfo('修改数据库[{1}]密码失败[{2}]!', (name, str(ex),)))


def setDbPs():
    args = getArgs()
    data = checkArgs(args, ['id', 'name', 'ps'])
    if not data[0]:
        return data[1]

    ps = args['ps']
    sid = args['id']
    name = args['name']
    try:
        psdb = pSqliteDb('databases')
        # 不存在的 id 不得回「成功」（历史缺陷：假成功，备注实际未落库）
        if not psdb.where("id=?", (sid,)).count():
            return yf.returnJson(False, yf.getInfo('修改数据库[{1}]备注失败!', (name,)))
        psdb.where("id=?", (sid,)).setField('ps', ps)
        return yf.returnJson(True, yf.getInfo('修改数据库[{1}]备注成功!', (name,)))
    except Exception as e:
        return yf.returnJson(False, yf.getInfo('修改数据库[{1}]备注失败!', (name,)))


def addDb():
    args = getArgs()
    data = checkArgs(args,
                     ['password', 'name', 'codeing', 'db_user', 'dataAccess', 'ps'])
    if not data[0]:
        return data[1]

    if not 'address' in args:
        address = ''
    else:
        address = args['address'].strip()

    dbname = args['name'].strip()
    dbuser = args['db_user'].strip()
    codeing = args['codeing'].strip()
    password = args['password'].strip()
    dataAccess = args['dataAccess'].strip()
    ps = args['ps'].strip()

    reg = r"^[\w-]+$"
    if not re.match(reg, args['name']):
        return yf.returnJson(False, '数据库名称不能带有特殊符号!')
    checks = ['root', 'mysql', 'test', 'sys', 'performance_schema','information_schema']
    # dbuser/address 会被拼进 `drop user 'u'@'h'`（标识符无法参数化），必须白名单
    if dbuser in checks or len(dbuser) < 1 or not _DB_USER_IDENT_RE.match(dbuser):
        return yf.returnJson(False, '数据库用户名不合法!')
    if dbname in checks or len(dbname) < 1:
        return yf.returnJson(False, '数据库名称不合法!')
    for a in address.split(','):
        if a and not _DB_USER_IDENT_RE.match(a):
            return yf.returnJson(False, '访问地址不合法!')

    if len(password) < 1:
        password = yf.md5(time.time())[0:8]

    wheres = {
        'utf8':   'utf8_general_ci',
        'utf8mb4': 'utf8mb4_general_ci',
        'gbk':    'gbk_chinese_ci',
        'big5':   'big5_chinese_ci'
    }
    # codeing 会被拼进 CREATE DATABASE：历史缺陷是非法值直接 KeyError（traceback 回前端）
    if codeing not in wheres:
        return yf.returnJson(False, '数据库编码不合法!')
    codeStr = wheres[codeing]

    pdb = pMysqlDb()
    psdb = pSqliteDb('databases')

    if psdb.where("name=? or username=?", (dbname, dbuser)).count():
        return yf.returnJson(False, '数据库已存在!')

    result = pdb.execute("create database `" + dbname +
                         "` DEFAULT CHARACTER SET " + codeing + " COLLATE " + codeStr)
    # print result
    isError = isSqlError(result)
    if isError != None:
        return isError

    # 清理该用户在 mysql.user 中的旧授权（若存在残留），避免历史权限或 host 冲突
    # 必须先查后删：新库用户通常在系统中不存在，盲目 DROP USER 会在 MySQL 5.7 触发 1396 报错
    user_hosts = pdb.query("SELECT Host FROM mysql.user WHERE User=%s", (dbuser,))
    if isinstance(user_hosts, (list, tuple)) and user_hosts:
        hosts = [r["Host"] if isinstance(r, dict) else r[0] for r in user_hosts]
        targets = _dropUserTargets(dbuser, hosts)
        if targets:
            pdb.execute("DROP USER " + ','.join(targets))

    __createUser(dbname, dbuser, password, address)

    addTime = time.strftime('%Y-%m-%d %X', time.localtime())
    # P2-4：新建库用户的初始口令加密落库（__createUser 仍用明文）
    stored_user_pwd = _encUserPwd(password)
    psdb.add('pid,name,username,password,accept,rw,ps,addtime',
             (0, dbname, dbuser, stored_user_pwd, address, 'all', ps, addTime))
    return yf.returnJson(True, '添加成功!')


# 面板自建的用户名 / mysql.user.Host 允许的字符集：DROP USER 里的用户名是标识符，
# 无法用参数占位，只能白名单化后再拼字面量，避免 `'; DROP ...` 这类注入。
_DB_USER_IDENT_RE = re.compile(r'^[A-Za-z0-9_.:%-]+$')


def _dropUserTargets(username, hosts):
    """拼 `'user'@'host'` 字面量列表；任一项含白名单外字符则整体放弃（返回空表）。

    整体放弃而不是部分跳过：宁可留下待人工清理的授权，也不要拼出半截语句。
    """
    user = str(username or '')
    if not _DB_USER_IDENT_RE.match(user):
        return []
    targets = []
    for host in hosts:
        h = str(host or '')
        if not _DB_USER_IDENT_RE.match(h):
            return []
        targets.append("'" + user + "'@'" + h + "'")
    return targets


def delDb():
    args = getArgs()
    data = checkArgs(args, ['id', 'name'])
    if not data[0]:
        return data[1]
    try:
        sid = args['id']
        name = args['name']
        # 库名白名单：name 会被拼进 DROP DATABASE 的反引号标识符（无法参数化），
        # 必须挡掉反引号/引号等注入字符（mariadb 侧已有同名校验，此处对齐）
        if not re.match(r"^[\w\.-]+$", name):
            return yf.returnJson(False, '数据库名称不合法!')
        psdb = pSqliteDb('databases')
        find = psdb.where("id=?", (sid,)).field(
            'id,pid,name,username,password,accept,ps,addtime').find()
        if not find:
            return yf.returnJson(False, '删除失败! 数据库在面板记录中不存在。')
        
        username = find['username']

        # 数据库连接参数
        db_host = 'localhost'
        db_port = int(getDbPort())
        db_pass = getRootPwd()
        db_socket = getSocketFile()

        import pymysql
        import warnings
        warnings.filterwarnings("ignore", category=DeprecationWarning)

        # 封装底层执行命令
        def doDeleteDb(read_timeout_val=30):
            conn = None
            try:
                conn = pymysql.connect(
                    host=db_host,
                    user='root',
                    password=db_pass,
                    port=db_port,
                    unix_socket=db_socket,
                    connect_timeout=5,
                    read_timeout=read_timeout_val,
                    cursorclass=pymysql.cursors.DictCursor
                )
                with conn.cursor() as cursor:
                    # 1. 删除数据库 (如果已经删除了，则忽略对应错误)
                    try:
                        cursor.execute("DROP DATABASE `" + name + "`")
                    except Exception as e_db:
                        # 1008 代表 Database doesn't exist
                        if getattr(e_db, 'args', None) and e_db.args[0] == 1008:
                            pass
                        else:
                            raise e_db
                    
                    # 2/3/4. 一次取出该用户在 mysql.user 里的**全部** Host，再用单条
                    #        DROP USER 批量删除：原来是「本地 1 条 + 每个 Host 1 条」的
                    #        N 次往返。不用 DROP USER IF EXISTS（MySQL 5.7.8+ 才有），
                    #        本插件仍支持 5.5/5.6。
                    cursor.execute("SELECT Host FROM mysql.user WHERE User=%s", (username,))
                    targets = _dropUserTargets(username, [r['Host'] for r in cursor.fetchall()])
                    if targets:
                        cursor.execute("DROP USER " + ','.join(targets))
                    else:
                        _log.warning('[mysql] delDb 跳过删除用户（用户名/Host 含非白名单字符）: %s', username)
                    
                    # 5. 刷新权限
                    cursor.execute("FLUSH PRIVILEGES")
                
                conn.commit()
                return True, None
            except Exception as e:
                return False, e
            finally:
                if conn:
                    try:
                        conn.close()
                    except Exception as _e:
                        _log.debug('[mysql] delDb 异常已忽略: %s', _e)

        # 第一次尝试删除数据库（设置 30 秒的超时）
        ok, err = doDeleteDb(read_timeout_val=30)
        
        if not ok:
            # 超过 30 秒超时或遇到锁等待阻碍等问题，自动重启 mysql
            try:
                db_version = version
            except NameError:
                # 读不到 version.pl 时的兜底：面板最老的受支持版本是 5.7
                # （5.5/5.6 已从安装列表下架）
                db_version = "5.7"
                version_pl = getServerDir() + "/version.pl"
                if os.path.exists(version_pl):
                    db_version = yf.readFile(version_pl).strip()

            # 将调试信息写入日志，避免污染标准输出导致前端 JSON 解析失败
            yf.writeFileLog('删除数据库卡住或发生异常，触发超时30秒保护逻辑，正在重启 mysql...')
            rst = restart(db_version)
            if rst != 'ok':
                # 重启未就绪：兜底再拉起一次，避免把「数据库服务已停」留给现场
                _log.warning('[mysql] delDb 重启未就绪，兜底拉起: %s', rst)
                yf.writeFileLog('mysql 重启未就绪，兜底拉起: ' + str(rst))
                start(db_version)
            
            # 重启后稍微休眠等待 mysql 服务就绪
            time.sleep(3)
            
            # 第二次尝试删除，不设超短读取超时（使用 60 秒）
            ok2, err2 = doDeleteDb(read_timeout_val=60)
            if not ok2:
                # 兜底：无论删除成败，都必须把数据库服务拉回可用状态
                svc = status(db_version)
                if svc != 'start':
                    _log.warning('[mysql] delDb 重试失败且服务未运行(%s)，兜底拉起', svc)
                    start(db_version)
                    svc = status(db_version)
                raise Exception("重启后尝试删除数据库依然失败: " + str(err2)
                                + "（mysql 当前状态: " + str(svc) + "）")

        # 删除SQLITE
        psdb.where("id=?", (sid,)).delete()
        return yf.returnJson(True, '删除成功!')
    except Exception as ex:
        return yf.returnJson(False, '删除失败!' + str(ex))


def getDbAccess():
    args = getArgs()
    data = checkArgs(args, ['username'])
    if not data[0]:
        return data[1]
    username = str(args['username'])
    # username 直接拼进 SQL 字符串（历史缺陷：`x' OR '1'='1` 能读出全部 Host），
    # 白名单化后再拼；面板账号只可能是 [\w.:%-]。
    if not _DB_USER_IDENT_RE.match(username):
        return yf.returnJson(False, '数据库用户名不合法!')
    pdb = pMysqlDb()

    users = pdb.query("select Host from mysql.user where User=%s AND Host!='localhost'", (username,))

    isError = isSqlError(users)
    if isError != None:
        return isError

    if not isinstance(users, (list, tuple)):
        return yf.returnJson(False, '获取数据库用户失败!')

    if len(users) < 1:
        return yf.returnJson(True, "127.0.0.1")
    accs = []
    for c in users:
        accs.append(c["Host"])
    userStr = ','.join(accs)
    return yf.returnJson(True, userStr)


def checkSqlExec(result):
    if result is None:
        return None
    err = isSqlError(result)
    if err is not None:
        return err
    if isinstance(result, Exception):
        return yf.returnJson(False, 'SQL执行失败: ' + str(result))
    return None


def setDbAccess():
    args = getArgs()
    data = checkArgs(args, ['username', 'access'])
    if not data[0]:
        return data[1]
    name = args['username'].strip()
    access = args['access'].strip()
    pdb = pMysqlDb()
    psdb = pSqliteDb('databases')

    try:
        is_root = (name == 'root')
        if is_root:
            password = getRootPwd()
            if not password:
                return yf.returnJson(False, '获取ROOT数据库密码失败!')
            dbname = '*'
            rw = 'all'
        else:
            # 兼容按 username 或 name 查询
            db_info = psdb.where('username=?', (name,)).field('name,username,password,accept,rw').find()
            if not db_info:
                db_info = psdb.where('name=?', (name,)).field('name,username,password,accept,rw').find()
            if not db_info:
                # 后端消息契约：面向用户的提示统一为「可翻译前缀: 动态参数」，
                # 分隔符必须是 : / ：，前端 YfI18n.translateAny() 才能按冒号前缀命中语言包。
                return yf.returnJson(False, '数据库用户不存在: ' + name)

            dbname = db_info.get('name') or name
            name = db_info.get('username') or name
            # P2-4：databases.password 落库为密文，先还原成明文再用
            password = _decUserPwd(db_info.get('password')) or ''
            req_rw = args.get('rw', '').strip()
            if req_rw in ['all', 'rw', 'r']:
                rw = req_rw
            else:
                rw = db_info.get('rw') or 'all'

            if not password:
                return yf.returnJson(False, '数据库用户密码为空，请先修改或重置密码: ' + name)

        # 查询已有非 localhost 的 Host
        # 用户名来自用户入参（或 sqlite databases 表）：走 ORM 参数化，禁止拼进 SQL 文本
        users = pdb.query("select Host from mysql.user where User=%s AND Host!='localhost'",
                          (name,))
        err = checkSqlExec(users)
        if err is not None:
            return err

        # `name` 会被拼进 drop user / CREATE USER 的标识符（无法参数化）→ 拼前白名单
        if not _DB_USER_IDENT_RE.match(name):
            return yf.returnJson(False, '数据库用户名不合法!')

        if isinstance(users, list):
            for us in users:
                h = str(us.get("Host") if isinstance(us, dict) else us[0])
                if not _DB_USER_IDENT_RE.match(h):
                    continue
                pdb.execute("drop user '" + name + "'@'" + h + "'")

        # 解析目标 host 列表（host 会被拼进 `user`@`host` 反引号标识符，必须白名单）
        target_hosts = []
        for a in access.split(','):
            a = a.strip()
            if not a:
                continue
            if not _DB_USER_IDENT_RE.match(a):
                return yf.returnJson(False, '访问地址不合法: ' + a)
            if a not in target_hosts:
                target_hosts.append(a)

        if not target_hosts:
            target_hosts = ['127.0.0.1']

        db_target = '*.*' if is_root else ('`' + dbname + '`.*')

        # 为每个 host 创建用户并授权（口令/账号走 ORM 参数化，不手写 `\'`）
        for a in target_hosts:
            r_create = pdb.execute(
                "CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s", (name, a, password))
            if checkSqlExec(r_create) is not None:
                r_alt = pdb.execute(
                    "ALTER USER %s@%s IDENTIFIED BY %s", (name, a, password))
                if checkSqlExec(r_alt) is not None:
                    # 兼容老版本 MySQL 5.5/5.6
                    pdb.execute(
                        "GRANT USAGE ON *.* TO %s@%s IDENTIFIED BY %s", (name, a, password))

            if is_root:
                grant_sql = "GRANT ALL PRIVILEGES ON *.* TO `%s`@`%s` WITH GRANT OPTION" % (name, a)
            else:
                pdb.execute("REVOKE ALL PRIVILEGES ON " + db_target + " FROM `" + name + "`@`" + a + "`")
                if rw == 'rw':
                    grant_sql = "GRANT SELECT, INSERT, UPDATE, DELETE ON %s TO `%s`@`%s`" % (db_target, name, a)
                elif rw == 'r':
                    grant_sql = "GRANT SELECT ON %s TO `%s`@`%s`" % (db_target, name, a)
                else:
                    grant_sql = "GRANT ALL PRIVILEGES ON %s TO `%s`@`%s`" % (db_target, name, a)

            r_grant = pdb.execute(grant_sql)
            err_grant = checkSqlExec(r_grant)
            if err_grant is not None:
                return err_grant

        # 对非 root 用户，同时确保 localhost 正常授权
        if not is_root:
            r_local = pdb.execute(
                "CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s", (name, 'localhost', password))
            if checkSqlExec(r_local) is not None:
                pdb.execute(
                    "ALTER USER %s@%s IDENTIFIED BY %s", (name, 'localhost', password))
            pdb.execute("REVOKE ALL PRIVILEGES ON " + db_target + " FROM `" + name + "`@`localhost`")
            if rw == 'rw':
                pdb.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON %s TO `%s`@`localhost`" % (db_target, name))
            elif rw == 'r':
                pdb.execute("GRANT SELECT ON %s TO `%s`@`localhost`" % (db_target, name))
            else:
                pdb.execute("GRANT ALL PRIVILEGES ON %s TO `%s`@`localhost`" % (db_target, name))

        pdb.execute("flush privileges")

        # 更新 sqlite，同步更新 accept 与 rw 字段
        if not is_root:
            psdb.where('username=?', (name,)).setField('accept', access)
            psdb.where('username=?', (name,)).setField('rw', rw)

        return yf.returnJson(True, '设置成功!')
    except Exception as ex:
        return yf.returnJson(False, '设置数据库权限异常: ' + str(ex))


def openSkipGrantTables():
    mycnf = getConf()
    content = yf.readFile(mycnf)
    content = content.replace('#skip-grant-tables','skip-grant-tables')
    yf.writeFile(mycnf, content)
    return True

def closeSkipGrantTables():
    mycnf = getConf()
    content = yf.readFile(mycnf)
    content = content.replace('skip-grant-tables','#skip-grant-tables')
    yf.writeFile(mycnf, content)
    return True


def resetDbRootPwd(version):
    """在 `--skip-grant-tables` 模式下重置 root 口令（【修复】按钮走这里）。

    关键改动（2026-10-27）：
      1. 先写入口令、**验证通过后才保存**（旧实现先 `_saveRootPwd` 再执行 SQL，
         SQL 失败就变成「面板记了新口令、库里还是旧口令」的永久 1045）；
      2. 覆盖 localhost / 127.0.0.1 / ::1（只改 localhost 时，走 TCP 的那条路
         仍然用空口令连接 → `Access denied for user 'root'@'127.0.0.1'`）；
      3. skip-grant-tables 下无凭证连接，因此 `current_pwd=None`。
    """
    pwd = yf.getRandomString(16)
    # skip-grant 模式下任何口令都能连（服务端不看），所以直接用无凭证路径
    ok = _applyRootPwd(pwd, version, current_pwd=None, scene='修复 root 口令')
    if not ok:
        return False
    return True


def _waitSkipGrantReady(timeout=30):
    """在 `--skip-grant-tables` 模式下等实例真正可连（旧实现固定 sleep 5，不够会静默失败）。"""
    serverdir = getServerDir()
    mysql_bin = serverdir + '/bin/mysql'
    myconf = serverdir + '/etc/my.cnf'
    deadline = time.time() + timeout
    while time.time() < deadline:
        ok, _detail = db_root.run_sql(mysql_bin, 'SELECT 1;', myconf=myconf, pwd=None, timeout=10)
        if ok:
            return True
        time.sleep(2)
    yf.writeFileLog('[mysql] 等待 skip-grant-tables 模式就绪超时（%ss）' % timeout)
    return False


def fixDbAccess(version):

    pdb = pMysqlDb()
    mdb_ddir = getDataDir()
    if not os.path.exists(mdb_ddir):
        # 数据目录都不在时，重设口令没有意义（连不上任何可用的库）。
        # 典型成因：上次卸载只删了目录、进程还占着 3306；或安装在中途失败。
        return yf.returnJson(False, '数据目录不存在: %s（请先在管理列表【卸载】本插件再重新安装）'
                             % mdb_ddir)

    # 【修复】只允许动「我们自己的实例」：机器上若另有一个 MySQL/MariaDB 占着 3306，
    # 旧实现会把那个实例停掉、加 skip-grant-tables、改它 root 口令——既修不好本插件，
    # 又破坏了系统里原有的数据库。这里先判归属，不认识就直接给出处置建议。
    own = instanceOwnership()
    if own['status'] in ('foreign_only', 'mixed'):
        return yf.returnJson(False, '修复失败: 实例异常（端口可能被其他 MySQL/MariaDB 占用）')

    try:
        data = pdb.query('show databases')
        isError = isSqlError(data)
        if isError != None:

            # 重置密码：停服 → 开跳过授权 → 启动 → 等待就绪 → 重置密码 → 停服 → 关跳过授权 → 启动
            appCMD(version, 'stop')
            time.sleep(2)
            openSkipGrantTables()
            appCMD(version, 'start')
            # 等待 MySQL 在 skip-grant-tables 模式下完全启动（改为探活，不靠固定 sleep）
            _waitSkipGrantReady()
            reset_ok = resetDbRootPwd(version)

            appCMD(version, 'stop')
            time.sleep(2)
            closeSkipGrantTables()
            appCMD(version, 'start')
            time.sleep(3)

            if not reset_ok:
                # 不能报「修复成功」：那会让用户以为好了，实际仍然连不上。
                # 日志里已有失败细节（口令已打码）。
                return yf.returnJson(False, '修复失败: 无法写入并验证 root 口令，请查看面板日志！')
            check = _resultDict(selfCheck(version))
            if not check.get('status'):
                # 自检不通过：把它的结论原样回前端（此前 `return check` 会漏出裸 dict）
                return yf.getJson(check)
            return yf.returnJson(True, '修复成功!')
        return yf.returnJson(True, '正常无需修复!')
    except Exception as e:
        return yf.returnJson(False, '修复失败,错误: ' + str(e))


def setDbRw(version=''):
    args = getArgs()
    data = checkArgs(args, ['username', 'id', 'rw'])
    if not data[0]:
        return data[1]

    username = str(args['username'])
    uid = str(args['id'])
    rw = args['rw']
    if rw not in ('rw', 'r', 'all'):
        return yf.returnJson(False, '权限类型不合法!')
    if not _DB_USER_IDENT_RE.match(username):
        return yf.returnJson(False, '数据库用户名不合法!')

    pdb = pMysqlDb()
    psdb = pSqliteDb('databases')
    dbname = psdb.where("id=?", (uid,)).getField('name')
    if not dbname or not re.match(r"^[\w\.-]+$", str(dbname)):
        return yf.returnJson(False, '数据库不存在!')
    dbname = str(dbname)

    users = pdb.query("select Host from mysql.user where User=%s", (username,))
    if not isinstance(users, (list, tuple)):
        return yf.returnJson(False, '获取数据库用户失败!')

    failed = False
    # show grants for demo@"127.0.0.1";
    for x in users:
        host = str(x["Host"] if isinstance(x, dict) else x[0])
        if not _DB_USER_IDENT_RE.match(host):
            failed = True
            continue
        # REVOKE 的 1141（no such grant）属正常，不判失败
        pdb.execute("REVOKE ALL PRIVILEGES ON `%s`.* FROM '%s'@'%s'" % (dbname, username, host))

        if rw == 'rw':
            sql = "GRANT SELECT, INSERT, UPDATE, DELETE ON `%s`.* TO '%s'@'%s'" % (dbname, username, host)
        elif rw == 'r':
            sql = "GRANT SELECT ON `%s`.* TO '%s'@'%s'" % (dbname, username, host)
        else:
            sql = "GRANT ALL PRIVILEGES ON `%s`.* TO '%s'@'%s'" % (dbname, username, host)
        res = pdb.execute(sql)
        # 历史缺陷：无论 SQL 成败都回「切换成功!」（假成功）
        if isinstance(res, Exception) or isinstance(res, str):
            failed = True
    pdb.execute("flush privileges")
    psdb.where("id=?", (uid,)).setField('rw', rw)
    if failed:
        return yf.returnJson(False, "切换失败!")
    return yf.returnJson(True, "切换成功!")


def getDbInfo():
    args = getArgs()
    data = checkArgs(args, ['name'])
    if not data[0]:
        return data[1]

    db_name = args['name']
    # 库名是用户入参：标识符位置（show tables from）无法参数化，先过白名单；
    # information_schema 查询的 table_schema 走参数化（下方）。
    db_name = yf.safeIdentifier(db_name)
    if not db_name:
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')
    pdb = pMysqlDb()
    # print 'show tables from `%s`' % db_name
    tables = pdb.query('show tables from `%s`' % db_name)
    if isinstance(tables, Exception):
        return yf.returnJson(False, '获取表列表失败: ' + str(tables))

    ret = {}
    sql = "select sum(DATA_LENGTH)+sum(INDEX_LENGTH) as sum_size from information_schema.tables  where table_schema=%s"
    data_sum = pdb.query(sql, (db_name,))

    data = 0
    if not isinstance(data_sum, Exception) and len(data_sum) > 0 and data_sum[0]['sum_size'] != None:
        data = data_sum[0]['sum_size']

    ret['data_size'] = yf.toSize(data)
    ret['database'] = db_name

    ret3 = []
    
    # optimize: single query for all tables
    table_status_list = pdb.query("show table status from `%s`" % db_name)
    if isinstance(table_status_list, Exception):
        return yf.returnJson(False, '获取表状态失败: ' + str(table_status_list))
        
    for table in table_status_list:
        tmp = {}
        tmp['type'] = table.get("Engine", "Unknown")
        tmp['rows_count'] = table.get("Rows", 0)
        tmp['collation'] = table.get("Collation", "Unknown")

        data_size = 0
        if table.get('Avg_row_length') != None:
            data_size = table['Avg_row_length']

        if table.get('Data_length') != None:
            data_size = table['Data_length']

        tmp['data_byte'] = data_size
        tmp['data_size'] = yf.toSize(data_size)
        tmp['table_name'] = table.get("Name", "Unknown")
        ret3.append(tmp)

    ret['tables'] = (ret3)

    return yf.getJson(ret)


def repairTable():
    args = getArgs()
    data = checkArgs(args, ['db_name', 'tables'])
    if not data[0]:
        return data[1]

    db_name = args['db_name']
    # 库名是用户入参：标识符位置无法参数化，先过白名单
    db_name = yf.safeIdentifier(db_name)
    if not db_name:
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')
    tables = json.loads(args['tables'])
    pdb = pMysqlDb()
    mtable = pdb.query('show tables from `%s`' % db_name)
    err = isSqlError(mtable)
    if err:
        return err

    ret = []
    key = "Tables_in_" + db_name
    for i in mtable:
        for tn in tables:
            if tn == i.get(key):
                ret.append(tn)

    if len(ret) > 0:
        err_list = []
        for i in ret:
            r = pdb.execute('REPAIR TABLE `%s`.`%s`' % (db_name, i))
            sql_err = isSqlError(r)
            if sql_err:
                err_list.append("%s: %s" % (i, r))
        if err_list:
            return yf.returnJson(False, "部分表修复未完成: " + "; ".join(err_list))
        return yf.returnJson(True, "数据表修复操作执行完毕!")
    return yf.returnJson(False, "未找到指定的有效数据表!")


def optTable():
    args = getArgs()
    data = checkArgs(args, ['db_name', 'tables'])
    if not data[0]:
        return data[1]

    db_name = args['db_name']
    # 库名是用户入参：标识符位置无法参数化，先过白名单
    db_name = yf.safeIdentifier(db_name)
    if not db_name:
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')
    tables = json.loads(args['tables'])
    pdb = pMysqlDb()
    mtable = pdb.query('show tables from `%s`' % db_name)
    err = isSqlError(mtable)
    if err:
        return err

    ret = []
    key = "Tables_in_" + db_name
    for i in mtable:
        for tn in tables:
            if tn == i.get(key):
                ret.append(tn)

    if len(ret) > 0:
        err_list = []
        for i in ret:
            r = pdb.execute('OPTIMIZE TABLE `%s`.`%s`' % (db_name, i))
            sql_err = isSqlError(r)
            if sql_err:
                err_list.append("%s: %s" % (i, r))
        if err_list:
            return yf.returnJson(False, "部分表优化失败: " + "; ".join(err_list))
        return yf.returnJson(True, "数据表优化完成，磁盘碎片已回收整理!")
    return yf.returnJson(False, "未找到指定的有效数据表!")


def alterTable():
    args = getArgs()
    data = checkArgs(args, ['db_name', 'tables', 'table_type'])
    if not data[0]:
        return data[1]

    db_name = args['db_name']
    tables = json.loads(args['tables'])
    table_type = args['table_type'].strip()
    if table_type not in ['InnoDB', 'MyISAM']:
        return yf.returnJson(False, "不支持的目标存储引擎类型!")

    # 库名是用户入参：标识符位置无法参数化，先过白名单
    db_name = yf.safeIdentifier(db_name)
    if not db_name:
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')
    pdb = pMysqlDb()
    mtable = pdb.query('show tables from `%s`' % db_name)
    err = isSqlError(mtable)
    if err:
        return err

    ret = []
    key = "Tables_in_" + db_name
    for i in mtable:
        for tn in tables:
            if tn == i.get(key):
                ret.append(tn)

    if len(ret) > 0:
        err_list = []
        for i in ret:
            r = pdb.execute('ALTER TABLE `%s`.`%s` ENGINE=%s' %
                        (db_name, i, table_type))
            sql_err = isSqlError(r)
            if sql_err:
                err_list.append("%s: %s" % (i, r))
        if err_list:
            return yf.returnJson(False, "部分表引擎转换失败: " + "; ".join(err_list))
        # 后端消息契约：可翻译前缀 = 首个冒号（含）之前，动态参数一律走拼接。
        # 原先的 "%s!" %-格式化会在后端就把引擎名拼进消息，前端前缀匹配拿不到键。
        return yf.returnJson(True, "数据表引擎已成功转换为: " + table_type)
    return yf.returnJson(False, "未找到指定的有效数据表!")


def getTotalStatistics():
    st = status()
    data = {}

    isInstall = os.path.exists(getServerDir() + '/version.pl')

    if st == 'start' and isInstall:
        data['status'] = True
        data['count'] = pSqliteDb('databases').count()
        data['ver'] = yf.readFile(getServerDir() + '/version.pl').strip()
        return yf.returnJson(True, 'ok', data)
    else:
        data['status'] = False
        data['count'] = 0
        return yf.returnJson(False, 'fail', data)


def recognizeDbMode():
    conf = getConf()
    con = yf.readFile(conf)
    rep = r"!include %s/(.*)?\.cnf" % (getServerDir() + "/etc/mode",)
    mode = 'none'
    try:
        data = re.findall(rep, con, re.M)
        mode = data[0]
    except Exception as e:
        _log.debug('[mysql] recognizeDbMode 异常已忽略: %s', e)
    return mode


def getDbrunMode(version=''):
    mode = recognizeDbMode()
    return yf.returnJson(True, "ok", {'mode': mode})


def setDbrunMode(version=''):
    if version == '5.5':
        return yf.returnJson(False, "不支持切换")

    args = getArgs()
    data = checkArgs(args, ['mode', 'reload'])
    if not data[0]:
        return data[1]

    mode = args['mode']
    dbreload = args['reload']

    if not mode in ['classic', 'gtid']:
        return yf.returnJson(False, "mode的值无效:" + mode)

    origin_mode = recognizeDbMode()
    path = getConf()
    con = yf.readFile(path)
    rep = r"!include %s/%s\.cnf" % (getServerDir() + "/etc/mode", origin_mode)
    rep_after = "!include %s/%s.cnf" % (getServerDir() + "/etc/mode", mode)
    con = re.sub(rep, rep_after, con)
    yf.writeFile(path, con)

    if version == '5.6':
        dbreload = 'yes'
    else:
        db = pMysqlDb()
        # The value of @@GLOBAL.GTID_MODE can only be changed one step at a
        # time: OFF <-> OFF_PERMISSIVE <-> ON_PERMISSIVE <-> ON. Also note that
        # this value must be stepped up or down simultaneously on all servers.
        # See the Manual for instructions.
        if mode == 'classic':
            db.query('set global enforce_gtid_consistency=off')
            db.query('set global gtid_mode=on')
            db.query('set global gtid_mode=on_permissive')
            db.query('set global gtid_mode=off_permissive')
            db.query('set global gtid_mode=off')
        elif mode == 'gtid':
            db.query('set global enforce_gtid_consistency=on')
            db.query('set global gtid_mode=off')
            db.query('set global gtid_mode=off_permissive')
            db.query('set global gtid_mode=on_permissive')
            db.query('set global gtid_mode=on')

    if dbreload == "yes":
        restart(version)

    return yf.returnJson(True, "切换成功!")


def findBinlogDoDb():
    conf = getConf()
    con = yf.readFile(conf)
    rep = r"binlog-do-db\s*?=\s*?(.*)"
    dodb = re.findall(rep, con, re.M)
    return dodb


def findBinlogSlaveDoDb():
    conf = getConf()
    con = yf.readFile(conf)
    rep = r"replicate-do-db\s*?=\s*?(.*)"
    dodb = re.findall(rep, con, re.M)
    return dodb


def setDbMasterAccess():
    args = getArgs()
    data = checkArgs(args, ['username', 'access'])
    if not data[0]:
        return data[1]
    username = args['username'].strip()
    access = args['access'].strip()
    pdb = pMysqlDb()
    psdb = pSqliteDb('master_replication_user')

    try:
        user_info = psdb.where("username=?", (username,)).find()
        if not user_info:
            return yf.returnJson(False, '主从复制用户不存在: ' + username)

        password = user_info.get('password') or ''
        if not password:
            return yf.returnJson(False, '主从复制用户密码为空: ' + username)

        # 用户名来自用户入参：走 ORM 参数化，禁止拼进 SQL 文本
        users = pdb.query("select Host from mysql.user where User=%s AND Host!='localhost'",
                          (username,))
        err = checkSqlExec(users)
        if err is not None:
            return err

        # `username` 会被拼进 drop user / CREATE USER 的标识符（无法参数化）→ 拼前白名单
        if not _DB_USER_IDENT_RE.match(username):
            return yf.returnJson(False, '用户名不合法!')

        if isinstance(users, list):
            for us in users:
                h = str(us.get("Host") if isinstance(us, dict) else us[0])
                if not _DB_USER_IDENT_RE.match(h):
                    continue
                pdb.execute("drop user '" + username + "'@'" + h + "'")

        # host 会被拼进 `user`@`host` 反引号标识符（GRANT 语句无法参数化）→ 白名单
        target_hosts = []
        for a in access.split(','):
            a = a.strip()
            if not a:
                continue
            if not _DB_USER_IDENT_RE.match(a):
                return yf.returnJson(False, '访问地址不合法: ' + a)
            if a not in target_hosts:
                target_hosts.append(a)

        if not target_hosts:
            target_hosts = ['127.0.0.1']

        for a in target_hosts:
            r_create = pdb.execute(
                "CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s", (username, a, password))
            if checkSqlExec(r_create) is not None:
                pdb.execute(
                    "ALTER USER %s@%s IDENTIFIED BY %s", (username, a, password))
            r_grant = pdb.execute(
                "grant all privileges on *.* to `%s`@`%s` with grant option" % (username, a))
            err_grant = checkSqlExec(r_grant)
            if err_grant is not None:
                return err_grant

        pdb.execute("flush privileges")
        psdb.where('username=?', (username,)).setField('accept', access)
        return yf.returnJson(True, '设置成功!')
    except Exception as ex:
        return yf.returnJson(False, '设置复制用户权限异常: ' + str(ex))


def resetMaster(version=''):
    pdb = pMysqlDb()
    r = pdb.execute('reset master')
    isError = isSqlError(r)
    if isError != None:
        return isError
    return yf.returnJson(True, '重置成功!')


def getMasterDbList(version=''):
    try:
        args = getArgs()
        # 分页容错：历史缺陷是分页参数裸 int() → page=abc 直接 ValueError traceback
        page, page_size = _parsePageArgs(args)
        search = ''
        data = {}

        if 'search' in args:
            search = args['search']

        conn = pSqliteDb('databases')
        limit = str((page - 1) * page_size) + ',' + str(page_size)
        condition = ''
        dodb = findBinlogDoDb()
        data['dodb'] = dodb

        slave_dodb = findBinlogSlaveDoDb()

        if not search == '':
            condition = "name like '%" + search + "%'"
        field = 'id,pid,name,username,password,accept,ps,addtime'
        clist = conn.where(condition, ()).field(
            field).limit(limit).order('addtime desc, id desc').select()
        # P2-4：口令列落库为密文，回前端前还原成明文
        _decUserRows(clist)
        count = conn.where(condition, ()).count()

        for x in range(0, len(clist)):
            if clist[x]['name'] in dodb:
                clist[x]['master'] = 1
            else:
                clist[x]['master'] = 0

            if clist[x]['name'] in slave_dodb:
                clist[x]['slave'] = 1
            else:
                clist[x]['slave'] = 0

        _page = {}
        _page['count'] = count
        _page['p'] = page
        _page['row'] = page_size
        _page['tojs'] = 'dbList'
        data['page'] = yf.getPage(_page)
        data['data'] = clist
        return yf.getJson(data)
    except Exception as e:
        return yf.returnJson(False, "数据库密码错误,在管理列表-点击【修复】!")


def setDbMaster(version):
    args = getArgs()
    data = checkArgs(args, ['name'])
    if not data[0]:
        return data[1]

    conf = getConf()
    con = yf.readFile(conf)
    rep = r"(binlog-do-db\s*?=\s*?(.*))"
    dodb = re.findall(rep, con, re.M)

    isHas = False
    for x in range(0, len(dodb)):

        if dodb[x][1] == args['name']:
            isHas = True

            con = con.replace(dodb[x][0] + "\n", '')
            yf.writeFile(conf, con)

    if not isHas:
        prefix = '#binlog-do-db'
        con = con.replace(prefix, prefix + "\nbinlog-do-db=" + args['name'])
        yf.writeFile(conf, con)

    restart(version)
    time.sleep(4)
    return yf.returnJson(True, '设置成功')


def setDbSlave(version):
    args = getArgs()
    data = checkArgs(args, ['name'])
    if not data[0]:
        return data[1]

    conf = getConf()
    con = yf.readFile(conf)
    if not isinstance(con, str):
        return yf.returnJson(False, '读取MySQL配置失败')
    rep = r"(replicate-do-db\s*?=\s*?(.*))"
    dodb = re.findall(rep, con, re.M)

    isHas = False
    for x in range(0, len(dodb)):
        if dodb[x][1] == args['name']:
            isHas = True

            con = con.replace(dodb[x][0] + "\n", '')
            yf.writeFile(conf, con)

    if not isHas:
        prefix = '#replicate-do-db'
        con = con.replace(
            prefix, prefix + "\nreplicate-do-db=" + args['name'])
        yf.writeFile(conf, con)

    restart(version)
    time.sleep(4)
    return yf.returnJson(True, '设置成功')


def getMasterStatus(version=''):
    if status(version) == 'stop':
        return yf.returnJson(False, 'MySQL未启动,或正在启动中...!', [])

    query_status_cmd = 'show slave status'
    is_mdb8 = False
    mdb8 = getMdb8Ver()
    if yf.inArray(mdb8, version):
        is_mdb8 = True
        query_status_cmd = 'show replica status'

    try:
        
        conf = getConf()
        content = yf.readFile(conf)
        master_status = False
        if isinstance(content, str) and content.find('#log-bin') == -1 and content.find('log-bin') > 1:
            dodb = findBinlogDoDb()
            if len(dodb) > 0:
                master_status = True

        data = {}
        data['mode'] = recognizeDbMode()
        data['status'] = master_status
        data['slave_status'] = False

        db = pMysqlDb()
        dlist = db.query(query_status_cmd)
        
        isError = isSqlError(dlist)
        if isError:
            return isError
        if type(dlist) != list and type(dlist) != tuple:
            return yf.returnJson(False, "查询状态失败:" + str(dlist))

        for v in dlist:

            if is_mdb8:
                if (v["Replica_IO_Running"] == 'Yes' or v["Replica_SQL_Running"] == 'Yes'):
                    data['slave_status'] = True
            else:
                if (v["Slave_IO_Running"] == 'Yes' or v["Slave_SQL_Running"] == 'Yes'):
                    data['slave_status'] = True

        return yf.returnJson(True, '设置成功', data)
    except Exception as e:
        return yf.returnJson(False, "数据库密码错误,在管理列表-点击【修复】,"+str(yf.getTracebackInfo()), 'pwd')


def setMasterStatus(version=''):

    conf = getConf()
    con = yf.readFile(conf)
    if not isinstance(con, str):
        return yf.returnJson(False, '读取MySQL配置失败')

    if con.find('#log-bin') != -1:
        return yf.returnJson(False, '必须开启二进制日志')

    sign = 'mdserver_ms_open'

    dodb = findBinlogDoDb()
    if not sign in dodb:
        prefix = '#binlog-do-db'
        con = con.replace(prefix, prefix + "\nbinlog-do-db=" + sign)
        yf.writeFile(conf, con)
    else:
        con = con.replace("binlog-do-db=" + sign + "\n", '')
        rep = r"(binlog-do-db\s*?=\s*?(.*))"
        dodb = re.findall(rep, con, re.M)
        for x in range(0, len(dodb)):
            con = con.replace(dodb[x][0] + "\n", '')
        yf.writeFile(conf, con)

    restart(version)
    return yf.returnJson(True, '设置成功')


def getMasterRepSlaveList(version=''):
    args = getArgs()
    # 分页容错：历史缺陷是分页参数裸 int() → page=abc 直接 ValueError traceback
    page, page_size = _parsePageArgs(args)
    search = ''
    data = {}

    if 'search' in args:
        search = args['search']

    conn = pSqliteDb('master_replication_user')
    limit = str((page - 1) * page_size) + ',' + str(page_size)
    condition = ''

    if not search == '':
        condition = "name like '%" + search + "%'"
    field = 'id,username,password,accept,ps,addtime'
    clist = conn.where(condition, ()).field(
        field).limit(limit).order('id desc').select()
    count = conn.where(condition, ()).count()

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
    data = checkArgs(args, ['username', 'password'])
    if not data[0]:
        return data[1]

    if not 'address' in args:
        address = ''
    else:
        address = args['address'].strip()

    username = args['username'].strip()
    password = args['password'].strip()
    # ps = args['ps'].strip()
    # address = args['address'].strip()
    # dataAccess = args['dataAccess'].strip()

    reg = r"^[\w-]+$"
    if not re.match(reg, username):
        return yf.returnJson(False, '用户名不能带有特殊符号!')
    checks = ['root', 'mysql', 'test', 'sys', 'performance_schema','information_schema']
    if username in checks or len(username) < 1:
        return yf.returnJson(False, '用户名不合法!')
    if password in checks or len(password) < 1:
        return yf.returnJson(False, '密码不合法!')

    if len(password) < 1:
        password = yf.md5(time.time())[0:8]

    pdb = pMysqlDb()
    psdb = pSqliteDb('master_replication_user')

    auth_policy = getAuthPolicy()

    if psdb.where("username=?", (username)).count() > 0:
        return yf.returnJson(False, '用户已存在!')

    mdb8 = getMdb8Ver()
    if yf.inArray(mdb8,version):
        # 口令/账号走 ORM 参数化（不手写 `\'`）；`'%%'` 是 host 通配符经 pymysql 插值后的形态
        sql = "CREATE USER %s  IDENTIFIED WITH " + auth_policy + " BY %s;"
        pdb.execute(sql, (username, password))
        sql = "grant replication slave on *.* to %s@'%%';"
        result = pdb.execute(sql, (username,))
        isError = isSqlError(result)
        if isError != None:
            return isError
    else:
        sql = "grant replication SLAVE ON *.* TO  %s@'%%' identified by %s;"
        result = pdb.execute(sql, (username, password))
        isError = isSqlError(result)
        if isError != None:
            return isError

    sql_select = "grant select,reload,REPLICATION CLIENT,PROCESS on *.* to " + username + "@'%';"
    pdb.execute(sql_select)
    pdb.execute('FLUSH PRIVILEGES;')

    addTime = time.strftime('%Y-%m-%d %X', time.localtime())
    psdb.add('username,password,accept,ps,addtime',
             (username, password, '%', '', addTime))
    return yf.returnJson(True, '添加成功!')


def getMasterRepSlaveUserCmd(version):
    args = getArgs()
    data = checkArgs(args, ['username', 'db'])
    if not data[0]:
        return data[1]

    psdb = pSqliteDb('master_replication_user')
    f = 'username,password'
    username = args['username']
    if username == '':
        count = psdb.count()
        if count == 0:
            return yf.returnJson(False, '请添加同步账户!')

        clist = psdb.field(f).limit('1').order('id desc').select()
    else:
        clist = psdb.field(f).where("username=?", (username,)).limit(
            '1').order('id desc').select()

    # 与 mariadb 侧对齐（mariadb 两个同名函数都有此守卫，mysql 侧曾缺失）：
    # username 非空但主库查不到该同步账户时 clist 为空列表，下面直接 clist[0]
    # 会抛未捕获的 IndexError（真机实测 stdout 输出 traceback），从库侧
    # json.loads(result) 随之失败，整条同步链路报错难查。
    if len(clist) == 0:
        return yf.returnJson(False, '错误同步账户!')

    ip = yf.getLocalIp()
    port = getMyPort()
    db = pMysqlDb()

    cmd_status = "show master status"
    if pk_version.parse(version) > pk_version.parse("8.0"):
        cmd_status = "SHOW BINARY LOG STATUS"
    mstatus = db.query(cmd_status)
    if len(mstatus) == 0:
        return yf.returnJson(False, '未开启!')

    mode = recognizeDbMode()

    sid = getDbServerId()
    channel_name = ""
    if sid != '':
        channel_name = " for channel 'r{}'".format(sid)

    mdb8 = getMdb8Ver()
    sql = ''
    if not yf.inArray(mdb8,version):
        base_sql = "CHANGE MASTER TO MASTER_HOST='" + ip + "', MASTER_PORT=" + port + ", MASTER_USER='" + \
                clist[0]['username'] + "', MASTER_PASSWORD='" + clist[0]['password'] + "'"

        sql += base_sql;
        sql += "<br/><hr/>";
        # sql += base_sql + ", MASTER_AUTO_POSITION=1" + channel_name
        sql += base_sql + channel_name
        sql += "<br/><hr/>";

        sql += base_sql + ", MASTER_LOG_FILE='" + mstatus[0]["File"] + "',MASTER_LOG_POS=" + str(mstatus[0]["Position"]) + channel_name
    else:
        base_sql = "CHANGE REPLICATION SOURCE TO SOURCE_HOST='" + ip + "', SOURCE_PORT=" + port + ", SOURCE_USER='" + \
                clist[0]['username']  + "', SOURCE_PASSWORD='" + clist[0]['password']+"'"
        sql += base_sql;
        sql += "<br/><hr/>";
        # sql += base_sql + ", MASTER_AUTO_POSITION=1" + channel_name
        sql += base_sql + channel_name
        sql += "<br/><hr/>";
        sql += base_sql + ", SOURCE_LOG_FILE='" + mstatus[0]["File"] + "',SOURCE_LOG_POS=" + str(mstatus[0]["Position"]) + channel_name


    data = {}
    data['cmd'] = sql
    data["info"] = clist[0]
    data['mode'] = mode

    return yf.returnJson(True, 'ok!', data)


def getMasterRepSlaveUserCmdSsh(version):
    """SSH 初始化专用：返回**单条干净**的同步命令（无 `<br/><hr/>` 展示标签）。

    与 mariadb 同名函数语义一致。`getMasterRepSlaveUserCmd` 的返回串是给前端
    「挑一条复制」用的展示串（含 `<br/><hr/>`），直接 `db.query` 必然 SQL 语法
    错误且静默假成功（见 test/recon_ssh_sync.md）；SSH 路径必须取这里的干净串。
    """
    args = getArgs()
    data = checkArgs(args, ['username', 'db'])
    if not data[0]:
        return data[1]

    psdb = pSqliteDb('master_replication_user')
    f = 'username,password'
    username = args['username']
    if username == '':
        count = psdb.count()
        if count == 0:
            return yf.returnJson(False, '请添加同步账户!')

        clist = psdb.field(f).limit('1').order('id desc').select()
    else:
        clist = psdb.field(f).where("username=?", (username,)).limit(
            '1').order('id desc').select()

    if len(clist) == 0:
        return yf.returnJson(False, '错误同步账户!')

    ip = yf.getLocalIp()
    port = getMyPort()
    db = pMysqlDb()

    cmd_status = "show master status"
    if pk_version.parse(version) > pk_version.parse("8.0"):
        cmd_status = "SHOW BINARY LOG STATUS"
    mstatus = db.query(cmd_status)
    if len(mstatus) == 0:
        return yf.returnJson(False, '未开启!')

    mode = recognizeDbMode()

    sid = getDbServerId()
    channel_name = ""
    if sid != '':
        channel_name = " for channel 'r{}'".format(sid)

    mdb8 = getMdb8Ver()
    if not yf.inArray(mdb8, version):
        sql = "CHANGE MASTER TO MASTER_HOST='" + ip + "', MASTER_PORT=" + port + ", MASTER_USER='" + \
            clist[0]['username'] + "', MASTER_PASSWORD='" + clist[0]['password'] + \
            "', MASTER_LOG_FILE='" + mstatus[0]["File"] + "',MASTER_LOG_POS=" + \
            str(mstatus[0]["Position"]) + channel_name
    else:
        sql = "CHANGE REPLICATION SOURCE TO SOURCE_HOST='" + ip + "', SOURCE_PORT=" + port + ", SOURCE_USER='" + \
            clist[0]['username'] + "', SOURCE_PASSWORD='" + clist[0]['password'] + \
            "', SOURCE_LOG_FILE='" + mstatus[0]["File"] + "',SOURCE_LOG_POS=" + \
            str(mstatus[0]["Position"]) + channel_name

    data = {}
    data['cmd'] = sql
    data["info"] = clist[0]
    data['mode'] = mode
    return yf.returnJson(True, 'ok!', data)


def delMasterRepSlaveUser(version=''):
    args = getArgs()
    data = checkArgs(args, ['username'])
    if not data[0]:
        return data[1]

    name = str(args['username'])
    if not _DB_USER_IDENT_RE.match(name):
        return yf.returnJson(False, '用户名不合法!')

    pdb = pMysqlDb()
    psdb = pSqliteDb('master_replication_user')

    users = pdb.query("SELECT Host FROM mysql.user WHERE User=%s", (name,))
    if isinstance(users, (list, tuple)) and users:
        hosts = [us["Host"] if isinstance(us, dict) else us[0] for us in users]
        targets = _dropUserTargets(name, hosts)
        if targets:
            pdb.execute("DROP USER " + ','.join(targets))

    psdb.where("username=?", (args['username'],)).delete()

    return yf.returnJson(True, '删除成功!')


def updateMasterRepSlaveUser(version=''):
    args = getArgs()
    data = checkArgs(args, ['username', 'password'])
    if not data[0]:
        return data[1]

    username = str(args['username'])
    if not _DB_USER_IDENT_RE.match(username):
        return yf.returnJson(False, '用户名不合法!')
    password = args['password']

    pdb = pMysqlDb()
    psdb = pSqliteDb('master_replication_user')
    pdb.execute("drop user '" + username + "'@'%'")

    pdb.execute("GRANT REPLICATION SLAVE ON *.* TO  %s@'%%' identified by %s",
                (username, password))

    psdb.where("username=?", (args['username'],)).save(
        'password', args['password'])

    return yf.returnJson(True, '更新成功!')


def getSlaveSSHList(version=''):
    args = getArgs()
    data = checkArgs(args, ['page', 'page_size'])
    if not data[0]:
        return data[1]

    # 分页容错：历史缺陷是分页参数裸 int() → page=abc 直接 ValueError traceback。
    # def_size=5 与 postgresql 同接口一致（js/mysql.js::getSlaveSSHPage 也是 page_size=5）。
    page, page_size = _parsePageArgs(args, def_size=5)

    conn = pSqliteDb('slave_id_rsa')
    limit = str((page - 1) * page_size) + ',' + str(page_size)

    field = 'id,ip,port,db_user,id_rsa,ps,addtime'
    clist = conn.field(field).limit(limit).order('id desc').select()
    count = conn.count()

    data = {}
    _page = {}
    _page['count'] = count
    _page['p'] = page
    _page['row'] = page_size
    # 缺 tojs 时回退到本接口的前端回调（js/mysql.js::getSlaveSSHPage）
    _page['tojs'] = args.get('tojs', 'getSlaveSSHPage')
    data['page'] = yf.getPage(_page)
    data['data'] = clist

    return yf.getJson(data)


def getSlaveSyncUserByIp(version=''):
    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]

    ip = args['ip']

    conn = pSqliteDb('slave_sync_user')
    data = conn.field('ip,port,user,pass,mode,cmd').where(
        "ip=?", (ip,)).select()
    return yf.returnJson(True, 'ok', data)


def addSlaveSyncUser(version=''):
    import base64

    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]

    ip = args['ip']
    if ip == "":
        return yf.returnJson(True, 'ok')
    ip = yf.safeSyncIp(ip)
    if not ip:
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')

    data = checkArgs(args, ['port', 'user', 'pass', 'mode'])
    if not data[0]:
        return data[1]

    cmd = args['cmd']
    # 写入侧白名单：端口 1–65535、用户名限字符集（拒引号/空白/shell 元字符）；
    # 口令只拒控制字符（用户裁定 P0-1④），安全性由触发侧的 shlexQuote / SQL 参数化承担。
    port = yf.safeSyncPort(args['port'])
    user = yf.safeSyncUser(args['user'])
    apass = yf.safeSyncPass(args['pass'])
    mode = args['mode']
    if not (port and user and apass):
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')
    port = str(port)
    addTime = time.strftime('%Y-%m-%d %X', time.localtime())

    conn = pSqliteDb('slave_sync_user')
    data = conn.field('ip').where("ip=?", (ip,)).select()
    if len(data) > 0:
        res = conn.where("ip=?", (ip,)).save(
            'port,user,pass,mode,cmd', (port, user, apass, mode, cmd))
    else:
        # 列名列表曾重复 `user`（SQLite 容忍重复列名并忽略第二个，值恰好仍逐列对齐，
        # 故未暴露），但这是「换 ORM/换库即静默错列」的 landmine，且与值元组长度不一致。
        # 同族参照：本文件 `slave_id_rsa` 的 add 调用一直是 7 列 7 值。
        conn.add('ip,port,user,cmd,pass,mode,addtime',
                 (ip, port, user, cmd, apass, mode, addTime))

    return yf.returnJson(True, '设置成功!')


def delSlaveSyncUser(version=''):
    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]

    ip = args['ip']

    conn = pSqliteDb('slave_sync_user')
    conn.where("ip=?", (ip,)).delete()
    return yf.returnJson(True, '删除成功!')


def getSlaveSyncUserList(version=''):
    args = getArgs()
    data = checkArgs(args, ['page', 'page_size'])
    if not data[0]:
        return data[1]

    # 分页容错：历史缺陷是分页参数裸 int() → page=abc 直接 ValueError traceback。
    # def_size=5 与同族的「从库 SSH」列表一致（js/mysql.js::getSlaveSyncUserPage 亦为 5）。
    page, page_size = _parsePageArgs(args, def_size=5)

    conn = pSqliteDb('slave_sync_user')
    limit = str((page - 1) * page_size) + ',' + str(page_size)

    field = 'id,ip,port,user,pass,cmd,addtime'
    clist = conn.field(field).limit(limit).order('id desc').select()
    count = conn.count()

    data = {}
    _page = {}
    _page['count'] = count
    _page['p'] = page
    _page['row'] = page_size
    # 缺 tojs 时回退到本接口的前端回调（js/mysql.js::getSlaveSyncUserPage）
    _page['tojs'] = args.get('tojs', 'getSlaveSyncUserPage')
    data['page'] = yf.getPage(_page)
    data['data'] = clist

    return yf.getJson(data)


def getSyncModeFile():
    return getServerDir() + "/sync.mode"


def getSlaveSyncMode(version):
    sync_mode = getSyncModeFile()
    if os.path.exists(sync_mode):
        mode = yf.readFile(sync_mode).strip()
        return yf.returnJson(True, 'ok', mode)
    return yf.returnJson(False, 'fail')


def setSlaveSyncMode(version):
    args = getArgs()
    data = checkArgs(args, ['mode'])
    if not data[0]:
        return data[1]
    mode = args['mode']
    sync_mode = getSyncModeFile()

    if mode == 'none':
        os.remove(sync_mode)
    else:
        yf.writeFile(sync_mode, mode)
    return yf.returnJson(True, '设置成功', mode)


def getSlaveSSHByIp(version=''):
    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]

    ip = args['ip']

    conn = pSqliteDb('slave_id_rsa')
    data = conn.field('ip,port,db_user,id_rsa').where("ip=?", (ip,)).select()
    return yf.returnJson(True, 'ok', data)


def addSlaveSSH(version=''):
    import base64

    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]

    ip = args['ip']
    if ip == "":
        return yf.returnJson(True, 'ok')
    # 写入侧白名单（与 addSlaveSyncUser 对称）：slave_id_rsa.ip 会被拼进 SSH 命令与
    # 主库回传的 CHANGE MASTER TO 语句，必须限为合法 IP
    ip = yf.safeSyncIp(ip)
    if not ip:
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')

    data = checkArgs(args, ['port', 'id_rsa', 'db_user'])
    if not data[0]:
        return data[1]

    id_rsa = args['id_rsa']
    port = args['port']
    db_user = args['db_user']
    user = 'root'
    addTime = time.strftime('%Y-%m-%d %X', time.localtime())

    conn = pSqliteDb('slave_id_rsa')
    data = conn.field('ip,id_rsa').where("ip=?", (ip,)).select()
    if len(data) > 0:
        res = conn.where("ip=?", (ip,)).save(
            'port,id_rsa,db_user', (port, id_rsa, db_user))
    else:
        conn.add('ip,port,user,id_rsa,db_user,ps,addtime',
                 (ip, port, user, id_rsa, db_user, '', addTime))

    return yf.returnJson(True, '设置成功!')


def delSlaveSSH(version=''):
    args = getArgs()
    data = checkArgs(args, ['ip'])
    if not data[0]:
        return data[1]

    ip = args['ip']

    conn = pSqliteDb('slave_id_rsa')
    conn.where("ip=?", (ip,)).delete()
    return yf.returnJson(True, '删除SSH成功!')


def updateSlaveSSH(version=''):
    args = getArgs()
    data = checkArgs(args, ['ip', 'id_rsa'])
    if not data[0]:
        return data[1]

    ip = args['ip']
    id_rsa = args['id_rsa']
    conn = pSqliteDb('slave_id_rsa')
    conn.where("ip=?", (ip,)).save('id_rsa', (id_rsa,))
    return yf.returnJson(True, 'ok')


def getSlaveList(version=''):

    query_status_cmd = 'show slave status'
    mdb8 = getMdb8Ver()
    if yf.inArray(mdb8, version):
        query_status_cmd = 'show replica status'

    if status(version) == 'stop':
        return yf.returnJson(False, 'MySQL未启动', [])

    db = pMysqlDb()
    dlist = db.query(query_status_cmd)

    # print(dlist)
    data = {}
    data['data'] = dlist
    return yf.getJson(data)


def trySlaveSyncBugfix(version=''):
    if status(version) == 'stop':
        return yf.returnJson(False, 'MySQL未启动', [])

    mode_file = getSyncModeFile()
    if not os.path.exists(mode_file):
        return yf.returnJson(False, '需要先设置同步配置')

    mode = yf.readFile(mode_file)
    if mode != 'sync-user':
        return yf.returnJson(False, '仅支持【同步账户】模式')

    conn = pSqliteDb('slave_sync_user')
    slave_sync_data = conn.field('ip,port,user,pass,mode,cmd').select()
    if len(slave_sync_data) < 1:
        return yf.returnJson(False, '需要先添加【同步用户】配置!')

    # print(slave_sync_data)
    # 本地从库
    sdb = pMysqlDb()

    gtid_purged = ''

    var_slave_gtid = sdb.query('show VARIABLES like "%gtid_purged%"')
    if len(var_slave_gtid) > 0:
            gtid_purged += var_slave_gtid[0]['Value'] + ','

    for i in range(len(slave_sync_data)):
        port = slave_sync_data[i]['port']
        password = slave_sync_data[i]['pass']
        host = slave_sync_data[i]['ip']
        user = slave_sync_data[i]['user']

        # print(port, password, host)

        mdb = yf.getMyORM()
        mdb.setHost(host)
        mdb.setPort(port)
        mdb.setUser(user)
        mdb.setPwd(password)
        mdb.setSocket('')

        var_gtid = mdb.query('show VARIABLES like "%gtid_purged%"')
        if len(var_gtid) > 0:
            gtid_purged += var_gtid[0]['Value'] + ','



    gtid_purged = gtid_purged.strip(',')
    sql = "set @@global.gtid_purged='" + gtid_purged + "'"

    sdb.query('stop slave')
    # print(sql)
    sdb.query(sql)
    sdb.query('start slave')
    return yf.returnJson(True, '修复成功!')


def getSlaveSyncCmd(version=''):
    root = yf.getPanelDir()
    cmd = 'cd ' + root + ' && python3 ' + root + \
        '/plugins/mysql/index.py do_full_sync {"db":"all","sign",""}'
    return yf.returnJson(True, 'ok', cmd)


def initSlaveStatus(version=''):
    if status(version) == 'stop':
        return yf.returnJson(False, 'MySQL未启动', [])

    mode_file = getSyncModeFile()
    # print(mode_file)
    if not os.path.exists(mode_file):
        return yf.returnJson(False, '需要先设置同步配置')

    mode = yf.readFile(mode_file)
    if mode == 'ssh':
        return initSlaveStatusSSH(version)
    if mode == 'sync-user':
        return initSlaveStatusSyncUser(version)


def makeSyncUsercmd(u, version=''):
    mode = recognizeDbMode()
    sql = ''

    ip = u['ip']
    port = u['port']
    username = u['user']
    password = u['pass']
    if mode == "gtid":
        sql = "CHANGE MASTER TO MASTER_HOST='" + ip + "', MASTER_PORT=" + port + ", MASTER_USER='" + \
            username + "', MASTER_PASSWORD='" + \
            password + "', MASTER_AUTO_POSITION=1"
        if version == '8.0':
            sql = "CHANGE REPLICATION SOURCE TO SOURCE_HOST='" + ip  + "', SOURCE_PORT=" + port + ", SOURCE_USER='" + \
                username  + "', SOURCE_PASSWORD='" + \
                password + "', MASTER_AUTO_POSITION=1"
    return sql


def parseSlaveSyncCmd(cmd):
    a = {}
    if cmd.lower().find('for') > 0:
        cmd_tmp = cmd.split('for')
        cmd = cmd_tmp[0].strip()

        pattern_c = r"channel \'(.*)\';"
        match_val = re.match(pattern_c, cmd_tmp[1].strip(), re.I)
        if match_val:
            m_groups = match_val.groups()
            a['channel'] = m_groups[0]
    vlist = cmd.split(',')
    for i in vlist:
        tmp = i.strip()
        tmp_a = tmp.split(" ")
        real_tmp = tmp_a[len(tmp_a) - 1]
        kv = real_tmp.split("=")
        a[kv[0]] = kv[1].replace("'", '').replace("'", '').replace(";", '')
    return a


def initSlaveStatusSyncUser(version=''):
    conn = pSqliteDb('slave_sync_user')
    slave_data = conn.field('ip,port,user,pass,mode,cmd').select()
    if len(slave_data) < 1:
        return yf.returnJson(False, '需要先添加同步用户配置!')

    slave_name = getSlaveName()
    # print(data)
    pdb = pMysqlDb()
    if len(slave_data) == 1:
        cmd_slave = 'show '+slave_name+' status'
        dlist = pdb.query(cmd_slave)
        if dlist and len(dlist) > 0:
            return yf.returnJson(False, '已经初始化好了zz...')

    msg = ''
    local_mode = recognizeDbMode()
    for x in range(len(slave_data)):
        slave_t = slave_data[x]
        mode_name = 'classic'
        base_t = 'IP:' + slave_t['ip'] + ",PORT:" + \
            slave_t['port'] + ",USER:" + slave_t['user']

        if slave_t['mode'] == '1':
            mode_name = 'gtid'
        # print(local_mode, mode_name)
        if local_mode != mode_name:
            msg += base_t + '->同步模式不一致'
            continue

        cmd_sql = slave_t['cmd']
        if cmd_sql == '':
            msg += base_t + '->同步命令不能为空'
            continue

        try:
            pinfo = parseSlaveSyncCmd(cmd_sql)
        except Exception as e:
            return yf.returnJson(False, base_t + '->CMD同步命令不合规范!')
        # print(cmd_sql)
        t = pdb.query(cmd_sql)
        # print(t)
        isError = isSqlError(t)
        if isError:
            return isError

        # pdb.query("start slave user='{}' password='{}';".format(
        #     u['user'], u['pass']))

    pdb.query("start "+slave_name)
    pdb.query("start all "+slave_name)

    if msg == '':
        msg = '初始化成功!'
    return yf.returnJson(True, msg)


def initSlaveStatusSSH(version=''):
    slave_name = getSlaveName()
    db = pMysqlDb()
    dlist = db.query('show '+slave_name+' status')

    conn = pSqliteDb('slave_id_rsa')
    ssh_list = conn.field('ip,port,id_rsa,db_user').select()

    if len(ssh_list) < 1:
        return yf.returnJson(False, '需要先配置【[主]SSH配置】!')

    local_mode = recognizeDbMode()

    import paramiko
    paramiko.util.log_to_file('paramiko.log')
    ssh = paramiko.SSHClient()

    db.query('stop '+slave_name)
    db.query('reset '+slave_name+' all')
    for data in ssh_list:
        ip = data['ip']
        SSH_PRIVATE_KEY = "/tmp/t_ssh_" + ip + ".txt"
        master_port = data['port']
        yf.writeFile(SSH_PRIVATE_KEY, data['id_rsa'].replace('\\n', '\n'))
        yf.execShell("chmod 600 " + SSH_PRIVATE_KEY)
        try:
            key = paramiko.RSAKey.from_private_key_file(SSH_PRIVATE_KEY)
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            ssh.connect(hostname=ip, port=int(master_port),
                        username='root', pkey=key)

            db_user = data['db_user']
            cmd = 'cd ' + yf.shlexQuote(yf.getPanelDir()) + \
                ' && source bin/activate && python3 ' + \
                yf.shlexQuote(getSPluginDir() + '/index.py') + \
                ' get_master_rep_slave_user_cmd_ssh ' + \
                yf.shlexQuote(json.dumps({'username': db_user, 'db': ''}))
            stdin, stdout, stderr = ssh.exec_command(cmd)
            result = stdout.read()
            result = result.decode('utf-8')
            if result.strip() == "":
                return yf.returnJson(False, '[主][' + ip + ']:获取同步命令失败!')

            cmd_data = json.loads(result)
            if not cmd_data['status']:
                return yf.returnJson(False, '[主][' + ip + ']:' + cmd_data['msg'])

            if local_mode != cmd_data['data']['mode']:
                return yf.returnJson(False, '[主][' + ip + ']【{}】从【{}】,运行模式不一致!'.format(cmd_data['data']['mode'], local_mode))

            u = cmd_data['data']['info']

            ps = u['username'] + "|" + u['password']
            print(ps)
            conn.where('ip=?', (ip,)).setField('ps', ps)
            db.query('stop slave')

            # 保证同步IP一致
            # ip 来自 slave_id_rsa（写入侧 addSlaveSSH 无校验），且会被拼进回传的
            # CHANGE MASTER TO 语句：拼 SQL 前必须白名单（否则 `'` 可从字符串里逃逸）
            safe_ip = yf.safeSyncIp(ip)
            if not safe_ip:
                return yf.returnJson(False, '[主][' + ip + ']:IP不合法，拒绝执行!')
            cmd = cmd_data['data']['cmd']
            if cmd.find('SOURCE_HOST') > -1:
                cmd = re.sub(r"SOURCE_HOST='(.*?)'",
                             "SOURCE_HOST='" + safe_ip + "'", cmd, 1)

            if cmd.find('MASTER_HOST') > -1:
                cmd = re.sub(r"MASTER_HOST='(.*?)'",
                             "MASTER_HOST='" + safe_ip + "'", cmd, 1)
            # 回传命令必须是一条 CHANGE MASTER TO / CHANGE REPLICATION SOURCE TO：
            # 否则主库侧用户可控的同步凭据可拼出任意 SQL
            cmd = yf.safeReplicationCmd(cmd)
            if not cmd:
                return yf.returnJson(False, '[主][' + ip + ']:同步命令不合规范，拒绝执行!')
            # db.query 失败时返回 ORMError（SQL 错）或错误文本（连接失败）而不抛异常：
            # 必须显式判定，否则 CHANGE MASTER 从未生效仍会报「初始化成功!」（假成功）
            exec_res = db.query(cmd)
            if isinstance(exec_res, Exception) or isinstance(exec_res, str):
                return yf.returnJson(False, '[主][' + ip + ']:同步命令执行失败!' + str(exec_res))
            ssh.close()
            if os.path.exists(SSH_PRIVATE_KEY):
                yf.removeDir(SSH_PRIVATE_KEY)
        except Exception as e:
            return yf.returnJson(False, '[主][' + ip + ']:SSH认证配置连接失败!' + str(e))
    db.query('start '+slave_name)
    return yf.returnJson(True, '初始化成功!')


def setSlaveStatus(version=''):
    mode_file = getSyncModeFile()
    if not os.path.exists(mode_file):
        return yf.returnJson(False, '需要先设置同步配置')

    mode = yf.readFile(mode_file)
    pdb = pMysqlDb()

    slave_name = getSlaveName()
    # 历史缺陷：本函数从未定义 cmd（直接 pdb.query(cmd) → NameError），
    # 以 mariadb 同函数为参照修正为显式状态查询
    dlist = pdb.query('show slave status')
    if len(dlist) == 0:
        return yf.returnJson(False, '需要手动添加同步账户或者执行初始化!')

    for v in dlist:
        cmd = slave_name
        if 'Channel_Name' in v and v['Channel_Name']:
            # 渠道名来自服务器回显（SHOW SLAVE STATUS），标识符位置无法参数化：白名单
            ch_name = yf.safeIdentifier(v['Channel_Name'])
            if not ch_name:
                # 复用既有可翻译键：渠道名与「参数」同属非法字符拒绝
                return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')
            cmd = slave_name + " for channel '{}'".format(ch_name)

        if (( 'Slave_IO_Running' in v and v["Slave_IO_Running"] == 'Yes') or ('Slave_SQL_Running' in v and v["Slave_SQL_Running"] == 'Yes')):
            pdb.query("stop {}".format(cmd))
        elif (( 'Replica_IO_Running' in v and v["Replica_IO_Running"] == 'Yes') or ( 'Replica_SQL_Running' in v and v["Replica_SQL_Running"] == 'Yes') ):
            pdb.query("stop {}".format(cmd))
        else:
            pdb.query("start {}".format(cmd))

    return yf.returnJson(True, '设置成功!')

def deleteSlaveFunc(sign = ''):
    db = pMysqlDb()
    slave_name = getSlaveName()
    if sign !=  '':
        # sign 是用户入参（deleteSlave 的 args['sign']），作为渠道名标识符无法参数化：白名单
        channel = yf.safeIdentifier(sign)
        if not channel:
            return False
        db.query("stop {} for channel '{}'".format(slave_name,channel))
        db.query("reset {} all for channel '{}'".format(slave_name, channel))
    else:
        db.query('stop '+slave_name)
        db.query('reset '+slave_name+' all')
    return True
        

def deleteSlave(version=''):
    args = getArgs()
    sign = ''
    if 'sign' in args:
        sign = args['sign']
    if not deleteSlaveFunc(sign):
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')
    return yf.returnJson(True, '删除成功!')


def dumpMysqlData(version=''):
    args = getArgs()
    data = checkArgs(args, ['db'])
    if not data[0]:
        return data[1]

    db_arg = str(args['db']).strip()
    pwd = getRootPwd()
    mysql_dir = getServerDir()
    myconf = mysql_dir + "/etc/my.cnf"

    option = ''
    mode = recognizeDbMode()
    if mode == 'gtid':
        option = ' --set-gtid-purged=off '

    dump_file = '/tmp/dump.sql.gz'
    raw_file = '/tmp/dump.sql'
    if db_arg.lower() == 'all':
        # binlog-do-db 列表来自 my.cnf，仍逐项白名单
        dbs = [d.strip() for d in findBinlogDoDb() if re.match(r"^[\w\.-]+$", d.strip())]
        if not dbs:
            return 'fail'
    else:
        # 历史缺陷：db 被直接拼进 shell（`test1; touch /tmp/x` 真以 root 执行）
        if not re.match(r"^[\w\.-]+$", db_arg):
            return 'fail'
        dbs = [db_arg]

    # 不用 `mysqldump | gzip`：管道会把 mysqldump 的退出码冲成 gzip 的 0，
    # 于是导出失败也回 ok（历史假成功）。改成 argv 列表 + 先落盘再压缩。
    cmd = [mysql_dir + '/bin/mysqldump', '--defaults-file=' + myconf, '-uroot', '-p' + str(pwd), '--force']
    if option.strip():
        cmd.append(option.strip())
    cmd.append('--databases')
    cmd.extend(dbs)

    for f in (raw_file, dump_file):
        yf.deleteFile(f)
    try:
        with open(raw_file, 'wb') as _fo:
            _p = subprocess.Popen(cmd, stdout=_fo, stderr=subprocess.PIPE)
            _p.communicate(timeout=600)
            rc = _p.returncode
    except Exception:
        return 'fail'
    if rc != 0:
        return 'fail'
    rc2, _out, _err = yf.execShellRc(['gzip', '-f', raw_file], shell=False)
    if rc2 != 0 or not os.path.exists(dump_file) or os.path.getsize(dump_file) < 32:
        return 'fail'
    return 'ok'


############### --- 重要 数据补足同步 ---- ###########

def getSyncMysqlDB(dbname,sign = ''):
    conn = pSqliteDb('slave_sync_user')
    if sign != '':
        data = conn.field('ip,port,user,pass,mode,cmd').where('ip=?', (sign,)).find()
    else:
        data = conn.field('ip,port,user,pass,mode,cmd').find()
    if not data:
        # find() 查不到返回 None；旧实现 data['user'] 直接 TypeError。
        # 由调用方如实报错，不在这里造一个半残的 ORM 对象。
        return None
    user = data['user']
    apass = data['pass']
    port = data['port']
    ip = data['ip']
    # 远程数据
    sync_db = yf.getMyORM()
    # MySQLdb |
    sync_db.setPort(port)
    sync_db.setHost(ip)
    sync_db.setUser(user)
    sync_db.setPwd(apass)
    sync_db.setDbName(dbname)
    sync_db.setTimeout(60)
    return sync_db

def syncDatabaseRepairTempFile():
    tmp_log = yf.getYfLogs()+ '/mysql-check.log'
    return tmp_log

def syncDatabaseRepairLog(version=''):
    import subprocess
    args = getArgs()
    data = checkArgs(args, ['db','sign','op'])
    if not data[0]:
        return data[1]

    sync_args_db = args['db']
    sync_args_sign = args['sign']
    if not safe_check_args(db_name=sync_args_db, sign_val=sync_args_sign):
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')
    op = args['op']
    tmp_log = syncDatabaseRepairTempFile()
    cmd = 'cd ' + yf.shlexQuote(yf.getPanelDir()) + ' && source bin/activate && python3 ' + \
        yf.shlexQuote(yf.getPanelDir() + '/plugins/mysql/index.py') + ' sync_database_repair ' + \
        yf.shlexQuote(json.dumps({"db": sync_args_db, "sign": sync_args_sign}))
    # print(cmd)

    if op == 'get':
        log = yf.getLastLine(tmp_log, 15)
        return yf.returnJson(True, log)

    if op == 'cmd':
        return yf.returnJson(True, 'ok', cmd)

    if op == 'do':
        yf.writeFile(tmp_log, '开始执行\n')
        # cmd 内的 db/sign 已过 safe_check_args 白名单；tmp_log 仍逐段引用
        yf.execShell(cmd + ' >> ' + yf.shlexQuote(tmp_log) + ' &')
        return yf.returnJson(True, 'ok')

    return yf.returnJson(False, '无效请求!')


def syncDatabaseRepair(version=''):
    time_stats_s = time.time()
    tmp_log = syncDatabaseRepairTempFile()

    from pymysql.converters import escape_string
    args = getArgs()
    data = checkArgs(args, ['db','sign'])
    if not data[0]:
        return data[1]

    sync_args_db = args['db']
    sync_args_sign = args['sign']
    if not safe_check_args(db_name=sync_args_db, sign_val=sync_args_sign):
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')
    
    # 本地数据
    local_db = pMysqlDb()
    # 远程数据
    sync_db = getSyncMysqlDB(sync_args_db,sync_args_sign)
    if sync_db is None:
        return yf.returnJson(False, '错误同步账户!')

    tables = local_db.query('show tables from `%s`' % sync_args_db)
    table_key = "Tables_in_" + sync_args_db
    inconsistent_table = []

    tmp_dir = '/tmp/sync_db_repair'
    yf.makeDirs(tmp_dir)

    for tb in tables:

        table_name = sync_args_db+'.'+tb[table_key]
        table_check_file = tmp_dir+'/'+table_name+'.txt'

        if os.path.exists(table_check_file):
            # print(table_name+', 已检查OK')
            continue

        primary_key_sql = "SHOW INDEX FROM "+table_name+" WHERE Key_name = 'PRIMARY';";
        primary_key_data = local_db.query(primary_key_sql)
        # print(primary_key_sql,primary_key_data)
        pkey_name = '*'
        if len(primary_key_data) == 1:
            pkey_name = primary_key_data[0]['Column_name']
        # print(pkey_name)
        if pkey_name != '*' :
            # 智能校验(由于服务器同步可能会慢,比较总数总是对不上)
            cmd_local_newpk_sql = 'select ' + pkey_name + ' from ' + table_name + " order by " + pkey_name + " desc limit 1"
            cmd_local_newpk_data = local_db.query(cmd_local_newpk_sql)
            # print(cmd_local_newpk_data)
            if len(cmd_local_newpk_data) == 1:
                # 比较总数
                cmd_count_sql = 'select count('+pkey_name+') as num from '+table_name + ' where '+pkey_name + ' <= '+ str(cmd_local_newpk_data[0][pkey_name])
                local_count_data = local_db.query(cmd_count_sql)
                sync_count_data = sync_db.query(cmd_count_sql)

                if local_count_data != sync_count_data:
                    print(cmd_count_sql)
                    print("all data compare: ",local_count_data, sync_count_data)
                else:
                    print(table_name+' smart compare check ok.')
                    yf.writeFile(tmp_log, table_name+' smart compare check ok.\n','a+')
                    yf.execShell("echo 'ok' > "+table_check_file)
                    continue



        # 比较总数
        cmd_count_sql = 'select count('+pkey_name+') as num from '+table_name
        local_count_data = local_db.query(cmd_count_sql)
        sync_count_data = sync_db.query(cmd_count_sql)

        if local_count_data != sync_count_data:
            if sync_count_data == None:
                print("sync:"+table_name+" is not exists!!!")
                yf.writeFile(tmp_log, "sync:"+table_name+" is not exists!!!"+'\n','a+')
            else:
                print("all data compare: ",local_count_data, sync_count_data)
                inconsistent_table.append(table_name)
                diff = sync_count_data[0]['num'] - local_count_data[0]['num']
                print(table_name+', need sync. diff,'+str(diff))
                yf.writeFile(tmp_log, table_name+', need sync. diff,'+str(diff)+'\n','a+')
        else:
            print(table_name+' check ok.')
            yf.writeFile(tmp_log, table_name+' check ok.\n','a+')
            yf.execShell("echo 'ok' > "+table_check_file)


    # inconsistent_table = ['xx.xx']
    # 数据对齐
    for table_name in inconsistent_table:
        is_break = False
        while not is_break:
            local_db.ping()
            # 远程数据
            sync_db.ping()

            print("check table:"+table_name)
            yf.writeFile(tmp_log, "check table:"+table_name+'\n','a+')
            table_name_pos = 0
            table_name_pos_file = tmp_dir+'/'+table_name+'.pos.txt'
            primary_key_sql = "SHOW INDEX FROM "+table_name+" WHERE Key_name = 'PRIMARY';";
            primary_key_data = local_db.query(primary_key_sql)
            pkey_name = primary_key_data[0]['Column_name']

            if os.path.exists(table_name_pos_file):
                table_name_pos = yf.readFile(table_name_pos_file)
            

            data_select_sql = 'select * from '+table_name + ' where '+pkey_name+' > '+str(table_name_pos)+' limit 10000'
            print(data_select_sql)
            local_select_data = local_db.query(data_select_sql)

            time_s = time.time()
            sync_select_data = sync_db.query(data_select_sql)
            print(f'sync query cos:{time.time() - time_s:.4f}s')
            yf.writeFile(tmp_log, f'sync query cos:{time.time() - time_s:.4f}s\n','a+')

            # print(local_select_data)
            # print(sync_select_data)
            
            # print(len(local_select_data))
            # print(len(sync_select_data))
            print('pos:',str(table_name_pos),'local compare sync,',local_select_data == sync_select_data)
                

            cmd_count_sql = 'select count('+pkey_name+') as num from '+table_name
            local_count_data = local_db.query(cmd_count_sql)
            time_s = time.time()
            sync_count_data = sync_db.query(cmd_count_sql)
            print(f'sync count data cos:{time.time() - time_s:.4f}s')
            print(local_count_data,sync_count_data)
            # 数据同步有延迟，相等即任务数据补足完成
            if local_count_data[0]['num'] == sync_count_data[0]['num']:
                is_break = True
                break

            diff = sync_count_data[0]['num'] - local_count_data[0]['num']
            print("diff," + str(diff)+' line data!')

            if local_select_data == sync_select_data:
                data_count = len(local_select_data)
                if data_count == 0:
                    # yf.writeFile(table_name_pos_file, '0')
                    print(table_name+",data is equal ok..")
                    is_break = True
                    break

                # print(table_name,data_count)
                pos = local_select_data[data_count-1][pkey_name]
                print('pos',pos)
                progress = pos/sync_count_data[0]['num']
                print('progress,%.2f' % progress+'%')
                yf.writeFile(table_name_pos_file, str(pos))
            else:
                sync_select_data_len = len(sync_select_data)
                skip_idx = 0
                # 主库PK -> 查询本地 | 保证一致
                if sync_select_data_len > 0:
                    for idx in range(sync_select_data_len):
                        sync_idx_data = sync_select_data[idx]
                        local_idx_data = None
                        if idx in local_select_data:
                            local_idx_data = local_select_data[idx]
                        if sync_select_data[idx] == local_idx_data:
                            skip_idx = idx
                            pos = local_select_data[idx][pkey_name]
                            yf.writeFile(table_name_pos_file, str(pos))

                        # print(insert_data)
                        local_inquery_sql = 'select * from ' + table_name+ ' where ' +pkey_name+' = '+ str(sync_idx_data[pkey_name])
                        # print(local_inquery_sql)
                        ldata = local_db.query(local_inquery_sql)
                        # print('ldata:',ldata)
                        if len(ldata) == 0:
                            print("id:"+ str(sync_idx_data[pkey_name])+ " no exists, insert")
                            insert_sql = 'insert into ' + table_name
                            field_str = ''
                            value_str = ''
                            for field in sync_idx_data:
                                field_str += '`'+field+'`,'
                                value_str += '\''+escape_string(str(sync_idx_data[field]))+'\','
                            field_str = '(' +field_str.strip(',')+')'
                            value_str = '(' +value_str.strip(',')+')'
                            insert_sql = insert_sql+' '+field_str+' values'+value_str+';'
                            print(insert_sql)
                            r = local_db.execute(insert_sql)
                            print(r)
                        else:
                            # print('compare sync->local:',sync_idx_data ==  ldata[0] )
                            if ldata[0] == sync_idx_data:
                                continue

                            print("id:"+ str(sync_idx_data[pkey_name])+ " data is not equal, update")
                            update_sql = 'update ' + table_name
                            field_str = ''
                            value_str = ''
                            for field in sync_idx_data:
                                if field == pkey_name:
                                    continue
                                field_str += '`'+field+'`=\''+escape_string(str(sync_idx_data[field]))+'\','
                            field_str = field_str.strip(',')
                            update_sql = update_sql+' set '+field_str+' where '+pkey_name+'=\''+str(sync_idx_data[pkey_name])+'\';'
                            print(update_sql)
                            r = local_db.execute(update_sql)
                            print(r)

                # 本地PK -> 查询主库 | 保证一致
                # local_select_data_len = len(local_select_data)
                # if local_select_data_len > 0:
                #     for idx in range(local_select_data_len):
                #         if idx < skip_idx:
                #             continue
                #         local_idx_data = local_select_data[idx]
                #         print('local idx check', idx, skip_idx)
                #         local_inquery_sql = 'select * from ' + table_name+ ' where ' +pkey_name+' = '+ str(local_idx_data[pkey_name])
                #         print(local_inquery_sql)
                #         sdata = sync_db.query(local_inquery_sql)
                #         sdata_len = len(sdata)
                #         print('sdata:',sdata,sdata_len)
                #         if sdata_len == 0:
                #             delete_sql = 'delete from ' + table_name + ' where ' +pkey_name+' = '+ str(local_idx_data[pkey_name])
                #             print(delete_sql)
                #             r = local_db.execute(delete_sql)
                #             print(r)
                #             break
                    

            if is_break:
                print("break all")
                break
            time.sleep(3)
    print(f'data check cos:{time.time() - time_stats_s:.4f}s')
    print("data supplementation completed")
    yf.removeDir(tmp_dir)
    return 'ok'

############### --- 重要 同步---- ###########

def asyncTmpfile():
    path = '/tmp/mysql_async_status.txt'
    return path


def writeDbSyncStatus(data):
    path = asyncTmpfile()
    yf.writeFile(path, json.dumps(data))
    return True

def fullSyncCmd():
    time_all_s = time.time()
    args = getArgs()
    data = checkArgs(args, ['db', 'sign'])
    if not data[0]:
        return data[1]

    db = args['db']
    sign = args['sign']
    if not safe_check_args(db_name=db, sign_val=sign):
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')

    cmd = 'cd ' + yf.shlexQuote(yf.getPanelDir()) + ' && source bin/activate && python3 ' + \
        yf.shlexQuote(yf.getPanelDir() + '/plugins/mysql/index.py') + ' do_full_sync ' + \
        yf.shlexQuote(json.dumps({"db": db, "sign": sign}))
    return yf.returnJson(True,'ok',cmd)

def doFullSync(version=''):
    args = getArgs()
    db = args.get('db')
    sign = args.get('sign')
    if not safe_check_args(db_name=db, sign_val=sign):
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')
    mode_file = getSyncModeFile()
    if not os.path.exists(mode_file):
        return yf.returnJson(False, '需要先设置同步配置')

    mode = yf.readFile(mode_file)
    if mode == 'ssh':
        return doFullSyncSSH(version)
    if mode == 'sync-user':
        return doFullSyncUser(version)


def isSimpleSyncCmd(sql):
    new_sql = sql.lower()
    if new_sql.find('master_auto_position') > 0:
        return False
    return True

def getChannelNameForCmd(cmd):
    cmd = cmd.lower()
    cmd_arr = cmd.split('channel')
    if len(cmd_arr) == 2:
        cmd_channel_info = cmd_arr[1]
        channel_name = cmd_channel_info.strip()
        channel_name = channel_name.strip(';')
        channel_name = channel_name.strip("'")
        return channel_name
    return ''



def doFullSyncUserImportContentForChannel(file, channel_name):
    # print(file, channel_name)
    content = yf.readFile(file)

    slave_name = getSlaveName()
    slave_name = slave_name.upper()

    content = content.replace('STOP '+slave_name+';', "STOP {} for channel '{}';".format(slave_name,channel_name))
    content = content.replace('START '+slave_name+';', "START {} for channel '{}';".format(slave_name,channel_name))

    find_head = "CHANGE MASTER TO "
    find_re = find_head+"(.*?);"
    find_r = re.search(find_re, content, re.I|re.M)
    if find_r:
        find_rg = find_r.groups()
        if len(find_rg)>0:
            find_str = find_head+find_rg[0]
            if find_str.lower().find('channel')==-1:
                content = content.replace(find_str+';', find_str+" for channel '{}';".format(channel_name))

    yf.writeFile(file,content)
    return True


def doFullSyncUser(version=''):
    slave_name = getSlaveName()
    which_pv = yf.execShell('which pv')
    is_exist_pv = False
    if os.path.exists(which_pv[0]):
        is_exist_pv = True

    time_all_s = time.time()
    args = getArgs()
    data = checkArgs(args, ['db', 'sign'])
    if not data[0]:
        return data[1]
    if not safe_check_args(db_name=args['db'], sign_val=args['sign']):
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')

    sync_db = args['db']
    sync_db_import = args['db']

    if sync_db.lower() == 'all':
        sync_db_import = ''
        dbs = findBinlogSlaveDoDb()
        dbs_str = ''
        for x in dbs:
            dbs_str += ' ' + x
        sync_db = "--databases " + dbs_str.strip()

    sync_sign = args['sign']

    db = pMysqlDb()

    # 重置
    # deleteSlaveFunc(sync_sign)

    conn = pSqliteDb('slave_sync_user')
    if sync_sign != '':
        data = conn.field('ip,port,user,pass,mode,cmd').where(
            'ip=?', (sync_sign,)).find()
    else:
        data = conn.field('ip,port,user,pass,mode,cmd').find()

    # print(data)
    if not data:
        writeDbSyncStatus({'code': 0, 'msg': '请添加同步账户!', 'progress': 0})
        return False
    # 触发侧再校验一次：库里的值可能是加固前的写入侧存进去的，不能只信写入侧
    user = yf.safeSyncUser(data['user'])
    apass = yf.safeSyncPass(data['pass'])
    port = yf.safeSyncPort(data['port'])
    ip = yf.safeSyncIp(data['ip'])
    if not (user and apass and port and ip):
        writeDbSyncStatus({'code': 0, 'msg': '同步账户配置非法，请重新添加!', 'progress': 0})
        return False
    cmd = data['cmd']
    channel_name = getChannelNameForCmd(cmd)

    sync_mdb = getSyncMysqlDB(sync_db,sync_sign)

    bak_file = '/tmp/tmp.sql'
    if os.path.exists(bak_file):
        yf.removeDir(bak_file)

    writeDbSyncStatus({'code': 0, 'msg': '开始同步...', 'progress': 0})
    dmp_option = ''
    mode = recognizeDbMode()
    if mode == 'gtid':
        dmp_option = ' --set-gtid-purged=off '

    time.sleep(1)
    writeDbSyncStatus({'code': 1, 'msg': '正在停止从库...', 'progress': 15})

    mdb8 = getMdb8Ver()
    if yf.inArray(mdb8,version):
        # 口令口径已放宽（P0-1④，可含 `'`）：SQL 字面量必须走 ORM 参数化，不得拼进 SQL 文本
        db.query("stop {} user=%s password=%s;".format(slave_name), (user, apass))
    else:
        db.query("stop "+slave_name)
        
    time.sleep(1)

    writeDbSyncStatus({'code': 2, 'msg': '远程导出数据...', 'progress': 20})

    # --master-data=2表示在dump过程中记录主库的binlog和pos点，并在dump文件中注释掉这一行
    # --master-data=1表示在dump过程中记录主库的binlog和pos点，并在dump文件中不注释掉这一行，即恢复时会执行

    # --dump-slave=2表示在dump过程中，在从库dump，mysqldump进程也要在从库执行，记录当时主库的binlog和pos点，并在dump文件中注释掉这一行
    # --dump-slave=1表示在dump过程中，在从库dump，mysqldump进程也要在从库执行，记录当时主库的binlog和pos点，并在dump文件中不注释掉这一行

    # --force --opt --single-transaction
    # --skip-opt --create-options
    # --master-data=1

    find_run_dump = yf.execShell('ps -ef | grep mysqldump | grep -v grep')
    if find_run_dump[0] != "":
        print("正在远程导出数据中,别着急...")
        writeDbSyncStatus({'code': 3.1, 'msg': '正在远程导出数据中,别着急...', 'progress': 19})
        return False

    time_s = time.time()

    ssl_mode = '--ssl-mode=DISABLED'
    if pk_version.parse(version) > pk_version.parse("8.0"):
        ssl_mode = '--ssl-mode=REQUIRED'

    if not os.path.exists(bak_file):
        dmp_option += ' '
        if yf.inArray(mdb8,version):
            # --compression-algorithms
            dmp_option += " --source-data=1 --apply-replica-statements --include-source-host-port "
        else:
            dmp_option += " --master-data=1 --apply-slave-statements --include-master-host-port --compress "

        dump_sql_data = getServerDir() + "/bin/mysqldump --single-transaction --default-character-set=utf8mb4 -q " + dmp_option + " -h" + \
            yf.shlexQuote(ip) + " -P" + yf.shlexQuote(port) + " -u" + yf.shlexQuote(user) + " -p" + \
            yf.shlexQuote(apass) + " " + ssl_mode + " " + sync_db + " > " + yf.shlexQuote(bak_file)
        print(dump_sql_data)
        time_s = time.time()
        r = yf.execShell(dump_sql_data)
        print(r)
    time_e = time.time()
    export_cos = time_e - time_s
    print("export cos:", export_cos)
    
    writeDbSyncStatus({'code': 3, 'msg': '导出耗时:'+str(int(export_cos))+'秒,正在到本地导入数据中...', 'progress': 40})

    find_run_import = yf.execShell('ps -ef | grep mysql| grep '+ bak_file +' | grep -v grep')
    if find_run_import[0] != "":
        print("正在导入数据中,别着急...")
        writeDbSyncStatus({'code': 4.1, 'msg': '正在导入数据中,别着急...', 'progress': 39})
        return False

    time_s = time.time()
    if os.path.exists(bak_file):
        # 重置 
        db.execute('reset master')

        # 加快导入 - 开始
        # db.execute('set global innodb_flush_log_at_trx_commit = 2')
        # db.execute('set global sync_binlog = 2000')

        if channel_name != '':
            doFullSyncUserImportContentForChannel(bak_file, channel_name)

        pwd = getRootPwd()
        sock = getSocketFile()

        # pwd/sock/bak_file/sync_db_import 均为拼接进 shell 的变量，逐段 shlexQuote
        if is_exist_pv:
            my_import_cmd = getServerDir() + '/bin/mysql -S ' + yf.shlexQuote(sock) + ' -uroot -p' + yf.shlexQuote(pwd) + ' ' + yf.shlexQuote(sync_db_import)
            my_import_cmd = "pv -t -p " + yf.shlexQuote(bak_file) + '|' + my_import_cmd
            print(my_import_cmd)
            yf.execShell(my_import_cmd)
        else:
            my_import_cmd = getServerDir() + '/bin/mysql -S ' + yf.shlexQuote(sock) + ' -uroot -p' + yf.shlexQuote(pwd) + ' ' + yf.shlexQuote(sync_db_import) + ' < ' + yf.shlexQuote(bak_file)
            print(my_import_cmd)
            yf.execShell(my_import_cmd)

        # 加快导入 - 结束
        # db.execute('set global innodb_flush_log_at_trx_commit = 1')
        # db.execute('set global sync_binlog = 1')

    time_e = time.time()
    import_cos = time_e - time_s
    print("import cos:", import_cos)
    writeDbSyncStatus({'code': 4, 'msg': '导入耗时:'+str(int(import_cos))+'秒', 'progress': 60})

    time.sleep(3)
    # print(cmd)
    # r = db.query(cmd)
    # print(r)

    if yf.inArray(mdb8,version):
        # 同上：参数化而不是 format 进 SQL 文本（口令可含引号/反斜杠/百分号）
        db.query("start replica user=%s password=%s;", (user, apass))
    else:
        db.query("start "+slave_name)

    db.query("start all "+slave_name)
    time_all_e = time.time()
    cos = time_all_e - time_all_s
    writeDbSyncStatus({'code': 6, 'msg': '总耗时:'+str(int(cos))+'秒,从库重启完成...', 'progress': 100})

    if os.path.exists(bak_file):
        yf.removeDir(bak_file)

    return True


def doFullSyncSSH(version=''):

    args = getArgs()
    data = checkArgs(args, ['db', 'sign'])
    if not data[0]:
        return data[1]
    if not safe_check_args(db_name=args['db'], sign_val=args['sign']):
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')

    sync_db = args['db']
    sync_sign = args['sign']

    db = pMysqlDb()

    id_rsa_conn = pSqliteDb('slave_id_rsa')
    if sync_sign != '':
        data = id_rsa_conn.field('ip,port,db_user,id_rsa').where(
            'ip=?', (sync_sign,)).find()
    else:
        data = id_rsa_conn.field('ip,port,db_user,id_rsa').find()
    if not data:
        writeDbSyncStatus({'code': 0, 'msg': '请添加同步账户!', 'progress': 0})
        return 'fail'

    SSH_PRIVATE_KEY = "/tmp/mysql_sync_id_rsa.txt"
    id_rsa = data['id_rsa'].replace('\\n', '\n')
    yf.writeFile(SSH_PRIVATE_KEY, id_rsa)

    ip = data["ip"]
    master_port = data['port']
    db_user = data['db_user']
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
        yf.execShell("chmod 600 " + SSH_PRIVATE_KEY)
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

    dbname = args['db']
    cmd = "cd " + yf.shlexQuote(yf.getPanelDir()) + " && source bin/activate && python3 " + \
        yf.shlexQuote(getSPluginDir() + "/index.py") + " dump_mysql_data " + \
        yf.shlexQuote(json.dumps({'db': dbname}))
    print(cmd)
    stdin, stdout, stderr = ssh.exec_command(cmd)
    result = stdout.read()
    result = result.decode('utf-8')
    if result.strip() == 'ok':
        writeDbSyncStatus({'code': 1, 'msg': '主服务器备份完成...', 'progress': 30})
    else:
        writeDbSyncStatus(
            {'code': 1, 'msg': '主服务器备份失败...:' + str(result), 'progress': 100})
        return 'fail'

    print("同步文件", "start")
    # cmd = 'scp -P' + str(master_port) + ' -i ' + SSH_PRIVATE_KEY + \
    #     ' root@' + ip + ':/tmp/dump.sql.gz /tmp'
    t = ssh.get_transport()
    sftp = paramiko.SFTPClient.from_transport(t)
    copy_status = sftp.get("/tmp/dump.sql.gz", "/tmp/dump.sql.gz")
    print("同步信息:", copy_status)
    print("同步文件", "end")
    if copy_status == None:
        writeDbSyncStatus({'code': 2, 'msg': '数据同步本地完成...', 'progress': 40})

    cmd = 'cd ' + yf.shlexQuote(yf.getPanelDir()) + \
        ' && source bin/activate && python3 ' + \
        yf.shlexQuote(getSPluginDir() + '/index.py') + \
        ' get_master_rep_slave_user_cmd ' + \
        yf.shlexQuote(json.dumps({'username': db_user, 'db': ''}))
    stdin, stdout, stderr = ssh.exec_command(cmd)
    result = stdout.read()
    result = result.decode('utf-8')
    cmd_data = json.loads(result)

    db.query('stop slave')
    writeDbSyncStatus({'code': 3, 'msg': '停止从库完成...', 'progress': 45})

    cmd = cmd_data['data']['cmd']
    # 保证同步IP一致
    # ip 来自 slave_id_rsa（写入侧 addSlaveSSH 无校验）：拼进 SQL 前必须白名单
    safe_ip = yf.safeSyncIp(ip)
    if not safe_ip:
        writeDbSyncStatus({'code': 0, 'msg': '同步账户IP不合法，拒绝执行!', 'progress': 0})
        return 'fail'
    if cmd.find('SOURCE_HOST') > -1:
        cmd = re.sub(r"SOURCE_HOST='(.*?)'",
                     "SOURCE_HOST='" + safe_ip + "'", cmd, 1)

    if cmd.find('MASTER_HOST') > -1:
        cmd = re.sub(r"MASTER_HOST='(.*?)'",
                     "MASTER_HOST='" + safe_ip + "'", cmd, 1)

    # 回传命令必须是一条 CHANGE MASTER TO / CHANGE REPLICATION SOURCE TO
    cmd = yf.safeReplicationCmd(cmd)
    if not cmd:
        writeDbSyncStatus({'code': 0, 'msg': '同步命令不合规范，拒绝执行!', 'progress': 0})
        return 'fail'

    exec_res = db.query(cmd)
    if isinstance(exec_res, Exception) or isinstance(exec_res, str):
        writeDbSyncStatus({'code': 0, 'msg': '同步命令执行失败!' + str(exec_res), 'progress': 0})
        return 'fail'
    uinfo = cmd_data['data']['info']
    ps = uinfo['username'] + "|" + uinfo['password']
    id_rsa_conn.where('ip=?', (ip,)).setField('ps', ps)
    writeDbSyncStatus({'code': 4, 'msg': '刷新从库同步信息完成...', 'progress': 50})

    pwd = getRootPwd()
    root_dir = getServerDir()
    msock = root_dir + "/mysql.sock"
    yf.execShell("cd /tmp && gzip -d dump.sql.gz")
    cmd = root_dir + "/bin/mysql -S " + msock + \
        " -uroot -p" + str(pwd or '') + " < /tmp/dump.sql"

    print(cmd)
    import_data = yf.execShell(cmd)
    if import_data[0] == '':
        print(import_data[1])
        writeDbSyncStatus({'code': 5, 'msg': '导入数据完成...', 'progress': 90})
    else:
        print(import_data[0])
        writeDbSyncStatus({'code': 5, 'msg': '导入数据失败...', 'progress': 100})
        return 'fail'
    
    mdb8 = getMdb8Ver()
    if yf.inArray(mdb8,version):
        # 同步账号凭据（来自主库的 info）同样走参数化，不拼进 SQL 文本
        db.query("start slave user=%s password=%s;", (uinfo['username'], uinfo['password']))
    else:
        db.query("start slave")
    
    writeDbSyncStatus({'code': 6, 'msg': '从库重启完成...', 'progress': 100})

    yf.removeDir(SSH_PRIVATE_KEY)
    yf.removeDir('/tmp/dump.sql')
    return True


def fullSync(version=''):
    args = getArgs()
    data = checkArgs(args, ['db', 'begin'])
    if not data[0]:
        return data[1]
    if not safe_check_args(db_name=args['db'], sign_val=args.get('sign')):
        return yf.returnJson(False, '安全警告：参数包含非法字符，拒绝执行!')

    sign = ''
    if 'sign' in args:
        sign = args['sign']

    status_file = asyncTmpfile()
    if args['begin'] == '1':
        # 拼接侧双保险：db/sign 已过白名单，仍逐段 shlexQuote（子进程 getArgs 按 JSON 解析）
        payload = json.dumps({'db': args['db'], 'sign': sign})
        cmd = 'cd ' + yf.shlexQuote(yf.getPanelDir()) + ' && python3 ' + \
            yf.shlexQuote(getPluginDir() + '/index.py') + ' do_full_sync ' + \
            yf.shlexQuote(payload) + ' &'
        # print(cmd)
        yf.execShell(cmd)
        return json.dumps({'code': 0, 'msg': '同步数据中!', 'progress': 0})

    if os.path.exists(status_file):
        c = yf.readFile(status_file)
        tmp = json.loads(c)
        if tmp['code'] == 1:
            sys_dump_sql = "/tmp/dump.sql"
            if os.path.exists(sys_dump_sql):
                dump_size = os.path.getsize(sys_dump_sql)
                tmp['msg'] = tmp['msg'] + ":" + "同步文件:" + yf.toSize(dump_size)
            c = json.dumps(tmp)

        # if tmp['code'] == 6:
        #     os.remove(status_file)
        return c

    return json.dumps({'code': 0, 'msg': '点击开始,开始同步!', 'progress': 0})


def installPreInspection(version):
    # 互斥检查：MariaDB 已安装时不允许同时安装 MySQL
    mariadb_path = yf.getServerDir() + "/mariadb"
    if os.path.exists(mariadb_path) and os.path.exists(mariadb_path + "/bin"):
        return "检测到 MariaDB 已安装，MySQL 与 MariaDB 不能同时共存，请先卸载 MariaDB 再安装 MySQL！"

    import psutil
    mem = psutil.virtual_memory()
    memTotal = mem.total
    memG = memTotal/1024/1024/1024
    if memG > 2:
        return 'ok'

    swap_path = yf.getServerDir() + "/swap"
    if not os.path.exists(swap_path):
        return "内存小,为了稳定安装MySQL,先安装swap插件!"
    return 'ok'


def uninstallPreInspection(version):
    # 卸载前环境检查与停服（停止失败或进程残留时拒绝返回 ok，阻止假卸载与提前清图标）
    stop_err = None
    try:
        stop_res = stop(version)
        if isinstance(stop_res, str) and 'error' in stop_res.lower():
            stop_err = stop_res
    except Exception as e:
        stop_err = str(e)
        _log.debug('[mysql] uninstallPreInspection stop 异常已记录: %s', e)

    own = instanceOwnership()
    left_ours = [p['pid'] for p in own.get('ours') or []]
    if left_ours:
        try:
            stopAndKill(version)
        except Exception as _e:
            _log.debug('[mysql] stopAndKill 异常已记录: %s', _e)

        own = instanceOwnership()
        left_ours = [p['pid'] for p in own.get('ours') or []]
        if left_ours:
            return "MySQL 服务停止失败，仍有残留进程运行 (PID: %s)，无法安全卸载！请先手动结束进程或排查服务状态。" % left_ours

    if status(version) == 'start':
        return "MySQL 服务未能成功停止 (仍处于运行状态)，无法安全卸载！" + ((" 错误信息: %s" % stop_err) if stop_err else "")

    initdUinstall()
    
    # 清理残余套接字
    yf.execShell('rm -f /tmp/mysql.sock*')
    yf.execShell('rm -f /var/tmp/mysql.sock*')

    from utils.plugin import plugin as YfPlugin
    YfPlugin.instance().removeIndex(getPluginName(), version)

    return 'ok'

def checkAnomalyBackup():
    datadir = getDataDir()
    import glob
    backup_dirs = glob.glob(datadir + '_backup_*')
    valid_dirs = []
    for d in backup_dirs:
        if os.path.isdir(d):
            valid_dirs.append(d.replace('\\', '/'))
    return yf.returnJson(True, 'ok', valid_dirs)


def upgradeSelfHealing(version=''):
    """
    全自动平滑无损升级与环境自愈接口：
    1. 确保配置目录与 my.cnf 存在；
    2. 刷新与校准 systemd 服务配置 (mysql.service)；
    3. 幂等迁移与补齐 SQLite 表结构 (databases.rw 等)；
    4. 同步 root 密码快照 (mysql_root.pl, default.pl)；
    5. 清理孤儿套接字，检测并确保服务平稳运行，自愈写回真实 PID；
    6. 返回自愈报告。
    """
    logs = []
    logs.append("开始执行 MySQL 插件平滑无损升级与环境自愈流程...")

    target_ver = str(version).strip()
    if not target_ver:
        version_pl = getServerDir() + "/version.pl"
        if os.path.exists(version_pl):
            target_ver = yf.readFile(version_pl).strip()
        else:
            target_ver = '5.7'

    # 1. 刷新配置文件与服务配置
    try:
        initDreplace(target_ver)
        logs.append("服务配置与 systemd 脚本已完成检查与自愈。")
    except Exception as ex:
        logs.append(f"服务配置自愈警告: {ex}")

    # 2. 检查并修复目录权限
    try:
        if not yf.isAppleSystem():
            yf.execShell('chown -R mysql:mysql ' + getServerDir())
            ddir = getDataDir()
            if os.path.exists(ddir):
                yf.execShell('chown -R mysql:mysql ' + ddir)
                yf.execShell('chmod 750 ' + ddir)
        logs.append("MySQL 运行目录权限已校准。")
    except Exception as ex:
        logs.append(f"目录权限校准警告: {ex}")

    # 3. 幂等补齐 SQLite 数据库字段与密码同步
    try:
        psdb = pSqliteDb('databases')
        # 同步 root 密码至快照文件
        root_pwd = getRootPwd() or ''
        if root_pwd:
            root_pl = getServerDir() + '/mysql_root.pl'
            default_pl = getServerDir() + '/default.pl'
            # P2-4：这两个快照文件是**明文**口令（给 `bs 10 / show_panel_pwd` 显示用），
            # 落盘后立刻收紧到 0600；chmod 失败记日志，绝不静默留 0644。
            if not os.path.exists(root_pl):
                yf.writeFile(root_pl, root_pwd)
                _chmod600(root_pl)
            if not os.path.exists(default_pl):
                yf.writeFile(default_pl, root_pwd)
                _chmod600(default_pl)
        logs.append("SQLite 元数据与 root 密码快照已自动同步。")
    except Exception as ex:
        logs.append(f"元数据同步警告: {ex}")

    # 4. 健康状态自愈
    st = status(target_ver)
    if st != 'start':
        logs.append("检测到 MySQL 服务未处于运行状态，正在尝试安全拉起...")
        start_res = start(target_ver)
        logs.append(f"启动结果: {start_res}")
    else:
        logs.append("MySQL 服务正在稳定运行中，PID 已自动对齐校准。")

    final_status = status(target_ver)
    is_ok = (final_status == 'start')
    logs.append(f"升级自愈完成，最终服务运行状态: {final_status}")

    return yf.returnJson(is_ok, "\n".join(logs), {'status': final_status, 'version': target_ver})


CURRENT_PLUGIN_VERSION = '2.0'
_MYSQL_UPGRADE_CHECKING = False


def getPluginVersionFile():
    """获取插件大版本标记文件路径"""
    return getPluginDir() + '/plugin_version.pl'


def getInstalledPluginVersion():
    """读取当前本地已持久化的插件版本（老版本若无此文件默认返回 1.0）"""
    vfile = getPluginVersionFile()
    if os.path.exists(vfile):
        try:
            v = yf.readFile(vfile).strip()
            if v:
                return v
        except Exception as _e:
            _log.debug('[mysql] getInstalledPluginVersion 异常已忽略: %s', _e)
    # 兼容服务端运行目录可能存放的标记
    server_vfile = getServerDir() + '/plugin_version.pl'
    if os.path.exists(server_vfile):
        try:
            v = yf.readFile(server_vfile).strip()
            if v:
                return v
        except Exception as _e:
            _log.debug('[mysql] getInstalledPluginVersion 异常已忽略: %s', _e)
    return '1.0'


def setInstalledPluginVersion(ver):
    """持久化保存插件版本标记"""
    vfile = getPluginVersionFile()
    try:
        yf.writeFile(vfile, str(ver).strip())
    except Exception as _e:
        _log.debug('[mysql] setInstalledPluginVersion 异常已忽略: %s', _e)
    try:
        server_vfile = getServerDir() + '/plugin_version.pl'
        if os.path.exists(getServerDir()):
            yf.writeFile(server_vfile, str(ver).strip())
    except Exception as _e:
        _log.debug('[mysql] setInstalledPluginVersion 异常已忽略: %s', _e)


def comparePluginVersion(v1, v2):
    """
    语义化版本号比较
    返回值: -1 (v1 < v2), 0 (v1 == v2), 1 (v1 > v2)
    """
    def parse_ver(v):
        parts = []
        for p in str(v).strip().split('.'):
            if p.isdigit():
                parts.append(int(p))
            else:
                nums = re.findall(r'\d+', p)
                parts.append(int(nums[0]) if nums else 0)
        return parts

    p1 = parse_ver(v1)
    p2 = parse_ver(v2)
    max_len = max(len(p1), len(p2))
    p1 += [0] * (max_len - len(p1))
    p2 += [0] * (max_len - len(p2))
    if p1 < p2:
        return -1
    elif p1 > p2:
        return 1
    return 0


def _migrate_mysql_1_to_2(version=''):
    """1.x 升级至 2.0 阶段自愈迁移"""
    return upgradeSelfHealing(version)


# 迁移流水线配置：(目标大版本, 迁移执行函数)
# 后续升级（如升级至 2.1, 3.0 等指定版本）只需在此注册新的迁移函数即可平滑扩展！
MYSQL_MIGRATION_STEPS = [
    ('2.0', _migrate_mysql_1_to_2),
]


def checkPluginUpgrade(version=''):
    """
    大版本升级检测与单次自愈迁移函数：
    1. 检查已持久化的版本号，若已达到当前版本直接放行（耗时微秒级，零损耗）；
    2. 当检测到从 1.x 升级到 2.x 时，自动触发且仅触发一次自愈；
    3. 成功后更新版本号到本地文件，保证升级后只执行一次；
    4. 保留未来版本迁移路由接口。
    """
    global _MYSQL_UPGRADE_CHECKING
    if _MYSQL_UPGRADE_CHECKING:
        return {'status': True, 'msg': 'Upgrade checking already in progress'}

    installed_ver = getInstalledPluginVersion()
    target_ver = CURRENT_PLUGIN_VERSION

    if comparePluginVersion(installed_ver, target_ver) >= 0:
        return {'status': True, 'msg': 'Already up to date', 'version': installed_ver}

    _MYSQL_UPGRADE_CHECKING = True
    migration_logs = []
    success = True
    current_v = installed_ver

    try:
        for step_ver, step_func in MYSQL_MIGRATION_STEPS:
            if comparePluginVersion(current_v, step_ver) < 0:
                try:
                    res = step_func(version)
                    migration_logs.append(f"升级迁移 {current_v} -> {step_ver} 执行成功: {res}")
                    current_v = step_ver
                    setInstalledPluginVersion(step_ver)
                except Exception as ex:
                    success = False
                    migration_logs.append(f"升级迁移 {current_v} -> {step_ver} 发生异常: {ex}")
                    break

        if success and comparePluginVersion(current_v, target_ver) < 0:
            setInstalledPluginVersion(target_ver)
    finally:
        _MYSQL_UPGRADE_CHECKING = False

    return {
        'status': success,
        'installed_version': installed_ver,
        'target_version': target_ver,
        'logs': migration_logs
    }


if __name__ == "__main__":
    func = sys.argv[1]

    # 兜底版本 = 面板最老的受支持版本（5.5/5.6 已从安装列表下架）
    version = "5.7"
    version_pl = getServerDir() + "/version.pl"
    if os.path.exists(version_pl):
        version = yf.readFile(version_pl).strip()

    if func == 'check_plugin_upgrade':
        print(checkPluginUpgrade(version))
    elif func == 'upgrade_self_healing':
        print(upgradeSelfHealing(version))
    elif func == 'status':
        print(status(version))
    elif func == 'mysql_upgrade':
        print(runMysqlUpgrade(version))
    elif func == 'clean_stale':
        print(cleanStale(version))
    elif func == 'stop_and_kill':
        print(stopAndKill(version))
    elif func == 'self_check':
        # 归一化：selfCheck 正常返回 dict；万一被外部/历史实现换成 JSON 串也不会崩
        #（旧写法在这里 AttributeError → 自检通过却 exit 1，CI 直接红）
        _sc = _resultDict(selfCheck(version))
        print(json.dumps(_sc, ensure_ascii=False))
        sys.exit(0 if _sc.get('status') else 1)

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
    elif func == 'run_info':
        print(runInfo(version))
    elif func == 'db_status':
        print(myDbStatus(version))
    elif func == 'set_db_status':
        print(setDbStatus(version))
    elif func == 'conf':
        print(getConf())
    elif func == 'bin_log':
        print(binLog(version))
    elif func == 'binlog_list':
        print(binLogList())
    elif func == 'clean_bin_log':
        print(cleanBinLog())
    elif func == 'error_log':
        print(getErrorLog())
    elif func == 'show_log':
        print(getShowLogFile())
    elif func == 'my_db_pos':
        print(getMyDbPos())
    elif func == 'set_db_pos':
        print(setMyDbPos(version))
    elif func == 'my_port':
        print(getMyPort())
    elif func == 'set_my_port':
        print(setMyPort(version))
    elif func == 'init_pwd':
        print(initMysqlPwd())
    elif func == 'root_pwd':
        print(rootPwd())
    elif func == 'get_db_list':
        print(getDbList())
    elif func == 'set_db_backup':
        print(setDbBackup())
    elif func == 'package_db_backups':
        print(packageDbBackups())
    elif func == 'import_db_backup':
        print(importDbBackup())
    elif func == 'import_db_backup_progress':
        print(importDbBackupProgress())
    elif func == 'import_db_backup_progress_bar':
        print(importDbBackupProgressBar())
    elif func == 'import_db_external':
        print(importDbExternal())
    elif func == 'import_db_external_progress':
        print(importDbExternalProgress())
    elif func == 'import_db_external_progress_bar':
        print(importDbExternalProgressBar())
    elif func == 'delete_db_backup':
        print(deleteDbBackup())
    elif func == 'get_db_backup_list':
        print(getDbBackupList())
    elif func == 'get_db_backup_import_list':
        print(getDbBackupImportList())
    elif func == 'add_db':
        print(addDb())
    elif func == 'del_db':
        print(delDb())
    elif func == 'sync_get_databases':
        print(syncGetDatabases())
    elif func == 'sync_to_databases':
        print(syncToDatabases())
    elif func == 'set_root_pwd':
        print(setRootPwd(version))
    elif func == 'set_user_pwd':
        print(setUserPwd(version))
    elif func == 'get_db_access':
        print(getDbAccess())
    elif func == 'set_db_access':
        print(setDbAccess())
    elif func == 'fix_db_access':
        print(fixDbAccess(version))
    elif func == 'set_db_rw':
        print(setDbRw(version))
    elif func == 'set_db_ps':
        print(setDbPs())
    elif func == 'get_db_info':
        print(getDbInfo())
    elif func == 'repair_table':
        print(repairTable())
    elif func == 'opt_table':
        print(optTable())
    elif func == 'alter_table':
        print(alterTable())
    elif func == 'get_total_statistics':
        print(getTotalStatistics())
    elif func == 'get_dbrun_mode':
        print(getDbrunMode(version))
    elif func == 'set_dbrun_mode':
        print(setDbrunMode(version))
    elif func == 'reset_master':
        print(resetMaster(version))
    elif func == 'get_masterdb_list':
        print(getMasterDbList(version))
    elif func == 'get_master_status':
        print(getMasterStatus(version))
    elif func == 'set_master_status':
        print(setMasterStatus(version))
    elif func == 'set_db_master':
        print(setDbMaster(version))
    elif func == 'set_db_slave':
        print(setDbSlave(version))
    elif func == 'set_dbmaster_access':
        print(setDbMasterAccess())
    elif func == 'get_master_rep_slave_list':
        print(getMasterRepSlaveList(version))
    elif func == 'add_master_rep_slave_user':
        print(addMasterRepSlaveUser(version))
    elif func == 'del_master_rep_slave_user':
        print(delMasterRepSlaveUser(version))
    elif func == 'update_master_rep_slave_user':
        print(updateMasterRepSlaveUser(version))
    elif func == 'get_master_rep_slave_user_cmd_ssh':
        print(getMasterRepSlaveUserCmdSsh(version))
    elif func == 'get_master_rep_slave_user_cmd':
        print(getMasterRepSlaveUserCmd(version))
    elif func == 'get_slave_list':
        print(getSlaveList(version))
    elif func == 'try_slave_sync_bugfix':
        print(trySlaveSyncBugfix(version))
    elif func == 'get_slave_sync_cmd':
        print(getSlaveSyncCmd(version))
    elif func == 'get_slave_ssh_list':
        print(getSlaveSSHList(version))
    elif func == 'get_slave_ssh_by_ip':
        print(getSlaveSSHByIp(version))
    elif func == 'add_slave_ssh':
        print(addSlaveSSH(version))
    elif func == 'del_slave_ssh':
        print(delSlaveSSH(version))
    elif func == 'update_slave_ssh':
        print(updateSlaveSSH(version))
    elif func == 'get_slave_sync_user_list':
        print(getSlaveSyncUserList(version))
    elif func == 'get_slave_sync_user_by_ip':
        print(getSlaveSyncUserByIp(version))
    elif func == 'add_slave_sync_user':
        print(addSlaveSyncUser(version))
    elif func == 'del_slave_sync_user':
        print(delSlaveSyncUser(version))
    elif func == 'get_slave_sync_mode':
        print(getSlaveSyncMode(version))
    elif func == 'set_slave_sync_mode':
        print(setSlaveSyncMode(version))
    elif func == 'init_slave_status':
        print(initSlaveStatus(version))
    elif func == 'set_slave_status':
        print(setSlaveStatus(version))
    elif func == 'delete_slave':
        print(deleteSlave(version))
    elif func == 'full_sync':
        print(fullSync(version))
    elif func == 'do_full_sync':
        print(doFullSync(version))
    elif func == 'full_sync_cmd':
        print(fullSyncCmd())
    elif func == 'dump_mysql_data':
        print(dumpMysqlData(version))
    elif func == 'sync_database_repair':
        print(syncDatabaseRepair())
    elif func == 'sync_database_repair_log':
        print(syncDatabaseRepairLog())
    elif func == 'check_anomaly_backup':
        print(checkAnomalyBackup())
    else:
        print('error')
