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
import re
import time
import math
import copy
import psutil

import core.yf as yf
import logging

_log = logging.getLogger('yf.system')

from threading import Lock, Thread
from time import sleep

def yf_async(f):
    def wrapper(*args, **kwargs):
        thr = Thread(target=f, args=args, kwargs=kwargs)
        thr.start()
    return wrapper

# 兼容旧版 yf_async 调用
yf_async = yf_async

@yf_async
def restartServer():
    if not yf.isRestart():
        return yf.returnData(False, 'system.py_msg_0322b3')
    yf.execShell("sync && init 6 &")
    return yf.returnData(True, 'system.py_msg_77e397')

def getPid(self, pname):
    try:
        pids = psutil.pids()
        for pid in pids:
            if psutil.Process(pid).name() == pname:
                return True
        return False
    except Exception as _e:
        return False

def getEnvInfo():
    data = {}
    data['status'] = True
    sdir = yf.getServerDir()

    data['webserver'] = '未安装'
    if os.path.exists(sdir + '/openresty/nginx/sbin/nginx'):
        data['webserver'] = 'OpenResty'
    data['php'] = []
    # 环境信息页要枚举的编译版 PHP 目录名。少一个版本号 = 该版本装好了也
    # 在「环境信息」里看不见（getEnvInfo 只按这张表去探 $serverDir/php/<NN>/bin/php）。
    # 新增编译版 PHP 时须与 plugins/php/index.py 的 makeOpenrestyConf() 白名单同步追加。
    # TODO(P0-4): 52~74 的收紧下架由 P0-4 统一处理，本次只追加 85。
    phpversions = ['52', '53', '54', '55', '56', '70', '71', '72', '73', '74',
                   '80', '81', '82', '83', '84', '85']
    phpPath = sdir + '/php/'
    for pv in phpversions:
        if not os.path.exists(phpPath + pv + '/bin/php'):
            continue
        data['php'].append(pv)
    data['mysql'] = False
    if os.path.exists(sdir + '/mysql/bin/mysql'):
        data['mysql'] = True
    try:
        diskInfo = psutil.disk_usage('/www')
    except Exception as _e:
        diskInfo = psutil.disk_usage('/')
    data['disk'] = diskInfo[2]
    return yf.returnData(True, 'ok', data)

def getDiskInfo():
    # 取磁盘分区信息
    temp = yf.execShell("df -h -P|grep '/'|grep -v tmpfs | grep -v devfs")[0]
    tempInodes = yf.execShell("df -i -P|grep '/'|grep -v tmpfs | grep -v devfs")[0]
    temp1 = temp.split('\n')
    tempInodes1 = tempInodes.split('\n')
    diskInfo = []
    n = 0
    cuts = ['/mnt/cdrom', '/boot', '/boot/efi', '/dev',
            '/dev/shm', '/zroot', '/run/lock', '/run', '/run/shm', '/run/user']
    for tmp in temp1:
        n += 1
        disk = tmp.split()
        # 两条 df 是分两次 shell 取得的：行数不齐（期间发生挂载/卸载）或列数不足时
        # 按下标取会抛 IndexError 变 500；对不齐的行直接跳过，宁缺勿错。
        if n - 1 >= len(tempInodes1):
            continue
        inodes = tempInodes1[n - 1].split()
        if len(disk) < 6 or len(inodes) < 5:
            continue
        if disk[1].find('M') != -1:
            continue
        if disk[1].find('K') != -1:
            continue
        if len(disk[5].split('/')) > 4:
            continue
        if disk[5] in cuts:
            continue
        arr = {}
        arr['path'] = disk[5]
        tmp1 = [disk[1], disk[2], disk[3], disk[4]]
        arr['size'] = tmp1
        arr['inodes'] = [inodes[1], inodes[2], inodes[3], inodes[4]]
        diskInfo.append(arr)
    return diskInfo


def getLoadAverage():
    if hasattr(os, 'getloadavg'):
        c = os.getloadavg()
    else:
        c = (0.0, 0.0, 0.0)
    data = {}
    data['one'] = round(float(c[0]), 2)
    data['five'] = round(float(c[1]), 2)
    data['fifteen'] = round(float(c[2]), 2)
    data['max'] = psutil.cpu_count() * 2
    data['limit'] = data['max']
    data['safe'] = data['max'] * 0.75
    return data

