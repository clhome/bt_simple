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
import json
import time
import logging

_log = logging.getLogger('yf.plugin')

from flask import Blueprint, render_template
from flask import request

from utils.plugin import plugin as YfPlugin
from utils.plugin import _valid_plugin_name  # 插件名白名单（与 /plugins/run 同一把尺子）
from admin.user_login_check import panel_login_required


import core.yf as yf
import utils.config as utils_config
import thisdb


blueprint = Blueprint('plugins', __name__, url_prefix='/plugins', template_folder='../../templates')
@blueprint.route('/index', endpoint='index')
@panel_login_required
def index():
    name = thisdb.getOption('template', default='default')
    # 插件管理页与软件商店是同一个页面（soft.html）；历史上这里指向不存在的
    # `%s/plugins.html`，导致 GET /plugins/index 永远 500。
    return render_template('%s/soft.html' % name)

# 初始化检查,首页提示选择安装
@blueprint.route('/init', endpoint='init', methods=['POST'])
@panel_login_required
def init():
    return YfPlugin.instance().init()

# 设置不再提示推荐安装
@blueprint.route('/not_recommend', endpoint='not_recommend', methods=['POST'])
@panel_login_required
def not_recommend():
    return YfPlugin.instance().setNotRecommend()

# 初始化安装
@blueprint.route('/init_install', endpoint='init_install', methods=['POST'])
@panel_login_required
def init_install(): 
    plugin_list = request.form.get('list', '')
    return YfPlugin.instance().initInstall(plugin_list)

# 首页软件展示
@blueprint.route('/index_list', endpoint='index_list', methods=['GET','POST'])
@panel_login_required
def index_list():
    simple = request.args.get('simple', '0') == '1'
    pg = YfPlugin.instance()
    return pg.getIndexList(simple=simple)

# 插件列表
@blueprint.route('/list', endpoint='list', methods=['GET'])
@panel_login_required
def plugin_list():
    plugins_type = request.args.get('type', '0')
    page = request.args.get('p', '1')
    search = request.args.get('search', '').lower()
    show_third_party = request.args.get('show_third_party', '0')

    if not yf.isNumber(plugins_type):
        plugins_type = 1

    # yf.isNumber 认 float（'1.5'）与 'nan'/'inf'，直接 int() 会 500；
    # 负数页码在 getList 里变成切片负索引，会莫名返回最后一页 —— 一律归一到 >=1 的整数。
    try:
        page = int(str(page).strip())
    except (TypeError, ValueError):
        page = 1
    if page < 1:
        page = 1

    pg = YfPlugin.instance()
    return pg.getList(plugins_type, search, page, 10, show_third_party)

# 插件设置是否在首页展示
@blueprint.route('/set_index', endpoint='set_index', methods=['POST'])
@panel_login_required
def set_index():
    name = request.form.get('name', '')
    status = request.form.get('status', '0')
    version = request.form.get('version', '')

    pg = YfPlugin.instance()
    if status == '1':
        return pg.addIndex(name, version)
    return pg.removeIndex(name, version)

# 首页软件拖动排序
@blueprint.route('/index_sort', endpoint='index_sort', methods=['POST'])
@panel_login_required
def index_sort():
    ssort = request.form.get('ssort', '')
    pg = YfPlugin.instance()
    return pg.sortIndex(ssort)

# 插件安装
@blueprint.route('/install', endpoint='install', methods=['POST'])
@panel_login_required
def install():
    name = request.form.get('name', '')
    version = request.form.get('version', '')
    # 第三方插件包必须携带「安装前确认」凭据（与包内容绑定），由 /plugins/confirm_preview 签发
    confirm_token = request.form.get('confirm_token', '')

    upgrade = None
    if 'upgrade' in request.form:
        upgrade = True

    pg = YfPlugin.instance()
    rdata = pg.install(name, version, upgrade=upgrade, confirm_token=confirm_token)
    yf.writeAudit('plugin.install', target=name,
                  result='ok' if (isinstance(rdata, dict) and rdata.get('status')) else 'fail',
                  detail='version=%s upgrade=%s confirmed=%s' % (version, bool(upgrade), bool(confirm_token)))
    return rdata


