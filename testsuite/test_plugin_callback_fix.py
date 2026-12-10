# coding:utf-8
import io
import os
import sys
import json
import shutil
import inspect
import tempfile
import unittest
from unittest.mock import MagicMock, patch

# 锚定根目录
root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
web_dir = os.path.join(root_dir, 'web')
if web_dir not in sys.path:
    sys.path.insert(0, web_dir)
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

import core.yf as yf

# 进程级隔离：**必须早于 `import utils.plugin`** —— 它在导入期就会打开
# <panelDir>/data/panel.db，而 F: 盘上 sqlite3 的 close() 单次要 30~60s，
# 退出时 atexit 逐个关连接。见 testsuite.md §5.7 / §5.9。
from testsuite._isolation import isolate  # noqa: E402

_PANEL_TMP, _SERVER_TMP = isolate('plugin_callback_fix')

import utils.plugin as plugin_module  # noqa: E402
from utils.plugin import plugin as YfPlugin  # noqa: E402


class TestPluginCallbackFix(unittest.TestCase):

    def setUp(self):
        self.pg = YfPlugin.instance()

    def _temp_plugin_dir(self, scripts):
        """造一个真实临时插件目录（含 `task_manager/<script>.py`）并返回路径。

        产品侧 `callback()` 已改成 fail-closed：先校验
        `<plugin_dir>/<name>/<script>.py` 真实存在且 realpath 在插件目录内，
        再用 `importlib.util.spec_from_file_location` 独立加载。

        旧用例 patch `importlib.import_module` 的方式已**完全不生效**：
        既过不了文件存在性校验，也命中不了新的加载路径（CI 一次红了 4 个）。
        改为落真实文件，顺带覆盖「安全加固后依然能正常反射调用」这个契约。
        """
        tmp = tempfile.mkdtemp(prefix='yf_plugin_cb_')
        self.addCleanup(shutil.rmtree, tmp, True)
        pkg = os.path.join(tmp, 'task_manager')
        os.makedirs(pkg, exist_ok=True)
        for script, body in scripts.items():
            path = os.path.join(pkg, script + '.py')
            with io.open(path, 'w', encoding='utf-8', newline='\n') as fh:
                fh.write(body)
        return tmp

    def test_01_re_and_inspect_imported(self):
        """测试 web/utils/plugin.py 成功导入 re 和 inspect，无 NameError"""
        self.assertTrue(hasattr(plugin_module, 're'), "plugin_module 缺少 re 模块")
        self.assertTrue(hasattr(plugin_module, 'inspect'), "plugin_module 缺少 inspect 模块")
        # 直接调用 re.match 验证功能正常
        self.assertIsNotNone(plugin_module.re.match(r'^[a-zA-Z0-9_\-]+$', 'task_manager'))

    def test_02_whitelist_validation(self):
        """测试 callback 安全白名单校验"""
        # 非法字符拦截
        res, msg = self.pg.callback('task;rm -rf', 'get_list')
        self.assertFalse(res)
        self.assertEqual(msg, "非法的调用参数!")

        res, msg = self.pg.callback('task_manager', 'get(list)')
        self.assertFalse(res)
        self.assertEqual(msg, "非法的调用参数!")

        res, msg = self.pg.callback('task_manager', 'get_list', script='index;evil')
        self.assertFalse(res)
        self.assertEqual(msg, "非法的调用参数!")

        # 插件不存在拦截
        res, msg = self.pg.callback('non_existent_plugin_xyz', 'test_func')
        self.assertFalse(res)
        self.assertEqual(msg, "插件不存在!")

    def test_03_adaptive_dispatch_single_dict_arg(self):
        """测试单字典参数函数（如 def func(args = {})）：兼容 task_manager_index.py 形式"""
        tmp = self._temp_plugin_dir({'dummy_script': (
            'def sample_get_process_list(args={}):\n'
            "    return {'status': True, 'count': len(args), 'args': args}\n")})
        with patch.object(self.pg, '_plugin__plugin_dir', tmp):
            res, data = self.pg.callback(
                'task_manager',
                'sample_get_process_list',
                args='{"sortx":"cpu_percent","reverse":"True","search":""}',
                script='dummy_script'
            )
        self.assertTrue(res, f"调用失败: {data}")
        self.assertEqual(data.get('status'), True)
        self.assertEqual(data.get('count'), 3, "三个键都要作为字典整体传给单参数函数")
        self.assertEqual(data['args'].get('sortx'), 'cpu_percent')
        self.assertEqual(data['args'].get('reverse'), 'True')

    def test_04_adaptive_dispatch_keyword_args(self):
        """测试具体关键字参数函数（如 def func(name, count=1)）"""
        tmp = self._temp_plugin_dir({'dummy_script2': (
            'def sample_kw_func(name, count=1):\n'
            '    return "%s:%s" % (name, count)\n')})
        with patch.object(self.pg, '_plugin__plugin_dir', tmp):
            res, data = self.pg.callback(
                'task_manager',
                'sample_kw_func',
                args='{"name":"cpu","count":4}',
                script='dummy_script2'
            )
        self.assertTrue(res, f"调用失败: {data}")
        self.assertEqual(data, "cpu:4")

    def test_05_adaptive_dispatch_no_arg(self):
        """测试无参数函数（如 def func()）"""
        tmp = self._temp_plugin_dir({'dummy_script3': (
            'def sample_no_arg():\n'
            '    return "ok_no_arg"\n')})
        with patch.object(self.pg, '_plugin__plugin_dir', tmp):
            # 传入空 args
            res, data = self.pg.callback('task_manager', 'sample_no_arg', args='',
                                         script='dummy_script3')
            self.assertTrue(res, f"调用失败: {data}")
            self.assertEqual(data, "ok_no_arg")

            # 即使前端传入了无用 args，也能正常安全调用
            res, data = self.pg.callback('task_manager', 'sample_no_arg',
                                         args='{"foo":"bar"}', script='dummy_script3')
            self.assertTrue(res, f"调用失败: {data}")
            self.assertEqual(data, "ok_no_arg")

    def test_06_task_manager_index_signatures(self):
        """验证 task_manager_index.py 中的实际函数签名，并确保反射分发匹配"""
        tm_index_path = os.path.join(root_dir, 'plugins', 'task_manager', 'task_manager_index.py')
        self.assertTrue(os.path.exists(tm_index_path), "task_manager_index.py 必须存在")

        expected_funcs = [
            'get_process_list',
            'get_network_list',
            'kill_process',
            'kill_process_all',
            'set_meter_head',
            'get_service_list',
            'get_run_list',
            'get_cron_list',
            'get_who',
            'get_process_info',
            'get_user_list'
        ]
        
        # 检查函数定义
        with open(tm_index_path, 'r', encoding='utf-8') as f:
            content = f.read()
            for func_name in expected_funcs:
                self.assertIn(f"def {func_name}", content, f"未找到函数 {func_name} 的定义")

    def test_07_callback_route_ast_and_exception_safety(self):
        """测试 /plugins/callback 路由代码结构包含完整 try...except 全局兜底，杜绝 500 异常"""
        plugins_init_path = os.path.join(web_dir, 'admin', 'plugins', '__init__.py')
        with open(plugins_init_path, 'r', encoding='utf-8') as f:
            code = f.read()

        # 验证路由定义与异常处理
        # 注：本端点已改为「仅 POST」——历史上 `methods=['GET','POST']` 且从 request.args
        # 取参，等于开放了「GET 改状态」，可被顶层导航型 CSRF 触发。
        self.assertIn("@blueprint.route('/callback', endpoint='callback', methods=['POST'])", code)
        self.assertNotIn("endpoint='callback', methods=['GET','POST']", code)
        self.assertIn("def callback():", code)
        self.assertIn("try:", code)
        self.assertIn("except Exception as e:", code)
        self.assertIn("yf.writeLog('插件管理'", code)
        # 异常信息必须经 userSafeError 脱敏，不得把 str(e) 直接回前端
        self.assertIn("'msg': yf.userSafeError(e)", code)
        self.assertNotIn("操作执行异常: {str(e)}", code)

        # 若本地存在 Flask，则运行真实的路由测试
        try:
            from flask import Flask, request
            app = Flask(__name__)
            app.secret_key = 'test_secret_key'

            from admin.plugins import blueprint
            app.register_blueprint(blueprint, url_prefix='/plugins')

            client = app.test_client()
            with client.session_transaction() as sess:
                sess['login'] = True
                sess['username'] = 'admin'

            # 登录门（`panel_login_required` → `admin.user_login_check.isLogined`）在隔离库里
            # 找不到 admin 用户（`_isolation` 只灌建表 SQL、不灌用户），会去渲染「安全入口
            # 校验失败」页；而本用例的极简 Flask app 没注册面板的 `t` 模板全局函数 →
            # 渲染即 500（jinja UndefinedError），把「回调异常不得 500」这个待测点淹掉。
            # 所以显式放行登录门（本用例验的是回调异常兜底，不是登录门）。
            with patch.object(YfPlugin, 'callback', side_effect=RuntimeError("Simulated Critical Error")), \
                 patch('admin.user_login_check.isLogined', return_value=True):
                resp = client.post('/plugins/callback', data={
                    'name': 'task_manager',
                    'func': 'get_process_list',
                    'script': 'task_manager_index',
                    'args': '{"sortx":"cpu_percent"}'
                })
                self.assertEqual(resp.status_code, 200)
                res_json = json.loads(resp.data.decode('utf-8'))
                self.assertFalse(res_json.get('status'))
                # 脱敏：内部异常原文不得回给前端（只给追踪号）
                self.assertNotIn("Simulated Critical Error", res_json.get('msg'))
                self.assertIn('追踪号', res_json.get('msg'))
        except ImportError:
            pass  # 无 Flask 环境下静态 AST 已验证安全保护

    def test_08_encoding_and_line_endings(self):
        """检查修改过的核心文件统一为 UTF-8 无 BOM 与 LF 换行"""
        check_files = [
            os.path.join(root_dir, 'web', 'utils', 'plugin.py'),
            os.path.join(root_dir, 'web', 'admin', 'plugins', '__init__.py')
        ]
        for fpath in check_files:
            with open(fpath, 'rb') as f:
                raw = f.read()
                # 验证无 UTF-8 BOM
                self.assertFalse(raw.startswith(b'\xef\xbb\xbf'), f"{fpath} 不允许包含 UTF-8 BOM")
                # 验证 LF 换行符（不包含 CRLF）
                self.assertNotIn(b'\r\n', raw, f"{fpath} 必须使用 LF 换行符，不允许 CRLF")

    def test_09_simulate_all_task_manager_frontend_calls(self):
        """全面模拟 task_manager.js 中所有 tmPostCallback 前端请求分发"""
        funcs = ['get_process_list', 'set_meter_head', 'get_network_list',
                 'get_service_list', 'get_run_list', 'get_cron_list', 'get_who',
                 'get_process_info']
        # 每个函数原样回显 args，用例据此断言「前端参数字典完整到达插件侧」
        body = '\n\n'.join('def %s(args={}):\n    return args' % f for f in funcs) + '\n'
        tmp = self._temp_plugin_dir({'task_manager_index': body})

        test_cases = [
            ('get_process_list', '{"sortx":"cpu_percent","reverse":"undefined","search":"","version":"1.0"}'),
            ('set_meter_head', '{"meter_head_name":"ps","version":"1.0"}'),
            ('get_network_list', '{"version":"1.0"}'),
            ('get_service_list', '{"version":"1.0"}'),
            ('get_run_list', '{"version":"1.0"}'),
            ('get_cron_list', '{"version":"1.0"}'),
            ('get_who', '{"version":"1.0"}'),
            ('get_process_info', '{"pid":1234,"version":"1.0"}'),
        ]

        with patch.object(self.pg, '_plugin__plugin_dir', tmp):
            for func_name, args_str in test_cases:
                res, data = self.pg.callback('task_manager', func_name,
                                             args=args_str, script='task_manager_index')
                self.assertTrue(res, f"调用 {func_name} 失败: {data}")
                self.assertIsInstance(data, dict, f"{func_name} 收到的参数不是字典")
                self.assertEqual(data.get('version'), '1.0')

    def test_10_missing_script_is_fail_closed(self):
        """脚本不存在必须直接拒绝（fail-closed），不得回退到 import_module 猜模块名。

        `script=` 来自前端：若只看「插件目录存在」就按名字 import，
        等于允许用 `sys.path` / `sys.modules` 里的同名模块顶替插件脚本。
        本用例锁死该加固（此前仅靠上面那些 mock `importlib.import_module` 的
        旧用例根本覆盖不到，所以它们才会在产品改造后整体假红）。
        """
        res, msg = self.pg.callback('task_manager', 'get_process_list',
                                    script='no_such_script_xyz')
        self.assertFalse(res, '缺失的插件脚本不得被调用')
        self.assertIn('不存在', msg)
        self.assertIn('no_such_script_xyz', msg)


if __name__ == '__main__':
    unittest.main()
