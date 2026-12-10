#!/bin/bash
# chkconfig: 2345 55 25


### BEGIN INIT INFO
# Provides:          yf
# Required-Start:    $all
# Required-Stop:     $all
# Default-Start:     2 3 4 5
# Default-Stop:      0 1 6
# Short-Description: starts yf
# Description:       starts yf
### END INIT INFO

RED='\033[31m'
GREEN='\033[32m'
YELLOW='\033[33m'
BLUE='\033[34m'
PLAIN='\033[0m'
BOLD='\033[1m'
SUCCESS='[\033[32mOK\033[0m]'
COMPLETE='[\033[32mDONE\033[0m]'
WARN='[\033[33mWARN\033[0m]'
ERROR='[\033[31mERROR\033[0m]'
WORKING='[\033[34m*\033[0m]'


PATH=/usr/local/bin:/bin:/sbin:/usr/bin:/usr/sbin:/usr/local/bin:/usr/local/sbin:~/bin:/opt/homebrew/bin
export LANG=en_US.UTF-8

PANEL_DIR={$SERVER_PATH}
ROOT_PATH=$(dirname "$PANEL_DIR")
PATH=$PATH:${PANEL_DIR}/bin


if [ -f ${PANEL_DIR}/bin/activate ];then
    source ${PANEL_DIR}/bin/activate
    if [ "$?" != "0" ];then
        echo "load local python env fail!"
    fi
fi

yf_start_panel()
{
    isStart=`ps -ef|grep 'gunicorn -c setting.py app:app' |grep -v grep|awk '{print $2}'`
    if [ "$isStart" == '' ];then
        echo -e "starting yf-panel... \c"
        # 同上：子 shell 自身先重定向再 exec，不把调用方的管道交给面板进程
        # （gunicorn 自身会 daemonize 并接管日志，这里只是兜底，防止配置改动
        #   为前台运行时把调用方挂死）。
        ( cd ${PANEL_DIR}/web && exec gunicorn -c setting.py app:app ) </dev/null >> ${PANEL_DIR}/logs/panel_error.log 2>&1
        port=$(cat ${PANEL_DIR}/data/port.pl)
        isStart=""
        n=0
        while [[ "$isStart" == "" ]];
        do
            echo -e ".\c"
            sleep 0.5
            # isStart=$(lsof -n -P -i:$port|grep LISTEN|grep -v grep|awk '{print $2}'|xargs)
            isStart=$(ss -tulnp | grep ":$port" |grep LISTEN|grep -v grep|awk '{print $2}'|xargs)
            if [[ "$isStart" == "" ]];then
                isStart=$(ps -ef|grep python3|grep yufeng_panel|grep app:app|awk '{print $2}'|xargs)
            fi
            let n+=1
            if [ $n -gt 60 ];then
                break;
            fi
        done
        if [ "$isStart" == '' ];then
            echo -e "\033[31mfailed\033[0m"
            echo '------------------------------------------------------'
            tail -n 20 ${PANEL_DIR}/logs/panel_error.log
            echo '------------------------------------------------------'
            echo -e "\033[31mError: yf-panel service startup failed.\033[0m"
            return;
        fi
        echo -e "\033[32mdone\033[0m"
    else
        echo "starting yf-panel... yf(pid $(echo $isStart)) already running"
    fi
}


yf_start_task()
{
    isStart=$(ps aux |grep 'panel_task.py'|grep -v grep|awk '{print $2}')
    if [ "$isStart" == '' ];then
        echo -e "starting yf-tasks... \c"
        # 必须让「子 shell 自身」先重定向再 exec，不能只重定向被执行的命令：
        # `cd X && cmd >> log 2>&1 &` 会留下一个继承了调用方 stdout/stderr 的子 shell，
        # 它的存活期与 cmd 一样长 —— 调用方（panel_tools.py 用管道读输出）永远等不到
        # EOF，必然超时（真机故障：`yf 1` / `bs 1` 卡死 30 秒后死锁）。
        ( cd ${PANEL_DIR} && exec python3 panel_task.py ) >> ${PANEL_DIR}/logs/panel_task.log 2>&1 </dev/null &
        sleep 0.3
        isStart=$(ps aux |grep 'panel_task.py'|grep -v grep|awk '{print $2}')
        if [ "$isStart" == '' ];then
            echo -e "\033[31mfailed\033[0m"
            echo '------------------------------------------------------'
            tail -n 20 ${PANEL_DIR}/logs/panel_task.log
            echo '------------------------------------------------------'
            echo -e "\033[31mError: yf-tasks service startup failed.\033[0m"
            return;
        fi
        echo -e "\033[32mdone\033[0m"
    else
        echo "starting yf-tasks... yf-tasks (pid $(echo $isStart)) already running"
    fi
}

