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
try:
    import pwd
except ImportError:
    pwd = None
import re
import stat
import time
import shutil
import json
import base64
import tarfile
import zipfile

import core.yf as yf
import thisdb
import logging

_log = logging.getLogger('yf.file')

def uploadSegment(path,name,size,start,dir_mode,file_mode,b64_data,upload_files):
    if not yf.fileNameCheck(name):
        return yf.returnData(False, 'file.py_msg_4472a5')

    # 防路径逃逸与非法文件名
    clean_name = os.path.basename(name.replace('\\', '/')).strip()
    if not clean_name or clean_name != name or '/' in name or '\\' in name or '..' in name:
        return yf.returnData(False, 'file.py_msg_302ba9')

    if path == '/':
        return yf.returnData(False, 'file.py_msg_4d44b7')

    if name.find('./') != -1 or path.find('./') != -1:
        return yf.returnData(False, 'file.py_msg_302ba9')

    abs_path = os.path.abspath(path)
    ok, reason = safePath(abs_path, write=True)
    if not ok:
        return yf.returnData(False, reason)
    target_file = os.path.abspath(os.path.join(abs_path, clean_name))
    if not target_file.startswith(abs_path + os.sep) and target_file != os.path.join(abs_path, clean_name):
        return yf.returnData(False, 'file.py_msg_302ba9')

    if not os.path.exists(abs_path):
        os.makedirs(abs_path, 493)
        if not dir_mode != '' or not file_mode != '':
            setMode(abs_path)

    save_path = os.path.join(abs_path, clean_name + '.' + str(int(size)) + '.upload.tmp')
    d_size = 0
    if os.path.exists(save_path):
        d_size = os.path.getsize(save_path)

    if d_size != int(start):
        return yf.returnData(True, 'size', d_size)

    f = open(save_path, 'ab')
    if b64_data == '1':
        b64_data = base64.b64decode(b64_data)
        f.write(b64_data)
    else:
        for tmp_f in upload_files:
            f.write(tmp_f.read())

    f.close()
    f_size = os.path.getsize(save_path)
    if f_size != int(size):
        return yf.returnData(True, 'size', f_size)

    new_name = os.path.join(path, name)
    if os.path.exists(new_name):
        if new_name.find('.user.ini') != -1:
            yf.safeExecShell(['chattr', '-i', new_name])
        try:
            os.remove(new_name)
        except Exception as _e:
            yf.deleteFile(new_name)

    os.renames(save_path, new_name)

    if dir_mode != '' and dir_mode != '':
        mode_tmp1 = dir_mode.split(',')
        yf.setMode(path, mode_tmp1[0])
        yf.setOwn(path, mode_tmp1[1])
        mode_tmp2 = file_mode.split(',')
        yf.setMode(new_name, mode_tmp2[0])
        yf.setOwn(new_name, mode_tmp2[1])
    else:
        setMode(new_name)

    msg = yf.getInfo('上传文件[{1}] 到 [{2}]成功!', (new_name, path))
    yf.writeLog('文件管理', msg)
    return yf.returnData(True, 'file.py_msg_34da7e', f_size)


def mvFile(sfile, dfile):
    if not checkFileName(dfile):
        return yf.returnData(False, 'file.py_msg_4472a5')
    if not os.path.exists(sfile):
        return yf.returnData(False, 'file.py_msg_e0fb06')

    if not checkDir(sfile):
        return yf.returnData(False, 'FILE_DANGER')

    ok, reason = safePath(sfile)
    if not ok:
        return yf.returnData(False, reason)
    ok, reason = safePath(dfile, write=True)
    if not ok:
        return yf.returnData(False, reason)


    try:
        pass
    except Exception as e:
        raise e

    try:
        shutil.move(sfile, dfile)
        msg = yf.getInfo('移动或重命名文件[{1}]到[{2}]成功!', (sfile, dfile,))
        yf.writeLog('文件管理', msg)
        return yf.returnData(True, 'file.py_msg_fbe5a8')
    except Exception as e:
        return yf.returnData(False, 'utils.py_msg_5647ea', None, str(e))

# ---------------------------------------------------------------------------
# 压缩包成员名校验（Zip Slip：解压写出目标目录之外）
# ---------------------------------------------------------------------------
# unzip/uncompress 走 `unzip` / `tar` / `unrar` / `7z` 解压，参数虽已 shlexQuote
# （命令注入已堵），但压缩包**成员名**由压缩包作者控制 —— 成员名写成 `../x` 或绝对
# 路径，解压即可写到目标目录之外（面板以 root 运行）。故解压前先读成员名校验；
# 读不出成员列表（工具缺失 / 格式不认识 / 输出解析失败）一律拒绝（fail closed）。

#: 成员名里的控制字符（含 NUL）——正常文件名不含，出现即为构造痕迹
_ARCHIVE_CTRL_RE = re.compile(r'[\x00-\x1f\x7f]')
#: Windows 盘符前缀（`C:\x`、`C:x`）。UNC（`\\server\share`）与根相对（`\x`）
#: 经反斜杠归一后分别成为 `//server/share` / `/x`，由「以 `/` 开头」一并拒绝。
_ARCHIVE_DRIVE_RE = re.compile(r'^[A-Za-z]:')
#: `7z l -slt` 的记录分隔线（每条成员记录之前一行；压缩包自身那条记录在首个分隔线之前）
_SEVENZ_RECORD_SEP_RE = re.compile(r'^-{5,}$')

#: 校验失败码 -> 前端提示键。刻意复用已有语言键：全局语言包六语言键集必须一致
#: （scripts/verify_i18n.py::check_global_key_parity），为一个新提示新增 6 份译文
#: 属 i18n/产品决策，不在此顺带做。
_ARCHIVE_REJECT_MSG = {
    'bin_missing': 'file.py_msg_366e5e',   # 压缩命令不存在，请安装!
    'list_failed': 'file.py_msg_f43013',   # 解压失败
}


class _ArchiveListError(Exception):
    """成员列表读不出来（工具缺失 / 格式不认识 / 输出解析失败）：fail closed。"""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _archiveRejectMsg(code):
    """校验失败码 -> 给前端的提示键（未知码统一走 FILE_DANGER）。"""
    return _ARCHIVE_REJECT_MSG.get(code, 'FILE_DANGER')


def _archiveMemberReason(member):
    """单条成员名的静态合法性检查；返回拒绝码，None 表示静态上合法。"""
    if not isinstance(member, str) or not member:
        return 'bad_name'
    if _ARCHIVE_CTRL_RE.search(member):
        return 'control_char'
    norm = member.replace('\\', '/')
    if norm.startswith('/') or _ARCHIVE_DRIVE_RE.match(norm):
        return 'absolute_path'
    parts = [p for p in norm.split('/') if p not in ('', '.')]
    if not parts:
        return 'bad_name'
    if '..' in parts:
        return 'parent_ref'
    return None


def _archiveJoin(base, member):
    """把成员名按 POSIX 语义挂到 base 下（反斜杠、空段与 `.` 段已归一）。"""
    norm = member.replace('\\', '/')
    return os.path.join(base, *[p for p in norm.split('/') if p not in ('', '.')])


def _archivePathInside(path, base):
    """realpath 之后 path 是否仍在 base 之内（防「dest 下某段是软链」逃逸）。"""
    try:
        real_base = os.path.realpath(base)
        real_path = os.path.realpath(path)
    except Exception:
        return False
    if real_path == real_base:
        return True
    return real_path.startswith(real_base.rstrip(os.sep) + os.sep)


def safeArchiveMembers(members, dest, symlink_targets=None):
    """校验压缩包成员名，拒绝任何会写出 `dest` 之外（Zip Slip）的条目。

    返回 `(ok, code)`；ok 为 False 时 code 是拒绝码（`bad_name` / `control_char` /
    `absolute_path` / `parent_ref` / `outside_dest` / `symlink_absolute` /
    `symlink_escape` / `symlink_unknown`）。规则（任一命中即整体拒绝）：

      1. 非字符串 / 空名 / 含 NUL 或控制字符；
      2. 绝对路径、Windows 盘符、UNC（反斜杠按分隔符处理）；
      3. 任一段为 `..` —— 词法拒绝，即使 realpath 后仍在 dest 内（如 `a/../b`）；
      4. realpath 后落在 `dest` 之外（覆盖 dest 自身或其子目录是软链的情形）；
      5. 软链/硬链成员：目标为绝对路径，或解算后落在 `dest` 之外；目标取不到一律拒绝。

    `symlink_targets` 为 {成员名: 链接目标}，zip/tar 能给出该元数据故必传；
    rar/7z 的列表命令不提供可靠的软链元数据，故不传（见调用点注释）。
    """
    if not isinstance(dest, str) or not dest:
        return False, 'bad_dest'
    try:
        base = os.path.realpath(dest)
    except Exception:
        return False, 'bad_dest'
    if not base:
        return False, 'bad_dest'
    links = symlink_targets or {}
    for member in members:
        code = _archiveMemberReason(member)
        if code:
            return False, code
        resolved = _archiveJoin(base, member)
        if not _archivePathInside(resolved, base):
            return False, 'outside_dest'
        if member in links:
            target = links[member]
            if not isinstance(target, str) or not target.strip() \
                    or _ARCHIVE_CTRL_RE.search(target):
                return False, 'symlink_unknown'
            t_norm = target.replace('\\', '/')
            if t_norm.startswith('/') or _ARCHIVE_DRIVE_RE.match(t_norm):
                return False, 'symlink_absolute'
            link_path = _archiveJoin(os.path.dirname(resolved), target)
            if not _archivePathInside(link_path, base):
                return False, 'symlink_escape'
    return True, 'OK'


