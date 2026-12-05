# coding: utf-8
"""OpenResty 可靠性、适应性与性能优化回归测试。

覆盖生产事故复盘中暴露的根源缺陷：
1. openresty.service.tpl 缺少 PIDFile / StartLimitBurst / RestartSec 且 KillMode=process，
   导致端口冲突时 2.5s 重试循环绕过 systemd 默认 10s/5 次熔断、无限重启写爆磁盘。
2. initDreplace() 对已存在的旧版 openresty.service 自动平滑升级，已加固时零写入零 reload。
3. restyOp('reload') 绝不 kill 正常服务；restyOp('start') 拦截外部端口冲突、整组清理脱管多 PID 孤儿进程。
4. isSupportHttp3() 改为语义化版本判断（>= 1.25 或 rtmp），兼容 1.31.x 及未来所有版本。
5. healVhostHttp2Content() / healVhostHttp2Conf() 幂等迁移旧 `listen ... http2` 弃用语法。
6. check.sh 具备 flock 防并发、activating/reloading 避让、外部端口冲突保护与优雅清理。
"""
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(ROOT, 'web')
if WEB_DIR not in sys.path:
    sys.path.insert(0, WEB_DIR)

PLUGIN_DIR = os.path.join(ROOT, 'plugins', 'openresty')
SERVICE_TPL = os.path.join(PLUGIN_DIR, 'init.d', 'openresty.service.tpl')
CHECK_SH = os.path.join(PLUGIN_DIR, 'check.sh')
INDEX_PY = os.path.join(PLUGIN_DIR, 'index.py')