yf_start()
{
    yf_start_task
	yf_start_panel
}

# /www/server/yufeng_panel/logs/panel_task.lock && service yf restart_task
yf_stop_task()
{
    if [ -f ${PANEL_DIR}/logs/panel_task.lock ];then
        panel_task=$(ps aux | grep 'panel_task.py'|grep -v grep|awk '{print $2}')
        if [ "$panel_task" != '' ];then
            echo -e "\033[32mthe task is running and cannot be stopped\033[0m"
            return 0
        else
            # 进程已死亡，此 lock 文件为残留僵尸锁，自动清理以解除阻塞
            rm -f ${PANEL_DIR}/logs/panel_task.lock
        fi
    fi

    echo -e "stopping yf-tasks... \c";
    panel_task=$(ps aux | grep 'panel_task.py' | grep -v grep | awk '{print $2}')
    for p in $panel_task
    do
        kill -15 "$p" > /dev/null 2>&1
    done
    # 给后台任务最多 5 秒优雅退出窗口，超时再强杀（不再误杀全系统僵尸父进程）
    for _i in 1 2 3 4 5; do
        _left=$(ps aux | grep 'panel_task.py' | grep -v grep | awk '{print $2}')
        [ -z "$_left" ] && break
        sleep 1
    done
    panel_task=$(ps aux | grep 'panel_task.py' | grep -v grep | awk '{print $2}')
    for p in $panel_task
    do
        kill -9 "$p" > /dev/null 2>&1
    done
    echo -e "\033[32mdone\033[0m"
}

yf_stop_panel()
{
    echo -e "stopping yf-panel... \c";
    pidfile=${PANEL_DIR}/logs/panel.pid
    if [ -f "$pidfile" ];then
        pid=$(cat "$pidfile" 2>/dev/null)
        if [ -n "$pid" ] && kill -0 "$pid" > /dev/null 2>&1; then
            # 校验 /proc/<pid>/cmdline 确属面板 gunicorn 进程，防止 PID 复用误杀
            if [ ! -r "/proc/${pid}/cmdline" ] || tr '\0' ' ' < "/proc/${pid}/cmdline" 2>/dev/null | grep -q 'gunicorn'; then
                kill -15 "$pid" > /dev/null 2>&1
                for _i in 1 2 3 4 5; do
                    kill -0 "$pid" > /dev/null 2>&1 || break
                    sleep 1
                done
                kill -9 "$pid" > /dev/null 2>&1
            fi
        fi
        rm -f "$pidfile"
    fi

    APP_LIST=$(ps aux | grep 'gunicorn -c setting.py app:app' | grep -v grep | awk '{print $2}')
    for p in $APP_LIST
    do
        kill -15 "$p" > /dev/null 2>&1
    done
    sleep 1
    APP_LIST=$(ps aux | grep 'gunicorn -c setting.py app:app' | grep -v grep | awk '{print $2}')
    for p in $APP_LIST
    do
        kill -9 "$p" > /dev/null 2>&1
    done
    echo -e "\033[32mdone\033[0m"
}

yf_stop()
{
    yf_stop_task
    yf_stop_panel
}

yf_status()
{
    isStart=$(ps aux|grep 'gunicorn -c setting.py app:app'|grep -v grep|awk '{print $2}')
    if [ "$isStart" != '' ];then
        echo -e "\033[32myf (pid $(echo $isStart)) already running\033[0m"
    else
        echo -e "\033[31myf not running\033[0m"
    fi
    
    isStart=$(ps aux |grep 'panel_task.py'|grep -v grep|awk '{print $2}')
    if [ "$isStart" != '' ];then
        echo -e "\033[32myf-task (pid $isStart) already running\033[0m"
    else
        echo -e "\033[31myf-task not running\033[0m"
    fi
}


