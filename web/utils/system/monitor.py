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
import psutil
import threading


from .main import getMemUsed, getGpuInfo

import core.yf as yf
import core.db as db



# 监控数据保存天数上限（3650 天）。
# 为什么必须有上限：monitor.run() 每 15 秒往 system.db 写一行，
# 天数被写成天文数字（API 直传、旧版本残留）时历史清理用的 deltime 会溢出，
# 库和图表接口都会无限增长。
MONITOR_DAY_MAX = 3650
_GPU_COL_ENSURED_DBS = set()


# 监控系统数据入库
class monitor:

    _dbfile = yf.getPanelDataDir() + '/system.db'
    _diskinfo = None
    _netinfo = None
    _last_clean_time = 0

    def __init__(self):
        pass

    # lock
    _instance_lock = threading.Lock()

    @classmethod
    def instance(cls, *args, **kwargs):
        if not hasattr(monitor, "_instance"):
            with monitor._instance_lock:
                if not hasattr(monitor, "_instance"):
                    monitor._instance = monitor(*args, **kwargs)
        return monitor._instance

    def clearDbFile(self):
        """清空监控历史数据。

        为什么不再 ``os.remove`` + ``initDBFile``（旧实现）：
        ``core.db`` 的连接是**按文件路径按线程缓存**的，面板 web 进程与 panel_task
        采样进程各持一份；把 system.db 删掉后这些连接仍指向已被 unlink 的 inode，
        采样数据会继续写进“幽灵文件”（隔离实验：删除后新文件里 0 行），
        监控页从此永久空白、33MB 历史也仍被占用；文件不存在时 ``os.remove``
        还会抛 FileNotFoundError 让「清空记录」接口返回 500。
        就地 DELETE 所有表既清空历史，又不破坏既有连接与 schema。
        """
        self.initDBFile()
        sql = db.Sql().dbPos(yf.getPanelDataDir(), 'system')
        for table in ('cpuio', 'network', 'diskio', 'load_average'):
            ret = sql.table(table).delete()
            if isinstance(ret, str) and ret.startswith('error: '):
                yf.writeFileLog('clear monitor history error: ' + ret)
                return False
        return True

    def initDBFile(self):
        is_reload = False
        sql_file = yf.getPanelDir() + '/web/admin/setup/sql/system.sql'
        sql_file_md5 = yf.getPanelDir() + '/web/admin/setup/sql/system.md5'
        content = yf.readFile(sql_file)
        content_md5 = yf.md5(content)
        if not os.path.exists(sql_file_md5):
            yf.writeFile(sql_file_md5, content_md5)

        content_src_md5 = yf.readFile(sql_file_md5)
        if content_md5 != content_src_md5:
            is_reload = True
            yf.writeFile(sql_file_md5, content_md5)

        if os.path.exists(self._dbfile) and not is_reload:
            self.ensureCpuIoGpuColumn()
            return True

        db_key = os.path.abspath(os.path.join(yf.getPanelDataDir(), 'system.db'))
        _GPU_COL_ENSURED_DBS.discard(db_key)

        sql = db.Sql().dbPos(yf.getPanelDataDir(),'system')
        csql_list = content.split(';')
        for index in range(len(csql_list)):
            sql.execute(csql_list[index], ())
        self.ensureCpuIoGpuColumn()
        return True

    def ensureCpuIoGpuColumn(self):
        """确保既有 system.db 的 cpuio 表包含 gpu 列（老库平滑自愈）。"""
        db_dir = yf.getPanelDataDir()
        db_key = os.path.abspath(os.path.join(db_dir, 'system.db'))
        if db_key in _GPU_COL_ENSURED_DBS:
            return True
        if not os.path.exists(db_key):
            return False

        sql = db.Sql().dbPos(db_dir, 'system')
        res = sql.query("PRAGMA table_info(cpuio)")
        if isinstance(res, str) and res.startswith('error: '):
            yf.writeFileLog('check cpuio table_info error: ' + res)
            return False
        try:
            rows = res.fetchall()
        except Exception as ex:
            yf.writeFileLog('fetch cpuio table_info error: ' + str(ex))
            return False

        if not rows:
            return False

        cols = {row[1] for row in rows if len(row) > 1}
        if 'gpu' not in cols:
            alter_ret = sql.execute("ALTER TABLE cpuio ADD COLUMN gpu TEXT", ())
            if isinstance(alter_ret, str) and alter_ret.startswith('error: '):
                yf.writeFileLog('add cpuio gpu column error: ' + alter_ret)
                return False

        _GPU_COL_ENSURED_DBS.add(db_key)
        return True

    def isGpuDetectEnabled(self):
        """直查 option 表判断英伟达 GPU 检测是否开启，避免跨进程缓存滞后。"""
        try:
            val = yf.M('option').where('name=? and type=?', ('gpu_detect', 'common')).getField('value')
            return val == 'yes'
        except Exception:
            return False

    def getGpuUsed(self):
        """开启 GPU 检测时采集当前显卡平均使用率(%)，未开启或不可用返回 None。"""
        if not self.isGpuDetectEnabled():
            return None
        try:
            res = getGpuInfo()
        except Exception as ex:
            yf.writeFileLog('monitor getGpuInfo error: ' + str(ex))
            return None
        if not res or not res.get('status') or not res.get('data'):
            return None

        vals = []
        for item in res['data']:
            try:
                util = float(item.get('gpu_util'))
            except (TypeError, ValueError):
                continue
            if math.isfinite(util) and util >= 0:
                vals.append(min(util, 100.0))

        if not vals:
            return None
        return round(sum(vals) / len(vals), 2)

    def getMonitorDay(self):
        monitor_day = yf.M('option').field('name').where('name=?',('monitor_day',)).getField('value')
        if not monitor_day:
            return 30
        # option 可能被历史版本写成非数字/越界值：采样线程不能因此崩掉，
        # 也不能按天文数字保留数据（清理阈值会溢出），一律退回默认 30 天。
        try:
            day = int(monitor_day)
        except (TypeError, ValueError):
            return 30
        if day < 1 or day > MONITOR_DAY_MAX:
            return 30
        return day

    def isOnlyNetIoStats(self):
        monitor_only_netio = yf.M('option').field('name').where('name=?',('monitor_only_netio',)).getField('value')
        if not monitor_only_netio:
            monitor_only_netio = 'open'
        if monitor_only_netio == 'open':
            return True
        return False

    def psutilNetIoCounters(self):
        '''
        统计网卡流量
        '''
        if self.isOnlyNetIoStats():
            local_lo = (0, 0, 0, 0)
            ioName = psutil.net_io_counters(pernic=True).keys()
            for x in ioName:
                if x.find("lo") > -1:
                    local_lo = psutil.net_io_counters(pernic=True).get(x)[:4]

            all_io = psutil.net_io_counters()[:4]
            result_io = tuple([all_io[i] - local_lo[i] for i in range(0, len(all_io))])

            return result_io
        return psutil.net_io_counters()[:4]

    def getDiskInfo(self):
        now_diskinfo = psutil.disk_io_counters()
        if now_diskinfo is None:
            return {
                'read_count': 0,
                'write_count': 0,
                'read_bytes': 0,
                'write_bytes': 0,
                'read_time': 0,
                'write_time': 0,
            }
        if self._diskinfo is None:
            self._diskinfo = now_diskinfo

        info = {}
        info['read_count'] = now_diskinfo.read_count - self._diskinfo.read_count
        info['write_count'] = now_diskinfo.write_count - self._diskinfo.write_count
        info['read_bytes'] = now_diskinfo.read_bytes - self._diskinfo.read_bytes
        info['write_bytes'] = now_diskinfo.write_bytes - self._diskinfo.write_bytes
        info['read_time'] = now_diskinfo.read_time - self._diskinfo.read_time
        info['write_time'] = now_diskinfo.write_time - self._diskinfo.write_time

        self._diskinfo = now_diskinfo
        return info

    def getNetIoInfo(self):
        # 取当前网络Io
        net_io = self.psutilNetIoCounters()
        if not self._netinfo:
            self._netinfo = net_io
        info = {}
        info['upTotal'] = net_io[0]
        info['downTotal'] = net_io[1]
        info['up'] = round(float((net_io[0] - self._netinfo[0]) / 1024), 2)
        info['down'] = round(float((net_io[1] - self._netinfo[1]) / 1024), 2)
        info['downPackets'] = net_io[3]
        info['upPackets'] = net_io[2]

        self._netinfo = net_io
        return info

    def getLoadAverage(self):
        if hasattr(os, 'getloadavg'):
            c = os.getloadavg()
        else:
            # Windows fallback
            c = (0.0, 0.0, 0.0)
        data = {}
        data['one'] = round(float(c[0]), 2)
        data['five'] = round(float(c[1]), 2)
        data['fifteen'] = round(float(c[2]), 2)
        data['max'] = psutil.cpu_count() * 2
        data['limit'] = data['max']
        data['safe'] = data['max'] * 0.75
        return data

    def run(self):
        if not getattr(self, '_db_inited', False):
            self.initDBFile()
            self._db_inited = True
        monitor_day = self.getMonitorDay()
        
        info = {}
        # 取当前CPU Io（非阻塞计算，彻底消除原先 1.0 秒挂起阻塞）
        info['used'] = psutil.cpu_percent(interval=None)
        info['used'] = round(info['used'], 2)
        
        info['mem'] = getMemUsed()
        info['mem'] = round(info['mem'], 2)

        netio = self.getNetIoInfo()
        diskio = self.getDiskInfo()
        gpu_used = self.getGpuUsed()

        addtime = int(time.time())
        deltime = addtime - (monitor_day * 86400)

        cpu_mem_data = (info['used'], info['mem'], gpu_used, addtime)
        netio_data = (netio['up'] / 5, netio['down'] / 5, netio['upTotal'], netio['downTotal'], netio['downPackets'], netio['upPackets'], addtime)
        disk_data = (diskio['read_count'], diskio['write_count'], diskio['read_bytes'], diskio['write_bytes'], diskio['read_time'], diskio['write_time'], addtime)
        load_data = self.getLoadAverage()
        lpro = round((load_data['one'] / load_data['max']) * 100, 2)
        if lpro > 100:
            lpro = 100
        load_row = (lpro, load_data['one'], load_data['five'], load_data['fifteen'], addtime)

        # 单事务合并写入 4 张监控表，减少 75% 磁盘 fsync 写放大
        db_file = os.path.join(yf.getPanelDataDir(), 'system.db')
        try:
            import sqlite3
            with sqlite3.connect(db_file, timeout=30) as _conn:
                _conn.execute('INSERT INTO cpuio(pro,mem,gpu,addtime) VALUES(?,?,?,?)', cpu_mem_data)
                _conn.execute('INSERT INTO network(up,down,total_up,total_down,down_packets,up_packets,addtime) VALUES(?,?,?,?,?,?,?)', netio_data)
                _conn.execute('INSERT INTO diskio(read_count,write_count,read_bytes,write_bytes,read_time,write_time,addtime) VALUES(?,?,?,?,?,?,?)', disk_data)
                _conn.execute('INSERT INTO load_average(pro,one,five,fifteen,addtime) VALUES(?,?,?,?,?)', load_row)
        except Exception:
            # 异常降级回退原逐表写入路径
            yf.M('cpuio').dbPos(yf.getPanelDataDir(), 'system').add('pro,mem,gpu,addtime', cpu_mem_data)
            yf.M('network').dbPos(yf.getPanelDataDir(), 'system').add('up,down,total_up,total_down,down_packets,up_packets,addtime', netio_data)
            yf.M('diskio').dbPos(yf.getPanelDataDir(), 'system').add('read_count,write_count,read_bytes,write_bytes,read_time,write_time,addtime', disk_data)
            yf.M('load_average').dbPos(yf.getPanelDataDir(), 'system').add('pro,one,five,fifteen,addtime', load_row)

        # 历史监控数据清理（降频批处理：每 3600 秒批量执行一次，避免每 15 秒全表扫描与写入放大）
        if addtime - self._last_clean_time > 3600:
            self._last_clean_time = addtime
            try:
                yf.M('cpuio').dbPos(yf.getPanelDataDir(), 'system').where("addtime<?", (deltime,)).delete()
                yf.M('network').dbPos(yf.getPanelDataDir(), 'system').where("addtime<?", (deltime,)).delete()
                yf.M('diskio').dbPos(yf.getPanelDataDir(), 'system').where("addtime<?", (deltime,)).delete()
                yf.M('load_average').dbPos(yf.getPanelDataDir(), 'system').where("addtime<?", (deltime,)).delete()
            except Exception as clean_ex:
                yf.writeFileLog("clean history monitor error: " + str(clean_ex))

        return True