def parseUnrarBareListing(text):
    """解析 `unrar lb` 输出（裸列表，一行一个成员名）。"""
    out = []
    for line in (text or '').split('\n'):
        name = line.rstrip('\r')
        if name.strip():
            out.append(name)
    return out


def parse7zSltListing(text):
    """解析 `7z l -slt` 输出里的 `Path = ` 成员名。

    输出按 `----------` 分记录：第一条记录是压缩包自身（在首个分隔线之前），跳过。
    看不到任何分隔线说明输出格式不认识 —— 抛 `_ArchiveListError`（fail closed），
    否则会把「解析不到成员」误当成「没有成员」而放行。
    """
    out = []
    saw_sep = False
    for line in (text or '').split('\n'):
        line = line.rstrip('\r')
        if _SEVENZ_RECORD_SEP_RE.match(line.strip()):
            saw_sep = True
            continue
        if not saw_sep:
            continue
        if line.startswith('Path = '):
            out.append(line[len('Path = '):])
    if not saw_sep:
        raise _ArchiveListError('list_failed')
    return out


def _zipArchiveEntries(sfile):
    """zip 成员名与软链目标（zip 的软链由 Unix 外部属性位标记，内容是目标路径）。"""
    members = []
    links = {}
    with zipfile.ZipFile(sfile) as zf:
        for info in zf.infolist():
            members.append(info.filename)
            if stat.S_ISLNK((info.external_attr >> 16) & 0xFFFF):
                if info.file_size > 4096:
                    # 软链内容就是目标路径，不可能这么长 -> 不可信（也不为此吃内存）
                    links[info.filename] = None
                    continue
                try:
                    links[info.filename] = zf.read(info).decode('utf-8', 'replace')
                except Exception:
                    # 目标读不出来就无法判断指向 -> 用 None 让校验侧拒绝
                    links[info.filename] = None
    return members, links


def _tarArchiveEntries(sfile):
    """tar（含 .tar.gz/.tar.xz/.tar.bz2）成员名与软链/硬链目标。"""
    members = []
    links = {}
    with tarfile.open(sfile, 'r:*') as tf:
        for m in tf.getmembers():
            members.append(m.name)
            if m.issym() or m.islnk():
                links[m.name] = m.linkname
    return members, links


def _rarArchiveEntries(sfile):
    """rar 成员名（`unrar lb` 裸列表）。

    无标准库可读 rar，只能靠列表命令；`unrar` 缺失或返回非 0 一律拒绝。
    残留风险：`unrar lb` 不给出软链元数据，故软链成员按普通成员名校验
    （成员名本身仍受全部静态规则约束）。
    """
    if not yf.checkBinExist('unrar'):
        raise _ArchiveListError('bin_missing')
    if os.path.basename(sfile).startswith('-'):
        # 列表命令把 `-` 开头的参数当开关，无法可靠传参 -> 拒绝
        raise _ArchiveListError('bad_name')
    rc, out, _err = yf.execShellRc(['unrar', 'lb', sfile], shell=False)
    if rc != 0:
        raise _ArchiveListError('list_failed')
    return parseUnrarBareListing(out), {}


def _7zArchiveEntries(sfile):
    """7z 成员名（`7z l -slt` 的 `Path = ` 记录）。7z 缺失或返回非 0 一律拒绝。

    残留风险同 `_rarArchiveEntries`：-slt 输出不解析软链元数据。
    """
    if not yf.checkBinExist('7z'):
        raise _ArchiveListError('bin_missing')
    rc, out, _err = yf.execShellRc(['7z', 'l', '-slt', '--', sfile], shell=False)
    if rc != 0:
        raise _ArchiveListError('list_failed')
    return parse7zSltListing(out), {}


def _gzOutputEntries(sfile):
    """gz 是单文件：落盘名固定为去掉 `.gz` 的 basename（gunzip -k 就地落盘）。

    按 basename 校验，配合调用点传入的「压缩包所在目录」作为 dest 确认不越界。
    """
    if not sfile.endswith('.gz'):
        raise _ArchiveListError('bad_name')
    out_name = os.path.basename(sfile)[:-len('.gz')]
    if not out_name:
        raise _ArchiveListError('bad_name')
    return [out_name], {}


def safeArchiveCheck(sfile, dest, kind):
    """按归档类型读取成员名并校验；返回 (ok, code)。

    kind: `zip` / `tar`（tar.gz、tar.xz、tar.bz2）/ `gz` / `rar` / `7z`。
    校验只发生在解压之前，故读列表失败必须拒绝（fail closed）——
    放行等于把「无法校验」当成「没有风险」。
    """
    try:
        if kind == 'zip':
            members, links = _zipArchiveEntries(sfile)
        elif kind == 'tar':
            members, links = _tarArchiveEntries(sfile)
        elif kind == 'rar':
            members, links = _rarArchiveEntries(sfile)
        elif kind == '7z':
            members, links = _7zArchiveEntries(sfile)
        elif kind == 'gz':
            members, links = _gzOutputEntries(sfile)
        else:
            return False, 'unknown_kind'
    except _ArchiveListError as e:
        _log.warning('文件解压：成员列表读取失败(%s/%s)：%s', kind, sfile, e.code)
        return False, e.code
    except Exception as e:
        _log.warning('文件解压：成员列表读取异常(%s/%s)：%s', kind, sfile, e)
        return False, 'list_failed'

    ok, code = safeArchiveMembers(members, dest, links)
    if not ok:
        _log.warning('文件解压：拒绝越界成员(%s/%s)：%s', kind, sfile, code)
    return ok, code


def unzip(sfile, dfile, stype, path):
    if dfile == '' or dfile == '/':
        return yf.returnData(False, 'file.py_msg_960516')

    ok, reason = safePath(dfile, write=True)
    if not ok:
        return yf.returnData(False, reason)
    ok, reason = safePath(sfile)
    if not ok:
        return yf.returnData(False, reason)
    if ',' in sfile:
        for _sf_check in [sf for sf in sfile.split(',') if sf]:
            ok, reason = safePath(_sf_check)
            if not ok:
                return yf.returnData(False, reason)

    if ',' not in sfile and not os.path.exists(sfile):
        return yf.returnData(False, 'file.py_msg_e0fb06')

    try:
        tmps = yf.getPanelDir() + '/logs/panel_exec.log'
        q_path = yf.shlexQuote(path)
        q_dfile = yf.shlexQuote(dfile)
        q_tmps = yf.shlexQuote(tmps)
        if stype == 'zip':
            ok, code = safeArchiveCheck(sfile, dfile, 'zip')
            if not ok:
                return yf.returnData(False, _archiveRejectMsg(code))
            q_sfile = yf.shlexQuote(sfile)
            yf.execShell("cd " + q_path + " && unzip -o -d " + q_dfile + " -- " + q_sfile + " > " + q_tmps + " 2>&1 &")
        else:
            # sfile 可为逗号分隔的多个 tar 包：逐个校验成员名，任一越界即整体拒绝
            for _sf in [sf for sf in sfile.split(',') if sf]:
                ok, code = safeArchiveCheck(_sf, dfile, 'tar')
                if not ok:
                    return yf.returnData(False, _archiveRejectMsg(code))
            sfiles = ' '.join(yf.shlexQuote(sf if sf.startswith('/') else ('./' + sf if sf.startswith('-') else sf)) for sf in sfile.split(',') if sf)
            yf.execShell("cd " + q_path + " && tar -zxvf " + sfiles + " -C " + q_dfile + " > " + q_tmps + " 2>&1 &")

        if os.path.exists(dfile):
            if dfile.startswith("/www/wwwroot"):
                setFileAccept(dfile)
        yf.writeLog("文件管理", '文件[{1}]解压[{2}]成功!', (sfile, dfile))
        return yf.returnData(True, 'file.py_msg_f0f920')
    except Exception as _e:
        return yf.returnData(False, 'file.py_msg_f43013')

