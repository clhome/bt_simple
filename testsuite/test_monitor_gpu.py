# -*- coding: utf-8 -*-
"""监控菜单计算资源 GPU 监控回归测试套件。

覆盖：
1. system.sql 的 cpuio 表包含 gpu 字段。
2. 老库（缺失 cpuio.gpu 列）在 initDBFile() 与 getCpuIoByDB() 时平滑自愈并保留历史记录。
3. monitor.isGpuDetectEnabled() 直查 option 表（不吃跨进程 _option_cache 滞后）。
4. monitor.getGpuUsed() 在关闭检测时不触发 nvidia-smi；开启检测时采集单卡/多卡平均利用率并兜底非法值。
5. monitor.run() 与 query.getCpuIoByDB() 端到端写入和读取 GPU 监控值。
6. monitor.html 模板随 gpu_detect 切换标题与 data-gpu-detect 属性。
7. control.js 语法校验与 Node.js 行为验证（开启/关闭 GPU 时图例、系列、降采样及历史 null 值处理）。
8. 6 国语言词典对齐与 LF / UTF-8 无 BOM 编码规范。
"""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import jinja2

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WEB = os.path.join(ROOT, 'web')
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if WEB not in sys.path:
    sys.path.insert(0, WEB)

if 'psutil' not in sys.modules:
    sys.modules['psutil'] = mock.MagicMock()

import core.yf as yf  # noqa: E402
from testsuite._isolation import isolate  # noqa: E402

_PANEL_TMP, _ = isolate('monitor_gpu')

import thisdb  # noqa: E402
import utils.system  # noqa: E402

MONITOR_MOD = sys.modules['utils.system.monitor']
QUERY_MOD = sys.modules['utils.system.query']
monitor = MONITOR_MOD.monitor


