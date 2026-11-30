# coding: utf-8
r"""站点级「逐条规则」开关 + 配置自检 回归测试（需求 28）。

背景：面板「站点配置 → 某类过滤 → 规则」弹窗里的每行开关，历史实现调用
`set_site_rule_state(...)`，但前端没有这个函数、后端也没有这个 action、
Lua 引擎更没有「站点级逐条规则」这一层 —— 点了等于没点（浏览器直接 TypeError）。
另外 `to_open()` 对 site.json 里的 `0`（数字/字符串）判定为真，导致
「面板显示关闭、引擎仍按开启拦截」。

本文件走与生产同一条代码路径：把 `yf.getServerDir()` 指到临时目录、
`opWeb/execShellRc/checkWebConfig/opLuaMakeAll` 换成记录型桩，
于是 rule_state 写入、Lua 编译、reload 调用全部落在夹具里。
"""
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(ROOT, 'plugins', 'op_waf')
IDX = os.path.join(PLUGIN, 'index.py')
LUAMAKER = os.path.join(PLUGIN, 'class', 'luamaker.py')
JS = os.path.join(PLUGIN, 'js', 'op_waf.js')
LUA_COMMON = os.path.join(PLUGIN, 'waf', 'lua', 'waf_common.lua')
LUA_INIT = os.path.join(PLUGIN, 'waf', 'lua', 'init.lua')
LANGS = ['zh-CN', 'zh-TW', 'en', 'de', 'fr', 'it']


def _read(path):
    with io.open(path, encoding='utf-8') as fh:
        return fh.read()


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text)


class _Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._cwd = os.getcwd()
        cls.root = tempfile.mkdtemp(prefix='opwaf_rule_state_')
        cls.server = os.path.join(cls.root, 'server')
        shutil.copytree(os.path.join(PLUGIN, 'waf'),
                        os.path.join(cls.server, 'op_waf', 'waf'))
        for rel in ('op_waf/logs', 'openresty/nginx/conf', 'openresty/nginx/sbin',
                    'web_conf/nginx/lua/access_by_lua_file',
                    'web_conf/nginx/lua/init_by_lua_file',
                    'web_conf/nginx/lua/init_worker_by_lua_file',
                    'web_conf/nginx/lua/log_by_lua_file',
                    'web_conf/nginx/vhost'):
            os.makedirs(os.path.join(cls.server, rel), exist_ok=True)
        _write(os.path.join(cls.server, 'openresty/nginx/conf/nginx.conf'), '# fixture\n')
        _write(os.path.join(cls.server, 'openresty/nginx/sbin/nginx'), '#!/bin/sh\n')
        _write(os.path.join(cls.server, 'web_conf/nginx/vhost/opwaf.conf'),
               'lua_shared_dict waf_limit 30m;\n')

        sys.path.insert(0, os.path.join(ROOT, 'web'))
        import core.yf as yf
        cls.yf = yf
        cls._orig = dict((k, getattr(yf, k, None))
                         for k in ('getServerDir', 'opWeb', 'execShell', 'execShellRc',
                                   'safeExecShell', 'writeLog', 'M'))
        # nginx -t（checkWebConfig 内部走 execShell）与 reload（execShellRc）都记在这里
        cls.shell_calls = []

        yf.getServerDir = lambda *a, **k: cls.server
        yf.opWeb = lambda method: True
        yf.execShell = lambda cmd, *a, **k: (
            cls.shell_calls.append(('t', cmd)) or ('', 'test is successful'))
        yf.execShellRc = lambda cmd, *a, **k: (
            cls.shell_calls.append(('reload', cmd)) or (0, '', ''))
        yf.safeExecShell = lambda cmd, *a, **k: ('', '')
        yf.writeLog = lambda *a, **k: None
        yf.M = lambda *a, **k: _FakeQuery(*a, **k)

        spec = importlib.util.spec_from_file_location('luamaker', LUAMAKER)
        lm = importlib.util.module_from_spec(spec)
        sys.modules['luamaker'] = lm
        spec.loader.exec_module(lm)
        cls.luamaker = lm.luamaker

        spec = importlib.util.spec_from_file_location('opwaf_rule_state_idx', IDX)
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)
        os.chdir(cls._cwd)

    @classmethod
    def tearDownClass(cls):
        os.chdir(cls._cwd)
        for k, v in cls._orig.items():
            if v is not None:
                setattr(cls.yf, k, v)
        shutil.rmtree(cls.root, ignore_errors=True)

    def setUp(self):
        self.shell_calls[:] = []
        self._write_site_json({'token.example.com': {
            'cdn': True, 'log': True, 'open': True, 'post': True, 'get': True,
            'cookie': True, 'cc': True, 'user-agent': True, 'curl_protection': True,
            'scan': {'open': True, 'status': 444, 'ps': '常见扫描器', 'reqfile': ''},
        }})

    # ---- 夹具工具 ----
    def site_json_path(self):
        return os.path.join(self.server, 'op_waf', 'waf', 'site.json')

    def site_json(self):
        return json.loads(_read(self.site_json_path()))

    def _write_site_json(self, data):
        _write(self.site_json_path(), json.dumps(data, ensure_ascii=False, indent=4))

    def call(self, func, args=None, action=None):
        argv = ['index.py', action or func]
        if args is not None:
            argv.append(json.dumps(args))
        sys.argv = argv
        return getattr(self.mod, func)()

    def body(self, func, args=None, action=None):
        res = self.call(func, args, action)
        self.assertIsInstance(res, str, '%s 返回值不是字符串: %r' % (func, res))
        return json.loads(res)

    def rule_index(self, group, needle):
        rules = json.loads(_read(os.path.join(self.server, 'op_waf', 'waf', 'rule',
                                              group + '.json')))
        for i, r in enumerate(rules):
            if needle in str(r[1]):
                return i
        self.fail('规则 %s 中找不到 %r' % (group, needle))