yf_reload()
{
	isStart=$(ps aux|grep 'gunicorn -c setting.py app:app'|grep -v grep|awk '{print $2}')
    
    if [ "$isStart" != '' ];then
    	echo -e "reload yf... \c";
	    arr=`ps aux|grep 'gunicorn -c setting.py app:app'|grep -v grep|awk '{print $2}'`
		for p in $arr
        do
                kill -9 $p
        done
        cd ${PANEL_DIR}/web && gunicorn -c setting.py app:app
        isStart=`ps aux|grep 'gunicorn -c setting.py app:app'|grep -v grep|awk '{print $2}'`
        if [ "$isStart" == '' ];then
            echo -e "\033[31mfailed\033[0m"
            echo '------------------------------------------------------'
            tail -n 20 ${PANEL_DIR}/logs/panel_error.log
            echo '------------------------------------------------------'
            echo -e "\033[31mError: yf service startup failed.\033[0m"
            return;
        fi
        echo -e "\033[32mdone\033[0m"
    else
        echo -e "\033[31myf not running\033[0m"
        yf_start
    fi
}

yf_close(){
    cd ${PANEL_DIR} && python3 panel_tools.py cli 14
}

yf_open()
{
    cd ${PANEL_DIR} && python3 panel_tools.py cli 15
}

yf_unbind_domain()
{
    if [ -f ${PANEL_DIR}/data/bind_domain.pl ];then
        rm -rf ${PANEL_DIR}/data/bind_domain.pl
    fi
}

yf_unbind_ssl()
{
    if [ -f ${PANEL_DIR}/local ];then
        rm -rf ${PANEL_DIR}/local
    fi

    if [ -f ${PANEL_DIR}/nginx ];then
        rm -rf ${PANEL_DIR}/nginx
    fi

    if [ -f ${PANEL_DIR}/ssl/choose.pl ];then
        rm -rf ${PANEL_DIR}/ssl/choose.pl
    fi
}

error_logs()
{
	tail -n 100 ${PANEL_DIR}/logs/panel_error.log
}

# 00----00----00----00----00----00----00----00----00----00----00----00----00----00

function AutoSizeStr(){
    NAME_STR=$1
    NAME_NUM=$2

    NAME_STR_LEN=`echo "$NAME_STR" | wc -L`
    NAME_NUM_LEN=`echo "$NAME_NUM" | wc -L`

    fix_len=35
    remaining_len=`expr $fix_len - $NAME_STR_LEN - $NAME_NUM_LEN`
    FIX_SPACE=' '
    for ((ass_i=1;ass_i<=$remaining_len;ass_i++))
    do 
        FIX_SPACE="$FIX_SPACE "
    done
    echo -e " ❖   ${1}${FIX_SPACE}${2})"
}

# ------------------------------------------------------------------
# 更新入口：一律执行**本地** deploy.sh
#
# 安全背景（重要，勿改回）：历史上这里是
#     bash <(curl -fsSL https://panel.yftec.top/deploy.sh) update
# 即「从第三方域名拉脚本、无任何校验、以 root 自动执行」。
# 配合安装时写入的月度自动更新计划任务，等于把每台面板的 root 权限
# 交给一个可变 URL —— 域名被劫持/过期即全网 RCE。
# 现在改为执行本地已落地的 deploy.sh；它自己会走「已签名发布包 + 验签」
# 路径（见 deploy.sh 的 yf_fetch_signed_release）。
# ------------------------------------------------------------------
yf_deploy_script(){
    if [ -f "${PANEL_DIR}/deploy.sh" ]; then
        echo "${PANEL_DIR}/deploy.sh"
        return 0
    fi
    return 1
}

yf_require_deploy_script(){
    local script
    script=$(yf_deploy_script) || {
        echo -e "${RED}未找到本地更新脚本 ${PANEL_DIR}/deploy.sh${PLAIN}"
        echo "出于安全考虑，不再从网络直接拉取脚本执行。"
        echo "请重新执行一次官方安装命令以恢复（下载后先查看再执行）："
        echo "  curl -fsSL https://panel.yftec.top/deploy.sh -o /tmp/yf_deploy.sh"
        echo "  bash /tmp/yf_deploy.sh install"
        return 1
    }
    echo "$script"
}

yf_install(){
   if [ -f ${PANEL_DIR}/task.py ];then
        echo "与后续版本差异太大,不再提供更新"
        exit 0
    fi

    local script
    script=$(yf_require_deploy_script) || exit 1
    echo "bash ${script} install"
    bash "${script}" install
    yf_clean_lib
    bash "${script}" install
}

yf_update()
{
    if [ -f ${PANEL_DIR}/task.py ];then
        echo "与后续版本差异太大,不再提供更新"
        exit 0
    fi

    local script
    script=$(yf_require_deploy_script) || exit 1
    echo "bash ${script} update"
    bash "${script}" update
}