def getSystemVersion():
    # 取操作系统版本
    current_os = yf.getOs()
    # sys_temper = self.getSystemDeviceTemperature()
    # print(sys_temper)
    # mac
    if current_os == 'darwin':
        data = yf.execShell('sw_vers')[0]
        data_list = data.strip().split("\n")
        mac_version = ''
        for x in data_list:
            xlist = x.split("\t")
            mac_version += xlist[len(xlist)-1] + ' '

        arch_ver = yf.execShell("arch")
        return mac_version + " (" + arch_ver[0].strip() + ")"

    # freebsd
    if current_os.startswith('freebsd'):
        version = yf.execShell(
            "cat /etc/*-release | grep PRETTY_NAME | awk -F = '{print $2}' | awk -F '\"' '{print $2}'")
        arch_ver = yf.execShell(
            "sysctl -a | egrep -i 'hw.machine_arch' | awk -F ':' '{print $2}'")
        return version[0].strip() + " (" + arch_ver[0].strip() + ")"

    redhat_series = '/etc/redhat-release'
    if os.path.exists(redhat_series):
        version = (yf.readFile('/etc/redhat-release') or '').replace('release ', '').strip()
        import platform
        arch_str = platform.machine() or yf.execShell("arch")[0].strip()
        return version + " (" + arch_str + ")"

    os_series = '/etc/os-release'
    if os.path.exists(os_series):
        import platform
        pretty = ''
        raw = yf.readFile(os_series) or ''
        for line in raw.splitlines():
            if line.startswith('PRETTY_NAME='):
                pretty = line.split('=', 1)[1].strip().strip('"').strip("'")
                break
        if not pretty:
            pretty = yf.execShell(
                "cat /etc/*-release | grep PRETTY_NAME | awk -F = '{print $2}' | awk -F '\"' '{print $2}'")[0].strip()
        arch_str = platform.machine() or yf.execShell("arch")[0].strip()
        return pretty + " (" + arch_str + ")"


# ---------------------------------------------------------------------------
# /system/system_total 的「系统身份」静态字段缓存（报告 P2-10a）
# ---------------------------------------------------------------------------
# 为什么需要：getSystemVersion() 每次调用都派生多个 shell（`cat /etc/*-release |
# grep | awk`、`arch`，freebsd 下还有 `sysctl`），而首页 index.js 的 getInfo()
# 高频轮询 /system/system_total —— 每次请求都白跑一遍完全静态的发行版信息。
# TTL 取 1.5s，与同文件 /network 的 _network_cache 对齐，避免首页 + messageBox
# 双轮询在同一秒内重复派生。
#
# 只缓存静态字段：system（发行版字符串）与 cpuNum（逻辑核数）。实时字段
# （CPU 使用率 / 内存 / 运行时长）留在 system_total 里每次实时采集，不进缓存。
#
# 并发安全：加锁 + 双检。gthread 下多路轮询可能同时穿透 1.5s 窗口，双检保证
# 只有一路真正派生 shell，其余命中刚写入的缓存。
# 失效路径：1.5s TTL 自动过期；需要立即刷新（如发行版升级后）调用
# clearSystemStaticCache()。返回深拷贝，避免调用方就地修改污染缓存。
_SYSTEM_STATIC_CACHE_TTL = 1.5
_system_static_cache = None
_system_static_cache_time = 0.0
_system_static_cache_lock = Lock()


def clearSystemStaticCache():
    """显式失效路径：清空静态缓存，下一次调用立即重新派生。"""
    global _system_static_cache, _system_static_cache_time
    with _system_static_cache_lock:
        _system_static_cache = None
        _system_static_cache_time = 0.0


def getSystemStaticInfo():
    """返回 system_total 中可缓存的静态字段（1.5s TTL），见上方说明。"""
    global _system_static_cache, _system_static_cache_time
    now = time.time()
    cached = _system_static_cache
    if cached is not None and (now - _system_static_cache_time) < _SYSTEM_STATIC_CACHE_TTL:
        return copy.deepcopy(cached)
    with _system_static_cache_lock:
        now = time.time()
        cached = _system_static_cache
        if cached is not None and (now - _system_static_cache_time) < _SYSTEM_STATIC_CACHE_TTL:
            return copy.deepcopy(cached)
        data = {'system': getSystemVersion(), 'cpuNum': psutil.cpu_count()}
        _system_static_cache = data
        _system_static_cache_time = now
        return copy.deepcopy(data)