class TestMonitorGpuBackend(unittest.TestCase):
    """后端采集、老库自愈迁移与查询接口回归。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='yf_gpu_mon_')
        self.data_dir = os.path.join(self.tmp, 'data')
        os.makedirs(self.data_dir, exist_ok=True)
        sql_dir = os.path.join(self.tmp, 'web', 'admin', 'setup', 'sql')
        os.makedirs(sql_dir, exist_ok=True)
        shutil.copy(
            os.path.join(WEB, 'admin', 'setup', 'sql', 'system.sql'),
            os.path.join(sql_dir, 'system.sql')
        )

        self.patch_dir = mock.patch.object(yf, 'getPanelDir', lambda *a, **k: self.tmp)
        self.patch_data = mock.patch.object(yf, 'getPanelDataDir', lambda *a, **k: self.data_dir)
        self.patch_dir.start()
        self.patch_data.start()

        MONITOR_MOD._GPU_COL_ENSURED_DBS.clear()
        self.mon = monitor()
        self.mon._dbfile = os.path.join(self.data_dir, 'system.db')

    def tearDown(self):
        self.patch_data.stop()
        self.patch_dir.stop()
        MONITOR_MOD._GPU_COL_ENSURED_DBS.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_system_sql_contains_gpu_column(self):
        with open(os.path.join(WEB, 'admin', 'setup', 'sql', 'system.sql'), 'r', encoding='utf-8') as f:
            sql_text = f.read()
        self.assertIn('`gpu` TEXT', sql_text)

    def test_legacy_db_auto_migrates_gpu_column_preserving_history(self):
        # 构造不含 gpu 列的老版 system.db 并写入历史数据
        conn = sqlite3.connect(self.mon._dbfile)
        try:
            conn.executescript("""
                CREATE TABLE cpuio (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pro TEXT,
                    mem TEXT,
                    addtime INTEGER
                );
                INSERT INTO cpuio (pro, mem, addtime) VALUES ('12.5', '40.0', 1700000000);
            """)
            conn.commit()
        finally:
            conn.close()

        # query.getCpuIoByDB 触发平滑自愈，历史记录保留且 gpu 为 None
        rows = QUERY_MOD.getCpuIoByDB(1699999900, 1700000100)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['pro'], '12.5')
        self.assertEqual(rows[0]['mem'], '40.0')
        self.assertIsNone(rows[0]['gpu'])

        conn = sqlite3.connect(self.mon._dbfile)
        try:
            cols = [r[1] for r in conn.execute('PRAGMA table_info(cpuio)').fetchall()]
        finally:
            conn.close()
        self.assertIn('gpu', cols)

    def test_is_gpu_detect_enabled_bypasses_option_cache(self):
        # 模拟 Web 进程修改了 DB，但本进程 thisdb._option_cache 仍存有旧值
        thisdb.setOption('gpu_detect', 'no')
        self.assertFalse(self.mon.isGpuDetectEnabled())

        # 直接改库绕过本进程 _option_cache，验证 monitor 直查数据库
        yf.M('option').where('name=? and type=?', ('gpu_detect', 'common')).save('value', ('yes',))
        self.assertTrue(self.mon.isGpuDetectEnabled())

        yf.M('option').where('name=? and type=?', ('gpu_detect', 'common')).save('value', ('no',))
        self.assertFalse(self.mon.isGpuDetectEnabled())

    def test_get_gpu_used_behavior(self):
        # 关闭时不调用 getGpuInfo
        with mock.patch.object(self.mon, 'isGpuDetectEnabled', return_value=False), \
             mock.patch.object(MONITOR_MOD, 'getGpuInfo') as mock_gpu:
            self.assertIsNone(self.mon.getGpuUsed())
            mock_gpu.assert_not_called()

        # 开启时单卡与多卡平均计算
        with mock.patch.object(self.mon, 'isGpuDetectEnabled', return_value=True):
            with mock.patch.object(MONITOR_MOD, 'getGpuInfo', return_value={
                'status': True,
                'data': [{'gpu_util': '37.5'}]
            }):
                self.assertEqual(self.mon.getGpuUsed(), 37.5)

            with mock.patch.object(MONITOR_MOD, 'getGpuInfo', return_value={
                'status': True,
                'data': [{'gpu_util': '20'}, {'gpu_util': '55.5'}, {'gpu_util': 'N/A'}]
            }):
                self.assertEqual(self.mon.getGpuUsed(), 37.75)

            with mock.patch.object(MONITOR_MOD, 'getGpuInfo', return_value={'status': False, 'msg': 'err'}):
                self.assertIsNone(self.mon.getGpuUsed())

    def test_monitor_run_persists_and_queries_gpu(self):
        fake_psutil = mock.MagicMock()
        fake_psutil.cpu_percent.return_value = 23.4
        fake_psutil.cpu_count.return_value = 4

        with mock.patch.object(MONITOR_MOD, 'psutil', fake_psutil), \
             mock.patch.object(MONITOR_MOD, 'getMemUsed', return_value=56.7), \
             mock.patch.object(self.mon, 'getNetIoInfo', return_value={
                 'up': 10, 'down': 20, 'upTotal': 100, 'downTotal': 200,
                 'downPackets': 5, 'upPackets': 6
             }), \
             mock.patch.object(self.mon, 'getDiskInfo', return_value={
                 'read_count': 1, 'write_count': 2, 'read_bytes': 100,
                 'write_bytes': 200, 'read_time': 1, 'write_time': 2
             }), \
             mock.patch.object(self.mon, 'getLoadAverage', return_value={
                 'one': 0.5, 'five': 0.4, 'fifteen': 0.3, 'max': 8
             }), \
             mock.patch.object(self.mon, 'isGpuDetectEnabled', return_value=True), \
             mock.patch.object(MONITOR_MOD, 'getGpuInfo', return_value={
                 'status': True, 'data': [{'gpu_util': '68.5'}]
             }):
            self.assertTrue(self.mon.run())

        rows = QUERY_MOD.getCpuIoByDB(0, 2000000000)
        self.assertEqual(len(rows), 1)
        self.assertEqual(float(rows[0]['pro']), 23.4)
        self.assertEqual(float(rows[0]['mem']), 56.7)
        self.assertEqual(float(rows[0]['gpu']), 68.5)


class TestMonitorGpuFrontend(unittest.TestCase):
    """模板渲染、JS 行为及多语言门禁回归。"""

    def _render_monitor(self, gpu_detect):
        tpl_dirs = [
            os.path.join(WEB, 'templates', 'default'),
            os.path.join(WEB, 'templates')
        ]
        env = jinja2.Environment(loader=jinja2.FileSystemLoader(tpl_dirs))

        class MockG:
            is_pjax = False
            lang = 'zh-CN'

        env.globals['t'] = lambda key, default='': default or key
        env.globals['asset_v'] = lambda path: 'test'
        tpl = env.get_template('monitor.html')
        data = {'use_cdn': 'no', 'ip': '127.0.0.1'}
        if gpu_detect is not None:
            data['gpu_detect'] = gpu_detect
        return tpl.render(
            g=MockG(),
            session={'login': True, 'username': 'admin'},
            data=data,
            config={'version': '2.0.0', 'title': '御风面板'},
            current_lang='zh-CN',
            menu=[]
        )

    def test_monitor_html_toggles_gpu_header_and_attr(self):
        html_off = self._render_monitor('no')
        self.assertIn('data-gpu-detect="no"', html_off)
        self.assertIn('data-i18n="control.compute_resources"', html_off)
        self.assertNotIn('data-i18n="control.compute_resources_gpu"', html_off)

        html_default = self._render_monitor(None)
        self.assertIn('data-gpu-detect="no"', html_default)

        html_on = self._render_monitor('yes')
        self.assertIn('data-gpu-detect="yes"', html_on)
        self.assertIn('data-i18n="control.compute_resources_gpu"', html_on)
        self.assertIn('计算资源 (CPU & 内存 & GPU)', html_on)

    def test_control_js_node_behavior(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('未安装 node，跳过 control.js 行为验证')

        ctrl_js = os.path.join(WEB, 'static', 'app', 'control.js').replace('\\', '/')
        sim = """
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync('__CTRL__', 'utf8');