yf_update_dev()
{
    if [ -f ${PANEL_DIR}/task.py ];then
        echo "与后续版本差异太大,不再提供更新"
        exit 0
    fi

    local script
    script=$(yf_require_deploy_script) || exit 1
    echo "bash ${script}"
    yf_clean_lib
    bash "${script}"
    cd ${PANEL_DIR}
}

yf_dev()
{
    if [ -f ${PANEL_DIR}/task.py ];then
        echo "与后续版本差异太大,不再提供更新"
        exit 0
    fi

    local script
    script=$(yf_require_deploy_script) || exit 1
    echo "bash ${script}"
    bash "${script}"
    cd ${PANEL_DIR}
}

yf_update_venv()
{
    rm -rf ${PANEL_DIR}/bin
    rm -rf ${PANEL_DIR}/lib64
    rm -rf ${PANEL_DIR}/lib

    local script
    script=$(yf_require_deploy_script) || exit 1
    echo "bash ${script}"
    bash "${script}"

    cd ${PANEL_DIR}
}

# 回滚到上一次升级前的代码与数据（升级前由 deploy.sh 自动备份）
yf_rollback(){
    local script
    script=$(yf_require_deploy_script) || exit 1
    bash "${script}" rollback
}

# 面板库结构诊断（只读，不改库）
yf_db_check(){
    local script
    script=$(yf_require_deploy_script) || exit 1
    bash "${script}" db-check
}

# 面板库结构自愈（对齐缺失的表/列，升级前也会自动跑）
yf_migrate(){
    local script
    script=$(yf_require_deploy_script) || exit 1
    bash "${script}" migrate
}

# 修复面板（服务脚本重建 / 库完整性 + 结构对齐 / 权限 / 日志轮转 / 重启）
# 与交互式 `yf` 菜单里的 (16) 是同一个实现（panel_tools.py cli 16）
yf_repair(){
    cd ${PANEL_DIR} && python3 ${PANEL_DIR}/panel_tools.py cli 16
}

# 单端口(80/443)面板共存：交互向导走 `yf 33`，命令行走 `yf proxy [80|443|status|off]`
yf_proxy(){
    cd ${PANEL_DIR} && python3 ${PANEL_DIR}/panel_tools.py proxy "$@"
}

