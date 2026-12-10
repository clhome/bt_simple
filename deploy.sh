#!/bin/bash
# =========================================================================
# ==御风面板== 一键部署脚本
# 支持: 全新安装 / 从 mdserver-web 迁移 / 从宝塔面板迁移
# =========================================================================
PATH=/bin:/sbin:/usr/bin:/usr/sbin:/usr/local/bin:/usr/local/sbin:~/bin
export PATH
export LANG=en_US.UTF-8

# 创建安全的独占临时文件夹，防止本地符号链接竞争与提权劫持
YF_TMP_DIR=$(mktemp -d /tmp/yf_deploy.XXXXXX 2>/dev/null || echo "/tmp")
cleanup_tmp() {
    if [ -d "$YF_TMP_DIR" ] && [ "$YF_TMP_DIR" != "/tmp" ]; then
        rm -rf "$YF_TMP_DIR"
    fi
}
trap cleanup_tmp EXIT

# 引入统一的 GitHub 下载函数库
#
# 重要（供应链可信）：只有在「本地已有仓库」时才 source 它。
# 单脚本一键安装场景下**绝不从网络拉脚本再执行** —— 引导期改用下方内联下载器，
# 它只用同一个代理列表去取回**已签名**的发布包，验签通过后才解压；
# 之后的下载一律复用**包内**的 scripts/github_download.sh。
# 这样既保住了多代理能力（大陆网络必需），又切断了「未验签就执行远端代码」这条路。
_gh_deploy_lib="$(cd "$(dirname "${BASH_SOURCE[0]}")"; pwd)/scripts/github_download.sh"
if [ -f "$_gh_deploy_lib" ]; then
    source "$_gh_deploy_lib"
else
    YF_BOOTSTRAP_MODE=1
    echo -e "\033[33m[WARN]\033[0m 未检测到本地下载库，进入引导模式：将强制校验发布包签名后再解压。"
fi

# =====================================================================
# 供应链可信：内嵌发布公钥 + 引导级校验器
# =====================================================================
# 设计要点：
#   1. 公钥与校验器都**内嵌**在 deploy.sh 里。单脚本一键安装时仓库还不存在，
#      不能依赖外部文件，也不能再「先下工具再信工具」（那是死循环）。
#   2. 校验器只用 Python + cryptography（面板已有依赖），刻意不依赖
#      minisign/gpg/openssl 二进制，避免引入新的引导依赖。
#   3. 两段内嵌副本由 testsuite/test_deploy_bootstrap.py 做**逐字节漂移守卫**：
#      改了 scripts/tools/yf_release_verify.py 或 keys/yf-release.pub 而没同步这里，
#      门禁会直接变红。
# =====================================================================
YF_VERIFIER_PY="$YF_TMP_DIR/yf_release_verify.py"
YF_PUBKEY_FILE="$YF_TMP_DIR/yf-release.pub"
YF_PUBKEY_PLACEHOLDER=1

cat > "$YF_VERIFIER_PY" <<'YF_VERIFY_EOF'
# coding: utf-8

# ---------------------------------------------------------------------------------
# 御风面板（bt_simple）
# ---------------------------------------------------------------------------------
# copyright (c) 2018-∞(https://github.com/midoks/mdserver-web) All rights reserved.
# copyright (c)2026-∞(https://github.com/clhome/bt_simple) All rights reserved.
# ---------------------------------------------------------------------------------
# 发布包完整性校验（Ed25519 / minisign 兼容布局）
# ---------------------------------------------------------------------------------
"""
发布包完整性校验器 —— 供应链可信的**唯一**引导级实现。

设计约束（改动前请先读懂）：

1. **纯 Python，仅依赖 `cryptography`**（面板运行依赖里已有）。
   刻意不调用 `minisign` / `gpg` / `openssl` 二进制：安装期的引导依赖越少越可信，
   否则「校验工具本身怎么保证可信」会变成死循环。

2. **可整文件嵌入 `deploy.sh`**（用 heredoc），从而在「仓库还没落地」时就能验签。
   因此本文件必须：
     - 无第三方 import（除 cryptography）；
     - 无相对 import、无包内引用；
     - 顶层除 `def` / `if __name__ == '__main__'` 外不产生副作用。
   `testsuite/test_release_signature.py` 会**逐字节比对** deploy.sh 里嵌的副本与本文件，
   任何一边改动而另一边没同步 → 门禁变红。

3. **fail-closed**：任何一步（缺文件 / 格式错 / keyid 不匹配 / 签名不通过 / 校验和不符）
   都必须返回失败，绝不返回「无法校验就当通过」。

文件格式（minisign 布局，UTF-8 + LF）：

    公钥 yf-release.pub
        untrusted comment: minisign public key <KEYID_HEX>
        <base64( b'Ed' + keyid(8) + pubkey(32) )>

    签名 SHA256SUMS.minisig
        untrusted comment: signature from minisign secret key
        <base64( b'Ed' + keyid(8) + sig(64) )>
        trusted comment: <自由文本>
        <base64( b'ED' + keyid(8) + global_sig(64) )>

    keyid   = BLAKE2b-256(公钥原始 32 字节)[:8]
    sig        = Ed25519(对 SHA256SUMS 文件的原始字节签名)
    global_sig = Ed25519(对 sig_raw(64) + trusted_comment 的 UTF-8 字节签名)

    SHA256SUMS（标准 `sha256sum` 输出）
        <hex>  <filename>

用法：
    python scripts/tools/yf_release_verify.py \
        --pubkey keys/yf-release.pub \
        --sums   dist/SHA256SUMS \
        --sig    dist/SHA256SUMS.minisig \
        --file   dist/yf-panel-1.1.19.tar.gz

退出码：0 = 通过；2 = 用法错误；3 = 校验失败。
"""

import argparse
import base64
import binascii
import hashlib
import os
import sys

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_FAIL = 3

ALG_SIG = b'Ed'
ALG_GLOBAL = b'ED'

KEYID_LEN = 8
PUBKEY_LEN = 32
SIG_LEN = 64


class VerifyError(Exception):
    """校验失败（fail-closed）。"""


# ---------------------------------------------------------------- 编解码

def _b64e(raw):
    return base64.b64encode(raw).decode('ascii')


def _b64d(text):
    text = ''.join(text.split())
    if not text:
        raise VerifyError('base64 内容为空')
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise VerifyError('base64 解码失败')


def key_id(pubkey_raw):
    """按 minisign 约定推导 keyid：BLAKE2b-256(公钥)[:8]。"""
    if len(pubkey_raw) != PUBKEY_LEN:
        raise VerifyError('公钥长度非法：%d（应为 %d）' % (len(pubkey_raw), PUBKEY_LEN))
    digest = hashlib.blake2b(pubkey_raw, digest_size=32).digest()
    return digest[:KEYID_LEN]


def key_id_hex(keyid):
    return binascii.hexlify(keyid).decode('ascii').upper()


# ---------------------------------------------------------------- 解析

