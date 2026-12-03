# coding:utf-8
"""
systemd-journald 系统日志配置读取、校验、修改与重启适配模块

支持所有主流 systemd Linux 发行版（Debian / Ubuntu / CentOS / Rocky / Alma /
RHEL / Fedora / openEuler / openSUSE / Arch / Amazon Linux / Alibaba Cloud Linux /
Deepin / Raspbian 等），并对非 systemd 环境（macOS / FreeBSD / Alpine / 容器 /
Windows）提供优雅降级。
"""

import os
import re
import sys
import time
import shutil
import platform
import subprocess
import logging

_log = logging.getLogger('yf.clean')

# systemd-journald 配置文件加载优先级（从低到高，后者覆盖前者）
# 兼容传统 /etc、Debian/Ubuntu /lib、RHEL/Fedora/openSUSE/Arch /usr/lib 及运行时 /run
DEFAULT_CONFIG_SEARCH_SPECS = (
    ('file', '/usr/lib/systemd/journald.conf'),
    ('dir', '/usr/lib/systemd/journald.conf.d'),
    ('file', '/lib/systemd/journald.conf'),
    ('dir', '/lib/systemd/journald.conf.d'),
    ('file', '/run/systemd/journald.conf'),
    ('dir', '/run/systemd/journald.conf.d'),
    ('file', '/etc/systemd/journald.conf'),
    ('dir', '/etc/systemd/journald.conf.d'),
)

MAIN_CONF_PATH = '/etc/systemd/journald.conf'
ETC_DROPIN_DIR = '/etc/systemd/journald.conf.d'
MANAGED_DROPIN_NAME = '99-yufeng-clean.conf'

# SystemMaxUse 合法格式（兼容 CentOS 7 systemd 219 ~ 最新版 systemd）
# 允许 0 或 正整数 + 可选单字母单位 B/K/M/G/T/P/E（输入如 500MB / 1GB 会先规范化为 500M / 1G）
_RE_SIZE_INPUT = re.compile(r'^(0|[1-9][0-9]*)\s*([KMGTPEB])?B?$', re.IGNORECASE)

# MaxRetentionSec 合法格式（依据 systemd.time(7)）
# 允许 0 或 正整数 + 合法时间单位
_RE_TIME_INPUT = re.compile(
    r'^(0|[1-9][0-9]*)\s*(us|usec|ms|msec|s|sec|second|seconds|m|min|minute|minutes|'
    r'h|hr|hour|hours|d|day|days|w|week|weeks|month|months|y|year|years)?$',
    re.IGNORECASE,
)

# 解析 journalctl 启动日志中实际生效的 max 上限，如：
# "System Journal (/var/log/journal/...) is 128.0M, max 500.0M, 372.0M free."
_RE_RUNTIME_MAX = re.compile(
    r'(?:System|Runtime)\s+Journal\s+\([^)]+\)\s+is\s+[^,]+,\s*max\s+([0-9.]+[KMGTPEB]?)',
    re.IGNORECASE,
)

# 解析 journalctl --disk-usage 输出，如：
# "Archived and active journals take up 456.4M in the file system."
_RE_DISK_USAGE = re.compile(r'take up\s+([0-9.]+\s*[KMGTPE]?B?)', re.IGNORECASE)

# 4 GiB 上限（systemd-journald 官方默认 SystemMaxUse 上限）
_FOUR_GIB = 4 * 1024 * 1024 * 1024