yf_mirror()
{
    LOCAL_ADDR=common
    cn=$(curl -fsSL -m 10 -s http://ipinfo.io/json | grep "\"country\": \"CN\"")
    if [ ! -z "$cn" ] || [ "$?" == "0" ] ;then
        LOCAL_ADDR=cn
    fi

    if [ "$LOCAL_ADDR" == "common" ];then
        bash <(curl --insecure -sSL https://raw.githubusercontent.com/supermanito/LinuxMirrors/main/ChangeMirrors.sh)
    else
        bash <(curl -sSL https://linuxmirrors.cn/main.sh)
    fi
    cd ${ROOT_PATH}
}

yf_install_app()
{
    bash ${PANEL_DIR}/scripts/quick/app.sh
}

yf_close_admin_path(){
    cd ${PANEL_DIR} && python3 panel_tools.py cli 6
}

yf_force_kill()
{
    PLIST=`ps -ef|grep app:app |grep -v grep|awk '{print $2}'`
    for i in $PLIST
    do
        kill -9 $i
    done

    pids=`ps -ef|grep task.py | grep -v grep |awk '{print $2}'`
    for p in $pids
    do
        kill -9 $p
    done
}

yf_debug(){
    yf_stop
    yf_force_kill

    port=7200    
    if [ -f ${PANEL_DIR}/data/port.pl ];then
        port=$(cat ${PANEL_DIR}/data/port.pl)
    fi

    if [ -d ${PANEL_DIR}/web ];then
        cd ${PANEL_DIR}/web
    fi
    # gunicorn -b :$port -k geventwebsocket.gunicorn.workers.GeventWebSocketWorker -w 1  app:app
    gunicorn -b :$port -k gevent -w 1  app:app
}

yf_connect_mysql(){
    # choose mysql login

    declare -A DB_TYPE

    if [ -d "${ROOT_PATH}/mysql" ];then
        DB_TYPE["mysql"]="mysql"
    fi

    if [ -d "${ROOT_PATH}/mariadb" ];then
        DB_TYPE["mariadb"]="mariadb"
    fi

    if [ -d "${ROOT_PATH}/mysql-apt" ];then
        DB_TYPE["mysql-apt"]="mysql-apt"
    fi

    if [ -d "${ROOT_PATH}/mysql-yum" ];then
        DB_TYPE["mysql-yum"]="mysql-yum"
    fi

    if [ -d "${ROOT_PATH}/mysql-community" ];then
        DB_TYPE["mysql-community"]="mysql-community"
    fi

    SOURCE_LIST_KEY_SORT_TMP=$(echo ${!DB_TYPE[@]} | tr ' ' '\n' | sort -n)
    SOURCE_LIST_KEY=(${SOURCE_LIST_KEY_SORT_TMP//'\n'/})
    SOURCE_LIST_LEN=${#DB_TYPE[*]}

    if [ "$SOURCE_LIST_LEN" == "0" ]; then
        echo -e "no data!"
        exit 1
    fi

    cm_i=0
    for M in ${SOURCE_LIST_KEY[@]}; do
        num=`expr $cm_i + 1`
        AutoSizeStr "${M}" "$num"
        cm_i=`expr $cm_i + 1`
    done
    CHOICE_A=$(echo -e "\n${BOLD}└─ Please select and enter the database you want to log in to [ 1-${SOURCE_LIST_LEN} ]：${PLAIN}")
    read -p "${CHOICE_A}" INPUT

    if [ "$INPUT" == "" ]; then
        INPUT=1
    fi

    if [ "$INPUT" -lt "0" ] || [ "$INPUT" -gt "${SOURCE_LIST_LEN}" ]; then
        echo -e "\nBoundary error not selected!"
        exit 1
    fi

    INPUT=`expr $INPUT - 1`
    INPUT_KEY=${SOURCE_LIST_KEY[$INPUT]}
    CHOICE_DB=${DB_TYPE[$INPUT_KEY]}
    echo "login to ${CHOICE_DB}:"

    pwd=$(cd ${ROOT_PATH}/yufeng_panel && python3 ${ROOT_PATH}/yufeng_panel/plugins/${CHOICE_DB}/index.py root_pwd)
    if [ "$pwd" == "admin" ];then
        pwd=""
    fi

    if [ "$CHOICE_DB" == "mysql" ];then
        ${ROOT_PATH}/mysql/bin/mysql -uroot -p"${pwd}"
    fi

    if [ "$CHOICE_DB" == "mariadb" ];then
        ${ROOT_PATH}/mariadb/bin/mariadb  -S ${ROOT_PATH}/mariadb/mysql.sock -uroot -p"${pwd}"
    fi

    if [ "$CHOICE_DB" == "mysql-community" ];then
        ${ROOT_PATH}/mysql-community/bin/mysql -S ${ROOT_PATH}/mysql-community/mysql.sock -uroot -p"${pwd}"
    fi

    if [ "$CHOICE_DB" == "mysql-apt" ];then
        ${ROOT_PATH}/mysql-apt/bin/usr/bin/mysql -S ${ROOT_PATH}/mysql-apt/mysql.sock -uroot -p"${pwd}"
    fi

    if [ "$CHOICE_DB" == "mysql-yum" ];then
        ${ROOT_PATH}/mysql-yum/bin/usr/bin/mysql -S ${ROOT_PATH}/mysql-yum/mysql.sock -uroot -p"${pwd}"
    fi
}


yf_connect_pgdb(){
    if [ ! -d "${ROOT_PATH}/postgresql" ];then
        echo -e "postgresql not install!"
        exit 1
    fi


    pwd=$(cd ${PANEL_DIR} && python3 ${PANEL_DIR}/plugins/postgresql/index.py root_pwd)
    export PGPASSWORD=${pwd}
    echo "${ROOT_PATH}/postgresql/bin/psql -U postgres -W"
    ${ROOT_PATH}/postgresql/bin/psql -U postgres -W
}


yf_mongodb(){
    CONF="${ROOT_PATH}/mongodb/mongodb.conf"
    if [ ! -f "$CONF" ]; then
        echo -e "not install mongodb!"
        exit 1
    fi

    MGDB_PORT=$(cat $CONF |grep port|grep -v '#'|awk '{print $2}')
    MGDB_AUTH=$(cat $CONF |grep authorization | grep -v '#'|awk '{print $2}')

    AUTH_STR=""
    if [[ "$MGDB_AUTH" == "enabled" ]];then
        pwd=$(cd ${PANEL_DIR} && python3 ${PANEL_DIR}/plugins/mongodb/index.py root_pwd)
        AUTH_STR="-u root -p ${pwd}"
    fi

    CLIEXEC="${ROOT_PATH}/mongodb/bin/mongosh --port ${MGDB_PORT} ${AUTH_STR}"
    echo $CLIEXEC
    ${CLIEXEC}
}


yf_redis(){
    CONF="${ROOT_PATH}/redis/redis.conf"

    if [ ! -f "$CONF" ]; then
        echo -e "not install redis!"
        exit 1
    fi

    REDISPORT=$(cat $CONF |grep port|grep -v '#'|awk '{print $2}')
    REDISPASS=$(cat $CONF |grep requirepass|grep -v '#'|awk '{print $2}')
    if [ "$REDISPASS" != "" ];then
        REDISPASS=" -a $REDISPASS"
    fi
    CLIEXEC="${ROOT_PATH}/redis/bin/redis-cli -p $REDISPORT$REDISPASS"
    echo $CLIEXEC
    ${CLIEXEC}
}

yf_valkey(){
    CONF="${ROOT_PATH}/valkey/valkey.conf"

    if [ ! -f "$CONF" ]; then
        echo -e "not install valkey!"
        exit 1
    fi

    REDISPORT=$(cat $CONF |grep port|grep -v '#'|awk '{print $2}')
    REDISPASS=$(cat $CONF |grep requirepass|grep -v '#'|awk '{print $2}')
    if [ "$REDISPASS" != "" ];then
        REDISPASS=" -a $REDISPASS"
    fi
    CLIEXEC="${ROOT_PATH}/valkey/bin/valkey-cli -p $REDISPORT$REDISPASS"
    echo $CLIEXEC
    ${CLIEXEC}
}

yf_ssh(){
    cd ${PANEL_DIR} && python3 panel_tools.py cli 202

    if [[ "$?" == "0" ]]; then
        POS=$(echo -e "\n${BLUE}└─ 选择登陆终端：${PLAIN}")
        read -p "${POS}" INPUT
        SSS=`cd ${PANEL_DIR} && python3 panel_tools.py cli 202 $INPUT`
        # echo "info:$SSS"
        # SSS="127.0.0.1|22|root|xx"
        IFS='|' read -r SERVER_IP SERVER_PORT SERVER_USER SERVER_PASS <<< "$SSS"
        echo "Attempting SSH connection to $SERVER_USER@$SERVER_IP:$SERVER_PORT"
        sshpass -p "$SERVER_PASS" ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10 -p "$SERVER_PORT" "$SERVER_USER@$SERVER_IP"
    fi
}

yf_venv(){
    cd ${PANEL_DIR} && source bin/activate
}

yf_clean_lib(){
    cd ${PANEL_DIR} && rm -rf lib
    cd ${PANEL_DIR} && rm -rf lib64
    cd ${PANEL_DIR} && rm -rf bin
    cd ${PANEL_DIR} && rm -rf include
}

yf_list(){
    # 双语 CLI 命令清单（P2-2：语言集中读取，新增/变更命令时 en 与 zh 两侧必须严格同步保持一致）
    local lang="zh-CN"
    if [ -f "${PANEL_DIR}/data/language.pl" ]; then
        lang=$(cat "${PANEL_DIR}/data/language.pl" 2>/dev/null | tr -d '\r\n ')
    fi

    if [ "$lang" = "en" ]; then
        echo -e "yf default         - Display default panel information"
        echo -e "yf db              - Connect to MySQL"
        echo -e "yf pgdb            - Connect to PostgreSQL"
        echo -e "yf mongodb         - Connect to MongoDB"
        echo -e "yf redis           - Connect to Redis"
        echo -e "yf valkey          - Connect to Valkey"
        echo -e "yf lang            - Switch panel language (zh-CN/en)"
        echo -e "yf install         - Run install script"
        echo -e "yf update          - Update to latest production version"
        echo -e "yf update_dev      - Update to latest dev version"
        echo -e "yf rollback        - Rollback to previous version"
        echo -e "yf db-check        - Check database structure (read-only)"
        echo -e "yf migrate         - Align panel database schema (self-heal)"
        echo -e "yf repair          - Repair panel (service scripts/db/perms/logrotate, restart)"
        echo -e "yf proxy           - Panel on port 80/443 alongside sites (interactive)"
        echo -e "yf proxy status    - Check the single-port coexist config"
        echo -e "yf proxy off       - Disable single-port coexist and restore sites"
        echo -e "yf migrate_restore - Restore Pagoda (BT) software data"
        echo -e "yf debug           - Start panel in debug mode"
        echo -e "yf list            - Show CLI command list"
    else
        echo -e "yf default         - 显示面板默认信息"
        echo -e "yf db              - 连接MySQL"
        echo -e "yf pgdb            - 连接PostgreSQL"
        echo -e "yf mongodb         - 连接MongoDB"
        echo -e "yf redis           - 连接Redis"
        echo -e "yf valkey          - 连接Valkey"
        echo -e "yf lang            - 切换面板语言 (zh-CN/en)"
        echo -e "yf install         - 执行安装脚本"
        echo -e "yf update          - 更新到正式环境最新代码"
        echo -e "yf update_dev      - 更新到测试环境最新代码"
        echo -e "yf rollback        - 回滚到上一次升级前的版本"
        echo -e "yf db-check        - 诊断面板库结构（只读）"
        echo -e "yf migrate         - 对齐面板库结构（自愈）"
        echo -e "yf repair          - 修复面板（服务脚本/库/权限/日志轮转，重启）"
        echo -e "yf proxy           - 配置单端口(80/443)面板共存（交互向导）"
        echo -e "yf proxy status    - 体检单端口共存配置"
        echo -e "yf proxy off       - 关闭单端口共存并恢复站点配置"
        echo -e "yf migrate_restore - 一键恢复宝塔面板软件数据"
        echo -e "yf debug           - 调式开发面板"
        echo -e "yf list            - 显示命令列表"
    fi
}

yf_default(){
    cd ${PANEL_DIR}
    port=7200
    scheme=$(cd ${PANEL_DIR} && python3 ${PANEL_DIR}/panel_tools.py panel_ssl_type)
    
    if [ -f ${PANEL_DIR}/data/port.pl ];then
        port=$(cat ${PANEL_DIR}/data/port.pl)
    fi

    local lang="zh-CN"
    if [ -f "${PANEL_DIR}/data/language.pl" ]; then
        lang=$(cat "${PANEL_DIR}/data/language.pl" 2>/dev/null | tr -d '\r\n ')
    fi

    if [ ! -f ${PANEL_DIR}/data/default.pl ];then
        if [ "$lang" = "en" ]; then
            echo -e "\033[33mInstall Failed: default password file not found.\033[0m"
        else
            echo -e "\033[33mInstall Failed: 默认密码文件未找到。\033[0m"
        fi
        exit 1
    fi

    password=$(cat ${PANEL_DIR}/data/default.pl)
    admin_path=$(cd ${PANEL_DIR} && python3 ${PANEL_DIR}/panel_tools.py admin_path)

    # 抽取公共网络与版本数据计算，消除双语分支代码复制与漂移风险（P2-4）
    # 优先使用面板虚拟环境 Python，确保 bcrypt 等依赖正常加载（P1-9）
    local py_bin="python3"
    if [ -f "${PANEL_DIR}/bin/python" ]; then
        py_bin="${PANEL_DIR}/bin/python"
    elif [ -f "${PANEL_DIR}/bin/python3" ]; then
        py_bin="${PANEL_DIR}/bin/python3"
    fi

    v4=""
    local_ip=""
    if [ "$address" == "" ];then
        v4=$(cd ${PANEL_DIR} && ${py_bin} ${PANEL_DIR}/panel_tools.py getServerIp 4)
        local_ip=$(cd ${PANEL_DIR} && ${py_bin} ${PANEL_DIR}/panel_tools.py getLocalIp)
    fi
    panel_bind_domain=$(cd ${PANEL_DIR} && ${py_bin} ${PANEL_DIR}/panel_tools.py panel_bind_domain)
    version_raw=""
    if [ -f ${PANEL_DIR}/.version ]; then
        version_raw=$(cat ${PANEL_DIR}/.version | sed 's/^v//')
    fi
    u_name=$(cd ${PANEL_DIR} && ${py_bin} ${PANEL_DIR}/panel_tools.py username)
    u_pwd=$(cd ${PANEL_DIR} && ${py_bin} ${PANEL_DIR}/panel_tools.py password)
    show_panel_ip="$port|"

    if [ "$lang" = "en" ]; then
        if [ "$address" == "" ];then
            address="Internal URL: ${scheme}://$local_ip:$port$admin_path"
            if [ "$v4" != "" ] && [ "$v4" != "$local_ip" ]; then
                address="${address}\nExternal URL: ${scheme}://$v4:$port$admin_path"
            fi
        else
            address="Panel URL: ${scheme}://$address:$port$admin_path"
        fi

        # bind domain check
        if [ "$panel_bind_domain" != "" ];then
            address="Domain Panel URL: ${scheme}://$panel_bind_domain:$port$admin_path\n${address}"
        fi

        version="${version_raw:+[${version_raw}] }"
        echo -e "=================================================================="
        echo -e "\033[32m${version}Yufeng Panel Information\033[0m"
        echo -e "=================================================================="
        echo -e "$address"
        echo -e "$u_name"
        echo -e "$u_pwd"
        echo -e "\033[33mNote:\033[0m"
        echo -e "\033[33mIf unable to access the panel, please open ports in your security group (${show_panel_ip}80|443|22).\033[0m"
        echo -e "\033[33mPlease keep your credentials safe! If forgotten or encrypted, run 'yf 11' to reset password.\033[0m"
        echo -e "=================================================================="
    else
        if [ "$address" == "" ];then
            address="内网 御风面板URL: ${scheme}://$local_ip:$port$admin_path"
            if [ "$v4" != "" ] && [ "$v4" != "$local_ip" ]; then
                address="${address}\n外网 御风面板URL: ${scheme}://$v4:$port$admin_path"
            fi
        else
            address="御风面板URL: ${scheme}://$address:$port$admin_path"
        fi

        # bind domain check
        if [ "$panel_bind_domain" != "" ];then
            address="御风面板URL: ${scheme}://$panel_bind_domain:$port$admin_path\n${address}"
        fi

        version="${version_raw:+【${version_raw}】}"
        echo -e "=================================================================="
        echo -e "\033[32m${version}御风面板信息\033[0m"
        echo -e "=================================================================="
        echo -e "$address"
        echo -e "$u_name"
        echo -e "$u_pwd"
        echo -e "\033[33m提示:\033[0m"
        echo -e "\033[33m如果无法访问面板，请在安全组开放端口 (${show_panel_ip}80|443|22)。\033[0m"
        echo -e "\033[33m请保存好你的密码，关闭后无法再次明文查看！如初始密码已修改或显示为已加密存储，请使用 yf 11 进行密码重置。\033[0m"
        echo -e "=================================================================="
    fi
}

case "$1" in
    'start') yf_start;;
    'stop') yf_stop;;
    'reload') yf_reload;;
    'restart') 
        yf_stop
        sleep 2
        yf_start
        yf_default;;
    'restart_panel')
        yf_stop_panel
        sleep 2
        yf_start_panel
        yf_default;;
    'restart_task')
        yf_stop_task 
        sleep 2
        yf_start_task
        yf_default;;
    'status') yf_status;;
    'logs') error_logs;;
    'close') yf_close;;
    'open') yf_open;;
    'install') yf_install;;
    'update') yf_update;;
    'rollback') yf_rollback;;
    'db-check') yf_db_check;;
    'migrate') yf_migrate;;
    'repair') yf_repair;;
    'proxy') yf_proxy "${@:2}";;
    'dev') yf_dev;;
    'update_dev') yf_update_dev;;
    'install_app') yf_install_app;;
    'close_admin_path') yf_close_admin_path;;
    'unbind_domain') yf_unbind_domain;;
    'unbind_ssl') yf_unbind_ssl;;
    'lang')
        cd ${PANEL_DIR} && python3 ${PANEL_DIR}/panel_tools.py lang $2
        ;;
    'debug') yf_debug;;
    'mirror') yf_mirror;;
    'db') yf_connect_mysql;;
    'pgdb') yf_connect_pgdb;;
    'redis') yf_redis;;
    'valkey')yf_valkey;;
    'mongodb') yf_mongodb;;
    'ssh') yf_ssh;;
    'venv') yf_update_venv;;
    'clean_lib') yf_clean_lib;;
    'list') yf_list;;
    'default') yf_default;;
    'migrate_restore')
        cd ${PANEL_DIR} && python3 ${PANEL_DIR}/panel_tools.py cli migrate_restore
        ;;
    'uninstall')
        if [ -f ${PANEL_DIR}/scripts/uninstall.sh ];then
            bash ${PANEL_DIR}/scripts/uninstall.sh
        else
            echo "uninstall script not found!"
        fi
        ;;
    *)
        cd ${PANEL_DIR} && python3 ${PANEL_DIR}/panel_tools.py cli $1
        ;;
esac