# 第三方插件「安装前确认」预览：展示将执行的 install.sh 与 info.json 关键字段，并签发凭据
@blueprint.route('/confirm_preview', endpoint='confirm_preview', methods=['POST'])
@panel_login_required
def confirm_preview():
    name = request.form.get('name', '')
    return YfPlugin.instance().confirmPreview(name)

# 插件卸载
@blueprint.route('/uninstall', endpoint='uninstall', methods=['POST'])
@panel_login_required
def uninstall():
    name = request.form.get('name', '')
    version = request.form.get('version', '')
    force = request.form.get('force', '0') == '1'
    backup = request.form.get('backup', '0') == '1'
    pg = YfPlugin.instance()
    rdata = pg.uninstall(name, version, force=force, backup=backup)
    yf.writeAudit('plugin.uninstall', target=name,
                  result='ok' if (isinstance(rdata, dict) and rdata.get('status')) else 'fail',
                  detail='version=%s force=%s backup=%s' % (version, force, backup))
    return rdata

# 文件读取
@blueprint.route('/menu', endpoint='menu', methods=['GET'])
@panel_login_required
def menu():
    data = utils_config.getGlobalVar()
    pg = YfPlugin.instance()
    tag = request.args.get('tag', '')

    hook_menu = thisdb.getOptionByJson('hook_menu',type='hook',default=[])
    content = ''
    for menu_data in hook_menu:
        # hook_menu 里可能有历史/第三方写入的坏条目（缺 name、非字典），
        # 一律跳过而不是 500
        if not isinstance(menu_data, dict) or menu_data.get('name') != tag:
            continue
        t = pg.menuGetAbsPath(tag, menu_data.get('path', ''))
        if not t or not os.path.isfile(t):
            continue
        content = yf.readFile(t) or ''
    #------------------------------------------------------------
    data['hook_tag'] = tag
    data['plugin_content'] = content
    return render_template('plugin_menu.html', data=data)

# 文件读取
@blueprint.route('/file', endpoint='file', methods=['GET'])
@panel_login_required
def file():
    from flask import Response
    from flask import make_response

    name = request.args.get('name', '').strip()
    if not name or '/' in name or '\\' in name or '..' in name:
        return Response('Forbidden', status=403)

    f = request.args.get('f', '').strip()
    if not f:
        return ''

    plugin_dir = os.path.abspath(yf.getPluginDir() + '/' + name)
    plugin_dir_real = os.path.realpath(plugin_dir)

    if f in ('ico.png', 'ico.svg'):
        svg_file = os.path.join(plugin_dir, 'ico.svg')
        png_file = os.path.join(plugin_dir, 'ico.png')
        if os.path.exists(svg_file):
            file = svg_file
        elif os.path.exists(png_file):
            file = png_file
        else:
            return ''
    else:
        target_file = os.path.abspath(os.path.join(plugin_dir, f))
        # 严格防御路径遍历与中间目录软链：同时校验 abspath 与 realpath
        if not target_file.startswith(plugin_dir + os.sep) and target_file != plugin_dir:
            return Response('Forbidden', status=403)
        target_real = os.path.realpath(target_file)
        if not target_real.startswith(plugin_dir_real + os.sep) and target_real != plugin_dir_real:
            return Response('Forbidden', status=403)
        file = target_file
        if not os.path.exists(file):
            return ''

    # 软链一律不跟（插件包已禁软链，这里是纵深防御：readFile/open 会跟随软链读包外文件）
    if os.path.islink(file):
        return Response('Forbidden', status=403)

    suffix = yf.getPathSuffix(file)

    headers = {
        'Cache-Control': 'public, max-age=2592000'
    }

    if suffix in ('.css', '.js', '.json'):
        content = yf.readFile(file)
        c_type = 'application/javascript; charset="utf-8"' if suffix == '.js' else ('text/css; charset="utf-8"' if suffix == '.css' else 'application/json; charset="utf-8"')
        return make_response(Response(content, headers={
            'Content-Type': c_type,
            'Cache-Control': 'no-cache, must-revalidate'
        }))
    elif suffix == '.svg':
        with open(file, 'rb') as _fh:
            content = _fh.read()
        headers['Content-Type'] = 'image/svg+xml; charset="utf-8"'
        return make_response(Response(content, headers=headers))
    elif suffix == '.png':
        with open(file, 'rb') as _fh:
            content = _fh.read()
        headers['Content-Type'] = 'image/png'
        return make_response(Response(content, headers=headers))
    elif suffix in ('.jpg', '.jpeg'):
        with open(file, 'rb') as _fh:
            content = _fh.read()
        headers['Content-Type'] = 'image/jpeg'
        return make_response(Response(content, headers=headers))
    elif suffix == '.gif':
        with open(file, 'rb') as _fh:
            content = _fh.read()
        headers['Content-Type'] = 'image/gif'
        return make_response(Response(content, headers=headers))
    
    with open(file, 'rb') as _fh:
        content = _fh.read()
    return make_response(Response(content, headers=headers))


