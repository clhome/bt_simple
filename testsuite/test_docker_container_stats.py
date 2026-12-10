# -*- coding: utf-8 -*-
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCKER_DIR = os.path.join(BASE_DIR, 'plugins', 'docker')
INDEX_PY = os.path.join(DOCKER_DIR, 'index.py')
INDEX_HTML = os.path.join(DOCKER_DIR, 'index.html')
DOCKER_JS = os.path.join(DOCKER_DIR, 'js', 'docker.js')
LANG_DIR = os.path.join(DOCKER_DIR, 'lang')

ZH_PATTERN = re.compile(r'[\u4e00-\u9fa5]')


def _load_docker_module():
    web_dir = os.path.join(BASE_DIR, 'web')
    if web_dir not in sys.path:
        sys.path.insert(0, web_dir)
    spec = importlib.util.spec_from_file_location('docker_plugin_stats_test', INDEX_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestDockerContainerStats(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_docker_module()

    def test_01_parse_docker_stats_lines(self):
        raw = '\n'.join([
            json.dumps({
                'ID': 'a' * 64,
                'CPUPerc': '1.25%',
                'MemUsage': '128MiB / 3.84GiB',
                'MemPerc': '3.25%',
                'NetIO': '1.2MB / 850kB',
                'BlockIO': '12MB / 4.5MB',
                'PIDs': '14',
            }),
            'not-json-noise-line',
            '',
            json.dumps({
                'ID': 'b' * 12,
                'CPUPerc': '0.05%',
                'MemUsage': '16MiB',
                'MemPerc': '0.40%',
            }),
        ])
        parsed = self.mod._parse_docker_stats_lines(raw)
        self.assertIn('a' * 64, parsed)
        self.assertEqual(parsed['a' * 64]['cpu_perc'], '1.25%')
        self.assertEqual(parsed['a' * 64]['mem_used'], '128MiB')
        self.assertEqual(parsed['a' * 64]['mem_limit'], '3.84GiB')
        self.assertEqual(parsed['a' * 64]['mem_perc'], '3.25%')
        self.assertEqual(parsed['a' * 64]['net_io'], '1.2MB / 850kB')
        self.assertEqual(parsed['a' * 64]['block_io'], '12MB / 4.5MB')

        self.assertIn('b' * 12, parsed)
        self.assertEqual(parsed['b' * 12]['mem_used'], '16MiB')
        self.assertEqual(parsed['b' * 12]['mem_limit'], '')

    def test_02_con_stats_aggregates_cpu_mem_disk_and_log(self):
        cid_run = '1' * 64
        cid_stop = '2' * 64

        with tempfile.TemporaryDirectory() as tmpdir:
            log_dir = os.path.join(tmpdir, 'containers', cid_run)
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, '%s-json.log' % cid_run)
            with open(log_file, 'wb') as f:
                f.write(b'x' * 4096)

            fake_client = MagicMock()
            fake_client.api.containers.return_value = [
                {
                    'Id': cid_run,
                    'State': 'running',
                    'SizeRw': 18874368,
                    'SizeRootFs': 471859200,
                },
                {
                    'Id': cid_stop,
                    'State': 'exited',
                    'SizeRw': 1024,
                    'SizeRootFs': 204800,
                },
            ]
            fake_client.info.return_value = {'DockerRootDir': tmpdir}

            stats_out = json.dumps({
                'ID': cid_run,
                'CPUPerc': '2.50%',
                'MemUsage': '64MiB / 2GiB',
                'MemPerc': '3.12%',
                'NetIO': '500kB / 120kB',
                'BlockIO': '4MB / 0B',
                'PIDs': '8',
            })

            with patch.object(self.mod, 'getDClient', return_value=fake_client), \
                 patch.object(self.mod.yf, 'execShellRc', return_value=(0, stats_out, '')) as mock_exec:
                res = self.mod.conStats()

            # 必须使用无 Shell 列表传参 + timeout
            mock_exec.assert_called_once()
            args, kwargs = mock_exec.call_args
            self.assertIsInstance(args[0], list)
            self.assertEqual(kwargs.get('shell'), False)
            self.assertGreater(kwargs.get('timeout', 0), 0)

            self.assertTrue(res[cid_run]['running'])
            self.assertEqual(res[cid_run]['cpu_perc'], '2.50%')
            self.assertEqual(res[cid_run]['mem_used'], '64MiB')
            self.assertEqual(res[cid_run]['mem_usage'], '64MiB / 2GiB')
            self.assertEqual(res[cid_run]['size_rw'], 18874368)
            self.assertEqual(res[cid_run]['size_root_fs'], 471859200)
            self.assertEqual(res[cid_run]['log_size'], 4096)

            self.assertFalse(res[cid_stop]['running'])
            self.assertEqual(res[cid_stop]['cpu_perc'], '')
            self.assertEqual(res[cid_stop]['mem_used'], '')
            self.assertEqual(res[cid_stop]['size_rw'], 1024)
            self.assertEqual(res[cid_stop]['size_root_fs'], 204800)
            self.assertIsNone(res[cid_stop]['log_size'])

    def test_03_con_stats_graceful_degradation_when_size_fails_and_no_running(self):
        cid_stop = '3' * 64
        fake_client = MagicMock()
        fake_client.api.containers.side_effect = [
            RuntimeError('timeout'),
            [{'Id': cid_stop, 'State': 'exited'}],
        ]
        fake_client.info.side_effect = RuntimeError('info err')

        with patch.object(self.mod, 'getDClient', return_value=fake_client), \
             patch.object(self.mod.yf, 'execShellRc') as mock_exec:
            res = self.mod.conStats()

        # 无运行中容器时不应调用 docker stats
        mock_exec.assert_not_called()
        self.assertIn(cid_stop, res)
        self.assertIsNone(res[cid_stop]['size_rw'])
        self.assertIsNone(res[cid_stop]['size_root_fs'])

    def test_04_frontend_layout_syntax_and_no_auto_polling(self):
        with open(INDEX_HTML, 'r', encoding='utf-8') as f:
            html = f.read()
        with open(DOCKER_JS, 'r', encoding='utf-8') as f:
            js = f.read()

        # 保持 850px 弹窗宽度（方案 B）
        self.assertIn('resetPluginWinWidth(850);', html)
        self.assertIn('.docker-res-cell', html)
        self.assertIn('.docker-detail-res-grid', html)

        # 容器表头与详情新增资源占用，异步加载 con_stats，无定时轮询
        self.assertIn("pt('资源占用')", js)
        self.assertIn("api.post('con_stats'", js)
        self.assertIn('docker_detail_res_box', js)
        self.assertIn("pt('可写层')", js)
        self.assertIn("pt('虚拟大小')", js)
        self.assertIn("pt('日志大小')", js)
        self.assertNotIn('setInterval(dockerLoadConStats', js)

        res = subprocess.run(
            ['node', '--check', DOCKER_JS],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
        )
        self.assertEqual(res.returncode, 0, 'docker.js syntax error:\n' + res.stderr)

        # 用 Node 真跑紧凑格式化与四舍五入逻辑
        js_probe = (
            'const fs = require("fs");\n'
            'const vm = require("vm");\n'
            'const code = fs.readFileSync(process.argv[1], "utf8");\n'
            'const ctx = {\n'
            '  window: {},\n'
            '  YfPlugin: { createApi: () => ({}) },\n'
            '  YfI18n: { createPluginTranslator: () => (s) => s },\n'
            '  getFormatTime: (s) => s,\n'
            '  toSize: (b) => b + " B",\n'
            '};\n'
            'vm.runInNewContext(code, ctx);\n'
            'const out = {\n'
            '  t1: ctx.dockerFormatShortTime("2026/07/30 13:53:00"),\n'
            '  c1: ctx.dockerFormatCompactCpu("0.00%"),\n'
            '  c2: ctx.dockerFormatCompactCpu("2.67%"),\n'
            '  m1: ctx.dockerFormatCompactMem("60.32MiB"),\n'
            '  m2: ctx.dockerFormatCompactMem("1.6GiB"),\n'
            '  h1: ctx.dockerFormatCompactBytes(471859200),\n'
            '  h2: ctx.dockerFormatCompactBytes(36864),\n'
            '  d1: ctx.dockerCalcDiskBytes({ size_root_fs: 471859200, size_rw: 36864, log_size: 1048576 }),\n'
            '  d2: ctx.dockerCalcDiskBytes({ size_root_fs: null, size_rw: 36864, log_size: 0 }),\n'
            '};\n'
            'console.log(JSON.stringify(out));\n'
        )
        probe_res = subprocess.run(
            ['node', '-e', js_probe, DOCKER_JS],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
        )
        self.assertEqual(probe_res.returncode, 0, 'node probe failed:\n' + probe_res.stderr)
        vals = json.loads(probe_res.stdout.strip())
        self.assertEqual(vals['t1'], '2026/07/30')
        self.assertEqual(vals['c1'], '0%')
        self.assertEqual(vals['c2'], '3%')
        self.assertEqual(vals['m1'], '60M')
        self.assertEqual(vals['m2'], '2G')
        self.assertEqual(vals['h1'], '450M')
        self.assertEqual(vals['h2'], '36K')
        self.assertEqual(vals['d1'], 471859200 + 1048576)
        self.assertEqual(vals['d2'], 36864)

    def test_05_i18n_and_encoding(self):
        required_keys = [
            '资源占用',
            '内存',
            '硬盘',
            '可写层',
            '虚拟大小',
            '日志大小',
            '网络 I/O',
            '磁盘 I/O',
            '正在采集...',
            '获取容器资源占用失败:',
        ]
        for lang in ('zh-CN', 'zh-TW', 'en', 'de', 'fr', 'it'):
            path = os.path.join(LANG_DIR, f'{lang}.json')
            with open(path, 'rb') as fb:
                raw = fb.read()
            self.assertFalse(raw.startswith(b'\xef\xbb\xbf'), f'{path} has UTF-8 BOM')
            self.assertNotIn(b'\r\n', raw, f'{path} has CRLF')
            data = json.loads(raw.decode('utf-8'))
            for k in required_keys:
                self.assertIn(k, data, f'[{lang}] missing key: {k}')
                self.assertTrue(str(data[k]).strip(), f'[{lang}] empty value: {k}')
                if lang in ('en', 'de', 'fr', 'it'):
                    self.assertFalse(ZH_PATTERN.search(data[k]), f'[{lang}] leaked Chinese: {k} -> {data[k]}')

        for p in (INDEX_PY, INDEX_HTML, DOCKER_JS):
            with open(p, 'rb') as fb:
                raw = fb.read()
            self.assertFalse(raw.startswith(b'\xef\xbb\xbf'), f'{p} has UTF-8 BOM')
            self.assertNotIn(b'\r\n', raw, f'{p} has CRLF')


if __name__ == '__main__':
    unittest.main()

