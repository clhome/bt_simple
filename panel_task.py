# coding: utf-8

# ---------------------------------------------------------------------------------
# 御风面板（bt_simple）
# ---------------------------------------------------------------------------------
# copyright (c) 2018-∞(https://github.com/midoks/mdserver-web) All rights reserved.
# copyright (c)2026-∞(https://github.com/clhome/bt_simple) All rights reserved.
# ---------------------------------------------------------------------------------
# Author: midoks &yufeng tec
# ---------------------------------------------------------------------------------

# ---------------------------------------------------------------------------------
# 计划任务
# ---------------------------------------------------------------------------------

import sys
import os
import re
import json
import time
import signal
import threading

web_dir = os.getcwd() + "/web"
os.chdir(web_dir)
sys.path.append(web_dir)

import core.yf as yf
import thisdb
import logging

try:
    import fcntl
except ImportError:
    fcntl = None

_log = logging.getLogger('yf.panel_task')

_PANEL_TASK_LOCK_FP = None


def acquirePanelTaskSingletonLock():
    """获取 panel_task.py 守护进程的独占文件锁，杜绝双实例并发冲突。"""
    global _PANEL_TASK_LOCK_FP
    try:
        lock_file_getter = getattr(yf, 'getPanelTaskLockFile', None)
        if callable(lock_file_getter):
            lock_file = lock_file_getter()
        else:
            lock_file = os.path.join(yf.getYfLogs(), 'panel_task_daemon.lock')
    except Exception as _e:
        _log.warning('[panel_task] 计算单例锁文件路径异常: %s', _e)
        return True

    lock_dir = os.path.dirname(lock_file)
    if not os.path.exists(lock_dir):
        try:
            os.makedirs(lock_dir, exist_ok=True)
        except Exception as _e:
            _log.debug('[panel_task] 创建单例锁目录异常: %s', _e)

    try:
        _PANEL_TASK_LOCK_FP = open(lock_file, 'a+', encoding='utf-8')
    except Exception as _e:
        _log.warning('[panel_task] 打开单例锁文件失败: %s（回退 PID 检测）', _e)
        _PANEL_TASK_LOCK_FP = None

    if _PANEL_TASK_LOCK_FP and fcntl and hasattr(fcntl, 'flock') and hasattr(fcntl, 'LOCK_EX') and hasattr(fcntl, 'LOCK_NB'):
        try:
            fcntl.flock(_PANEL_TASK_LOCK_FP.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except (IOError, OSError):
            _log.warning('[panel_task] 检测到已有 panel_task 实例在运行（flock 互斥），本实例安全退出。')
            try:
                _PANEL_TASK_LOCK_FP.close()
            except Exception as _e:
                _log.debug('[panel_task] 关闭单例锁文件异常: %s', _e)
            _PANEL_TASK_LOCK_FP = None
            return False

    # Windows / 非 flock 平台回退到 PID 检查
    try:
        pid_file = yf.getPanelTaskPidFile()
        if os.path.exists(pid_file):
            with open(pid_file, 'r', encoding='utf-8') as f:
                c = f.read().strip()
            if c.isdigit():
                existing_pid = int(c)
                if existing_pid > 1 and existing_pid != os.getpid():
                    if yf.checkPid(existing_pid):
                        _log.warning('[panel_task] 检测到已有 panel_task 实例在运行（PID %s），本实例安全退出。', existing_pid)
                        return False
    except Exception as _ex:
        _log.debug('[panel_task] 单例 PID 检测异常: %s', _ex)

    return True


def releasePanelTaskSingletonLock():
    """释放 panel_task.py 单例锁。"""
    global _PANEL_TASK_LOCK_FP
    if _PANEL_TASK_LOCK_FP:
        try:
            if fcntl and hasattr(fcntl, 'flock') and hasattr(fcntl, 'LOCK_UN'):
                fcntl.flock(_PANEL_TASK_LOCK_FP.fileno(), fcntl.LOCK_UN)
            _PANEL_TASK_LOCK_FP.close()
        except Exception as _e:
            _log.debug('[panel_task] 释放单例锁异常: %s', _e)
        _PANEL_TASK_LOCK_FP = None


# ---------------------------------------------------------------------------------
# 事件驱动唤醒（第 0 层空转治理）
# 原实现：重型任务线程固定每 3 秒醒来检查任务表，空闲时纯空转。
# 新实现：Web 侧 yf.triggerTask()/restartPanel() 写入触发文件后，再通过 SIGUSR1
#         唤醒本进程，线程无任务时阻塞等待，仅在兜底超时或收到信号时醒来。
#         非 Linux / 无 SIGUSR1 环境下自动退化为短间隔轮询，功能不回退。
# ---------------------------------------------------------------------------------
_TASK_WAKE_EVENT = threading.Event()      # 唤醒重型任务队列线程
_WATCHDOG_WAKE_EVENT = threading.Event()  # 唤醒看门狗（restart.pl 等文件型触发）
_SHUTDOWN_EVENT = threading.Event()       # 优雅退出事件（SIGTERM / SIGINT）
_WAKE_SIGNAL_ENABLED = False


def _on_wake_signal(signum, frame):
    _TASK_WAKE_EVENT.set()
    _WATCHDOG_WAKE_EVENT.set()


def _on_shutdown_signal(signum, frame):
    _SHUTDOWN_EVENT.set()
    _TASK_WAKE_EVENT.set()
    _WATCHDOG_WAKE_EVENT.set()


def setupWakeSignal():
    global _WAKE_SIGNAL_ENABLED
    # 注册 SIGTERM / SIGINT 优雅退出，确保 finally 清理 PID 文件与单例锁
    for _sig_name in ('SIGTERM', 'SIGINT'):
        _sig = getattr(signal, _sig_name, None)
        if _sig is not None:
            try:
                signal.signal(_sig, _on_shutdown_signal)
            except Exception as _e:
                _log.debug('[panel_task] 注册退出信号 %s 失败: %s', _sig_name, _e)
    if not hasattr(signal, 'SIGUSR1'):
        _WAKE_SIGNAL_ENABLED = False
        return False
    try:
        signal.signal(signal.SIGUSR1, _on_wake_signal)
        _WAKE_SIGNAL_ENABLED = True
    except Exception:
        _WAKE_SIGNAL_ENABLED = False
    return _WAKE_SIGNAL_ENABLED


def writePanelTaskPidFile():
    try:
        with open(yf.getPanelTaskPidFile(), 'w') as f:
            f.write(str(os.getpid()))
    except Exception as _e:
        _log.debug('[panel_task] 写任务守护 PID 文件失败: %s', _e)


def removePanelTaskPidFile():
    try:
        pid_file = yf.getPanelTaskPidFile()
        if os.path.exists(pid_file):
            os.remove(pid_file)
    except Exception as _e:
        _log.debug('[panel_task] 清理任务守护 PID 文件失败: %s', _e)

g_log_file = yf.getPanelTaskExecLog()
if not os.path.exists(g_log_file):
    try:
        with open(g_log_file, 'a'):
            pass
    except Exception as _e:
        _log.debug('[panel_task] 创建任务日志文件失败: %s', _e)

# 任务最大运行时长（秒）：避免卡死任务永久堵死队列，超时则杀进程组并标记失败。
# 取一个足够宽裕的上限（编译/大库导入等重活仍能跑完），只堵“永不返回”。
TASK_MAX_RUNTIME = 7200        # execshell 类任务（含软件编译安装）
DOWNLOAD_MAX_RUNTIME = 3600    # download 类任务


def _isPhpInstallTask(cmd):
    """任务是不是某个 PHP 渠道的**安装 / 卸载**？

    为什么要在任务结束时看这个：首页安全卡片的快照最长能活 26 小时，而装/卸 PHP
    不会自动删它。用户卸了 PHP 7.4，卡片却继续报「PHP 74 (apt) 7.4.33 存在风险」
    （真机现场）。在任务**跑完**后删快照，下一次拉卡片就会重新巡检。
    """
    low = str(cmd or '').lower().replace('\\', '/')
    if '/plugins/php' not in low:
        return False
    return (' install ' in low) or (' uninstall' in low) or ('update' in low)


def _dropPhpSecSnapshot():
    """删掉首页安全巡检快照（删失败不影响任务结果，只记日志）。"""
    try:
        path = yf.getPanelDir() + '/data/php_sec_scan.json'
        if os.path.exists(path):
            os.remove(path)
    except OSError as e:
        _log.debug('[panel_task] 删除 PHP 巡检快照失败: %s', e)


def execShell(cmdstring, cwd=None, timeout=None, shell=True, task_id=None):
    import subprocess
    import time
    
    if shell and isinstance(cmdstring, str):
        try:
            cmdstring = yf.sanitizeCmdScripts(cmdstring, cwd=cwd)
        except Exception as _e:
            _log.debug('[panel_task] 清洗命令脚本 CRLF 失败: %s', _e)

    # 启动进程，捕获 stdout 并将 stderr 重定向到 stdout
    sub_kwargs = {
        'cwd': cwd,
        'stdin': subprocess.PIPE,
        'stdout': subprocess.PIPE,
        'stderr': subprocess.STDOUT,
        'shell': shell,
        'bufsize': 0
    }
    if not yf.isAppleSystem() and os.name != 'nt':
        sub_kwargs['start_new_session'] = True

    sub = subprocess.Popen(cmdstring, **sub_kwargs)

    # 超时看门狗：到点杀掉整个进程组（setsid 后子进程及其派生进程同组）
    timed_out = {'v': False}

    def _kill_tree():
        try:
            if hasattr(os, 'killpg') and not yf.isAppleSystem() and os.name != 'nt':
                os.killpg(os.getpgid(sub.pid), signal.SIGKILL)
            else:
                sub.kill()
        except Exception as _e:
            _log.debug('[panel_task] 终止进程树失败: %s', _e)
            try:
                sub.kill()
            except Exception as _e2:
                _log.debug('[panel_task] 兜底 kill 也失败: %s', _e2)

    if timeout and timeout > 0:
        def _watchdog():
            try:
                sub.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out['v'] = True
                _kill_tree()
            except Exception as _e:
                _log.debug('[panel_task] 等待子进程异常: %s', _e)

        _wt = threading.Thread(target=_watchdog, name='PanelTaskTimeoutWatchdog')
        _wt.daemon = True
        _wt.start()

    cur_task_pid_file = os.path.join(yf.getPanelDir(), 'tmp', 'panel_task_sub.pid')
    if task_id:
        try:
            with open(cur_task_pid_file, 'w', encoding='utf-8') as pf:
                pf.write(f"{task_id}:{sub.pid}")
        except Exception as _e:
            _log.debug('[panel_task] 写当前任务 PID 文件失败: %s -> %s', cur_task_pid_file, _e)

    try:
        log_file_handle = open(g_log_file, 'w', encoding='utf-8')
    except Exception as _e:
        _log.debug('[panel_task] 打开全局任务日志失败: %s', _e)
        log_file_handle = None

    task_log_handle = None
    if task_id:
        task_log_file = yf.getPanelDir() + '/tmp/panelTask_{}.log'.format(task_id)
        task_log_dir = os.path.dirname(task_log_file)
        if not os.path.exists(task_log_dir):
            try:
                os.makedirs(task_log_dir, exist_ok=True)
            except Exception as _e:
                _log.debug('[panel_task] 创建任务日志目录失败: %s', _e)
        try:
            task_log_handle = open(task_log_file, 'w', encoding='utf-8')
        except Exception as _e:
            _log.debug('[panel_task] 打开任务专属日志失败: %s -> %s', task_log_file, _e)

    last_flush_time = time.time()
    # 实时读取
    while True:
        line_bytes = sub.stdout.readline()
        if not line_bytes and sub.poll() is not None:
            break
        if line_bytes:
            try:
                line = line_bytes.decode('utf-8', 'ignore')
            except Exception as e:
                line = str(line_bytes)
            
            # 时间样式 [yymmdd HH:MM]，例如 [260522 14:22]
            time_str = time.strftime('[%y%m%d %H:%M] ')
            if log_file_handle:
                try:
                    if line.strip():
                        log_file_handle.write(time_str + line)
                    else:
                        log_file_handle.write(line)
                except Exception as _e:
                    _log.debug('[panel_task] 写全局任务日志失败: %s', _e)
            if task_log_handle:
                try:
                    if line.strip():
                        task_log_handle.write(time_str + line)
                    else:
                        task_log_handle.write(line)
                except Exception as _e:
                    _log.debug('[panel_task] 写任务专属日志失败: %s', _e)

            now = time.time()
            if now - last_flush_time >= 0.5:
                if log_file_handle:
                    try:
                        log_file_handle.flush()
                    except Exception as _e:
                        _log.debug('[panel_task] flush 全局日志失败: %s', _e)
                if task_log_handle:
                    try:
                        task_log_handle.flush()
                    except Exception as _e:
                        _log.debug('[panel_task] flush 任务日志失败: %s', _e)
                last_flush_time = now

    if log_file_handle:
        try:
            log_file_handle.flush()
            log_file_handle.close()
        except Exception as _e:
            _log.debug('[panel_task] 关闭全局任务日志失败: %s', _e)
    if task_log_handle:
        try:
            task_log_handle.close()
        except Exception as _e:
            _log.debug('[panel_task] 关闭任务专属日志失败: %s', _e)

    if task_id:
        try:
            if os.path.exists(cur_task_pid_file):
                os.remove(cur_task_pid_file)
        except Exception as _e:
            _log.debug('[panel_task] 清理当前任务 PID 文件失败: %s', _e)

    if timed_out['v']:
        # 超时被杀：向任务日志明确告知，上游据此置为失败而不是误判为成功
        msg = '\n[Error] 任务执行超时（超过 %s 秒），已强制终止!\n' % timeout
        writeLogs(msg, task_id=task_id)
        try:
            sub.wait(timeout=5)
        except Exception as _e:
            _log.debug('[panel_task] 超时后等待子进程退出失败: %s', _e)
        for _pipe in (sub.stdout, sub.stdin):
            try:
                if _pipe:
                    _pipe.close()
            except Exception as _e:
                _log.debug('[panel_task] 关闭超时任务管道失败: %s', _e)
        return ('timeout', msg)

    for _pipe in (sub.stdout, sub.stdin):
        try:
            if _pipe:
                _pipe.close()
        except Exception as _e:
            _log.debug('[panel_task] 关闭任务管道失败: %s', _e)
    return (str(sub.returncode), '')


def writeLogs(data, task_id=None):
    # 写输出日志
    try:
        fp = open(g_log_file, 'w+')
        fp.write(data)
        fp.close()
    except Exception as _e:
        _log.debug('[panel_task] 覆盖写全局任务日志失败: %s', _e)
    if task_id:
        task_log_file = yf.getPanelDir() + '/tmp/panelTask_{}.log'.format(task_id)
        task_log_dir = os.path.dirname(task_log_file)
        if not os.path.exists(task_log_dir):
            try:
                os.makedirs(task_log_dir, exist_ok=True)
            except Exception as _e:
                _log.debug('[panel_task] 创建任务日志目录失败: %s', _e)
        try:
            with open(task_log_file, 'a+', encoding='utf-8') as f:
                f.write(data + "\n")
        except Exception as _e:
            _log.debug('[panel_task] 追加写任务日志失败: %s', _e)

def _make_safe_redirect_handler():
    """构造一个对每次跳转都重新做 SSRF 校验的重定向处理器。

    原实现只对初始 URL 做了 urlguard 校验，但 urllib 默认跟随 302/301，
    攻击者可用公网 URL 302 跳 http://169.254.169.254/ 绕过校验。
    """
    import urllib.request as _ur
    import urllib.error as _ue
    from utils.urlguard import validate_url as _validate

    class _SafeRedirectHandler(_ur.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            _ok, _err, _meta = _validate(newurl, resolve=True)
            if not _ok:
                raise _ue.HTTPError(newurl, code,
                                    'redirect blocked: %s' % _err, headers, fp)
            return super(_SafeRedirectHandler, self).redirect_request(
                req, fp, code, msg, headers, newurl)

    return _SafeRedirectHandler()


def downloadFile(url, filename, task_id=None):
    # 下载文件
    try:
        import urllib
        import urllib.request
        from urllib.parse import urlparse

        url = str(url).strip()
        parsed = urlparse(url)
        if parsed.scheme.lower() not in ('http', 'https'):
            writeLogs(f"Security Error: Download protocol '{parsed.scheme}' not allowed.", task_id)
            return False

        # SSRF 防护：拒绝解析到内网/回环/保留地址的下载地址
        try:
            from utils.urlguard import validate_url
            _ok, _err, _meta = validate_url(url, resolve=True)
            if not _ok:
                writeLogs(f"Security Error: {_err}", task_id)
                return False
        except Exception as _ue:
            writeLogs(f"Security Error: URL security check failed: {_ue}", task_id)
            return False

        target_dir = os.path.dirname(os.path.abspath(filename))
        if not os.path.exists(target_dir):
            os.makedirs(target_dir, exist_ok=True)

        headers = ('User-Agent', 'Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/87.0.4280.88 Safari/537.36')
        # 每次跳转重新做 SSRF 校验；超时改为局部参数（不再污染整个进程的 socket 默认超时）
        opener = urllib.request.build_opener(_make_safe_redirect_handler())
        opener.addheaders = [headers]

        resp = opener.open(url, timeout=300)
        try:
            total = resp.headers.get('Content-Length')
            total = int(total) if (total and str(total).isdigit()) else 0
        except Exception:
            total = 0

        used = 0
        last_pre = -1
        last_time = 0.0
        deadline = time.time() + DOWNLOAD_MAX_RUNTIME
        try:
            with open(filename, 'wb') as out:
                while True:
                    if time.time() > deadline:
                        writeLogs('[Error] 下载超时（超过 %s 秒），已终止!' % DOWNLOAD_MAX_RUNTIME, task_id)
                        return False
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
                    used += len(chunk)
                    now = time.time()
                    if total:
                        pre = int(100.0 * used / total)
                        # 节流：进度变化 >= 1% 或距上次写入超过 1 秒
                        if pre != last_pre or (now - last_time >= 1.0):
                            writeLogs(json.dumps({'total': total, 'used': used, 'pre': pre}), task_id)
                            last_pre = pre
                            last_time = now
        finally:
            try:
                resp.close()
            except Exception as _e:
                _log.debug('[panel_task] 关闭 HTTP 响应失败: %s', _e)

        if not yf.isAppleSystem():
            try:
                import pwd
                import grp
                uid = pwd.getpwnam('www').pw_uid
                gid = grp.getgrnam('www').gr_gid
                os.chown(filename, uid, gid)
            except Exception as _e:
                _log.debug('[panel_task] os.chown 失败，回退 execShell: %s', _e)
                yf.execShell(['chown', 'www:www', filename], shell=False)

        writeLogs(filename + ' download success!', task_id)
        return True
    except Exception as e:
        writeLogs(str(e), task_id)
        return False

_STALE_TASKS_RECOVERED = False


def _is_task_subprocess_alive(task_id):
    """检查 panel_task_sub.pid 中记录的子进程是否仍在存活，避免重跑仍在执行的任务。"""
    try:
        cur_task_pid_file = os.path.join(yf.getPanelDir(), 'tmp', 'panel_task_sub.pid')
        if not os.path.exists(cur_task_pid_file):
            return False
        content = yf.readFile(cur_task_pid_file).strip()
        if not content or ':' not in content:
            return False
        t_id, p_id = content.split(':', 1)
        if str(t_id).strip() != str(task_id) or not p_id.strip().isdigit():
            return False
        pid = int(p_id.strip())
        if pid <= 1:
            return False
        return bool(yf.checkPid(pid))
    except Exception as _e:
        _log.debug('[panel_task] 检查任务子进程存活状态异常: %s', _e)
        return False


def runPanelTask():
    global _STALE_TASKS_RECOVERED
    # 站点过期检查
    siteEdateCheck()

    lock_file = yf.getTriggerTaskLockFile()
    try:
        if os.path.exists(lock_file):
            # 仅在守护进程启动后的首次调度时恢复上次异常中断遗留的 -1 任务；
            # 恢复前先核查子进程是否仍在存活，杜绝并发重跑同一 task_id 并截断日志造成空洞。
            if not _STALE_TASKS_RECOVERED:
                _STALE_TASKS_RECOVERED = True
                bash_list = thisdb.getTaskList(status=-1)
                for task in bash_list:
                    if _is_task_subprocess_alive(task['id']):
                        _log.warning('[panel_task] 任务 %s 子进程仍在运行，跳过重置状态', task['id'])
                        continue
                    thisdb.setTaskStatus(task['id'], 0)

            run_list = thisdb.getTaskList(status=0)
            for run_task in run_list:
                try:
                    start = int(time.time())
                    thisdb.setTaskData(run_task['id'], start=start)
                    thisdb.setTaskStatus(run_task['id'], -1)

                    success = False
                    if run_task['type'] == 'download':
                        argv = run_task['cmd'].split('|yf|')
                        success = downloadFile(argv[0], argv[1], task_id=run_task['id'])
                    elif run_task['type'] == 'execshell':
                        res = execShell(run_task['cmd'], timeout=TASK_MAX_RUNTIME, task_id=run_task['id'])
                        if res and res[0] == '0':
                            success = True
                        else:
                            success = False
                            writeLogs(f"\n[Error] 任务执行失败，退出代码: {res[0] if res else 'unknown'}", task_id=run_task['id'])

                    end = int(time.time())
                    thisdb.setTaskData(run_task['id'], end=end)
                    status = 1 if success else 2
                    thisdb.setTaskStatus(run_task['id'], status)
                    # PHP 装/卸完（无论成败）：让首页安全卡片下次拉取时重新巡检（原因见函数注释）
                    if _isPhpInstallTask(run_task.get('cmd')):
                        _dropPhpSecSnapshot()
                except Exception as task_err:
                    _log.error('[panel_task] 执行任务异常 (id=%s): %s', run_task.get('id'), task_err)
                    try:
                        thisdb.setTaskStatus(run_task['id'], 2)
                        thisdb.setTaskData(run_task['id'], end=int(time.time()))
                    except Exception as _status_err:
                        _log.warning('[panel_task] 标记任务失败状态异常 (id=%s): %s', run_task.get('id'), _status_err)
    except Exception as e:
        print('runPanelTask:', yf.getTracebackInfo())
    finally:
        try:
            if os.path.exists(lock_file) and thisdb.getTaskUnexecutedCount() < 1:
                os.remove(lock_file)
        except Exception as _e:
            _log.debug('[panel_task] 移除触发锁文件异常: %s', _e)

# 网站到期处理
def siteEdateCheck():
    try:
        from utils.site import sites as YfSites
        website_edate = thisdb.getOption('website_edate', default='0000-00-00')
        now_time_ymd = time.strftime('%Y-%m-%d', time.localtime())

        if website_edate == now_time_ymd:
            return False
        site_list = thisdb.getSitesEdateList(now_time_ymd)
        for site in site_list:
            YfSites.instance().stop(site['id'])
        thisdb.setOption('website_edate', now_time_ymd)
    except Exception as e:
        print('siteEdateCheck:',yf.getTracebackInfo())

# 任务队列
def startPanelTask_step():
    try:
        runPanelTask()
    except Exception as e:
        print('startPanelTask:', yf.getTracebackInfo())

def systemTask_step():
    # 系统监控任务
    from utils.system import monitor
    try:
        monitor_status = thisdb.getOption('monitor_status',type='monitor',default='open')
        if monitor_status == 'open':
            monitor.instance().run()
    except Exception as ex:
        print('systemTask:',yf.getTracebackInfo())


def panelPluginStatusCheck_step():
    # 插件状态缓存
    from utils.plugin import plugin
    try:
        plugin.instance().autoCachePluginStatus()
    except Exception as ex:
        print('panelPluginStatusCheck:',yf.getTracebackInfo())

# -------------------------------------- PHP监控 start --------------------------------------------- #
# 502错误检查步进
def check502Task_step():
    check_file = yf.getPanelDir() + '/data/502Task.pl'
    try:
        if os.path.exists(check_file):
            check502()
    except Exception as e:
        print('check502Task:', yf.getTracebackInfo())

def check502():
    try:
        server_dir = yf.getServerDir()
        php_dir = server_dir + '/php'
        verlist = []
        if os.path.exists(php_dir):
            for name in os.listdir(php_dir):
                # 仅守护拥有编译版二进制的版本，避免 APT 插件创建的空目录误入列表
                if name.isdigit() and os.path.isdir(php_dir + '/' + name) and os.path.exists(php_dir + '/' + name + '/sbin/php-fpm'):
                    verlist.append(name)
        verlist.sort()
        
        for ver in verlist:
            if checkPHPVersion(ver):
                continue
            if startPHPVersion(ver):
                print('检测到PHP-' + ver + '处理异常,已自动修复!')
                yf.writeLog('PHP守护程序', '检测到PHP-' + ver + '处理异常,已自动修复!')

    except Exception as e:
        yf.writeLog('PHP守护程序', '自动修复异常:'+str(e))


# 处理指定PHP版本
def startPHPVersion(version):
    server_dir = yf.getServerDir()
    try:
        # system
        phpService = yf.systemdCfgDir() + '/php' + version + '.service'
        if os.path.exists(phpService):
            yf.execShell(["systemctl", "restart", "php" + version], shell=False, timeout=yf.EXEC_SERVICE_TIMEOUT)
            if checkPHPVersion(version):
                return True

        # initd
        fpm = server_dir + '/php/init.d/php' + version
        php_path = server_dir + '/php/' + version + '/sbin/php-fpm'
        if not os.path.exists(php_path):
            if os.path.exists(fpm):
                try:
                    os.remove(fpm)
                except Exception as _e:
                    _log.debug('[panel_task] 清理 fpm 文件失败: %s', _e)
            return False

        if not os.path.exists(fpm):
            return False

        # 尝试重载服务
        yf.execShell([fpm, 'reload'], shell=False, timeout=yf.EXEC_SERVICE_TIMEOUT)
        if checkPHPVersion(version):
            return True
        # 尝试重启服务
        cgi = '/tmp/php-cgi-' + version + '.sock'
        pid = server_dir + '/php/' + version + '/var/run/php-fpm.pid'
        
        # 安全且高效地杀死该版本的 php 进程，代替多管道 grep/awk
        yf.execShell(['pkill', '-9', '-f', 'php/' + version], shell=False)
        time.sleep(0.5)
        
        # 原生删除 socket 和 pid 文件
        for temp_file in [cgi, pid]:
            if os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except Exception as _e:
                    _log.debug('[panel_task] 清理 PHP-FPM 临时文件失败: %s -> %s', temp_file, _e)
                    
        yf.execShell([fpm, 'start'], shell=False, timeout=yf.EXEC_SERVICE_TIMEOUT)
        if checkPHPVersion(version):
            return True

        # 检查是否正确启动
        if os.path.exists(cgi):
            return True
    except Exception as e:
        print('startPHPVersion:',yf.getTracebackInfo())
        yf.writeLog('PHP守护程序', '自动修复异常:'+str(e))
        return False


def checkPHPVersion(version):
    # 检查指定PHP版本
    try:
        sock = yf.getFpmAddress(version)
        data = yf.requestFcgiPHP(sock, '/phpfpm_status_' + version + '?json')
        result = str(data, encoding='utf-8')
    except Exception as e:
        result = 'Bad Gateway'
    # 检查openresty
    if result.find('Bad Gateway') != -1:
        return False
    if result.find('HTTP Error 404: Not Found') != -1:
        return False

    # 检查Web服务是否启动
    if result.find('Connection refused') != -1:
        return False
    return True

# -------------------------------------- PHP监控 end --------------------------------------------- #


# --------------------------------------OpenResty Auto Restart Start --------------------------------------------- #
# 解决acme.sh续签后,未起效。
def openrestyAutoRestart_step():
    try:
        odir = yf.getServerDir() + '/openresty'
        if not os.path.exists(odir):
            return
        yf.opWeb('reload')
    except Exception as e:
        yf.writeLog('OpenResty检测', '自动修复异常:'+str(e))
# --------------------------------------OpenResty Auto Restart End   --------------------------------------------- #


# ------------------------------------  OpenResty Restart At Once Start ------------------------------------------ #
def openrestyRestartAtOnce_step():
    restart_nginx_tip = yf.getPanelDir()+'/data/restart_nginx.pl'
    if os.path.exists(restart_nginx_tip):
        os.remove(restart_nginx_tip)
        yf.opWeb('reload')
# -----------------------------------   OpenResty Restart At Once End   ------------------------------------------ #


# --------------------------------------Panel Restart Start   --------------------------------------------- #
def restartPanelService_step():
    restart_tip = yf.getPanelDir()+'/data/restart.pl'
    if os.path.exists(restart_tip):
        print("restart panel")
        os.remove(restart_tip)
        yf.panelCmd('restart_panel')
# --------------------------------------Panel Restart End   --------------------------------------------- #


# -------------------------------------- 面板自身库备份 Start ------------------------------------------ #
# 测评报告 P1 第 7 条：面板自身的 data/panel.db 此前没有任何定时备份 —— 站点/数据库有计划
# 任务备份（scripts/backup.py，由用户创建的任务触发），deploy.sh 升级前也会打包整个面板目录，
# 但日常运行中面板库本身没有任何回滚点：误删、写坏、磁盘故障都无处可退。
#
# 为什么必须用 SQLite 在线备份 API 而不是文件复制（cp / shutil.copyfile）：
# 面板库**当前跑在 SQLite 默认的 rollback journal 上**（`PRAGMA journal_mode` 的默认值
# `delete`）：`web/core/resources.py::get_sqlite_pragmas()` 只下发 synchronous /
# cache_size / busy_timeout，**不设** `journal_mode`，也不开 mmap。历史上曾显式用过
# WAL，已因 `panel.db-shm` 的共享内存被重置/截断时持映射进程会 **SIGBUS 静默死亡**
# 而回退（详见该函数 docstring；`web/core/db.py::_applyPragmas()` 与
# `web/core/migrations/runner.py::_pragmas()` 的兜底分支也是同一口径）。
# 即使当下没有 `-wal` 文件，**也不能**直接复制库文件：
#   * rollback journal 期间主库是被**就地改写**的（先把旧页写进 -journal，再改主库），
#     复制过程若与写事务重叠，拷到的是「写到一半」的页 —— 撕裂快照，恢复后表现为
#     随机表损坏或数据错位；
#   * 而且 WAL 是**写进库文件头**的持久模式：只要有一次连接把面板库切到 WAL（用户用
#     `sqlite3` 命令行、其它工具、或以后的代码改动），后续所有连接都会继续跑在 WAL 下，
#     已提交但尚未 checkpoint 的事务**只存在于 panel.db-wal 里**。实测：刚建表并提交的
#     小库，主文件里连表都没有（内容全在 -wal）。直接复制主库文件得到的是「缺最近事务」
#     的旧快照，恢复后表现为数据静默丢失；把 -wal/-shm 一起拷又会与主库版本不匹配而损坏。
# `sqlite3.Connection.backup()` 走 SQLite 自己的页级在线备份协议（读一致快照、
# journal / WAL 两种模式都按同一套逻辑处理），不阻塞业务写入，拿到的必然是一致快照 ——
# 这也是不管将来是否重新启用 WAL，备份路径都不用改的原因。
#
# 备份目录选 `yf.getBackupDir()/panel_db`（默认 /www/backup/panel_db）：
#   * 与站点备份 `<backup>/site`、数据库备份 `<backup>/database` 同源同盘，沿用用户在面板里
#     配置的 `backup_path`，一并被运维的 /www/backup 备份与迁移流程覆盖；
#   * 不放进 `data/`：备份必须与「可能被写坏的库」分开存放，否则磁盘/目录级故障会一起丢。
#
# 保留份数取 14：备份按天做（每日一份），14 份 ≈ 两周回滚窗口 —— 面板库通常只有几 MB，
# 两周的副本成本可以忽略，而「几天后才发现数据不对」是最常见的场景。
PANEL_DB_BACKUP_KEEP = 14            # 保留最近 14 份（每日一份 ≈ 两周回滚窗口）
PANEL_DB_BACKUP_INTERVAL = 86400     # 每天备份一次
PANEL_DB_BACKUP_PREFIX = 'panel_db_'
PANEL_DB_BACKUP_SUFFIX = '.db'


def getPanelDbBackupDir():
    # 面板自身库的备份目录（用户改了 backup_path 就跟着走）
    return yf.getBackupDir() + '/panel_db'


def cleanupPanelDbBackups(backup_dir, keep):
    """只清理本模块自己命名的备份，保留最近 keep 份，返回被删除的文件列表。

    **绝不用通配符删别的文件**：先按 `PANEL_DB_BACKUP_PREFIX*PANEL_DB_BACKUP_SUFFIX`
    精确匹配文件名，再确认匹配到的是普通文件（不是目录/软链），最后按修改时间
    从新到旧保留 keep 份。`keep` 之外的候选一个都不碰。
    """
    removed = []
    try:
        names = os.listdir(backup_dir)
    except OSError as e:
        _log.warning('[panel_db_backup] 无法列出备份目录 %s: %s', backup_dir, e)
        return removed

    backups = []
    for name in names:
        if not (name.startswith(PANEL_DB_BACKUP_PREFIX) and name.endswith(PANEL_DB_BACKUP_SUFFIX)):
            continue
        path = os.path.join(backup_dir, name)
        if not os.path.isfile(path):
            continue
        backups.append((os.path.getmtime(path), path))

    backups.sort(reverse=True)
    for _mtime, path in backups[keep:]:
        try:
            os.remove(path)
            removed.append(path)
        except OSError as e:
            _log.warning('[panel_db_backup] 清理过期备份失败: %s -> %s', path, e)
    return removed


def backupPanelDb(db_file=None, backup_dir=None, keep=None):
    """在线备份面板自身库，返回 `(是否成功, 备份文件路径 或 失败原因)`。

    默认落点即生产路径（`<面板>/data/panel.db` → `yf.getBackupDir()/panel_db`）；
    留出覆盖口是为了让用例/排障能在临时目录里验证，不必碰真实面板库。

    本函数**不抛异常**：它跑在通道 1 看门狗线程上，异常抛出去会打断同一轮里其它
    自愈任务，而且失败信息也不会有任何记录。失败一律以 `(False, 原因)` 返回。

    恢复步骤见 README「面板自身数据库自动备份与恢复」小节，以及本文件末尾注释。
    """
    tmp_target = None
    try:
        import sqlite3

        if keep is None:
            keep = PANEL_DB_BACKUP_KEEP
        keep = int(keep)
        if keep < 1:
            keep = 1

        db_file = db_file or (yf.getPanelDataDir() + '/panel.db')
        backup_dir = backup_dir or getPanelDbBackupDir()

        if not os.path.isfile(db_file):
            return (False, '面板库不存在: %s' % db_file)

        os.makedirs(backup_dir, exist_ok=True)
        filename = PANEL_DB_BACKUP_PREFIX + time.strftime('%Y%m%d_%H%M%S') + PANEL_DB_BACKUP_SUFFIX
        target = os.path.join(backup_dir, filename)
        tmp_target = target + '.tmp'

        # timeout=30 与面板自身的 PRAGMA busy_timeout 一致：业务写入持锁时等它，
        # 而不是立刻报 database is locked。
        src_conn = sqlite3.connect(db_file, timeout=30)
        try:
            dst_conn = sqlite3.connect(tmp_target, timeout=30)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()

        # 先写临时名再原子改名：中断/崩溃不会在备份目录里留下「半个库」——
        # 半截备份比没有备份更危险（看起来像备份，真恢复时才炸）。
        os.replace(tmp_target, target)
        tmp_target = None
        cleanupPanelDbBackups(backup_dir, keep)
        return (True, target)
    except Exception as e:
        if tmp_target and os.path.exists(tmp_target):
            try:
                os.remove(tmp_target)
            except OSError as _e:
                _log.debug('[panel_db_backup] 清理失败残留 %s 失败: %s', tmp_target, _e)
        return (False, '%s: %s' % (e.__class__.__name__, e))


# ---------------------------------------------------------------------------------
# PHP 运行时安全基线巡检（P0-2）
#
# 为什么必须挂在面板任务进程里：面板并不知道「用户装的是 8.2.30 还是 8.2.35」，
# 而这两个版本里只有一个能抗 CVE-2026-109618/109619。巡检每日跑一次，把结果写成
# `data/php_sec_scan.json` 快照，首页告警卡片直接读快照（不在页面请求里跑 shell）。
#
# 失败只记日志、绝不抛：巡检挂了不影响任何其它任务。
# 无 PHP 时不告警（空态），离线时用内置基线表并在结果里带上基线表日期。
# ---------------------------------------------------------------------------------
PHP_SEC_SCAN_INTERVAL = 86400        # 每天巡检一次


def getPhpSecSnapshotFile():
    # 文件名以核心模块里的常量为准（巡检与告警卡片必须读同一个文件）
    from core import php_sec_scan
    return yf.getPanelDataDir() + '/' + php_sec_scan.SNAPSHOT_FILENAME


# ---------------------------------------------------------------------------------
# php-fpm pool 自愈（真机 2026-10-26）
#
# 现象：面板里 php-apt 8.2 装完「无缺失项」，网站却 `connect() to
# unix:/run/php/php8.2-fpm.sock failed (13: Permission denied)`；同机 8.5 正常。
# 差异只有 pool 里的 `listen.mode = 0666` —— 老模板生成的 pool 没有这一行，
# fpm 用默认 0660，socket 属主又不是 nginx worker 用户（worker=www / sury=www-data）。
#
# 为什么要在后台任务里做：`phpFpmWwwReplace()` 只在 pool 文件**不存在**时生成，
# 存量机器永远不会被更新；用户也不会为了一个权限问题去重装 PHP。
# 本步每天跑一次，**只在真的改了配置时**才重启对应 FPM（幂等，正常机器零动作）。
# ---------------------------------------------------------------------------------
PHP_POOL_HEAL_INTERVAL = 86400


def phpPoolHeal_step():
    try:
        from core import php_pool_heal
        server_dir = yf.getServerDir()
        healed_any = False

        def _restart(unit):
            try:
                rc, out, err = yf.execShellRc(['systemctl', 'restart', unit], shell=False,
                                              timeout=yf.EXEC_SERVICE_TIMEOUT)
                if rc != 0:
                    _log.warning('[php_pool_heal] 重启 %s 失败 rc=%s: %s', unit, rc, (err or out)[:200])
            except Exception as _e:      # noqa: BLE001 —— 重启失败不影响其它版本
                _log.warning('[php_pool_heal] 重启 %s 异常: %s', unit, _e)

        # ① apt 渠道：/etc/php/<X.Y>/fpm/pool.d/yf.conf
        apt_root = '/etc/php'
        try:
            names = sorted(os.listdir(apt_root))
        except OSError:
            names = []
        for name in names:
            m = re.match(r'^(\d+)\.(\d+)$', name)
            if not m:
                continue
            # 只处理**已安装**的（`rc` 残留的 pool 改了也没意义）
            try:
                from core import php_sec_scan
                state = php_sec_scan.apt_package_state(m.group(1) + m.group(2))
            except Exception as _e:      # noqa: BLE001
                _log.debug('[php_pool_heal] 读取 %s 包状态失败: %s', name, _e)
                continue
            if not state.get('installed'):
                continue
            pool = os.path.join(apt_root, name, 'fpm', 'pool.d', 'yf.conf')
            changed, changes, err = php_pool_heal.heal_pool_file(
                pool, owner='www', group='www',
                listen='/run/php/php%s-fpm.sock' % name)
            if changed:
                healed_any = True
                _log.warning('[php_pool_heal] PHP%s pool 已自愈: %s', name, '; '.join(changes))
                yf.writeLog('PHP-FPM 自愈', 'PHP%s(%s) pool 配置已修正: %s'
                            % (name, pool, '; '.join(changes)))
                _restart('php%s-fpm' % name)

        # ② 编译版：<server>/php/<NN>/etc/php-fpm.d/www.conf
        php_root = server_dir + '/php'
        try:
            branch_names = sorted(os.listdir(php_root))
        except OSError:
            branch_names = []
        for branch in branch_names:
            if not re.match(r'^\d{2}$', branch):
                continue
            try:
                if os.path.getsize(os.path.join(php_root, branch, 'bin', 'php')) <= 0:
                    continue
            except OSError:
                continue
            pool = os.path.join(php_root, branch, 'etc', 'php-fpm.d', 'www.conf')
            changed, changes, err = php_pool_heal.heal_pool_file(
                pool, owner='www', group='www',
                listen='/tmp/php-cgi-%s.sock' % branch)
            if changed:
                healed_any = True
                _log.warning('[php_pool_heal] PHP%s pool 已自愈: %s', branch, '; '.join(changes))
                yf.writeLog('PHP-FPM 自愈', 'PHP%s(%s) pool 配置已修正: %s'
                            % (branch, pool, '; '.join(changes)))
                _restart('php%s' % branch)

            backup_pool = os.path.join(php_root, branch, 'etc', 'php-fpm.d', 'backup.conf')
            if os.path.isfile(backup_pool):
                changed, changes, err = php_pool_heal.heal_pool_file(
                    backup_pool, owner='www', group='www',
                    listen='/tmp/php-cgi-%s.backup.sock' % branch)
                if changed:
                    healed_any = True
                    _log.warning('[php_pool_heal] PHP%s backup pool 已自愈: %s', branch, '; '.join(changes))
                    yf.writeLog('PHP-FPM 自愈', 'PHP%s(%s) backup pool 配置已修正: %s'
                                % (branch, backup_pool, '; '.join(changes)))
                    _restart('php%s' % branch)

        if healed_any:
            _log.info('[php_pool_heal] 本轮有配置被修正并已重启对应 FPM')
    except Exception:
        # 自愈失败不影响任何业务功能；但不能静默（否则「配好了却没生效」无从追查）
        _log.warning('[php_pool_heal] 执行失败: %s', yf.getTracebackInfo())


def phpSecurityScan_step():
    try:
        from core import php_sec_scan
        data = php_sec_scan.scan(
            server_php_dir=yf.getServerDir() + '/php',
            offline=yf.extNetDisabled(),
        )
        php_sec_scan.write_snapshot(data, getPhpSecSnapshotFile())
        if data.get('alarm'):
            # 告警要进面板日志：页面卡片只在首页可见，日志是可追溯的。
            _log.warning('[php_sec_scan] %s', data.get('summary'))
            yf.writeLog('PHP安全巡检', data.get('summary') or '')
        else:
            _log.info('[php_sec_scan] %s', data.get('summary'))
    except Exception:
        # 巡检失败不得影响其它任务；保留上一次快照（比清空更接近事实）
        _log.warning('[php_sec_scan] 巡检失败: %s', yf.getTracebackInfo())
        print('phpSecurityScan:', yf.getTracebackInfo())


# ---------------------------------------------------------------------------------
# PHP 官方版本索引（「已安装的软件」里的升级提醒 / 一键升级的目标版本）
#
# 面板不可能跟着 PHP 每 4~6 周的补丁版发版，因此「当前官方最新版」必须能在运行期
# 自动取到。这里每 12 小时抓一次 `www.php.net/releases/index.php?json&max=1`，
# 结果落 `data/php_release_index.json` 缓存；任何失败都只记日志并保留旧缓存/内置表，
# 绝不抛出、绝不阻塞其它任务，也绝不把「抓不到」当成「没有新版本」。
# ---------------------------------------------------------------------------------
PHP_RELEASE_INDEX_INTERVAL = 12 * 3600

# ---------------------------------------------------------------------------------
# Redis 官方发布索引（3 个系列 7.2 / 8.2 / 6.2 的「当前最新补丁版」）
#
# 软件商店只展示 3 个系列，安装时由面板把系列号解析成该系列当前最新的补丁版
# （`core/redis_release_index.py`）。这份映射要能自己滚动，否则「点 7.2 装到的是
# 很久以前的 7.2.13」。与 PHP 索引同口径：每 12 小时抓一次
# `download.redis.io/releases/`，落 `data/redis_release_index.json`；
# 抓不到只记日志并保留旧缓存/内置表，绝不阻塞其它任务，也绝不把「抓不到」
# 当成「没有新补丁版」。
# ---------------------------------------------------------------------------------
REDIS_RELEASE_INDEX_INTERVAL = 12 * 3600


def _redisSeriesList():
    """读插件 info.json 里声明的在售系列（列表页与安装共用同一份真源）。"""
    import json
    info_file = yf.getPluginDir() + '/redis/info.json'
    try:
        with open(info_file, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
    except Exception:
        return []
    vers = data.get('versions') if isinstance(data, dict) else None
    if isinstance(vers, str):
        vers = [vers]
    if not isinstance(vers, list):
        return []
    out = []
    for item in vers:
        text = str(item or '').strip()
        if text and text not in out:
            out.append(text)
    return out


def redisReleaseIndex_step():
    try:
        from core import redis_release_index
        series = _redisSeriesList()
        if not series:
            return
        mapping, info = redis_release_index.refresh(yf.getPanelDataDir(), series)
        summary = ', '.join('%s→%s' % (s, mapping.get(s)) for s in series)
        if info.get('online'):
            _log.info('[redis_release] 官方发布索引已刷新: %s', summary)
            yf.writeFileLog('[redis_release] 官方发布索引已刷新: %s' % summary)
        else:
            _log.info('[redis_release] 使用缓存/内置版本表（%s）', info.get('error') or '未联网')
            yf.writeFileLog('[redis_release] 使用缓存/内置版本表（%s）: %s'
                            % (info.get('error') or '未联网', summary))
    except Exception:
        # 取不到最新补丁版不影响安装（安装时会再试一次，之后回退内置表）
        _log.warning('[redis_release] 刷新失败: %s', yf.getTracebackInfo())


# ---------------------------------------------------------------------------------
# 已装插件服务存活巡检（《问题报告》P2-2）
#
# 真机现象：全新安装后 gitea.service（User=www）以 status=200/CHDIR 崩溃重启 500+ 次，
# 面板侧零提示。现有 autoCachePluginStatus（90s）只回答「进程在不在」，看不出
# 「正在崩循环」与「用户主动停」。这里每 5 分钟跑一次只读巡检：
#   `systemctl show`（ActiveState/SubState/Result/NRestarts/ExecMainStatus）
#   + `journalctl -u <unit> -n 20 -o cat`（取最近失败原因），
# 结果落 data/service_patrol.json，软件列表把它们标红并把原因挂 tooltip。
#
# 刻意**不**自动重启：重启会把根因（权限错 / 工作目录不存在）盖住，
# 而根因就写在我们采集到的那条 journal 里。
# ---------------------------------------------------------------------------------
SERVICE_PATROL_INTERVAL = 300


def servicePatrol_step():
    try:
        from core import service_patrol
        data_dir = yf.getPanelDataDir()
        snap_path = data_dir + '/' + service_patrol.SNAPSHOT_FILENAME
        prev = service_patrol.load_snapshot(snap_path)

        def _runner(argv):
            # 传 argv 列表 + shell=False：命令不经 /bin/sh 重新解析，不存在拼接注入面。
            # （`list(argv)` 而不是裸 `argv`：仓里的 shell 拼接棘轮对「把变量直接交给
            # shell 入口」有存量额度限制，用显式 list 转换把意图写清楚。）
            # execShellRc 回 (rc, out, err)，这里原样带给纯函数解析。
            rc, out, err = yf.execShellRc(list(argv), shell=False, timeout=20)
            return rc, (out or ''), (err or '')

        snap = service_patrol.patrol(
            server_dir=yf.getServerDir(),
            plugin_dir=yf.getPluginDir(),
            runner=_runner,
            prev=prev,
            is_linux=not yf.isAppleSystem(),
        )
        service_patrol.save_snapshot(snap_path, snap)

        # 新出现的告警才写日志（避免每 5 分钟刷一遍同样的内容）
        prev_alarm = set(r.get('plugin') for r in service_patrol.alarms(prev))
        for rec in service_patrol.alarms(snap):
            name = rec.get('plugin')
            if name in prev_alarm:
                continue
            msg = '%s（%s）：%s' % (name, rec.get('unit') or '-', rec.get('reason') or rec.get('label'))
            _log.warning('[service_patrol] 服务存活告警: %s', msg)
            yf.writeLog('服务存活巡检', '检测到服务异常 -> ' + msg)
    except Exception:
        # 巡检失败不影响面板任何功能，但必须留痕（否则又是「看不见的降级」）
        _log.warning('[service_patrol] 巡检失败: %s', yf.getTracebackInfo())


def phpReleaseIndex_step():
    try:
        from core import php_release_index
        branches = []
        versions_dir = yf.getPluginDir() + '/php/versions'
        try:
            for name in os.listdir(versions_dir):
                if name.isdigit() and len(name) == 2:
                    branches.append(name)
        except OSError:
            branches = []
        index, info = php_release_index.refresh(yf.getPanelDataDir(),
                                                branches=branches or None)
        summary = ', '.join('%s→%s' % (b, e.get('version'))
                            for b, e in sorted(index.items()))
        if info.get('online'):
            _log.info('[php_release] 官方版本索引已刷新: %s', summary)
            yf.writeFileLog('[php_release] 官方版本索引已刷新（%s）: %s'
                            % (','.join(info.get('branches') or []), summary))
        else:
            _log.info('[php_release] 使用缓存/内置版本表（%s）', info.get('error') or '未联网')
            # 抓不到最新版属可接受降级，但必须留痕：否则「为什么一直提示升到旧版本」
            # 这类问题无从追溯（面板的 _log 未接文件句柄，这里显式写面板日志）。
            yf.writeFileLog('[php_release] 使用缓存/内置版本表（%s）: %s'
                            % (info.get('error') or '未联网', summary))
    except Exception:
        # 取不到最新版不影响任何已有功能（升级入口会退回内置表）
        _log.warning('[php_release] 刷新失败: %s', yf.getTracebackInfo())


def panelDbBackup_step():
    # 面板自身库定时在线备份（失败只记日志并返回，绝不影响其它任务）
    try:
        ok, detail = backupPanelDb()
        if ok:
            _log.info('[panel_db_backup] 备份完成: %s', detail)
            yf.writeLog('面板数据库备份', '备份完成:' + detail)
        else:
            _log.warning('[panel_db_backup] 备份失败: %s', detail)
            yf.writeLog('面板数据库备份', '备份失败:' + detail)
    except Exception:
        print('panelDbBackup:', yf.getTracebackInfo())
# -------------------------------------- 面板自身库备份 End   ------------------------------------------ #


class TaskScheduler:
    def __init__(self, wake_event=None):
        self.tasks = []
        self.wake_event = wake_event if wake_event is not None else _WATCHDOG_WAKE_EVENT
        
    def add_task(self, func, interval_seconds, initial_delay=0.0):
        self.tasks.append({
            'func': func,
            'interval': interval_seconds,
            'next_run': time.time() + max(0.0, float(initial_delay))
        })
        
    def run(self):
        while not _SHUTDOWN_EVENT.is_set():
            # 先 clear 再扫描，避免 wait() 之后 clear() 吞掉刚到达的唤醒信号
            self.wake_event.clear()
            now = time.time()
            next_run_times = []
            for task in self.tasks:
                if _SHUTDOWN_EVENT.is_set():
                    break
                if now >= task['next_run']:
                    try:
                        task['func']()
                    except Exception as e:
                        print("Task {} failed: {}".format(task['func'].__name__, str(e)))
                    task['next_run'] = time.time() + task['interval']
                next_run_times.append(task['next_run'])

            if _SHUTDOWN_EVENT.is_set():
                break
            # 精确等待到下一个任务到期（上限 30s），取代固定 2s 空转；
            # 收到 SIGUSR1 唤醒信号时立即重新调度（restart.pl 等文件型触发）。
            next_time = min(next_run_times) if next_run_times else time.time() + 30.0
            wait_time = max(0.1, min(next_time - time.time(), 30.0))
            self.wake_event.wait(timeout=wait_time)

def run():
    # 单例互斥排他锁：杜绝双守护进程并发冲突
    if not acquirePanelTaskSingletonLock():
        sys.exit(0)

    # 事件驱动唤醒初始化（SIGUSR1）及优雅退出信号（SIGTERM / SIGINT）
    setupWakeSignal()
    writePanelTaskPidFile()

    file_check_interval = 10 if _WAKE_SIGNAL_ENABLED else 3

    # 通道 1：高频轻量看门狗与监控调度器（仅保留毫秒级高频检测与自愈，绝不混入联网或慢速巡检）
    watchdog_scheduler = TaskScheduler()
    watchdog_scheduler.add_task(systemTask_step, 15)
    watchdog_scheduler.add_task(check502Task_step, 10)
    watchdog_scheduler.add_task(openrestyRestartAtOnce_step, file_check_interval)
    watchdog_scheduler.add_task(openrestyAutoRestart_step, 86400)
    watchdog_scheduler.add_task(panelPluginStatusCheck_step, 90)
    watchdog_scheduler.add_task(restartPanelService_step, file_check_interval)
    watchdog_scheduler.add_task(panelDbBackup_step, PANEL_DB_BACKUP_INTERVAL)

    t_watchdog = threading.Thread(target=watchdog_scheduler.run, name="WatchdogSchedulerThread")
    t_watchdog.daemon = True
    t_watchdog.start()

    # 通道 3：低优先级慢速巡检与外网版本抓取线程（错峰启动，彻底隔离通道 1 看门狗）
    patrol_wake = threading.Event()
    patrol_scheduler = TaskScheduler(wake_event=patrol_wake)
    patrol_scheduler.add_task(phpSecurityScan_step, PHP_SEC_SCAN_INTERVAL, initial_delay=5)
    patrol_scheduler.add_task(phpPoolHeal_step, PHP_POOL_HEAL_INTERVAL, initial_delay=10)
    patrol_scheduler.add_task(phpReleaseIndex_step, PHP_RELEASE_INDEX_INTERVAL, initial_delay=15)
    patrol_scheduler.add_task(redisReleaseIndex_step, REDIS_RELEASE_INDEX_INTERVAL, initial_delay=20)
    patrol_scheduler.add_task(servicePatrol_step, SERVICE_PATROL_INTERVAL)

    t_patrol = threading.Thread(target=patrol_scheduler.run, name="PatrolSchedulerThread")
    t_patrol.daemon = True
    t_patrol.start()

    # 通道 2：重型长耗时任务队列执行器（独立线程执行，软件编译安装期间完全不阻塞通道 1 看门狗）
    def heavy_task_worker():
        while not _SHUTDOWN_EVENT.is_set():
            _TASK_WAKE_EVENT.clear()
            try:
                startPanelTask_step()
            except Exception as e:
                print("heavy_task_worker error:", str(e))
            if _SHUTDOWN_EVENT.is_set():
                break
            idle_timeout = 60.0 if _WAKE_SIGNAL_ENABLED else 3.0
            _TASK_WAKE_EVENT.wait(timeout=idle_timeout)

    t_heavy = threading.Thread(target=heavy_task_worker, name="HeavyTaskWorkerThread")
    t_heavy.daemon = True
    t_heavy.start()

    # 主线程定期监控工作线程健康（异常退出即自动拉起），并响应 SIGTERM 优雅退出
    try:
        while not _SHUTDOWN_EVENT.is_set():
            _SHUTDOWN_EVENT.wait(timeout=15.0)
            if _SHUTDOWN_EVENT.is_set():
                break
            if not t_watchdog.is_alive():
                _log.error('[panel_task] WatchdogSchedulerThread 意外退出，正在自动拉起')
                t_watchdog = threading.Thread(target=watchdog_scheduler.run, name="WatchdogSchedulerThread")
                t_watchdog.daemon = True
                t_watchdog.start()
            if not t_heavy.is_alive():
                _log.error('[panel_task] HeavyTaskWorkerThread 意外退出，正在自动拉起')
                t_heavy = threading.Thread(target=heavy_task_worker, name="HeavyTaskWorkerThread")
                t_heavy.daemon = True
                t_heavy.start()
            if not t_patrol.is_alive():
                _log.error('[panel_task] PatrolSchedulerThread 意外退出，正在自动拉起')
                t_patrol = threading.Thread(target=patrol_scheduler.run, name="PatrolSchedulerThread")
                t_patrol.daemon = True
                t_patrol.start()
    finally:
        patrol_wake.set()
        removePanelTaskPidFile()
        releasePanelTaskSingletonLock()

# ---------------------------------------------------------------------------------
# 恢复面板自身库（data/panel.db）—— 备份文件在 `<backup_path>/panel_db/panel_db_<时间戳>.db`
# ---------------------------------------------------------------------------------
#   1. 停面板与任务进程：`bs stop`（等价于停掉 gunicorn 与 panel_task.py）。
#      必须在面板停下的状态下替换，否则运行中的进程会继续往旧库写、并可能用旧连接
#      覆盖回去。
#   2. 处理 WAL/SHM：删掉 `data/panel.db-wal` 与 `data/panel.db-shm`（以及 `panel.db-journal`）。
#      这两个文件属于**被替换掉的旧库**，留着会被 SQLite 当成新库的未提交 WAL 回放，
#      轻则数据回退到旧状态，重则报 `database disk image is malformed`。备份文件本身
#      是一致快照，不需要、也不能搭配 -wal 使用。
#   3. 备份坏库留档（可选但强烈建议）：`mv data/panel.db data/panel.db.broken`。
#   4. 用备份覆盖：`cp <backup_path>/panel_db/panel_db_<时间戳>.db data/panel.db`，
#      并确保属主仍是面板用户（`chown www:www data/panel.db`）。
#   5. 起面板：`bs start`，随后在面板里确认站点/用户/计划任务等数据已回退到备份时刻。
#
# 手动触发一次备份：`python3 panel_task.py backup_panel_db`（失败时退出码非 0）。
# ---------------------------------------------------------------------------------

if __name__ == "__main__":
    from admin import setup
    setup.init()

    # 手动触发入口（运维/排障）：python3 panel_task.py backup_panel_db
    if len(sys.argv) > 1 and sys.argv[1] == 'backup_panel_db':
        _ok, _detail = backupPanelDb()
        print('[panel_db_backup] %s: %s' % ('ok' if _ok else 'failed', _detail))
        sys.exit(0 if _ok else 1)

    run()
    