def getBootTimeDetail():
    """取系统启动时间详细数值 (days, hours, min)"""
    if os.path.exists('/proc/uptime'):
        uptime = yf.readFile('/proc/uptime')
        run_time = uptime.split()[0]
    else:
        start_time = psutil.boot_time()
        run_time = time.time() - start_time
        
    tStr = float(run_time)
    min_val = tStr / 60
    hours_val = min_val / 60
    days = math.floor(hours_val / 24)
    hours = math.floor(hours_val - (days * 24))
    min_val = math.floor(min_val - (days * 60 * 24) - (hours * 60))
    return int(days), int(hours), int(min_val)

def getBootTime():
    # 取系统启动时间
    days, hours, min_val = getBootTimeDetail()
    from core.i18n import t as _t
    boot_time_str = _t('public.SYS_BOOT_TIME', str(days), str(hours), str(min_val))
    running_prefix = _t('index.running_prefix', '已运行: ')
    return f"{running_prefix}{boot_time_str}"

_CPU_PHYSICAL_NUM_CACHE = None


def _getPhysicalCpuNum():
    global _CPU_PHYSICAL_NUM_CACHE
    if _CPU_PHYSICAL_NUM_CACHE is not None:
        return _CPU_PHYSICAL_NUM_CACHE
    num = 0
    if os.path.exists('/proc/cpuinfo'):
        c_tmp = yf.readFile('/proc/cpuinfo') or ''
        d_tmp = re.findall("physical id.+", c_tmp)
        num = len(set(d_tmp))
    _CPU_PHYSICAL_NUM_CACHE = num
    return num


def getCpuInfo(interval=None):
    # 取CPU信息
    cpuCount = psutil.cpu_count()
    
    # 极简与高性能重构：一次性非阻塞获取所有核心的使用率百分比
    used_all = psutil.cpu_percent(interval=interval, percpu=True)
    
    # 物理折算：总使用率恒等于各核心使用率的算术平均值。避免了二次调用 psutil.cpu_percent 导致的快照被消耗失真问题
    if used_all:
        used = round(sum(used_all) / len(used_all), 2)
    else:
        used = 0.0
        
    cpuLogicalNum = _getPhysicalCpuNum()
    cpu_name = yf.getCpuType() + " * {}".format(cpuLogicalNum)
    return used, cpuCount, used_all, cpu_name, cpuCount, cpuLogicalNum

def getMemInfo():
    # 取内存信息
    mem = psutil.virtual_memory()
    if sys.platform == 'darwin':
        memInfo = {'memTotal': mem.total}
        memInfo['memRealUsed'] = memInfo['memTotal'] * (mem.percent / 100)
    elif sys.platform == 'win32' or not hasattr(mem, 'buffers'):
        memInfo = {
            'memTotal': mem.total,
            'memFree': getattr(mem, 'free', mem.available),
            'memBuffers': 0,
            'memCached': 0
        }
        memInfo['memRealUsed'] = getattr(mem, 'used', mem.total - mem.available)
    else:
        memInfo = {
            'memTotal': mem.total,
            'memFree': mem.free,
            'memBuffers': mem.buffers,
            'memCached': mem.cached
        }
        memInfo['memRealUsed'] = memInfo['memTotal'] - memInfo['memFree'] - memInfo['memBuffers'] - memInfo['memCached']
    return memInfo

def getMemUsed():
    # 取内存使用率
    try:
        import psutil
        mem = psutil.virtual_memory()

        if yf.getOs() == 'darwin':
            return mem.percent
        elif sys.platform == 'win32' or not hasattr(mem, 'buffers'):
            return mem.percent

        memInfo = {'memTotal': mem.total / 1024 / 1024, 'memFree': mem.free / 1024 / 1024,
                   'memBuffers': mem.buffers / 1024 / 1024, 'memCached': mem.cached / 1024 / 1024}
        tmp = memInfo['memTotal'] - memInfo['memFree'] - \
            memInfo['memBuffers'] - memInfo['memCached']
        tmp1 = memInfo['memTotal'] / 100
        return (tmp / tmp1)
    except Exception as ex:
        return 1