# 插件上传
@blueprint.route('/update_zip', endpoint='update_zip', methods=['POST'])
@panel_login_required
def update_zip():
    request_zip = request.files['plugin_zip']
    return YfPlugin.instance().updateZip(request_zip)


@blueprint.route('/input_zip', endpoint='input_zip', methods=['POST'])
@panel_login_required
def input_zip():
    plugin_name = request.form.get('plugin_name', '')
    tmp_path = request.form.get('tmp_path', '')
    return YfPlugin.instance().inputZipApi(plugin_name,tmp_path)


# 清除插件缓存
@blueprint.route('/clear_cache', endpoint='clear_cache', methods=['POST'])
@panel_login_required
def clear_cache():
    # purge_source 只允许面板内用户明确选择(「清理安装缓存」);插件列表的「刷新」
    # 走默认值 False,不碰 /www/server/source —— 否则点一次刷新就要把 554MB 的
    # mysql/php/openresty 安装包全部重下。
    purge = request.form.get('purge_source', '0') == '1'
    YfPlugin.instance().clearCache(purge_source=purge)
    # 插件设置页的 HTML/语言包缓存也要跟着失效，否则升级插件后仍然展示旧页面
    _PLUGIN_HTML_CACHE.clear()
    _PLUGIN_LANG_CACHE.clear()
    # 同时清理服务存活告警快照，避免升级/重启服务后的陈旧告警持续误报
    try:
        from core import service_patrol
        patrol_file = yf.getPanelDataDir() + '/' + service_patrol.SNAPSHOT_FILENAME
        if os.path.exists(patrol_file):
            os.remove(patrol_file)
    except Exception as _e:
        _log.debug('[plugin] 清理服务巡检快照失败: %s', _e)
    return yf.returnData(True, 'plugin.py_msg_15c2e0')


_PLUGIN_HTML_CACHE = {}
_PLUGIN_LANG_CACHE = {}