def parse_public_key(text):
    """解析公钥文件内容 -> (keyid: bytes, pubkey_raw: bytes)。"""
    lines = [ln.rstrip('\r\n') for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise VerifyError('公钥文件格式非法（至少需要注释行 + 数据行）')
    blob = _b64d(lines[-1])
    if len(blob) != 2 + KEYID_LEN + PUBKEY_LEN:
        raise VerifyError('公钥数据长度非法：%d' % len(blob))
    if blob[:2] != ALG_SIG:
        raise VerifyError('公钥算法标识非法（期望 Ed）')
    keyid = blob[2:2 + KEYID_LEN]
    pubkey_raw = blob[2 + KEYID_LEN:]
    # 自洽性：文件声明的 keyid 必须等于按公钥推导出的 keyid
    if keyid != key_id(pubkey_raw):
        raise VerifyError('公钥 keyid 与其内容不自洽（文件被篡改或生成有误）')
    return keyid, pubkey_raw


def parse_signature(text):
    """解析签名文件内容 -> dict(keyid, sig, trusted_comment, global_sig)。"""
    lines = [ln.rstrip('\r\n') for ln in text.splitlines() if ln.strip()]
    if len(lines) < 4:
        raise VerifyError('签名文件格式非法（需要 4 行：注释/签名/信任注释/全局签名）')
    trusted_comment = ''
    for ln in lines:
        if ln.startswith('trusted comment: '):
            trusted_comment = ln[len('trusted comment: '):]
            break
    if not trusted_comment:
        raise VerifyError('签名文件缺少 trusted comment')

    sig_blob = _b64d(lines[1])
    if len(sig_blob) != 2 + KEYID_LEN + SIG_LEN or sig_blob[:2] != ALG_SIG:
        raise VerifyError('签名数据块非法')

    glob_blob = _b64d(lines[-1])
    if len(glob_blob) != 2 + KEYID_LEN + SIG_LEN or glob_blob[:2] != ALG_GLOBAL:
        raise VerifyError('全局签名数据块非法')

    keyid = sig_blob[2:2 + KEYID_LEN]
    if glob_blob[2:2 + KEYID_LEN] != keyid:
        raise VerifyError('签名块与全局签名块的 keyid 不一致')

    return {
        'keyid': keyid,
        'sig': sig_blob[2 + KEYID_LEN:],
        'trusted_comment': trusted_comment,
        'global_sig': glob_blob[2 + KEYID_LEN:],
    }


def parse_sums(text):
    """解析 `sha256sum` 输出 -> {filename: hexdigest}。"""
    entries = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        # 兼容 `sha256sum` 的两种输出：`<hex>  <name>` 与 `<hex> *<name>`（二进制模式）
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise VerifyError('SHA256SUMS 行格式非法：%r' % raw)
        digest, name = parts[0].strip().lower(), parts[1].strip()
        if name.startswith('*'):
            name = name[1:]
        name = name.lstrip('./')
        if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise VerifyError('SHA256SUMS 摘要非法：%r' % raw)
        entries[name] = digest
    if not entries:
        raise VerifyError('SHA256SUMS 为空')
    return entries


# ---------------------------------------------------------------- 校验

def _ed25519_verify(pubkey_raw, signature, message):
    """Ed25519 验签；失败抛 VerifyError。"""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        raise VerifyError('缺少 cryptography 依赖，无法校验发布包签名')
    if len(signature) != SIG_LEN:
        raise VerifyError('签名长度非法：%d' % len(signature))
    try:
        pub = Ed25519PublicKey.from_public_bytes(pubkey_raw)
        pub.verify(signature, message)
    except InvalidSignature:
        raise VerifyError('Ed25519 签名验证不通过')
    except VerifyError:
        raise
    except Exception as exc:
        raise VerifyError('签名验证异常：%s' % exc)


def verify_signed_bytes(message, pubkey_text, sig_text):
    """校验「一段字节 + 公钥 + 分离签名」。失败抛 VerifyError；成功返回 trusted_comment。"""
    pk_keyid, pubkey_raw = parse_public_key(pubkey_text)
    sig = parse_signature(sig_text)

    if sig['keyid'] != pk_keyid:
        raise VerifyError('签名所用密钥与本机内置公钥不匹配（keyid 不同）')

    _ed25519_verify(pubkey_raw, sig['sig'], message)

    # 全局签名覆盖「签名块 + trusted comment」，防止中间人改写信任注释
    glob_msg = sig['sig'] + sig['trusted_comment'].encode('utf-8')
    _ed25519_verify(pubkey_raw, sig['global_sig'], glob_msg)

    return sig['trusted_comment']


def sha256_file(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def verify_release(target_file, sums_path, sig_path, pubkey_path):
    """完整校验一个发布件。

    返回 (ok: bool, reason: str, detail: dict)。任何异常都转成 (False, ...)，绝不抛出。
    """
    detail = {}
    for label, path in (('发布包', target_file), ('校验和', sums_path),
                        ('签名', sig_path), ('公钥', pubkey_path)):
        if not path or not os.path.isfile(path):
            return False, '缺少%s文件：%s' % (label, path), detail

    try:
        with open(pubkey_path, 'r', encoding='utf-8') as fh:
            pubkey_text = fh.read()
        with open(sig_path, 'r', encoding='utf-8') as fh:
            sig_text = fh.read()

        sums_bytes = None
        with open(sums_path, 'rb') as fh:
            sums_bytes = fh.read()

        trusted_comment = verify_signed_bytes(sums_bytes, pubkey_text, sig_text)
        detail['trusted_comment'] = trusted_comment

        entries = parse_sums(sums_bytes.decode('utf-8'))
        name = os.path.basename(target_file)
        if name not in entries:
            return False, 'SHA256SUMS 中没有 %s 的记录' % name, detail

        actual = sha256_file(target_file)
        detail['expected'] = entries[name]
        detail['actual'] = actual
        if actual != entries[name]:
            return False, '%s 的 SHA256 与清单不符' % name, detail

        return True, '校验通过', detail
    except VerifyError as exc:
        return False, str(exc), detail
    except OSError as exc:
        return False, '读取文件失败：%s' % exc, detail
    except Exception as exc:  # 兜底：绝不因未预期异常而放行
        return False, '校验异常：%s' % exc, detail


# ---------------------------------------------------------------- CLI

def main(argv=None):
    parser = argparse.ArgumentParser(
        description='御风面板发布包完整性校验（Ed25519 / minisign 布局）')
    parser.add_argument('--pubkey', required=True, help='公钥文件（内置发布公钥）')
    parser.add_argument('--sums', required=True, help='SHA256SUMS 文件')
    parser.add_argument('--sig', required=True, help='SHA256SUMS.minisig 签名文件')
    parser.add_argument('--file', required=True, help='待校验的发布包（tar.gz）')
    parser.add_argument('-q', '--quiet', action='store_true', help='只输出失败信息')
    args = parser.parse_args(argv)

    ok, reason, detail = verify_release(args.file, args.sums, args.sig, args.pubkey)
    if ok:
        if not args.quiet:
            print('[OK] 发布包签名与校验和验证通过：%s' % os.path.basename(args.file))
            if detail.get('trusted_comment'):
                print('     %s' % detail['trusted_comment'])
        return EXIT_OK

    print('[FAIL] 发布包校验失败：%s' % reason, file=sys.stderr)
    return EXIT_FAIL


if __name__ == '__main__':
    sys.exit(main())
YF_VERIFY_EOF

cat > "$YF_PUBKEY_FILE" <<'YF_PUBKEY_EOF'
untrusted comment: minisign public key AAEBC18DBD082C3B
RWSq68GNvQgsO+uZzBZLQ+5luMPlqDaa3Z4bp0QoyhaJmQ/PXgZoilRK
YF_PUBKEY_EOF
if grep -q 'PLACEHOLDER_NOT_GENERATED' "$YF_PUBKEY_FILE" 2>/dev/null; then
    YF_PUBKEY_PLACEHOLDER=1
else
    YF_PUBKEY_PLACEHOLDER=0
fi

# 签名强制开关（供应链可信 P0-4：全量 fail-closed）。
#   1（默认）= fail-closed：发布包验签失败 / 公钥缺失时**中止安装**，绝不回退未验签代码。
#   0        = 显式关闭（存在供应链风险）：验签失败才回退 git clone，并在安装日志留痕。
# 只有显式 `YF_REQUIRE_SIGNATURE=0 bash deploy.sh` 才允许回退；默认路径不再放行未验签代码。
YF_REQUIRE_SIGNATURE="${YF_REQUIRE_SIGNATURE:-1}"

# 引导期代理列表 —— 与 scripts/github_download.sh 的 _GH_PROXY_LIST 严格一致
# （testsuite/test_deploy_bootstrap.py 有漂移守卫用例，两处必须同步增删）
# 这些节点均为无隶属关系的第三方，仅作**传输加速**；关键产物（发布包 /
# SHA256SUMS / acme.sh）下载后必须 Ed25519 验签或 sha256 校验，不得直接信任。
YF_BOOTSTRAP_PROXY_LIST=(
    ""
    "https://gh-proxy.org/"
    "https://ghfast.top/"
    "https://github.chenc.dev/"
    "https://gh-proxy.com/"
    "https://ghproxy.net/"
    "https://gh.llkk.cc/https://"
    "https://cors.zme.ink/"
    "https://gh.ddlc.top/"
)

# 引导期最小下载器：同样是「直连 -> 逐个代理」，保住大陆可访问性。
# 注意：只下载、不执行；下载物必须验签通过才会被解压。
#
# 关于 `-k` / `--no-check-certificate`（P0-4）：刻意保留，理由与兜底如下 ——
#   * 理由：部分老系统（CentOS 6 系、未更新 ca-certificates 的容器）根 CA 缺失，
#     严格校验会让引导期直接下不动包；这里放宽的只是**传输层 TLS**。
#   * 兜底：本函数下载的每个产物随后都会做 Ed25519 验签（发布包/SHA256SUMS）
#     或 sha256 校验（acme.sh），故传输被劫持也无法注入可执行代码。
yf_bootstrap_download() {
    local out="$1" url="$2" timeout="${3:-60}"
    local prefix final
    for prefix in "${YF_BOOTSTRAP_PROXY_LIST[@]}"; do
        if [ -z "$prefix" ]; then
            final="$url"
        else
            final="${prefix}${url#https://}"
        fi
        rm -f "$out" 2>/dev/null
        if command -v curl >/dev/null 2>&1; then
            # -k：见上方说明——老系统 CA 缺失兼容；产物随后由 Ed25519 验签/sha256 兜底
            curl -sSLf -k --connect-timeout 5 -m "$timeout" -o "$out" "$final" 2>/dev/null
        else
            # --no-check-certificate：同上，TLS 放宽由后续 Ed25519 验签/sha256 兜底
            wget --no-check-certificate -q -O "$out" --timeout="$timeout" --tries=1 "$final" 2>/dev/null
        fi
        if [ -s "$out" ]; then
            return 0
        fi
        rm -f "$out" 2>/dev/null
    done
    return 1
}

# 计算发布仓库 slug（调用时求值，因为 GIT_REPO 在后面才定义）
yf_release_slug() {
    local repo="${GIT_REPO:-https://github.com/clhome/bt_simple.git}"
    if [[ "$repo" == *"github.com"* ]]; then
        echo "$repo" | sed -E 's|.*/github.com/||; s|\.git$||'
    else
        echo "clhome/bt_simple"
    fi
}

# 验签：把候选包解压**之前**的最后一道闸门
yf_verify_release() {
    if [ ! -f "$YF_VERIFIER_PY" ]; then
        return 1
    fi
    python3 "$YF_VERIFIER_PY" --quiet \
        --pubkey "$YF_PUBKEY_FILE" \
        --sums "$2" --sig "$3" --file "$1" 2>&1
}

# 下载「已签名」的发布包 -> 验签 -> 解压到 /tmp/bt_simple_deploy
# 返回 0=成功；非 0=失败（调用方决定是否降级）
yf_fetch_signed_release() {
    local tag="$1"
    if [ -z "$tag" ]; then
        return 1
    fi
    if [ "$YF_PUBKEY_PLACEHOLDER" = "1" ]; then
        log_error "发布公钥尚未配置（keys/yf-release.pub 仍是占位符），无法验签。"
        log_error "  维护者：python scripts/tools/yf_release_sign.py genkey --out-dir keys"
        log_error "  并把公钥同步进 deploy.sh 的内嵌块（见 keys/README.md）。"
        return 2
    fi

    local slug=$(yf_release_slug)
    local ver="${tag#v}"
    local asset="yf-panel-${ver}.tar.gz"
    local base="https://github.com/${slug}/releases/download/${tag}"
    local work="$YF_TMP_DIR/release"
    mkdir -p "$work"

    log_info "下载发布包并校验签名：${tag}"
    yf_bootstrap_download "$work/$asset" "$base/$asset" 300 \
        || { log_warn "发布包下载失败：$asset"; return 1; }
    yf_bootstrap_download "$work/SHA256SUMS" "$base/SHA256SUMS" 60 \
        || { log_warn "SHA256SUMS 下载失败"; return 1; }
    yf_bootstrap_download "$work/SHA256SUMS.minisig" "$base/SHA256SUMS.minisig" 60 \
        || { log_warn "SHA256SUMS.minisig 下载失败"; return 1; }

    local verify_out
    verify_out=$(yf_verify_release "$work/$asset" "$work/SHA256SUMS" "$work/SHA256SUMS.minisig")
    if [ $? -ne 0 ]; then
        log_error "发布包验签失败：$verify_out"
        return 1
    fi
    log_info "验签通过，开始解压..."

    rm -rf /tmp/bt_simple_deploy
    mkdir -p /tmp/bt_simple_deploy
    if ! tar -xzf "$work/$asset" -C /tmp/bt_simple_deploy --strip-components=1 2>/dev/null; then
        log_error "发布包解压失败（可能不是预期格式）"
        return 1
    fi
    if [ ! -d /tmp/bt_simple_deploy/web ]; then
        log_error "发布包内容异常：缺少 web 目录"
        return 1
    fi
    return 0
}

# 如果引导模式（无本地下载库），从已验签的发布包内导入统一下载库
# 后续所有插件/依赖下载都走它，能力与原来完全一致（直连 + 多代理轮询）
yf_load_download_lib_from_release() {
    # 本地已有下载库（仓库模式）时就无需重复导入，避免函数被二次定义
    if command -v github_download >/dev/null 2>&1; then
        return 0
    fi
    if [ -n "${YF_DOWNLOAD_LIB_LOADED:-}" ]; then
        return 0
    fi
    local lib="/tmp/bt_simple_deploy/scripts/github_download.sh"
    if [ -f "$lib" ]; then
        source "$lib"
        YF_DOWNLOAD_LIB_LOADED=1
        log_info "已从验签通过的发布包导入统一下载库"
        return 0
    fi
    return 1
}

# ---------- 颜色定义 ----------
RED='\033[31m'
GREEN='\033[32m'
YELLOW='\033[33m'
BLUE='\033[34m'
PLAIN='\033[0m'
BOLD='\033[1m'

# ---------- 全局变量 ----------
PANEL_DIR=/www/server/yufeng_panel
LEGACY_PANEL_DIR=/www/server/mdserver-web
BT_DIR=/www/server/panel
BACKUP_DIR=/www/backup
TIMESTAMP=$(date +%Y%m%d%H%M%S)
LOG_FILE=/var/log/bt_simple_deploy.log
SILENT_MODE=false

if [ -d "/etc/rc.d/init.d" ]; then
    INIT_D_SCRIPT="/etc/rc.d/init.d/yf"
else
    INIT_D_SCRIPT="/etc/init.d/yf"
fi

# fork 仓库地址（⚠️ 请根据实际修改为你的 GitHub 仓库地址）
GIT_REPO_BASE="https://github.com/clhome/bt_simple.git"
GIT_REPO="${BT_SIMPLE_REPO:-$GIT_REPO_BASE}"
GIT_BRANCH="${BT_SIMPLE_BRANCH:-master}"
FORCE_CN=false
_IS_CHINA=""

# ---------- 中国区加速 ----------
check_china() {
    if [ "$FORCE_CN" = "true" ]; then
        return 0
    fi
    if [ -n "$_IS_CHINA" ]; then
        [ "$_IS_CHINA" = "true" ] && return 0 || return 1
    fi
    # 通过 IP 地理位置判断是否在中国境内
    local status=$(curl -s -m 2 http://www.baidu.com > /dev/null && echo "ok" || echo "fail")
    if [ "$status" = "ok" ]; then
        # 优先使用 myip.ipip.net，它在国内非常快速且直接返回中文归属地
        local ipip_cn=$(curl -s -m 2 http://myip.ipip.net 2>/dev/null)
        if [[ "$ipip_cn" == *"中国"* ]]; then
            _IS_CHINA="true"
            return 0
        fi
        
        # 降级：若 ipip.net 接口由于网络抖动不可达，则降级使用 ipapi.co
        local cn=$(curl -s -m 2 https://ipapi.co/country/ 2>/dev/null)
        if [ "$cn" = "CN" ]; then
            _IS_CHINA="true"
            return 0
        fi
    fi
    _IS_CHINA="false"
    return 1
}

get_github_url() {
    local original_url=$1
    if check_china; then
        if [[ $original_url == *"github.com"* ]]; then
            local best_proxy=""
            if type _gh_get_best_proxy >/dev/null 2>&1; then
                _gh_get_best_proxy >/dev/null
                best_proxy="$_GH_BEST_PROXY"
            fi
            
            if [ "$best_proxy" = "direct" ]; then
                echo "$original_url"
                return
            fi
            
            local use_proxy="${best_proxy:-https://gh-proxy.com/}"
            
            if type _gh_proxy_url >/dev/null 2>&1; then
                _gh_proxy_url "$use_proxy" "$original_url"
            else
                echo "${use_proxy}${original_url}"
            fi
            return
        fi
    fi
    echo "$original_url"
}

setup_china_git_config() {
    if check_china; then
        log_info "配置 Git 全局代理加速 (GitHub -> ghproxy)..."
        
        local best_proxy=""
        if type _gh_get_best_proxy >/dev/null 2>&1; then
            _gh_get_best_proxy >/dev/null
            best_proxy="$_GH_BEST_PROXY"
        fi
        
        # 备用代理列表：**从引导期单一真源派生**（跳过空串=官方直连）。
        # 不在这里再手写一份：曾经因为三处各写一份且不一致，
        # 导致「某个代理的旧 git 规则永远清不掉」，进而把直连也带偏。
        local proxies=()
        local _p
        for _p in "${YF_BOOTSTRAP_PROXY_LIST[@]}"; do
            [ -n "$_p" ] && proxies+=("$_p")
        done
        
        # 先清理以前可能设置过的所有代理规则，防止堆积
        for proxy in "${proxies[@]}"; do
            git config --global --remove-section url."${proxy}https://github.com/" 2>/dev/null || true
        done
        git config --global --remove-section url."https://gh-proxy.com/https://github.com/" 2>/dev/null || true
        
        if [ -n "$best_proxy" ] && [ "$best_proxy" != "direct" ]; then
            log_info "选用存活的 GitHub 代理: $best_proxy"
            git config --global url."${best_proxy}https://github.com/".insteadOf "https://github.com/"
        else
            log_info "GitHub 直连速度良好或所有代理均失败，将使用 GitHub 官方直连"
        fi
        
        git config --global http.version HTTP/1.1
    fi
}

# ---------- 国际化多语言支持 (i18n) ----------
YF_LANG="${YF_LANG:-}"

# 多语言文本输出 (stdout)
msg_i18n() {
    if [ "$YF_LANG" = "en" ]; then
        echo -e "${2:-$1}"
    else
        echo -e "$1"
    fi
}

# 多语言格式化输出 (printf，无换行)
get_i18n() {
    if [ "$YF_LANG" = "en" ]; then
        printf '%s' "${2:-$1}"
    else
        printf '%s' "$1"
    fi
}

# 持久化语言配置至面板
save_panel_language() {
    local target_lang="${YF_LANG:-zh-CN}"
    if [ -d "${PANEL_DIR}/data" ]; then
        echo -n "$target_lang" > "${PANEL_DIR}/data/language.pl" 2>/dev/null || true
    fi
}

# 语言检测与选择
select_language() {
    # 1. 优先读取已明确传入的环境变量或参数 YF_LANG（显式指定时直接生效，不阻断）
    if [ -n "$YF_LANG" ]; then
        case "$YF_LANG" in
            en|EN|english|English) YF_LANG="en" ;;
            *) YF_LANG="zh-CN" ;;
        esac
        return 0
    fi

    # 2. 检查是否有可用终端进行交互（支持直接执行与 curl ... | bash）
    local has_tty=false
    if [ "$SILENT_MODE" != "true" ]; then
        if [ -t 0 ] || [ -c /dev/tty 2>/dev/null ]; then
            has_tty=true
        fi
    fi

    # 3. 若为静默模式或完全无可用终端（如 CI、后台脚本）：自动推断并静默使用
    if ! $has_tty; then
        if [ -f "${PANEL_DIR}/data/language.pl" ]; then
            local saved_lang
            saved_lang=$(cat "${PANEL_DIR}/data/language.pl" 2>/dev/null | tr -d '\r\n ')
            if [ "$saved_lang" = "en" ]; then
                YF_LANG="en"
                return 0
            elif [ "$saved_lang" = "zh-CN" ]; then
                YF_LANG="zh-CN"
                return 0
            fi
        fi
        if [[ "${LC_ALL:-${LANG:-}}" == en* ]]; then
            YF_LANG="en"
        else
            YF_LANG="zh-CN"
        fi
        return 0
    fi

    # 4. 终端交互模式（直接运行 bash deploy.sh 或 curl ... | bash）：首先弹出交互式语言选择
    local default_choice="1"
    local default_hint="1) 简体中文 (Chinese - Default)"
    local en_hint="2) English"
    if [ -f "${PANEL_DIR}/data/language.pl" ]; then
        local prev_lang
        prev_lang=$(cat "${PANEL_DIR}/data/language.pl" 2>/dev/null | tr -d '\r\n ')
        if [ "$prev_lang" = "en" ]; then
            default_choice="2"
            default_hint="1) 简体中文 (Chinese)"
            en_hint="2) English (Default)"
        fi
    fi

    echo -e "=================================================================="
    echo -e "  Please select language / 请选择语言:"
    echo -e "    $default_hint"
    echo -e "    $en_hint"
    echo -e "=================================================================="
    local lang_choice=""
    if [ -t 0 ]; then
        read -t 15 -p "  Enter choice [1-2] (default ${default_choice}): " lang_choice || true
    else
        printf "  Enter choice [1-2] (default %s): " "$default_choice"
        read -t 15 lang_choice < /dev/tty 2>/dev/null || lang_choice="$default_choice"
    fi
    if [ -z "$lang_choice" ]; then
        lang_choice="$default_choice"
    fi
    case "$lang_choice" in
        2|en|EN)
            YF_LANG="en"
            echo -e "${GREEN}Language set to English.${PLAIN}"
            ;;
        *)
            YF_LANG="zh-CN"
            echo -e "${GREEN}语言已设置为简体中文。${PLAIN}"
            ;;
    esac
}

# ---------- 工具函数 ----------
log_info()  {
    local text
    if [ "$YF_LANG" = "en" ] && [ -n "$2" ]; then text="$2"; else text="$1"; fi
    echo -e "${GREEN}[INFO]${PLAIN} $text" | tee -a "$LOG_FILE"
}
log_warn()  {
    local text
    if [ "$YF_LANG" = "en" ] && [ -n "$2" ]; then text="$2"; else text="$1"; fi
    echo -e "${YELLOW}[WARN]${PLAIN} $text" | tee -a "$LOG_FILE"
}
log_error() {
    local text
    if [ "$YF_LANG" = "en" ] && [ -n "$2" ]; then text="$2"; else text="$1"; fi
    echo -e "${RED}[ERROR]${PLAIN} $text" | tee -a "$LOG_FILE"
}

# ---------------------------------------------------------------------------
# P2-4：初始密码快照 data/default.pl 的唯一写入口
#
# 为什么还留着明文：show_panel_info 的提示、以及 panel_tools.py 的 `bs 10 /
# show_panel_pwd` 都要把初始密码**原样显示**给用户（加密了用户就永远看不到初始
# 口令，等于把自己锁在门外）。所以改成「明文 + 0600 + 引导删除」：
#   * 写完立刻 chmod 600，且必须**真的成功**（失败要明确 WARN，不能静默留 0644）；
#   * 安装结束提示里明确告知「首次登录后请删除」。
# 它只是安装后的短期保留物，不是长期凭据存储。
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# 面板 Python 解释器获取（P1-9 根治：优先使用面板虚拟环境 Python，确保 bcrypt 可用）
# ---------------------------------------------------------------------------
panel_py_bin() {
    if [ -f "${PANEL_DIR}/bin/python" ]; then
        echo "${PANEL_DIR}/bin/python"
    elif [ -f "${PANEL_DIR}/bin/python3" ]; then
        echo "${PANEL_DIR}/bin/python3"
    else
        echo "python3"
    fi
}

default_pl_path() {
    echo "${PANEL_DIR}/data/default.pl"
}

write_default_pl() {
    local pwd_value="$1"
    local file
    file=$(default_pl_path)

    mkdir -p "$(dirname "$file")" 2>/dev/null || true
    # 以 umask 077 先创建/截断，避开「0644 写完再 chmod」的窗口期
    ( umask 077 && : > "$file" ) 2>/dev/null
    if ! echo "$pwd_value" > "$file" 2>/dev/null; then
        log_warn "初始密码文件写入失败: $file（请手工记录本次密码并检查 data/ 目录权限）"
        return 1
    fi
    if chmod 600 "$file" 2>/dev/null; then
        log_info "初始密码已写入 $file 并设为 0600（明文，首次登录后请删除）"
        return 0
    fi
    log_warn "chmod 600 $file 失败，该明文密码文件可能仍可被其他用户读取！请手工执行: chmod 600 $file"
    return 1
}

confirm() {
    if [ "$SILENT_MODE" = "true" ]; then
        return 0
    fi
    local msg="$1"
    if [ "$YF_LANG" = "en" ] && [ -n "$2" ]; then
        msg="$2"
    fi
    local prompt="请输入 [yes/no]: "
    if [ "$YF_LANG" = "en" ]; then
        prompt="Please enter [yes/no]: "
    fi
    local response="no"
    echo -e "\n${BOLD}${YELLOW}$msg${PLAIN}"
    if [ -t 0 ]; then
        read -p "$prompt" response
    else
        printf "%s" "$prompt"
        read response < /dev/tty 2>/dev/null || response="no"
    fi
    [ "$response" = "yes" ] || [ "$response" = "y" ]
}

# 获取最新的正式版 Release Tag
get_latest_release_tag() {
    local repo_url=$(get_github_url "${GIT_REPO_BASE:-https://github.com/clhome/bt_simple.git}")
    local latest_tag=""
    
    # 优先解析 repo 用户名/仓库名以调用 GitHub API
    local repo_name="clhome/bt_simple"
    if [[ "$GIT_REPO" == *"github.com"* ]]; then
        repo_name=$(echo "$GIT_REPO" | sed -E 's|.*/github.com/||; s|\.git$||')
    fi

    # 1. 尝试使用统一的 GitHub API 获取
    if type github_api_get >/dev/null 2>&1; then
        latest_tag=$(github_api_get "https://api.github.com/repos/${repo_name}/releases/latest" 2>/dev/null | grep '"tag_name":' | head -n 1 | awk -F '"' '{print $4}')
    fi

    # 2. 如果 API 获取失败，则降级使用 git ls-remote 获取
    if [ -z "$latest_tag" ]; then
        latest_tag=$(git ls-remote --tags --refs "$repo_url" 2>/dev/null | awk -F/ '{print $NF}' | grep -E '^v?[0-9]+\.[0-9]+\.[0-9]+' | sort -V | tail -n 1)
    fi

    echo "$latest_tag"
}

# acme.sh 固定版本 + 发布物校验（供应链可信 P0-4）。
#   固定到具体 tag 的官方源码包，下载后必须先 sha256 校验通过才执行安装；
#   校验和为空或校验失败一律**拒绝执行**（fail-closed），不再有「下载脚本后直接管道执行」的安装方式。
#   升级步骤：改 YF_ACME_VERSION 后，用
#     curl -sSLf -o acme.tar.gz https://github.com/acmesh-official/acme.sh/archive/refs/tags/<ver>.tar.gz
#     sha256sum acme.tar.gz
#   重新计算并同步 YF_ACME_SHA256（下表为 2026-10 实测值，如官方重打包则需更新）。
YF_ACME_VERSION="${YF_ACME_VERSION:-3.1.6}"
YF_ACME_SHA256="${YF_ACME_SHA256:-0d3f9000ac44a6331314742a88c475f79134e24fc991997883652adc59efc486}"

# 计算文件 sha256（优先 sha256sum，退化 shasum/openssl，覆盖精简系统与 macOS）
yf_sha256_file() {
    local f="$1"
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$f" 2>/dev/null | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$f" 2>/dev/null | awk '{print $1}'
    elif command -v openssl >/dev/null 2>&1; then
        openssl dgst -sha256 "$f" 2>/dev/null | awk '{print $NF}'
    else
        echo ""
    fi
}

install_acme() {
    if [ -d /root/.acme.sh ]; then
        return 0
    fi
    log_info "安装 acme.sh（固定版本 v${YF_ACME_VERSION}，sha256 校验后执行）..."
    local acme_url="https://github.com/acmesh-official/acme.sh/archive/refs/tags/${YF_ACME_VERSION}.tar.gz"
    local acme_tar="$YF_TMP_DIR/acme.sh-${YF_ACME_VERSION}.tar.gz"

    # 下载（直连 + 代理加速）：优先统一网络库，其次引导下载器；只下载、不执行。
    local acme_downloaded=false
    if type github_download >/dev/null 2>&1; then
        log_info "正在使用统一网络库下载 acme.sh ..."
        github_download "$acme_tar" "$acme_url" 30 && acme_downloaded=true
    fi
    if [ "$acme_downloaded" = "false" ]; then
        yf_bootstrap_download "$acme_tar" "$acme_url" 60 && acme_downloaded=true
    fi
    if [ "$acme_downloaded" = "false" ]; then
        log_error "acme.sh 下载失败（固定版本 v${YF_ACME_VERSION}）。"
        log_error "  请检查网络/代理，或手动安装 acme.sh 后重试。"
        return 1
    fi

    # 校验：哈希未配置或校验失败一律拒绝执行（fail-closed）。
    if [ -z "$YF_ACME_SHA256" ]; then
        log_error "未配置 acme.sh 校验和（YF_ACME_SHA256 为空），拒绝执行未校验的安装包。"
        log_error "  请显式设置 YF_ACME_SHA256=<sha256>，或手动安装 acme.sh。"
        rm -f "$acme_tar"
        return 1
    fi
    local acme_actual
    acme_actual=$(yf_sha256_file "$acme_tar")
    if [ "$acme_actual" != "$YF_ACME_SHA256" ]; then
        log_error "acme.sh sha256 校验失败：期望 ${YF_ACME_SHA256}，实际 ${acme_actual:-<读取失败>}。"
        log_error "  已拒绝执行该安装包（供应链 fail-closed）。"
        rm -f "$acme_tar"
        return 1
    fi
    log_info "acme.sh sha256 校验通过，开始安装..."

    mkdir -p "$YF_TMP_DIR/acme-src"
    if ! tar -zxf "$acme_tar" -C "$YF_TMP_DIR/acme-src" --strip-components=1 2>/dev/null; then
        log_error "acme.sh 解压失败，已中止安装。"
        rm -rf "$YF_TMP_DIR/acme-src" "$acme_tar"
        return 1
    fi
    ( cd "$YF_TMP_DIR/acme-src" && ./acme.sh --install -m my@example.com 2>/dev/null )
    rm -rf "$YF_TMP_DIR/acme-src" "$acme_tar"

    if [ -d /root/.acme.sh ]; then
        /root/.acme.sh/acme.sh --set-default-ca --server letsencrypt
    fi
    return 0
}

check_root() {
    if [ "$EUID" -ne 0 ]; then
        log_error "请以 root 身份运行此脚本!"
        exit 1
    fi
}

detect_os() {
    _os=$(uname)
    if [ "$_os" = "Darwin" ]; then
        OSNAME='macos'
    elif grep -Eqi "openSUSE" /etc/*-release 2>/dev/null; then OSNAME='opensuse'
    elif grep -Eqi "FreeBSD" /etc/*-release 2>/dev/null; then OSNAME='freebsd'
    elif grep -Eqi "EulerOS|openEuler" /etc/*-release 2>/dev/null; then OSNAME='euler'
    elif grep -Eqi "CentOS" /etc/*-release 2>/dev/null; then OSNAME='rhel'
    elif grep -Eqi "Rocky" /etc/*-release 2>/dev/null; then OSNAME='rhel'
    elif grep -Eqi "AlmaLinux" /etc/*-release 2>/dev/null; then OSNAME='rhel'
    elif grep -Eqi "Fedora" /etc/*-release 2>/dev/null; then OSNAME='rhel'
    elif grep -Eqi "Red Hat" /etc/*-release 2>/dev/null; then OSNAME='rhel'
    elif grep -Eqi "Amazon Linux" /etc/*-release 2>/dev/null; then OSNAME='amazon'
    elif grep -Eqi "Debian" /etc/*-release 2>/dev/null; then OSNAME='debian'
    elif grep -Eqi "Ubuntu" /etc/*-release 2>/dev/null; then OSNAME='ubuntu'
    elif grep -Eqi "Alpine" /etc/*-release 2>/dev/null; then OSNAME='alpine'
    else OSNAME='unknow'
    fi
    log_info "检测到操作系统: ${OSNAME}"
}

check_architecture() {
    log_info "检测系统架构..."
    local is64bit=$(getconf LONG_BIT)
    if [ "${is64bit}" != '64' ]; then
        log_error "抱歉，当前面板不支持32位系统，请使用64位系统！"
        exit 1
    fi
}

check_system_resources() {
    log_info "检测系统资源..."
    local mem_total=$(LC_ALL=C free -m | grep Mem | awk '{print $2}')
    if [ "${mem_total}" -lt "450" ]; then
        log_error "当前服务器内存为: ${mem_total}MB"
        log_error "检测到当前服务器内存小于450MB，无法继续安装面板！"
        log_error "建议更换内存大于等于512MB的服务器。"
        exit 1
    fi

    local root_disk_space=$(df -m | grep '/$' | awk '{print $4}')
    if [ -n "${root_disk_space}" ] && [ "${root_disk_space}" -le 400 ]; then
        log_error "系统盘(/)剩余空间不足400M，无法继续安装！"
        exit 1
    fi

    local www_disk_space=$(df -m | grep '/www$' | awk '{print $4}')
    if [ -n "${www_disk_space}" ] && [ "${www_disk_space}" -le 400 ]; then
        log_error "/www盘剩余空间不足400M，无法继续安装！"
        exit 1
    fi
}

check_os_version() {
    log_info "检查系统版本支持情况..."
    if [ -f /etc/redhat-release ]; then
        if grep -qE ' 6\.' /etc/redhat-release; then
            log_error "CentOS 6 官方已停止支持，不支持安装面板，请更换 CentOS 7/8/9 或其它系统。"
            exit 1
        fi
    fi

    if grep -qi "Ubuntu" /etc/issue 2>/dev/null; then
        local ubuntu_ver=$(cat /etc/issue | grep -i Ubuntu | awk '{print $2}' | cut -f 1 -d '.')
        if [ -n "${ubuntu_ver}" ] && [ "${ubuntu_ver}" -lt "16" ]; then
            log_error "Ubuntu ${ubuntu_ver} 官方已停止支持，不支持安装面板，建议更换 Ubuntu 20/22/24。"
            exit 1
        fi
    fi
    
    if grep -qi "Debian" /etc/issue 2>/dev/null; then
        local debian_ver=$(cat /etc/issue | grep -i Debian | awk '{print $3}')
        if [ -n "${debian_ver}" ] && [ "${debian_ver}" -lt "10" ]; then
            log_error "Debian ${debian_ver} 官方已停止支持，不支持安装面板，建议更换 Debian 11/12。"
            exit 1
        fi
    fi
}

fix_apt_lock() {
    if ! command -v apt-get >/dev/null 2>&1; then
        return 0
    fi
    
    log_info "检查 apt/dpkg 锁状态..."
    local wait=0
    while fuser /var/lib/dpkg/lock >/dev/null 2>&1 || \
          fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || \
          fuser /var/lib/apt/lists/lock >/dev/null 2>&1 || \
          fuser /var/cache/apt/archives/lock >/dev/null 2>&1; do
        
        if [ ${wait} -eq 0 ]; then
            log_warn "检测到 apt/dpkg 正在使用中，等待完成..."
        fi
        
        [ ${wait} -ge 60 ] && break
        sleep 3
        wait=$((wait + 3))
    done
    
    if fuser /var/lib/dpkg/lock >/dev/null 2>&1 || \
       fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || \
       fuser /var/lib/apt/lists/lock >/dev/null 2>&1 || \
       fuser /var/cache/apt/archives/lock >/dev/null 2>&1; then
        
        log_warn "强制清理 apt/dpkg 锁..."
        pkill -9 unattended-upgr 2>/dev/null
        pkill -9 apt-get 2>/dev/null
        pkill -9 apt 2>/dev/null
        pkill -9 dpkg 2>/dev/null
        sleep 1
        
        rm -f /var/lib/dpkg/lock-frontend
        rm -f /var/lib/dpkg/lock
        rm -f /var/lib/apt/lists/lock
        rm -f /var/cache/apt/archives/lock
        
        log_info "修复 dpkg 状态..."
        dpkg --configure -a 2>/dev/null || true
        apt-get install -f -y 2>/dev/null || true
    fi
    return 0
}

setup_domestic_mirrors() {
    if ! check_china; then
        return 0
    fi

    log_info "检测到中国大陆网络，配置全局加速镜像源..."

    # 配置 pip 国内镜像 (全局加速后续的 Python 依赖安装)
    mkdir -p ~/.pip
    if [ ! -f ~/.pip/pip.conf ] || ! grep -q "aliyun" ~/.pip/pip.conf 2>/dev/null; then
        cat > ~/.pip/pip.conf <<EOF
[global]
index-url = https://mirrors.aliyun.com/pypi/simple/
[install]
trusted-host = mirrors.aliyun.com
EOF
        log_info "已配置 pip 阿里云加速源"
    fi

    # 配置系统 APT 源加速 (Ubuntu/Debian: 传统 sources.list 及 deb822 格式)
    if command -v apt-get >/dev/null 2>&1; then
        local apt_modified=false
        local sources_list="/etc/apt/sources.list"
        local deb822_files=(/etc/apt/sources.list.d/debian.sources /etc/apt/sources.list.d/ubuntu.sources)

        # 1. 传统 sources.list 处理
        if [ -f "$sources_list" ]; then
            local current_source=$(grep ^deb "$sources_list" 2>/dev/null | head -n 1 | sed -E 's|^[^ ]+ https?://([^/]+).*|\1|')
            if [[ "$current_source" == *"archive.ubuntu.com"* || "$current_source" == *"security.ubuntu.com"* || "$current_source" == *"deb.debian.org"* || "$current_source" == *"security.debian.org"* ]] || grep -qE "(deb\.debian\.org|security\.debian\.org|archive\.ubuntu\.com|security\.ubuntu\.com)" "$sources_list" 2>/dev/null; then
                log_info "当前传统 APT 源包含慢速官方源，正在切换至阿里云镜像..."
                \cp -rpa "$sources_list" "${sources_list}.btbackup"
                sed -i "s/archive.ubuntu.com/mirrors.aliyun.com/g" "$sources_list"
                sed -i "s/security.ubuntu.com/mirrors.aliyun.com/g" "$sources_list"
                sed -i "s/deb.debian.org/mirrors.aliyun.com/g" "$sources_list"
                sed -i "s/security.debian.org/mirrors.aliyun.com/g" "$sources_list"
                apt_modified=true
            fi
        fi

        # 2. deb822 格式处理 (Debian 13 trixie / Ubuntu 24.04+)
        for d822 in "${deb822_files[@]}"; do
            if [ -f "$d822" ]; then
                if grep -qE "(deb\.debian\.org|security\.debian\.org|archive\.ubuntu\.com|security\.ubuntu\.com)" "$d822" 2>/dev/null; then
                    log_info "当前 deb822 APT 源 ($d822) 包含慢速官方源，正在切换至阿里云镜像..."
                    \cp -rpa "$d822" "${d822}.btbackup"
                    sed -i "s/archive.ubuntu.com/mirrors.aliyun.com/g" "$d822"
                    sed -i "s/security.ubuntu.com/mirrors.aliyun.com/g" "$d822"
                    sed -i "s/deb.debian.org/mirrors.aliyun.com/g" "$d822"
                    sed -i "s/security.debian.org/mirrors.aliyun.com/g" "$d822"
                    apt_modified=true
                fi
            fi
        done

        if [ "$apt_modified" = "true" ]; then
            apt-get update -y -o Acquire::Languages=none >/dev/null 2>&1
            if [ $? -eq 0 ]; then
                log_info "APT 加速源配置完成"
            else
                log_warn "APT 源更新遇到问题，已回滚源配置..."
                if [ -f "${sources_list}.btbackup" ]; then
                    \cp -rpa "${sources_list}.btbackup" "$sources_list"
                fi
                for d822 in "${deb822_files[@]}"; do
                    if [ -f "${d822}.btbackup" ]; then
                        \cp -rpa "${d822}.btbackup" "$d822"
                    fi
                done
                apt-get update -y -o Acquire::Languages=none >/dev/null 2>&1
            fi
        fi
    fi
}

install_basic_deps() {
    setup_domestic_mirrors
    fix_apt_lock
    log_info "安装基础依赖..."
    if command -v apt >/dev/null 2>&1; then
        apt install -y wget curl zip unzip tar git cron >/dev/null 2>&1
    elif command -v yum >/dev/null 2>&1; then
        yum install -y wget curl zip unzip tar git crontabs >/dev/null 2>&1
    elif command -v apk >/dev/null 2>&1; then
        apk add wget curl zip unzip tar git >/dev/null 2>&1
    fi
    
    # 二次验证依赖是否安装成功
    local missing_tools=""
    for tool in wget curl zip unzip tar git; do
        if ! command -v $tool >/dev/null 2>&1; then
            missing_tools="$missing_tools $tool"
        fi
    done
    if [ -n "$missing_tools" ]; then
        log_error "基础依赖安装失败，缺少工具:$missing_tools"
        log_error "这通常是因为系统源不可用或网络问题。请尝试手动修复系统源后重试。"
        exit 1
    fi
}

set_panel_version() {
    log_info "设置面板版本号..."
    local final_ver=""
    
    # 0. 如果是执行远端最新版本升级，优先使用该版本
    if [ "$IS_UPDATING_TO_LATEST" = "true" ] && [ -n "$LATEST_REMOTE_VER" ]; then
        final_ver="$LATEST_REMOTE_VER"
    fi
    
    # 0.5 如果是在全新安装/迁移中，自动匹配到了正式版 Release 标签，则优先使用它
    if [ -z "$final_ver" ] && [ -n "${GIT_BRANCH:-}" ]; then
        if echo "$GIT_BRANCH" | grep -Eq '^v?[0-9]+\.[0-9]+\.[0-9]+'; then
            final_ver=$(echo "$GIT_BRANCH" | sed 's/^v//')
            log_info "从当前克隆的发布标签 ($GIT_BRANCH) 中解析版本号..."
        fi
    fi

    # 尝试同步修改 version.py 的硬编码，以防原始文件内容未更新导致读取错误
    if [ -n "$final_ver" ] && [ -f ${PANEL_DIR}/web/version.py ]; then
        sed -i "s/^[[:space:]]*APP_VERSION[[:space:]]*=.*/APP_VERSION = '${final_ver}'/" ${PANEL_DIR}/web/version.py
    fi
    
    # 1. 优先尝试从本地已下载覆盖的 web/version.py 中解析硬编码版本（最稳健的离线方案）
    if [ -z "$final_ver" ] && [ -f ${PANEL_DIR}/web/version.py ]; then
        final_ver=$(grep -E '^[[:space:]]*APP_VERSION[[:space:]]*=' ${PANEL_DIR}/web/version.py | awk -F '=' '{print $2}' | tr -d "[:space:]'\"")
    fi
    
    # 2. 如果本地解析失败，且网络畅通，则尝试从远端获取 latest release 作为兜底
    if [ -z "$final_ver" ]; then
        local latest_ver=$(get_latest_release_tag)
        if [ -n "$latest_ver" ]; then
            final_ver="$latest_ver"
        fi
    fi
    
    # 3. 最终写入 .version 文件
    if [ -n "$final_ver" ]; then
        # 确保去掉可能包含的 v 前缀
        final_ver=$(echo "$final_ver" | sed 's/^v//')
        echo "$final_ver" > ${PANEL_DIR}/.version
        log_info "当前已写入 .version 版本号: ${final_ver}"
    else
        log_warn "未能成功获取到版本号，使用默认硬编码显示"
    fi
}

# ---------- 环境检测 ----------
detect_environment() {
    HAS_YF=false
    HAS_MW=false
    HAS_BT=false

    if [ -d "$PANEL_DIR" ] && [ -f "$PANEL_DIR/cli.sh" ]; then
        HAS_YF=true
    fi
    if [ -d "$LEGACY_PANEL_DIR" ] && [ -f "$LEGACY_PANEL_DIR/cli.sh" ] && [ ! -L "$LEGACY_PANEL_DIR" ]; then
        HAS_MW=true
    fi
    if [ -d "$BT_DIR" ] && { [ -f "$BT_DIR/BT-Panel" ] || [ -f "$BT_DIR/main.py" ]; }; then
        HAS_BT=true
    fi
}

show_banner() {
    clear
    echo -e '+---------------------------------------------------+'
    echo -e '|                                                   |'
    echo -e '|   =============================================   |'
    echo -e '|                                                   |'
    if [ "$YF_LANG" = "en" ]; then
        echo -e '|         Yufeng Panel Deployment Tool              |'
    else
        echo -e '|          御风面板 bt_simple一键部署工具             |'
    fi
    echo -e '|                                                   |'
    echo -e '|   =============================================   |'
    echo -e '|                                                   |'
    echo -e '+---------------------------------------------------+'
    echo ""
    if [ "$YF_LANG" = "en" ]; then
        echo -e "  System Time: ${BLUE}$(date '+%Y-%m-%d %H:%M:%S')${PLAIN}"
        echo -e "  OS Detected: ${BLUE}${OSNAME}${PLAIN}"
    else
        echo -e "  系统时间: ${BLUE}$(date '+%Y-%m-%d %H:%M:%S')${PLAIN}"
        echo -e "  操作系统: ${BLUE}${OSNAME}${PLAIN}"
    fi
    echo ""
}

# =====================================================================
# 备份功能
# =====================================================================
backup_mdserver_web() {
    mkdir -p $BACKUP_DIR
    if $HAS_YF; then
        log_info "备份 yufeng_panel 面板..."
        tar -czf ${BACKUP_DIR}/yufeng_panel-${TIMESTAMP}.tar.gz \
            --exclude='yufeng_panel/bin' \
            --exclude='yufeng_panel/lib' \
            --exclude='yufeng_panel/lib64' \
            --exclude='yufeng_panel/include' \
            -C /www/server yufeng_panel 2>/dev/null
        log_info "备份完成: ${BACKUP_DIR}/yufeng_panel-${TIMESTAMP}.tar.gz"
    else
        log_info "备份 mdserver-web 面板..."
        tar -czf ${BACKUP_DIR}/mdserver-web-${TIMESTAMP}.tar.gz \
            --exclude='mdserver-web/bin' \
            --exclude='mdserver-web/lib' \
            --exclude='mdserver-web/lib64' \
            --exclude='mdserver-web/include' \
            -C /www/server mdserver-web 2>/dev/null
        log_info "备份完成: ${BACKUP_DIR}/mdserver-web-${TIMESTAMP}.tar.gz"
    fi

    if [ -f ${PANEL_DIR}/data/system.db ]; then
        cp ${PANEL_DIR}/data/system.db ${BACKUP_DIR}/system.db.${TIMESTAMP}.bak
    fi
}

# =====================================================================
# 面板库结构对齐（自愈）
# =====================================================================
# 为什么升级流程要**显式**跑一次，而不是只靠面板启动时的自动自愈：
#   `web/thisdb/__init__.py` 在导入时会跑 `ensure_schema()`，但那要求
#   面板（或 panel_task）**能启动**。一旦升级后启动失败（依赖缺失、
#   配置损坏……），自愈就不会发生，用户会卡在「库结构半残 + 面板起不来」
#   的双重故障里，而且看不出原因。
#   在升级流程里先对齐一次，能让「用户无感升级」不依赖启动是否成功。
#
# 用法：
#   align_panel_db          对齐结构（幂等，失败不阻断升级）
#   align_panel_db --check  只读诊断（不写入），用于排查
# =====================================================================
align_panel_db() {
    local mode="${1:-apply}"
    if [ ! -f "${PANEL_DIR}/web/core/migrations/__init__.py" ]; then
        log_warn "未找到自愈迁移模块（老版本代码？），跳过库结构对齐"
        return 0
    fi

    if [ "$mode" = "--check" ]; then
        log_info "面板库结构诊断（只读）..."
    else
        log_info "正在对齐面板数据库结构（自愈）..."
    fi

    cd "${PANEL_DIR}" || return 1
    YF_PANEL_DIR="${PANEL_DIR}" YF_DB_MODE="${mode}" python3 - <<'YF_DB_PY' || {
import os
import sys

panel_dir = os.environ.get('YF_PANEL_DIR', os.getcwd())
sys.path.insert(0, os.path.join(panel_dir, 'web'))

try:
    from core.migrations import ensure_schema, format_report, get_status
    mode = os.environ.get('YF_DB_MODE', 'apply')
    if mode == '--check':
        st = get_status()
        print('[db] 库路径   : %s' % st['db_path'])
        print('[db] 库存在   : %s' % st['exists'])
        print('[db] 结构版本 : %s' % st['version'])
        print('[db] 缺表     : %s' % (st['missing_tables'] or '无'))
        print('[db] 缺列     : %s' % (st['missing_columns'] or '无'))
        print('[db] 缺索引   : %s' % (st['missing_indexes'] or '无'))
        for e in st['errors']:
            print('[db] 错误     : %s' % e)
        # 只读诊断：有缺失则以非 0 退出，便于脚本判断
        sys.exit(1 if (st['missing_tables'] or st['missing_columns'] or st['errors']) else 0)
    else:
        report = ensure_schema()
        for line in format_report(report):
            print('[db] %s' % line)
        if report.get('errors'):
            print('[db] 迁移存在错误，已留标记；面板启动时会自动重试')
except Exception as exc:
    # 自愈失败绝不阻断升级：面板启动时还会再试一次
    print('[db] 自愈调用异常（不影响升级，启动时会重试）: %s' % exc)
YF_DB_PY
        log_warn "面板库自愈未正常完成（不影响升级；面板启动时会自动重试）"
    }
    return 0
}

# =====================================================================
# 回滚到上一次升级前的版本
# =====================================================================
# 备份由 `backup_mdserver_web()` 在**升级前**自动生成，
# 归档内容为 `-C /www/server yufeng_panel`，因此已包含：
#   * 面板代码（web/ scripts/ panel_task.py ...）
#   * 面板自身数据（data/panel.db、data/*.pl）
#   * 已安装的插件目录 plugins/
# 设计要点：
#   1. 回滚**本身也要可回滚** —— 解压前先把当前状态另存一份。
#   2. 解压失败不得把现场搞得更坏：失败则原样启动并报错。
#   3. 预存文件用 `yufeng_panel.prerollback.<ts>.tar.gz`（点号分隔），
#      不匹配 `yufeng_panel-*`，避免「再回滚一次」时误选到回滚后的状态。
rollback_panel() {
    mkdir -p $BACKUP_DIR

    local backup_file=$(ls -t ${BACKUP_DIR}/yufeng_panel-*.tar.gz 2>/dev/null | head -1)
    if [ -z "$backup_file" ]; then
        log_error "未找到面板升级备份（${BACKUP_DIR}/yufeng_panel-*.tar.gz），无法回滚。"
        log_error "提示：只有通过本脚本升级过的面板才会自动生成备份。"
        return 1
    fi

    if [ -f "${PANEL_DIR}/.version" ]; then
        log_info "当前版本: $(cat ${PANEL_DIR}/.version | tr -d '\r\n ')"
    fi
    log_info "将回滚到备份: $backup_file"

    # 1) 先把当前状态另存一份，保证「回滚」这个动作本身可撤销
    local ts=$(date +%Y%m%d%H%M%S)
    local pre_rollback="${BACKUP_DIR}/yufeng_panel.prerollback.${ts}.tar.gz"
    log_info "先保存当前状态: $pre_rollback"
    tar -czf "$pre_rollback" \
        --exclude='yufeng_panel/bin' \
        --exclude='yufeng_panel/lib' \
        --exclude='yufeng_panel/lib64' \
        --exclude='yufeng_panel/include' \
        -C /www/server yufeng_panel 2>/dev/null

    # 2) 停服 -> 解压覆盖 -> 起服
    stop_panel
    log_info "正在解压备份覆盖当前代码与数据..."
    if ! tar -xzf "$backup_file" -C /www/server 2>/dev/null; then
        log_error "备份解压失败！未对现有代码做进一步破坏，正在重新启动面板..."
        log_error "请手动检查归档完整性: $backup_file"
        start_panel
        return 1
    fi

    chmod 755 ${PANEL_DIR}/data 2>/dev/null
    chmod 755 ${PANEL_DIR}/cli.sh 2>/dev/null
    start_panel

    if [ -f "${PANEL_DIR}/.version" ]; then
        log_info "回滚后版本: $(cat ${PANEL_DIR}/.version | tr -d '\r\n ')"
    fi
    log_info "回滚完成。"
    log_info "如需撤销本次回滚，可手动解压: $pre_rollback"
    return 0
}

backup_bt_panel() {
    log_info "备份宝塔面板..."
    mkdir -p $BACKUP_DIR

    tar -czf ${BACKUP_DIR}/bt-panel-${TIMESTAMP}.tar.gz \
        -C /www/server panel 2>/dev/null

    if [ -f ${BT_DIR}/data/default.db ]; then
        cp ${BT_DIR}/data/default.db ${BACKUP_DIR}/bt_default.db.${TIMESTAMP}.bak
    fi
    log_info "备份完成: ${BACKUP_DIR}/bt-panel-${TIMESTAMP}.tar.gz"
}

# =====================================================================
# 回滚功能
# =====================================================================
# =====================================================================
# 回滚到「迁移前布局」（mdserver-web 物理目录 + /usr/bin/mw）
#
# 只认 mdserver-web-*.tar.gz：那份归档的根目录就是 `mdserver-web/`，解压到 /www/server
# 正好还原迁移前的样子。历史 bug：这里**优先挑 yufeng_panel-*.tar.gz**，于是先把物理
# 目录搬回 mdserver-web、再解压出 /www/server/yufeng_panel —— mdserver-web 缺 web/
# 起不来、数据还分成两份。要回退到「上一次升级前」请用 `deploy.sh rollback`（它只解压
# 覆盖、不搬目录），两条路径现在的分工是：
#   * 回滚「布局」（新面板 -> 老面板）  = rollback_yufeng_panel / `deploy.sh rollback_mw`
#   * 回滚「版本」（升级失败退上一版）  = rollback_panel / `deploy.sh rollback` / `rollback_yf`
# 本函数**不自建回滚网就不是回滚**：先把当前状态存一份 prerollback（点号分隔命名，
# 避免被 rollback_panel 的 `yufeng_panel-*.tar.gz` 通配误选）。
# =====================================================================
rollback_yufeng_panel() {
    local backup_file
    local target_legacy_dir="$LEGACY_PANEL_DIR"
    local ts

    backup_file=$(pick_legacy_backup)
    if [ -z "$backup_file" ]; then
        log_error "未找到迁移前备份（${BACKUP_DIR}/mdserver-web-*.tar.gz），无法还原 mdserver-web 布局"
        log_error "若只想回退到上一次升级前的版本，请执行: bash $0 rollback"
        return 1
    fi
    log_warn "将回滚到【迁移前】的 mdserver-web 布局：$(basename "$backup_file")"
    log_warn "  备份时间: $(date -r "$backup_file" '+%Y-%m-%d %H:%M:%S' 2>/dev/null || echo '未知')"
    log_warn "  注意：该备份之后产生的面板数据（站点 / 计划任务 / 设置）不会保留"
    stop_panel

    # 先把当前状态另存一份，保证「回滚」这个动作本身可撤销
    if [ -d "$PANEL_DIR" ] && [ ! -L "$PANEL_DIR" ]; then
        ts=$(date +%Y%m%d%H%M%S)
        mkdir -p "$BACKUP_DIR"
        if tar -czf "${BACKUP_DIR}/yufeng_panel.prerollback.${ts}.tar.gz" \
            --exclude='yufeng_panel/bin' --exclude='yufeng_panel/lib' \
            --exclude='yufeng_panel/lib64' --exclude='yufeng_panel/include' \
            -C /www/server yufeng_panel 2>/dev/null; then
            log_info "已保存回滚前的当前状态: ${BACKUP_DIR}/yufeng_panel.prerollback.${ts}.tar.gz"
        else
            log_warn "回滚前状态备份失败（继续，但本次回滚将不可撤销）"
        fi
    fi

    # 清除向下兼容的软链接，将物理目录还原为 mdserver-web
    if [ -L "$LEGACY_PANEL_DIR" ]; then
        rm -f "$LEGACY_PANEL_DIR"
    fi
    if [ -d "$PANEL_DIR" ] && [ ! -L "$PANEL_DIR" ]; then
        log_info "恢复物理目录: ${PANEL_DIR} -> ${LEGACY_PANEL_DIR}"
        if ! mv "$PANEL_DIR" "$LEGACY_PANEL_DIR"; then
            log_error "物理目录还原失败，已中止（${PANEL_DIR} 仍在原位）"
            return 1
        fi
    fi

    # 清理物理目录下的新版代码文件。
    # 为什么必须删而不是靠 tar 覆盖：`tar -xzf` 只覆盖归档里**有**的文件，不会删掉目标里
    # 多出来的文件。新版是 `web/core/yf/` 包、老版是 `web/core/yf.py` 模块，两者并存会让
    # `import core.yf` 解析到错误的那一份（老面板起来后行为诡异）；`panel_task.py` /
    # `panel_tools.py` 同理（老版本叫 `tools.py`）。
    if [ ! -d "$target_legacy_dir" ]; then
        log_error "找不到 ${target_legacy_dir}，无法清理新版代码，已中止（未解压备份）"
        return 1
    fi
    rm -rf "${target_legacy_dir}/web" "${target_legacy_dir}/panel_task.py" "${target_legacy_dir}/panel_tools.py"

    # 解压备份还原老代码
    if ! tar -xzf "$backup_file" -C /www/server; then
        log_error "备份解压失败，已中止: $backup_file"
        return 1
    fi

    # 解压后必须回读确认：归档不完整时**立刻报错**，而不是等用户去启动时才发现
    # （之前“半残”状态的痛点就是没人知道到底缺了什么）。
    if [ ! -d "${target_legacy_dir}/web" ] || [ ! -f "${target_legacy_dir}/cli.sh" ]; then
        log_error "备份解压后 ${target_legacy_dir} 仍不完整（缺 web/ 或 cli.sh），请检查归档: $backup_file"
        return 1
    fi

    # 还原系统数据库
    local db_bak=$(ls -t ${BACKUP_DIR}/system.db.*.bak 2>/dev/null | head -1)
    if [ -n "$db_bak" ]; then
        cp "$db_bak" ${target_legacy_dir}/data/system.db
    fi

    # 动态修补老旧 monitor.py 中的 int(None) 崩溃 bug
    local monitor_py="${target_legacy_dir}/web/utils/system/monitor.py"
    if [ -f "$monitor_py" ]; then
        sed -i 's/return int(monitor_day)/if not monitor_day: monitor_day = 30\n        return int(monitor_day)/g' "$monitor_py"
        log_info "已自动修补老旧 monitor.py 中的 int(None) 异常问题"
    fi

    # 恢复原 CLI 软链接
    local mw_init_script=""
    if [ -d "/etc/rc.d/init.d" ]; then
        mw_init_script="/etc/rc.d/init.d/mw"
    else
        mw_init_script="/etc/init.d/mw"
    fi
    if [ -f "$mw_init_script" ]; then
        ln -sf "$mw_init_script" /usr/bin/mw
        log_info "已恢复 CLI 软链接 /usr/bin/mw -> $mw_init_script"
    fi

    # 启动恢复后的老面板服务
    log_info "正在启动恢复后的老面板服务..."
    if [ -f "$mw_init_script" ]; then
        "$mw_init_script" start
    elif [ -f "${target_legacy_dir}/cli.sh" ]; then
        cd ${target_legacy_dir} && bash cli.sh start
    fi
    log_info "回滚完成!"
}

rollback_bt_panel() {
    local backup_file=$(ls -t ${BACKUP_DIR}/bt-panel-*.tar.gz 2>/dev/null | head -1)
    if [ -z "$backup_file" ]; then
        log_error "未找到宝塔面板备份文件!"
        return 1
    fi
    log_info "从备份恢复宝塔面板: $backup_file"

    # 停止 bt_simple
    stop_panel

    # 清理 bt_simple 安装（如果存在）
    if [ -d ${PANEL_DIR} ]; then
        rm -rf ${PANEL_DIR}
    fi

    # 恢复宝塔目录（从 .bak 目录恢复）
    local bak_dir=$(ls -td ${BT_DIR}.bak.* 2>/dev/null | head -1)
    if [ -n "$bak_dir" ] && [ -d "$bak_dir" ]; then
        mv "$bak_dir" ${BT_DIR}
        log_info "已恢复宝塔面板目录: $bak_dir -> ${BT_DIR}"
    else
        # 从 tar 包恢复
        tar -xzf "$backup_file" -C /www/server
    fi

    # 恢复宝塔自启并启动
    if command -v systemctl >/dev/null 2>&1; then
        systemctl enable bt 2>/dev/null
    fi
    if [ -f /etc/init.d/bt ]; then
        /etc/init.d/bt start
    fi

    # 移除 mw/bs 命令链接
    rm -f /usr/bin/mw 2>/dev/null
    rm -f /usr/bin/bs 2>/dev/null

    log_info "宝塔面板回滚完成!"
}

# =====================================================================
# 服务控制
# =====================================================================
stop_panel() {
    # 停止 yufeng_panel 或 mdserver-web
    if [ -f /usr/bin/yf ]; then
        yf stop 2>/dev/null
    elif [ -f /usr/bin/mw ]; then
        mw 2 2>/dev/null
    fi

    if [ -f /etc/init.d/yf ]; then
        /etc/init.d/yf stop 2>/dev/null
    elif [ -f /etc/init.d/mw ]; then
        /etc/init.d/mw stop 2>/dev/null
    fi
    # 停止宝塔
    if [ -f /etc/init.d/bt ]; then
        /etc/init.d/bt stop 2>/dev/null
    fi
    # 精确清理残留面板进程（避免宽泛匹配宿主机其他 app:app 业务）
    ps aux | grep -E 'gunicorn -c setting\.py app:app|panel_task\.py' | grep -v grep | awk '{print $2}' | xargs -r kill -15 2>/dev/null
    sleep 1
    ps aux | grep -E 'gunicorn -c setting\.py app:app|panel_task\.py' | grep -v grep | awk '{print $2}' | xargs -r kill -9 2>/dev/null
    sleep 1
}

start_panel() {
    if [ -f ${PANEL_DIR}/cli.sh ]; then
        cd ${PANEL_DIR} && bash cli.sh start
    elif [ -f "$INIT_D_SCRIPT" ]; then
        bash "$INIT_D_SCRIPT" start
    elif [ -f /usr/bin/yf ]; then
        yf start
    elif [ -f /usr/bin/mw ]; then
        mw 3
    elif [ -f /etc/init.d/yf ]; then
        /etc/init.d/yf start
    elif [ -f /etc/init.d/mw ]; then
        /etc/init.d/mw start
    fi
}

# =====================================================================
# gunicorn 日志轮转下发（整改项 P1-9.2）
#
# 为何需要：web/setting.py 只把 gunicorn 输出指到 logs/panel.log 与
# logs/panel_error.log，仓库原本没有任何轮转配置 —— 长期运行每天都在涨，
# 小盘 VPS 迟早被面板自己的日志塞满（写满根分区 → 面板与数据库一起挂）。
#
# 真正的安装逻辑在 scripts/install/logrotate/install.sh（可单独重跑、幂等），
# 这里只负责「安装/迁移流程里叫它一声」。失败**不阻断安装**（缺 logrotate 的
# 最小系统仍应能用面板），但必须可显：输出 WARN 并落进安装日志，不静默。
# =====================================================================
install_logrotate_conf() {
    local _lg_script="${PANEL_DIR}/scripts/install/logrotate/install.sh"
    if [ ! -f "$_lg_script" ]; then
        log_warn "未找到日志轮转下发脚本（$_lg_script），本次跳过日志轮转配置"
        return 0
    fi
    # 不用 `脚本 | tee -a 日志`：管道会把脚本的退出码换成 tee 的（永远 0），
    # 真正的失败就被吞了。先收集输出与退出码，再同时上屏 + 落日志。
    local _lg_out=""
    local _lg_rc=0
    _lg_out=$(bash "$_lg_script" 2>&1) || _lg_rc=$?
    if [ -n "$_lg_out" ]; then
        printf '%s\n' "$_lg_out" >> "$LOG_FILE"
        printf '%s\n' "$_lg_out"
    fi
    if [ "$_lg_rc" -ne 0 ]; then
        log_warn "日志轮转配置下发失败（返回码 $_lg_rc），面板可继续使用；详情见 ${PANEL_DIR}/logs/logrotate_install.log ；可手动重跑：bash ${PANEL_DIR}/scripts/install/logrotate/install.sh"
    fi
    return 0
}

# =====================================================================
# 代码下载
# =====================================================================
download_code() {
    log_info "下载 bt_simple 代码..."
    rm -rf /tmp/bt_simple_deploy

    # 提前在父 Shell 中执行测速，避免子 Shell 调用导致重复测速
    if type _gh_get_best_proxy >/dev/null 2>&1; then
        _gh_get_best_proxy >/dev/null
    fi

    # 如果用户没有显式指定分支，并且当前是默认 of master，则尝试自动获取最新 release
    if [ "$GIT_BRANCH" = "master" ] && [ -z "${BT_SIMPLE_BRANCH:-}" ]; then
        log_info "尝试获取最新正式版 (Release) Tag..."
        local latest_tag=$(get_latest_release_tag)
        
        if [ -n "$latest_tag" ]; then
            export GIT_BRANCH="$latest_tag"
            log_info "获取成功，本次将从正式版 Release (${GIT_BRANCH}) 下载代码"
        else
            log_warn "获取最新 Release 失败，将回退使用 master 分支"
        fi
    fi

    # ---- 主路径：已签名发布包（供应链可信，同时把下载量从 794MB 降到 ~5MB）----
    local signed_rc=0
    yf_fetch_signed_release "$GIT_BRANCH" || signed_rc=$?
    if [ "$signed_rc" = "0" ]; then
        yf_load_download_lib_from_release
        log_info "代码下载完成（已通过发布包签名校验）"
        return 0
    fi

    # ---- 回退决策（供应链 P0-4：默认 fail-closed，绝不静默回退未验签代码）----
    if [ "$YF_REQUIRE_SIGNATURE" = "1" ]; then
        if [ "$signed_rc" = "2" ]; then
            log_error "发布公钥尚未配置（占位符），无法验证发布包签名。"
        else
            log_error "发布包验签失败。"
        fi
        log_error "已按 fail-closed 策略中止安装（YF_REQUIRE_SIGNATURE 默认为 1）。"
        log_error "  常见原因：该版本尚未发布签名包 / 网络与代理异常 / 签名文件缺失。"
        log_error "  如确需在无签名包的环境安装，可显式关闭校验（存在供应链风险）："
        log_error "      YF_REQUIRE_SIGNATURE=0 bash deploy.sh ..."
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] [SECURITY] 发布包验签未通过(signed_rc=$signed_rc)，按 fail-closed 中止安装" >> $LOG_FILE
        exit 1
    fi
    log_warn "YF_REQUIRE_SIGNATURE=0（用户显式关闭校验），回退到 git clone（未验签，存在供应链风险）。"
    log_warn "  原因通常是：该版本尚未发布签名包 / 网络与代理异常 / 签名文件缺失。"
    log_warn "  如需恢复强制验签：YF_REQUIRE_SIGNATURE=1 bash deploy.sh ..."
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [SECURITY] 用户显式设置 YF_REQUIRE_SIGNATURE=0，回退未验签 git clone（signed_rc=$signed_rc）" >> $LOG_FILE

    local download_url=$(get_github_url ${GIT_REPO})
    local clone_ret=0

    if type github_clone >/dev/null 2>&1; then
        log_info "正在使用统一克隆库从 ${GIT_REPO} 拉取代码..."
        github_clone "/tmp/bt_simple_deploy" "${GIT_REPO}" "${GIT_BRANCH}"
        clone_ret=$?
    else
        if command -v git >/dev/null 2>&1; then
            log_info "正在从 ${download_url} 拉取代码..."
            git -c advice.detachedHead=false -c http.version=HTTP/1.1 clone --depth 1 -b ${GIT_BRANCH} ${download_url} /tmp/bt_simple_deploy 2>&1 | tee -a $LOG_FILE
            clone_ret=$?
        else
            log_error "git 未安装，请先安装 git"
            exit 1
        fi
    fi

    # 双重安全锁：校验退出码，以及核心业务文件夹 'web' 是否被 Git 成功签出
    if [ $clone_ret -ne 0 ] || [ ! -d /tmp/bt_simple_deploy/web ]; then
        log_error "代码下载失败或中途断流，请检查网络或仓库地址: ${GIT_REPO}"
        rm -rf /tmp/bt_simple_deploy 2>/dev/null
        exit 1
    fi

    # 如果实际克隆的分支是 master（用户指定或网络获取失败回退），则主动为版本号同步最新 Release 编号并打上 dev 后缀标签
    if [ "$GIT_BRANCH" = "master" ] && [ -f /tmp/bt_simple_deploy/web/version.py ]; then
        log_info "正在为开发预览版注入 -dev 版本标识..."
        
        # 尝试获取远端最新正式版的版本号，让开发版基于最新正式版号 + dev
        local latest_tag=$(get_latest_release_tag)
        
        if [ -n "$latest_tag" ]; then
            local clean_ver=$(echo "$latest_tag" | sed 's/^v//' | awk -F- '{print $1}')
            sed -i "s/^[[:space:]]*APP_VERSION[[:space:]]*=.*/APP_VERSION = '${clean_ver}-dev'/" /tmp/bt_simple_deploy/web/version.py
        else
            sed -i "s/^[[:space:]]*APP_VERSION[[:space:]]*=[[:space:]]*['\"]\([^'-]*\)\(-[^']*\)\?['\"].*/APP_VERSION = '\1-dev'/" /tmp/bt_simple_deploy/web/version.py
        fi
    fi

    log_info "代码下载完成"
}