def uncompress(sfile, dfile, path):
    if dfile == '' or dfile == '/':
        return yf.returnData(False, 'file.py_msg_960516')

    ok, reason = safePath(dfile, write=True)
    if not ok:
        return yf.returnData(False, reason)
    ok, reason = safePath(sfile)
    if not ok:
        return yf.returnData(False, reason)

    if not os.path.exists(sfile):
        return yf.returnData(False, 'file.py_msg_e0fb06')

    filename = os.path.basename(sfile)
    extension = os.path.splitext(filename)[-1]
    extension = extension.strip('.')

    tar_gz = 'tar.gz'
    tar_gz_len = len(tar_gz)
    suffix_gz = sfile[-tar_gz_len:]
    if suffix_gz == tar_gz:
        extension = suffix_gz

    if not extension in ['tar.gz', 'gz', 'zip', 'rar', '7z', 'xz','bz2']:
        return yf.returnData(False, 'file.py_msg_067d29')

    if extension == 'rar' and not yf.checkBinExist('rar'):
        return yf.returnData(False, 'file.py_msg_366e5e')
    if extension == '7z' and not yf.checkBinExist('7z'):
        return yf.returnData(False, 'file.py_msg_a8d259')

    q_path = yf.shlexQuote(path)
    q_dfile = yf.shlexQuote(dfile)
    q_sfile = yf.shlexQuote(sfile)
    q_tmps = yf.shlexQuote(yf.getPanelDir() + '/logs/panel_exec.log')
    cmd = "cd " + q_path + " "
    try:
        if extension == 'zip':
            ok, code = safeArchiveCheck(sfile, dfile, 'zip')
            if not ok:
                return yf.returnData(False, _archiveRejectMsg(code))
            cmd += "&& unzip -o -d " + q_dfile + " -- " + q_sfile + " > " + q_tmps + " 2>&1 &"
            yf.execShell(cmd)
        elif extension == 'tar.gz':
            ok, code = safeArchiveCheck(sfile, dfile, 'tar')
            if not ok:
                return yf.returnData(False, _archiveRejectMsg(code))
            cmd += "&& tar -zxvf " + q_sfile + " -C " + q_dfile + " > " + q_tmps + " 2>&1 &"
            yf.execShell(cmd)
        elif extension == 'gz':
            # gunzip -k 就地落盘（写到压缩包同目录），故校验基准是压缩包所在目录
            ok, code = safeArchiveCheck(sfile, os.path.dirname(sfile), 'gz')
            if not ok:
                return yf.returnData(False, _archiveRejectMsg(code))
            cmd += "&& gunzip -k -- " + q_sfile + " > " + q_tmps + " 2>&1 &"
            yf.execShell(cmd)
        elif extension == 'rar':
            ok, code = safeArchiveCheck(sfile, dfile, 'rar')
            if not ok:
                return yf.returnData(False, _archiveRejectMsg(code))
            cmd += "&& unrar x -- " + q_sfile + " " + q_dfile + " > " + q_tmps + " 2>&1 &"
            yf.execShell(cmd)
        elif extension == '7z':
            ok, code = safeArchiveCheck(sfile, dfile, '7z')
            if not ok:
                return yf.returnData(False, _archiveRejectMsg(code))
            cmd += "&& 7z x -snl -- " + q_sfile + " -r -o" + q_dfile + " > " + q_tmps + " 2>&1 &"
            yf.execShell(cmd)
        elif extension == 'xz':
            ok, code = safeArchiveCheck(sfile, dfile, 'tar')
            if not ok:
                return yf.returnData(False, _archiveRejectMsg(code))
            cmd += "&& tar -Jxvf " + q_sfile + " -C " + q_dfile + " > " + q_tmps + " 2>&1 &"
            yf.execShell(cmd)
        elif extension == 'bz2':
            ok, code = safeArchiveCheck(sfile, dfile, 'tar')
            if not ok:
                return yf.returnData(False, _archiveRejectMsg(code))
            cmd += "&& tar -xjvf " + q_sfile + " -C " + q_dfile + " > " + q_tmps + " 2>&1 &"
            yf.execShell(cmd)

        if os.path.exists(dfile):
            if dfile.startswith("/www/wwwroot"):
                setFileAccept(dfile)
        yf.writeLog("文件管理", '文件[{1}]解压[{2}]成功!', (sfile, dfile,))
        return yf.returnData(True, 'file.py_msg_f0f920')
    except Exception as e:
        return yf.returnData(False, 'utils.py_msg_0443ac', None, str(e))