class _FakeQuery(object):
    """最小 ORM 桩：只回答 initDomainInfo 需要的站点/域名两张表。"""

    def __init__(self, table=None, *a, **k):
        self.table = table

    def field(self, *a, **k):
        return self

    def where(self, *a, **k):
        return self

    def order(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def select(self, *a, **k):
        if self.table == 'sites':
            return [{'id': 1, 'name': 'token.example.com', 'path': '/tmp/token-site'}]
        if self.table == 'domain':
            return [{'name': 'token.example.com'}]
        return []

    def execute(self, *a, **k):
        return None

    def dbPos(self, *a, **k):
        return self


class TestSetSiteRuleState(_Fixture):
    def test_01_sql_rule_can_be_disabled_per_site(self):
        idx = self.rule_index('post', 'or|xor|and')
        res = self.body('setSiteRuleState', {
            'siteName': 'token.example.com', 'ruleName': 'post',
            'index': idx, 'open': 0}, action='set_site_rule_state')
        self.assertTrue(res.get('status'), res)
        site = self.site_json()['token.example.com']
        self.assertEqual(site['rule_state']['post'][str(idx)], 0)
        # 保存必须真正触发重载（否则旧 worker 继续按旧配置拦截）
        kinds = [k for k, _ in self.shell_calls]
        self.assertIn('t', kinds, '保存后未执行 nginx -t')
        self.assertIn('reload', kinds, '保存后未执行 nginx reload')

    def test_02_reenable_removes_entry(self):
        idx = self.rule_index('args', 'or|xor|and')
        site = 'token.example.com'
        self.body('setSiteRuleState', {'siteName': site, 'ruleName': 'args',
                                      'index': idx, 'open': 0}, action='set_site_rule_state')
        self.assertIn('args', self.site_json()[site]['rule_state'])
        self.body('setSiteRuleState', {'siteName': site, 'ruleName': 'args',
                                      'index': idx, 'open': 1}, action='set_site_rule_state')
        rules = self.site_json()[site].get('rule_state', {})
        self.assertNotIn('args', rules, '重新开启后应清理空规则组')

    def test_03_rejects_bad_input(self):
        idx = self.rule_index('post', 'or|xor|and')
        cases = [
            {'siteName': 'token.example.com', 'ruleName': 'config', 'index': idx, 'open': 0},
            {'siteName': 'token.example.com', 'ruleName': '../config', 'index': idx, 'open': 0},
            {'siteName': 'token.example.com', 'ruleName': 'post', 'index': 99999, 'open': 0},
            {'siteName': 'token.example.com', 'ruleName': 'post', 'index': -1, 'open': 0},
            {'siteName': 'token.example.com', 'ruleName': 'post', 'index': idx, 'open': 'maybe'},
            {'siteName': 'no-such-site', 'ruleName': 'post', 'index': idx, 'open': 0},
        ]
        for args in cases:
            res = self.body('setSiteRuleState', args, action='set_site_rule_state')
            self.assertFalse(res.get('status'), '未拒绝非法输入: %r' % (args,))

    def test_04_reload_failure_is_surfaced(self):
        self.yf.execShell = lambda cmd, *a, **k: (
            self.shell_calls.append(('t', cmd)) or ('', 'nginx: [emerg] fake'))
        idx = self.rule_index('post', 'or|xor|and')
        res = self.body('setSiteRuleState', {
            'siteName': 'token.example.com', 'ruleName': 'post',
            'index': idx, 'open': 0}, action='set_site_rule_state')
        self.assertFalse(res.get('status'), 'reload 失败却回报成功')
        self.assertIn('重载失败', res.get('msg', ''))


class TestLuaEngineSupport(unittest.TestCase):
    def setUp(self):
        self.common = _read(LUA_COMMON)
        self.init = _read(LUA_INIT)

    def test_01_build_rule_off_exists_and_is_used(self):
        self.assertIn('local function build_rule_off', self.common)
        self.assertIn('self.rule_off = build_rule_off(site_config)', self.common)
        self.assertIn('function _M.site_rule_off(self, group)', self.common)
        self.assertIn('function _M.is_site_rule_on(self, group, index)', self.common)

    def test_02_match_list_skips_disabled_rules_per_site(self):
        m = re.search(r'function _M\.ngx_match_list\(self, rules, content, group\)(.*?)\nend\n',
                      self.common, re.S)
        self.assertIsNotNone(m, 'ngx_match_list 必须支持 group 参数')
        body = m.group(1)
        self.assertIn("self:site_rule_off(group)", body)
        self.assertIn("not (off and off[i - 1])", body)

    def test_03_to_open_normalizes_number_and_string(self):
        m = re.search(r'local function to_open\(v, default\)(.*?)\nend\n', self.common, re.S)
        self.assertIsNotNone(m)
        body = m.group(1)
        self.assertIn("type(v) == 'number'", body)
        self.assertIn("type(v) == 'string'", body)
        self.assertIn("s == '0'", body)

    def test_04_all_rule_groups_pass_group_name(self):
        expect = [
            ("args_rules, params['uri_request_args']", "'args'"),
            ("post_rules, data_str", "'post'"),
            ("url_rules, params[\"uri\"]", "'url'"),
            ("user_agent_rules, params['request_header']['user-agent']", "'user_agent'"),
            ("cookie_rules,request_cookie," , "'cookie'"),
        ]
        for needle, group in expect:
            idx = self.init.find(needle)
            self.assertGreater(idx, 0, '缺少调用点: %s' % needle)
            tail = self.init[idx:idx + len(needle) + 40]
            self.assertIn(group, tail, '%s 未传递规则组名' % needle)

    def test_05_engine_version_bumped(self):
        self.assertIn('waf-engine-version: 1.7.3', _read(LUA_INIT))
        self.assertIn('waf-engine-version: 1.7.3',
                      _read(os.path.join(PLUGIN, 'waf', 'lua', 'log.lua')))
        self.assertIn("WAF_ENGINE_VER = '1.7.3'", _read(IDX))


class TestSelfCheckAndRepair(_Fixture):
    def _seed_runtime(self, ver):
        _write(os.path.join(self.server,
                            'web_conf/nginx/lua/access_by_lua_file/opwaf_init.lua'),
               '-- waf-engine-version: %s\nreturn true\n' % ver)

    def test_01_detects_stale_engine_and_unsynced_site_conf(self):
        self._seed_runtime('1.7.2')
        res = self.body('wafSelfCheck', action='self_check')
        self.assertTrue(res.get('status'), res)
        data = res['data']
        self.assertFalse(data['engine']['ok'], '旧引擎未被识别')
        self.assertEqual(data['engine']['runtime'], '1.7.2')
        self.assertFalse(data['site_config']['ok'], 'waf_site.lua 缺失却报已同步')

    def test_02_repair_syncs_engine_and_site_conf(self):
        self._seed_runtime('1.7.2')
        res = self.body('wafSelfRepair', action='self_repair')
        self.assertTrue(res.get('status'), res)
        data = res['data']
        self.assertTrue(data['engine']['ok'], '一键修复后引擎仍未同步: %r' % (data,))
        self.assertTrue(data['site_config']['ok'], '一键修复后站点配置仍未同步: %r' % (data,))

    def test_03_check_is_read_only(self):
        self._seed_runtime('1.7.2')
        before = _read(self.site_json_path())
        self.body('wafSelfCheck', action='self_check')
        self.assertEqual(before, _read(self.site_json_path()), '自检改写了 site.json')
        self.assertEqual([c for c in self.shell_calls if c[0] == 'reload'], [],
                         '自检不应触发 reload')


class TestFrontendAndLang(unittest.TestCase):
    def test_01_handler_defined_and_wired(self):
        js = _read(JS)
        self.assertIn('function set_site_rule_state(siteName, ruleName, index, element)', js)
        self.assertIn("api.post('set_site_rule_state'", js)
        self.assertIn("set_site_rule_state(\\'' + siteName + '\\',\\'' + ruleName + '\\',' + i + ',this)", js)
        self.assertNotIn("onclick=\"set_site_rule_state(\\'' + siteName + '\\',\\'' + ruleName + '\\',' + i + ')\"", js)

    def test_02_rule_dialog_reads_site_rule_state(self):
        js = _read(JS)
        self.assertIn('function siteRuleOn(ruleName, i)', js)
        self.assertIn('nginx_config.rule_state', js)

    def test_03_lang_keys_symmetric(self):
        keys = {}
        for lang in LANGS:
            keys[lang] = set(json.loads(_read(os.path.join(PLUGIN, 'lang', lang + '.json'))).keys())
        base = keys['zh-CN']
        for lang in LANGS:
            self.assertEqual(base, keys[lang], '%s 词条与 zh-CN 不对称' % lang)

    def test_04_new_keys_present(self):
        zh = json.loads(_read(os.path.join(PLUGIN, 'lang', 'zh-CN.json')))
        for k in ['配置自检', '一键修复', '不支持的规则组!', '站点规则开关保存失败',
                  'OpenResty 未安装，无法自检!']:
            self.assertIn(k, zh)


if __name__ == '__main__':
    unittest.main()


class TestSiteScanColumn(_Fixture):
    """站点列表 POST 右侧的独立 SCAN 列：与 POST 同机制，独立控制站点级扫描器/vuln 探测。"""

    def _write_total(self, data):
        _write(os.path.join(self.server, 'op_waf', 'waf', 'total.json'),
               json.dumps(data, ensure_ascii=False, indent=4))

    def test_01_scan_switch_独立生效(self):
        res = self.body('setSiteObjOpen', {'siteName': 'token.example.com',
                                           'obj': 'scan', 'open': 0},
                        action='set_site_obj_open')
        self.assertTrue(res.get('status'), res)
        self.assertFalse(self.site_json()['token.example.com']['scan']['open'])

        res = self.body('setSiteObjOpen', {'siteName': 'token.example.com',
                                           'obj': 'scan', 'open': 1},
                        action='set_site_obj_open')
        self.assertTrue(res.get('status'), res)
        self.assertTrue(self.site_json()['token.example.com']['scan']['open'])

    def test_02_list_exposes_scan_total_at_index_7(self):
        self._write_total({'sites': {'token.example.com': {'post': 2, 'scan': 3}}})
        res = self.body('getSiteConfig', action='get_site_config')
        self.assertTrue(res.get('status'), res)
        content = json.loads(res['data'])
        totals = content['token.example.com']['total']
        self.assertEqual(8, len(totals), '站点统计项应为 8 项（scan 追加在末尾）')
        self.assertEqual('post', totals[0]['key'])
        self.assertEqual('scan', totals[7]['key'])
        self.assertEqual(3, totals[7]['value'])

    def test_03_old_site_without_scan_is_backfilled(self):
        data = self.site_json()
        data['token.example.com'].pop('scan', None)
        self._write_site_json(data)
        self.mod.initSiteInfo()
        self.assertIn('scan', self.site_json()['token.example.com'],
                      '老站点缺少 scan 键时必须从全局配置补齐')

    def test_04_frontend_and_lang(self):
        js = _read(JS)
        self.assertIn("<th>SCAN</th>", js)
        flat = js.replace(chr(92), '')
        self.assertIn("setSiteObjState(''+ k + '','scan',this,'list')", flat)
        self.assertIn('v.total[7]', js)
        for lang in LANGS:
            d = json.loads(_read(os.path.join(PLUGIN, 'lang', lang + '.json')))
            self.assertIn('拦截扫描器次数:', d, '%s 缺少扫描器计数词条' % lang)
