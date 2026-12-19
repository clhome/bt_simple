#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ---------------------------------------------------------------------------------
# 御风面板（bt_simple）自动化发版与 Tag 提交工具
# ---------------------------------------------------------------------------------
# 跨平台兼容：Windows 11 / Linux
# ---------------------------------------------------------------------------------

import os
import re
import sys
import time
import subprocess

# 确保在 Windows 控制台或非 UTF-8 环境下输出中文不乱码
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION_FILE = os.path.join(PROJECT_ROOT, "web", "version.py")

# ANSI 颜色定义（在支持的终端呈现高亮）
COLOR_GREEN = "\033[92m"
COLOR_YELLOW = "\033[93m"
COLOR_RED = "\033[91m"
COLOR_CYAN = "\033[96m"
COLOR_RESET = "\033[0m"


def print_info(msg):
    print(f"{COLOR_CYAN}[INFO]{COLOR_RESET} {msg}")


def print_success(msg):
    print(f"{COLOR_GREEN}[SUCCESS]{COLOR_RESET} {msg}")


def print_warn(msg):
    print(f"{COLOR_YELLOW}[WARN]{COLOR_RESET} {msg}")


def print_error(msg):
    print(f"{COLOR_RED}[ERROR]{COLOR_RESET} {msg}")


def format_git_error(exc):
    """提取 Git 命令或子进程失败时的详细原因（优先 stderr，其次 stdout）"""
    parts = []
    stderr = (getattr(exc, "stderr", None) or "").strip()
    stdout = (getattr(exc, "stdout", None) or "").strip()
    if stderr:
        parts.append(stderr)
    if stdout and stdout != stderr:
        parts.append(stdout)
    if parts:
        return "\n".join(parts)
    if hasattr(exc, "returncode"):
        return f"命令退出码: {exc.returncode}"
    return str(exc) or "未知错误"


def run_git(args, check=True, capture=True, print_on_error=True):
    """跨平台运行 git 命令"""
    cmd = ["git"] + args
    try:
        res = subprocess.run(
            cmd,
            cwd=PROJECT_ROOT,
            check=check,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture else None,
            text=True,
            encoding="utf-8",
            errors="replace"
        )
        return res
    except subprocess.CalledProcessError as e:
        if print_on_error and capture:
            detail = format_git_error(e)
            if detail:
                print_error(f"Git 命令失败: git {' '.join(args)}\n{detail}")
        raise


def get_current_branch():
    """获取当前分支名称"""
    res = run_git(["rev-parse", "--abbrev-ref", "HEAD"])
    return res.stdout.strip()


