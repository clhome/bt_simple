#!/bin/bash
PATH=/bin:/sbin:/usr/bin:/usr/sbin:/usr/local/bin:/usr/local/sbin:~/bin:/opt/homebrew/bin
DIR=$(cd "$(dirname "$0")"; pwd)
MDIR=$(dirname "$DIR")

export LC_ALL="en_US.UTF-8"

# echo $DIR

PATH=$PATH:$DIR/bin
if [ -f ${DIR}/bin/activate ];then
	source ${DIR}/bin/activate

	if [ "$?" != "0" ];then
		echo "load local python env fail!"
	fi
fi

yf_start_task()
{
    isStart=$(ps aux |grep 'panel_task.py'|grep -v grep|awk '{print $2}')
    if [ "$isStart" == '' ];then
        echo -e "starting yf-tasks... \c"
        cd $DIR && python3 panel_task.py >> ${DIR}/logs/panel_task.log 2>&1 &
        sleep 0.3
        isStart=$(ps aux |grep 'panel_task.py'|grep -v grep|awk '{print $2}')
        if [ "$isStart" == '' ];then
            echo -e "\033[31mfailed\033[0m"
            echo '------------------------------------------------------'
            tail -n 20 $DIR/logs/panel_task.log
            echo '------------------------------------------------------'
            echo -e "\033[31mError: yf-tasks service startup failed.\033[0m"
            return;
        fi
        echo -e "\033[32mdone\033[0m"
    else
        echo "starting yf-tasks... yf-tasks (pid $(echo $isStart)) already running"
    fi
}

yf_start(){
	# 后台任务
	yf_start_task

	# 日志轮转配置自愈（整改项 P1-9.2）：面板内自升级不会跑 deploy.sh，
	# 在这里幂等地下发一遍 /etc/logrotate.d/yf-panel（内容相同则不动文件）。
	# 非阻断：脚本失败只告警并记日志（日志路径见脚本头部），绝不影响面板启动。
	if [ -f "${DIR}/scripts/install/logrotate/install.sh" ];then
		bash "${DIR}/scripts/install/logrotate/install.sh" || echo "[WARN] 日志轮转配置未下发，详见 ${DIR}/logs/logrotate_install.log"
	fi

	cd ${DIR}/web && gunicorn -c setting.py app:app
}


yf_start_debug(){
	if [ ! -f $DIR/logs/panel_task.log ];then
		echo '' > $DIR/logs/panel_task.log
	fi

	python3 panel_task.py >> $DIR/logs/panel_task.log 2>&1 &
	port=7200
    if [ -f /www/server/yufeng_panel/data/port.pl ];then
        port=$(cat /www/server/yufeng_panel/data/port.pl)
    fi

    if [ -f ${DIR}/data/port.pl ];then
        port=$(cat ${DIR}/data/port.pl)
    fi
    cd ${DIR}/web && gunicorn -b :${port} -k gthread -w 1 --threads 5 app:app
	# cd ${DIR}/web && gunicorn -b :${port} -k geventwebsocket.gunicorn.workers.GeventWebSocketWorker -w 1 app:app
}

yf_start_panel(){
	port=7200
	if [ -f ${DIR}/data/port.pl ];then
        port=$(cat ${DIR}/data/port.pl)
    fi
	cd ${DIR}/web && gunicorn -b :${port} -k gthread -w 1 --threads 5 app:app
	# cd ${DIR}/web && gunicorn -b :${port} -k geventwebsocket.gunicorn.workers.GeventWebSocketWorker -w 1  app:app
	
}

yf_start_bgtask(){
	cd ${DIR}/web && gunicorn -c setting.py app:app
	cd ${DIR} && python3 panel_task.py
}


yf_stop()
{
	if [ -f "${DIR}/logs/panel.pid" ]; then
		_pid=$(cat "${DIR}/logs/panel.pid" 2>/dev/null)
		if [ -n "$_pid" ] && kill -0 "$_pid" > /dev/null 2>&1; then
			kill -15 "$_pid" > /dev/null 2>&1
		fi
	fi

	APP_LIST=$(ps aux | grep -E "gunicorn.*(setting\.py|${DIR}).*app:app|gunicorn.*app:app" | grep -v grep | awk '{print $2}')
	for p in $APP_LIST
	do
		if [ ! -r "/proc/${p}/cwd" ] || [ "$(readlink -f "/proc/${p}/cwd" 2>/dev/null)" = "${DIR}/web" ] || tr '\0' ' ' < "/proc/${p}/cmdline" 2>/dev/null | grep -q 'setting.py'; then
			kill -15 "$p" > /dev/null 2>&1
		fi
	done

	TASK_LIST=$(ps aux | grep 'panel_task.py' | grep -v grep | awk '{print $2}')
	for p in $TASK_LIST
	do
		kill -15 "$p" > /dev/null 2>&1
	done
}

case "$1" in
    'start') yf_start;;
    'stop') yf_stop;;
    'restart') 
		yf_stop 
		sleep 2
		yf_start
		;;
	'debug') 
		yf_stop 
		sleep 2
		yf_start_debug
		;;
	'panel') 
		yf_stop 
		sleep 2
		yf_start_panel
		;;
	'task') 
		# yf_stop 
		yf_start_bgtask
		;;
	'uninstall')
		echo -e "\033[31m！！！ 警告 ！！！\033[0m"
		echo -e "该操作将彻底卸载 bt_simple 面板。"
		read -p "确定要继续吗? [yes/no]: " response
		if [ "$response" == "yes" ]; then
			yf_stop
			rm -f /usr/bin/yf
			rm -f /usr/bin/mw
			rm -f /usr/bin/bs
			rm -f /etc/init.d/yf
			rm -f /etc/init.d/mw
			rm -f /etc/init.d/bs
			rm -rf $DIR
			echo "卸载完成。"
		else
			echo "已取消。"
		fi
		;;
esac