let gpuDetectAttr = 'yes';
let capturedOption = null;
let capturedGet = null;
let enlargeTitle = null;

const sandbox = {
  window: { lan: null, chartInstances: {} },
  document: {
    getElementById: (id) => {
      if (id === 'compute_view') {
        return { getAttribute: (k) => (k === 'data-gpu-detect' ? gpuDetectAttr : null) };
      }
      return null;
    }
  },
  navigator: {},
  echarts: {
    init: () => ({
      setOption: (opt) => { capturedOption = opt; },
      getOption: () => capturedOption || {},
      resize: () => {},
      on: () => {},
      off: () => {},
      dispatchAction: () => {}
    }),
    connect: () => {}
  },
  layer: {
    msg: () => 1,
    close: () => {},
    open: (cfg) => { enlargeTitle = cfg.title; }
  },
  t: (k, d) => d || k,
  setTimeout: () => 0,
  clearTimeout: () => {},
  requestAnimationFrame: (fn) => fn(),
  cancelAnimationFrame: () => {}
};
const jq = () => ({ on: () => jq(), off: () => jq(), val: () => '', html: () => jq() });
jq.get = (url, cb) => {
  capturedGet = cb;
  return { fail: () => ({}) };
};
jq.post = () => ({ fail: () => ({}) });
sandbox.$ = jq;

vm.runInNewContext(code, sandbox);

// 1. 开启 GPU 检测：3 条曲线（含历史 null 点）
gpuDetectAttr = 'yes';
sandbox.compute(100, 200);
capturedGet({
  data: [
    { addtime: '12/01 10:00:00', pro: 10, mem: 20, gpu: null },
    { addtime: '12/01 10:00:15', pro: 15, mem: 25, gpu: '42.5' }
  ]
});
const optOn = capturedOption;
sandbox.enlargeChart('compute_view');
const titleOn = enlargeTitle;

// 2. 验证降采样在部分窗口全 null 时保留 null 而非 0
const bigRaw = [];
for (let i = 0; i < 400; i++) {
  bigRaw.push({ addtime: 't' + i, pro: 10, mem: 20, gpu: i < 200 ? null : 50 });
}
const agg = sandbox.aggregateSeries(bigRaw, ['pro', 'mem', 'gpu'], 20, { gpu: true });

