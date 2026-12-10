var api = YfPlugin.createApi('docker');
var pt = YfI18n.createPluginTranslator('docker');

// HTML 转义：容器名/镜像名/挂载路径/IP 池/仓库信息都来自用户输入或 docker 输出，
// 直接拼进 .html() 即存储型 XSS（与 A09/A11 同族）。
// 正则里的引号写成 \x22/\x27：旧版前端「引号配对」静态扫描器会把 /\"/g 里的引号
// 当成字符串开头，导致后续代码全部误判（php.js/rsyncd.js 已踩过）。
function dockerEsc(v) {
    if (v === null || typeof v === 'undefined') return '';
    return String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/\x22/g, '&quot;').replace(/\x27/g, '&#39;');
}

// onclick 参数转义：属性值先过 HTML 实体解码再交给 JS，&#39; 会被解码回 ' 而逃逸，
// 因此必须用 \xNN 形式（同 task_manager tmJsArg / gitea gtJsArg）。
function dockerJsArg(v) {
    if (v === undefined || v === null) return '';
    return String(v)
        .replace(/\\/g, '\\\\')
        .replace(/'/g, '\\x27')
        .replace(/"/g, '\\x22')
        .replace(/</g, '\\x3c')
        .replace(/>/g, '\\x3e')
        .replace(/&/g, '\\x26')
        .replace(/[\r\n]/g, ' ');
}

var _dockerConReqId = 0;
var _dockerImageReqId = 0;
window.docker_con_stats = {};

function dockerFormatBytes(val) {
    if (val === null || val === undefined || val === '' || isNaN(Number(val))) {
        return '-';
    }
    var n = Number(val);
    if (n < 0) return '-';
    if (typeof toSize === 'function') {
        return toSize(n);
    }
    return n + ' B';
}

function dockerFormatShortTime(ts) {
    var full = (typeof getFormatTime === 'function') ? String(getFormatTime(ts) || '') : String(ts || '');
    return full.trim().split(/\s+/)[0] || full;
}

function dockerFormatCompactCpu(cpuPerc) {
    if (cpuPerc === null || cpuPerc === undefined || cpuPerc === '') return '-';
    var n = parseFloat(String(cpuPerc).replace('%', '').trim());
    if (isNaN(n) || n < 0) return '-';
    return Math.round(n) + '%';
}

function dockerFormatCompactMem(memUsed) {
    if (!memUsed) return '-';
    var m = String(memUsed).trim().match(/^([0-9.]+)\s*([a-zA-Z]+)$/);
    if (!m) return String(memUsed).trim();
    var val = Math.round(parseFloat(m[1]));
    if (isNaN(val)) return '-';
    var u = m[2].toUpperCase();
    var unit = 'B';
    if (u.indexOf('T') === 0) unit = 'T';
    else if (u.indexOf('G') === 0) unit = 'G';
    else if (u.indexOf('M') === 0) unit = 'M';
    else if (u.indexOf('K') === 0) unit = 'K';
    return val + unit;
}

function dockerFormatCompactBytes(val) {
    if (val === null || val === undefined || val === '' || isNaN(Number(val))) {
        return '-';
    }
    var n = Number(val);
    if (n < 0) return '-';
    var units = ['B', 'K', 'M', 'G', 'T'];
    var idx = 0;
    while (n >= 1024 && idx < units.length - 1) {
        n = n / 1024;
        idx++;
    }
    return Math.round(n) + units[idx];
}

function dockerCalcDiskBytes(st) {
    if (!st) return null;
    if (st.size_root_fs !== null && st.size_root_fs !== undefined && !isNaN(Number(st.size_root_fs))) {
        var logBytes = (st.log_size !== null && st.log_size !== undefined && !isNaN(Number(st.log_size))) ? Number(st.log_size) : 0;
        return Number(st.size_root_fs) + logBytes;
    }
    if (st.size_rw !== null && st.size_rw !== undefined && !isNaN(Number(st.size_rw))) {
        return Number(st.size_rw);
    }
    return null;
}

function dockerBuildResTooltip(st, isRunning) {
    if (!st) {
        return pt('正在采集...');
    }
    var cpuText = (isRunning && st.cpu_perc) ? st.cpu_perc : '-';
    var memText = '-';
    if (isRunning && st.mem_usage) {
        memText = st.mem_usage + (st.mem_perc ? (' (' + st.mem_perc + ')') : '');
    } else if (isRunning && st.mem_used) {
        memText = st.mem_used;
    }
    var lines = [
        'CPU: ' + cpuText,
        pt('内存') + ': ' + memText,
        pt('硬盘') + ': ' + dockerFormatBytes(dockerCalcDiskBytes(st)),
        pt('虚拟大小') + ': ' + dockerFormatBytes(st.size_root_fs),
        pt('可写层') + ': ' + dockerFormatBytes(st.size_rw),
        pt('日志大小') + ': ' + dockerFormatBytes(st.log_size)
    ];
    return lines.join('\n');
}

function dockerBuildResCellHtml(st, isRunning) {
    if (!st) {
        return '<span class="docker-res-muted">' + dockerEsc(pt('正在采集...')) + '</span>';
    }
    var cpuText = isRunning ? dockerFormatCompactCpu(st.cpu_perc) : '-';
    var memText = isRunning ? dockerFormatCompactMem(st.mem_used) : '-';
    var diskText = dockerFormatCompactBytes(dockerCalcDiskBytes(st));
    return 'C:<span class="docker-res-val">' + dockerEsc(cpuText) + '</span>' +
        '<span class="docker-res-sep">|</span>' +
        'M:<span class="docker-res-val">' + dockerEsc(memText) + '</span>' +
        '<span class="docker-res-sep">|</span>' +
        'H:<span class="docker-res-val">' + dockerEsc(diskText) + '</span>';
}

function dockerBuildDetailResHtml(st, isRunning) {
    if (!st) {
        return '<span class="docker-res-muted">' + dockerEsc(pt('正在采集...')) + '</span>';
    }
    var cpuText = (isRunning && st.cpu_perc) ? st.cpu_perc : '-';
    var memText = '-';
    if (isRunning && st.mem_usage) {
        memText = st.mem_usage + (st.mem_perc ? (' (' + st.mem_perc + ')') : '');
    } else if (isRunning && st.mem_used) {
        memText = st.mem_used;
    }
    var items = [
        { k: 'CPU', v: cpuText },
        { k: pt('内存'), v: memText },
        { k: pt('可写层'), v: dockerFormatBytes(st.size_rw) },
        { k: pt('虚拟大小'), v: dockerFormatBytes(st.size_root_fs) },
        { k: pt('日志大小'), v: dockerFormatBytes(st.log_size) }
    ];
    if (isRunning && st.net_io) {
        items.push({ k: pt('网络 I/O'), v: st.net_io });
    }
    if (isRunning && st.block_io) {
        items.push({ k: pt('磁盘 I/O'), v: st.block_io });
    }
    var html = '<div class="docker-detail-res-grid">';
    for (var i = 0; i < items.length; i++) {
        html += '<span class="docker-detail-res-item">' + dockerEsc(items[i].k) + ':<strong>' + dockerEsc(items[i].v) + '</strong></span>';
    }
    html += '</div>';
    return html;
}

function dockerApplyConStats(statsMap) {
    window.docker_con_stats = statsMap || {};
    $('#docker_con_table tbody td.docker-res-cell').each(function() {
        var $cell = $(this);
        var cid = $cell.attr('data-con-id') || '';
        var isRunning = $cell.attr('data-running') === '1';
        var st = window.docker_con_stats[cid] || window.docker_con_stats[cid.substring(0, 12)] || {};
        $cell.html(dockerBuildResCellHtml(st, isRunning));
        $cell.attr('title', dockerBuildResTooltip(st, isRunning));
    });
    var $detailBox = $('#docker_detail_res_box');
    if ($detailBox.length) {
        var dCid = $detailBox.attr('data-con-id') || '';
        var dRunning = $detailBox.attr('data-running') === '1';
        var dSt = window.docker_con_stats[dCid] || window.docker_con_stats[dCid.substring(0, 12)] || {};
        $detailBox.html(dockerBuildDetailResHtml(dSt, dRunning));
    }
}

function dockerLoadConStats(reqId) {
    api.post('con_stats', '', {}, function(rdata) {
        if (reqId !== _dockerConReqId) return;
        var parsed = null;
        try {
            parsed = typeof rdata.data === 'string' ? JSON.parse(rdata.data) : rdata.data;
        } catch(e) {
            parsed = rdata;
        }
        if (parsed && parsed.status && parsed.data && typeof parsed.data === 'object') {
            dockerApplyConStats(parsed.data);
        } else {
            dockerApplyConStats({});
        }
    });
}

function dockerTableLoadingHtml(colspan, text) {
    var msg = text || pt('正在获取数据，请稍候...');
    return '<tr><td colspan="' + colspan + '" class="text-center" style="padding: 55px 0; color: #64748b;">' +
        '<div class="docker-loading-box">' +
            '<div class="docker-spinner"></div>' +
            '<div class="docker-loading-text">' + msg + '</div>' +
        '</div>' +
    '</td></tr>';
}

function dockerTableEmptyHtml(colspan, text) {
    var msg = text || pt('暂无数据');
    return '<tr><td colspan="' + colspan + '" class="text-center" style="padding: 45px 0; color: #94a3b8;">' +
        '<div style="display: flex; flex-direction: column; align-items: center; justify-content: center;">' +
            '<span class="glyphicon glyphicon-folder-open" style="font-size: 26px; color: #cbd5e1; margin-bottom: 8px;"></span>' +
            '<span style="font-size: 13px;">' + msg + '</span>' +
        '</div>' +
    '</td></tr>';
}


function logsCon(id) {
    var autoTimer = null;
    var loadLogs = function(silent, callback) {
        var loadT = silent ? null : layer.msg(pt('正在获取日志...'), { icon: 16, time: 0, shade: 0.2 });
        api.post('docker_con_log', '', { Hostname: id }, function(res) {
            if (loadT) layer.close(loadT);
            var rdata = typeof res.data === "string" ? JSON.parse(res.data) : res.data;
            if (!rdata.status) {
                if (!silent) layer.msg(rdata.msg || pt('获取日志失败'), { icon: 2 });
                return;
            }
            var text = (rdata.msg == '' || rdata.msg == null) ? pt('暂无日志') : rdata.msg;
            var safeText = (window.bt && typeof bt.htmlEncode === 'function') ? bt.htmlEncode(text) : dockerEsc(text);
            $('#docker_log_box').html(safeText);

            // 保持最新日志显示在当前页底部，旧日志不断上移
            var box = document.getElementById('docker_log_box');
            if (box) {
                box.scrollTop = box.scrollHeight;
            }
            if (typeof callback === 'function') callback();
        });
    };

    var content = '<div class="bt-form pd15" style="padding: 12px 15px;">' +
        '<div style="margin-bottom: 10px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">' +
            '<div style="display: flex; align-items: center; gap: 12px;">' +
                '<label style="font-weight: normal; cursor: pointer; color: #475569; user-select: none; margin-bottom: 0; display: inline-flex; align-items: center; font-size: 13px;">' +
                    '<input type="checkbox" id="docker_log_auto_refresh" style="vertical-align: middle; margin-right: 6px; margin-top: 0; cursor: pointer;"> ' + pt('5秒自动刷新') +
                '</label>' +
                '<button type="button" id="docker_log_btn_refresh" class="btn btn-default btn-sm" style="display: inline-flex; align-items: center;"><span class="glyphicon glyphicon-refresh" style="margin-right: 4px;"></span>' + pt('刷新') + '</button>' +
            '</div>' +
            '<div>' +
                '<button type="button" id="docker_log_btn_clear" class="btn btn-danger btn-sm" style="display: inline-flex; align-items: center;"><span class="glyphicon glyphicon-trash" style="margin-right: 4px;"></span>' + pt('清除') + '</button>' +
            '</div>' +
        '</div>' +
        '<pre id="docker_log_box" class="crontab-log" style="overflow: auto; border: 0px none; line-height:22px; padding: 12px; margin: 0px; white-space: pre-wrap; height: 395px; background-color: #272822; color: #f8f8f2; border-radius: 4px; font-family: Consolas, Monaco, monospace; font-size: 12px; box-sizing: border-box;"></pre>' +
    '</div>';

    layer.open({
        type: 1,
        title: pt('Docker日志') + ' - [' + dockerEsc(id) + ']',
        area: ['760px', '520px'],
        closeBtn: 1,
        shadeClose: false,
        content: content,
        success: function(layero, index) {
            loadLogs(false);

            $('#docker_log_btn_refresh').on('click', function() {
                loadLogs(false);
            });

            $('#docker_log_btn_clear').on('click', function() {
                safeMessage(pt('清空日志'), pt('确定要清空该容器的运行日志吗？'), function() {
                    var clearLoad = layer.msg(pt('正在清空日志...'), { icon: 16, time: 0, shade: 0.2 });
                    api.post('docker_clear_con_log', '', { Hostname: id }, function(res) {
                        layer.close(clearLoad);
                        var cdata = typeof res.data === "string" ? JSON.parse(res.data) : res.data;
                        if (cdata.status) {
                            layer.msg(pt('清空日志成功'), { icon: 1 });
                            loadLogs(true);
                        } else {
                            layer.msg(cdata.msg || pt('清空日志失败'), { icon: 2 });
                        }
                    });
                });
            });

            var handleAutoSwitch = function() {
                if ($('#docker_log_auto_refresh').is(':checked')) {
                    if (!autoTimer) {
                        autoTimer = setInterval(function() {
                            if ($('#docker_log_auto_refresh').is(':checked')) {
                                loadLogs(true);
                            } else {
                                clearInterval(autoTimer);
                                autoTimer = null;
                            }
                        }, 5000);
                    }
                } else {
                    if (autoTimer) {
                        clearInterval(autoTimer);
                        autoTimer = null;
                    }
                }
            };

            $('#docker_log_auto_refresh').on('change', handleAutoSwitch);
        },
        end: function() {
            if (autoTimer) {
                clearInterval(autoTimer);
                autoTimer = null;
            }
        }
    });
}

function deleteCon(Hostname) {
    // 删除容器
    safeMessage(pt('删除容器'), msgTpl(pt('删除容器 [{1}], 确定?'),[Hostname]), function() {
        api.post('docker_remove_con', '', { Hostname: Hostname }, function(rdata) {
            var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
            showMsg(rdata.msg, function() {
                if (rdata.status) {
                    dockerConListRender();
                }
            }, { icon: rdata.status ? 1 : 2 });
        });
    });
}


function startCon(Hostname) {
    api.post('docker_run_con', '', { Hostname: Hostname }, function(rdata) {
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        showMsg(rdata.msg, function() {
            if (rdata.status) {
                dockerConListRender();
            }
        }, { icon: rdata.status ? 1 : 2 });
    });
}

function stopCon(Hostname) {
    api.post('docker_stop_con', '', { Hostname: Hostname }, function(rdata) {
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        showMsg(rdata.msg, function() {
            if (rdata.status) {
                dockerConListRender();
            }
        }, { icon: rdata.status ? 1 : 2 });
    });
}

function execCon(Hostname) {
    webShell();
    var pdata_socket = {};
    var shell = setInterval(function() {
        if ($('.term-box').length == 0) {
            pdata_socket['data'] = 'exit\n';
            socket.emit('webssh', pdata_socket);
            setTimeout(function() { socket.emit('webssh', pdata_socket['data']); }, 1000);
            clearInterval(shell);
        }
    }, 500);
    setTimeout(function() {
        api.post('docker_exec', '', { Hostname: Hostname }, function(res) {
            var res = JSON.parse(res.data);
            if (!res.status) {
                layer.msg(res.msg, { icon: res.status ? 1 : 2 });
            } else {
                pdata_socket['data'] = 'clear && ' + res.msg + '\n'
                socket.emit('webssh', pdata_socket);
                setTimeout(function() { socket.emit('webssh', pdata_socket['data']); }, 1000);
            }
        });
    });
}

function dockerConListRender(isRefresh) {
    var curReqId = ++_dockerConReqId;
    window.docker_con_stats = {};
    var $btn = $('#btn_refresh_con');
    if (isRefresh || isRefresh === undefined) {
        if ($btn.length) {
            $btn.prop('disabled', true).html('<i class="glyphicon glyphicon-refresh glyphicon-spin" style="margin-right: 4px;"></i>' + pt('刷新'));
        }
        $('#docker_con_table tbody, #con_list tbody').html(dockerTableLoadingHtml(6, pt('正在获取容器列表，请稍候...')));
    }

    api.post('con_list', '', {}, function(rdata) {
        if (curReqId !== _dockerConReqId) return;
        if ($btn.length) {
            $btn.prop('disabled', false).html(pt('刷新'));
        }

        var parsed = null;
        try {
            parsed = typeof rdata.data === 'string' ? JSON.parse(rdata.data) : rdata.data;
        } catch(e) {
            parsed = rdata;
        }

        var $tableBody = $('#docker_con_table tbody');
        if (!$tableBody.length) $tableBody = $('#con_list tbody');

        if (!parsed || !parsed.status) {
            var errMsg = (parsed && parsed.msg) ? parsed.msg : pt('获取失败');
            layer.msg(errMsg, { icon: 2, time: 2000 });
            if ($tableBody.length) {
                $tableBody.html('<tr><td colspan="6" class="text-center" style="padding: 40px 0; color: #ef4444;">' +
                    '<span class="glyphicon glyphicon-exclamation-sign" style="font-size: 24px; margin-bottom: 8px; display: block;"></span>' +
                    '<span>' + dockerEsc(errMsg) + '</span><br>' +
                    '<button onclick="dockerConListRender(true);" class="btn btn-default btn-xs" style="margin-top: 10px;">' + pt('点击重试') + '</button>' +
                '</td></tr>');
            }
            return;
        }

        var list = '';
        var rlist = parsed.data || [];
        window.docker_con_data = rlist;

        if (rlist.length === 0) {
            if ($tableBody.length) {
                $tableBody.html(dockerTableEmptyHtml(6, pt('暂无容器数据')));
            }
            return;
        }

        for (var i = 0; i < rlist.length; i++) {
            var isRunning = Boolean(rlist[i]['State'] && rlist[i]['State']['Status'] == 'running');
            var docker_status = isRunning ? 'start' : 'stop';
            var status = isRunning
                ? '<span class="glyphicon glyphicon-play" style="color:#20a53a;font-size:12px"></span>'
                : '<span class="glyphicon glyphicon-pause" style="color:red;font-size:12px"></span>';

            var conId = rlist[i]['Id'] || '';
            var conNameEsc = dockerEsc(rlist[i]['Name'] ? rlist[i]['Name'].substring(1) : '-');
            var conImageEsc = dockerEsc(rlist[i]['Config'] ? rlist[i]['Config']['Image'] : '-');

            var op = '';
            op += '<a href="javascript:;" onclick="conDetails(\'' + dockerJsArg(conId) + '\')" class="btlink">' + pt('详情') + '</a> | ';
            op += '<a href="javascript:;" onclick="execCon(\'' + dockerJsArg(rlist[i]['Config'] ? rlist[i]['Config']['Hostname'] : '') + '\')" class="btlink">' + pt('终端') + '</a> | ';
            op += '<a href="javascript:;" onclick="logsCon(\'' + dockerJsArg(conId) + '\')" class="btlink">' + pt('日志') + '</a> | ';
            op += '<a href="javascript:;" onclick="deleteCon(\'' + dockerJsArg(rlist[i]['Config'] ? rlist[i]['Config']['Hostname'] : '') + '\')" class="btlink">' + pt('删除') + '</a>';

            list += '<tr>';
            list += '<td><span class="docker-ellipsis" title="' + conNameEsc + '">' + conNameEsc + '</span></td>';
            list += '<td><span class="docker-ellipsis docker-ellipsis-img" title="' + conImageEsc + '">' + conImageEsc + '</span></td>';
            list += '<td style="white-space:nowrap;" title="' + dockerEsc(getFormatTime(rlist[i]['Created'])) + '">' + dockerEsc(dockerFormatShortTime(rlist[i]['Created'])) + '</td>';
            list += '<td class="docker-res-cell" data-con-id="' + dockerEsc(conId) + '" data-running="' + (isRunning ? '1' : '0') + '">' + dockerBuildResCellHtml(null, isRunning) + '</td>';

            if (docker_status == 'start') {
                list += '<td style="cursor:pointer;" align="center" onclick="stopCon(\'' + dockerJsArg(rlist[i]['Config'] ? rlist[i]['Config']['Hostname'] : '') + '\')">' + status + '</td>';
            } else {
                list += '<td style="cursor:pointer;" align="center" onclick="startCon(\'' + dockerJsArg(rlist[i]['Config'] ? rlist[i]['Config']['Hostname'] : '') + '\')">' + status + '</td>';
            }
            list += '<td class="text-right" style="white-space:nowrap;">' + op + '</td>';
            list += '</tr>';
        }

        if ($tableBody.length) {
            $tableBody.addClass('docker-table-fadein').html(list);
        }
        // 列表渲染完成后异步采集 CPU/内存/硬盘占用，不阻塞首屏
        dockerLoadConStats(curReqId);
    });
}

function createConTemplate() {

    api.post('get_docker_create_info', '', {}, function(rdata) {
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        // console.log(rdata);
        var rdata = rdata.data;
        var imageOpt = '';
        for (var i = 0; i < rdata.images.length; i++) {
            var imageName = rdata.images[i].RepoTags.indexOf('panel') == -1 ? rdata.images[i].RepoTags : 'aaPanel:' + rdata.images[i].RepoTags.split(':')[1];
            imageOpt += '<option value="' + rdata.images[i].RepoTags + '">' + imageName + '</option>';
        }
        var iplistOpt = '';
        for (var i = 0; i < rdata.iplist.length; i++) {
            iplistOpt += '<option value="' + rdata.iplist[i].address + '">' + rdata.iplist[i].address + '</option>';
        }

        var layer_index = layer.open({
            type: 1,
            title:  pt("创建容器"),
            area: '556',
            closeBtn: 1,
            shadeClose: false,
            btn: [pt('确定'), pt('取消')],
            content: '<div class="bt-form pd20 pb70 ceart-docker new_tname">\
                        <div class="line">\
                            <span class="tname">' + pt('容器名称') + '<font color="red">*</font></span>\
                            <div class="info-r c4"><input class="bt-input-text docker-name" type="text" style="width:330px" placeholder="必填，请输入容器名称 (例如: my_container)"></div>\
                        </div>\
                        <div class="line">\
                            <span class="tname">' + pt('镜像') + '</span>\
                            <div class="info-r c4"><select class="bt-input-text docker-image" style="width:330px">' + imageOpt + '</select></div>\
                        </div>\
                        <div class="line">\
                            <span class="tname">' + pt('绑定IP') + '</span>\
                            <div class="info-r c4"><select class="bt-input-text docker-address" style="width:330px"><option value="0.0.0.0">0.0.0.0</optin>' + iplistOpt + '</select></div>\
                        </div>\
                        <div class="line">\
                            <span class="tname">' + pt('端口映射') + '</span>\
                            <div class="info-r c4">\
                                <div class="type-port">\
                                    <input class="bt-input-text" name="name1" type="number" placeholder="容器端口" style="width:110px;margin-right:15px">\
                                    <select class="bt-input-text" style="width:90px;margin-right:15px"><option value="TCP">TCP</optin><option value="UDP">UDP</optin></select>\
                                    <input class="bt-input-text" name="name2" type="number" placeholder="服务器端口" style="width:90px">\
                                    <span class="plus glyphicon glyphicon-plus" style="color: #20a53a;font-size: 11px;"></span>\
                                </div>\
                                <div class="divtable" style="max-height:100px;overflow:auto; margin-top:15px;width:330px;padding-left: 0px;">\
                                    <table class="table table-hover">\
                                        <tbody id="portabletr"><tr class="more1"><td style="color: #a94442; background-color: #f2dede; text-align: center;">' + pt('当前未添加端口映射') + '</td></tr></tbody>\
                                    </table>\
                                </div>\
                            </div>\
                        </div>\
                        <div class="line">\
                            <span class="tname">' + pt('目录映射') + '</span>\
                            <div class="info-r c4">\
                                <div class="type-volumes">\
                                    <input class="bt-input-text" name="path1" type="text" placeholder="容器目录" style="width:110px;margin-right:15px">\
                                    <select class="bt-input-text" style="width:90px;margin-right:15px"><option value="rw">read-write</optin><option value="ro">read only</optin></select>\
                                    <input class="bt-input-text" name="path2" type="text" placeholder="服务器目录" style="width:90px">\
                                    <span class="plus2 glyphicon glyphicon-plus" style="color: #20a53a;font-size: 11px;"></span>\
                                </div>\
                                <div class="divtable" style="max-height:100px;overflow:auto; margin-top:15px;width:330px;padding-left: 0px;">\
                                    <table class="table table-hover">\
                                        <tbody id="portabletr2"><tr class="more2"><td style="color: #a94442; background-color: #f2dede; text-align: center;">' + pt('当前未添加目录映射') + '</td></tr></tbody>\
                                    </table>\
                                </div>\
                            </div>\
                        </div>\
                        <div class="line">\
                            <span class="tname" style="height: auto;line-height: 20px;">' + pt('环境变量') + '<br>' + pt('(每行一个)') + '</span>\
                            <div class="info-r c4" style="margin-bottom: 0;">\
                                <div class="type-volumes">\
                                    <textarea placeholder="Add variables format as following, one per line:\nJAVA_HOME=/usr/local/java8&#10;HOSTNAME=master" name="environments" class="docker-environments"></textarea>\
                                </div>\
                            </div>\
                        </div>\
                        <div class="line">\
                            <span class="tname">' + pt('内存配额') + '</span>\
                            <div class="info-r c4" style="display: flex; align-items: center; height: 30px;">\
                                <input class="docker-mem-range" type="range" min="0" max="100" value="50" style="width:150px; margin-right: 15px; cursor: pointer;" oninput="$(this).siblings(\'.docker-mem\').val(parseInt(this.value * ' + rdata.memSize + ' / 100)); $(this).siblings(\'.docker-mem-percent\').text(this.value + \'%\');">\
                                <input class="bt-input-text mr5 docker-mem" type="number" style="width:80px" value="' + parseInt(rdata.memSize / 2) + '" oninput="var p=parseInt(this.value / ' + rdata.memSize + ' * 100); $(this).siblings(\'.docker-mem-range\').val(p); $(this).siblings(\'.docker-mem-percent\').text(p + \'%\');">\
                                <span class="dc-un">MB</span>\
                                <span class="docker-mem-percent" style="margin-left: 10px; width: 40px; color: #666; font-weight: bold;">50%</span>\
                                <i class="help" style="margin-left: 10px;">' + msgTpl(pt('不超过总内存: {1}MB'), [rdata.memSize]) + '</i>\
                            </div>\
                        </div>\
                        <div class="line">\
                            <span class="tname">' + pt('CPU配额') + '</span>\
                            <div class="info-r c4" style="display: flex; align-items: center; height: 30px;">\
                                <input class="docker-cpu-range" type="range" min="1" max="100" value="100" style="width:150px; margin-right: 15px; cursor: pointer;" oninput="$(this).siblings(\'.docker-cpu\').val(this.value); $(this).siblings(\'.docker-cpu-percent\').text(this.value + \'%\');">\
                                <input class="bt-input-text mr5 docker-cpu" type="number" max="100" min="1" style="width:80px" value="100" oninput="var p=this.value; $(this).siblings(\'.docker-cpu-range\').val(p); $(this).siblings(\'.docker-cpu-percent\').text(p + \'%\');">\
                                <span class="dc-un"></span>\
                                <span class="docker-cpu-percent" style="margin-left: 15px; width: 40px; color: #666; font-weight: bold;">100%</span>\
                                <i class="help" style="margin-left: 10px;">' + pt('docker占用cpu资源上限') + '</i>\
                            </div>\
                        </div>\
                        <div class="line">\
                            <span class="tname">' + pt('特权模式') + '</span>\
                            <div class="info-r c4" style="display: flex; align-items: center; height: 30px;">\
                                <input class="docker-privileged" type="checkbox" style="margin-right: 8px;">\
                                <i class="help">' + pt('特权模式说明') + '</i>\
                            </div>\
                        </div>\
                        <div class="line">\
                            <span class="tname">' + pt('执行命令') + '</span>\
                            <div class="info-r c4"><input class="bt-input-text docker-command" type="text" style="width:330px" value="" placeholder="/bin/bash"></div>\
                        </div>\
                        <div class="line" style="display:none">\
                            <span class="tname">entrypoint</span>\
                            <div class="info-r c4"><input class="bt-input-text docker-entrypoint" type="text" style="width:300px" value=""></div>\
                        </div>\
                    </div>',
            success: function() {

                $(".plus").on('click', function() {
                    var name1 = $(".type-port input[name='name1']").val();
                    var name2 = $(".type-port input[name='name2']").val();
                    if (name1 < 1 || name1 > 65535 || name2 < 1 || name2 > 65535 || isNaN(name1) || isNaN(name2)) {
                        layer.msg(pt('端口设置值范围无效，范围 [1-65535]'), { icon: 2 });
                        return;
                    }

                    var portval = $('#portabletr').children();
                    for (var i = 0; i < portval.length; i++) {
                        if (portval[i].children[0].innerText == pt('当前未添加端口映射')) continue;
                        var sport = portval[i].children[2].innerText;
                        if (name2 == sport) {
                            layer.msg(msgTpl(pt('端口 [{1}] 已在映射列表中!'), [name2]), { icon: 2 });
                            return;
                        }
                    }
                    var address = $('.docker-address').val();
                    if (address == '0.0.0.0') {
                        address = '*';
                    }
                    var port = address + ':' + name2;
                    var loadT = layer.msg(pt('正在检测中...') + ' <img src="/static/img/ing.gif">', { icon: 16, time: 0, shade: [0.3, "#000"] });
                    api.post('docker_port_check', '',{port:port}, function(rdata){
                        layer.close(loadT);
                        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
                        if (rdata.status){
                            layer.msg(pt('端口') + ' [' + name2 + '] ' + pt('已在映射列表中！'), { icon: 2 });
                            return;
                        }
                
                        var selecttype = $(".type-port select").val();
                        var portable = '<tr>\
                            <td>' + name1 + '</td>\
                            <td>' + selecttype + '</td>\
                            <td>' + name2 + '</td>\
                            <td class="text-right" width="60"><a href="javascript:;" class="btlink minus">' + pt('删除') + '</a></td>\
                        </tr>';
                        $("#portabletr").append(portable);
                        $(".more1").remove();
                        $(".minus").on('click', function() {
                            $(this).parents("tr").remove();
                            if ($("#portabletr").children().length == 0) {
                                $("#portabletr").html('<tr class="more1"><td style="color: #a94442; background-color: #f2dede; text-align: center;">' + pt('当前未添加端口映射') + '</td></tr>');
                            }
                        });
                    });
                });

                $(".plus2").on('click', function() {
                    var path1 = $(".type-volumes input[name='path1']").val();
                    var path2 = $(".type-volumes input[name='path2']").val();

                    var notPath = ['/boot', '/bin', '/sbin', '/etc', '/usr/bin', '/usr/sbin', '/dev']
                    if ($.inArray(path2, notPath) != -1) {
                        layer.msg('Cannot map' + path2, { icon: 2 });
                        return;
                    }
                    var portval = $('#portabletr2').children();
                    for (var i = 0; i < portval.length; i++) {
                        if (portval[i].children[0].innerText == pt('当前未添加目录映射')) continue;
                        var sport = portval[i].children[2].innerText;
                        if (path2 == sport) {
                            layer.msg(msgTpl(pt('目录 [{1}] 已在映射列表中!'), [path2]), { icon: 2 });
                            return;
                        }
                    }
                    var selecttype = $(".type-volumes select").val();
                    var portable = '<tr>\
                        <td class="td_width_1" title="' + path1 + '">' + path1 + '</td>\
                        <td>' + selecttype + '</td><td title="' + path2 + '" class="td_width_1" style="max-width: 138px;">' + path2 + '</td>\
                        <td class="text-right" width="50"><a href="javascript:;" class="btlink minus2">' + pt('删除') + '</a></td>\
                    </tr>';
                    $("#portabletr2").append(portable);
                    $(".more2").remove();
                    $(".minus2").on('click', function() {
                        $(this).parents("tr").remove();
                        if ($("#portabletr2").children().length == 0) {
                            $("#portabletr2").html('<tr class="more2"><td style="color: #a94442; background-color: #f2dede; text-align: center;">' + pt('当前未添加目录映射') + '</td></tr>');
                        }
                    });
                });
            },
            yes: function(layero, layer_id) {
                var ports = {};
                var volumes = {};
                var portval = $('#portabletr').children();
                var address = $('.docker-address').val();
                var portval2 = $('#portabletr2').children();
                var command = $('.docker-command').val()
                var entrypoint = $('.docker-entrypoint').val()
                var accept = [];

                //遍历端口映射
                for (var i = 0; i < portval.length; i++) {

                    if (portval[i].children[0].innerText == pt('当前未添加端口映射')) {
                        continue;
                    }

                    // console.log(i,portval[i].children[0].innerText);
                    // console.log(i,portval[i].childNodes[0].innerText);

                    var port = portval[i].children[0].innerText.replace(/\s/g, '');
                    var dport = port + '/' + portval[i].children[1].innerText.toLowerCase().replace(/\s/g, '');
                    var sport = [address, parseInt(portval[i].children[2].innerText.replace(/\s/g, ''))];
                    ports[dport] = sport
                    accept.push(port);
                }

                //遍历目录映射
                // cgroup 挂载只对特权容器有意义（且真机验证该挂载必需）：
                // 旧实现无条件拼这条，普通容器也会被塞入宿主机 /sys/fs/cgroup。
                if ($('.docker-privileged').is(':checked')) {
                    volumes['/sys/fs/cgroup'] = {
                        'bind': '/sys/fs/cgroup',
                        'mode': 'rw'
                    };
                }
                for (var i = 0; i < portval2.length; i++) {
                    if (portval2[i].children[0].innerText.replace(/\s/g, ' ') == pt('当前未添加目录映射')) {
                        continue;
                    }
                    var dpath = portval2[i].children[2].innerText.replace(/\s/g, '');
                    var spath = {
                        'bind': portval2[i].children[0].innerText.replace(/\s/g, ''),
                        'mode': portval2[i].children[1].innerText.toLowerCase().replace(/\s/g, '')
                    };
                    volumes[dpath] = spath;
                }

                var data = {
                    image: $('.docker-image').val(),
                    ports: JSON.stringify(ports),
                    accept: JSON.stringify(accept),
                    volumes: JSON.stringify(volumes),
                    environments: $('.docker-environments').val(),
                    mem_limit: $('.docker-mem').val(),
                    cpu_shares: $('.docker-cpu').val(),
                    command: command,
                    entrypoint: entrypoint,
                    privileged: $('.docker-privileged').is(':checked') ? '1' : '0',
                    name: $('.docker-name').val().trim()
                }

                if (!data.name) {
                    layer.msg(pt('容器名称不能为空'), { icon: 2 });
                    return;
                }

                if (data.mem_limit > rdata.memSize) {
                    layer.msg(pt('内存配额不能大于物理内存') + ' [' + rdata.memSize + ']!', { icon: 2 });
                    return;
                }

                if (data.cpu_shares > 100 || data.cpu_shares < 1) {
                    layer.msg(pt('CPU配额设置值范围应为 [1-100]!'), { icon: 2 });
                    return;
                }

                // console.log(data);
                api.post('docker_create_con','', data, function(rdata){
                    var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
                    showMsg(rdata.msg,function(){
                        if(rdata.status) {
                            layer.close(layer_index);
                            dockerConListRender();
                        }
                    },{ icon: rdata.status ? 1 : 2 });
                });
            }
        });
    });

}

function dockerConList() {

    var con = '<div class="safe bgw">\
            <button onclick="createConTemplate();" class="btn btn-success btn-sm" type="button" style="margin-right: 5px;">' + pt('创建容器') + '</button>\
            <button id="btn_refresh_con" onclick="dockerConListRender(true);" class="btn btn-default btn-sm pull-right" type="button" style="float: right;">' + pt('刷新') + '</button>\
            <div class="divtable mtb10">\
                <div class="tablescroll">\
                    <table id="docker_con_table" class="table table-hover" width="100%" cellspacing="0" cellpadding="0" border="0" style="border: 0 none;">\
                    <thead><tr>\
                    <th>' + pt('名称') + '</th>\
                    <th>' + pt('镜像') + '</th>\
                    <th>' + pt('创建时间') + '</th>\
                    <th>' + pt('资源占用') + '</th>\
                    <th style="text-align:center;">' + pt('状态') + '</th>\
                    <th style="text-align:right;">' + pt('操作') + '</th></tr></thead>\
                    <tbody>' + dockerTableLoadingHtml(6, pt('正在获取容器列表，请稍候...')) + '</tbody></table>\
                </div>\
            </div>\
        </div>';

    $(".soft-man-con").html(con);
    dockerConListRender(false);
}

function deleteImages(tag, id) {
    safeMessage(pt('删除镜像'), msgTpl(pt('删除镜像[{1}],确定？'),[tag]), function() {
        api.post('docker_remove_image', '', { imageId: id, repoTags: tag }, function(rdata) {
            var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
            showMsg(rdata.msg, function() {
                if (rdata.status) {
                    dockerImageListRender();
                }
            }, { icon: rdata.status ? 1 : 2 });
        });
    });
}

function pullImages(tag, id) {
    console.log(tag, id);
    layer.msg(pt('开发中!'), { icon: 2 });
}

function dockerImageListRender(isRefresh) {
    var curReqId = ++_dockerImageReqId;
    var $btn = $('#btn_refresh_image');
    if (isRefresh || isRefresh === undefined) {
        if ($btn.length) {
            $btn.prop('disabled', true).html('<i class="glyphicon glyphicon-refresh glyphicon-spin" style="margin-right: 4px;"></i>' + pt('刷新'));
        }
        $('#docker_image_table tbody, #con_list tbody').html(dockerTableLoadingHtml(6, pt('正在获取镜像列表，请稍候...')));
    }

    api.post('image_list', '', {}, function(rdata) {
        if (curReqId !== _dockerImageReqId) return;
        if ($btn.length) {
            $btn.prop('disabled', false).html(pt('刷新'));
        }

        var parsed = null;
        try {
            parsed = typeof rdata.data === 'string' ? JSON.parse(rdata.data) : rdata.data;
        } catch(e) {
            parsed = rdata;
        }

        var $tableBody = $('#docker_image_table tbody');
        if (!$tableBody.length) $tableBody = $('#con_list tbody');

        if (!parsed || !parsed.status) {
            var errMsg = (parsed && parsed.msg) ? parsed.msg : pt('获取失败');
            layer.msg(errMsg, { icon: 2, time: 2000 });
            if ($tableBody.length) {
                $tableBody.html('<tr><td colspan="6" class="text-center" style="padding: 40px 0; color: #ef4444;">' +
                    '<span class="glyphicon glyphicon-exclamation-sign" style="font-size: 24px; margin-bottom: 8px; display: block;"></span>' +
                    '<span>' + errMsg + '</span><br>' +
                    '<button onclick="dockerImageListRender(true);" class="btn btn-default btn-xs" style="margin-top: 10px;">' + pt('点击重试') + '</button>' +
                '</td></tr>');
            }
            return;
        }

        var list = '';
        var rlist = parsed.data || [];
        window.docker_con_data = rlist;

        if (rlist.length === 0) {
            if ($tableBody.length) {
                $tableBody.html(dockerTableEmptyHtml(6, pt('暂无镜像数据')));
            }
            return;
        }

        for (var i = 0; i < rlist.length; i++) {
            var repoTags = rlist[i]['RepoTags'] || '';
            var tag = repoTags.indexOf(':') !== -1 ? repoTags.split(':')[1] : '-';

            var op = '';
            op += '<a href="javascript:;" onclick="deleteImages(\'' + dockerJsArg(repoTags) + '\',\'' + dockerJsArg(rlist[i]['Id']) + '\')" class="btlink">' + pt('删除') + '</a>';

            list += '<tr>';
            list += '<td>' + dockerEsc(repoTags) + '</td>';
            list += '<td>' + dockerEsc(tag) + '</td>';
            list += '<td>' + toSize(rlist[i]['Size']) + '</td>';
            list += '<td>' + (rlist[i]['DiskUsage'] ? rlist[i]['DiskUsage'] : (rlist[i]['VirtualSize'] ? toSize(rlist[i]['VirtualSize']) : toSize(rlist[i]['Size']))) + '</td>';
            list += '<td>' + getFormatTime(rlist[i]['Created']) + '</td>';
            list += '<td class="text-right">' + op + '</td>';
            list += '</tr>';
        }

        if ($tableBody.length) {
            $tableBody.addClass('docker-table-fadein').html(list);
        }
    });
}

function dockerPullImagesFileTemplate() {
    // 拉取镜像文件模板
    var layer_index = layer.open({
        type: 1,
        title:  pt("获取镜像"),
        area: '500px',
        closeBtn: 1,
        shadeClose: false,
        content: '<div class="bt-docker pd20">' +
            '<div class="docker-sub">' +
            '<span class="on">' + pt('官方库') + '</span>' +
            '<span>' + pt('公共库') + '</span>' +
            '<span>' + pt('私有库') + '</span>' +
            '</div>' +
            '<div class="bt-form bt-docker-con">' +
                        '<div class="conter official_pull pd15"><div class="line">' +
            '<span class="tname">' + pt('镜像名称:') + '</span>\
                            <div class="info-r c4">\
                                <input class="bt-input-text mr5" type="text" name="official_pull_name" style="width:218px" value="" placeholder="例如: cloudreve:latest">\
                                <button type="button" class="btn btn-sm btn-success official_pull_btn">' + pt('获取') + '</button>\
                            </div>' +
            '</div><div id="pull_progress_log" style="margin-top:10px; font-size:12px; color:#666; max-height:150px; overflow-y:auto; line-height: 1.6;"></div></div>' +
            '<div class="conter public_pull pd15" style="display: none;"><div class="line">' +
            '<span class="tname">' + pt('镜像名:') + '</span>\
                            <div class="info-r c4">\
                                <input class="bt-input-text mr5" type="text" name="public_pull_path" style="width:218px" value="" placeholder="memcached:latest">\
                                <button type="button" class="btn btn-sm btn-success public_pull_btn">' + pt('获取') + '</button>\
                            </div>' +
            '</div></div>' +
            '<div class="conter private_pull pd15" style="display: none;">' +
            '<div class="line"><span class="tname">' + pt('镜像地址:') + '</span>\
                                <div class="info-r c4">\
                                    <input class="bt-input-text mr5" type="text" name="private_pull_path" style="width:218px" value="">\
                                    <button type="button" class="btn btn-sm btn-success private_pull_btn">' + pt('获取') + '</button>\
                                </div>\
                            </div>\
                        </div>\
                    </div>\
                </div>',
        success: function(layero, layer_id) {

            $('.docker-sub span').on('click', function() {
                var index = $(this).index();
                $(this).addClass('on').siblings().removeClass('on');
                $(this).parent().next().find('.conter').eq(index).show().siblings().hide();
            });

                        $('.official_pull_btn').on('click', function() {
                var name = $('[name="official_pull_name"]').val();
                if (name == '') {
                    layer.msg(pt('镜像名不能为空!'));
                    return;
                }

                var use_fallback = localStorage.getItem('docker_auto_fallback_pull') !== 'false';

                if (!use_fallback) {
                    var loadT = layer.msg(pt('正在将拉取任务加入消息盒子...'), { icon: 16, time: 0, shade: 0.3 });
                    api.post('docker_pull_with_mirror', '', { images: name, mirrors: JSON.stringify([""]) }, function(rdata) {
                        layer.close(loadT);
                        var res = {status: false, msg: 'Unknown'};
                        try { res = JSON.parse(rdata.data); } catch(e) {}
                        if (res.status) {
                            layer.close(layer_index);
                            layer.msg(pt('已加入后台任务列表！'), {icon: 1, time: 2000});
                            if(typeof messageBox === 'function') setTimeout(messageBox, 500);
                        } else {
                            layer.msg(res.msg, {icon: 2, time: 3000});
                        }
                    });
                    return;
                }

                var loadT = layer.msg(pt('正在准备拉取...'), { icon: 16, time: 0, shade: 0.3 });
                api.post('get_accelerator', '', {}, function(rdata) {
                    var res = {data: []};
                    try { res = JSON.parse(rdata.data); } catch(e) {}
                    var rawData = res.data ? res.data : [];
                    var customMirrors = Array.isArray(rawData) ? rawData : (typeof rawData === 'string' ? [rawData] : []);
                    
                    var presetMirrors = [
                        'https://docker.1ms.run',
                        'https://docker.xuanyuan.me',
                        'https://docker.m.daocloud.io',
                        'https://dockerproxy.com',
                        'https://dockerproxy.net',
                        'https://docker.aityp.com',
                        'https://hub.rat.dev',
                        'https://hub.uuuadc.top'
                    ];
                    
                    var allMirrors = [];
                    customMirrors.forEach(function(m) {
                        if (m && allMirrors.indexOf(m) === -1) allMirrors.push(m);
                    });
                    presetMirrors.forEach(function(m) {
                        if (m && allMirrors.indexOf(m) === -1) allMirrors.push(m);
                    });

                    if (allMirrors.length === 0) {
                        allMirrors.push(''); 
                    }

                    layer.msg(pt('正在将拉取任务加入消息盒子...'), { icon: 16, time: 0, shade: 0.3 });
                    api.post('docker_pull_with_mirror', '', { images: name, mirrors: JSON.stringify(allMirrors) }, function(rdata) {
                        layer.closeAll('dialog');
                        var pullRes = {status: false, msg: 'Unknown'};
                        try { pullRes = JSON.parse(rdata.data); } catch(e) {}
                        
                        if (pullRes.status) {
                            layer.close(layer_index);
                            layer.msg(pt('已加入后台任务列表！'), {icon: 1, time: 2000});
                            if(typeof messageBox === 'function') setTimeout(messageBox, 500);
                        } else {
                            layer.msg(pullRes.msg, {icon: 2, time: 3000});
                        }
                    });
                });
            });

            $('.public_pull_btn').on('click', function() {
                var path = $('[name="public_pull_path"]').val();
                if (path == '') {
                    layer.msg(pt('公共网络镜像地址不能为空。'));
                    return;
                }

                api.post('docker_pull_reg', '', { path: path }, function(rdata) {
                    var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
                    showMsg(rdata.msg, function() {
                        if (rdata.status) {
                            layer.close(layer_index);
                            dockerImageListRender();
                        }
                    }, { icon: rdata.status ? 1 : 2 });
                });
            });
            $('.private_pull_btn').on('click', function() {
                var path = $('[name="private_pull_path"]').val();
                if (path == '') {
                    layer.msg(pt('专用镜像地址不能为空!'));
                    return
                }

                api.post('docker_pull_private_new', '', { path: path }, function(rdata) {
                    var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
                    showMsg(rdata.msg, function() {
                        if (rdata.status) {
                            layer.close(layer_index);
                            dockerImageListRender();
                        }
                    }, { icon: rdata.status ? 1 : 2 });
                });
            });
        }

    });
}

function dockerImageList() {

    var con = '<div class="safe bgw">\
            <button onclick="dockerPullImagesFileTemplate()" class="btn btn-success btn-sm" type="button" style="margin-right: 5px;">' + pt('获取镜像') + '</button>\
            <button id="btn_refresh_image" onclick="dockerImageListRender(true);" class="btn btn-default btn-sm pull-right" type="button" style="float: right;">' + pt('刷新') + '</button>\
            <div class="divtable mtb10">\
                <div class="tablescroll">\
                    <table id="docker_image_table" class="table table-hover" width="100%" cellspacing="0" cellpadding="0" border="0" style="border: 0 none;">\
                    <thead><tr>\
                    <th>' + pt('名称') + '</th>\
                    <th>' + pt('版本') + '</th>\
                    <th>' + pt('镜像大小') + '</th>\
                    <th>' + pt('磁盘占用') + '</th>\
                    <th>' + pt('创建时间') + '</th>\
                    <th style="text-align:right;">' + pt('操作') + '</th></tr></thead>\
                    <tbody>' + dockerTableLoadingHtml(6, pt('正在获取镜像列表，请稍候...')) + '</tbody></table>\
                </div>\
                <div id="databasePage" class="dataTables_paginate paging_bootstrap page"></div>\
            </div>\
        </div>';

    $(".soft-man-con").html(con);

    dockerImageListRender(false);
}

//获取文件数据
function dockerGetFileBytes(fileName) {
    window.open('/files/download?filename=' + encodeURIComponent(fileName));
}

//删除文件
function dockerDeleteFile(fileName) {
    layer.confirm(lan.get('recycle_bin_confirm', [fileName]), { title:  pt('删除文件'), closeBtn: 2, icon: 3 }, function() {
        layer.msg(pt('正在处理,请稍候...'), { icon: 16, time: 0, shade: [0.3, '#000'] });
        $.post('/files/delete', 'path=' + encodeURIComponent(fileName), function(rdata) {
            showMsg(rdata.msg, function() {
                dockerImageOutputRender();
            }, { icon: rdata.status ? 1 : 2 });
        }, 'json').fail(function(xhr) {
            // 缺 .fail() 时 500 会让 loading 遮罩永久卡死
            layer.closeAll('loading');
            layer.msg(pt('请求失败') + ': ' + xhr.status, { icon: 2 });
        });
    });
}

function dockerLoadFile(fileName) {
    var shortName = fileName.replace(/\\/g, '/').split('/').pop();
    layer.confirm(msgTpl(pt('确定要导入离线镜像包 [{1}] 吗？'),[shortName]) + '<br><small style="color:#999;">' + pt('注意：导入大镜像包耗时较长，请勿刷新页面') + '</small>', { title: pt('导入镜像'), closeBtn: 2, icon: 3 }, function() {
        var loadIdx = layer.msg(pt('正在解压并导入镜像，请稍候...'), { icon: 16, time: 0, shade: [0.3, '#000'] });
        api.post('image_pick_load', '', { file: fileName }, function(rdata) {
            layer.close(loadIdx);
            var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
            showMsg(rdata.msg, function() {
                dockerImageOutputRender();
            }, { icon: rdata.status ? 1 : 2 });
        });
    });
}

function dockerImageOutputRender() {
    api.post('image_pick_list', '', {}, function(rdata) {
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        if (!rdata.status) {
            layer.msg(rdata.msg, { icon: 2, time: 10000 });
            return;
        }

        var rlist = rdata.data;
        window.docker_con_data = rlist;

        if (!rlist || rlist.length === 0) {
            $('#con_list tbody').html(dockerTableEmptyHtml(4, pt('暂无离线镜像归档包，可点击上方「镜像打包」或「上传镜像」')));
            return;
        }

        var list = '';
        for (var i = 0; i < rlist.length; i++) {
            var item = rlist[i];
            var safeFile = $('<div>').text(item['file']).html().replace(/'/g, "\\'");
            var safeName = $('<div>').text(item['name']).html();

            var op = '';
            op += '<a href="javascript:;" onclick="dockerGetFileBytes(\'' + safeFile + '\')" class="btlink">' + pt('下载') + '</a> | ';
            op += '<a href="javascript:;" onclick="dockerLoadFile(\'' + safeFile + '\')" class="btlink">' + pt('导入') + '</a> | ';
            op += '<a href="javascript:;" onclick="dockerDeleteFile(\'' + safeFile + '\')" class="btlink">' + pt('删除') + '</a>';

            list += '<tr>';
            list += '<td>' + safeName + '</td>';
            list += '<td>' + item['size'] + '</td>';
            list += '<td>' + item['time'] + '</td>';
            list += '<td class="text-right">' + op + '</td>';
            list += '</tr>';
        }

        $('#con_list tbody').html(list);
    });
}

//上传文件
function uploadImageFiles(upload_dir) {
    var image_layer = layer.open({
        type: 1,
        closeBtn: 1,
        title: pt("上传导入镜像包[") + dockerEsc(upload_dir) + '] ' + pt('(支持 .tar, .tar.gz, .tgz)'),
        area: ['500px', '300px'],
        shadeClose: false,
        content: '<div class="fileUploadDiv">\
                <input type="hidden" id="input-val" value="' + dockerEsc(upload_dir) + '" />\
                <input type="file" id="file_input" accept=".tar,.tar.gz,.tgz" multiple="true" autocomplete="off" />\
                <button type="button"  id="opt" autocomplete="off">' + pt('添加文件') + '</button>\
                <button type="button" id="up" autocomplete="off" >' + pt('开始上传') + '</button>\
                <span id="totalProgress" style="position: absolute;top: 7px;right: 147px;"></span>\
                <span style="float:right;margin-top: 9px;">\
                <font>' + pt('文件编码:') + '</font>\
                <select id="fileCodeing" >\
                    <option value="byte">' + pt('二进制') + '</option>\
                    <option value="utf-8">UTF-8</option>\
                    <option value="gb18030">GB2312</option>\
                </select>\
                </span>\
                <button type="button" id="filesClose" autocomplete="off">' + pt('关闭') + '</button>\
                <ul id="up_box"></ul>\
            </div>',
        success: function() {
            $('#filesClose').on('click', function() {
                layer.close(image_layer);
            });
        }

    });
    uploadStart(function() {
        showMsg(pt('上传成功!'), function() {
            dockerImageOutputRender();
            layer.close(image_layer);
        }, { icon: 1, time: 2000 });
    });
}

function dockerImagePick() {

    api.post('image_list', '', {}, function(rdata) {
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        var imageList = rdata.data;
        var _tbody = '';
        if (!imageList || imageList.length === 0) {
            _tbody = '<tr><td colspan="4" align="center">' + pt('当前无可用镜像') + '</td></tr>';
        } else {
            for (var i = 0; i < imageList.length; i++) {
                if (imageList[i] == null) {
                    continue;
                }
                var versionData = imageList[i].RepoTags,
                    version, reg = new RegExp('((?<=:)[0-9A-z/.-]*)$');
                version = versionData.match(reg) || ['latest'];
                var tagName = imageList[i].RepoTags || '';
                _tbody += "<tr><td><input data-name='" + dockerEsc(tagName) + "' type='checkbox' name='images'></td>\
                        <td><span class='max_span' title='" + dockerEsc(tagName) + "'>" + dockerEsc(tagName) + "</span></td>\
                        <td>" + dockerEsc(version[0]) + "</td>\
                        <td>" + toSize(imageList[i].Size) + "</td></tr>";
            }
            if (!_tbody) {
                _tbody = '<tr><td colspan="4" align="center">' + pt('当前无可用镜像') + '</td></tr>';
            }
        }

        var layerS = layer.open({
            type: 1,
            title:  pt("选择镜像打包"),
            area: '520px',
            closeBtn: 1,
            btn: [pt('打包'), pt('取消')],
            shadeClose: false,
            content: '<div class="divtable images_pull" style="padding:10px;">\
                        <table class="table" id="images_table">\
                        <thead><tr>\
                            <th style="padding:8px 10px;"><input type="checkbox" name="images_all"></th>\
                            <th>' + pt('名称') + '</th>\
                            <th>' + pt('版本') + '</th>\
                            <th>' + pt('大小') + '</th>\
                        </tr></thead>\
                        <tbody>' + _tbody + '</tbody>\
                        </table>\
                    </div>',
            success: function() {
                readerTableChecked();
                tableFixed('images_table');
            },
            yes: function(layers, index) {
                var checkedBoxes = $(".images_pull tbody [name=images]:checked");
                if (checkedBoxes.length === 0) {
                    layer.msg(pt('请先勾选需要打包的镜像!'), { icon: 2 });
                    return false;
                }

                var imgList = [];
                checkedBoxes.each(function() {
                    var imgName = $(this).attr('data-name');
                    if (imgName && imgName !== '<none>:<none>') {
                        imgList.push(imgName);
                    }
                });

                if (imgList.length === 0) {
                    layer.msg(pt('所选镜像无效，请重新选择!'), { icon: 2 });
                    return false;
                }

                var data = imgList.join(' ');
                var loadIdx = layer.msg(pt('正在打包并压缩镜像，过程可能需要较长时间，请稍候...'), { icon: 16, time: 0, shade: [0.3, '#000'] });

                api.post('image_pick_save', '', { images: data }, function(rdata) {
                    layer.close(loadIdx);
                    var res = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
                    showMsg(res.msg, function() {
                        if (res.status) {
                            dockerImageOutputRender();
                            layer.close(layerS);
                        }
                    }, { icon: res.status ? 1 : 2, time: 2000 });
                });
            }
        });
    });
}

function dockerImageOutput() {
    var con = '<div class="safe bgw">\
            <button onclick="dockerImagePick()" class="btn btn-success btn-sm" type="button" style="margin-right: 5px;">' + pt('镜像打包') + '</button>\
            <button id="btn_image_upload" class="btn btn-default btn-sm" type="button" style="margin-right: 5px;">' + pt('上传镜像') + '</button>\
            <div class="divtable mtb10">\
                <div class="tablescroll">\
                    <table id="con_list" class="table table-hover" width="100%" cellspacing="0" cellpadding="0" border="0" style="border: 0 none;">\
                    <thead><tr>\
                    <th>' + pt('名称') + '</th>\
                    <th>' + pt('大小') + '</th>\
                    <th>' + pt('时间') + '</th>\
                    <th style="text-align:right;">' + pt('操作') + '</th></tr></thead>\
                    <tbody></tbody></table>\
                </div>\
                <div id="databasePage" class="dataTables_paginate paging_bootstrap page"></div>\
            </div>\
        </div>';

    $(".soft-man-con").html(con);


    $('#btn_image_upload').on('click', function() {
        api.post('image_pick_dir', '', {}, function(rdata) {
            var res = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
            if (res && res.status === false) {
                layer.msg(res.msg || pt('获取上传目录失败'), { icon: 2 });
                return;
            }
            var upload_dir = (res && res.data) ? res.data : (typeof res === 'string' ? res : '');
            if (!upload_dir) {
                layer.msg(pt('获取上传目录失败'), { icon: 2 });
                return;
            }
            uploadImageFiles(upload_dir);
        });
    });

    dockerImageOutputRender();
}

function deleteIpList(address) {
    safeMessage(pt('删除IP'), msgTpl(pt('你将删除从IP地址池[{1}],确定？'),[address]), function() {
        api.post('docker_del_ip', '', { address: address }, function(rdata) {
            var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
            showMsg(rdata.msg, function() {
                if (rdata.status) {
                    dockerIpListRender();
                }
            }, { icon: rdata.status ? 1 : 2 });
        });
    });
}

function dockerIpListRender() {
    api.post('docker_get_iplist', '', {}, function(rdata) {
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        // console.log(rdata);
        if (!rdata.status) {
            layer.msg(rdata.msg, { icon: 2, time: 2000 });
            return;
        }

        var list = '';
        var rlist = rdata.data;
        window.docker_con_data = rlist;

        for (var i = 0; i < rlist.length; i++) {

            var op = '';
            op += '<a href="javascript:;" onclick="deleteIpList(\'' + dockerJsArg(rlist[i]['address']) + '\')" class="btlink">' + pt('删除') + '</a>';

            list += '<tr>';
            list += '<td>' + dockerEsc(rlist[i]['address']) + '</td>';
            list += '<td>' + dockerEsc(rlist[i]['netmask']) + '</td>';
            list += '<td>' + dockerEsc(rlist[i]['gateway']) + '</td>';
            list += '<td class="text-right">' + op + '</td>';
            list += '</tr>';
        }

        $('#ip_list tbody').html(list);
    });
}

function dockerAddIpPool() {
    var address = $('input[name="address"]').val();
    var netmask = $('input[name="netmask"]').val();
    var gateway = $('input[name="gateway"]').val();
    api.post('docker_add_ip', '', { address: address, netmask: netmask, gateway: gateway }, function(rdata) {
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        showMsg(rdata.msg, function() {
            dockerIpListRender();
        }, { icon: rdata.status ? 1 : 2 })
    });
}

function dockerIpList() {
    var con = '<div class="safe bgw">\
            <div class="search_input">\
                <input class="bt-input-text mr5" type="text" style="width:150px" name="address" placeholder="IP地址">\
                <input class="bt-input-text mr5" name="netmask" type="text" style="width:150px" placeholder="子网掩码">\
                <input name="gateway" class="bt-input-text mr5" type="text" style="width:150px" placeholder="网关">\
                <button class="btn btn-success btn-sm va0" onclick="dockerAddIpPool()">' + pt('添加') + '</button>\
            </div>\
            <div class="divtable mtb10">\
                <div class="tablescroll">\
                    <table id="ip_list" class="table table-hover" width="100%" cellspacing="0" cellpadding="0" border="0" style="border: 0 none;">\
                    <thead><tr>\
                    <th>' + pt('IP地址') + '</th>\
                    <th>' + pt('子网掩码') + '</th>\
                    <th>' + pt('网关') + '</th>\
                    <th style="text-align:right;">' + pt('操作') + '</th></tr></thead>\
                    <tbody></tbody></table>\
                </div>\
                <div id="databasePage" class="dataTables_paginate paging_bootstrap page"></div>\
            </div>\
        </div>';

    $(".soft-man-con").html(con);

    dockerIpListRender();
}

// login
function repoLogin() {
    var _option1 = "";
    var obj = { hub_name: "", namespace: "", name: "", registry: "", user_pass: "", user_name: "", arry: ['Docker Repository', 'Other Repository'] };
    for (var i = 0; i < obj.arry.length; i++) {
        _option1 += '<option value="' + obj.arry[i] + '">' + obj.arry[i] + '</option>';
    }
    var layer_index = layer.open({
        type: 1,
        title:  pt("登录到存储库"),
        area: '450px',
        closeBtn: 2,
        shadeClose: false,
        content: '<div class="bt-docker-con docker_content">' +
            '<style>.line .tname{width:120px;}</style>' +
            '<div class="soft-man-con pd20 pb70 private_pull">' +
            '<div class="line"><span class="tname">Repo Type</span><div class="info-r c4"><select class="bt-input-text mr5 project_version" name="dtype" style="width:250px">' + _option1 + '</select></div></div>' +
            '<div class="line"><span class="tname">Name:</span><div class="info-r"><input class="bt-input-text" type="text" name="ctm_name" style="width:250px" value="' + obj.name + '"></div></div>' +
            '<div class="line"><span class="tname">Username:</span><div class="info-r"><input class="bt-input-text" type="text" name="user" style="width:250px" value="' + obj.user_name + '"></div></div>' +
            '<div class="line"><span class="tname">Password:</span><div class="info-r"><input class="bt-input-text" type="password" name="passwd" style="width:250px" value="' + obj.user_pass + '"></div></div>' +
            '<div class="line"><span class="tname">Repo Name:</span><div class="info-r"><input class="bt-input-text" type="text" name="hub_name" style="width:250px" value="' + obj.hub_name + '"></div></div>' +
            '<div class="line"><span class="tname">Namespaces:</span><div class="info-r"><input class="bt-input-text" type="text" name="namespace" style="width:250px" value="' + obj.namespace + '"></div></div>' +
            '<div class="line" style="display:none"><span class="tname">Registry:</span><div class="info-r"><input class="bt-input-text" type="text" name="registry" style="width:250px" value="' + obj.registry + '"></div></div>' +
            '<div class="bt-form-submit-btn"><button type="button" class="btn btn-sm btn-success login_aliyun">' + pt('登录') + '</button></div>' +
            '</div>' +
            '</div>',
        success: function() {
            $('[name="dtype"]').on('change', function(e) {
                var docker_type = $(this).val();
                if (docker_type == 'Other Repository') {
                    $('.docker_content .line').show();
                } else {
                    $('.docker_content .line').filter(":lt(3)").show().end().filter(":gt(4)").hide();
                }
            });
            $('.login_aliyun').on('click', function() {
                var user = $('[name="user"]').val(),
                    passwd = $('[name="passwd"]').val(),
                    registry = $('[name="registry"]').val(),
                    name = $('[name="ctm_name"]').val(),
                    hub_name = $('[name="hub_name"]').val(),
                    namespace = $('[name="namespace"]').val();

                var args = {
                    user: user,
                    passwd: passwd,
                    registry: '',
                    repository_name: name,
                    hub_name: hub_name,
                    namespace: namespace
                };
                if ($('[name="dtype"]').val() == 'Docker Repository') {
                    args.registry = '';
                } else {
                    args.registry = registry;
                }

                console.log(obj);
                api.post('docker_login', '', args, function(rdata) {
                    var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
                    console.log(rdata);
                    layer.msg(rdata.msg, { icon: rdata.status ? 1 : 2 });
                    if (res.status) {
                        repoListRender();
                        layer.close(layer_index);
                    }
                });
            });
        }
    });

}


function delRepo(address) {
    safeMessage(pt('退出'), msgTpl(pt('你将退出 [{1}],确定?'),[address]), function() {
        api.post('docker_logout', '', { registry: address },
            function(rdata) {
                var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
                layer.msg(rdata.msg, { icon: rdata.status ? 1 : 2 });
                if (rdata.status) {
                    repoListRender();
                }
            }
        );
    });
}


function repoListRender() {
    api.post('repo_list', '', {}, function(rdata) {
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        console.log(rdata);
        if (!rdata.status) {
            layer.msg(rdata.msg, { icon: 2, time: 2000 });
            return;
        }

        var list = '';
        var rlist = rdata.data;
        window.docker_con_data = rlist;

        for (var i = 0; i < rlist.length; i++) {

            list += '<tr>';
            list += '<td>' + dockerEsc(rlist[i]['hub_name']) + '</td>';
            list += '<td>' + dockerEsc(rlist[i]['repository_name']) + '</td>';
            list += '<td>' + dockerEsc(rlist[i]['namespace']) + '</td>';
            list += '<td>' + dockerEsc(rlist[i]['registry']) + '</td>';
            list += '<td class="text-right"><a href="javascript:;" onclick="delRepo(\'' + dockerJsArg(rlist[i]['registry']) + '\')" class="btlink">' + pt('删除') + '</a></td>';
            list += '</tr>';
        }

        $('#con_list tbody').html(list);
    });
}

function repoList() {

    var con = '<div class="safe bgw">\
            <button id="docker_login" title="" class="btn btn-success btn-sm" type="button" style="margin-right: 5px;">' + pt('登录') + '</button>\
            <div class="divtable mtb10">\
                <div class="tablescroll">\
                    <table id="con_list" class="table table-hover" width="100%" cellspacing="0" cellpadding="0" border="0" style="border: 0 none;">\
                    <thead><tr>\
                    <th>Name</th>\
                    <th>Repository Name</th>\
                    <th>NameSpace</th>\
                    <th>' + pt('地址') + '</th>\
                    <th style="text-align:right;">' + pt('操作') + '</th></tr></thead>\
                    <tbody>\
                    ' + '</tbody></table>\
                </div>\
                <div id="databasePage" class="dataTables_paginate paging_bootstrap page"></div>\
            </div>\
        </div>';

    $(".soft-man-con").html(con);

    //login
    $('#docker_login').on('click', function() {
        repoLogin();
    });

    repoListRender();
}

function dockerAccelerator() {
    $('.bt-w-menu p').removeClass('bgw');
    $('.bt-w-menu p:eq(5)').addClass('bgw');
    var loadT = layer.msg(pt('正在获取加速器配置...'), { icon: 16, time: 0, shade: 0.3 });
    api.post('get_accelerator', '', {}, function(rdata) {
        layer.close(loadT);
        var res = {data: []};
        try {
            res = JSON.parse(rdata.data);
        } catch(e) {}
        var rawData = res.data ? res.data : [];
        var mirrors = Array.isArray(rawData) ? rawData : (typeof rawData === 'string' ? [rawData] : []);
        
        var default_mirrors = [
            'https://docker.1ms.run',
            'https://docker.xuanyuan.me',
            'https://docker.m.daocloud.io',
            'https://dockerproxy.com',
            'https://dockerproxy.net',
            'https://docker.aityp.com',
            'https://hub.rat.dev',
            'https://hub.uuuadc.top'
        ];
        
        // 默认加载所有加速点（如果当前没有配置任何加速器）
        if (mirrors.length === 0) {
            mirrors = default_mirrors;
        }
        
        var mirrors_str = mirrors.join('\n');
        window.default_docker_mirrors_str = default_mirrors.join('\n');

        var con = '<div style="padding: 10px 15px;">' +
            '<textarea id="accel_urls" class="bt-input-text" style="width: 100%; height: 150px; line-height: 22px; padding: 10px; margin-bottom:5px;" placeholder="' + dockerEsc(pt('每行输入一个加速器 URL，例如：')) + '\nhttps://docker.1ms.run">' + dockerEsc(mirrors_str) + '</textarea>' +
            '<div style="text-align:right; margin-bottom:5px;">' +
            '<button class="btn btn-default btn-sm" onclick="document.getElementById(\'accel_urls\').value = window.default_docker_mirrors_str;">' + pt('还原默认') + '</button>' +
            '</div>' +
            '<div class="help-info-text c7" style="margin-bottom:10px;">' + pt('注：保存后将写入 /etc/docker/daemon.json 并重启 Docker 守护进程。') + '</div>' +
            '<div style="display: flex;flex-wrap:wrap; justify-content: space-between; align-items: center; margin-bottom:5px;">' +
            '<label><input type="checkbox" id="auto_fallback_pull" ' + (localStorage.getItem('docker_auto_fallback_pull') !== 'false' ? 'checked' : '') + ' onchange="localStorage.setItem(\'docker_auto_fallback_pull\', this.checked)"> ' + pt('开启拉取镜像自动容灾 (拉取失败时自动尝试以上加速器)') + '</label>' +
            '<button class="btn btn-success btn-sm" onclick="saveDockerAccelerator()">' + pt('保存并重启 Docker') + '</button>' +
            '</div>' +
            '</div>';
            
        $(".soft-man-con").html(con);
    });
}

function applyAccelPreset() {
    var val = $('#accel_preset').val();
    if (!val) {
        layer.msg(pt('请先选择一个预置加速器'), {icon: 2});
        return;
    }
    var current = $('#accel_urls').val().trim();
    if (current.indexOf(val) !== -1) {
        layer.msg(pt('该加速器已在列表中'), {icon: 0});
        return;
    }
    if (current) {
        $('#accel_urls').val(current + '\n' + val);
    } else {
        $('#accel_urls').val(val);
    }
    layer.msg(pt('已追加，请点击下方保存使之生效'), {icon: 1});
}

function saveDockerAccelerator() {
    var text = $('#accel_urls').val().trim();
    var mirrors = [];
    if (text) {
        var lines = text.split('\n');
        for (var i = 0; i < lines.length; i++) {
            var line = lines[i].trim();
            if (line) {
                if (!line.startsWith('http')) {
                    layer.msg(pt('无效的 URL: ') + ' ' + line, {icon: 2});
                    return;
                }
                mirrors.push(line);
            }
        }
    }
    
    var loadT = layer.msg(pt('正在写入配置并重启 Docker 服务，请稍候...'), { icon: 16, time: 0, shade: 0.3 });
    api.post('set_accelerator', '', { mirrors: JSON.stringify(mirrors) }, function(rdata) {
        layer.close(loadT);
        var res = {status: false, msg: pt('配置保存失败')};
        try {
            res = JSON.parse(rdata.data);
        } catch(e) {}
        if (res.status) {
            layer.msg(res.msg, { icon: 1 });
        } else {
            layer.msg(res.msg, { icon: 2 });
        }
    });
}

function dockerService(version) {
    version = version || $('.plugin_version').attr('version') || '1.0';
    pluginService('docker', version);
    
    var checkExist = setInterval(function() {
        if ($('.soft-man-con .sfm-opt').length > 0) {
            clearInterval(checkExist);
            if ($('.soft-man-con .docker-product-info').length == 0) {
                var html = '<div class="docker-product-info" style="margin-top: 15px; padding: 15px; background: #fafafa; border-radius: 6px; border: 1px solid #eaeaea; color: #555; font-size: 13px; line-height: 1.8; box-shadow: 0 1px 3px rgba(0,0,0,0.02);">' +
                           '<h3 style="margin: 0 0 5px 0; font-size: 15px; color: #333; font-weight: 500; border-bottom: 1px solid #eee; padding-bottom: 8px; display: flex; align-items: center;">' +
                           '<span style="width: 4px; height: 16px; background: #20a53a; display: inline-block; margin-right: 8px; border-radius: 2px;"></span>' +
                           pt('御风Docker管理器 - 产品说明') +
                           '</h3>' +
                           '<p style="margin: 0 0 10px 0;"><b>🌟 ' + pt('核心定位：') + '</b>' + pt('本插件致力于提供比原生更加极速、稳定、易用的 Docker 容器与镜像管理体验。') + '</p>' +
                           '<ul style="padding-left: 10px; list-style-type: none; margin: 0 0 5px 0;">' +
                           '<li style="position: relative; padding-left: 15px; margin-bottom: 5px;">' +
                           '<span style="position: absolute; left: 0; top: 8px; width: 5px; height: 5px; background: #20a53a; border-radius: 50%;"></span>' +
                           '<b>' + pt('极速拉取：') + '</b>' + pt('采用多个加速节点智能轮询，彻底解决国内拉取镜像慢、超时的问题。') + '</li>' +
                           '<li style="position: relative; padding-left: 15px; margin-bottom: 5px;">' +
                           '<span style="position: absolute; left: 0; top: 8px; width: 5px; height: 5px; background: #20a53a; border-radius: 50%;"></span>' +
                           '<b>' + pt('便捷配置：') + '</b>' + pt('提供直观的端口与目录映射界面，支持智能防错与空校验。') + '</li>' +
                           '<li style="position: relative; padding-left: 15px; margin-bottom: 5px;">' +
                           '<span style="position: absolute; left: 0; top: 8px; width: 5px; height: 5px; background: #20a53a; border-radius: 50%;"></span>' +
                           '<b>' + pt('资源管控：') + '</b>' + pt('可视化调整 CPU 与内存配额，有效隔离并防止单容器耗尽宿主机资源。') + '</li>' +
                           '<li style="position: relative; padding-left: 15px; margin-bottom: 0;">' +
                           '<span style="position: absolute; left: 0; top: 8px; width: 5px; height: 5px; background: #20a53a; border-radius: 50%;"></span>' +
                           '<b>' + pt('批量运维：') + '</b>' + pt('支持一键导入、导出、删除镜像与容器，告别繁琐的命令行敲击。') + '</li>' +
                           '</ul>' +
                           '<p style="color: #999; font-size: 12px; margin: 0; padding-top: 10px; border-top: 1px dashed #eee;">' + pt('* 提示：如果您在“加速器”面板更改了国内镜像源等守护进程配置，通常需要重启 Docker 服务方可生效。') + '</p>' +
                           '</div>';
                $('.soft-man-con').append(html);
            }
        }
    }, 100);
}


function conDetails(id) {
    var con = null;
    if (window.docker_con_data) {
        for (var i = 0; i < window.docker_con_data.length; i++) {
            if (window.docker_con_data[i]['Id'] === id) {
                con = window.docker_con_data[i];
                break;
            }
        }
    }
    
    if (!con) {
        layer.msg(pt('无法获取容器详细信息'), {icon: 2});
        return;
    }

    // Parse Ports
    var portsHtml = '';
    if (con.NetworkSettings && con.NetworkSettings.Ports) {
        var ports = con.NetworkSettings.Ports;
        for (var cPort in ports) {
            if (ports[cPort]) {
                for (var j = 0; j < ports[cPort].length; j++) {
                    var hostIp = ports[cPort][j].HostIp || '0.0.0.0';
                    var hostPort = ports[cPort][j].HostPort;
                    portsHtml += '<li><span class="glyphicon glyphicon-transfer" style="color:#20a53a; margin-right:5px;"></span>' + dockerEsc(hostIp) + ':' + dockerEsc(hostPort) + ' ➔ ' + dockerEsc(cPort) + '</li>';
                }
            }
        }
    }
    if (!portsHtml) portsHtml = '<li style="color:#999;">' + pt('无端口映射') + '</li>';

    // Parse Mounts
    var mountsHtml = '';
    if (con.Mounts && con.Mounts.length > 0) {
        for (var k = 0; k < con.Mounts.length; k++) {
            var m = con.Mounts[k];
            mountsHtml += '<li><span class="glyphicon glyphicon-folder-open" style="color:#e6a23c; margin-right:5px;"></span>' + dockerEsc(m.Source) + ' <br><span style="padding-left:19px;color:#999;">➔ ' + dockerEsc(m.Destination) + '</span></li>';
        }
    }
    if (!mountsHtml) mountsHtml = '<li style="color:#999;">' + pt('无目录挂载') + '</li>';

    // Parse Network IP
    var ipStr = '';
    if (con.NetworkSettings && con.NetworkSettings.Networks) {
        for (var netName in con.NetworkSettings.Networks) {
            var ip = con.NetworkSettings.Networks[netName].IPAddress;
            if (ip) ipStr += dockerEsc(ip) + ' (' + dockerEsc(netName) + ') ';
        }
    }
    if (!ipStr) ipStr = pt('无分配IP');

    // Resources
    var memStr = (con.HostConfig.Memory > 0) ? (con.HostConfig.Memory / 1024 / 1024).toFixed(0) + ' MB' : pt('不限制');
    var cpuStr = (con.HostConfig.CpuShares > 0) ? con.HostConfig.CpuShares : pt('默认');
    var detailRunning = Boolean(con.State && con.State.Status == 'running');
    var detailStats = (window.docker_con_stats && (window.docker_con_stats[con.Id] || window.docker_con_stats[con.Id.substring(0, 12)])) || null;
    
    // Command / Entrypoint
    var cmdStr = (con.Config.Cmd && con.Config.Cmd.length > 0) ? con.Config.Cmd.join(' ') : '';
    var entryStr = (con.Config.Entrypoint && con.Config.Entrypoint.length > 0) ? con.Config.Entrypoint.join(' ') : '';
    var fullCmd = (entryStr + ' ' + cmdStr).trim();
    if (!fullCmd) fullCmd = pt('无');
    // 容器命令/入口是用户完全可控的字符串（`docker run <img> <任意 argv>`），
    // 旧实现原样拼进详情弹窗的 innerHTML = 存储型 XSS。
    var fullCmdEsc = dockerEsc(fullCmd);
    
    var html = '<div class="pd20" style="font-size:13px; line-height:24px;">' +
        '<style>.con-detail-table { width: 100%; border-collapse: collapse; margin-bottom: 15px;} .con-detail-table th { width: 90px; text-align: right; padding: 8px 15px 8px 0; color: #666; font-weight: normal; vertical-align: top;} .con-detail-table td { padding: 8px 0; color: #333; word-break: break-all;} .con-ul { list-style: none; padding: 0; margin: 0; } .con-ul li { margin-bottom: 5px; background: #f9f9f9; padding: 5px 10px; border-radius: 4px; border: 1px solid #eee;}</style>' +
        '<table class="con-detail-table">' +
        '<tr><th>' + pt('容器 ID') + '</th><td>' + dockerEsc(con.Id.substring(0, 12)) + '<br><span style="color:#999;font-size:12px;">(' + dockerEsc(con.Id) + ')</span></td></tr>' +
        '<tr><th>' + pt('容器名称') + '</th><td>' + dockerEsc(con.Name.substring(1)) + '</td></tr>' +
        '<tr><th>' + pt('所属镜像') + '</th><td>' + dockerEsc(con.Config.Image) + '</td></tr>' +
        '<tr><th>' + pt('IP 地址') + '</th><td>' + ipStr + '</td></tr>' +
        '<tr><th>' + pt('入口命令') + '</th><td><div style="background:#f2f2f2;padding:4px 8px;border-radius:4px;font-family:monospace;color:#d14;">' + fullCmdEsc + '</div></td></tr>' +
        '<tr><th>' + pt('资源限制') + '</th><td>' +
            '<span class="label label-success" style="font-size:13px; padding:6px 12px; display:inline-block; border-radius:4px; margin-right:15px;"><i class="glyphicon glyphicon-tasks" style="margin-right:5px;"></i>' + pt('内存限制:') + ' ' + memStr + '</span>' +
            '<span class="label label-info" style="font-size:13px; padding:6px 12px; display:inline-block; border-radius:4px;"><i class="glyphicon glyphicon-dashboard" style="margin-right:5px;"></i>' + pt('CPU配额:') + ' ' + cpuStr + '</span>' +
        '</td></tr>' +
        '<tr><th>' + pt('资源占用') + '</th><td id="docker_detail_res_box" data-con-id="' + dockerEsc(con.Id) + '" data-running="' + (detailRunning ? '1' : '0') + '">' + dockerBuildDetailResHtml(detailStats, detailRunning) + '</td></tr>' +
        '<tr><th>' + pt('端口映射') + '</th><td><ul class="con-ul">' + portsHtml + '</ul></td></tr>' +
        '<tr><th>' + pt('目录挂载') + '</th><td><ul class="con-ul">' + mountsHtml + '</ul><div style="margin-top:8px;font-size:12px;color:#999;line-height:1.5;">' + pt('* 提示：此处展示了 Docker 底层全部真实挂载。出现的') + ' <code>/var/lib/docker/volumes/...</code> ' + pt('(匿名卷) 或') + ' <code>/sys/...</code> ' + pt('是由于镜像原生要求或容器特权自动生成的挂载，并非错误。') + '</div></td></tr>' +
        '</table>' +
    '</div>';

    layer.open({
        type: 1,
        title: pt('容器详情 [') + dockerEsc(con.Name.substring(1)) + ']',
        area: ['600px', '850px'],
        closeBtn: 1,
        shadeClose: false,
        content: html,
        btn: [pt('关闭')]
    });
}

function dockerDir() {
    var con = '<div class="safe bgw">\
        <div class="divtable mtb10">\
            <table class="table table-hover" width="100%" cellspacing="0" cellpadding="0" border="0">\
                <thead><tr><th>' + pt('项目') + '</th><th>' + pt('当前目录') + '</th><th>' + pt('大小') + '</th><th>' + pt('操作') + '</th></tr></thead>\
                <tbody id="docker_dir_list"></tbody>\
            </table>\
        </div>\
        <div style="margin: 15px 0;">\
            <h4 style="margin-bottom: 12px; font-weight: normal; color: #333;">' + pt('一键迁移 Docker 目录') + '</h4>\
            <div class="form-inline">\
                <input type="text" id="new_docker_dir" class="bt-input-text mr5" placeholder="' + pt('请输入新的Docker目录路径，如 /www/docker') + '" style="width:300px;">\
                <button onclick="dockerMigrate()" class="btn btn-success btn-sm" type="button">' + pt('开始迁移') + '</button>\
            </div>\
            <ul class="help-info-text c7 mtb15">\
                <li>' + pt('迁移过程需要停止Docker服务，可能会导致容器短暂不可用。') + '</li>\
                <li>' + pt('请确保新路径所在的分区有足够的可用空间。') + '</li>\
                <li style="color: red;"><span class="glyphicon glyphicon-exclamation-sign" style="margin-right: 5px;"></span>' + pt('迁移成功后，原目录不会被自动删除，请确认服务正常后再手动清理原目录。') + '</li>\
            </ul>\
            <div style="margin-top: 10px; font-size: 13px; color: #666;">\
                <span class="glyphicon glyphicon-info-sign" style="margin-right: 5px;"></span>\
                ' + pt('Docker 默认安装路径为') + ' <a href="javascript:openPath(\'/var/lib/docker/\');" class="btlink">/var/lib/docker/</a>\
            </div>\
        </div>\
    </div>';
    $(".soft-man-con").html(con);
    dockerDirRender();
}

function dockerDirRender() {
    var loadT = layer.msg(pt('正在获取数据...'), { icon: 16, time: 0, shade: 0.3 });
    api.post('get_docker_dir_info', '', {}, function(rdata) {
        layer.close(loadT);
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        if (rdata.status) {
            var d = rdata.data;
            var tbody = '<tr>\
                <td>' + pt('Docker根目录') + '</td>\
                <td>' + dockerEsc(d.docker_root) + '</td>\
                <td>' + pt('总览') + '</td>\
                <td>-</td>\
            </tr>\
            <tr>\
                <td>' + pt('容器存储目录') + '</td>\
                <td>' + dockerEsc(d.docker_root) + '/containers</td>\
                <td>' + dockerEsc(d.container_size) + '</td>\
                <td>-</td>\
            </tr>\
            <tr>\
                <td>' + pt('镜像存储目录') + '</td>\
                <td>' + dockerEsc(d.docker_root) + '/image</td>\
                <td>' + dockerEsc(d.image_size) + '</td>\
                <td>-</td>\
            </tr>';
            $("#docker_dir_list").html(tbody);
        } else {
            layer.msg(rdata.msg, { icon: 2 });
        }
    });
}

function dockerMigrate() {
    var new_path = $("#new_docker_dir").val();
    if (!new_path) {
        layer.msg(pt('请输入新路径'), { icon: 2 });
        return;
    }
    
    var checkT = layer.msg(pt('正在校验目标分区可用空间，请稍候...'), { icon: 16, time: 0, shade: 0.3 });
    api.post('check_docker_migrate_space', '', { new_path: new_path }, function(rdata) {
        layer.close(checkT);
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        if (!rdata.status) {
            layer.msg(rdata.msg, { icon: 2, time: 5000 });
            return;
        }
        
        var req = rdata.data.required;
        var avail = rdata.data.available;
        var msg = pt('当前Docker占用总空间为') + ' <b>' + req + '</b>' + pt('，目标目录可用空间为') + ' <b>' + avail + '</b>。<br><br>' + pt('迁移过程会停止 Docker 服务，并且可能需要较长时间（取决于数据量大小），确认要开始迁移到') + ' ' + new_path + ' ' + pt('吗？');
        
        safeMessage(pt('确认迁移 Docker 目录'), msg, function() {
            var loadT = layer.msg(pt('正在迁移数据，这可能需要很长时间，请勿刷新页面...'), { icon: 16, time: 0, shade: 0.3 });
            api.post('migrate_docker_dir', '', { new_path: new_path }, function(rdata2) {
                layer.close(loadT);
                var rdata2 = JSON.parse(rdata2.data);
                showMsg(rdata2.msg, function() {
                    if (rdata2.status) {
                        dockerDirRender();
                    }
                }, { icon: rdata2.status ? 1 : 2, time: 3000 });
            });
        });
    });
}
