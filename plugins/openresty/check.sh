#!/bin/bash
PATH=/bin:/sbin:/usr/bin:/usr/sbin:/usr/local/bin:/usr/local/sbin:~/bin:/opt/homebrew/bin
export PATH

# OpenResty服务名称（systemd unit 由 plugins/openresty/index.py::initDreplace 生成）
service_name="openresty"

# 并发互斥锁：防止定时任务与手动执行并发拉起 OpenResty 造成端口抢占
if command -v flock >/dev/null 2>&1; then
    exec 9>/tmp/yf_openresty_check.lock
    if ! flock -n 9; then
        echo "OpenResty检查任务已在运行，跳过本次并发执行"
        exit 0
    fi
fi

# 面板/server 目录从脚本自身位置反推，与 core/yf.getServerDir() 口径一致：
#   <panel>/plugins/openresty/check.sh -> panel=<panel>, server=dirname(panel)（目录名为 server）
script_dir=$(cd "$(dirname "$0")" && pwd)
panel_dir=$(dirname "$(dirname "$script_dir")")
server_dir=$(dirname "$panel_dir")
if [ "$(basename "$server_dir")" != "server" ]; then
    server_dir="$panel_dir/server"
fi
resty_bin="$server_dir/openresty/bin/openresty"
pid_file="$server_dir/openresty/nginx/logs/nginx.pid"

# 只认 OpenResty 自己的进程：旧写法 `ps -ef|grep nginx` 会命中任何命令行里含 nginx 的
# 无关进程（vim nginx.conf、tail -f nginx 日志、面板自身的 python 命令行），从而把
# 「未运行」误判成「运行中」或误杀无关进程；`xargs kill` 缺 -r 时还会空跑一次。
resty_pids() {
    ps -ef | grep -E "$resty_bin|nginx: master process.*openresty|nginx: worker process|nginx: cache" | grep -v grep | grep -v python | awk '{print $2}'
}

# 优雅停止脱管残留进程：先 SIGTERM 等待最多 2 秒，仍有残留再 SIGKILL，杜绝孤儿 worker 霸占端口
cleanup_orphan_resty() {
    local pids
    pids=$(resty_pids)
    if [ -z "$pids" ]; then
        return 0
    fi
    echo "$pids" | xargs -r kill -TERM 2>/dev/null
    local i=0
    while [ "$i" -lt 10 ]; do
        sleep 0.2
        pids=$(resty_pids)
        if [ -z "$pids" ]; then
            return 0
        fi
        i=$((i + 1))
    done
    echo "$pids" | xargs -r kill -9 2>/dev/null
    sleep 0.3
}

# 检查 80/443 是否被非 nginx/openresty 进程占用（如系统自带 apache2/caddy），避免盲目拉起触发重启风暴
has_foreign_port_conflict() {
    if ! command -v ss >/dev/null 2>&1; then
        return 1
    fi
    local foreign
    foreign=$(ss -tplnp '( sport = :80 or sport = :443 )' 2>/dev/null | grep 'users:(' | grep -Ev '"(nginx|openresty)"')
    if [ -n "$foreign" ]; then
        echo "检测到 80/443 端口被非 OpenResty 服务占用，跳过自动拉起：$foreign"
        return 0
    fi
    return 1
}

# 若 systemd 正在启动或重载中，跳过本次检查，避免打断正常切换流程
active_state=$(systemctl show -p ActiveState --value "$service_name" 2>/dev/null)
if [ "$active_state" = "activating" ] || [ "$active_state" = "reloading" ]; then
    echo "OpenResty 处于 ${active_state} 状态，跳过本次检查"
    exit 0
fi

# 检查OpenResty是否正在运行
if systemctl is-active --quiet "$service_name"; then
    # 僵尸进程判定以 pid 文件里的主进程为准（nginx 自己维护），避免 ps 文本匹配的假阳性
    master_pid=""
    if [ -f "$pid_file" ]; then
        master_pid=$(cat "$pid_file" 2>/dev/null | tr -dc '0-9')
    fi
    zombie_processes=0
    if [ -n "$master_pid" ]; then
        zombie_processes=$(ps -o state= -p "$master_pid" 2>/dev/null | grep -c Z)
    fi
    if [ "$zombie_processes" -gt 0 ]; then
        echo "kill openresty 僵尸进程"
        cleanup_orphan_resty
        echo "检测到OpenResty僵尸进程，正在重启服务..."
        systemctl restart "$service_name"
        echo "服务已重启"
    else
        echo "OpenResty运行正常"
    fi
else
    if has_foreign_port_conflict; then
        exit 0
    fi
    echo "kill openresty"
    cleanup_orphan_resty
    echo "OpenResty未运行，正在启动服务..."
    systemctl start "$service_name"
    echo "服务已启动"
fi

RESTY_IDS=$(resty_pids)
if [ "$RESTY_IDS" == "" ];then
    if has_foreign_port_conflict; then
        exit 0
    fi
    systemctl start "$service_name"
    echo "OpenResty未运行，正在启动服务..."
fi
