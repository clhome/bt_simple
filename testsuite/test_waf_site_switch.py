# coding: utf-8
import sys
import os
import re
import unittest

if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, base_dir)

import plugins.op_waf.index as waf_index


class TestOpWafSiteSwitch(unittest.TestCase):
    """
    站点级开关回归测试：面板上的 GET/POST/UA/COOKIE/SCAN/CC/日志 开关必须真正生效。

    历史缺陷：waf_common.lua 的 is_site_config 读取了一个从未被赋值的全局
    server_name（恒为 nil），于是 site_config[nil] == nil → 恒 return true，
    站点级开关全部失效（用户关掉 POST 仍被 post 规则拦截）。
    """

    @classmethod
    def setUpClass(cls):
        lua_dir = os.path.join(base_dir, "plugins", "op_waf", "waf", "lua")
        cls.common_path = os.path.join(lua_dir, "waf_common.lua")
        cls.init_path = os.path.join(lua_dir, "init.lua")
        cls.log_path = os.path.join(lua_dir, "log.lua")

        with open(cls.common_path, 'r', encoding='utf-8') as f:
            cls.common_src = f.read()
        with open(cls.init_path, 'r', encoding='utf-8') as f:
            cls.init_src = f.read()
        with open(cls.log_path, 'r', encoding='utf-8') as f:
            cls.log_src = f.read()

    def _is_site_config_body(self):
        m = re.search(r"function _M\.is_site_config\(self,cname\)(.*?)\nend\n", self.common_src, re.S)
        self.assertIsNotNone(m, "waf_common.lua 必须存在 is_site_config")
        return m.group(1)

    def test_01_is_site_config_uses_request_server_name(self):
        """站点名必须取自当前请求，不能依赖模块外不可见的全局 server_name"""
        body = self._is_site_config_body()
        self.assertIn("self.params", body, "is_site_config 必须从 self.params 取站点名")
        self.assertIn("'server_name'", body, "is_site_config 必须使用 params.server_name")
        self.assertNotIn("site_config[server_name]", body,
                         "不得再使用全局 server_name（恒为 nil，会导致站点开关全部失效）")

    def test_02_is_site_config_normalizes_bool_and_table(self):
        """site.json 中同一开关存在布尔与 {open=...} 两种形态，必须归一化"""
        self.assertIn("local function to_open", self.common_src, "必须提供 to_open 归一化函数")
        body = self._is_site_config_body()
        self.assertIn("to_open(", body, "is_site_config 必须经 to_open 归一化为布尔")

        to_open = re.search(r"local function to_open\(v, default\)(.*?)\nend\n", self.common_src, re.S)
        self.assertIsNotNone(to_open, "to_open 定义缺失")
        src = to_open.group(1)
        self.assertIn("'boolean'", src, "to_open 必须处理布尔")
        self.assertIn("'table'", src, "to_open 必须处理对象形态")
        self.assertIn("v['open']", src, "to_open 必须读取对象里的 open 字段")

    def test_03_vuln_rules_gated_by_scan_switch(self):
        """vuln.json（日志归类 scan）必须受 scan 开关控制，而不是挂在 get/post 上"""
        for marker in ("vuln_args", "vuln_url", "vuln_post"):
            idx = self.init_src.find(marker)
            self.assertGreater(idx, 0, "init.lua 缺少 %s 分支" % marker)
            window = self.init_src[max(0, idx - 400):idx]
            self.assertIn("config['scan']['open'] and C:is_site_config('scan')", window,
                          "%s 必须由 scan 开关控制" % marker)

    def test_04_user_agent_switch_is_active(self):
        """UA 过滤的开关判定不得被注释掉，否则 UA 复选框无效"""
        self.assertNotIn("-- if not config['user-agent']['open']", self.init_src,
                         "UA 开关判定被注释会导致全局与站点级 UA 复选框失效")
        self.assertIn("if not config['user-agent']['open'] or not C:is_site_config('user-agent')",
                      self.init_src)

    def test_05_404_stats_respect_site_switch(self):
        """log.lua 的 404 统计与封锁不得绕过站点开关（封锁是全局按 IP 生效的）"""
        self.assertIn("C:is_site_config('open')", self.log_src)
        self.assertIn("C:is_site_config('scan')", self.log_src)
        self.assertIn("C:is_site_config('log')", self.log_src)

    def test_06_all_access_checks_respect_master_switch(self):
        """全局/站点总开关必须在方法与走私检查之前短路整条访问规则链"""
        body = re.search(r"function run_app_waf\(\)(.*?)\nend\n\n\nlocal function waf\(\)",
                         self.init_src, re.S)
        self.assertIsNotNone(body, "无法定位 run_app_waf")
        body = body.group(1)
        for check in ("waf_method()", "waf_smuggling()", "waf_ip_black()",
                      "waf_drop_ip()", "waf_cc()", "waf_post()"):
            self.assertIn(check, body)
        master_pos = body.index("C:is_site_config('open')")
        for check in ("waf_method()", "waf_smuggling()"):
            self.assertLess(master_pos, body.index(check),
                            "%s 不得绕过站点总开关" % check)
        self.assertIn("config['open'] == false", body, "全局 open=false 必须关闭访问阶段防护")
        self.assertIn("type(site_config[server_name]) ~= 'table'", body,
                      "无站点配置的域名不得绕过总开关进入默认拦截")
        self.assertLess(body.index("min_route()"), master_pos, "内部解封路由应保留")

    def test_07_cc_switch_gates_safe_verify(self):
        """关闭 CC 后不能继续弹强制安全验证页"""
        body = re.search(r"local function waf_cc_increase\(\)(.*?)\nend\n", self.init_src, re.S)
        self.assertIsNotNone(body)
        self.assertIn("C:is_site_config('cc')", body.group(1))

    def test_08_curl_uses_its_own_site_switch(self):
        """CURL 子开关独立于 UA 规则表，关闭 CURL 即直接放行该分支"""
        body = re.search(r"local function waf_curl\(\)(.*?)\nend\n", self.init_src, re.S)
        self.assertIsNotNone(body)
        self.assertIn("C:is_site_config('curl_protection')", body.group(1))

    def test_09_global_switch_gates_404_log_blocking(self):
        """全局关闭后日志阶段不得继续累计 404 并封禁 IP"""
        self.assertIn("config['open'] == false", self.log_src)

    def test_10_engine_version_mark_synced(self):
        """引擎版本标记必须与 index.py 中的常量一致，才能驱动升级自愈"""
        mark = waf_index.WAF_ENGINE_MARK
        self.assertTrue(mark.startswith('waf-engine-version: '), "WAF_ENGINE_MARK 格式错误")
        for path, name in ((self.init_path, 'init.lua'), (self.log_path, 'log.lua')):
            with open(path, 'r', encoding='utf-8') as f:
                head = f.read(400)
            self.assertIn(mark, head, "%s 首部缺少引擎版本标记 %s" % (name, mark))


if __name__ == '__main__':
    unittest.main(verbosity=2)