def _run_cmd(args, timeout=15):
    """安全执行外部命令（列表传参，严禁 shell=True 拼接）"""
    try:
        proc = subprocess.run(
            [*args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,
            shell=False,
        )
        return proc.returncode, (proc.stdout or '').strip(), (proc.stderr or '').strip()
    except FileNotFoundError:
        return 127, '', 'command not found'
    except subprocess.TimeoutExpired:
        return 124, '', 'command timeout'
    except Exception as e:
        return 1, '', str(e)


def _format_journal_size(num_bytes):
    """按 systemd 风格格式化字节大小（如 500M、3.2G、4.0G）"""
    if num_bytes <= 0:
        return '0B'
    units = [('T', 1024 ** 4), ('G', 1024 ** 3), ('M', 1024 ** 2), ('K', 1024)]
    for unit, factor in units:
        if num_bytes >= factor:
            val = num_bytes / float(factor)
            if abs(val - round(val)) < 0.05:
                return f'{int(round(val))}{unit}'
            return f'{val:.1f}{unit}'
    return f'{int(num_bytes)}B'


def normalize_system_max_use(raw_value):
    """
    校验并规范化 SystemMaxUse 参数值。
    空字符串表示恢复系统默认（注释状态）。
    返回: (ok: bool, normalized_value: str, error_msg: str)
    """
    if raw_value is None:
        return True, '', ''
    val = str(raw_value).strip()
    if val == '':
        return True, '', ''

    # 拒绝任何控制字符或危险符号
    if any(ch in val for ch in ('\n', '\r', ';', '&', '|', '`', '$', '#', '=')):
        return False, '', 'SystemMaxUse 格式无效，示例: 500M、1G、2G（留空为系统默认）'

    m = _RE_SIZE_INPUT.match(val)
    if not m:
        return False, '', 'SystemMaxUse 格式无效，示例: 500M、1G、2G（留空为系统默认）'

    num_str, unit = m.group(1), m.group(2)
    if num_str == '0':
        # 0 在 journald 中等价于使用系统默认上限
        return True, '', ''

    unit_norm = (unit or 'B').upper()
    if unit_norm == 'B':
        # 无单位数字或 B：允许纯字节，但通常建议带单位；systemd 接受纯数字或带 B
        return True, f'{num_str}B' if unit else num_str, ''
    return True, f'{num_str}{unit_norm}', ''


def normalize_max_retention_sec(raw_value):
    """
    校验并规范化 MaxRetentionSec 参数值。
    空字符串或 0 表示恢复系统默认（不按时间限制）。
    返回: (ok: bool, normalized_value: str, error_msg: str)
    """
    if raw_value is None:
        return True, '', ''
    val = str(raw_value).strip()
    if val == '':
        return True, '', ''

    if any(ch in val for ch in ('\n', '\r', ';', '&', '|', '`', '$', '#', '=')):
        return False, '', 'MaxRetentionSec 格式无效，示例: 7day、30day、1month、0（留空为系统默认）'

    m = _RE_TIME_INPUT.match(val)
    if not m:
        return False, '', 'MaxRetentionSec 格式无效，示例: 7day、30day、1month、0（留空为系统默认）'

    num_str, unit = m.group(1), m.group(2)
    if num_str == '0':
        return True, '', ''

    unit_norm = (unit or '').lower()
    if not unit_norm:
        # 纯数字在 systemd 中单位为秒
        return True, num_str, ''
    return True, f'{num_str}{unit_norm}', ''


def detect_journald_environment():
    """
    检测当前操作系统是否支持并运行 systemd-journald。
    返回字典：
      supported: bool
      reason: str (不支持时的中文原因键)
      os_name: str
      systemctl_bin: str
      journalctl_bin: str
      service_active: str ('active' / 'inactive' / 'unknown')
    """
    sys_name = platform.system().lower()
    info = {
        'supported': False,
        'reason': '',
        'os_name': sys_name,
        'systemctl_bin': '',
        'journalctl_bin': '',
        'service_active': 'unknown',
    }

    if os.name == 'nt' or sys_name == 'windows':
        info['reason'] = '当前为 Windows 环境，不支持 systemd-journald 配置管理'
        return info

    if sys_name == 'darwin':
        info['reason'] = '当前为 macOS 系统，未使用 systemd-journald 日志服务'
        return info

    if sys_name != 'linux':
        info['reason'] = '当前操作系统不支持 systemd-journald 日志服务'
        return info

    systemctl_bin = shutil.which('systemctl') or ''
    journalctl_bin = shutil.which('journalctl') or ''
    info['systemctl_bin'] = systemctl_bin
    info['journalctl_bin'] = journalctl_bin

    # 判定 PID 1 是否为 systemd（/run/systemd/system 是 systemd 官方判定标志）
    has_systemd_runtime = os.path.isdir('/run/systemd/system')
    if not systemctl_bin or not has_systemd_runtime:
        info['reason'] = '当前系统未启用 systemd（如容器、Alpine 或 SysVinit 环境），不支持 journald 配置管理'
        return info

    rc, out, _ = _run_cmd([systemctl_bin, 'is-active', 'systemd-journald'], timeout=8)
    info['service_active'] = out if out else ('active' if rc == 0 else 'inactive')
    info['supported'] = True
    return info


def calc_default_system_max_use(probe_paths=None):
    """
    依据 systemd-journald 官方规范计算默认 SystemMaxUse：
    所在文件系统总容量的 10%，上限为 4G。
    """
    if probe_paths is None:
        probe_paths = ('/var/log/journal', '/var/log', '/run/log/journal', '/')

    for p in probe_paths:
        if os.path.exists(p):
            try:
                usage = shutil.disk_usage(p)
                if usage.total > 0:
                    ten_percent = int(usage.total * 0.10)
                    default_bytes = min(ten_percent, _FOUR_GIB)
                    return default_bytes, _format_journal_size(default_bytes)
            except Exception as _e:
                _log.debug('[clean] calc_default_system_max_use 探测 %s 失败: %s', p, _e)

    return _FOUR_GIB, '4G'


def parse_journald_text(text, source_path=''):
    """
    解析单个或多个拼接（如 systemd-analyze cat-config）的 journald.conf 内容，
    提取 [Journal] 段下生效的 SystemMaxUse 与 MaxRetentionSec。

    遵循 systemd 语义：
    - 忽略 # 或 ; 开头的注释行
    - 后出现的配置覆盖先出现的配置
    - 显式置空（Key=）会重置为系统默认
    """
    result = {
        'SystemMaxUse': {'value': '', 'source': ''},
        'MaxRetentionSec': {'value': '', 'source': ''},
    }
    in_journal_section = False
    current_source = source_path

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # systemd-analyze cat-config 输出形如 "# /etc/systemd/journald.conf" 的来源头
        if line.startswith('# /') and line.endswith('.conf'):
            current_source = line[2:].strip()
            in_journal_section = False
            continue
        if line.startswith('#') or line.startswith(';'):
            continue
        if line.startswith('[') and line.endswith(']'):
            section = line[1:-1].strip()
            in_journal_section = (section == 'Journal')
            continue
        if not in_journal_section or '=' not in line:
            continue

        key, val = line.split('=', 1)
        key = key.strip()
        val = val.strip()
        if key in result:
            result[key] = {'value': val, 'source': current_source}

    return result


def collect_config_files(search_specs=None):
    """
    按 systemd 官方优先级收集实际存在的 journald 配置文件列表（去重，避免 /lib 与 /usr/lib 软链重复）。
    """
    if search_specs is None:
        search_specs = DEFAULT_CONFIG_SEARCH_SPECS

    files = []
    seen_realpaths = set()

    for kind, path in search_specs:
        if kind == 'file':
            if os.path.isfile(path):
                rp = os.path.realpath(path)
                if rp not in seen_realpaths:
                    seen_realpaths.add(rp)
                    files.append(path)
        elif kind == 'dir':
            if os.path.isdir(path):
                try:
                    entries = sorted(
                        f for f in os.listdir(path)
                        if f.endswith('.conf') and os.path.isfile(os.path.join(path, f))
                    )
                except Exception:
                    entries = []
                for fname in entries:
                    fpath = os.path.join(path, fname)
                    rp = os.path.realpath(fpath)
                    if rp not in seen_realpaths:
                        seen_realpaths.add(rp)
                        files.append(fpath)
    return files


def read_effective_config_from_files(search_specs=None, use_systemd_analyze=True):
    """
    读取系统当前所有生效的 journald 配置合并结果。
    优先使用 `systemd-analyze cat-config systemd/journald.conf`（systemd 239+），
    老版本（如 CentOS 7 systemd 219）或不可用时自动降级为 Python 按优先级解析。
    """
    if use_systemd_analyze:
        analyze_bin = shutil.which('systemd-analyze')
        if analyze_bin:
            rc, out, _ = _run_cmd([analyze_bin, 'cat-config', 'systemd/journald.conf'], timeout=10)
            if rc == 0 and out:
                return parse_journald_text(out, source_path=MAIN_CONF_PATH)

    merged = {
        'SystemMaxUse': {'value': '', 'source': ''},
        'MaxRetentionSec': {'value': '', 'source': ''},
    }
    for fpath in collect_config_files(search_specs):
        try:
            with open(fpath, 'r', encoding='utf-8', errors='replace') as f:
                parsed = parse_journald_text(f.read(), source_path=fpath)
            for key in ('SystemMaxUse', 'MaxRetentionSec'):
                if parsed[key]['source']:
                    merged[key] = parsed[key]
        except Exception as _e:
            _log.debug('[clean] 读取 %s 失败: %s', fpath, _e)

    return merged


def _probe_runtime_journald_info(journalctl_bin):
    """
    从 journalctl 探测运行时信息：
    - disk_usage: 当前 journal 磁盘占用（如 '456.4M'）
    - runtime_max_use: journald 最近一次启动日志上报的实际 max 上限（如 '500.0M'）
    """
    disk_usage = ''
    runtime_max_use = ''
    if not journalctl_bin:
        return disk_usage, runtime_max_use

    rc, out, _ = _run_cmd([journalctl_bin, '--disk-usage'], timeout=8)
    if rc == 0 and out:
        m = _RE_DISK_USAGE.search(out)
        if m:
            disk_usage = m.group(1).strip()

    rc2, out2, _ = _run_cmd(
        [journalctl_bin, '-u', 'systemd-journald', '-n', '30', '--no-pager'],
        timeout=8,
    )
    if rc2 == 0 and out2:
        # 取最后一条匹配的启动上报，代表最新一次重启后的正式生效值
        matches = _RE_RUNTIME_MAX.findall(out2)
        if matches:
            runtime_max_use = matches[-1].strip()

    return disk_usage, runtime_max_use


def _has_third_party_etc_dropin_override(key, dropin_dir=ETC_DROPIN_DIR):
    """
    检查 /etc/systemd/journald.conf.d/ 下是否存在非本插件管理的 .conf 文件
    显式定义了指定参数（会覆盖 /etc/systemd/journald.conf）。
    """
    if not os.path.isdir(dropin_dir):
        return False
    try:
        entries = sorted(
            f for f in os.listdir(dropin_dir)
            if f.endswith('.conf') and f != MANAGED_DROPIN_NAME
        )
    except Exception:
        return False

    for fname in entries:
        fpath = os.path.join(dropin_dir, fname)
        if not os.path.isfile(fpath):
            continue
        try:
            with open(fpath, 'r', encoding='utf-8', errors='replace') as f:
                parsed = parse_journald_text(f.read(), source_path=fpath)
            if parsed.get(key, {}).get('source'):
                return True
        except Exception:
            continue
    return False


def update_journald_conf_content(content, updates):
    """
    原地更新 journald.conf 文本内容，保留原有注释与排版风格。
    updates: dict，如 {'SystemMaxUse': '500M', 'MaxRetentionSec': ''}
      - 值非空：若 [Journal] 下已有未注释或注释的 Key=，原地替换为 `Key=Value`；
                否则追加到 [Journal] 段末尾。
      - 值为空：若 [Journal] 下有未注释的 `Key=...`，改为注释 `#Key=`（恢复系统默认）；
                若本就是注释或不存在则保持不变。
    """
    lines = content.splitlines()
    out_lines = []
    in_journal = False
    journal_found = False
    handled = set()

    # 记录 [Journal] 段的结束行索引（用于追加未出现的配置项）
    journal_insert_idx = None

    key_patterns = {
        k: re.compile(r'^\s*(#)?\s*' + re.escape(k) + r'\s*=.*$')
        for k in updates
    }

    for line in lines:
        stripped = line.strip()
        if stripped.startswith('[') and stripped.endswith(']'):
            section = stripped[1:-1].strip()
            if in_journal and section != 'Journal':
                journal_insert_idx = len(out_lines)
            in_journal = (section == 'Journal')
            if in_journal:
                journal_found = True
            out_lines.append(line)
            continue

        if in_journal:
            matched_key = None
            is_commented = False
            for k, pat in key_patterns.items():
                m = pat.match(line)
                if m:
                    matched_key = k
                    is_commented = bool(m.group(1))
                    break

            if matched_key is not None:
                new_val = updates[matched_key]
                if matched_key not in handled:
                    handled.add(matched_key)
                    if new_val != '':
                        out_lines.append(f'{matched_key}={new_val}')
                    else:
                        # 恢复默认：保持注释状态
                        if is_commented:
                            out_lines.append(line)
                        else:
                            out_lines.append(f'#{matched_key}=')
                else:
                    # 同一段里存在重复的同名有效键时，注释掉多余行，避免后者覆盖前者
                    if not is_commented:
                        out_lines.append(f'#{line.lstrip()}')
                    else:
                        out_lines.append(line)
                continue

        out_lines.append(line)

    if in_journal:
        journal_insert_idx = len(out_lines)

    # 追加未在原文件中出现且需要设置非空值的键
    missing_lines = [
        f'{k}={v}' for k, v in updates.items()
        if k not in handled and v != ''
    ]

    if missing_lines:
        if journal_found and journal_insert_idx is not None:
            for offset, mline in enumerate(missing_lines):
                out_lines.insert(journal_insert_idx + offset, mline)
        else:
            if out_lines and out_lines[-1].strip() != '':
                out_lines.append('')
            out_lines.append('[Journal]')
            out_lines.extend(missing_lines)

    return '\n'.join(out_lines) + '\n'


def _write_file_atomic(target_path, content):
    """安全写入配置文件（保留原权限，UTF-8 LF）"""
    parent_dir = os.path.dirname(target_path)
    if parent_dir and not os.path.exists(parent_dir):
        os.makedirs(parent_dir, exist_ok=True)

    orig_mode = None
    if os.path.exists(target_path):
        try:
            orig_mode = os.stat(target_path).st_mode & 0o777
        except Exception:
            orig_mode = None

    tmp_path = f'{target_path}.yufeng.tmp.{os.getpid()}'
    with open(tmp_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())

    if orig_mode is not None:
        try:
            os.chmod(tmp_path, orig_mode)
        except Exception as _e:
            _log.debug('[clean] 恢复配置文件权限失败: %s', _e)
    else:
        try:
            os.chmod(tmp_path, 0o644)
        except Exception as _e:
            _log.debug('[clean] 设置默认配置文件权限失败: %s', _e)

    os.replace(tmp_path, target_path)


def get_journald_config(env=None, search_specs=None, use_systemd_analyze=True):
    """
    获取当前系统日志（systemd-journald）配置与正式生效状态。
    """
    if env is None:
        env = detect_journald_environment()

    default_max_bytes, default_max_str = calc_default_system_max_use()

    if not env['supported']:
        return {
            'supported': False,
            'reason': env['reason'],
            'service_active': env['service_active'],
            'config_path': MAIN_CONF_PATH,
            'disk_usage': '',
            'system_max_use': {
                'configured': '',
                'effective': default_max_str,
                'is_default': True,
                'default_value': default_max_str,
                'source': '',
            },
            'max_retention_sec': {
                'configured': '',
                'effective': '0',
                'is_default': True,
                'default_value': '0',
                'source': '',
            },
        }

    merged = read_effective_config_from_files(
        search_specs=search_specs,
        use_systemd_analyze=use_systemd_analyze,
    )
    disk_usage, runtime_max_use = _probe_runtime_journald_info(env.get('journalctl_bin', ''))

    raw_max_use = merged['SystemMaxUse']['value']
    raw_retention = merged['MaxRetentionSec']['value']

    max_use_is_default = (raw_max_use == '' or raw_max_use == '0')
    retention_is_default = (raw_retention == '' or raw_retention == '0')

    # 计算最终展示的正式生效值
    if max_use_is_default:
        effective_max_use = runtime_max_use or default_max_str
    else:
        effective_max_use = raw_max_use

    effective_retention = '0' if retention_is_default else raw_retention

    # 确定展示的主配置路径（若由 drop-in 接管则显示实际来源）
    active_sources = [
        merged[k]['source'] for k in ('SystemMaxUse', 'MaxRetentionSec')
        if merged[k]['value'] and merged[k]['source']
    ]
    display_path = active_sources[-1] if active_sources else MAIN_CONF_PATH

    return {
        'supported': True,
        'reason': '',
        'service_active': env['service_active'],
        'config_path': display_path,
        'disk_usage': disk_usage,
        'system_max_use': {
            'configured': '' if max_use_is_default else raw_max_use,
            'effective': effective_max_use,
            'runtime_max': runtime_max_use,
            'is_default': max_use_is_default,
            'default_value': default_max_str,
            'source': merged['SystemMaxUse']['source'],
        },
        'max_retention_sec': {
            'configured': '' if retention_is_default else raw_retention,
            'effective': effective_retention,
            'is_default': retention_is_default,
            'default_value': '0',
            'source': merged['MaxRetentionSec']['source'],
        },
    }


def save_journald_config(
    system_max_use,
    max_retention_sec,
    env=None,
    main_conf_path=MAIN_CONF_PATH,
    dropin_dir=ETC_DROPIN_DIR,
    search_specs=None,
    use_systemd_analyze=True,
):
    """
    校验并保存 SystemMaxUse 与 MaxRetentionSec，后台重启 systemd-journald，
    并返回最新正式生效的配置快照。

    返回: (ok: bool, msg: str, data: dict)
    """
    if env is None:
        env = detect_journald_environment()

    if not env['supported']:
        return False, env['reason'], get_journald_config(env=env)

    ok1, norm_max_use, err1 = normalize_system_max_use(system_max_use)
    if not ok1:
        return False, err1, {}

    ok2, norm_retention, err2 = normalize_max_retention_sec(max_retention_sec)
    if not ok2:
        return False, err2, {}

    updates = {
        'SystemMaxUse': norm_max_use,
        'MaxRetentionSec': norm_retention,
    }

    # 检查 /etc/systemd/journald.conf.d/ 是否存在第三方高优先级覆盖
    has_conflict = (
        _has_third_party_etc_dropin_override('SystemMaxUse', dropin_dir=dropin_dir)
        or _has_third_party_etc_dropin_override('MaxRetentionSec', dropin_dir=dropin_dir)
    )
    managed_dropin_path = os.path.join(dropin_dir, MANAGED_DROPIN_NAME)

    try:
        if has_conflict:
            # 存在第三方 /etc/systemd/journald.conf.d/*.conf 覆盖时，使用高优先级 99-yufeng-clean.conf
            # 注意：在 drop-in 中要覆盖低优先级的值并恢复默认，必须显式写 `Key=`（空值重置）
            dropin_lines = [
                '# Managed by YuFeng Panel disk clean plugin',
                '[Journal]',
                f'SystemMaxUse={norm_max_use}',
                f'MaxRetentionSec={norm_retention}',
            ]
            _write_file_atomic(managed_dropin_path, '\n'.join(dropin_lines) + '\n')
        else:
            # 清理可能残留的托管 drop-in，避免后续再修改 /etc/systemd/journald.conf 时被覆盖
            if os.path.isfile(managed_dropin_path):
                try:
                    os.remove(managed_dropin_path)
                except Exception as _e:
                    _log.debug('[clean] 删除残留 drop-in 失败: %s', _e)

            orig_content = ''
            if os.path.isfile(main_conf_path):
                with open(main_conf_path, 'r', encoding='utf-8', errors='replace') as f:
                    orig_content = f.read()
            new_content = update_journald_conf_content(orig_content, updates)
            _write_file_atomic(main_conf_path, new_content)
    except PermissionError:
        return False, '无权限写入系统日志配置文件，请确认以 root 权限运行面板', {}
    except Exception as e:
        return False, f'写入系统日志配置失败: {str(e)}', {}

    # 后台重启 systemd-journald 使配置正式生效
    systemctl_bin = env.get('systemctl_bin') or shutil.which('systemctl') or 'systemctl'
    rc, _, err = _run_cmd([systemctl_bin, 'restart', 'systemd-journald'], timeout=20)
    if rc != 0:
        detail = err or f'exit code {rc}'
        return False, f'重启 systemd-journald 服务失败: {detail}', {}

    # 稍等服务完成启动并刷新 journal 上限日志，再读取最新生效状态
    time.sleep(0.3)
    refreshed_env = env if env.get('_mock') else detect_journald_environment()
    latest_data = get_journald_config(
        env=refreshed_env,
        search_specs=search_specs,
        use_systemd_analyze=use_systemd_analyze,
    )

    # 追加一条记录到插件运行日志（若 clean_executor 可用）
    try:
        import clean_executor
        now_str = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime())
        max_disp = latest_data['system_max_use']['effective']
        if latest_data['system_max_use']['is_default']:
            max_disp = f"{max_disp} (系统默认)"
        ret_disp = latest_data['max_retention_sec']['effective']
        if latest_data['max_retention_sec']['is_default']:
            ret_disp = '0 (系统默认)'
        log_entry = (
            f"★【{now_str}】 [系统日志配置更新]★\n"
            f"> SystemMaxUse: {max_disp}\n"
            f"> MaxRetentionSec: {ret_disp}\n"
            f"> 服务状态: systemd-journald 已重启生效 ({latest_data['service_active']})\n"
            + "-" * 72
        )
        clean_executor.append_run_log(log_entry)
    except Exception as _e:
        _log.debug('[clean] 记录 journald 配置更新日志失败: %s', _e)

    return True, '系统日志配置已保存并重启 systemd-journald 生效！', latest_data