# 插件设置页
@blueprint.route('/setting', endpoint='setting', methods=['GET'])
@panel_login_required
def setting():
    name = request.args.get('name', '').strip()
    # 安全：name 会被拼成文件路径（`../` 可读到别的插件的 index.html），也会被拼进
    # 内联 <script> 的 JS 字符串字面量；只允许插件名白名单。
    if not name or not _valid_plugin_name(name):
        return ''

    plugin_dir = yf.getPluginDir() + '/' + name
    html_file = plugin_dir + '/index.html'
    if name in _PLUGIN_HTML_CACHE:
        html_content = _PLUGIN_HTML_CACHE[name]
    else:
        html_content = yf.readFile(html_file)
        if html_content:
            _PLUGIN_HTML_CACHE[name] = html_content
        else:
            return ''

    # 服务端直出当前语言包字典，免除前端二次网络请求（0ms 阻塞）
    try:
        from core.i18n import get_current_lang
        lang = get_current_lang()
    except Exception:
        lang = 'zh-CN'

    lang_cache_key = (name, lang)
    if lang_cache_key in _PLUGIN_LANG_CACHE:
        lang_dict = _PLUGIN_LANG_CACHE[lang_cache_key]
    else:
        lang_file = plugin_dir + '/lang/' + lang + '.json'
        lang_dict = {}
        if os.path.exists(lang_file):
            try:
                lang_dict = json.loads(yf.readFile(lang_file))
            except Exception as e:
                yf.writeFileLog('[plugin] 语言包解析失败: %s -> %s' % (lang_file, e))
        _PLUGIN_LANG_CACHE[lang_cache_key] = lang_dict

    if lang_dict:
        # json.dumps 不会转义 '<'：插件语言包（随第三方包分发）里的 `</script>` 能提前闭合
        # <script> 标签，打开插件设置页即执行任意脚本。按 JS/JSON 合法转义成 \u003c。
        lang_json = json.dumps(lang_dict, ensure_ascii=False).replace('<', '\\u003c')
        inline_script = (
            f"\n<script>"
            f"window._pluginDicts=window._pluginDicts||{{}};"
            f"window._pluginDicts['{name}']={lang_json};"
            f"try{{localStorage.setItem('yf_plang_{name}_{lang}',JSON.stringify(window._pluginDicts['{name}']));}}catch(e){{}}"
            f"</script>"
        )
        return html_content + inline_script

    return html_content


# 插件缓存字典
# 安全/性能：cache_key 含用户可控的 args，无上限时会因不同 args 而内存单调增长。
# 这里统一加 TTL + 容量上限（超过先清过期，再淘汰最旧一半）。
RUN_CACHE = {}
RUN_CACHE_TTL = 3600      # 条目最长存活（秒）
RUN_CACHE_MAX = 512       # 条目上限
# /plugins/run_batch 单次请求允许执行的插件调用数上限（每项 = 一个子进程）
_PLUGIN_BATCH_MAX = 50


def _run_cache_get(key, ttl):
    item = RUN_CACHE.get(key)
    if not item:
        return None
    data, ts = item
    if ttl <= 0 or (time.time() - ts) >= ttl:
        RUN_CACHE.pop(key, None)
        return None
    return data


