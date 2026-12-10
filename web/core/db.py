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
# sqlite3操作
# ---------------------------------------------------------------------------------

import os
import sys
import sqlite3
import threading
import time
import atexit

import core.yf as yf

_local = threading.local()
_table_fields_cache = {}

def _is_busy_error(ex):
    msg = str(ex).lower()
    return 'busy' in msg or 'locked' in msg

def _execute_with_retry(conn, sql, params=(), retries=3, delay=0.2):
    last_ex = None
    for attempt in range(retries):
        try:
            return conn.execute(sql, params)
        except sqlite3.OperationalError as oe:
            last_ex = oe
            if _is_busy_error(oe) and attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
                continue
            raise
    raise last_ex  # pragma: no cover

def _close_all_connections():
    try:
        conns = getattr(_local, 'connections', {})
        for c in list(conns.values()):
            try:
                c.close()
            except Exception as _e:
                yf.writeFileLog('[db] 关闭连接失败: %s' % _e)
    except Exception as _e:
        yf.writeFileLog('[db] 遍历连接表失败: %s' % _e)

atexit.register(_close_all_connections)

def getPanelDir():
    return yf.getPanelDir()

def getTracebackInfo():
    import traceback
    return traceback.format_exc()

class SqlError(Exception):
    """面板 SQLite 层统一异常（C1「兼容层」方案）。

    旧 API（execute/query/...）**继续返回 `"error: ..."` 字符串**：调用面太大
    （29 个文件 / 125 处），一次性改语义不可审查。
    新代码请用 `*Strict` —— 失败即抛 SqlError，不再依赖调用方记得检查字符串前缀。
    """

    def __init__(self, message, sql='', params=None):
        super().__init__(message)
        self.sql = sql
        self.params = params

    def __str__(self):
        base = super().__str__()
        if self.sql:
            base += ' | sql=%s' % (str(self.sql)[:300],)
        return base


