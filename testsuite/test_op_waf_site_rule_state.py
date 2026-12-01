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

#: 夹具用的「数据库」：sites（含 status）+ domain
DB = {'sites': [], 'domains': {}}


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
        DB['sites'] = [{'id': 1, 'name': 'token.example.com', 'path': '/tmp/token-site',
                        'status': '1'}]
        DB['domains'] = {1: ['token.example.com']}
        self._write_domains([{'name': 'token.example.com', 'path': '/tmp/token-site',
                              'domains': ['token.example.com']}])
        self._write_site_json({'token.example.com': {
            'cdn': True, 'log': True, 'open': True, 'post': True, 'get': True,
            'cookie': True, 'cc': True, 'user-agent': True, 'curl_protection': True,
            'scan': {'open': True, 'status': 444, 'ps': '常见扫描器', 'reqfile': ''},
        }})
        archive = os.path.join(self.server, 'op_waf', 'waf', 'site_archive.json')
        if os.path.exists(archive):
            os.remove(archive)

    # ---- 夹具工具 ----
    def site_json_path(self):
        return os.path.join(self.server, 'op_waf', 'waf', 'site.json')

    def site_json(self):
        return json.loads(_read(self.site_json_path()))

    def _write_site_json(self, data):
        _write(self.site_json_path(), json.dumps(data, ensure_ascii=False, indent=4))

    def _write_domains(self, data):
        _write(os.path.join(self.server, 'op_waf', 'waf', 'domains.json'),
               json.dumps(data, ensure_ascii=False, indent=4))

    def _archive(self):
        p = os.path.join(self.server, 'op_waf', 'waf', 'site_archive.json')
        return json.loads(_read(p)) if os.path.exists(p) else {}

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
    """最小 ORM 桩：只回答 initDomainInfo / 归档清理需要的站点、域名两张表。"""

    def __init__(self, table=None, *a, **k):
        self.table = table
        self.sql = ''
        self.params = ()

    def field(self, *a, **k):
        return self

    def where(self, sql, params=()):
        self.sql, self.params = sql, params
        return self

    def order(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def select(self, *a, **k):
        if self.table == 'sites':
            rows = DB['sites']
            if 'status=?' in self.sql and self.params:
                rows = [r for r in rows if str(r.get('status', '1')) == str(self.params[0])]
            return [{'id': r['id'], 'name': r['name'], 'path': r['path']} for r in rows]
        if self.table == 'domain':
            pid = self.params[0] if ('pid=?' in self.sql and self.params) else None
            names = DB['domains'].get(pid, []) if pid is not None else []
            return [{'name': n} for n in names]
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


class TestGracefulReload(_Fixture):
    """A：站点增删触发的 WAF 重载不得再全站 stop/start。"""

    def test_01_reload_uses_graceful_reload(self):
        ops = []
        self.yf.opWeb = lambda m: (ops.append(m) or True)
        try:
            res = self.mod.reload()
        finally:
            self.yf.opWeb = lambda method: True
        self.assertEqual('ok', res, res)
        self.assertNotIn('stop', ops, 'reload() 不得 stop 整个 OpenResty')
        self.assertNotIn('start', ops, 'reload() 不得 start 整个 OpenResty')
        kinds = [k for k, _ in self.shell_calls]
        self.assertIn('t', kinds, 'reload() 未执行 nginx -t')
        self.assertIn('reload', kinds, 'reload() 未执行 nginx -s reload')

    def test_02_reload_failure_is_visible(self):
        self.yf.execShell = lambda cmd, *a, **k: (
            self.shell_calls.append(('t', cmd)) or ('', 'nginx: [emerg] bad'))
        res = self.mod.reload()
        self.assertTrue(str(res).startswith('ERROR:'), res)


class TestSiteArchive(_Fixture):
    """B：停用站点不得丢失 WAF 配置，重新启用必须原样恢复。"""

    def _conf(self, post=False):
        return {'cdn': True, 'log': True, 'open': True, 'post': post, 'get': True,
                'cookie': True, 'cc': True, 'user-agent': True,
                'curl_protection': True,
                'scan': {'open': True, 'status': 444, 'ps': 'x', 'reqfile': ''},
                'rule_state': {'post': {'3': 0}}}

    def test_01_stop_archives_config(self):
        self._write_site_json({'token.example.com': self._conf()})
        DB['sites'][0]['status'] = '0'   # 停用
        self._write_domains([])          # initDomainInfo 只收 status=1
        self.mod.initSiteInfo()
        self.assertNotIn('token.example.com', self.site_json(), '停用站点仍留在生效列表')
        arch = self._archive()
        self.assertIn('token.example.com', arch)
        self.assertFalse(arch['token.example.com']['post'])
        self.assertEqual({'3': 0}, arch['token.example.com']['rule_state']['post'])

    def test_02_reenable_restores_config(self):
        self._write_site_json({'token.example.com': self._conf()})
        DB['sites'][0]['status'] = '0'
        self._write_domains([])
        self.mod.initSiteInfo()
        # 重新启用
        DB['sites'][0]['status'] = '1'
        self._write_domains([{'name': 'token.example.com', 'path': '/tmp/token-site',
                              'domains': ['token.example.com']}])
        self.mod.initSiteInfo()
        conf = self.site_json()['token.example.com']
        self.assertFalse(conf['post'], '重新启用后 post 开关被重置')
        self.assertEqual({'3': 0}, conf['rule_state']['post'], '重新启用后逐条规则设置丢失')
        self.assertEqual({}, self._archive(), '恢复后归档应清空')

    def test_03_deleted_site_archive_pruned(self):
        self._write_site_json({})
        _write(os.path.join(self.server, 'op_waf', 'waf', 'site_archive.json'),
               json.dumps({'gone.example.com': self._conf()}, ensure_ascii=False, indent=4))
        DB['sites'] = []          # 站点已彻底删除
        self._write_domains([])
        self.mod.initSiteInfo()
        self.assertEqual({}, self._archive(), '已删除站点的归档未清理')


class TestSiteDrift(_Fixture):
    """D：DB 站点与 domains.json 漂移必须可见，一键修复后回到同步。"""

    def test_01_drift_detected(self):
        self._write_domains([])   # 模拟 hook 丢失 / 停用后未同步
        res = self.body('wafSiteSyncStatus', action='site_sync_status')
        self.assertTrue(res.get('status'), res)
        data = res['data']
        self.assertFalse(data['ok'])
        self.assertEqual(['token.example.com'], data['missing'])

    def test_02_self_check_includes_sites(self):
        self._write_domains([])
        res = self.body('wafSelfCheck', action='self_check')
        self.assertTrue(res.get('status'), res)
        self.assertFalse(res['data']['sites']['ok'])
        self.assertEqual(['token.example.com'], res['data']['sites']['missing'])

    def test_03_repair_fixes_drift(self):
        self._write_domains([])
        res = self.body('wafSelfRepair', action='self_repair')
        self.assertTrue(res.get('status'), res)
        self.assertTrue(res['data']['sites']['ok'], res['data']['sites'])
        res2 = self.body('wafSiteSyncStatus', action='site_sync_status')
        self.assertTrue(res2['data']['ok'])


class TestCoreHooks(unittest.TestCase):
    """C：站点停用/启用/删域名必须通知 site_cb hook（op_waf 才有机会同步）。"""

    SITE_PY = os.path.join(ROOT, 'web', 'utils', 'site.py')

    def _method_calls(self, name):
        import ast
        src = _read(self.SITE_PY)
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                calls = []
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                        calls.append(sub.func.attr)
                return calls, ast.get_source_segment(src, node) or ''
        self.fail('site.py 缺少方法 %s' % name)

    def test_01_stop_start_and_deldomain_notify_hook(self):
        for fn in ('stop', 'start', 'delDomain'):
            calls, seg = self._method_calls(fn)
            self.assertIn('runHook', calls, '%s 未调用 runHook' % fn)
            self.assertIn("runHook('site_cb', 'update')", seg,
                          '%s 未用 update 通知 site_cb' % fn)

    def test_02_add_paths_still_notify(self):
        for fn in ('add', 'addDomain', 'delete'):
            calls, _seg = self._method_calls(fn)
            self.assertIn('runHook', calls, '%s 未调用 runHook' % fn)

    def test_03_op_waf_declares_update_hook(self):
        info = json.loads(_read(os.path.join(PLUGIN, 'info.json')))
        site_cb = [h for h in info.get('hook', []) if h.get('tag') == 'site_cb']
        self.assertTrue(site_cb, 'info.json 未声明 site_cb hook')
        cb = site_cb[0]['site_cb']
        for action in ('add', 'update', 'delete'):
            self.assertEqual('reload_hook', cb.get(action, {}).get('func'),
                             'site_cb.%s 未绑定 reload_hook' % action)


class TestReloadVerification(_Fixture):
    """E：保存开关后必须核对运行目录，禁止「面板已保存、线上仍按旧配置拦截」的假成功。"""

    def _runtime_engine(self):
        return os.path.join(self.server, 'web_conf/nginx/lua/access_by_lua_file/opwaf_init.lua')

    def test_01_stale_engine_makes_save_fail(self):
        orig = self.mod.makeOpDstRunLua
        self.mod.makeOpDstRunLua = lambda *a, **k: True   # 模拟引擎同步没生效
        _write(self._runtime_engine(), '-- waf-engine-version: 1.7.2\nreturn true\n')
        try:
            res = self.body('setSiteObjOpen', {'siteName': 'token.example.com',
                                               'obj': 'post', 'open': 0},
                            action='set_site_obj_open')
        finally:
            self.mod.makeOpDstRunLua = orig
        self.assertFalse(res.get('status'), '运行目录引擎落后却回报保存成功: %r' % (res,))
        self.assertIn('重载失败', res.get('msg', ''))

    def test_02_stale_site_lua_makes_save_fail(self):
        orig = self.mod.autoMakeLuaConf
        self.mod.autoMakeLuaConf = lambda *a, **k: None   # 模拟 waf_site.lua 没重编
        site_lua = os.path.join(self.server, 'op_waf', 'waf', 'conf', 'waf_site.lua')
        _write(site_lua, 'return {["token.example.com"] = {["post"] = true}}\n')
        try:
            res = self.body('setSiteObjOpen', {'siteName': 'token.example.com',
                                               'obj': 'post', 'open': 0},
                            action='set_site_obj_open')
        finally:
            self.mod.autoMakeLuaConf = orig
        self.assertFalse(res.get('status'), 'waf_site.lua 未重编却回报保存成功: %r' % (res,))
        self.assertIn('重载失败', res.get('msg', ''))


class TestSiteListUi(unittest.TestCase):
    """F：站点配置页 UI 紧凑化 + 开关忙态（防重复点击）。"""

    HTML = os.path.join(PLUGIN, 'index.html')

    def test_01_self_check_button_bottom_left_same_row_as_footer(self):
        html = _read(self.HTML)
        # 按钮独立容器：绝对定位，与页脚同一行（bottom:10px），靠内容区左边缘
        self.assertIn('id="wafSiteTools"', html)
        seg = html[html.index('id="wafSiteTools"'):html.index('wafSelfCheckBtn')]
        self.assertIn('position: absolute; bottom: 10px; left: 140px', seg,
                      '配置自检应位于底部左侧（与页脚同一行，left 对齐内容区）')
        self.assertIn('id="wafSelfCheckBtn"', html)
        # 只在站点配置页显示
        self.assertIn("$('#wafSiteTools').show()", html)
        self.assertIn("$('#wafSiteTools').hide()", html)
        self.assertIn("oc.indexOf('wafSite')", html)

    def test_02_no_extra_toolbar_row_in_site_list(self):
        js = _read(JS)
        self.assertNotIn('border-bottom:#eee 1px solid;margin-bottom:8px', js,
                         '站点列表不应再有独立的按钮工具条行')
        self.assertIn('id="wafSiteSyncTip"', js)

    def test_03_switch_has_busy_state_and_holds_old_state(self):
        js = _read(JS)
        self.assertIn('function setSwitchBusy(el, busy)', js)
        self.assertIn('data-waf-busy', js)
        self.assertIn('data-waf-busy-icon', js)
        # 点下去先回到旧态，等后端确认
        idx = js.index("api.post('set_site_obj_open'")
        window = js[max(0, idx - 700):idx]
        self.assertIn('box.checked = !target', window,
                      '发送请求前必须先保持旧态（不提前显示新态）')
        self.assertIn('setSwitchBusy(visual, true)', window)
        # 成功后写目标态、失败保持旧态
        tail = js[idx:idx + 1200]
        self.assertIn('box.checked = target', tail)
        self.assertIn('box.checked = !target', tail)

    def test_04_rule_switch_also_busy(self):
        js = _read(JS)
        start = js.index('function set_site_rule_state(')
        seg = js[start:start + 2200]
        self.assertIn('setSwitchBusy(visual, true)', seg)
        self.assertIn("visual.getAttribute('data-waf-busy')", seg)
        self.assertIn('box.checked = !target', seg)

    def test_05_busy_css_present(self):
        html = _read(self.HTML)
        self.assertIn('.waf-busy-icon', html)
        self.assertIn('@keyframes waf-busy-spin', html)