# 已安装的 OP WAF 使用独立的运行时 Lua，不会随插件源码覆盖自动更新。
# 部署后主动校准引擎并 reload，避免站点配置已关闭而旧工作进程继续拦截。
sync_op_waf_runtime_after_deploy() {
    local waf_entry="${PANEL_DIR}/plugins/op_waf/index.py"
    local waf_runtime="/www/server/op_waf/waf/config.json"
    local python_bin

    if [ ! -f "$waf_entry" ] || [ ! -f "$waf_runtime" ]; then
        return 0
    fi

    python_bin=$(panel_py_bin)
    log_info "同步 OP WAF 运行时引擎并重载 OpenResty..."
    if ! (cd "$PANEL_DIR" && "$python_bin" - <<'YF_OP_WAF_SYNC'
import sys
from web.core import yf

sys.path.insert(0, yf.getPluginDir() + '/op_waf')
import index as op_waf

if not op_waf.isOpenrestyInstalled():
    sys.exit(0)
if op_waf.setConfRestartWeb() is not True:
    sys.exit('OP WAF 运行配置重载失败，请检查 OpenResty 配置及错误日志')
YF_OP_WAF_SYNC
    ); then
        log_error "OP WAF 运行时同步失败，请检查 OpenResty 配置后手动重载"
        return 1
    fi
}

