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


import core.yf as yf

# --------------------------------------------  数据查询相关 --------------------------------------------
def get_sampling_condition(table, start, end):
    return "addtime>=? AND addtime<=?"

# 格式化addtime列
def toAddtime(data, tomem=False):
    import time
    if tomem:
        import psutil
        mPre = (psutil.virtual_memory().total / 1024 / 1024) / 100
    length = len(data)
    he = 1
    if length > 100:
        he = 1
    if length > 1000:
        he = 3
    if length > 10000:
        he = 15
    if he == 1:
        for i in range(length):
            data[i]['addtime'] = time.strftime(
                '%m/%d %H:%M', time.localtime(float(data[i]['addtime'])))
            if tomem and data[i]['mem'] > 100:
                data[i]['mem'] = data[i]['mem'] / mPre

        return data
    else:
        count = 0
        tmp = []
        for value in data:
            if count < he:
                count += 1
                continue
            value['addtime'] = time.strftime(
                '%m/%d %H:%M', time.localtime(float(value['addtime'])))
            if tomem and value['mem'] > 100:
                value['mem'] = value['mem'] / mPre
            tmp.append(value)
            count = 0
        return tmp

# 格式化addtime列（超 600 点时自动等距降采样，避免 7~30 天查询返回十万级数据行）
def toUseAddtime(data, max_points=600):
    dlen = len(data)
    if dlen > max_points and max_points > 1:
        step = max(1, dlen // max_points)
        sampled = data[::step]
        if sampled[-1] is not data[-1]:
            sampled.append(data[-1])
        data = sampled
        dlen = len(data)
    for i in range(dlen):
        data[i]['addtime'] = time.strftime('%m/%d %H:%M:%S', time.localtime(float(data[i]['addtime'])))
    return data

def getLoadAverageByDB(start, end):
    # 获取系统的负载统计信息
    where_str = get_sampling_condition('load_average', start, end)
    data = yf.M('load_average').dbPos(yf.getPanelDataDir(),'system')\
        .where(where_str, (start, end,))\
        .field('pro,one,five,fifteen,addtime')\
        .order('id asc').select()
    data = toUseAddtime(data)
    return data

def getDiskIoByDB(start, end):
    # 获取系统的磁盘IO统计信息
    where_str = get_sampling_condition('diskio', start, end)
    data = yf.M('diskio').dbPos(yf.getPanelDataDir(),'system')\
        .where(where_str, (start, end))\
        .field('read_count,write_count,read_bytes,write_bytes,read_time,write_time,addtime')\
        .order('id asc').select()
    data = toUseAddtime(data)
    return data

def getCpuIoByDB(start, end):
    # 获取系统的CPU/内存/GPU统计信息
    from .monitor import monitor
    monitor.instance().ensureCpuIoGpuColumn()
    where_str = get_sampling_condition('cpuio', start, end)
    data = yf.M('cpuio').dbPos(yf.getPanelDataDir(),'system')\
        .where(where_str,(start, end))\
        .field('pro,mem,gpu,addtime')\
        .order('id asc').select()
    data = toUseAddtime(data)
    return data

def getNetworkIoByDB(start, end):
    # 获取系统网络IO统计信息
    # id,
    where_str = get_sampling_condition('network', start, end)
    data = yf.M('network').dbPos(yf.getPanelDataDir(),'system')\
        .where(where_str, (start, end))\
        .field('up,down,total_up,total_down,down_packets,up_packets,addtime')\
        .order('id asc').select()
    data = toUseAddtime(data)
    return data

# --------------------------------------------  数据查询相关 --------------------------------------------
