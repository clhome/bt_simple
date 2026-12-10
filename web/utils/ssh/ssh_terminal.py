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
# SSH终端操作
# ---------------------------------------------------------------------------------

import json
import time
import os
import sys
import socket
import threading
import re

from io import BytesIO, StringIO
import logging

_log = logging.getLogger('yf.ssh_terminal')

import core.yf as yf
import paramiko

from flask_socketio import SocketIO, emit, send

# 主机名会拼进 <server>/webssh/host/<主机名>/info.json 的路径 → 白名单挡住路径穿越
_HOST_RE = re.compile(r'^[A-Za-z0-9:][A-Za-z0-9.:_-]{0,253}$')


class ssh_terminal(object):

    __debug_file =  'logs/ssh_terminal.log'
    __log_type = 'SSH终端'

    # websocketio 唯一标识
    __sid = ''

    __host = None
    __type = '0'
    __port = 22
    __user = None
    __pass = None
    __pkey = None
    __key_passwd = None

    __rep_ssh_config = False
    __rep_ssh_service = False
    __sshd_config_backup = None

    __ssh = None
    __tp = None
    __ps = None

    __ssh_list = {}
    __ssh_last_request_time = {}
    __session_resources = {}

    # lock
    _instance_lock = threading.Lock()

    def __init__(self):
        self.__debug_file = yf.getPanelDir()+ '/logs/ssh_terminal.log'
        ht = threading.Thread(target=self.heartbeat, daemon=True)
        ht.start()

    def closeSession(self, sid):
        """安全关闭指定 sid 的 SSH channel 与底层 Transport/SSHClient，防止资源泄漏。"""
        cur_ssh = self.__ssh_list.pop(sid, None)
        self.__ssh_last_request_time.pop(sid, None)
        res = self.__session_resources.pop(sid, None)
        if cur_ssh is not None:
            try:
                cur_ssh.close()
            except Exception as _e:
                _log.debug('[ssh_terminal] 关闭 SSH channel 失败: %s', _e)
        if res is not None:
            try:
                res.close()
            except Exception as _e:
                _log.debug('[ssh_terminal] 关闭 SSH 底层连接失败: %s', _e)

    @classmethod
    def instance(cls, *args, **kwargs):
        if not hasattr(ssh_terminal, "_instance"):
            with ssh_terminal._instance_lock:
                if not hasattr(ssh_terminal, "_instance"):
                    ssh_terminal._instance = ssh_terminal(*args, **kwargs)
        return ssh_terminal._instance

    def debug(self, msg):
        msg = "{} - {}:{} => {} \n".format(yf.formatDate(),
                                           self.__host, self.__port, msg)
        if not yf.isDebugMode():
            return
        yf.writeFile(self.__debug_file, msg, 'a+')

    def returnMsg(self, status, msg, *args):
        return yf.returnData(status, msg, None, *args)

    def restartSsh(self, act='reload'):
        '''
        重启ssh 无参数传递
        '''
        version = yf.readFile('/etc/redhat-release')
        if not os.path.exists('/etc/redhat-release'):
            yf.safeExecShell(['service', 'ssh', act])
        elif version.find(' 7.') != -1 or version.find(' 8.') != -1:
            yf.safeExecShell(["systemctl", act, "sshd.service"])
        else:
            yf.safeExecShell(["/etc/init.d/sshd", act])

    def isRunning(self, rep=False):
        try:
            if rep and self.__rep_ssh_service:
                self.restartSsh('stop')
                return True

            status = self.getSshStatus()
            if not status:
                self.restartSsh('start')
                self.__rep_ssh_service = True
                return True
            return False
        except Exception as _e:
            return False

    def setSshdConfig(self, rep=False):
        self.isRunning(rep)
        if rep and not self.__rep_ssh_config:
            return False

        try:
            sshd_config_file = '/etc/ssh/sshd_config'
            if not os.path.exists(sshd_config_file):
                return False

            sshd_config = yf.readFile(sshd_config_file)
            if not sshd_config:
                return False

            if rep:
                if self.__sshd_config_backup:
                    yf.writeFile(sshd_config_file, self.__sshd_config_backup)
                    self.restartSsh()
                return True

            pin = r'^\s*PubkeyAuthentication\s+(yes|no)'
            pubkey_status = re.findall(pin, sshd_config, re.I)
            if pubkey_status:
                if pubkey_status[0] == 'yes':
                    pubkey_status = True
                else:
                    pubkey_status = False

            pin = r'^\s*RSAAuthentication\s+(yes|no)'
            rsa_status = re.findall(pin, sshd_config, re.I)
            if rsa_status:
                if rsa_status[0] == 'yes':
                    rsa_status = True
                else:
                    rsa_status = False

            self._sshd_config_backup = sshd_config
            is_write = False
            if not pubkey_status:
                sshd_config = re.sub(
                    r'\n#?PubkeyAuthentication\s\w+', '\nPubkeyAuthentication yes', sshd_config)
                is_write = True
            if not rsa_status:
                sshd_config = re.sub(
                    r'\n#?RSAAuthentication\s\w+', '\nRSAAuthentication yes', sshd_config)
                is_write = True

            if is_write:
                yf.writeFile(sshd_config_file, sshd_config)
                self.__rep_ssh_config = True
                self.restartSsh()
            else:
                self.__sshd_config_backup = None
            return True
        except Exception as _e:
            return False

    def setSid(self, sid):
        self.__sid = sid

    def connect(self, sid):
        # self.connectBySocket()
        if self.__host in ['127.0.0.1', 'localhost']:
            return self.connectLocalSsh(sid)
        else:
            return self.connectBySocket(sid)

    __lock = False

    def connectLocalSsh(self, sid):
        if self.__lock :
            return self.returnMsg(False, 'ssh.py_msg_5d5712')
        self.__lock = True

        try:
            yf.createSshInfo()
            self.__ps = paramiko.SSHClient()
            # B507 豁免：同 ssh_local.py，沿用历史信任策略（严格校验 known_hosts 属行为变更，
            # 会中断既有用户流程，已记入 task.md 待评估）。
            self.__ps.set_missing_host_key_policy(paramiko.AutoAddPolicy())  # nosec B507  # 沿用历史信任策略，见上方说明

            self.__port = yf.getSSHPort()
            
            # 主动读取本地生成的私钥作为保底认证凭据
            local_key = None
            try:
                ssh_dir = yf.getSshDir()
                key_path = os.path.join(ssh_dir, 'id_rsa')
                if os.path.exists(key_path):
                    local_key = paramiko.RSAKey.from_private_key_file(key_path)
            except Exception as ke:
                self.debug("加载本地私钥失败: " + str(ke))
            
            connected = False
            last_err = None
            for try_host in [self.__host, '127.0.0.1', 'localhost']:
                try:
                    if local_key:
                        self.__ps.connect(try_host, self.__port, pkey=local_key, timeout=60)
                    else:
                        self.__ps.connect(try_host, self.__port, timeout=60)
                    connected = True
                    break
                except Exception as e:
                    last_err = e
            
            if not connected:
                self.setSshdConfig(True)
                self.__ps.close()
                e = str(last_err)
                if e.find('websocket error!') != -1:
                    return self.returnMsg(True, 'common.connect_success')
                if e.find('Authentication timeout') != -1:
                    self.debug("认证超时{}".format(e))
                    return self.returnMsg(False, 'ssh.py_msg_56a52c', e)
                if e.find('Connection reset by peer') != -1:
                    self.debug('目标服务器主动拒绝连接')
                    return self.returnMsg(False, 'ssh.py_msg_26793c')
                if e.find('Error reading SSH protocol banner') != -1:
                    self.debug('协议头响应超时')
                    return self.returnMsg(False, 'utils.py_msg_c9db32', e)
                if not e:
                    self.debug('SSH协议握手超时')
                    return self.returnMsg(False, 'ssh.py_msg_96a6e8')
                err = yf.getTracebackInfo()
                self.debug(err)
                return self.returnMsg(False, 'ssh.py_msg_fd6cab', err)

            self.debug('local-ssh:认证成功，正在构建会话通道')
            ssh = self.__ps.invoke_shell(
                term='xterm', width=83, height=21, environment={'LANG': 'C.UTF-8', 'LC_ALL': 'C.UTF-8'})
            ssh.setblocking(0)
            self.__ssh_list[sid] = ssh
            yf.writeLog(self.__log_type, '成功登录到SSH服务器 [{}:{}]'.format(
                self.__host, self.__port))
            self.debug('local-ssh:通道已构建')

            return self.returnMsg(True, 'common.connect_success')
        finally:
            self.__lock = False

    def connectBySocket(self, sid):
        if self.__lock :
            return self.returnMsg(False, 'ssh.py_msg_5d5712')
        self.__lock = True
        try:
            if not self.__host:
                return self.returnMsg(False, 'ssh.py_msg_c11397')
            if not self.__user:
                self.__user = 'root'
            if not self.__port:
                self.__port = 22

            self.setSshdConfig(True)
            sock = None
            num = 0
            while num < 5:
                num += 1
                try:
                    self.debug('正在尝试第{}次连接'.format(num))
                    if self.__rep_ssh_config:
                        time.sleep(0.1)
                    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    sock.settimeout(2 + num)
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 8192)
                    sock.connect((self.__host, self.__port))
                    break
                except Exception as e:
                    if sock is not None:
                        try:
                            sock.close()
                        except Exception as _se:
                            _log.debug('[ssh_terminal] 关闭失败 socket 异常: %s', _se)
                        sock = None
                    if num == 5:
                        self.setSshdConfig(True)
                        self.debug('重试连接失败,{}'.format(e))
                        return self.returnMsg(False, 'ssh.py_msg_e4dda7', self.__host, self.__port)
                    else:
                        time.sleep(0.2)

            tp = paramiko.Transport(sock)
            self.__tp = tp
            try:
                tp.start_client()
                tp.banner_timeout = 60
                if not self.__pass and not self.__pkey:
                    tp.close()
                    return self.returnMsg(False, 'ssh.py_msg_cab13e', self.__host, self.__port)

                if self.__pkey != '' and self.__type != '0':
                    self.debug('正在认证私钥')
                    p_file = StringIO(str(self.__pkey.replace('\\n', '\n')))
                    key_pwd = self.__key_passwd if self.__key_passwd else None
                    try:
                        p_file.seek(0)
                        pkey = paramiko.RSAKey.from_private_key(p_file, password=key_pwd)
                    except Exception as _e:
                        try:
                            p_file.seek(0)  # 重置游标
                            pkey = paramiko.Ed25519Key.from_private_key(
                                p_file, password=key_pwd)
                        except Exception as _e:
                            try:
                                p_file.seek(0)
                                pkey = paramiko.ECDSAKey.from_private_key(p_file, password=key_pwd)
                            except Exception as _e:
                                p_file.seek(0)
                                pkey = paramiko.DSSKey.from_private_key(p_file, password=key_pwd)

                    tp.auth_publickey(username=self.__user, key=pkey)
                else:
                    try:
                        tp.auth_none(self.__user)
                    except Exception as e:
                        e = str(e)
                        if e.find('keyboard-interactive') >= 0:
                            tp.auth_interactive(self.__user, lambda t, i, p: [self.__pass or '' for _ in p])
                        else:
                            self.debug('正在认证密码')
                            tp.auth_password(
                                username=self.__user, password=self.__pass)
            except Exception as e:
                self.setSshdConfig(True)
                try:
                    tp.close()
                except Exception as _te:
                    _log.debug('[ssh_terminal] 关闭失败 Transport 异常: %s', _te)
                e = str(e)
                if e.find('Authentication timeout') != -1:
                    self.debug("认证超时{}".format(e))
                    return self.returnMsg(False, 'ssh.py_msg_56a52c', e)
                if e.find('Authentication failed') != -1:
                    self.debug('认证失败{}'.format(e))
                    return self.returnMsg(False, 'ssh.py_msg_7b0ed6', e + "," + self.__user + "@" + self.__host + ":" + str(self.__port))
                if e.find('Bad authentication type; allowed types') != -1:
                    self.debug('认证失败{}'.format(e))
                    if self.__host in ['127.0.0.1', 'localhost'] and self.__pass == 'none':
                        return self.returnMsg(False, 'ssh.py_msg_7b0ed6', "Authentication failed ," + self.__user + "@" + self.__host + ":" + str(self.__port))
                    return self.returnMsg(False, 'ssh.py_msg_ba72de', e)
                if e.find('Connection reset by peer') != -1:
                    self.debug('目标服务器主动拒绝连接')
                    return self.returnMsg(False, 'ssh.py_msg_26793c')
                if e.find('Error reading SSH protocol banner') != -1:
                    self.debug('协议头响应超时')
                    return self.returnMsg(False, 'utils.py_msg_c9db32', e)
                if not e:
                    self.debug('SSH协议握手超时')
                    return self.returnMsg(False, 'ssh.py_msg_96a6e8')
                err = yf.getTracebackInfo()
                self.debug(err)
                return self.returnMsg(False, 'ssh.py_msg_fd6cab', err)

            self.debug('认证成功，正在构建会话通道')

            ssh = tp.open_session()
            ssh.update_environment({'LANG': 'C.UTF-8', 'LC_ALL': 'C.UTF-8'})
            ssh.get_pty(term='xterm', width=100, height=34)
            ssh.invoke_shell()
            ssh.setblocking(0)
            self.closeSession(sid)
            self.__ssh_list[sid] = ssh
            self.__session_resources[sid] = tp
            yf.writeLog(self.__log_type, '成功登录到SSH服务器 [{}:{}]'.format(
                self.__host, self.__port))
            self.debug('通道已构建')
        except Exception as e:
            return self.returnMsg(False, str(e))
        finally:
            self.__lock = False

        return self.returnMsg(True, 'common.connect_success')

    def getSshInfo(self, file):
        rdata = yf.readFile(file)
        destr = yf.deDoubleCrypt('mdserver-web', rdata)
        return json.loads(destr)

    def setAttr(self, sid, info):
        host = info.get('host')
        if not isinstance(host, str) or not _HOST_RE.match(host.strip()):
            return self.returnMsg(False, 'utils.py_msg_b0ede7', 'host 参数不合法')
        self.__host = host.strip()

        # 外部连接获取
        if not self.__host in ['127.0.0.1', 'localhost']:
            dst_info = yf.getServerDir() + '/webssh/host/' + self.__host + '/info.json'
            if os.path.exists(dst_info):
                info = self.getSshInfo(dst_info)

        if not isinstance(info, dict):
            return self.returnMsg(False, 'utils.py_msg_b0ede7', '主机配置不合法')

        if 'type' in info:
            self.__type = info['type']

        if 'port' in info:
            try:
                port = int(info['port'])
            except (TypeError, ValueError):
                return self.returnMsg(False, 'utils.py_msg_b0ede7', 'port 参数不合法')
            if not 1 <= port <= 65535:
                return self.returnMsg(False, 'utils.py_msg_b0ede7', 'port 参数不合法')
            self.__port = port
        if 'username' in info:
            self.__user = info['username']
        if 'pkey' in info:
            self.__pkey = info['pkey']
        if 'password' in info:
            self.__pass = info['password']
        if 'pkey_passwd' in info:
            self.__key_passwd = info['pkey_passwd']

        # print(self.__host, self.__pass, self.__key_passwd)
        try:
            result = self.connect(sid)
            # print(result)
        except Exception as ex:
            import traceback
            err_msg = traceback.format_exc()
            return self.returnMsg(False, 'utils.py_msg_b0ede7', str(ex) + "\n" + err_msg)
        return result

    def send(self):
        pass

    def close(self):
        try:
            if self.__ssh:
                self.__ssh.close()
            if self.__tp:  # 关闭宿主服务
                self.__tp.close()
            if self.__ps:
                self.__ps.close()
        except Exception as _e:
            _log.debug('[ssh_terminal] 关闭通道失败: %s', _e)

    def resize(self, sid, data):
        try:
            self.__ssh_list[sid].resize_pty(
                width=data['cols'], height=data['rows'])
            return True
        except Exception as _e:
            return False

    def wsSend(self, recv):
        try:
            t = recv.decode("utf-8")
            import re
            def decode_bash_escape(m):
                try:
                    return bytes(int(x, 8) for x in m.group(1).split('\\')[1:]).decode('utf-8', 'ignore')
                except Exception as _e:
                    return m.group(0)
            
            # Decode ls octal escapes like ''$'\344\270\213' to UTF-8 characters
            t = re.sub(r"(?:''|')?\$'((?:\\[0-7]{1,3})+)'", decode_bash_escape, t)
            
            return emit('server_response', {'data': t})
        except Exception as e:
            return emit('server_response', {'data': recv})

    def wsSendConnect(self):
        return emit('server_connect', {'data': 'ok'})

    def wsSendReConnect(self):
        return emit('server_reconnect', {'data': 'ok'})

    def heartbeat(self):
        while True:
            time.sleep(3)
            try:
                cur_time = time.time()
                for x in list(self.__ssh_list.keys()):
                    if x not in self.__ssh_last_request_time:
                        continue
                    ssh_last_time = self.__ssh_last_request_time[x]
                    sid_off_cos = cur_time - ssh_last_time
                    if sid_off_cos > 180:
                        cur_ssh = self.__ssh_list.get(x)
                        if cur_ssh is not None:
                            try:
                                if not cur_ssh.exit_status_ready():
                                    cur_ssh.send("exit\r\n")
                            except Exception as _he:
                                _log.debug('[ssh_terminal] heartbeat 发送 exit 失败: %s', _he)
                        self.closeSession(x)
            except Exception as _e:
                _log.debug('[ssh_terminal] heartbeat 巡检异常: %s', _e)

    def run(self, sid, info):
        self.__sid = sid
        if not self.__sid:
            return self.wsSend('WebSocketIO无效')

        self.__ssh_last_request_time[sid] = time.time()
        if not sid in self.__ssh_list:
            if type(info) == dict and 'host' in info:
                result = self.setAttr(sid, info)
                if result['status']:
                    return self.wsSendConnect()
                else:
                    return self.wsSend(result['msg'])
            else:
                return self.wsSendReConnect()

        result = self.returnMsg(False, '')
        if sid in self.__ssh_list:
            if isinstance(info, dict) and 'resize' in info:
                self.resize(sid, info)
            result = self.returnMsg(True, 'common.connected')
            if result['status']:
                if type(info) == str:
                    time.sleep(0.1)
                    cur_ssh = self.__ssh_list[sid]
                    if cur_ssh.exit_status_ready():
                        self.wsSend("logout\r\n")
                        del(self.__ssh_list[sid])
                        return
                    cur_ssh.send(info)
                    try:
                        time.sleep(0.005)
                        recv = cur_ssh.recv(8192)
                        return self.wsSend(recv)
                    except Exception as ex:
                        return self.wsSend('')
            else:
                return self.wsSend(result['msg'])