def _run_cache_set(key, value):
    now = time.time()
    if len(RUN_CACHE) >= RUN_CACHE_MAX:
        # 先清 TTL 已过期项
        for k in [k for k, v in RUN_CACHE.items() if now - v[1] >= RUN_CACHE_TTL]:
            RUN_CACHE.pop(k, None)
    if len(RUN_CACHE) >= RUN_CACHE_MAX:
        # 仍超限：淘汰最旧的一半，避免缓存成为内存放大器
        for k in sorted(RUN_CACHE, key=lambda x: RUN_CACHE[x][1])[:max(1, len(RUN_CACHE) // 2)]:
            RUN_CACHE.pop(k, None)
    RUN_CACHE[key] = (value, now)

# 插件统一回调入口API
# 插件执行入口
# 安全：本端点是**可改状态**的（func=start/stop/restart/reload/uninstall...），
# 因此强制 POST 且只从表单取参。
# 历史写法允许 `request.args` 取参 + `methods=['GET','POST']`，
# 等价于开放了「GET 改状态」：攻击者用 <img>/顶层导航就能带上 cookie 触发停机。
@blueprint.route('/run', endpoint='run', methods=['POST'])
@panel_login_required
def run():
    try:
        name = request.form.get('name', '')
        func = request.form.get('func', '')
        version = request.form.get('version', '')
        args = request.form.get('args', '')
        script = request.form.get('script', '') or 'index'

        import time
        now = time.time()
        cache_key = (name, func, version, args, script)

        # 针对只读 status 查询提供 2 秒轻量防抖缓存，避免重复拉起 Python 子进程；统计信息提供 10 秒缓存
        is_status_query = func == 'status' or func.startswith('status_')
        cache_ttl = 10 if func == 'get_total_statistics' else (2 if is_status_query else 0)

        if cache_ttl > 0:
            cached = _run_cache_get(cache_key, cache_ttl)
            if cached is not None:
                return cached

        # 写操作立即清除该插件的状态缓存与数据库缓存
        is_state_op = (
            func in ('start', 'stop', 'restart', 'reload')
            or any(func.startswith(p) for p in ('start_', 'stop_', 'restart_', 'reload_', 'restore_'))
            or 'restore' in func.lower()
            or 'reload' in func.lower()
            or 'restart' in func.lower()
        )
        if is_state_op:
            for k in [k for k in RUN_CACHE.keys()]:
                if k[0] == name:
                    RUN_CACHE.pop(k, None)
            try:
                YfPlugin.instance().runByCache(name, func, version)
            except Exception as e:
                # 缓存预热失败不影响本次执行，但需可诊断
                _log.debug('[plugin] 预热插件状态缓存失败: %s -> %s', name, e)

        pg = YfPlugin.instance()
        data = pg.run(name, func, version, args, script)
        stdout_res = data[0].strip() if data and len(data) > 0 and data[0] else ''
        stderr_res = data[1].strip() if data and len(data) > 1 and data[1] else ''

        # 成败以 stderr 为准：plugin.run() 已在插件「非零退出但没写 stderr」时补上失败原因，
        # 旧写法只看 stderr 空就当成功 → 崩溃的插件被报成 OK（真机实测假成功）。
        if stderr_res == '' or stdout_res == 'ok':
            r = {'status': True, 'msg': 'OK', 'data': stdout_res if stdout_res else 'ok'}
        else:
            r = {'status': False, 'msg': stderr_res or stdout_res or 'ERROR', 'data': stdout_res}

        if is_state_op:
            try:
                op_ok = (r['status'] == True and r.get('data') == 'ok')
                YfPlugin.instance().runByCache(name, func, version, op_result=op_ok)
            except Exception as e:
                _log.debug('[plugin] 回写插件状态缓存失败: %s -> %s', name, e)
            # 插件启/停/重启/重载是最典型的「改状态」操作，单独记语义化审计
            yf.writeAudit('plugin.%s' % (func or 'unknown'), target=name,
                          result='ok' if r.get('status') else 'fail',
                          detail='version=%s script=%s' % (version, script))

        if cache_ttl > 0:
            _run_cache_set(cache_key, r)

        return r
    except Exception as e:
        import traceback
        yf.writeLog('插件管理', f"插件[{request.form.get('name', '')}]执行操作[{request.form.get('func', '')}]异常: {str(e)}")
        # 脱敏：内部细节（路径/SQL/版本）不进前端，只给追踪号
        return {'status': False, 'msg': yf.userSafeError(e), 'data': ''}


# 插件统一回调入口API
@blueprint.route('/callback', endpoint='callback', methods=['POST'])
@panel_login_required
def callback():
    try:
        # 同 /run：可改状态，强制 POST + 只从表单取参
        name = request.form.get('name', '')
        func = request.form.get('func', '')
        args = request.form.get('args', '')
        script = request.form.get('script', '') or 'index'

        is_state_op = (
            func in ('start', 'stop', 'restart', 'reload')
            or any(func.startswith(p) for p in ('start_', 'stop_', 'restart_', 'reload_', 'restore_'))
            or 'restore' in func.lower()
            or 'reload' in func.lower()
            or 'restart' in func.lower()
        )
        if is_state_op:
            for k in [k for k in RUN_CACHE.keys()]:
                if k[0] == name:
                    RUN_CACHE.pop(k, None)
            try:
                YfPlugin.instance().runByCache(name, func, '')
            except Exception as e:
                _log.debug('[plugin] 预热插件状态缓存失败: %s -> %s', name, e)

        pg = YfPlugin.instance()
        data = pg.callback(name, func, args=args, script=script)

        if is_state_op:
            try:
                op_ok = bool(data[0])
                YfPlugin.instance().runByCache(name, func, '', op_result=op_ok)
            except Exception as e:
                _log.debug('[plugin] 回写插件状态缓存失败: %s -> %s', name, e)

        from flask import Response
        if data[0]:
            json_str = yf.returnJson(True, "OK", data[1])
        else:
            json_str = yf.returnJson(False, data[1])
        return Response(json_str, mimetype='application/json')
    except Exception as e:
        if yf.isDebugMode():
            yf.writeFileLog(yf.getTracebackInfo())
        yf.writeLog('插件管理', f"插件[{request.form.get('name', '')}]回调操作[{request.form.get('func', '')}]异常: {str(e)}")
        from flask import Response
        err_json = yf.returnJson(False, yf.userSafeError(e))
        return Response(err_json, mimetype='application/json')

# 插件统一批量回调入口API (专门用于前端聚合查询等性能优化场景)
@blueprint.route('/run_batch', endpoint='run_batch', methods=['POST'])
@panel_login_required
def run_batch():
    batch_req = request.form.get('list', '[]')
    try:
        req_list = json.loads(batch_req)
    except Exception as _e:
        req_list = []

    # 类型不约束时，list={...} / [1,2] / "abc" 会在 item.get() 上抛 AttributeError → 500
    if not isinstance(req_list, list):
        req_list = []
    # 每一项都是一个独立子进程，必须有上限，否则一次请求能拉起任意多个进程
    req_list = [item for item in req_list if isinstance(item, dict)][:_PLUGIN_BATCH_MAX]

    pg = YfPlugin.instance()
    import time
    now = time.time()
    results = {}

    tasks_to_run = []

    for item in req_list:
        name = item.get('name', '')
        func = item.get('func', '')
        version = item.get('version', '')
        args = item.get('args', '')
        script = item.get('script', 'index')

        cache_key = (name, func, version, args, script)
        cached = _run_cache_get(cache_key, 10) if func == 'get_total_statistics' else None
        if cached is not None:
            results[name] = cached
            continue

        tasks_to_run.append({
            'name': name,
            'func': func,
            'version': version,
            'args': args,
            'script': script,
            'cache_key': cache_key
        })

    if tasks_to_run:
        from concurrent.futures import ThreadPoolExecutor

        def run_single_task(task):
            pg_inst = YfPlugin.instance()
            try:
                data = pg_inst.run(task['name'], task['func'], task['version'], task['args'], task['script'])
                return task, data, None
            except Exception as e:
                return task, (None, None), e

        # 并发上限按机器规格自适应（低配 1，高配最多 4），硬上限 10。
        # 每个任务是独立 Python 子进程，1C1G 上多开会把单核打满。
        try:
            from core.resources import get_background_job_limit
            _job_limit = max(1, int(get_background_job_limit()))
        except Exception:
            _job_limit = 4
        max_workers = min(len(tasks_to_run), _job_limit, 10)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(run_single_task, t) for t in tasks_to_run]
            for future in futures:
                task, data, exc = future.result()
                name = task['name']
                func = task['func']
                cache_key = task['cache_key']

                if exc:
                    r = yf.returnData(False, str(exc))
                else:
                    if data[1] == '':
                        r = yf.returnData(True, "OK", (data[0] or '').strip())
                    else:
                        r = yf.returnData(False, (data[1] or data[0] or 'ERROR').strip())

                if func == 'get_total_statistics' and not exc:
                    _run_cache_set(cache_key, r)

                results[name] = r

    return yf.getJson(results)