def setBatchData(path, stype, access, user, data):
    from admin import session
    if stype == '1' or stype == '2':
        session['selected'] = {
            'path': path,
            'type': stype,
            'access': access,
            'user': user,
            'data': data
        }
        return yf.returnData(True, 'file.py_msg_00c89e')
    elif stype == '3':
        for key in json.loads(data):
            try:
                filename = path + '/' + key
                ok, reason = safePath(filename, write=True)
                if not ok:
                    return yf.returnData(False, reason)
                if not checkDir(filename):
                    return yf.returnData(False, 'FILE_DANGER')
                
                # 使用原生 Python 操作替换 os.system，显式跳过符号链接防跨目录改权
                mode = int(access, 8)
                for root, dirs, files in os.walk(filename, followlinks=False):
                    for d in dirs:
                        p = os.path.join(root, d)
                        if not os.path.islink(p):
                            os.chmod(p, mode)
                            shutil.chown(p, user, user)
                    for f in files:
                        p = os.path.join(root, f)
                        if not os.path.islink(p):
                            os.chmod(p, mode)
                            shutil.chown(p, user, user)
                if not os.path.islink(filename):
                    os.chmod(filename, mode)
                    shutil.chown(filename, user, user)
            except Exception as _e:
                continue
        yf.writeLog('文件管理', '批量设置权限成功!')
        return yf.returnData(True, 'file.py_msg_fcc159')
    else:
        recycle_bin = thisdb.getOption('recycle_bin')
        is_recycle = False
        if recycle_bin == 'open':
            is_recycle = True
        data = json.loads(data)
        l = len(data)
        i = 0
        failed_files = []
        for key in data:
            try:
                filename = path + '/' + key
                topath = filename
                if not os.path.exists(filename):
                    continue

                ok, reason = safePath(filename, write=True)
                if not ok:
                    return yf.returnData(False, reason)

                i += 1
                yf.writeSpeed(key, i, l)
                if os.path.isdir(filename):
                    if not checkDir(filename):
                        return yf.returnData(False, 'file.py_msg_27af9b')
                    if is_recycle:
                        if not mvRecycleBin(topath):
                            failed_files.append(filename)
                    else:
                        shutil.rmtree(filename)
                        if os.path.exists(filename):
                            failed_files.append(filename)
                else:
                    if key == '.user.ini':
                        try:
                            import subprocess
                            subprocess.run(['chattr', '-i', filename], timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        except Exception as _e:
                            _log.debug('[file] chattr -i 解锁失败: %s', _e)
                    if is_recycle:
                        if not mvRecycleBin(topath):
                            failed_files.append(filename)
                    else:
                        os.remove(filename)
                        if os.path.exists(filename):
                            failed_files.append(filename)
            except Exception as _e:
                failed_files.append(filename)
                continue
            yf.writeSpeed(None, 0, 0)
            
        if failed_files:
            occ = getOccupyingProcess(failed_files[0])
            msg = '部分文件/目录删除失败，例如: ' + failed_files[0].split('/')[-1]
            if occ:
                msg += '，' + occ
            return yf.returnData(False, msg)
            
        yf.writeLog('文件管理', '批量删除成功!')
        return yf.returnData(True, 'file.py_msg_856956')

def batchPaste(path, stype):
    from admin import session
    ok, reason = safePath(path, write=True)
    if not ok:
        return yf.returnData(False, reason)
    i = 0
    myfiles = json.loads(session['selected']['data'])
    l = len(myfiles)
    if stype == '1':
        for key in myfiles:
            i += 1
            yf.writeSpeed(key, i, l)
            try:

                sfile = session['selected'][
                    'path'] + '/' + key
                dfile = path + '/' + key

                ok, reason = safePath(sfile)
                if not ok:
                    continue
                ok, reason = safePath(dfile, write=True)
                if not ok:
                    continue

                if os.path.isdir(sfile):
                    shutil.copytree(sfile, dfile)
                else:
                    shutil.copyfile(sfile, dfile)
                stat = os.stat(sfile)
                os.chown(dfile, stat.st_uid, stat.st_gid)
            except Exception as _e:
                continue
        msg = yf.getInfo('从[{1}]批量复制到[{2}]成功',(session['selected']['path'], path,))
        yf.writeLog('文件管理', msg)
    else:
        for key in myfiles:
            try:
                i += 1
                yf.writeSpeed(key, i, l)

                sfile = session['selected'][
                    'path'] + '/' + key
                dfile = path + '/' + key

                ok, reason = safePath(sfile)
                if not ok:
                    continue
                ok, reason = safePath(dfile, write=True)
                if not ok:
                    continue

                shutil.move(sfile, dfile)
            except Exception as _e:
                continue
        msg = yf.getInfo('从[{1}]批量移动到[{2}]成功',(session['selected']['path'], path,))
        yf.writeLog('文件管理', msg)
    yf.writeSpeed(None, 0, 0)
    errorCount = len(myfiles) - i
    del(session['selected'])
    msg = yf.getInfo('批量操作成功[{1}],失败[{2}]', (str(i), str(errorCount)))
    return yf.returnData(True, msg)


def zip(sfile, dfile, stype, path):
    ok, reason = safePath(dfile, write=True)
    if not ok:
        return yf.returnData(False, reason)
    ok, reason = safePath(path, write=True)
    if not ok:
        return yf.returnData(False, reason)
    # 被压缩对象同样要过安全校验：否则可用 /etc/shadow 当 sfile 把任意文件压进可下载的归档
    for sf in sfile.split(','):
        if not sf:
            continue
        ok, reason = safePath(sf)
        if not ok:
            return yf.returnData(False, reason)
    tmps = yf.getPanelDir() + '/logs/panel_exec.log'
    q_path = yf.shlexQuote(path)
    q_dfile = yf.shlexQuote(dfile)
    q_tmps = yf.shlexQuote(tmps)
    if sfile.find(',') == -1:
        safe_sf = ('./' + sfile) if sfile.startswith('-') else sfile
        q_sfile = yf.shlexQuote(safe_sf)
        if stype == 'zip':
            yf.execShell("cd " + q_path + " && zip " + q_dfile + " -r -- " + q_sfile + " > " + q_tmps + " 2>&1", timeout=yf.EXEC_ARCHIVE_TIMEOUT)
        elif stype == '7z':
            if not yf.checkBinExist('7z'):
                return yf.returnData(False, 'file.py_msg_c2cd54')
            yf.execShell("cd " + q_path + " && 7z a " + q_dfile + " -r -- " + q_sfile + " > " + q_tmps + " 2>&1", timeout=yf.EXEC_ARCHIVE_TIMEOUT)
        elif stype == 'tar_gz':
            yf.execShell("cd " + q_path + " && tar -zcvf " + q_dfile + " -- " + q_sfile + " > " + q_tmps + " 2>&1", timeout=yf.EXEC_ARCHIVE_TIMEOUT)
        elif stype == 'xz':
            cmd = "cd " + q_path + " && tar -cJf " + q_dfile + " -- " + q_sfile + " > " + q_tmps + " 2>&1"
            yf.execShell(cmd, timeout=yf.EXEC_ARCHIVE_TIMEOUT)
        elif stype == 'rar':
            if not yf.checkBinExist('rar'):
                return yf.returnData(False, 'file.py_msg_4ba9f0')
            yf.execShell("cd " + q_path + " && rar a " + q_dfile + " -- " + q_sfile + " > " + q_tmps + " 2>&1", timeout=yf.EXEC_ARCHIVE_TIMEOUT)
        elif stype == 'bz2':
            yf.execShell("cd " + q_path + " && tar -cjvf " + q_dfile + " -- " + q_sfile + " > " + q_tmps + " 2>&1", timeout=yf.EXEC_ARCHIVE_TIMEOUT)
        else:
            return yf.returnData(False, 'file.py_msg_05b0c9')
        yf.writeLog("文件管理", '文件[{1}]压缩[{2}]成功!', (sfile, dfile))
    else:
        sfiles = []
        for sf in sfile.split(','):
            if not sf:
                continue
            if not os.path.exists(sf):
                return yf.returnData(False, 'file.py_msg_e0fb06')
            rel = sf.replace(path + '/', '')
            if rel.startswith('-'):
                rel = './' + rel
            sfiles.append(yf.shlexQuote(rel))
        sfiles_str = ' '.join(sfiles)

        if stype == 'zip':
            yf.execShell("cd " + q_path + " && zip " + q_dfile + " -r -- " + sfiles_str + " > " + q_tmps + " 2>&1", timeout=yf.EXEC_ARCHIVE_TIMEOUT)
        elif stype == '7z':
            if not yf.checkBinExist('7z'):
                return yf.returnData(False, 'file.py_msg_c2cd54')
            yf.execShell("cd " + q_path + " && 7z a " + q_dfile + " -r -- " + sfiles_str + " > " + q_tmps + " 2>&1", timeout=yf.EXEC_ARCHIVE_TIMEOUT)
        elif stype == 'tar_gz':
            yf.execShell("cd " + q_path + " && tar -zcvf " + q_dfile + " -- " + sfiles_str + " > " + q_tmps + " 2>&1", timeout=yf.EXEC_ARCHIVE_TIMEOUT)
        elif stype == 'xz':
            yf.execShell("cd " + q_path + " && tar -cJf " + q_dfile + " -- " + sfiles_str + " > " + q_tmps + " 2>&1", timeout=yf.EXEC_ARCHIVE_TIMEOUT)
        elif stype == 'rar':
            if not yf.checkBinExist('rar'):
                return yf.returnData(False, 'file.py_msg_4ba9f0')
            yf.execShell("cd " + q_path + " && rar a " + q_dfile + " -- " + sfiles_str + " > " + q_tmps + " 2>&1", timeout=yf.EXEC_ARCHIVE_TIMEOUT)
        else:
            return yf.returnData(False, 'file.py_msg_05b0c9')
        yf.writeLog("文件管理", '文件[{1}]压缩[{2}]成功!', (sfile, dfile))

    if os.path.exists(dfile):
        setFileAccept(dfile)
    return yf.returnData(True, 'file.py_msg_f0f920')

def getAccess(filename):
    data = {}
    try:
        stat = os.stat(filename)
        data['chmod'] = str(oct(stat.st_mode)[-3:])
        data['chown'] = pwd.getpwuid(stat.st_uid).pw_name
    except Exception as _e:
        data['chmod'] = 755
        data['chown'] = 'www'
    return data

def copyDir(src_file, dst_file):
    if not os.path.exists(src_file):
        return yf.returnData(False, 'file.py_msg_639dba')

    if os.path.exists(dst_file):
        return yf.returnData(False, 'file.py_msg_db3560')

    try:
        shutil.copytree(src_file, dst_file)
        stat = os.stat(src_file)
        os.chown(dst_file, stat.st_uid, stat.st_gid)
        msg = yf.getInfo('复制目录[{1}]到[{2}]成功!', (src_file, dst_file))
        yf.writeLog('文件管理', msg)
        return yf.returnData(True, 'file.py_msg_9b0c62')
    except Exception as _e:
        return yf.returnData(False, 'file.py_msg_175fe9')

def copyFile(src_file, dst_file):
    if src_file == dst_file:
        return yf.returnJson(False, 'file.py_msg_58a046')

    ok, reason = safePath(src_file)
    if not ok:
        return yf.returnJson(False, reason)
    ok, reason = safePath(dst_file, write=True)
    if not ok:
        return yf.returnJson(False, reason)

    if not os.path.exists(src_file):
        return yf.returnJson(False, 'file.py_msg_e0fb06')

    if os.path.isdir(src_file):
        return copyDir(src_file, dst_file)

    try:
        shutil.copyfile(src_file, dst_file)
        msg = yf.getInfo('复制文件[{1}]到[{2}]成功!', (src_file, dst_file,))
        yf.writeLog('文件管理', msg)
        stat = os.stat(src_file)
        os.chown(dst_file, stat.st_uid, stat.st_gid)
        return yf.returnData(True, 'file.py_msg_e79b89')
    except Exception as _e:
        return yf.returnData(False, 'file.py_msg_72a3a6')

def setFileAccept(filename):
    try:
        import pwd as _pwd
    except ImportError:
        return
    try:
        if not os.path.exists(filename):
            return
        if yf.getOs() == 'darwin':
            user = yf.execShell("who | sed -n '2, 1p' |awk '{print $1}'")[0].strip() or 'www'
            auth_user = user
            auth_group = 'staff'
        else:
            auth_user = 'www'
            auth_group = 'www'
        try:
            uid = _pwd.getpwnam(auth_user).pw_uid
            gid = _pwd.getpwnam(auth_group).pw_gid
        except Exception:
            try:
                uid = _pwd.getpwnam('www').pw_uid
                gid = _pwd.getpwnam('www').pw_gid
            except Exception:
                uid = gid = 0
        for root, dirs, files in os.walk(filename, followlinks=False):
            for d in dirs:
                p = os.path.join(root, d)
                if os.path.islink(p):
                    continue
                try:
                    os.chown(p, uid, gid)
                    os.chmod(p, 0o755)
                except Exception as _e:
                    _log.debug('[file] 递归设置目录属主/权限失败: %s', _e)
            for f in files:
                p = os.path.join(root, f)
                if os.path.islink(p):
                    continue
                try:
                    os.chown(p, uid, gid)
                    os.chmod(p, 0o755)
                except Exception as _e:
                    _log.debug('[file] 递归设置文件属主/权限失败: %s', _e)
        if not os.path.islink(filename):
            try:
                os.chown(filename, uid, gid)
                os.chmod(filename, 0o755)
            except Exception as _e:
                _log.debug('[file] 设置属主/权限失败: %s -> %s', filename, _e)
    except Exception as _e:
        _log.debug('[file] 遍历路径设置属主/权限失败: %s', _e)

def createFile(file_path):
    try:
        ok, reason = safePath(file_path, write=True)
        if not ok:
            return yf.returnData(False, reason)
        if not checkFileName(file_path):
            return yf.returnData(False, 'file.py_msg_4472a5')
        if os.path.exists(file_path):
            return yf.returnData(False, 'file.py_msg_2311cd')
        _path = os.path.dirname(file_path)
        if not os.path.exists(_path):
            os.makedirs(_path)
        open(file_path, 'w+').close()
        setFileAccept(file_path)
        msg = yf.getInfo('创建文件[{1}]成功!', (file_path,))
        yf.writeLog('文件管理', msg)
        return yf.returnData(True, 'file.py_msg_673293')
    except Exception as e:
        return yf.returnData(False, 'utils.py_msg_f22f69', None, str(e))

def createDir(path):
    try:
        ok, reason = safePath(path, write=True)
        if not ok:
            return yf.returnData(False, reason)
        if not checkFileName(path):
            return yf.returnData(False, 'file.py_msg_e89037')
        if os.path.exists(path):
            return yf.returnData(False, 'file.py_msg_db3560')
        os.makedirs(path)
        setFileAccept(path)
        msg = yf.getInfo('创建目录[{1}]成功!', (path,))
        yf.writeLog('文件管理', msg)
        return yf.returnData(True, 'file.py_msg_f50f32')
    except Exception as e:
        yf.writeFileLog(str(e))
        return yf.returnData(False, 'file.py_msg_7c6668')

# 检查敏感目录
def checkDir(path):
    path = path.replace('//', '/')
    if path[-1:] == '/':
        path = path[:-1]

    sense_dir = ('',
        '/',
        '/*',
        '/www',
        '/root',
        '/boot',
        '/bin',
        '/etc',
        '/home',
        '/dev',
        '/sbin',
        '/var',
        '/usr',
        '/tmp',
        '/sys',
        '/proc',
        '/media',
        '/mnt',
        '/opt',
        '/lib',
        '/srv',
        '/selinux',
        '/www/server',
        yf.getRootDir())
    return not path in sense_dir


# ---------------------------------------------------------------------------
# 路径校验策略（**用户 2026-10-28 明确要求**：文件管理不要拦截，所有目录都允许访问）
#
# 背景：面包屑点 `/www` 或 `/www/server` 会弹「请不要花样作死」（safePath 拒），
# 用户裁定「不要拦截，所有目录都允许用户访问」。因此 `safePath()` 只保留
# **输入本身不合法**的拦截（空/非字符串/NUL/无法规范化），不再按目录黑名单拒绝。
#
# 由此主动放弃的防护（记录在案：不要再当成 bug 回滚）：
#   * 不再拒 `/etc/passwd`、`/root/.ssh/*` 等敏感文件；
#   * 不再拒面板自身的 `data/ keys/ ssl/ web/core/` 等目录（文件管理器可改写）；
#   * 写/删/下载不再拒数据库目录（`/www/server/mysql` 等）。
#   理由：面板以 root 运行、文件管理就是给运维用的；同类面板（BT）也允许浏览这些目录。
#
# 仍然保留的**独立**防护（不依赖本函数，别一起删）：
#   * 回收站条目必须落在回收站目录内（`_recycleBinEntry`）；
#   * 解压/打包的 archive-slip 校验（`_safeMembers`/成员路径检查）；
#   * 上传文件名的分隔符清洗（`upload_file` / `uploadSegment`）；
#   * 面板 URL 安全入口、CSRF、登录态。
#
# 想重新收紧时：把 `ALLOW_ALL_PATHS` 置 False（下面的黑名单常量与判定逻辑原样保留）。
# ---------------------------------------------------------------------------
ALLOW_ALL_PATHS = True

# 敏感系统路径黑名单：不允许通过文件管理器读写/删除
# （仅在 ALLOW_ALL_PATHS = False 时生效；保留是为了可逆）
_SENSITIVE_PATHS = (
    '/etc/passwd', '/etc/shadow', '/etc/gshadow', '/etc/sudoers',
    '/etc/sudoers.d', '/etc/ssh', '/etc/pam.d', '/etc/ld.so.preload',
    '/etc/ld.so.conf.d', '/etc/crontab', '/etc/cron.d', '/etc/cron.daily',
    '/etc/cron.hourly', '/etc/cron.weekly', '/etc/cron.monthly',
    '/var/spool/cron', '/root/.ssh', '/root/.gnupg',
    '/etc/systemd/system', '/lib/systemd/system', '/usr/lib/systemd/system',
)

# 只允许“精确命中”的系统根目录（不封其子目录，保留 /www/wwwroot 等正常运维）
_SENSITIVE_EXACT = {
    '/', '/etc', '/root', '/boot', '/bin', '/sbin', '/lib', '/lib64',
    '/usr', '/sys', '/proc', '/dev', '/var', '/opt', '/srv', '/media',
    '/mnt', '/www', '/www/server',
}

# 数据库与面板自身的关键数据目录：**写/删/下载落盘**（safePath(write=True)）一律拒绝。
# 刻意只封这些具体子目录，而不是整个 /www/server —— 后者会连 /www/server/php、
# /www/server/nginx 等正常运维路径一起封死，破坏插件/环境目录管理。
# 读操作不在此列（浏览目录内容仍放行），所以只对写/删/下载生效。
_SENSITIVE_DATA_PREFIXES = (
    '/www/server/data', '/www/server/mysql', '/www/server/mariadb',
    '/www/server/redis', '/www/server/valkey', '/www/server/pgsql',
    '/www/server/postgresql', '/www/server/panel', '/www/server/yufeng_panel',
)

# 面板自身关键资产（相对面板根目录），防止文件管理器被用作自我提权/自毁
_PANEL_SENSITIVE_REL = (
    '/data/', '/ssl/', '/web/admin/', '/web/core/', '/bin/', '/scripts/',
)


def _posix_norm(path):
    """把路径统一成 POSIX 风格并做词法规范化（兼容 Windows 测试环境）。"""
    import posixpath
    p = str(path).replace('\\', '/')
    norm = posixpath.normpath(p)
    # 去掉 Windows 盘符前缀（F:/etc/passwd -> /etc/passwd）
    if len(norm) >= 2 and norm[1] == ':':
        norm = norm[2:] if len(norm) > 2 else '/'
    return norm or '/'


def safePath(path, write=False):
    """文件管理器路径校验。返回 (ok, reason)。

    **策略口径（2026-10-28，用户裁定）**：文件管理不拦截任何目录 —— 只要输入
    本身合法就放行（见 `ALLOW_ALL_PATHS` 上方的长注释）。这里只保留两类真·非法输入：

    1. 空 / 非字符串 / 含 NUL：拼进 shell / 文件 API 会抛异常或截断；
    2. 无法做 POSIX 词法规范化（例如 bytes、异常路径对象）。

    `write` 参数保留只为兼容 39 处调用点，当前不再影响结果。

    想重新收紧时：把 `ALLOW_ALL_PATHS` 置 False，下面的黑名单判定原样恢复。
    """
    if not path or not isinstance(path, str) or '\x00' in path:
        return False, 'FILE_DANGER'
    try:
        _posix_norm(path)
    except Exception:
        return False, 'FILE_DANGER'

    if ALLOW_ALL_PATHS:
        return True, 'OK'

    lexical = _posix_norm(path)
    if lexical in ('', '/', '.', '..'):
        return False, 'FILE_DANGER'

    abs_path = os.path.abspath(os.path.normpath(path))
    try:
        real_path = os.path.realpath(abs_path)
    except Exception:
        real_path = abs_path

    targets = {lexical, _posix_norm(abs_path), _posix_norm(real_path)}

    for target in targets:
        low = target.rstrip('/') or '/'
        if low in _SENSITIVE_EXACT:
            return False, 'FILE_DANGER'
        for blocked in _SENSITIVE_PATHS:
            if low == blocked or low.startswith(blocked + '/'):
                return False, 'FILE_DANGER'

    try:
        panel_dir = _posix_norm(os.path.realpath(yf.getPanelDir())).rstrip('/')
    except Exception:
        panel_dir = ''
    if panel_dir and panel_dir != '/':
        for target in targets:
            if target == panel_dir or target.startswith(panel_dir + '/'):
                rel = target[len(panel_dir):] or '/'
                for blocked_rel in _PANEL_SENSITIVE_REL:
                    if rel == blocked_rel.rstrip('/') or rel.startswith(blocked_rel):
                        return False, 'FILE_DANGER'

    # 写/删/下载落盘：数据库与面板关键数据目录整体拒绝（前缀命中）。
    # 读操作不封，避免把插件目录管理等正常浏览一并挡掉。
    if write:
        for target in targets:
            low = target.rstrip('/') or '/'
            for blocked in _SENSITIVE_DATA_PREFIXES:
                if low == blocked or low.startswith(blocked + '/'):
                    return False, 'FILE_SENSITIVE_DIR'

    return True, 'OK'


def getFileBody(path):
    ok, reason = safePath(path)
    if not ok:
        return yf.returnData(False, reason)
    if not os.path.exists(path):
        return yf.returnData(False, 'file.py_msg_d9523e', (path,))

    if os.path.getsize(path) > 2097152:
        return yf.returnData(False, 'file.py_msg_b50947')

    if os.path.isdir(path):
        return yf.returnData(False, 'file.py_msg_92c109')

    fp = open(path, 'rb')
    data = {}
    data['status'] = True
    if fp:
        srcBody = fp.read()
        fp.close()

        # 探测二进制文件：检测是否含有空字节 NUL，避免二进制乱码及误写破坏
        if b'\x00' in srcBody:
            return yf.returnData(False, 'file.py_msg_binary')

        encoding_list = ['utf-8', 'GBK', 'BIG5']
        for el in encoding_list:
            try:
                data['encoding'] = el
                data['data'] = srcBody.decode(data['encoding'])
                break
            except Exception as ex:
                if el == 'BIG5':
                    return yf.returnData(False, 'utils.py_msg_f48da9', None, str(ex))
    else:
        return yf.returnData(False, 'file.py_msg_aaad51')
    return yf.returnData(True, 'OK', data)

def saveBody(path, data, encoding):
    ok, reason = safePath(path, write=True)
    if not ok:
        return yf.returnData(False, reason)
    if not os.path.exists(path):
        return yf.returnData(False, 'file.py_msg_d9523e')
    try:
        if encoding == 'ascii':
            encoding = 'utf-8'

        data = data.encode(encoding, errors='ignore').decode(encoding)
        fp = open(path, 'w+', encoding=encoding)
        fp.write(data)
        fp.close()

        if path.find("web_conf") > 0:
            yf.restartWeb()
        yf.writeLog('文件管理', '文件[{1}]保存成功', (path,))
        return yf.returnData(True, 'file.py_msg_24c6ab')
    except Exception as ex:
        return yf.returnData(False, 'utils.py_msg_35752c', None, str(ex))


def sortFileList(path, ftype = 'mtime', sort = 'desc'):
    flist = os.listdir(path)
    
    def safe_mtime(f):
        try: return os.lstat(os.path.join(path, f)).st_mtime
        except Exception as _e: return 0
        
    def safe_size(f):
        try: return os.lstat(os.path.join(path, f)).st_size
        except Exception as _e: return 0

    if ftype == 'mtime':
        if sort == 'desc':
            flist = sorted(flist, key=safe_mtime, reverse=True)
        if sort == 'asc':
            flist = sorted(flist, key=safe_mtime, reverse=False)

    if ftype == 'size':
        if sort == 'desc':
            flist = sorted(flist, key=safe_size, reverse=True)
        if sort == 'asc':
            flist = sorted(flist, key=safe_size, reverse=False)

    if ftype == 'fname':
        if sort == 'desc':
            flist = sorted(flist, key=lambda f: os.path.join(path,f), reverse=True)
        if sort == 'asc':
            flist = sorted(flist, key=lambda f: os.path.join(path,f), reverse=False)
    return flist

def sortAllFileList(path, ftype = 'mtime', sort = 'desc', search = '', limit = 3000, max_depth = 3):
    count = 0
    flist = []
    base_depth = path.rstrip(os.sep).count(os.sep)
    for d_list in os.walk(path, topdown=True, followlinks=False):
        cur_depth = d_list[0].rstrip(os.sep).count(os.sep) - base_depth
        if cur_depth > max_depth:
            d_list[1][:] = []
            continue
        # 防止符号链接目录被误展开
        d_list[1][:] = [d for d in d_list[1] if not os.path.islink(os.path.join(d_list[0], d))]
        if count >= limit:
            break
        for d in d_list[1]:
            if count >= limit:
                break
            if d.lower().find(search) != -1:
                filename = d_list[0] + '/' + d
                if not os.path.exists(filename):
                    continue
                count += 1
                flist.append(filename)
        for f in d_list[2]:
            if count >= limit:
                break
            if f.lower().find(search) != -1:
                filename = d_list[0] + '/' + f
                if os.path.islink(filename):
                    continue
                if not os.path.exists(filename):
                    continue
                count += 1
                flist.append(filename)

    def safe_mtime(f):
        try: return os.lstat(f).st_mtime
        except Exception as _e: return 0

    def safe_size(f):
        try: return os.lstat(f).st_size
        except Exception as _e: return 0

    if ftype == 'mtime':
        if sort == 'desc':
            flist = sorted(flist, key=safe_mtime, reverse=True)
        if sort == 'asc':
            flist = sorted(flist, key=safe_mtime, reverse=False)

    if ftype == 'size':
        if sort == 'desc':
            flist = sorted(flist, key=safe_size, reverse=True)
        if sort == 'asc':
            flist = sorted(flist, key=safe_size, reverse=False)
    return flist

def _adaptive_file_limits(requested_size, requested_limit):
    """依据本机资源连续推导分页/扫描上限，低配收缩、高配放大"""
    try:
        from core.resources import get_dir_list_limits
        max_page, max_scan = get_dir_list_limits()
    except Exception:
        max_page, max_scan = 100, 3000
    size = min(int(requested_size or 10), max_page)
    limit = min(int(requested_limit or 3000), max_scan)
    return size, limit, (requested_size > max_page or requested_limit > max_scan)


def getAllDirList(path, page=1, size=10, order = '', search=None):
    if page < 1:
        page = 1

    data = {}
    dirnames = []
    filenames = []

    max_limit = 3000
    # 资源自适应：低配缩限防止 node_modules 类目录阻塞单核
    try:
        from core.resources import get_dir_list_limits
        _, adaptive_scan = get_dir_list_limits()
        max_limit = min(max_limit, adaptive_scan)
    except Exception as _e:
        _log.debug('[file] 获取目录扫描上限失败，沿用默认值: %s', _e)
    order_split = order.split(' ')
    if len(order_split) < 2:
        flist = sortAllFileList(path, order_split[0],'',search, max_limit)
    else:
        flist = sortAllFileList(path, order_split[0], order_split[1], search, max_limit)

    count = len(flist)
    # 自适应分页：低配每页更小，减少单次 stat 数量
    try:
        from core.resources import get_dir_list_limits
        max_page, _ = get_dir_list_limits()
        if size > max_page:
            size = max_page
    except Exception as _e:
        _log.debug('[file] 获取自适应分页上限失败（sortAllFileList）: %s', _e)
    start = (page - 1) * size
    end = start + size
    if end > count:
        end = count

    plist = flist[start:end]
    for dst_file in plist:
        if not os.path.exists(dst_file):
            continue
        stat = yf.getFileStatsDesc(dst_file, path)
        if os.path.isdir(dst_file):
            dirnames.append(stat)
        else:
            filenames.append(stat)

    data['count'] = count
    data['dir'] = dirnames
    data['files'] = filenames
    data['path'] = path.replace('//', '/')
    # 告知前端是否因资源限制被截断，便于分页提示
    try:
        from core.resources import get_dir_list_limits
        _, a_scan = get_dir_list_limits()
        if count >= a_scan:
            data['truncated'] = True
    except Exception as _e:
        _log.debug('[file] 计算截断标记失败: %s', _e)
    return data

def getDirList(path, page=1, size=10, order = '', search=None):
    # 资源自适应分页上限与目录扫描上限（防止 50,000+ 文件目录阻塞单核）
    scan_limit = 5000
    try:
        from core.resources import get_dir_list_limits
        max_page, scan_limit = get_dir_list_limits()
        if int(size) > max_page:
            size = max_page
    except Exception as _e:
        _log.debug('[file] 获取自适应分页上限失败（getDirList）: %s', _e)
    if page < 1:
        page = 1

    data = {}
    dirnames = []
    filenames = []

    truncated = False
    raw_entries = []
    try:
        with os.scandir(path) as it:
            for e in it:
                if e.name in ('.', '..'):
                    continue
                raw_entries.append(e)
                if len(raw_entries) >= scan_limit:
                    truncated = True
                    break
    except Exception:
        raw_entries = []

    if truncated:
        data['truncated'] = True

    if search:
        search_lower = str(search).lower()
        entries = [e for e in raw_entries if search_lower in e.name.lower()]
    else:
        entries = raw_entries

    count = len(entries)

    order_split = order.strip().split() if order else []
    ftype = order_split[0] if len(order_split) > 0 else 'mtime'
    sort_dir = order_split[1] if len(order_split) > 1 else 'desc'
    reverse = (sort_dir == 'desc')

    if ftype == 'mtime':
        def _safe_mtime(e):
            try:
                return e.stat().st_mtime
            except Exception as _e:
                return 0
        entries.sort(key=_safe_mtime, reverse=reverse)
    elif ftype == 'size':
        def _safe_size(e):
            try:
                return e.stat().st_size
            except Exception as _e:
                return 0
        entries.sort(key=_safe_size, reverse=reverse)
    elif ftype == 'fname':
        entries.sort(key=lambda e: e.name.lower(), reverse=reverse)
    else:
        entries.sort(key=lambda e: e.name.lower(), reverse=reverse)

    start = (page - 1) * size
    end = min(start + size, count)
    plist = entries[start:end]

    for entry in plist:
        abs_file = entry.path
        if not os.path.exists(abs_file):
            continue

        stats = yf.getFileStatsDesc(abs_file, path)
        try:
            is_dir = entry.is_dir()
        except Exception as _e:
            is_dir = os.path.isdir(abs_file)

        if is_dir:
            dirnames.append(stats)
        else:
            filenames.append(stats)

    data['count'] = count
    data['dir'] = dirnames
    data['files'] = filenames
    data['path'] = path.replace('//', '/')
    return data

# 检测文件名
def checkFileName(filename):
    nots = ['\\', '&', '*', '|', ';']
    if filename.find('/') != -1:
        filename = filename.split('/')[-1]
    for n in nots:
        if n in filename:
            return False
    return True


# 获取目录大小（followlinks=False + 超时熔断，1C1G不阻塞）
def getDirSize(filePath, size=0, _max_walk_files=50000):
    if not os.path.exists(filePath):
        return 0
    if not os.path.isdir(filePath):
        try:
            return os.path.getsize(filePath)
        except Exception:
            return 0
    walked = 0
    for root, dirs, files in os.walk(filePath, topdown=True, followlinks=False):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for f in files:
            if walked >= _max_walk_files:
                return size
            fp = os.path.join(root, f)
            if os.path.islink(fp):
                continue
            try:
                size += os.path.getsize(fp)
            except Exception as _e:
                _log.debug('[file] 统计文件大小失败: %s -> %s', fp, _e)
            walked += 1
    return size

# 字节单位格式化(与前端 toSize 保持完全一致)
def formatFileSize(size):
    units = ('B', 'KB', 'MB', 'GB', 'TB', 'PB')
    size = float(size) if size else 0.0
    for i, u in enumerate(units):
        if size < 1024:
            if i == 0:
                return f"{int(size)} {u}"
            return f"{size:.2f} {u}"
        size = size / 1024.0
    return f"{size:.2f} PB"

# 获取目录大小(bash/实际字节数) — 超大目录 timeout 3s 熔断（超时立即返回，不再二次重试或全量 os.walk）
def getDirSizeByBash(path):
    if not os.path.exists(path):
        return '0 B'
    import subprocess as _sp
    try:
        r = _sp.run(['du', '-sb', '--', path], capture_output=True, text=True, timeout=3)
        if r.returncode == 0 and r.stdout:
            parts = r.stdout.strip().split()
            if parts and parts[0].isdigit():
                return formatFileSize(int(parts[0]))
    except _sp.TimeoutExpired:
        _log.debug('[file] du 统计目录大小超时（3s 熔断）: %s', path)
        return '--'
    except FileNotFoundError as _e:
        _log.debug('[file] du 命令不可用，回退 Python 统计: %s', _e)
    except Exception as _e:
        _log.debug('[file] du 统计目录大小失败（subprocess 分支）: %s', _e)
    try:
        size = getDirSize(path)
        return formatFileSize(size)
    except Exception:
        return '0 B'

# 计算文件数量
def getCount(path, search = None):
    i = 0
    for name in os.listdir(path):
        if name == '.' or name == '..':
            continue
        if search:
            if name.lower().find(search) == -1:
                continue
        i += 1
    return i

# 获取文件权限
def getAccess(fname):
    data = {}
    try:
        stat = os.stat(fname)
        data['chmod'] = str(oct(stat.st_mode)[-3:])
        data['chown'] = pwd.getpwuid(stat.st_uid).pw_name
    except Exception as e:
        # print(e)
        data['chmod'] = 755
        data['chown'] = 'www'
    return data

def setFileAccess(filename,user,access):
    sall = '-R'
    try:
        ok, reason = safePath(filename, write=True)
        if not ok:
            return yf.returnData(False, reason)
        if not checkDir(filename):
            return yf.returnData(False, 'file.py_msg_e28c2c')

        if not os.path.exists(filename):
            return yf.returnData(False, 'file.py_msg_e0fb06')

        # 使用原生 Python 操作替换 os.system，显式跳过符号链接防跨目录改权
        mode = int(access, 8)
        for root, dirs, files in os.walk(filename, followlinks=False):
            for d in dirs:
                p = os.path.join(root, d)
                if not os.path.islink(p):
                    os.chmod(p, mode)
                    shutil.chown(p, user, user)
            for f in files:
                p = os.path.join(root, f)
                if not os.path.islink(p):
                    os.chmod(p, mode)
                    shutil.chown(p, user, user)
        if not os.path.islink(filename):
            os.chmod(filename, mode)
            shutil.chown(filename, user, user)

        msg = yf.getInfo('设置[{1}]权限为[{2}]所有者为[{3}]', (filename, access, user,))
        yf.writeLog('文件管理', msg)
        return yf.returnData(True, 'common.set_success')
    except Exception as e:
        return yf.returnData(False, 'utils.py_msg_faaec9', None, str(e))

def getSysUserList():
    pwd_file = '/etc/passwd'
    if os.path.exists(pwd_file):
        content = yf.readFile(pwd_file)
        clist = content.split('\n')
        sys_users = []
        for line in clist:
            if line.find(":")<0:
                continue
            lines = line.split(":",1)
            sys_users.append(lines[0])
        return sys_users
    return ['root','mysql','www']

def getOccupyingProcess(path):
    try:
        # 优先 psutil 轻量探测（零 fork，比 lsof +D 快且不阻塞单核）
        try:
            import psutil
            for proc in psutil.process_iter(['pid', 'name', 'open_files']):
                try:
                    flist = proc.info.get('open_files') or []
                    for f in flist:
                        fp = f.path if hasattr(f, 'path') else str(f)
                        if fp == path or fp.startswith(path + os.sep):
                            return "被进程 %s (PID: %s) 占用" % (proc.info.get('name') or proc.pid, proc.info.get('pid'))
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception as _e:
            _log.debug('[file] 遍历进程占用失败，回退 lsof: %s', _e)
        # 回退 lsof，带 2s 超时防止大目录阻塞（仅对文件用 lsof 单文件，目录不再 +D 遍历）
        try:
            import subprocess
            import shlex
            if os.path.isdir(path):
                # 目录场景 lsof +D 极易阻塞，1C1G 上直接返回通用提示而非阻塞 5s
                try:
                    from core.resources import is_low as _is_low
                    if _is_low():
                        return "(目录被占用，请检查是否有进程正在使用该目录)"
                except Exception as _e:
                    _log.debug('[file] 资源等级判定失败: %s', _e)
                cmd = ['lsof', path]
                out = subprocess.run(cmd, capture_output=True, text=True, timeout=2).stdout
            else:
                out, _ = yf.execShell("lsof " + yf.shlexQuote(path) + " 2>/dev/null")
            if out:
                lines = out.strip().split('\n')
                if len(lines) > 1:
                    parts = lines[1].split()
                    if len(parts) >= 2:
                        return "被进程 " + parts[0] + " (PID: " + parts[1] + ") 占用"
        except Exception as _e:
            _log.debug('[file] lsof 检测占用失败: %s', _e)
        # 最后回退 fuser
        try:
            out2, _ = yf.execShell("fuser -v " + yf.shlexQuote(path) + " 2>&1")
            if out2:
                for line in out2.strip().split('\n'):
                    parts = line.split()
                    if len(parts) >= 4 and parts[1].isdigit():
                        return "被进程 " + parts[3] + " (PID: " + parts[1] + ") 占用"
        except Exception as _e:
            _log.debug('[file] fuser 检测占用失败: %s', _e)
        import platform
        if platform.system() == 'Windows':
            return "(当前为Windows开发环境，未配置lsof命令，暂无法展示具体锁死进程)"
        return "(未检测到具体占用进程，可能是权限不足或隐藏系统进程占用)"
    except Exception as _e:
        _log.debug('[file] 检测文件占用整体失败: %s', _e)
    return "(请检查目录/文件权限或是否被占用)"

def fileDelete(path):
    ok, reason = safePath(path, write=True)
    if not ok:
        return yf.returnData(False, reason)
    if not os.path.exists(path):
        return yf.returnData(False, 'file.py_msg_e0fb06')

    try:
        import subprocess as _sp
        _sp.run(['chattr', '-i', path], timeout=2, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
    except Exception as _e:
        _log.debug('[file] chattr -i 失败: %s', _e)

    try:
        recycle_bin = thisdb.getOption('recycle_bin')
        if recycle_bin == 'open':
            if mvRecycleBin(path):
                return yf.returnData(True, 'file.py_msg_6cae10')
            occ = getOccupyingProcess(path)
            msg = '移动到回收站失败!'
            if occ:
                msg += ' ' + occ
            return yf.returnData(False, msg)
            
        os.remove(path)
        if os.path.exists(path):
            occ = getOccupyingProcess(path)
            msg = '删除文件失败!'
            if occ:
                msg += ' ' + occ
            return yf.returnData(False, msg)
            
        yf.writeLog('文件管理', yf.getInfo('删除文件[{1}]成功!', (path,)))
        return yf.returnData(True, 'file.py_msg_373ef8')
    except Exception as e:
        occ = getOccupyingProcess(path)
        msg = '删除文件失败!'
        if occ:
            msg += ' ' + occ
        return yf.returnData(False, msg)

def dirDelete(path):
    ok, reason = safePath(path, write=True)
    if not ok:
        return yf.returnData(False, reason)
    if not os.path.exists(path):
        return yf.returnData(False, 'file.py_msg_639dba')

    try:
        import subprocess as _sp
        _sp.run(['chattr', '-R', '-i', path], timeout=3, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
    except Exception as _e:
        _log.debug('[file] chattr -R -i 失败: %s', _e)

    try:
        recycle_bin = thisdb.getOption('recycle_bin')
        if recycle_bin == 'open':
            if mvRecycleBin(path):
                return yf.returnData(True, 'file.py_msg_6cae10')
            occ = getOccupyingProcess(path)
            msg = '移动到回收站失败!'
            if occ:
                msg += ' ' + occ
            return yf.returnData(False, msg)
            
        if not yf.removeDir(path) or os.path.exists(path):
            occ = getOccupyingProcess(path)
            msg = '删除目录失败!'
            if occ:
                msg += ' ' + occ
            return yf.returnData(False, msg)
            
        yf.writeLog('文件管理', '删除{1}成功！', (path,))
        return yf.returnData(True, 'file.py_msg_373ef8')
    except Exception as _e:
        occ = getOccupyingProcess(path)
        msg = '删除目录失败!'
        if occ:
            msg += ' ' + occ
        return yf.returnData(False, msg)

# 关闭
def toggleRecycleBin():
    recycle_bin = thisdb.getOption('recycle_bin')
    if recycle_bin == 'open':
        thisdb.setOption('recycle_bin','close')
        yf.writeLog('文件管理', '已关闭回收站功能!')
        return yf.returnData(True, 'file.py_msg_e7e158')
    else:
        thisdb.setOption('recycle_bin','open')
        yf.writeLog('文件管理', '已开启回收站功能!')
        return yf.returnData(True, 'file.py_msg_92f782')

def getRecycleBin():
    rb_dir = yf.getRecycleBinDir()
    recycle_bin = thisdb.getOption('recycle_bin')

    data = {}
    data['dirs'] = []
    data['files'] = []
    data['status'] = False
    if recycle_bin == 'open': 
        data['status'] = True
    
    for file in os.listdir(rb_dir):
        try:
            tmp = {}
            fname = rb_dir+'/'+ file
            tmp1 = file.replace('_mw_', '_yf_').split('_yf_')
            tmp2 = tmp1[len(tmp1) - 1].split('_t_')
            tmp['rname'] = file
            tmp['dname'] = file.replace('_mw_', '/').replace('_yf_', '/').split('_t_')[0]
            tmp['name'] = tmp2[0]
            tmp['time'] = int(float(tmp2[1]))
            if os.path.islink(fname):
                filePath = os.readlink(fname)
                link = ' -> ' + filePath
                if os.path.exists(filePath):
                    tmp['size'] = os.path.getsize(filePath)
                else:
                    tmp['size'] = 0
            else:
                tmp['size'] = os.path.getsize(fname)
            if os.path.isdir(fname):
                data['dirs'].append(tmp)
            else:
                data['files'].append(tmp)
        except Exception as e:
            continue

    return yf.returnJson(True, 'OK', data)

def _recycleBinEntry(name):
    """校验回收站条目名：只能是回收站目录内的单个条目。

    返回 (rb_dir, entry_path)；非法条目返回 (None, None)。
    目的是堵住 `path=../../..` 直接删/移任意文件（回收站目录是唯一允许操作的根）。
    """
    if not name or not isinstance(name, str) or '\x00' in name:
        return None, None
    import posixpath
    entry = name.replace('\\', '/').strip()
    # 用 posixpath 判定 basename：ntpath 会把 `C:xxx` 当成驱动器前缀而误判
    if entry in ('', '.', '..') or entry != posixpath.basename(entry):
        return None, None
    rb_dir = os.path.realpath(yf.getRecycleBinDir())
    entry_path = os.path.join(rb_dir, entry)
    # 条目名不含分隔符，父目录解析后必须仍在回收站内（回收站自身是软链时也能正确比对）
    if os.path.realpath(os.path.dirname(entry_path)) != rb_dir:
        return None, None
    return rb_dir, entry_path


def delRecycleBin(path):
    rb_dir, rb_file = _recycleBinEntry(path)
    if not rb_file:
        return yf.returnJson(False, 'FILE_DANGER')
    if not os.path.lexists(rb_file):
        return yf.returnJson(False, 'file.py_msg_e0fb06')

    entry = os.path.basename(rb_file)
    try:
        # 软链条目不能走 rmtree（shutil.rmtree 会拒绝并抛 OSError）
        if os.path.isdir(rb_file) and not os.path.islink(rb_file):
            shutil.rmtree(rb_file)
        else:
            os.remove(rb_file)
    except Exception as e:
        return yf.returnJson(False, 'py_msg_ead17e', None, str(e))

    tfile = entry.replace('_mw_', '/').replace('_yf_', '/').split('_t_')[0]
    msg = yf.getInfo('已彻底从回收站删除[{1}]!', (tfile,))
    yf.writeLog('文件管理', msg)
    return yf.returnJson(True, msg)

# 移动到回收站
def mvRecycleBin(path):
    rb_dir = yf.getRecycleBinDir()
    rb_file = rb_dir + '/' + path.replace('/', '_yf_') + '_t_' + str(time.time())
    try:
        import shutil
        shutil.move(path, rb_file)
        yf.writeLog('文件管理', yf.getInfo('移动[{1}]到回收站成功!', (path,)))
        return True
    except Exception as e:
        yf.writeLog('文件管理', yf.getInfo('移动[{1}]到回收站失败!', (path,)))
        return False

# 回收站文件恢复
def reRecycleBin(path):
    rb_dir, rb_file = _recycleBinEntry(path)
    if not rb_file:
        return yf.returnData(False, 'FILE_DANGER')

    entry = os.path.basename(rb_file)
    # 必须是 mvRecycleBin 生成的条目（`<原路径>_t_<时间戳>`）：否则 dst 会退化成
    # 相对路径并按面板 cwd 解析，等于把回收站当任意文件搬运通道
    if '_t_' not in entry:
        return yf.returnData(False, 'FILE_DANGER')
    dst_file = entry.replace('_mw_', '/').replace('_yf_', '/').split('_t_')[0]
    if not os.path.isabs(dst_file):
        # 相对路径会被当成面板 cwd 的相对路径解析（实测能把回收站里的文件搬到面板 web 目录）
        return yf.returnData(False, 'file.py_msg_6d3445')
    ok, reason = safePath(dst_file, write=True)
    if not ok:
        return yf.returnData(False, reason)

    try:
        shutil.move(rb_file, dst_file)
        msg = yf.getInfo('移动文件[{1}]到回收站成功!', (dst_file,))
        yf.writeLog('文件管理', msg)
        return yf.returnData(True, 'file.py_msg_f85ba7')
    except Exception as e:
        msg = yf.getInfo('从回收站恢复[{1}]失败!', (dst_file,))
        yf.writeLog('文件管理', msg)
        return yf.returnData(False, 'file.py_msg_6d3445')


def closeRecycleBin():
    rb_dir = yf.getRecycleBinDir()
    try:
        import subprocess as _sp
        _sp.run(['chattr', '-R', '-i', rb_dir], timeout=3, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
    except Exception as _e:
        _log.debug('[file] chattr -R -i 回收站目录失败: %s', _e)
    rlist = os.listdir(rb_dir)
    i = 0
    l = len(rlist)
    for name in rlist:
        i += 1
        path = rb_dir + '/' + name
        yf.writeSpeed(name, i, l)
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
    yf.writeSpeed(None, 0, 0)
    yf.writeLog('文件管理', '已清空回收站!')
    return yf.returnJson(True, 'file.py_msg_d88584')


# 设置文件和目录权限
def setMode(path):
    s_path = os.path.dirname(path)
    p_stat = os.stat(s_path)
    os.chown(path, p_stat.st_uid, p_stat.st_gid)
    os.chmod(path, p_stat.st_mode)


def closeLogs():
    log_file = yf.getLogsDir()
    _base = yf.getFatherDir()
    if log_file.startswith(_base) and os.path.isdir(log_file):
        for name in os.listdir(log_file):
            p = os.path.join(log_file, name)
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
            except Exception as _e:
                _log.debug('[file] 删除文件失败: %s -> %s', p, _e)
    yf.opWeb('reload')
    yf.writeLog('文件管理', '网站日志已被清空!')
    tmp = getDirSizeByBash(log_file)
    return yf.returnData(True, tmp)
