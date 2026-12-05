[Unit]
Description=OpenResty is a dynamic web platform based on NGINX and LuaJIT.
After=network.target
StartLimitIntervalSec=60
StartLimitBurst=3

[Service]
Type=forking
PIDFile={$SERVER_PATH}/openresty/nginx/logs/nginx.pid
ExecStartPre={$SERVER_PATH}/openresty/bin/openresty -t -c {$SERVER_PATH}/openresty/nginx/conf/nginx.conf
ExecStart={$SERVER_PATH}/openresty/bin/openresty -c {$SERVER_PATH}/openresty/nginx/conf/nginx.conf
ExecReload={$SERVER_PATH}/openresty/bin/openresty -s reload
ExecStop={$SERVER_PATH}/openresty/bin/openresty -s quit
KillMode=mixed
TimeoutStopSec=15
Restart=on-failure
RestartSec=5s

[Install]
WantedBy=multi-user.target