class Sql():
    #------------------------------
    # 数据库操作类 For sqlite3
    #------------------------------
    __DB_FILE = None            # 数据库文件
    __DB_CONN = None            # 数据库连接对象
    __DB_TABLE = ""             # 被操作的表名称
    __OPT_WHERE = ""            # where条件
    __OPT_LIMIT = ""            # limit条件
    __OPT_GROUP = ""            # group条件
    __OPT_ORDER = ""            # order条件
    __OPT_FIELD = "*"           # field条件
    __OPT_PARAM = ()            # where值

    __debug = False

    def __init__(self):
        self.__DB_FILE = getPanelDir()+'/data/panel.db'

    def _applyPragmas(self, conn):
        try:
            from core.resources import get_sqlite_pragmas
            pragmas = get_sqlite_pragmas()
        except Exception:
            # 兜底口径与 core.resources.get_sqlite_pragmas() 保持一致：不用 WAL / mmap
            # （WAL 的 -shm 共享内存在被重置时会让进程 SIGBUS，见该函数 docstring）。
            pragmas = [('synchronous', 'NORMAL'),
                       ('cache_size', -8000), ('busy_timeout', 30000)]
        for k, v in pragmas:
            try:
                conn.execute("PRAGMA %s=%s;" % (k, v))
            except Exception as e:
                yf.writeFileLog('[db] 设置 PRAGMA %s 失败: %s' % (k, e))

    def _getTimeout(self):
        try:
            from core.resources import get_sqlite_timeout
            return get_sqlite_timeout()
        except Exception:
            return 30

    def __getConn(self):
        # 取数据库对象
        try:
            if self.__DB_CONN == None:
                if not hasattr(_local, 'connections'):
                    _local.connections = {}
                
                conn = _local.connections.get(self.__DB_FILE)
                if conn is None:
                    conn = sqlite3.connect(self.__DB_FILE, check_same_thread=False, timeout=self._getTimeout())
                    conn.text_factory = lambda x: x.decode('utf-8', 'ignore')
                    self._applyPragmas(conn)
                    _local.connections[self.__DB_FILE] = conn
                
                self.__DB_CONN = _local.connections[self.__DB_FILE]
        except Exception as ex:
            yf.writeFileLog(getTracebackInfo())
            return "error: " + str(ex)

    def changeTextFactoryToBytes(self):
        self.__DB_CONN.text_factory = bytes
        return True

    def debug(self, debug=False):
        self.__debug = debug
        return self

    def autoTextFactory(self):
        if sys.version_info[0] == 3:
            self.__DB_CONN.text_factory = lambda x: str(x, encoding="utf-8", errors='ignore')
        else:
            self.__DB_CONN.text_factory = lambda x: unicode(x, "utf-8", "ignore")

    def dbfile(self, name):
        self.__DB_FILE = getPanelDir()+'/data/' + name + '.db'
        return self

    def dbPos(self, path, name, suffix_name = 'db'):
        self.__DB_FILE = path + '/' + name + '.' + suffix_name
        return self

    def table(self, table):
        # 设置表名
        self.__DB_TABLE = table
        return self

    def where(self, where, param=()):
        # WHERE条件
        if where:
            self.__OPT_WHERE = " WHERE " + where
            if param is not None and not isinstance(param, (tuple, list)):
                param = (param,)
            self.__OPT_PARAM = param
        return self

    def andWhere(self, where, param):
        # WHERE条件
        if where:
            self.__OPT_WHERE = self.__OPT_WHERE + " and " + where
            if param is not None and not isinstance(param, (tuple, list)):
                param = (param,)
            self.__OPT_PARAM = self.__OPT_PARAM + param
        return self

    def order(self, order):
        # ORDER条件
        if len(order):
            self.__OPT_ORDER = " ORDER BY " + order
        else:
            self.__OPT_ORDER = ""
        return self

    def group(self, group):
        if len(group):
            self.__OPT_GROUP = " GROUP BY " + group
        else:
            self.__OPT_GROUP = ""
        return self

    def limit(self, limit):
        # LIMIT条件
        if len(limit):
            self.__OPT_LIMIT = " LIMIT " + limit
        else:
            self.__OPT_LIMIT = ""
        return self

    def field(self, field):
        # FIELD条件
        if len(field):
            self.__OPT_FIELD = field
        return self

    def getDbField(self,name):
        global _table_fields_cache
        self.__getConn()
        # 缓存带 schema_version：ALTER TABLE 后版本号变化，自动失效重建，
        # 避免旧字段列表把 SELECT * 的结果列错位映射。
        try:
            row = self.__DB_CONN.execute("PRAGMA schema_version").fetchone()
            ver = row[0] if row else None
        except Exception:
            ver = None
        cache_key = (self.__DB_FILE, name)
        cached = _table_fields_cache.get(cache_key)
        if cached is not None and cached[0] == ver:
            return cached[1]

        sql = "PRAGMA table_info(%s)" % name
        result = self.__DB_CONN.execute(sql)
        data = result.fetchall()

        fields = []
        for i in data:
            fields.append(i[1])
            
        _table_fields_cache[cache_key] = (ver, fields)
        return fields

    def getDbFieldString(self,name):
        fields = self.getDbField(name)
        return ','.join(fields)
        

    def select(self):
        # 查询数据集（带 busy 重试，避免并发备份锁表时直接吞错）
        self.__getConn()
        try:
            sql = "SELECT " + self.__OPT_FIELD + " FROM " + self.__DB_TABLE + \
                self.__OPT_WHERE + self.__OPT_GROUP + self.__OPT_ORDER + self.__OPT_LIMIT

            if self.__debug:
                yf.writeFileLog(sql)
                yf.writeFileLog(str(self.__OPT_PARAM))

            result = _execute_with_retry(self.__DB_CONN, sql, self.__OPT_PARAM)
            data = result.fetchall()
            if len(data) == 0:
                return data

            # 构造字曲系列
            if self.__OPT_FIELD != "*":
                field = self.__OPT_FIELD.split(',')
                tmp = []
                for row in data:
                    i = 0
                    t = {}
                    for key in field:
                        t[key] = row[i]
                        i += 1
                    tmp.append(t)
                    del(t)
                data = tmp
                del(tmp)
            else:
                field = self.getDbField(self.__DB_TABLE)
                tmp = []
                for row in data:
                    i = 0
                    t = {}
                    for key in field:
                        t[key] = row[i]
                        i += 1
                    tmp.append(t)
                    del(t)
                data = tmp
                del(tmp)
                # 将元组转换成列表
                # tmp = map(list, data)
                # data = tmp
                # del(tmp)
            self.__close()
            return data
        except sqlite3.OperationalError as oe:
            yf.writeFileLog(f"[db.select] {self.__DB_TABLE} busy/locked: {oe}\n{yf.getTracebackInfo()}")
            try:
                self.__close()
            except Exception as _e:
                yf.writeFileLog('[db] busy 后关闭连接失败: %s' % _e)
            return []
        except Exception as ex:
            yf.writeFileLog(f"[db.select] {self.__DB_TABLE} {ex}\n{yf.getTracebackInfo()}")
            try:
                self.__close()
            except Exception as _e:
                yf.writeFileLog('[db] 异常后关闭连接失败: %s' % _e)
            return []

    def inquiry(self, input_field=''):
        # 查询数据集（带 busy 重试）
        # 不清空查询参数
        self.__getConn()
        try:
            sql = "SELECT " + self.__OPT_FIELD + " FROM " + self.__DB_TABLE + \
                self.__OPT_WHERE + self.__OPT_GROUP + self.__OPT_ORDER + self.__OPT_LIMIT
            result = _execute_with_retry(self.__DB_CONN, sql, self.__OPT_PARAM)
            data = result.fetchall()
            # 构造字曲系列
            if self.__OPT_FIELD != "*":

                if input_field != "":
                    field = input_field.split(',')
                else:
                    field = self.__OPT_FIELD.split(',')

                tmp = []
                for row in data:
                    i = 0
                    tmp1 = {}
                    for key in field:
                        tmp1[key] = row[i]
                        i += 1
                    tmp.append(tmp1)
                    del(tmp1)
                data = tmp
                del(tmp)
            else:
                # 将元组转换成列表
                tmp = map(list, data)
                data = tmp
                del(tmp)
            return data
        except Exception as ex:
            return "error: " + str(ex)

    def getField(self, keyName):
        # 取回指定字段
        result = self.field(keyName).select()
        if len(result) == 1:
            return result[0][keyName]
        return None

    def setField(self, keyName, keyValue):
        # 更新指定字段
        return self.save(keyName, (keyValue,))

    def find(self):
        # 取一行数据
        result = self.limit("1").select()
        if len(result) == 1:
            return result[0]
        return None

    def count(self):
        # 取行数
        key = "COUNT(*)"
        data = self.field(key).select()
        try:
            return int(data[0][key])
        except Exception as _e:
            return 0

    def add(self, keys, param):
        # 插入数据
        self.__getConn()
        try:
            values = ""
            for key in keys.split(','):
                values += "?,"
            values = self.checkInput(values[0:len(values) - 1])
            sql = "INSERT INTO " + self.__DB_TABLE + \
                "(" + keys + ") " + "VALUES(" + values + ")"
            result = _execute_with_retry(self.__DB_CONN, sql, param)
            last_id = result.lastrowid
            self.__close()
            self.__DB_CONN.commit()
            return last_id
        except Exception as ex:
            if self.__DB_CONN is not None:
                try:
                    self.__DB_CONN.rollback()
                except Exception as _re:
                    yf.writeFileLog('[db] rollback 失败: %s' % _re)
            self.__close()
            yf.writeFileLog(str(ex))
            return 0

    # 插入数据
    def insert(self, pdata):
        if not pdata:
            return False
        keys, param = self.__format_pdata(pdata)
        return self.add(keys, param)

    # 更新数据
    def update(self, pdata):
        if not pdata:
            return False
        keys, param = self.__format_pdata(pdata)
        return self.save(keys, param)

    # 构造数据
    def __format_pdata(self, pdata):
        keys = pdata.keys()
        keys_str = ','.join(keys)
        param = []
        for k in keys:
            param.append(pdata[k])
        return keys_str, tuple(param)

    def checkInput(self, data):
        if not data:
            return data
        if type(data) != str:
            return data
        checkList = [
            {'d': '<', 'r': '＜'},
            {'d': '>', 'r': '＞'},
            {'d': '\'', 'r': '‘'},
            {'d': '"', 'r': '“'},
            {'d': '&', 'r': '＆'},
            {'d': '#', 'r': '＃'},
            {'d': '<', 'r': '＜'}
        ]
        for v in checkList:
            data = data.replace(v['d'], v['r'])
        return data

    def addAll(self, keys, param):
        # 插入数据
        self.__getConn()
        try:
            values = ""
            for key in keys.split(','):
                values += "?,"
            values = values[0:len(values) - 1]
            sql = "INSERT INTO " + self.__DB_TABLE + \
                "(" + keys + ") " + "VALUES(" + values + ")"
            result = _execute_with_retry(self.__DB_CONN, sql, param)
            self.__DB_CONN.commit()
            return True
        except Exception as ex:
            return "error: " + str(ex)

    def commit(self):
        self.__close()
        self.__DB_CONN.commit()

    def save(self, keys, param):
        # 更新数据
        self.__getConn()
        try:
            opt = ""
            for key in keys.split(','):
                opt += key + "=?,"
            opt = opt[0:len(opt) - 1]
            sql = "UPDATE " + self.__DB_TABLE + " SET " + opt + self.__OPT_WHERE

            if self.__debug:
                yf.writeFileLog(sql + ' ' + str(param))

            # 处理拼接WHERE与UPDATE参数
            tmp = list(param)
            for arg in self.__OPT_PARAM:
                tmp.append(arg)
            self.__OPT_PARAM = tuple(tmp)
            result = _execute_with_retry(self.__DB_CONN, sql, self.__OPT_PARAM)
            self.__close()
            self.__DB_CONN.commit()
            return result.rowcount
        except Exception as ex:
            if self.__DB_CONN is not None:
                try:
                    self.__DB_CONN.rollback()
                except Exception as _re:
                    yf.writeFileLog('[db] rollback 失败: %s' % _re)
            self.__close()
            return "error: " + str(ex)

    def delete(self, id=None):
        # 删除数据
        self.__getConn()
        try:
            if id:
                self.__OPT_WHERE = " WHERE id=?"
                self.__OPT_PARAM = (id,)
            sql = "DELETE FROM " + self.__DB_TABLE + self.__OPT_WHERE
            result = _execute_with_retry(self.__DB_CONN, sql, self.__OPT_PARAM)
            self.__close()
            self.__DB_CONN.commit()
            return result.rowcount
        except Exception as ex:
            if self.__DB_CONN is not None:
                try:
                    self.__DB_CONN.rollback()
                except Exception as _re:
                    yf.writeFileLog('[db] rollback 失败: %s' % _re)
            self.__close()
            return "error: " + str(ex)

    def originExecute(self, sql, param=()):
        self.__getConn()
        try:
            result = _execute_with_retry(self.__DB_CONN, sql, param)
            self.__DB_CONN.commit()
            return result
        except Exception as ex:
            if self.__DB_CONN is not None:
                try:
                    self.__DB_CONN.rollback()
                except Exception as _re:
                    yf.writeFileLog('[db] rollback 失败: %s' % _re)
            return "error: " + str(ex)

    def execute(self, sql, param=()):
        # 执行SQL语句返回受影响行
        self.__getConn()
        try:
            result = _execute_with_retry(self.__DB_CONN, sql, param)
            self.__DB_CONN.commit()
            return result.rowcount
        except Exception as ex:
            if self.__DB_CONN is not None:
                try:
                    self.__DB_CONN.rollback()
                except Exception as _re:
                    yf.writeFileLog('[db] rollback 失败: %s' % _re)
            return "error: " + str(ex)

    def query(self, sql, param=()):
        # 执行SQL语句返回数据集
        self.__getConn()
        try:
            result = _execute_with_retry(self.__DB_CONN, sql, param)
            # 将元组转换成列表
            # data = map(list, result)
            return result
        except Exception as ex:
            return "error: " + str(ex)

    # ------------------------------------------------------------------
    # C1 兼容层：Strict 系列 —— 失败即抛 SqlError（新代码一律用这些）
    # ------------------------------------------------------------------
    def _raise_if_error(self, result, sql='', params=None):
        if isinstance(result, str) and result.startswith('error: '):
            raise SqlError(result, sql=sql, params=params)
        return result

    def executeStrict(self, sql, param=()):
        """同 execute，但失败抛 SqlError（返回值恒为真实 rowcount）。"""
        return self._raise_if_error(self.execute(sql, param), sql, param)

    def queryStrict(self, sql, param=()):
        """同 query，但失败抛 SqlError。"""
        return self._raise_if_error(self.query(sql, param), sql, param)

    def findStrict(self):
        """同 find，但查询失败抛 SqlError（而不是静默返回 None）。"""
        result = self.limit("1").select()
        self._raise_if_error(result)
        if len(result) == 1:
            return result[0]
        return None

    def create(self, name):
        # 创建数据表
        self.__getConn()
        import core.yf as yf
        script = yf.readFile('data/' + name + '.sql')
        result = self.__DB_CONN.executescript(script)
        self.__DB_CONN.commit()
        return result.rowcount

    def fofile(self, filename):
        # 执行脚本
        self.__getConn()
        import core.yf as yf
        script = yf.readFile(filename)
        result = self.__DB_CONN.executescript(script)
        self.__DB_CONN.commit()
        return result.rowcount

    def __close(self):
        # 清理条件属性
        self.__OPT_WHERE = ""
        self.__OPT_FIELD = "*"
        self.__OPT_ORDER = ""
        self.__OPT_LIMIT = ""
        self.__OPT_PARAM = ()

    def close(self):
        # 释放资源（由于使用了线程池，不再物理关闭）
        try:
            self.__DB_CONN = None
        except Exception as _e:
            yf.writeFileLog('[db] 复位连接字段失败: %s' % _e)