def get_current_app_version():
    """从 web/version.py 中读取 APP_VERSION"""
    if not os.path.exists(VERSION_FILE):
        raise FileNotFoundError(f"找不到版本定义文件: {VERSION_FILE}")

    with open(VERSION_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    m = re.search(r"^APP_VERSION\s*=\s*['\"]([^'\"]+)['\"]", content, re.M)
    if not m:
        raise ValueError("未能从 web/version.py 中匹配到 APP_VERSION 变量定义")
    return m.group(1).strip(), content


def update_app_version_file(new_version, original_content):
    """更新 web/version.py 中的 APP_VERSION 并写回（强制 LF 换行）"""
    new_content, count = re.subn(
        r"^(APP_VERSION\s*=\s*['\"])[^'\"]+(['\"])",
        rf"\g<1>{new_version}\g<2>",
        original_content,
        flags=re.M
    )
    if count == 0:
        raise ValueError("替换 APP_VERSION 失败，未找到匹配项")

    # 规范换行为 LF
    new_content = new_content.replace("\r\n", "\n")
    with open(VERSION_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_content)


def check_tag_exists(tag_name):
    """检查指定 tag 是否已存在于本地仓库"""
    res = run_git(["tag", "-l", tag_name])
    return bool(res.stdout.strip())


def check_remote_tag_exists(tag_name, remote="origin"):
    """检查指定 tag 是否已存在于远程仓库。

    返回值:
        True: 远端确认存在该 tag
        False: 远端确认不存在该 tag
        None: 网络异常或无法查询远端
    """
    ref = f"refs/tags/{tag_name}"
    try:
        res = run_git(
            ["ls-remote", "--tags", remote, ref],
            check=True,
            capture=True,
            print_on_error=False,
        )
        return bool((res.stdout or "").strip())
    except (subprocess.CalledProcessError, OSError) as e:
        print_warn(f"查询远端 Tag [{tag_name}] 状态失败: {format_git_error(e)}")
        return None


def get_git_status():
    """获取工作区变动状态"""
    res = run_git(["status", "--porcelain"])
    lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    return lines


def normalize_version(input_ver):
    """清洗版本号字符串（自动移除前导 v/V，去除空格）"""
    v = input_ver.strip()
    if v.startswith("v") or v.startswith("V"):
        v = v[1:].strip()
    return v


def validate_version(ver):
    """验证版本号格式"""
    return bool(re.match(r"^\d+(?:\.\d+)*(?:-[a-zA-Z0-9_\-\.]+)?$", ver))


def commit_release_changes(stage_all, version_file_rel, commit_msg):
    """暂存并提交版本变更，失败时打印原因并返回 False"""
    try:
        if stage_all:
            print_info("正在暂存所有更改 (git add -A)...")
            run_git(["add", "-A"], print_on_error=False)
        else:
            print_info(f"正在暂存版本文件 (git add {version_file_rel})...")
            run_git(["add", version_file_rel], print_on_error=False)

        print_info(f"正在提交 commit: '{commit_msg}'...")
        run_git(["commit", "-m", commit_msg], print_on_error=False)
        print_success("Git commit 提交成功！")
        return True
    except (subprocess.CalledProcessError, OSError) as e:
        print_error(f"Git 提交失败，已终止后续创建 Tag 与推送。\n失败原因: {format_git_error(e)}")
        return False


def create_release_tag(tag_name, commit_msg, tag_force=False):
    """创建 Git Tag，成功返回 True；失败时打印失败原因并返回 False"""
    tag_cmd = ["tag", "-a", tag_name, "-m", commit_msg]
    if tag_force:
        tag_cmd.append("-f")

    print_info(f"正在创建 Tag: {tag_name}...")
    try:
        run_git(tag_cmd, print_on_error=False)
    except (subprocess.CalledProcessError, OSError) as e:
        print_error(f"Tag [{tag_name}] 创建失败，不做后续推送。\n失败原因: {format_git_error(e)}")
        return False

    print_success(f"Tag [{tag_name}] 创建成功！")
    return True


def _run_git_push_with_retry(push_args, desc, max_retries=3):
    """执行 git push 并在瞬时网络抖动时自动退避重试"""
    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            if attempt > 1:
                wait_sec = attempt * 2
                print_warn(f"{desc} 第 {attempt}/{max_retries} 次重试（等待 {wait_sec}s）...")
                time.sleep(wait_sec)
            run_git(push_args, capture=False, print_on_error=False)
            return True, None
        except (subprocess.CalledProcessError, OSError) as e:
            last_err = e
            if attempt < max_retries:
                print_warn(f"{desc}失败 ({format_git_error(e)})，准备重试...")
    return False, last_err


def push_release_to_origin(current_branch, tag_name, tag_force=False, max_retries=3):
    """推送当前分支与 Tag 到远程 origin，并在推送后强制核验远端 Tag 是否落地。

    非强制模式优先使用 `git push --atomic origin <branch> refs/tags/<tag>` 单次原子推送，
    杜绝「分支推上去了、Tag 没推上去」导致 GitHub Actions 签名 Release 不触发的问题。
    """
    tag_ref = f"refs/tags/{tag_name}"

    if not tag_force:
        print_info(f"正在原子推送分支 {current_branch} 与 Tag {tag_name} 到 origin...")
        ok, err = _run_git_push_with_retry(
            ["push", "--atomic", "origin", current_branch, tag_ref],
            f"原子推送 {current_branch} 与 {tag_name}",
            max_retries=max_retries,
        )
        if not ok:
            print_error(
                f"推送到远程仓库失败 ({format_git_error(err)})，请检查网络或权限后手动推送:\n"
                f"  git push --atomic origin {current_branch} {tag_ref}"
            )
            return False
    else:
        print_info(f"正在推送分支 {current_branch} 到 origin...")
        ok, err = _run_git_push_with_retry(
            ["push", "origin", current_branch],
            f"推送分支 {current_branch}",
            max_retries=max_retries,
        )
        if not ok:
            print_error(
                f"推送分支失败 ({format_git_error(err)})，请检查网络或权限后手动推送:\n"
                f"  git push origin {current_branch}\n"
                f"  git push origin -f {tag_ref}"
            )
            return False

        print_info(f"正在强制推送 Tag {tag_name} 到 origin...")
        ok, err = _run_git_push_with_retry(
            ["push", "origin", "-f", tag_ref],
            f"强制推送 Tag {tag_name}",
            max_retries=max_retries,
        )
        if not ok:
            print_error(
                f"推送 Tag 失败 ({format_git_error(err)})，分支已推送但 Tag 未同步，请手动补推:\n"
                f"  git push origin -f {tag_ref}"
            )
            return False

    # 推送后强制核验远端是否确实存在该 Tag（fail-closed，防止静默丢 Tag）
    print_info(f"正在核验远程仓库 origin 是否已收到 Tag [{tag_name}]...")
    remote_ok = check_remote_tag_exists(tag_name)
    if remote_ok is not True:
        print_error(
            f"未能确认远程仓库 origin 存在 Tag [{tag_name}]，GitHub Actions 签名 Release 可能未触发！\n"
            f"请检查网络后手动补推 Tag:\n"
            f"  git push origin {'-f ' if tag_force else ''}{tag_ref}"
        )
        return False

    print_success(f"分支与 Tag [{tag_name}] 已推送并经远端核验通过，GitHub Actions 将自动构建签名 Release！")
    return True


def main():
    # 启用 Windows 控制台 ANSI 颜色
    if sys.platform == "win32":
        os.system("")

    print("=" * 60)
    print("      御风面板（bt_simple）自动化版本发布与 Tag 脚本      ")
    print("=" * 60)

    try:
        current_branch = get_current_branch()
        current_ver, original_content = get_current_app_version()
    except Exception as e:
        print_error(f"初始化检测失败: {e}")
        return 1

    print_info(f"当前分支: {COLOR_GREEN}{current_branch}{COLOR_RESET}")
    print_info(f"当前版本: {COLOR_GREEN}{current_ver}{COLOR_RESET}")

    # 获取目标版本号
    target_ver = None
    if len(sys.argv) > 1 and sys.argv[1].strip():
        target_ver = normalize_version(sys.argv[1])
    else:
        prompt_msg = f"请输入新版本号 (直接回车保持当前版本 [{current_ver}]): "
        user_input = input(prompt_msg).strip()
        if not user_input:
            target_ver = current_ver
        else:
            target_ver = normalize_version(user_input)

    if not validate_version(target_ver):
        print_error(f"版本号格式不合法: '{target_ver}'，示例格式: 2.0.5 或 2.0.5-beta1")
        return 1

    tag_name = f"v{target_ver}"
    commit_msg = f"版本{target_ver}"

    print_info(f"目标发布版本: {COLOR_GREEN}{target_ver}{COLOR_RESET}")
    print_info(f"对应 Git Tag: {COLOR_GREEN}{tag_name}{COLOR_RESET}")
    print_info(f"对应 Commit 消息: {COLOR_GREEN}{commit_msg}{COLOR_RESET}")

    # 检查 tag 是否已经存在（同时核对远端，支持「本地有 Tag 但远端未推送」一键补推）
    skip_tag_create = False
    if check_tag_exists(tag_name):
        remote_exists = check_remote_tag_exists(tag_name)
        if remote_exists is False:
            print_warn(f"检测到本地已有 Tag [{tag_name}]，但远程仓库 origin 尚未收到该 Tag（未触发签名 Release）！")
            print("请选择操作:")
            print(f"  [1] 直接补推当前分支与现有 Tag [{tag_name}] 到 origin [推荐]")
            print(f"  [2] 对当前 HEAD 重新打 Tag [{tag_name}] 并推送到 origin")
            print("  [3] 取消")
            choice = input("请输入选项 [1/2/3] (默认 1): ").strip() or "1"
            if choice == "1":
                skip_tag_create = True
                tag_force = False
            elif choice == "2":
                tag_force = True
            else:
                print_info("已取消操作。")
                return 0
        else:
            print_warn(f"Tag [{tag_name}] 已经存在于本地仓库中！")
            choice = input("是否继续对现有 HEAD 重新打/更新该 Tag? [y/N]: ").strip().lower()
            if choice != "y":
                print_info("已取消操作。")
                return 0
            tag_force = True
    else:
        tag_force = False

    # 检查是否有未提交更改
    status_lines = get_git_status()
    version_file_rel = "web/version.py"
    other_changes = [line for line in status_lines if not line.endswith(version_file_rel)]

    commit_needed = False

    # 1. 版本号是否需要更新写回文件
    if target_ver != current_ver:
        print_info(f"正在更新 {VERSION_FILE} -> APP_VERSION = '{target_ver}'...")
        try:
            update_app_version_file(target_ver, original_content)
        except Exception as e:
            print_error(f"更新版本号文件失败: {e}")
            return 1
        print_success("版本号文件更新成功！")
        commit_needed = True
    else:
        # 目标版本等于当前版本，检查文件本身是否有未提交的修改
        has_version_modified = any(version_file_rel in line for line in status_lines)
        if has_version_modified:
            commit_needed = True

    # 2. 如果工作区有其它修改，提示用户
    stage_all = False
    if other_changes:
        print_warn("检测到工作区存在其它文件的未提交更改:")
        for line in other_changes[:10]:
            print(f"  {line}")
        if len(other_changes) > 10:
            print(f"  ... 还有 {len(other_changes) - 10} 个文件")

        print("\n请选择如何处理未提交的更改:")
        print("  [1] 仅提交版本号文件 (web/version.py) [推荐]")
        print("  [2] 将所有修改一并纳入本次版本提交")
        print("  [3] 中止本次发布流程")
        sel = input("请输入选项 [1/2/3] (默认 1): ").strip() or "1"

        if sel == "2":
            stage_all = True
            commit_needed = True
        elif sel == "3":
            print_info("已中止发布。若刚刚已修改了版本号文件，可检查或还原。")
            return 0
        else:
            stage_all = False

    # 3. 执行 Git Commit (若需要)
    if commit_needed:
        if not commit_release_changes(stage_all, version_file_rel, commit_msg):
            return 1
    else:
        print_info("无需新的 Git commit (文件版本号未变动且无待暂存更改)。")

    # 4. 执行 Git Tag（失败则直接显示失败原因并终止，不做后续推送）
    if skip_tag_create:
        print_info(f"复用本地已有 Tag [{tag_name}]，准备补推到远程仓库...")
    elif not create_release_tag(tag_name, commit_msg, tag_force=tag_force):
        return 1

    # 5. Tag 创建成功后默认直接推送到远程，不再提示确认
    if not push_release_to_origin(current_branch, tag_name, tag_force=tag_force):
        return 1

    print("\n" + "=" * 60)
    print_success(f"版本发布完成: {target_ver} ({tag_name})")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n[INFO] 用户中断操作。")
        sys.exit(130)