# 将代码部署到面板目录（同盘暂存 + 原子切换，防断电/满盘砖机）
deploy_code() {
    local src="/tmp/bt_simple_deploy"
    log_info "部署代码到 ${PANEL_DIR} ..."

    # 磁盘剩余空间预检（至少预留 100MB）
    local avail_kb
    avail_kb=$(df -Pk "${PANEL_DIR}" 2>/dev/null | awk 'NR==2 {print $4}')
    if [ -n "$avail_kb" ] && [ "$avail_kb" -lt 102400 ] 2>/dev/null; then
        log_error "磁盘可用空间不足 100MB（当前剩余 ${avail_kb}KB），中止代码覆盖以防升级损坏"
        return 1
    fi

    # 核心代码目录及文档：先拷贝到同盘暂存目录，再原子 mv 切换
    local CODE_ITEMS="deploy.sh web panel_task.py panel_tools.py cli.sh scripts route version.py branding.py requirements.txt README.md RELEASE_TEMPLATE.md"
    local stage_dir="${PANEL_DIR}/.deploy_staging"
    rm -rf "${stage_dir}"
    mkdir -p "${stage_dir}" || return 1

    for item in $CODE_ITEMS; do
        if [ -e "${src}/${item}" ]; then
            cp -rf "${src}/${item}" "${stage_dir}/" || { rm -rf "${stage_dir}"; return 1; }
        fi
    done

    for item in $CODE_ITEMS; do
        if [ -e "${stage_dir}/${item}" ]; then
            local target="${PANEL_DIR}/${item}"
            local old_bak="${PANEL_DIR}/.${item}.deploy_old"
            rm -rf "${old_bak}"
            if [ -e "${target}" ]; then
                mv "${target}" "${old_bak}" || { rm -rf "${stage_dir}"; return 1; }
            fi
            if mv "${stage_dir}/${item}" "${target}"; then
                rm -rf "${old_bak}"
            else
                [ -e "${old_bak}" ] && mv "${old_bak}" "${target}"
                rm -rf "${stage_dir}"
                return 1
            fi
        fi
    done
    rm -rf "${stage_dir}"

    # 安全地同步更新插件管理器
    if [ -d "${src}/plugins" ]; then
        log_info "安全地更新插件管理器..."
        # 逐个循环仓库中的插件，仅覆盖同步存在的插件，防止删掉用户自定义的其他插件
        for plugin_path in ${src}/plugins/*; do
            if [ -d "$plugin_path" ]; then
                local plugin_name=$(basename "$plugin_path")
                mkdir -p ${PANEL_DIR}/plugins/${plugin_name}
                cp -rf ${plugin_path}/* ${PANEL_DIR}/plugins/${plugin_name}/
            fi
        done
        log_info "插件管理器更新完成"
    fi

    sync_op_waf_runtime_after_deploy || return 1

    # 确保目录权限
    chmod 755 ${PANEL_DIR}/data 2>/dev/null
    chmod 755 ${PANEL_DIR}/cli.sh 2>/dev/null

    # 升级后立刻对齐库结构（不依赖面板能否成功启动）
    align_panel_db

    rm -rf /tmp/bt_simple_deploy
    log_info "代码部署完成"
}

# =====================================================================
# 面板根目录迁移：mdserver-web -> yufeng_panel（fresh_install / migrate_from_mw 共用）
#
# 为什么不能用一句 `mv $LEGACY_PANEL_DIR $PANEL_DIR`：
#   目标目录**已存在**时，GNU mv 会把源目录**塞进**目标里（变成
#   $PANEL_DIR/mdserver-web/），老 data/ plugins/ 被埋进子目录，面板随后以
#   「空库」启动 —— 用户看到的是「升级后数据全没了」（数据其实还在，但没人找得到）。
#   历史上两个入口各写了一套（fresh_install 用 cp -af 合并、migrate_from_mw 直接 mv），
#   于是同一台机器走不同入口会得到两种结果。现在统一到这里。
#
# 口径（两个入口完全一致）：
#   1) 目标不存在 -> mv：原子改名，不占额外空间；
#   2) 目标已存在 -> **不合并、不删除**：把老目录整体原样移到
#      $BACKUP_DIR/mdserver-web.legacy.<时间戳>，再建软链。
#      理由：两边都有数据时「谁覆盖谁」没有正确答案，自动合并必然丢掉一边；
#      移到备份区是可逆改名（同盘秒完成），并在日志里打印取回方法。
#   3) 无论哪条路，最后都建 $LEGACY_PANEL_DIR -> $PANEL_DIR 软链，
#      让数据库 / nginx conf / cron 里残留的旧路径继续可用。
#   返回 0 = 成功；非 0 = 已中止（此时**老目录原样留在原位**，可重跑）。
# =====================================================================
migrate_panel_dir() {
	local _src="${1:-$LEGACY_PANEL_DIR}"
	local _dst="${2:-$PANEL_DIR}"
	local _stamp
	local _aside

	# 防御：只处理「明确的面板目录」，不允许空值/根目录/上级目录（rm -rf 的前置闸门）
	case "$_src" in
		''|'/'|'/www'|'/www/server'|'.'|'..')
			log_error "拒绝处理异常面板目录: '${_src}'"
			return 1
			;;
	esac
	case "$_dst" in
		''|'/'|'/www'|'/www/server')
			log_error "拒绝迁移到异常目标目录: '${_dst}'"
			return 1
			;;
	esac

	# 已经是兼容软链（之前迁移完成过）：只校正指向，不动物理目录
	if [ -L "$_src" ]; then
		ln -sfn "$_dst" "$_src"
		log_info "旧路径已是兼容软链接，保持: ${_src} -> ${_dst}"
		return 0
	fi
	[ -d "$_src" ] || return 0

	if [ ! -e "$_dst" ]; then
		log_info "迁移物理目录 ${_src} -> ${_dst}..."
		if ! mv "$_src" "$_dst"; then
			log_error "物理目录迁移失败: ${_src} -> ${_dst}"
			return 1
		fi
	else
		_stamp=$(date +%Y%m%d%H%M%S)
		_aside="${BACKUP_DIR}/mdserver-web.legacy.${_stamp}"
		mkdir -p "$BACKUP_DIR" 2>/dev/null
		log_warn "目标目录已存在（${_dst}），为避免 mv 嵌套与数据互相覆盖，老目录整体移入备份区"
		if ! mv "$_src" "$_aside"; then
			log_error "老目录移入备份区失败，已中止（${_src} 未改动）"
			return 1
		fi
		log_info "老面板目录已原样保留: ${_aside}"
		log_info "  如需取回老数据: rm -f ${_src} && mv ${_aside} ${_src}"
	fi

	if ! ln -sfn "$_dst" "$_src"; then
		log_error "创建兼容软链接失败: ${_src} -> ${_dst}"
		return 1
	fi
	log_info "已创建向下兼容的软链接: ${_src} -> ${_dst}"
	return 0
}

# 选择「迁移前」备份：**只有 mdserver-web-*.tar.gz 才是迁移前布局**的备份。
# 单列一个函数是为了能被守卫用例真跑：历史 bug 就是这里优先挑了 yufeng_panel-*.tar.gz，
# 于是先把物理目录搬回 mdserver-web、再把 yufeng 备份解压成 /www/server/yufeng_panel，
# 结果 mdserver-web 缺 web/ 起不来、数据还分成两份。
pick_legacy_backup() {
	ls -t "${BACKUP_DIR}"/mdserver-web-*.tar.gz 2>/dev/null | head -1
}

# =====================================================================
# 场景1: 全新安装
# =====================================================================
fresh_install() {
    log_info "===== 开始全新安装 bt_simple =====" "===== Starting fresh installation of bt_simple ====="

    # 清除旧的垃圾 CLI 命令，避免干扰新安装
    rm -f /usr/bin/yf /usr/bin/mw /usr/bin/bs

    # 如果检测到旧版的真正 mdserver-web 目录存在，且它不是一个软链接
    if [ -d "$LEGACY_PANEL_DIR" ] && [ ! -L "$LEGACY_PANEL_DIR" ]; then
        log_warn "检测到旧版 mdserver-web 面板安装目录！"
        log_info "正在自动将其迁移为 yufeng_panel 保证安装正常..."

        # 停止旧面板服务
        if [ -f "/etc/init.d/mw" ]; then
            /etc/init.d/mw stop >/dev/null 2>&1
        elif [ -f "/etc/init.d/yf" ]; then
            /etc/init.d/yf stop >/dev/null 2>&1
        fi

        # 物理目录迁移/安置 + 建兼容软链（与 migrate_from_mw 走同一个实现，
        # 避免历史上「一个入口合并、一个入口直接 mv 嵌套」的两套口径）
        if ! migrate_panel_dir "$LEGACY_PANEL_DIR" "$PANEL_DIR"; then
            log_error "目录迁移失败，请检查权限！"
            exit 1
        fi

        log_info "物理目录迁移成功: mdserver-web -> yufeng_panel"

        # ⚠️ 关键防御保护：若在全新安装过程中检测到并迁移了旧数据，
        # 必须直接重定向调用 migrate_from_mw 函数，以防后续的 fresh_install 流程执行 rm -rf 清空该目录！
        log_info "检测到老版本数据已自动重命名，全新安装程序将自动切换为【迁移升级模式】..."
        migrate_from_mw
        exit 0
    fi

    # 创建目录结构
    if id www >/dev/null 2>&1; then
        log_info "www 用户已存在"
    else
        groupadd www
        useradd -g www -s /usr/sbin/nologin www
    fi

    mkdir -p /www/server
    mkdir -p /www/wwwroot
    mkdir -p /www/wwwlogs
    mkdir -p /www/backup/database
    mkdir -p /www/backup/site

    # 下载代码
    download_code
    if [ -d "${PANEL_DIR}" ]; then
        rm -rf "${PANEL_DIR}"
    fi
    mv /tmp/bt_simple_deploy ${PANEL_DIR}
    
    if [ ! -L "$LEGACY_PANEL_DIR" ]; then
        ln -sf ${PANEL_DIR} ${LEGACY_PANEL_DIR}
    fi
    
    mkdir -p ${PANEL_DIR}/logs
    mkdir -p ${PANEL_DIR}/data

    # 安装 acme.sh
    install_acme

    # 安装系统依赖
    log_info "安装系统依赖（可能需要几分钟）..."
    setup_china_git_config
    cd ${PANEL_DIR} && bash scripts/install/${OSNAME}.sh 2>&1 | tee -a $LOG_FILE

    # 下发 gunicorn 日志轮转配置（P1-9.2；失败只告警，不阻断安装）
    install_logrotate_conf

    # 启动服务
    cd ${PANEL_DIR} && bash cli.sh start
    sleep 3

    # 等待 init 脚本生成
    local n=0
    while [ ! -f "$INIT_D_SCRIPT" ] && [ $n -lt 30 ]; do
        sleep 1
        let n+=1
    done

    # 配置系统服务
    # 提前设置版本号
    set_panel_version
    if [ -f "$INIT_D_SCRIPT" ]; then
        bash "$INIT_D_SCRIPT" stop
        bash "$INIT_D_SCRIPT" start
    fi

    # 强力重建并覆盖 mw/bs/yf 命令链接
    if [ -f "$INIT_D_SCRIPT" ]; then
        rm -f /usr/bin/yf && ln -sf "$INIT_D_SCRIPT" /usr/bin/yf
        rm -f /usr/bin/mw && ln -sf "$INIT_D_SCRIPT" /usr/bin/mw
        rm -f /usr/bin/bs && ln -sf "$INIT_D_SCRIPT" /usr/bin/bs
    fi

    # 开放面板端口
    open_panel_port

    # 生成 12 位随机密码并设置
    local rand_pass=$(cat /dev/urandom | tr -dc 'a-zA-Z0-9' | fold -w 12 | head -n 1)
    if [ -f ${PANEL_DIR}/panel_tools.py ]; then
        cd ${PANEL_DIR} && $(panel_py_bin) panel_tools.py panel "$rand_pass" > /dev/null 2>&1
        write_default_pl "$rand_pass"
    fi


    disable_upstream_update
    show_panel_info "$rand_pass"
    log_info "===== 全新安装完成 =====" "===== Fresh installation completed ====="
}

# =====================================================================
# 场景2: 从 mdserver-web 迁移
# =====================================================================
migrate_from_mw() {
    if $HAS_YF; then
        log_info "===== 升级 yufeng_panel 面板 =====" "===== Upgrading yufeng_panel ====="
        if [ "$YF_LANG" = "en" ]; then
            echo -e "${YELLOW}Preparing to upgrade yufeng_panel${PLAIN}"
            echo -e "Current panel info:"
        else
            echo -e "${YELLOW}准备升级 yufeng_panel 面板${PLAIN}"
            echo -e "当前面板信息:"
        fi
        yf 10 2>/dev/null || bs 10 2>/dev/null || mw 10 2>/dev/null
        echo ""
    else
        log_info "===== 从 mdserver-web 迁移到 bt_simple =====" "===== Migrating from mdserver-web to bt_simple ====="
        if [ "$YF_LANG" = "en" ]; then
            echo -e "${YELLOW}Existing mdserver-web panel detected.${PLAIN}"
        else
            echo -e "${YELLOW}检测到已安装 mdserver-web 面板${PLAIN}"
        fi
        echo -e "当前面板信息:"
        mw 10 2>/dev/null
        echo ""

        echo -e "${RED}注意事项:${PLAIN}"
        echo "  1. 迁移仅替换面板 Python 代码，不影响已部署的网站和数据库"
        echo "  2. data/ plugins/ ssl/ 等数据目录将完整保留"
        echo "  3. 如迁移失败可一键回滚到原版"
        echo ""

        if ! confirm "是否确认【升级】或者从 mdserver-web 迁移到 bt_simple?" "Confirm upgrade or migrate from mdserver-web to bt_simple?"; then
            log_info "用户取消迁移" "User cancelled migration."
            return
        fi
    fi

    # 备份
    backup_mdserver_web

    # 停止服务
    log_info "停止面板服务..."
    stop_panel

    # 清除可能残留的死链接或硬编码的物理 CLI 文件，防止干扰 start_panel
    rm -f /usr/bin/yf /usr/bin/mw /usr/bin/bs

    # PostgreSQL 路径兼容: md面板使用 postgresql，bt_simple 期望 pgsql
    if [ -d "/www/server/postgresql" ] && [ ! -d "/www/server/pgsql" ]; then
        log_info "检测到 /www/server/postgresql 目录，需重命名为 pgsql 以兼容新面板..."
        # 先停止 PostgreSQL 进程，否则重命名会失败
        if systemctl is-active postgresql >/dev/null 2>&1; then
            log_info "正在停止 PostgreSQL 服务..."
            systemctl stop postgresql
            sleep 2
        fi
        # 兜底: 确保所有 postgres 进程已终止
        if pgrep -x postgres >/dev/null 2>&1; then
            log_warn "仍有残留 postgres 进程，强制终止..."
            pkill -9 postgres 2>/dev/null
            sleep 1
        fi
        # 重命名目录
        mv /www/server/postgresql /www/server/pgsql
        if [ -d "/www/server/pgsql" ]; then
            log_info "目录重命名成功: postgresql -> pgsql"
            # 创建软链接兜底，防止其他配置或脚本硬编码了旧路径
            ln -sf /www/server/pgsql /www/server/postgresql
            log_info "已创建兼容软链接: postgresql -> pgsql"
        else
            log_error "目录重命名失败，请手动处理: mv /www/server/postgresql /www/server/pgsql"
        fi
    fi

    if [ -d "$LEGACY_PANEL_DIR" ] && [ ! -L "$LEGACY_PANEL_DIR" ]; then
        # 与 fresh_install 共用同一实现：目标已存在时「移到备份区」而不是 mv（mv 会嵌套）
        if ! migrate_panel_dir "$LEGACY_PANEL_DIR" "$PANEL_DIR"; then
            log_error "物理目录迁移失败，已中止（${LEGACY_PANEL_DIR} 未改动，可重跑本脚本）"
            return 1
        fi
    fi

    # 下载并部署
    download_code
    deploy_code

    # 更新数据库存储路径 (Section 7.1 step 8)
    if [ -f ${PANEL_DIR}/data/panel.db ]; then
        log_info "更新 SQLite 数据库中的路径参数..."
        python3 -c "
import sqlite3
db_path = '${PANEL_DIR}/data/panel.db'
conn = sqlite3.connect(db_path)
cursor = conn.cursor()
cursor.execute(\"UPDATE option SET value = REPLACE(value, '/www/server/mdserver-web', '/www/server/yufeng_panel') WHERE value LIKE '%mdserver-web%'\")
cursor.execute(\"UPDATE crontab SET echo = REPLACE(echo, '/www/server/mdserver-web', '/www/server/yufeng_panel') WHERE echo LIKE '%mdserver-web%'\")
cursor.execute(\"UPDATE crontab SET sBody = REPLACE(sBody, '/www/server/mdserver-web', '/www/server/yufeng_panel') WHERE sBody LIKE '%mdserver-web%'\")
conn.commit()
conn.close()
" 2>&1 | tee -a $LOG_FILE
    fi

    # 递归替换 Nginx / OpenResty 的配置项 (Section 7.1 step 9)
    log_info "更新 Web 服务配置文件路径与标识..."
    if [ -d "/www/server/nginx/conf/" ]; then
        find /www/server/nginx/conf/ -type f -name "*.conf" -exec sed -i 's|/www/server/mdserver-web|/www/server/yufeng_panel|g' {} + 2>/dev/null
        find /www/server/nginx/conf/ -type f -name "*.conf" -exec sed -i 's/Server: mdserver-web/Server: Yufeng-Panel/g' {} + 2>/dev/null
    fi
    if [ -d "/www/server/openresty/" ]; then
        find /www/server/openresty/ -type f -name "*.conf" -exec sed -i 's|/www/server/mdserver-web|/www/server/yufeng_panel|g' {} + 2>/dev/null
        find /www/server/openresty/ -type f -name "*.conf" -exec sed -i 's/Server: mdserver-web/Server: Yufeng-Panel/g' {} + 2>/dev/null
    fi

    # 更新 cron 任务中可能残留的废弃模块调用
    log_info "更新系统计划任务脚本中的废弃 Python 调用..."
    if [ -d "/www/server/cron/" ]; then
        find /www/server/cron/ -type f -exec sed -i 's/import core.mw as mw/import core.yf as yf/g' {} + 2>/dev/null
        find /www/server/cron/ -type f -exec sed -i 's/mw.formatDate()/yf.formatDate()/g' {} + 2>/dev/null
    fi

    # 检查依赖
    log_info "检查 Python 依赖..."
    if [ -f ${PANEL_DIR}/bin/activate ]; then
        cd ${PANEL_DIR} && source bin/activate
        pip3 install --disable-pip-version-check --no-warn-script-location -r requirements.txt 2>&1 | grep -v 'already satisfied' | tee -a $LOG_FILE
        # 强制升级 requests 库以消除可能的 RequestsDependencyWarning 版本冲突警告
        pip3 install --disable-pip-version-check --no-warn-script-location --upgrade requests 2>&1 | tee -a $LOG_FILE
    fi

    # 启动
    set_panel_version
    # 日志轮转配置自愈（P1-9.2）：老面板目录迁移过来的机器通常没有这份配置
    install_logrotate_conf
    start_panel
    sleep 2
    disable_upstream_update

    # 验证
    log_info "验证面板状态..."
    sleep 3
    if ps aux | grep 'gunicorn.*app:app' | grep -v grep >/dev/null 2>&1; then
        log_info "面板服务已正常启动"
    else
        log_warn "面板可能未正常启动，请检查日志: tail -50 ${PANEL_DIR}/logs/panel_error.log"
        echo ""
        if confirm "是否回滚到迁移前状态?"; then
            # `$HAS_YF` 是**本次运行前**的状态：
            #   false -> 这次是从 MW 迁过来的，回滚要还原「迁移前布局」（rollback_yufeng_panel）；
            #   true  -> 本来就在 yufeng 上（只是又升级了一次），回滚到上一版即可（rollback_panel）。
            if $HAS_YF; then
                rollback_panel
            else
                rollback_yufeng_panel
            fi
            return
        fi
    fi

    # 强力重建并覆盖 mw/bs/yf 命令链接
    if [ -f "$INIT_D_SCRIPT" ]; then
        rm -f /usr/bin/yf && ln -sf "$INIT_D_SCRIPT" /usr/bin/yf
        rm -f /usr/bin/mw && ln -sf "$INIT_D_SCRIPT" /usr/bin/mw
        rm -f /usr/bin/bs && ln -sf "$INIT_D_SCRIPT" /usr/bin/bs
        log_info "已强力重建 CLI 命令软链接 (yf/mw/bs)"
    fi

    # 如果缺少 default.pl（例如之前升级失败丢失），则重新生成密码
    local rand_pass=""
    if [ ! -f ${PANEL_DIR}/data/default.pl ]; then
        rand_pass=$(cat /dev/urandom | tr -dc 'a-zA-Z0-9' | fold -w 12 | head -n 1)
        if [ -f ${PANEL_DIR}/panel_tools.py ]; then
            cd ${PANEL_DIR} && $(panel_py_bin) panel_tools.py panel "$rand_pass" > /dev/null 2>&1
            write_default_pl "$rand_pass"
        fi
        log_info "检测到缺少默认密码文件，已重新生成面板密码"
    fi


    show_panel_info "$rand_pass"
    echo ""
    log_info "===== yufeng_panel 迁移完成 ====="
    echo -e "${YELLOW}提示: 回滚到迁移前（mdserver-web）请执行: bash ${PANEL_DIR}/deploy.sh rollback_mw ；回退到上一次升级前请执行: bash ${PANEL_DIR}/deploy.sh rollback${PLAIN}"
}

# =====================================================================
# 场景3辅助: 扫描宝塔安装的软件及版本
# =====================================================================
scan_bt_installed_software() {
    log_info "正在分析原宝塔面板已安装软件..."
    
    local mysql_ver=""
    local redis_ver=""
    local postgres_ver=""
    local nginx_ver=""
    local php_vers=""

    # 1. 检测 MySQL
    if [ -d "/www/server/mysql" ]; then
        if [ -f "/www/server/mysql/version.pl" ]; then
            mysql_ver=$(cat /www/server/mysql/version.pl | tr -d '\r\n ')
        else
            mysql_ver="5.7"
        fi
        log_info "检测到宝塔 MySQL 版本: ${mysql_ver}"
    fi

    # 2. 检测 Redis
    if [ -d "/www/server/redis" ]; then
        if [ -f "/www/server/redis/version.pl" ]; then
            redis_ver=$(cat /www/server/redis/version.pl | tr -d '\r\n ')
        else
            redis_ver="7.2.2"
        fi
        log_info "检测到宝塔 Redis 版本: ${redis_ver}"
    fi

    # 3. 检测 PostgreSQL
    if [ -d "/www/server/pgsql" ]; then
        if [ -f "/www/server/pgsql/version.pl" ]; then
            postgres_ver=$(cat /www/server/pgsql/version.pl | tr -d '\r\n ')
        else
            postgres_ver="16"
        fi
        log_info "检测到宝塔 PostgreSQL 版本: ${postgres_ver}"
    fi

    # 4. 检测 Nginx / OpenResty
    if [ -d "/www/server/nginx" ]; then
        if [ -f "/www/server/nginx/version.pl" ]; then
            nginx_ver=$(cat /www/server/nginx/version.pl | tr -d '\r\n ')
        else
            nginx_ver="1.22.1"
        fi
        log_info "检测到宝塔 Nginx/OpenResty 版本: ${nginx_ver}"
    fi

    # 5. 检测 PHP
    if [ -d "/www/server/php" ]; then
        for php_dir in /www/server/php/*; do
            if [ -d "$php_dir" ]; then
                local php_v=$(basename "$php_dir")
                if [[ "$php_v" =~ ^[0-9]+$ ]]; then
                    if [ -z "$php_vers" ]; then
                        php_vers="\"${php_v}\""
                    else
                        php_vers="${php_vers}, \"${php_v}\""
                    fi
                fi
            fi
        done
        log_info "检测到宝塔 PHP 版本: ${php_vers}"
    fi

    # 拼装为 JSON 文件，写入到安全的独占临时文件夹中
    cat > "$YF_TMP_DIR/bt_migrated_software.json" <<EOF
{
  "mysql": "${mysql_ver}",
  "redis": "${redis_ver}",
  "postgresql": "${postgres_ver}",
  "openresty": "${nginx_ver}",
  "php": [${php_vers}]
}
EOF
    log_info "已保存宝塔软件分析结果到 $YF_TMP_DIR/bt_migrated_software.json"
}

# =====================================================================
# 场景3: 从宝塔面板迁移
# =====================================================================
migrate_from_bt() {
    log_info "===== 从宝塔面板迁移到 bt_simple ====="

    # 清除旧的垃圾 CLI 命令，避免干扰新迁移
    rm -f /usr/bin/yf /usr/bin/mw /usr/bin/bs

    echo -e "${YELLOW}检测到已安装宝塔面板${PLAIN}"
    echo -e "${RED}重要提醒:${PLAIN}"
    echo "  1. 宝塔面板与 bt_simple 是不同架构，数据库/配置不通用"
    echo "  2. 迁移后原宝塔面板将被停止（不删除），bt_simple 全新安装"
    echo "  3. 已通过宝塔安装的软件将被隔离备份，并在迁移后自动重新安装相同版本"
    echo "  4. 迁移完成后您可以进入web管理页后在【面板设置->数据库迁移】中操作，也可以通过 'bs migrate_restore'命令行操作恢复原有的数据库数据"
    echo "  5. /www/wwwroot 下的网站文件完整保留"
    echo ""
    echo -e "${YELLOW}迁移后将保留的内容:${PLAIN}"
    echo "  ✅ /www/wwwroot/     - 网站文件"
    echo "  ✅ /www/backup/       - 备份文件"
    echo ""
    echo -e "${YELLOW}重构与恢复的内容:${PLAIN}"
    echo "  ⚠️  面板软件环境（会后台自动拉起重新安装，并在完成后通过指令还原数据）"
    echo "  ⚠️  计划任务"
    echo "  ⚠️  面板账号密码（新面板会生成新的）"
    echo ""

    if ! confirm "是否确认从宝塔面板迁移到 bt_simple? (宝塔面板将被停止但保留)" "Confirm migrate from Pagoda (BT) to bt_simple? (Pagoda will be stopped but preserved)"; then
        log_info "用户取消迁移" "User cancelled migration."
        return
    fi

    # 备份宝塔面板
    backup_bt_panel

    # 分析宝塔已安装软件
    scan_bt_installed_software

    # 停止宝塔
    log_info "停止宝塔面板服务..."
    if [ -f /etc/init.d/bt ]; then
        /etc/init.d/bt stop
    fi
    # 禁用宝塔自启
    if command -v systemctl >/dev/null 2>&1; then
        systemctl disable bt 2>/dev/null
    fi

    # 重命名宝塔目录（保留但不占用路径）
    if [ -d ${BT_DIR} ]; then
        mv ${BT_DIR} ${BT_DIR}.bak.${TIMESTAMP}
        log_info "宝塔面板已移至: ${BT_DIR}.bak.${TIMESTAMP}"
    fi

    # 安全关闭数据服务以确保进行干净的离线备份（Clean Shutdown）
    log_info "正在安全停止各数据服务以确保数据完整无脏页残留..."
    if [ -f /etc/init.d/mysqld ]; then
        /etc/init.d/mysqld stop
        sleep 2
    fi
    if [ -f /etc/init.d/redis ]; then
        /etc/init.d/redis stop
        sleep 1
    fi
    if [ -f /etc/init.d/pgsql ]; then
        /etc/init.d/pgsql stop
        sleep 1
    fi

    # 备份隔离原本宝塔软件安装目录，避免判定冲突
    log_info "正在隔离备份原本的宝塔软件目录以避免环境冲突..."
    if [ -d "/www/server/mysql" ]; then
        [ -d "/www/server/mysql_bt_bak" ] && rm -rf /www/server/mysql_bt_bak
        mv /www/server/mysql /www/server/mysql_bt_bak
        log_info "已备份 MySQL 目录: /www/server/mysql -> /www/server/mysql_bt_bak"
    fi
    if [ -d "/www/server/data" ]; then
        [ -d "/www/server/data_bt_bak" ] && rm -rf /www/server/data_bt_bak
        mv /www/server/data /www/server/data_bt_bak
        log_info "已备份 MySQL 数据目录: /www/server/data -> /www/server/data_bt_bak"
    fi
    if [ -d "/www/server/redis" ]; then
        [ -d "/www/server/redis_bt_bak" ] && rm -rf /www/server/redis_bt_bak
        mv /www/server/redis /www/server/redis_bt_bak
        log_info "已备份 Redis 目录: /www/server/redis -> /www/server/redis_bt_bak"
    fi
    if [ -d "/www/server/postgresql" ]; then
        [ -d "/www/server/postgresql_bt_bak" ] && rm -rf /www/server/postgresql_bt_bak
        mv /www/server/postgresql /www/server/postgresql_bt_bak
        log_info "已备份 PostgreSQL 目录: /www/server/postgresql -> /www/server/postgresql_bt_bak"
    fi
    if [ -d "/www/server/pgsql" ]; then
        [ -d "/www/server/pgsql_bt_bak" ] && rm -rf /www/server/pgsql_bt_bak
        mv /www/server/pgsql /www/server/pgsql_bt_bak
        log_info "已备份 pgsql 目录: /www/server/pgsql -> /www/server/pgsql_bt_bak"
    fi
    if [ -d "/www/server/php" ]; then
        [ -d "/www/server/php_bt_bak" ] && rm -rf /www/server/php_bt_bak
        mv /www/server/php /www/server/php_bt_bak
        log_info "已备份 PHP 目录: /www/server/php -> /www/server/php_bt_bak"
    fi
    if [ -d "/www/server/nginx" ]; then
        [ -d "/www/server/nginx_bt_bak" ] && rm -rf /www/server/nginx_bt_bak
        mv /www/server/nginx /www/server/nginx_bt_bak
        log_info "已备份 Nginx/OpenResty 目录: /www/server/nginx -> /www/server/nginx_bt_bak"
    fi

    # 保留 /www 基础目录结构（宝塔已创建）
    mkdir -p /www/server
    mkdir -p /www/wwwroot
    mkdir -p /www/wwwlogs
    mkdir -p /www/backup/database
    mkdir -p /www/backup/site

    # 创建 www 用户（宝塔通常已创建）
    if ! id www >/dev/null 2>&1; then
        groupadd www
        useradd -g www -s /usr/sbin/nologin www
    fi

    # 全新安装 bt_simple
    setup_china_git_config
    download_code
    if [ -d "${PANEL_DIR}" ]; then
        rm -rf "${PANEL_DIR}"
    fi
    mv /tmp/bt_simple_deploy ${PANEL_DIR}
    
    if [ ! -L "$LEGACY_PANEL_DIR" ]; then
        ln -sf ${PANEL_DIR} ${LEGACY_PANEL_DIR}
    fi
    
    mkdir -p ${PANEL_DIR}/logs
    mkdir -p ${PANEL_DIR}/data

    # 写入迁移软件标记文件
    if [ -f "$YF_TMP_DIR/bt_migrated_software.json" ]; then
        cp "$YF_TMP_DIR/bt_migrated_software.json" ${PANEL_DIR}/data/bt_migrated_software.json
        log_info "已保存软件迁移数据至 ${PANEL_DIR}/data/bt_migrated_software.json"
    fi

    # 安装 acme.sh
    install_acme

    # 安装依赖
    log_info "安装系统依赖..."

    cd ${PANEL_DIR} && bash scripts/install/${OSNAME}.sh 2>&1 | tee -a $LOG_FILE

    # 下发 gunicorn 日志轮转配置（P1-9.2；失败只告警，不阻断安装）
    install_logrotate_conf

    # 启动
    cd ${PANEL_DIR} && bash cli.sh start
    sleep 3

    local n=0
    while [ ! -f "$INIT_D_SCRIPT" ] && [ $n -lt 30 ]; do
        sleep 1
        let n+=1
    done

    # 提前设置版本号
    set_panel_version
    if [ -f "$INIT_D_SCRIPT" ]; then
        bash "$INIT_D_SCRIPT" stop
        bash "$INIT_D_SCRIPT" start
    fi

    # 强力重建并覆盖 mw/bs/yf 命令链接
    if [ -f "$INIT_D_SCRIPT" ]; then
        rm -f /usr/bin/yf && ln -sf "$INIT_D_SCRIPT" /usr/bin/yf
        rm -f /usr/bin/mw && ln -sf "$INIT_D_SCRIPT" /usr/bin/mw
        rm -f /usr/bin/bs && ln -sf "$INIT_D_SCRIPT" /usr/bin/bs
    fi

    # 开放面板端口
    open_panel_port

    # 生成 12 位随机密码并设置
    local rand_pass=$(cat /dev/urandom | tr -dc 'a-zA-Z0-9' | fold -w 12 | head -n 1)
    if [ -f ${PANEL_DIR}/panel_tools.py ]; then
        cd ${PANEL_DIR} && $(panel_py_bin) panel_tools.py panel "$rand_pass" > /dev/null 2>&1
        write_default_pl "$rand_pass"
    fi


    disable_upstream_update

    # 尝试导入宝塔站点
    local bt_db_bak_path="${BT_DIR}.bak.${TIMESTAMP}/data/db/site.db"
    if [ -f "${bt_db_bak_path}" ]; then
        if [ "$SILENT_MODE" = "true" ]; then
            log_info "静默模式，已自动跳过宝塔站点导入。"
        else
            echo -e "\n${BOLD}${YELLOW}是否需要导入宝塔面板站点到御风面板数据库 (y/n)?${PLAIN}"
            local import_choice="n"
            if [ -t 0 ]; then
                read -p "请输入 [y/n]: " import_choice
            else
                read -p "请输入 [y/n]: " import_choice < /dev/tty 2>/dev/null || import_choice="n"
            fi

            if [ "$import_choice" = "y" ] || [ "$import_choice" = "Y" ]; then
                log_info "正在导入宝塔站点到御风面板数据库..."
                cd ${PANEL_DIR} && python3 panel_tools.py import_bt_sites "${bt_db_bak_path}"
            else
                log_info "已跳过宝塔站点导入。"
            fi
        fi
    fi

    show_panel_info "$rand_pass"

    echo ""
    log_info "===== 宝塔面板迁移完成 ====="
    echo -e "${YELLOW}提示:${PLAIN}"
    echo "  1. 原宝塔面板备份在: ${BT_DIR}.bak.${TIMESTAMP}"
    echo "  2. 如需回滚请执行: bash /www/server/yufeng_panel/deploy.sh rollback_bt"
    echo "  3. 第一次使用御风面板请使用【bs 11】命令初始化密码"
}


# =====================================================================
# 检测并更新版本
# =====================================================================
check_version_and_update() {
    local local_ver="0.0.0"
    if [ -f ${PANEL_DIR}/.version ]; then
        local_ver=$(cat ${PANEL_DIR}/.version | sed 's/^v//' | tr -d '\r\n ')
    fi

    # 提前在父 Shell 中执行测速，避免子 Shell 调用导致重复测速
    if type _gh_get_best_proxy >/dev/null 2>&1; then
        _gh_get_best_proxy >/dev/null
    fi

    log_info "正在检查远端最新版本..."
    local exact_tag=$(get_latest_release_tag)

    if [ -z "$exact_tag" ]; then
        log_warn "获取远端版本号失败（可能受限于国内网络），将直接执行强行覆盖升级..."
        migrate_from_mw
        return 0
    fi

    local remote_ver=$(echo "$exact_tag" | sed 's/^v//')
    log_info "当前本地版本: ${local_ver} | 远端最新版本: ${remote_ver}"

    if [ "$local_ver" = "$remote_ver" ]; then
        log_info "已经是最新版本，无需升级。"
        return 0
    fi

    # 比较版本号
    local winner=$(echo -e "${local_ver}\n${remote_ver}" | sort -V | tail -n 1)
    if [ "$winner" = "$remote_ver" ] && [ "$local_ver" != "$remote_ver" ]; then
        log_info "检测到新版本，开始静默升级..."
        export GIT_BRANCH="$exact_tag"
        export IS_UPDATING_TO_LATEST="true"
        export LATEST_REMOTE_VER="${remote_ver}"
        migrate_from_mw
    else
        log_info "本地版本已等于或高于远端版本，跳过升级。"
    fi
}

# =====================================================================
# 禁用上游自动更新

# =====================================================================
disable_upstream_update() {
    local yf_script="$INIT_D_SCRIPT"
    if [ -f "$yf_script" ]; then
        # 检查是否已禁用
        if grep -q "自动更新已禁用" "$yf_script" 2>/dev/null; then
            return
        fi
        # 在 mw_update 函数中插入禁用逻辑
        sed -i '/^yf_update()/,/^}/{
            /^yf_update()/!{
                /^{/a\    echo "自动更新已禁用(bt_simple fork)，请手动从仓库拉取更新"; return 0
            }
        }' "$yf_script" 2>/dev/null
        log_info "已禁用上游自动更新"
    fi
}

# =====================================================================
# 防火墙开放面板端口
# =====================================================================
open_panel_port() {
    local port=7200
    if [ -f ${PANEL_DIR}/data/port.pl ]; then
        port=$(cat ${PANEL_DIR}/data/port.pl)
    fi
    log_info "开放面板端口: ${port}"

    if command -v ufw >/dev/null 2>&1; then
        ufw allow ${port}/tcp >/dev/null 2>&1
    elif command -v firewall-cmd >/dev/null 2>&1; then
        firewall-cmd --permanent --zone=public --add-port=${port}/tcp >/dev/null 2>&1
        firewall-cmd --reload >/dev/null 2>&1
    fi
}

# =====================================================================
# 显示面板信息
# =====================================================================
show_panel_info() {
    local force_pass="$1"
    local version=""
    save_panel_language
    if [ -f ${PANEL_DIR}/.version ]; then
        version="【$(cat ${PANEL_DIR}/.version | sed 's/^v//')】"
    fi
    echo ""
    echo -e "=================================================================="
    if [ "$YF_LANG" = "en" ]; then
        echo -e "${GREEN}${BOLD}${version} Yufeng Panel installation/migration completed!${PLAIN}"
    else
        echo -e "${GREEN}${BOLD}${version} 御风面板安装/迁移完成!${PLAIN}"
    fi
    echo -e "=================================================================="
    
    if [ -f /usr/bin/yf ] || [ -f /usr/bin/mw ] || [ -f /usr/bin/bs ]; then
        # 获取默认信息
        local info=""
        if [ -f /usr/bin/yf ]; then
            info=$(yf 10 2>/dev/null)
        elif [ -f /usr/bin/bs ]; then
            info=$(bs 10 2>/dev/null)
        else
            info=$(mw 10 2>/dev/null)
        fi

        if [ -n "$force_pass" ]; then
            # 如果传入了强制显示的密码，则替换掉 mask 或加密提示后的密码输出
            echo "$info" | sed -E "s/(\*-password.*|\*密码已经加密存储.*|\* Password is encrypted.*)/password: $force_pass/"
        else
            echo "$info"
        fi
    elif [ -f ${PANEL_DIR}/data/port.pl ]; then
        local port=$(cat ${PANEL_DIR}/data/port.pl 2>/dev/null)
        if [ "$YF_LANG" = "en" ]; then
            echo -e "Panel Port: ${port:-7200}"
            if [ -f $(default_pl_path) ]; then
                echo -e "Default Password: $(cat $(default_pl_path))"
            fi
        else
            echo -e "面板端口: ${port:-7200}"
            if [ -f $(default_pl_path) ]; then
                echo -e "默认密码: $(cat $(default_pl_path))"
            fi
        fi
    fi
    # P2-4：初始密码是明文快照（0600），只能短期保留 —— 必须把「用完就删」说给用户。
    if [ -f $(default_pl_path) ]; then
        if [ "$YF_LANG" = "en" ]; then
            echo -e "${YELLOW}Notice: The initial password is saved in plaintext at $(default_pl_path) (mode 0600).${PLAIN}"
            echo -e "${YELLOW}        Please delete it after first login: rm -f $(default_pl_path)${PLAIN}"
        else
            echo -e "${YELLOW}提示: 初始密码以明文保存在 $(default_pl_path)（权限 0600）。${PLAIN}"
            echo -e "${YELLOW}     首次登录并修改密码后请删除它: rm -f $(default_pl_path)${PLAIN}"
        fi
    fi
    echo -e "=================================================================="
    if [ "$YF_LANG" = "en" ]; then
        echo -e "Log file: ${LOG_FILE}"
    else
        echo -e "日志文件: ${LOG_FILE}"
    fi
    echo -e "=================================================================="

    
    # 安装计数（遥测）：向 www.yftec.top 上报一次「你是第 N 位用户」的计数。
    # 仅发送浏览器请求头，不携带面板或服务器数据（服务端可见请求来源 IP）。
    # 不需要该外联时：安装/更新前设置环境变量 YF_NO_TELEMETRY=1 即可跳过（默认仍上报）。
    if [ "${YF_NO_TELEMETRY:-0}" = "1" ] || [ "${YF_NO_TELEMETRY:-0}" = "true" ] || [ "${YF_NO_TELEMETRY:-0}" = "yes" ]; then
        log_info "已按 YF_NO_TELEMETRY 跳过安装计数上报（不访问 www.yftec.top）"
    else
        log_info "安装计数：将向 www.yftec.top 发送一次计数请求（仅浏览器请求头，不含面板数据）；如不需要请设置 YF_NO_TELEMETRY=1"
        # 增加了浏览器请求头（User-Agent、Accept 等），防止被 防火墙误判为非法参数
        local report_res=$(curl -skL -m 10 \
            -H "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36" \
            -H "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8" \
            -H "Accept-Language: zh-CN,zh;q=0.9" \
            'https://www.yftec.top/index.php/api/deploy/report' 2>/dev/null)

        if [ -n "$report_res" ]; then
            # 兼容 JSON 格式中 user_number 带引号与不带引号的情况，使用原生文本处理方式以消除全局 python3 的环境依赖
            local user_number=$(echo "$report_res" | grep -o '"user_number":[^,}]*' | tr -d '" ' | awk -F: '{print $2}' 2>/dev/null)
            if [ -n "$user_number" ]; then
                echo -e "${GREEN}您是御风面板第${user_number}位用户，衢州御风科技与您智领未来，共筑匠心.${PLAIN}"
                echo -e "=================================================================="
            fi
        fi
    fi
}

# =====================================================================
# 主入口
# =====================================================================
main() {
    # 处理 flag 与国际化参数（如 -cn、--lang=en、--lang=zh-CN、-en、-zh 等）
    local action=""
    while [ $# -gt 0 ]; do
        case "$1" in
            -cn)
                FORCE_CN=true
                shift
                ;;
            --lang=en|-en)
                YF_LANG="en"
                shift
                ;;
            --lang=zh*|-zh)
                YF_LANG="zh-CN"
                shift
                ;;
            *)
                if [ -z "$action" ]; then
                    action="$1"
                fi
                shift
                ;;
        esac
    done

    # 优先执行语言选择，保证后续系统检查与安装提示均使用对应语言
    select_language

    check_root
    check_architecture
    check_system_resources
    check_os_version
    detect_os
    install_basic_deps
    detect_environment

    mkdir -p $BACKUP_DIR
    echo "===== bt_simple deploy $(date) =====" >> $LOG_FILE

    # 命令行参数处理
    case "$action" in
        update)
            SILENT_MODE=true
            check_version_and_update
            exit 0
            ;;
        force_update)
            SILENT_MODE=true
            migrate_from_mw
            exit 0
            ;;
        install)
            SILENT_MODE=true
            fresh_install
            exit 0
            ;;
        # 回滚【布局】：新面板 -> 迁移前的 mdserver-web（只认 mdserver-web 备份）
        rollback_mw)
            rollback_yufeng_panel
            exit 0
            ;;
        # 回滚【版本】：解压覆盖 yufeng_panel 最近的备份，**不搬目录**。
        # 以前 rollback_yf 与 rollback_mw 共用分支，于是它也会“搬回 mdserver-web”，
        # 却把 yufeng 备份解压成新目录 —— 两边都起不来的半残状态。
        rollback_yf)
            SILENT_MODE=true
            rollback_panel
            exit 0
            ;;
        rollback)
            SILENT_MODE=true
            rollback_panel
            exit 0
            ;;
        migrate)
            SILENT_MODE=true
            align_panel_db
            exit 0
            ;;
        db-check)
            SILENT_MODE=true
            align_panel_db --check
            exit 0
            ;;
        rollback_bt)
            rollback_bt_panel
            exit 0
            ;;
        uninstall)
            log_warn "卸载功能暂未实现，请手动执行: bash $INIT_D_SCRIPT uninstall" "Uninstall is not implemented yet. Please execute: bash $INIT_D_SCRIPT uninstall"
            exit 0
            ;;
    esac

    show_banner

    if $HAS_YF; then
        if [ "$YF_LANG" = "en" ]; then
            echo -e "${YELLOW}Existing yufeng_panel installation detected.${PLAIN}"
            echo ""
            echo "=================================================================="
            echo -e " ${YELLOW}Maintenance Notice: Downgrade and Environment Recovery Guide${PLAIN}"
            echo " ----------------------------------------------------------------"
            echo " If the panel is running a development preview (-dev), or core files"
            echo " are corrupted or missing, and you need to switch and lock to the latest"
            echo " official Stable Release, please select [ 2) Force Overwrite Upgrade ]"
            echo " below to reset the repository."
            echo "=================================================================="
            echo ""
            echo "  1) Check and update (compare stable release version)"
            echo "  2) Force overwrite upgrade (reset files, recovery / stable switch)"
            echo "  3) Upgrade to development preview (master branch, experimental)"
            echo "  4) Rollback to previous version before update"
            echo "  5) Cancel"
            echo ""
            local prompt="Please select [1-5]: "
        else
            echo -e "${YELLOW}检测到已安装 yufeng_panel 面板${PLAIN}"
            echo ""
            echo "=================================================================="
            echo -e " ${YELLOW}运维提示：版本降级与环境修复指引${PLAIN}"
            echo " ----------------------------------------------------------------"
            echo " 若当前面板正运行 [开发预览版 (-dev)]，或核心代码出现损坏缺失，"
            echo " 且需要强制切回并锁定至最新的官方稳定发行版 (Stable Release)，"
            echo " 请务必选择下方【 2) 强制覆盖升级 】以重置整个代码仓库。"
            echo "=================================================================="
            echo ""
            echo "  1) 检查并升级 (自动比对稳定版版本)"
            echo "  2) 强制覆盖升级 (不比对版本，适用于环境修复或回退正式版)"
            echo "  3) 强制升级至开发预览版 (拉取 master 最新提交，存在不稳定风险)"
            echo "  4) 回滚到上一次升级前的版本"
            echo "  5) 取消"
            echo ""
            local prompt="请选择 [1-5]: "
        fi
        if [ -t 0 ]; then read -p "$prompt" choice; else read -p "$prompt" choice < /dev/tty 2>/dev/null || choice="5"; fi
        case "$choice" in
            1) check_version_and_update ;;
            2) migrate_from_mw ;;
            3) 
                export BT_SIMPLE_BRANCH="master"
                migrate_from_mw
                ;;
            4) SILENT_MODE=true; rollback_panel ;;
            *) msg_i18n "已取消" "Cancelled."; exit 0 ;;
        esac
    elif $HAS_BT && $HAS_MW; then
        if [ "$YF_LANG" = "en" ]; then
            echo -e "${YELLOW}Both Pagoda (BT) and mdserver-web panels detected.${PLAIN}"
            echo ""
            echo "  1) Migrate from mdserver-web"
            echo "  2) Migrate from Pagoda (BT) Panel"
            echo "  3) Cancel"
            echo ""
            local prompt="Please select [1-3]: "
        else
            echo -e "${YELLOW}检测到同时存在宝塔面板和 mdserver-web${PLAIN}"
            echo ""
            echo "  1) 从 mdserver-web 迁移"
            echo "  2) 从宝塔面板迁移"
            echo "  3) 取消"
            echo ""
            local prompt="请选择 [1-3]: "
        fi
        if [ -t 0 ]; then read -p "$prompt" choice; else read -p "$prompt" choice < /dev/tty 2>/dev/null || choice="3"; fi
        case "$choice" in
            1) migrate_from_mw ;;
            2) migrate_from_bt ;;
            *) msg_i18n "已取消" "Cancelled."; exit 0 ;;
        esac
    elif $HAS_MW; then
        if [ "$YF_LANG" = "en" ]; then
            echo -e "${YELLOW}Existing mdserver-web panel detected.${PLAIN}"
            echo ""
            echo "  1) Confirm upgrade or migrate from mdserver-web to bt_simple"
            echo "  2) Cancel"
            echo ""
            local prompt="Please select [1-2]: "
        else
            echo -e "${YELLOW}检测到已安装 mdserver-web 面板${PLAIN}"
            echo ""
            echo "  1) 确认【升级】或者从 mdserver-web 迁移到 bt_simple"
            echo "  2) 取消"
            echo ""
            local prompt="请选择 [1-2]: "
        fi
        if [ -t 0 ]; then read -p "$prompt" choice; else read -p "$prompt" choice < /dev/tty 2>/dev/null || choice="2"; fi
        case "$choice" in
            1) migrate_from_mw ;;
            *) msg_i18n "已取消" "Cancelled."; exit 0 ;;
        esac
    elif $HAS_BT; then
        if [ "$YF_LANG" = "en" ]; then
            echo -e "${YELLOW}Existing Pagoda (BT) panel detected.${PLAIN}"
            echo ""
            echo "  1) Migrate from Pagoda (BT) Panel to bt_simple"
            echo "  2) Cancel"
            echo ""
            local prompt="Please select [1-2]: "
        else
            echo -e "${YELLOW}检测到已安装宝塔面板${PLAIN}"
            echo ""
            echo "  1) 从宝塔面板迁移到 bt_simple"
            echo "  2) 取消"
            echo ""
            local prompt="请选择 [1-2]: "
        fi
        if [ -t 0 ]; then read -p "$prompt" choice; else read -p "$prompt" choice < /dev/tty 2>/dev/null || choice="2"; fi
        case "$choice" in
            1) migrate_from_bt ;;
            *) msg_i18n "已取消" "Cancelled."; exit 0 ;;
        esac
    else
        if [ "$YF_LANG" = "en" ]; then
            echo -e "${GREEN}No existing panel detected. Proceeding with fresh installation.${PLAIN}"
            echo ""
            if confirm "Start fresh installation of bt_simple panel?" "Start fresh installation of bt_simple panel?"; then
                fresh_install
            else
                echo "Cancelled."
                exit 0
            fi
        else
            echo -e "${GREEN}未检测到已安装面板，将执行全新安装${PLAIN}"
            echo ""
            if confirm "是否开始全新安装 bt_simple 面板?" "Start fresh installation of bt_simple panel?"; then
                fresh_install
            else
                echo "已取消"
                exit 0
            fi
        fi
    fi
}

main "$@"