def getSystemDetails():
    import platform
    import json
    import socket
    
    details = {}
    
    # --- 1. 操作系统 (OS) ---
    os_info = {}
    os_info['system'] = getSystemVersion()
    os_info['kernel'] = platform.release()
    os_info['arch'] = platform.machine()
    
    virt = "未知"
    if sys.platform != 'win32':
        virt_cmd = yf.execShell('systemd-detect-virt')[0].strip()
        if virt_cmd and 'not found' not in virt_cmd and 'No such' not in virt_cmd:
            virt = virt_cmd.upper()
        else:
            virt_cmd2 = yf.execShell("cat /sys/class/dmi/id/product_name")[0].strip()
            if virt_cmd2:
                virt = virt_cmd2
    os_info['virtualization'] = virt
    details['os'] = os_info
    
    # --- 2. CPU ---
    cpu_info = {}
    cpu_info['model'] = yf.getCpuType()
    cpu_info['cores'] = psutil.cpu_count(logical=False)
    cpu_info['threads'] = psutil.cpu_count()
    
    try:
        freq = psutil.cpu_freq()
        if freq and freq.max > 0:
            cpu_info['freq'] = f"{int(freq.max)} MHz"
        else:
            # Fallback 1: Extract from CPU model string
            match = re.search(r'@\s*([\d\.]+)\s*(GHz|MHz)', cpu_info['model'], re.IGNORECASE)
            if match:
                val = float(match.group(1))
                if match.group(2).upper() == 'GHZ':
                    val *= 1000
                cpu_info['freq'] = f"{int(val)} MHz"
            else:
                cpu_info['freq'] = "未知"
    except Exception as _e:
        cpu_info['freq'] = "未知"
        
    cache = "未知"
    aes_vmx = "x / x"
    if sys.platform != 'win32' and os.path.exists('/proc/cpuinfo'):
        cpuinfo_text = yf.readFile('/proc/cpuinfo')
        if cpuinfo_text:
            cache_match = re.search(r'cache size\s*:\s*(.+)', cpuinfo_text)
            if cache_match:
                cache = cache_match.group(1)
            
            # Fallback 2: Read from /proc/cpuinfo if still unknown
            if cpu_info.get('freq', '未知') == '未知':
                freq_match = re.search(r'cpu MHz\s*:\s*([\d\.]+)', cpuinfo_text, re.IGNORECASE)
                if freq_match:
                    cpu_info['freq'] = f"{int(float(freq_match.group(1)))} MHz"
            
            has_aes = 'aes' in cpuinfo_text
            has_vmx = 'vmx' in cpuinfo_text or 'svm' in cpuinfo_text
            has_avx2 = 'avx2' in cpuinfo_text
            has_avx512 = 'avx512' in cpuinfo_text
            
            cpu_info['flags'] = {'AES': has_aes, 'VMX': has_vmx, 'AVX2': has_avx2, 'AVX512': has_avx512}
            
    cpu_info['cache'] = cache
    details['cpu'] = cpu_info
    
    # --- 3. 磁盘 (Disk) ---
    disk_info = {}
    try:
        usage = psutil.disk_usage('/')
        disk_info['total'] = yf.toSize(usage.total)
        disk_info['used'] = yf.toSize(usage.used)
        disk_info['free'] = yf.toSize(usage.free)
        disk_info['percent'] = usage.percent
    except Exception as _e:
        disk_info['total'] = "0"
        disk_info['used'] = "0"
        disk_info['free'] = "0"
        disk_info['percent'] = 0
    details['disk'] = disk_info
    
    # --- 4. 系统状态 (System Status) ---
    status_info = {}
    if os.path.exists('/proc/uptime'):
        uptime = yf.readFile('/proc/uptime')
        run_time = float(uptime.split()[0])
    else:
        run_time = float(time.time() - psutil.boot_time())
        
    min_time = run_time / 60
    hours = min_time / 60
    days = math.floor(hours / 24)
    hours = math.floor(hours - (days * 24))
    min_time = math.floor(min_time - (days * 60 * 24) - (hours * 60))
    status_info['uptime'] = f"{int(days)} days, {int(hours)} hour {int(min_time)} min"
    
    load = getLoadAverage()
    status_info['load'] = f"{load['one']}, {load['five']}, {load['fifteen']}"
    details['status'] = status_info
    
    # --- 5. 网络 (Network) ---
    net_info = {}
    ipv4 = "X"
    ipv6 = "X"
    try:
        for interface, snics in psutil.net_if_addrs().items():
            if interface == 'lo': continue
            for snic in snics:
                if snic.family == socket.AF_INET and ipv4 == "X":
                    ipv4 = snic.address
                elif snic.family == getattr(socket, 'AF_INET6', -1) and ipv6 == "X":
                    ipv6 = snic.address
    except Exception as _e:
        _log.debug('[system] 遍历网卡地址失败: %s', _e)
    net_info['ipv4'] = ipv4
    net_info['ipv6'] = ipv6
    
    tcp_cc = "未知"
    if sys.platform != 'win32' and os.path.exists('/proc/sys/net/ipv4/tcp_congestion_control'):
        tcp_cc = yf.readFile('/proc/sys/net/ipv4/tcp_congestion_control').strip()
    net_info['tcp_cc'] = tcp_cc.capitalize() if tcp_cc != "未知" else tcp_cc
    
    ip_data = None
    ip_cache_file = '/tmp/panel_ip_info.json' if sys.platform != 'win32' else os.path.join(yf.getRunDir(), 'tmp', 'panel_ip_info.json')
    if os.path.exists(ip_cache_file):
        ip_cache_age = time.time() - os.path.getmtime(ip_cache_file)
        ip_cache_raw = yf.readFile(ip_cache_file) or ''
        if ip_cache_age < 86400 and ip_cache_raw.strip():
            try:
                ip_data = json.loads(ip_cache_raw)
            except Exception as _e:
                _log.debug('[system] 读取公网 IP 缓存失败: %s', _e)
        elif ip_cache_age < 300:
            # 负缓存：取不到公网 IP 时落一个空缓存文件，5 分钟内不再发起
            # 阻塞式 curl（worker 只有 1 个、8 个线程，每次请求白占一个线程最多 3 秒）
            ip_data = {}
            
    if ip_data is None:
        ip_data = {}
        ip_res = ''
        try:
            ip_res = yf.execShell('curl -fsSL -m 3 http://ipinfo.io/json')[0]
            if ip_res:
                ip_data = json.loads(ip_res)
        except Exception as _e:
            _log.debug('[system] 解析公网 IP 响应失败: %s', _e)
            ip_res = ''
        try:
            # 成功写真实内容，失败写空文件做负缓存
            yf.writeFile(ip_cache_file, json.dumps(ip_data) if ip_res else '')
        except Exception as _e:
            _log.debug('[system] 写入公网 IP 缓存失败: %s', _e)
            
    net_info['isp'] = "未知"
    net_info['location'] = "未知"
    if ip_data:
        net_info['isp'] = ip_data.get('org', "未知")
        net_info['location'] = f"{ip_data.get('city', '')}/{ip_data.get('country', '')}"
    details['network'] = net_info
    
    # --- 6. 内存 (Memory) ---
    mem_info = {}
    mem = psutil.virtual_memory()
    mem_info['total'] = yf.toSize(mem.total)
    used = getattr(mem, 'used', mem.total - mem.available)
    mem_info['used'] = yf.toSize(used)
    mem_info['percent'] = mem.percent
    
    try:
        swap = psutil.swap_memory()
        mem_info['swap_total'] = yf.toSize(swap.total)
        mem_info['swap_used'] = yf.toSize(swap.used)
        mem_info['swap_percent'] = swap.percent
    except Exception as _e:
        mem_info['swap_total'] = "0"
        mem_info['swap_used'] = "0"
        mem_info['swap_percent'] = 0
    details['memory'] = mem_info
    
    return details