def _load_openresty_module():
    spec = importlib.util.spec_from_file_location('yf_openresty_reliability_test', INDEX_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _read_text(path):
    with io.open(path, 'r', encoding='utf-8') as f:
        return f.read()


class TestOpenRestyServiceTemplateAndUpgrade(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='yf_or_rel_')
        self.server_dir = os.path.join(self.tmp, 'server')
        self.systemd_dir = os.path.join(self.tmp, 'systemd')
        os.makedirs(os.path.join(self.server_dir, 'openresty', 'nginx', 'sbin'), exist_ok=True)
        os.makedirs(os.path.join(self.server_dir, 'openresty', 'nginx', 'conf'), exist_ok=True)
        os.makedirs(os.path.join(self.server_dir, 'openresty', 'init.d'), exist_ok=True)
        os.makedirs(self.systemd_dir, exist_ok=True)
        # 假 nginx 二进制以满足 isInstalled()
        with open(os.path.join(self.server_dir, 'openresty', 'nginx', 'sbin', 'nginx'), 'w', encoding='utf-8') as f:
            f.write('#!/bin/sh\n')
        self.mod = _load_openresty_module()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_service_tpl_has_hardened_directives(self):
        tpl = _read_text(SERVICE_TPL)
        self.assertIn('StartLimitIntervalSec=60', tpl)
        self.assertIn('StartLimitBurst=5', tpl)
        self.assertIn('PIDFile={$SERVER_PATH}/openresty/nginx/logs/nginx.pid', tpl)
        self.assertIn('ExecStartPre={$SERVER_PATH}/openresty/bin/openresty -t -c', tpl)
        self.assertIn('ExecStop=/bin/kill -s QUIT $MAINPID', tpl)
        self.assertIn('KillMode=mixed', tpl)
        self.assertIn('RestartSec=5s', tpl)
        self.assertNotIn('KillMode=process', tpl)
        self.assertNotIn('openresty -s quit', tpl)

    def test_02_initDreplace_upgrades_legacy_service_and_skips_hardened(self):
        unit_path = os.path.join(self.systemd_dir, 'openresty.service')
        legacy_unit = (
            '[Unit]\nDescription=OpenResty\nAfter=network.target\n\n'
            '[Service]\nType=forking\nExecStart=/www/server/openresty/bin/openresty\n'
            'KillMode=process\nRestart=on-failure\n'
        )
        with open(unit_path, 'w', encoding='utf-8') as f:
            f.write(legacy_unit)

        cmds = []

        def fake_exec(cmd, *args, **kwargs):
            cmds.append(cmd)
            return ('', '')

        with patch.object(self.mod.yf, 'getServerDir', return_value=self.server_dir), \
             patch.object(self.mod.yf, 'getPluginDir', return_value=os.path.join(ROOT, 'plugins')), \
             patch.object(self.mod.yf, 'systemdCfgDir', return_value=self.systemd_dir), \
             patch.object(self.mod, 'checkAuthEq', return_value=True), \
             patch.object(self.mod.yf, 'execShell', side_effect=fake_exec):
            self.mod.initDreplace()
            upgraded = _read_text(unit_path)
            self.assertIn('KillMode=mixed', upgraded)
            self.assertIn('StartLimitBurst=5', upgraded)
            self.assertIn('ExecStop=/bin/kill -s QUIT $MAINPID', upgraded)
            self.assertIn('PIDFile=', upgraded)
            self.assertIn('systemctl daemon-reload', cmds)

            # 第二次调用：已加固，必须零写入、零 daemon-reload
            cmds.clear()
            self.mod.initDreplace()
            self.assertNotIn('systemctl daemon-reload', cmds)


class TestOpenRestyPortConflictAndReloadSafety(unittest.TestCase):
    def setUp(self):
        self.mod = _load_openresty_module()

    def test_01_getPortPids_returns_all_unique_pids(self):
        ss_out = (
            'LISTEN 0 511 0.0.0.0:80 0.0.0.0:* '
            'users:(("nginx",pid=3265273,fd=44),("nginx",pid=3265272,fd=44),("nginx",pid=3265271,fd=44))\n'
            'LISTEN 0 511 [::]:80 [::]:* '
            'users:(("nginx",pid=3265273,fd=45),("nginx",pid=3265271,fd=45))\n'
        )
        with patch.object(self.mod.yf, 'execShell', return_value=(ss_out, '')):
            pids = self.mod.getPortPids(80)
            self.assertEqual(pids, [3265273, 3265272, 3265271])
            self.assertEqual(self.mod.getPortPid(80), 3265273)

    def test_02_reload_never_kills_running_openresty(self):
        cmds = []

        def fake_exec(cmd, *args, **kwargs):
            cmds.append(cmd)
            return ('', '')

        with patch.object(self.mod, 'isInstalled', return_value=True), \
             patch.object(self.mod, 'confSelfHeal'), \
             patch.object(self.mod, 'initDreplace', return_value='/fake/init.d/openresty'), \
             patch.object(self.mod.yf, 'checkWebConfig', return_value=True), \
             patch.object(self.mod.yf, 'getOs', return_value='linux'), \
             patch.object(self.mod, '_findPortConflicts') as mock_conflict, \
             patch.object(self.mod.yf, 'execShell', side_effect=fake_exec):
            res = self.mod.restyOp('reload')
            self.assertEqual(res, 'ok')
            mock_conflict.assert_not_called()
            self.assertFalse(any('kill' in c for c in cmds))
            self.assertIn('systemctl reload openresty', cmds)

    def test_03_start_blocks_on_foreign_port_occupant(self):
        cmds = []

        with patch.object(self.mod, 'isInstalled', return_value=True), \
             patch.object(self.mod, 'confSelfHeal'), \
             patch.object(self.mod, '_findPortConflicts', return_value=('foreign', (443, 'apache2', 9988), [])), \
             patch.object(self.mod.yf, 'execShell', side_effect=lambda c, *a, **k: cmds.append(c) or ('', '')):
            res = self.mod.restyOp('start')
            self.assertIn('ERROR:', res)
            self.assertIn('443', res)
            self.assertIn('apache2', res)
            self.assertEqual(cmds, [])

    def test_04_start_cleans_orphan_nginx_group_when_systemd_inactive(self):
        cmds = []
        killed = []

        with patch.object(self.mod, 'isInstalled', return_value=True), \
             patch.object(self.mod, 'confSelfHeal'), \
             patch.object(self.mod, 'initDreplace', return_value='/fake/init.d/openresty'), \
             patch.object(self.mod.yf, 'checkWebConfig', return_value=True), \
             patch.object(self.mod.yf, 'getOs', return_value='linux'), \
             patch.object(self.mod, '_findPortConflicts', side_effect=[
                 ('nginx', None, [1001, 1002, 1003]),
                 ('free', None, []),
             ]), \
             patch.object(self.mod, '_isSystemdActive', return_value=False), \
             patch.object(self.mod, 'status', return_value='start'), \
             patch.object(self.mod.time, 'sleep'), \
             patch.object(self.mod.os, 'kill', side_effect=lambda p, s: killed.append((p, s))), \
             patch.object(self.mod.yf, 'execShell', side_effect=lambda c, *a, **k: cmds.append(c) or ('', '')):
            res = self.mod.restyOp('start')
            self.assertEqual(res, 'ok')
            self.assertEqual(killed, [
                (1001, self.mod.signal.SIGTERM),
                (1002, self.mod.signal.SIGTERM),
                (1003, self.mod.signal.SIGTERM),
            ])
            self.assertIn('systemctl reset-failed openresty', cmds)
            self.assertIn('systemctl start openresty', cmds)


class TestHttp3VersionAndVhostHttp2SelfHeal(unittest.TestCase):
    def setUp(self):
        self.mod = _load_openresty_module()

    def test_01_isSupportHttp3_semantic_version(self):
        import core.yf as yf
        for ver in ('1.25.3', '1.27.1', '1.29.2', '1.31.1', '1.31.9.1', '2.0.0', 'rtmp', 'rtmp-1.0'):
            self.assertTrue(yf.isSupportHttp3(ver), f'期望 {ver} 支持 HTTP/3 与独立 http2 指令')
        for ver in ('1.17.8', '1.19.3', '1.21.4', '1.24.0', '', None, 'invalid'):
            self.assertFalse(yf.isSupportHttp3(ver), f'期望 {ver} 不支持 HTTP/3')

    def test_02_healVhostHttp2Content_idempotent_and_safe(self):
        legacy_conf = (
            'server\n{\n'
            '\tlisten 80;\n'
            '\tlisten 443 ssl http2;\n'
            '\tlisten [::]:443 ssl http2 default_server;\n'
            '\t#listen 443 ssl http2;\n'
            '\tserver_name demo.example.com;\n'
            '}\n'
        )
        healed, changed = self.mod.healVhostHttp2Content(legacy_conf)
        self.assertTrue(changed)
        self.assertIn('\tlisten 443 ssl;\n', healed)
        self.assertIn('\tlisten [::]:443 ssl default_server;\n', healed)
        self.assertIn('\thttp2 on;\n', healed)
        # 注释行不得被误改
        self.assertIn('\t#listen 443 ssl http2;\n', healed)

        # 幂等验证：再次运行不应修改
        healed2, changed2 = self.mod.healVhostHttp2Content(healed)
        self.assertFalse(changed2)
        self.assertEqual(healed2, healed)

    def test_03_healVhostHttp2Content_no_duplicate_http2_on(self):
        mixed_conf = (
            'server {\n'
            '\tlisten 443 ssl http2;\n'
            '\thttp2 on;\n'
            '}\n'
        )
        healed, changed = self.mod.healVhostHttp2Content(mixed_conf)
        self.assertTrue(changed)
        self.assertEqual(healed.count('http2 on;'), 1)


class TestCheckShHardening(unittest.TestCase):
    def test_check_sh_contracts(self):
        src = _read_text(CHECK_SH)
        self.assertIn('flock -n', src)
        self.assertIn('activating', src)
        self.assertIn('reloading', src)
        self.assertIn('has_foreign_port_conflict', src)
        self.assertIn('kill -TERM', src)
        self.assertIn('xargs -r', src)
        self.assertIn('grep -v python', src)


if __name__ == '__main__':
    unittest.main()