// 3. 关闭 GPU 检测：仅 2 条曲线
gpuDetectAttr = 'no';
sandbox.compute(100, 200);
capturedGet({
  data: [
    { addtime: '12/01 10:00:00', pro: 10, mem: 20, gpu: '80' }
  ]
});
const optOff = capturedOption;
sandbox.enlargeChart('compute_view');
const titleOff = enlargeTitle;

// 4. Tooltip 格式化：null 显示 '-'，数值带 '%'
const tip = optOn.tooltip.formatter([
  { axisValue: '12/01 10:00:00', marker: '*', seriesName: 'CPU', value: 10 },
  { axisValue: '12/01 10:00:00', marker: '*', seriesName: 'GPU', value: null }
]);

console.log(JSON.stringify({
  onLegend: optOn.legend.data,
  onSeriesCount: optOn.series.length,
  onGpuData: optOn.series[2].data,
  titleOn: titleOn,
  aggFirstGpu: agg[0].gpu,
  aggLastGpu: agg[agg.length - 1].gpu,
  offLegend: optOff.legend.data,
  offSeriesCount: optOff.series.length,
  titleOff: titleOff,
  tip: tip
}));
""".replace('__CTRL__', ctrl_js)

        with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8') as fh:
            fh.write(sim)
            sim_path = fh.name
        try:
            proc = subprocess.run([node, sim_path], capture_output=True, text=True)
        finally:
            os.unlink(sim_path)

        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(res['onLegend'], ['CPU', '内存', 'GPU'])
        self.assertEqual(res['onSeriesCount'], 3)
        self.assertEqual(res['onGpuData'], [None, 42.5])
        self.assertIn('GPU', res['titleOn'])
        self.assertIsNone(res['aggFirstGpu'])
        self.assertEqual(res['aggLastGpu'], 50)
        self.assertEqual(res['offLegend'], ['CPU', '内存'])
        self.assertEqual(res['offSeriesCount'], 2)
        self.assertNotIn('GPU', res['titleOff'])
        self.assertIn('CPU: <b>10%</b>', res['tip'])
        self.assertIn('GPU: <b>-</b>', res['tip'])

    def test_i18n_and_file_encoding(self):
        langs = ('zh-CN', 'zh-TW', 'en', 'fr', 'de', 'it')
        zh_re = re.compile(r'[\u4e00-\u9fa5]')
        for lang in langs:
            for carrier in ('template.json', 'template.monitor.json'):
                fp = os.path.join(WEB, 'static', 'language', lang, carrier)
                with open(fp, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                ctrl = data.get('control', {})
                self.assertIn('compute_resources_gpu', ctrl, f'{lang}/{carrier}')
                self.assertIn('gpu', ctrl, f'{lang}/{carrier}')
                self.assertIn('GPU', ctrl['compute_resources_gpu'])
                if lang in ('en', 'fr', 'de', 'it'):
                    self.assertFalse(zh_re.search(ctrl['compute_resources_gpu']), f'{lang}/{carrier}')

        files_to_check = [
            os.path.join(WEB, 'admin', 'setup', 'sql', 'system.sql'),
            os.path.join(WEB, 'utils', 'system', 'monitor.py'),
            os.path.join(WEB, 'utils', 'system', 'query.py'),
            os.path.join(WEB, 'templates', 'default', 'monitor.html'),
            os.path.join(WEB, 'static', 'app', 'control.js'),
        ]
        for lang in langs:
            files_to_check.append(os.path.join(WEB, 'static', 'language', lang, 'lan.js'))
            files_to_check.append(os.path.join(WEB, 'static', 'language', lang, 'template.json'))
            files_to_check.append(os.path.join(WEB, 'static', 'language', lang, 'template.monitor.json'))

        for fp in files_to_check:
            with open(fp, 'rb') as f:
                raw = f.read()
            self.assertFalse(raw.startswith(b'\xef\xbb\xbf'), f'BOM found in {fp}')
            self.assertNotIn(b'\r\n', raw, f'CRLF found in {fp}')


if __name__ == '__main__':
    unittest.main()