HAS_GPU = None

def getGpuInfo():
    global HAS_GPU
    if HAS_GPU is False:
        return {'status': False, 'msg': 'nvidia-smi not found'}
        
    if HAS_GPU is None:
        import shutil
        if shutil.which('nvidia-smi'):
            HAS_GPU = True
        else:
            HAS_GPU = False
            return {'status': False, 'msg': 'nvidia-smi not found'}
            
    try:
        cmd = ["nvidia-smi", "--query-gpu=index,name,utilization.gpu,utilization.memory,memory.total,memory.free,memory.used,temperature.gpu", "--format=csv,noheader,nounits"]
        import subprocess
        result = subprocess.run(cmd, shell=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=2, text=True)
        if result.returncode == 0:
            lines = result.stdout.strip().split('\n')
            gpus = []
            for line in lines:
                if not line:
                    continue
                parts = [p.strip() for p in line.split(',')]
                if len(parts) >= 8:
                    gpus.append({
                        'index': parts[0],
                        'name': parts[1],
                        'gpu_util': parts[2],
                        'mem_util': parts[3],
                        'mem_total': parts[4],
                        'mem_free': parts[5],
                        'mem_used': parts[6],
                        'temperature': parts[7]
                    })
            return {'status': True, 'data': gpus}
        else:
            return {'status': False, 'msg': 'nvidia-smi execution failed'}
    except subprocess.TimeoutExpired:
        return {'status': False, 'msg': 'nvidia-smi timeout'}
    except Exception as e:
        return {'status': False, 'msg': str(e)}
