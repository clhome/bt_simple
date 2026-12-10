//获取负载
function getLoad(data) {
    setCookie('one', data.one);
    setCookie('five', data.five);
    setCookie('fifteen', data.fifteen);
    var transformLeft, transformRight, LoadColor, Average, Occupy, AverageText, conterError = '';
    var index = $("#LoadList");
    if (Average == undefined) Average = data.one;
    setCookie('conterError', conterError);
    Occupy = Math.round((Average / data.max) * 100);
    if (Occupy > 100) Occupy = 100;
    if (Occupy <= 30) {
        LoadColor = '#20a53a';
        AverageText = (window.lan && lan.index && lan.index.load_smooth) || t('index.load_smooth', '运行流畅');
    } else if (Occupy <= 70) {
        LoadColor = '#6ea520';
        AverageText = (window.lan && lan.index && lan.index.load_normal) || t('index.load_normal', '运行正常');
    } else if (Occupy <= 90) {
        LoadColor = '#ff9900';
        AverageText = (window.lan && lan.index && lan.index.load_slow) || t('index.load_slow', '运行缓慢');
    } else {
        LoadColor = '#dd2f00';
        AverageText = (window.lan && lan.index && lan.index.load_block) || t('index.load_block', '运行堵塞');
    }
    index.find('.circle').css("background", LoadColor);
    index.find('.mask').css({ "color": LoadColor });
    $("#LoadList .mask").html("<span id='Load'></span>%");
    $('#Load').html(Occupy);
    $('#LoadState').html('<span>' + AverageText + '</span>');
    setImg();
}

$('#LoadList .circle').on('click', function() {
    // 负载环形图点击不再触发额外请求（系统状态已由 index.getData 统一轮询）
});

$('#LoadList .mask').on('mouseenter', function() {
    var one, five, fifteen;
    var that = this;
    one = getCookie('one');
    five = getCookie('five');
    fifteen = getCookie('fifteen');
    var load1 = (window.lan && lan.index && lan.index.load_1min) || t('index.load_1min', '最近1分钟平均负载：');
    var load5 = (window.lan && lan.index && lan.index.load_5min) || t('index.load_5min', '最近5分钟平均负载：');
    var load15 = (window.lan && lan.index && lan.index.load_15min) || t('index.load_15min', '最近15分钟平均负载：');
    var text = load1 + one + '</br>' +
               load5 + five + '</br>' +
               load15 + fifteen;
    layer.tips(text, that, { time: 0, tips: [1, '#999'] });
}).on('mouseleave', function() {
    layer.closeAll('tips');
});


function showCpuTips(rdata){
    $('#cpuChart .mask').off().on('mouseenter', function() {
        var cpuText = '';
        if (rdata.cpu[2].length == 1){
            var cpuUse = parseFloat(rdata.cpu[2][0] == 0 ? 0 : rdata.cpu[2][0]).toFixed(1);
            cpuText += 'CPU-1：' + cpuUse + '%';
        } else {
            for (var i = 1; i < rdata.cpu[2].length + 1; i++) {
                var cpuUse = parseFloat(rdata.cpu[2][i - 1] == 0 ? 0 : rdata.cpu[2][i - 1]).toFixed(1);
                if (i % 2 != 0) {
                    cpuText += 'CPU-' + i + '：' + cpuUse + '%&nbsp;|&nbsp;';
                } else {
                    cpuText += 'CPU-' + i + '：' + cpuUse + '%';
                    cpuText += '\n';
                }
            } 
        }
        var cpuPhysical = (window.lan && lan.index && lan.index.cpu_physical) || t('index.cpu_physical', '个物理CPU，');
        var cpuCore = (window.lan && lan.index && lan.index.cpu_core) || t('index.cpu_core', '个物理核心，');
        var cpuLogical = (window.lan && lan.index && lan.index.cpu_logical) || t('index.cpu_logical', '个逻辑核心</br>');
        layer.tips(rdata.cpu[3] + "</br>" + rdata.cpu[5] + cpuPhysical + (rdata.cpu[4]) + cpuCore + rdata.cpu[1] + cpuLogical + cpuText, this, { time: 0, tips: [1, '#999'] });
    }).on('mouseleave', function() {
        layer.closeAll('tips');
    });
}


function rocket(sum, m) {
    var n = sum - m;
    $(".mem-release").find(".mask span").text(n);
}

//释放内存
function reMemory() {
    setTimeout(function() {
        var $mask = $(".mem-release").find('.mask');
        // 记住加载前的真实百分比：失败时必须还原，否则「正在释放」会永久卡住
        var maskHtml = $mask.html();
        // 失败态统一出口：HTTP 失败（500/路由缺失返回 HTML → jQuery 解析失败）
        // 与业务失败（status:false，不带 memTotal/memRealUsed）都必须走这里，
        // 否则遮罩卡死、百分比算出 NaN。文案复用已有键，不新增语言包键。
        var restoreMask = function () {
            $mask.html(maskHtml).removeAttr('style');
            $(".mem-release").removeClass("mem-action");
            $(".mem-release").find(".mem-re-min").show();
            layer.msg(t('index.fail', '失败'), { icon: 2, time: 3000 });
        };
        $mask.css({ 'color': '#20a53a', 'font-size': '14px' }).html('<span style="display:none">1</span>' + lan.index.memre_ok_0 + ' <img src="/static/img/ings.gif">');
        $.post('/system/rememory', '', function(rdata) {
            if (!rdata || rdata.status === false || rdata.memTotal === undefined) {
                restoreMask();
                return;
            }
            var percent = getPercent(rdata.memRealUsed, rdata.memTotal);
            // rememory 接口返回 MB，转回字节后按统一格式（1.2G / 7.8G）展示
            var memText = formatMemPair(rdata.memRealUsed * 1024 * 1024, rdata.memTotal * 1024 * 1024);
            percent = Math.round(percent);
            $(".mem-release").find('.mask').css({ 'color': '#20a53a', 'font-size': '14px' }).html("<span style='display:none'>" + percent + "</span>" + lan.index.memre_ok);
            setCookie("mem-before", memText);
            var memNull = Math.round(getCookie("memRealUsed") - rdata.memRealUsed);
            setTimeout(function() {
                if (memNull > 0) {
                    $(".mem-release").find('.mask').css({ 'color': '#20a53a', 'font-size': '14px', 'line-height': '22px', 'padding-top': '22px' }).html("<span style='display:none'>" + percent + "</span>" + lan.index.memre_ok_1 + "<br>" + memNull + "MB");
                } else {
                    $(".mem-release").find('.mask').css({ 'color': '#20a53a', 'font-size': '14px' }).html("<span style='display:none'>" + percent + "</span>" + lan.index.memre_ok_2);
                }
                $(".mem-release").removeClass("mem-action");
                $("#memory").text(memText);
                setCookie("memRealUsed", rdata.memRealUsed);
            }, 1000);
            setTimeout(function() {
                $(".mem-release").find('.mask').removeAttr("style").html("<span>" + percent + "</span>%");
                $(".mem-release").find(".mem-re-min").show();
            }, 2000)
        },'json').fail(restoreMask);
    }, 2000);
}

function getPercent(num, total) {
    num = parseFloat(num);
    total = parseFloat(total);
    if (isNaN(num) || isNaN(total)) {
        return "-";
    }
    return total <= 0 ? "0%" : (Math.round(num / total * 10000) / 100.00);
}

// ==========================================================================
// 磁盘分区环形图：骨架屏秒开 + 本地二级缓存 + 实时数据原子替换
// 数据未返回前先渲染环形框架（与负载/CPU/内存一致），杜绝“磁盘最后才出现”
// ==========================================================================
var DISK_CACHE_KEY = 'index_disk_cache';

// 构建单个磁盘分区环形图 HTML（骨架/缓存/实时三态共用，确保样式绝对一致）
function buildDiskBoxHtml(item) {
    var percent = parseInt(String(item.size[3]).replace('%', ''), 10);
    if (isNaN(percent)) percent = 0;
    var LoadColor = setcolor(percent, false, 75, 90, 95);
    var mask = '';

    //判断inode信息是否存在
    if (typeof (item['inodes']) !== 'undefined' && item['inodes']) {
        var inodeTitle = (window.lan && lan.index && lan.index.inode_info) || t('index.inode_info', 'Inode信息');
        var totalText = (window.lan && lan.index && lan.index.total) || t('index.total', '总数：');
        var usedText = (window.lan && lan.index && lan.index.used) || t('index.used', '已使用：');
        var availText = (window.lan && lan.index && lan.index.available) || t('index.available', '可用：');
        var usageText = (window.lan && lan.index && lan.index.inode_usage) || t('index.inode_usage', 'Inode使用率：');

        var inodeData = inodeTitle + '<br>' +
            totalText + item.inodes[0] + '<br>' +
            usedText + item.inodes[1] + '<br>' +
            availText + item.inodes[2] + '<br>' +
            usageText + item.inodes[3];
        mask = '<div class="mask" style="color:' + LoadColor + '" data="' + inodeData + '"><span>' + percent + '</span>%</div>';
    } else {
        mask = '<div class="mask" style="color:' + LoadColor + '"><span>' + percent + '</span>%</div>';
    }

    return '<li class="col-xs-6 col-sm-3 col-md-3 col-lg-2 mtb20 circle-box text-center diskbox">' +
        '<h3 class="c5 f15">' + item.path + '</h3>' +
        '<div class="circle" style="background:' + LoadColor + '">' +
        '<div class="pie_left">' +
        '<div class="left"></div>' +
        '</div>' +
        '<div class="pie_right">' +
        '<div class="right"></div>' +
        '</div>' + mask + '</div>' +
        '<h4 class="c5 f15">' + item.size[1] + ' / ' + item.size[0] + '</h4>' +
        '</li>';
}

// 骨架屏：磁盘数据返回前先绘制空环形框架，杜绝空窗期与后续布局跳动
function renderDiskSkeleton(count) {
    var $list = $("#systemInfoList");
    if (!$list.length) return;
    $list.find('.diskbox').remove();
    count = parseInt(count, 10) > 0 ? parseInt(count, 10) : 1;
    var html = '';
    for (var i = 0; i < count; i++) {
        html += '<li class="col-xs-6 col-sm-3 col-md-3 col-lg-2 mtb20 circle-box text-center diskbox disk-skeleton">' +
            '<h3 class="c5 f15"><span class="disk-sk-bar"></span></h3>' +
            '<div class="circle" style="background:#e9edf2">' +
            '<div class="pie_left">' +
            '<div class="left"></div>' +
            '</div>' +
            '<div class="pie_right">' +
            '<div class="right"></div>' +
            '</div>' +
            '<div class="mask"><span class="disk-sk-pct">···</span></div>' +
            '</div>' +
            '<h4 class="c5 f15"><span class="disk-sk-bar disk-sk-bar-sm"></span></h4>' +
            '</li>';
    }
    $list.append(html);
}

// 本地缓存秒开：刷新页面先用上次分区数据绘制，接口返回后再无闪烁刷新
function renderDiskFromCache() {
    var cached = null;
    try {
        cached = JSON.parse(localStorage.getItem(DISK_CACHE_KEY) || 'null');
    } catch (e) {
        cached = null;
    }
    if (!cached || !cached.length) return false;
    var html = '';
    for (var i = 0; i < cached.length; i++) {
        var item = cached[i];
        if (!item || !item.path || !item.size || item.size.length < 4) continue;
        html += buildDiskBoxHtml(item);
    }
    if (!html) return false;
    $("#systemInfoList").find('.diskbox').remove();
    $("#systemInfoList").append(html);
    setImg();
    return true;
}

// 磁盘数据统一渲染入口：先移除骨架/旧数据，再原子追加，避免重复与抖动
function renderDiskList(list, persist) {
    if (!list || !list.length) return;
    var html = '';
    for (var i = 0; i < list.length; i++) {
        html += buildDiskBoxHtml(list[i]);
    }
    $("#systemInfoList").find('.diskbox').remove();
    $("#systemInfoList").append(html);
    if (persist) {
        try {
            localStorage.setItem(DISK_CACHE_KEY, JSON.stringify(list));
        } catch (e) {}
    }
    setImg();
}

// 0ms 启动占位：优先本地缓存，无缓存则渲染骨架屏
function initDiskPlaceholder() {
    if (renderDiskFromCache()) return;
    renderDiskSkeleton(1);
}

function getDiskInfo() {
    $.get('/system/disk_info', function(rdata) {
        var diskList = rdata && rdata.data;
        if (!diskList || !diskList.length) return;
        for (var i = 0; i < diskList.length; i++) {
            if (typeof (diskList[i]['inodes']) !== 'undefined' && diskList[i]['inodes']) {
                var ipre = parseInt(String(diskList[i].inodes[3]).replace('%', ''), 10);
                if (ipre > 95) {
                    var partText = (window.lan && lan.index && lan.index.partition) || t('index.partition', '分区[');
                    var exceedText = (window.lan && lan.index && lan.index.inode_usage_exceed) || t('index.inode_usage_exceed', '当前Inode使用率超过');
                    var reachText = (window.lan && lan.index && lan.index.when_the_usage_reaches) || t('index.when_the_usage_reaches', '%，当使用率满100%时将无法在此分区创建文件，请及时清理!');
                    var cleanText = (window.lan && lan.index && lan.index.clean_up_trash) || t('index.clean_up_trash', '[清理垃圾]');
                    $("#messageError").show();
                    $("#messageError").append('<p><span class="glyphicon glyphicon-alert" style="color: #ff4040; margin-right: 10px;"></span>' + partText + diskList[i].path + '] ' + exceedText + ' ' + ipre + reachText + '<a class="btlink" href="javascript:clearSystem();">' + cleanText + '</a></p>');
                }
            }

            if (diskList[i].path == '/' || diskList[i].path == '/www') {
                if (String(diskList[i].size[2]).indexOf('M') != -1) {
                    var cleanText2 = (window.lan && lan.index && lan.index.clean_up_trash) || t('index.clean_up_trash', '[清理垃圾]');
                    var diskMsg = (window.lan && typeof window.lan.get === 'function' ? lan.get('diskinfo_span_1', [diskList[i].path]) : '磁盘分区[' + diskList[i].path + ']的可用容量小于1GB，这可能会导致MySQL自动停止，面板无法访问等问题，请及时清理！');
                    $("#messageError").show();
                    $("#messageError").append('<p><span class="glyphicon glyphicon-alert" style="color: #ff4040; margin-right: 10px;"></span> ' + diskMsg + '<a class="btlink" href="javascript:clearSystem();">' + cleanText2 + '</a></p>');
                }
            }
        }

        renderDiskList(diskList, true);
    },'json');
}

//清理垃圾
function clearSystem() {
    var cleanMsg = (window.lan && lan.index && lan.index.cleaning_up_system_junk) || t('index.cleaning_up_system_junk', '正在清理系统垃圾');
    var loadT = layer.msg(cleanMsg + ' <img src="/static/img/ing.gif">', { icon: 16, time: 0, shade: [0.3, "#000"] });
    $.get('/system?action=ClearSystem', function(rdata) {
        layer.close(loadT);
        var doneMsg1 = (window.lan && lan.index && lan.index.cleanup_complete_total_of) || t('index.cleanup_complete_total_of', '清理完成,共清理[');
        var doneMsg2 = (window.lan && lan.index && lan.index.files_release) || t('index.files_release', ']个文件,释放[');
        var doneMsg3 = (window.lan && lan.index && lan.index.disk_space) || t('index.disk_space', ']磁盘空间!');
        layer.msg(doneMsg1 + rdata[0] + doneMsg2 + toSize(rdata[1]) + doneMsg3, { icon: 1 });
    });
}

// 内存容量成对格式化：统一按总量单位换算，保留 1 位小数四舍五入，如 1.2G / 7.8G
function formatMemPair(usedBytes, totalBytes) {
    var units = ['B', 'K', 'M', 'G', 'T', 'P'];
    var step = 1024;
    var used = parseFloat(usedBytes);
    var total = parseFloat(totalBytes);
    if (isNaN(used)) used = 0;
    if (isNaN(total)) total = 0;
    var idx = 0;
    while (total >= step && idx < units.length - 1) {
        total /= step;
        used /= step;
        idx++;
    }
    return used.toFixed(1) + units[idx] + ' / ' + total.toFixed(1) + units[idx];
}

function setMemImg(info){

    var mem_txt = formatMemPair(info.memRealUsed, info.memTotal);
    setCookie("mem-before", mem_txt);
    $("#memory").html(mem_txt);

    var memPre = Math.floor(info.memRealUsed / (info.memTotal / 100));
    $("#left").html(memPre);
    setcolor(memPre, "#left", 75, 90, 95);

    var memFree = info.memTotal - info.memRealUsed;
    if (memFree/(1024*1024) < 64) {
        var warnText = (window.lan && lan.index && lan.index.mem_warning) || t('index.mem_warning', '当前可用物理内存小于64M，这可能导致MySQL自动停止，站点502等错误，请尝试释放内存！');
        $("#messageError").show();
        $("#messageError").append('<p><span class="glyphicon glyphicon-alert" style="color: #ff4040; margin-right: 10px;">' + warnText + '</span></p>');
    }
}

function setSystemInfo(system_str) {
    $("#info").html(system_str);
    var _system = system_str;
    $(".ico-system").removeClass("ico-windows ico-centos ico-ubuntu ico-debian ico-fedora ico-mac ico-linux");
    if(_system.indexOf("Windows") != -1){
        $(".ico-system").addClass("ico-windows");
    } else if(_system.indexOf("CentOS") != -1) {
        $(".ico-system").addClass("ico-centos");
    } else if(_system.indexOf("Ubuntu") != -1) {
        $(".ico-system").addClass("ico-ubuntu");
    } else if(_system.indexOf("Debian") != -1) {
        $(".ico-system").addClass("ico-debian");
    } else if(_system.indexOf("Fedora") != -1) {
        $(".ico-system").addClass("ico-fedora");
    } else if(_system.indexOf("Mac") != -1){
        $(".ico-system").addClass("ico-mac");
    } else {
        $(".ico-system").addClass("ico-linux");
    }
}

$(document).ready(function() {
    var cachedSystem = localStorage.getItem('cached_system_info');
    if (cachedSystem) {
        setSystemInfo(cachedSystem);
    }
});

function getInfo() {
    $.get("/system/system_total", function(info) {
        window.server_system_info = info;
        setMemImg(info);

        setSystemInfo(info.system);
        localStorage.setItem('cached_system_info', info.system);
        if (info.boot_time) {
            var prefix = t('index.running_prefix', '已运行: ');
            var timeStr = t('public.SYS_BOOT_TIME', [info.boot_time.days, info.boot_time.hours, info.boot_time.min]);
            $("#running").html(prefix + timeStr);
        } else {
            $("#running").html(info.time);
        }
        var coreText = (window.lan && lan.index && lan.index.core) || t('index.core', '核心');
        $("#core").html(info.cpuNum + ' ' + coreText);
        $("#state").html(parseFloat(info.cpuRealUsed).toFixed(1));
        setcolor(info.cpuRealUsed, "#state", 30, 70, 90);
       

        // if (info.isuser > 0) {
        //     $("#messageError").show();
        //     $("#messageError").append('<p><span class="glyphicon glyphicon-alert" style="color: #ff4040; margin-right: 10px;"></span>' + (lan && lan.index && lan.index.user_warning) + '<span class="c7 mr5" title="此安全问题不可忽略，请尽快处理" style="cursor:no-drop"> [不可忽略]</span><a class="btlink" href="javascript:setUserName();"> [立即修改]</a></p>')
        // }
        setImg();
    },'json');
}


function getGpuInfo() {
    if (window._yfNoGpu) {
        return;
    }
    $.get('/system/get_gpu_info', function(res) {
        if (!res.status || !res.data || res.data.length === 0) {
            window._yfNoGpu = true;
            $("#gpuChart").hide();
            return;
        }
        var info = res.data[0]; // 获取第一张显卡的数据
        if (info) {
            $("#gpuChart").show();
            var gpuUse = parseFloat(info.gpu_util || 0).toFixed(1);
            var memUse = parseFloat(info.mem_util || 0).toFixed(1);
            $("#gpu_state").html(gpuUse);
            setcolor(gpuUse, "#gpu_state", 30, 70, 90);
            
            var memText = info.mem_used + 'M / ' + info.mem_total + 'M';
            $("#gpu_mem").html(memText);
            
            var modelLabel = (window.lan && lan.index && lan.index.gpu_model) || t('index.gpu_model', '型号: ');
            var tempLabel = (window.lan && lan.index && lan.index.gpu_temp) || t('index.gpu_temp', '显卡温度: ');
            var memUsageLabel = (window.lan && lan.index && lan.index.gpu_mem_usage) || t('index.gpu_mem_usage', '显存使用率: ');
            var tips = modelLabel + info.name + "<br>" + tempLabel + (info.temperature || '-') + "°C<br>" + memUsageLabel + memUse + "%";
            $('#gpuChart .mask').off('mouseenter').on('mouseenter', function() {
                layer.tips(tips, this, { time: 0, tips: [1, '#999'] });
            }).on('mouseleave', function() {
                layer.closeAll('tips');
            });
        }
    }, 'json').fail(function() {
        window._yfNoGpu = true;
        $("#gpuChart").hide();
    });
}


function setcolor(pre, s, s1, s2, s3) {
    var LoadColor;
    if (pre <= s1) {
        LoadColor = '#20a53a';
    } else if (pre <= s2) {
        LoadColor = '#6ea520';
    } else if (pre <= s3) {
        LoadColor = '#ff9900';
    } else {
        LoadColor = '#dd2f00';
    }
    if (s == false) {
        return LoadColor;
    }
    var co = $(s).parent('.mask');
    co.css("color", LoadColor);
    co.parent('.circle').css("background", LoadColor);
}


var setImgTimer = null;
function setImg() {
    if (setImgTimer) clearTimeout(setImgTimer);
    setImgTimer = setTimeout(function() {
        $('.circle').each(function(index, el) {
            // 骨架屏/加载中占位（如 ···、...）不是数字，按 0% 保持灰色空环，避免无效 transform
            var val = parseFloat($(this).find('span').first().text());
            var num = isNaN(val) ? 0 : val * 3.6;
            if (num <= 180) {
                $(this).find('.left').css('transform', "rotate(0deg)");
                $(this).find('.right').css('transform', "rotate(" + num + "deg)");
            } else {
                $(this).find('.right').css('transform', "rotate(180deg)");
                $(this).find('.left').css('transform', "rotate(" + (num - 180) + "deg)");
            };
        });

        $('.diskbox .mask[data]').off().on('mouseenter', function() {
            layer.closeAll('tips');
            var that = this;
            var conterError = $(this).attr("data");
            layer.tips(conterError, that, { time: 0, tips: [1, '#999'] });
        }).on('mouseleave', function() {
            layer.closeAll('tips');
        });
    }, 100);
}

// 检查更新
setTimeout(function() {
    $.get('/system/update_server?type=check', function(rdata) {
        if (rdata.status == false) return;
        if (rdata.data != undefined) {
            var updateText = (window.lan && lan.index && lan.index.update) || t('index.update', '更新');
            $("#toUpdate").html('<a class="btlink" href="javascript:updateMsg();">' + updateText + '</a>');
            $('#toUpdate a').html(updateText + '<i style="display: inline-block; color: red; font-size: 40px;position: absolute;top: -35px; font-style: normal; right: -8px;">.</i>');
            $('#toUpdate a').css("position","relative");
            return;
        }
    },'json').fail(function() {
    });
}, 3000);


//检查更新
function checkUpdate() {
    var loadMsg = (window.lan && lan.index && lan.index.retrieving_updates_please_wait) || (typeof t === 'function' ? t('index.retrieving_updates_please_wait', '正在获取更新信息，请稍候...') : '正在获取更新信息，请稍候...');
    var loadT = layer.msg(loadMsg, { icon: 16, time: 0, shade: [0.3, '#000'] });
    $.get('/system/update_server?type=check', function(rdata) {
        layer.close(loadT);

        if (rdata.data == 'download'){
            updateStatus();return;
        }

        if (rdata.status === false) {
            var closeText = (window.lan && lan.public && lan.public.close) || (typeof t === 'function' ? t('public.close', '关闭') : '关闭');
            var infoTitle = (window.lan && lan.public && lan.public.info) || (typeof t === 'function' ? t('public.info', '信息') : '信息');
            layer.alert(rdata.msg, { title: infoTitle, icon: 1, closeBtn: 1, btn: [closeText] });
            return;
        }
        layer.msg(rdata.msg, { icon: 1 });
        if (rdata.data != undefined) updateMsg();
    },'json');
}

function updateMsg(){
    var loadT = layer.msg('正在获取更新信息，请稍候...', { icon: 16, time: 0, shade: [0.3, '#000'] });
    $.get('/system/update_server?type=info',function(rdata){
        if (rdata.data == 'download'){
            layer.close(loadT);
            updateStatus();return;
        }
        var v = rdata.data.version;
        var isTest = (v.split('.').length > 3);
        var tagHtml = isTest ? 
            '<span style="background-color: #f0ad4e; color: #fff; padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; line-height: 1.4; display: inline-block; margin-right: 8px;">测试版本</span>' : 
            '<span style="background-color: #20a53a; color: #fff; padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; line-height: 1.4; display: inline-block; margin-right: 8px;">正式版本</span>';
        var titleHtml = '<div style="display: flex; align-items: center; height: 100%;">' + tagHtml + '<span style="font-size: 14px; font-weight: bold; color: #333;">版本更新 [' + v + ']</span></div>';

        var parseContent = function() {
            try {
                return marked.parse(rdata.data.content);
            } catch(e) {
                return rdata.data.content.replace(/\n/g, '<br/>');
            }
        };

        var showIt = function(htmlContent) {
            layer.close(loadT);
            showUpdateUI(v, titleHtml, htmlContent, rdata.data.speed_name);
        };

        if (typeof marked !== 'undefined') {
            showIt(parseContent());
        } else {
            loadScript(staticUrl('/static/js/marked.min.js')).then(function() {
                showIt(parseContent());
            }).catch(function() {
                layer.close(loadT);
                showUpdateUI(v, titleHtml, rdata.data.content.replace(/\n/g, '<br/>'), rdata.data.speed_name);
            });
        }
    },'json').fail(function() {
        layer.close(loadT);
        layer.msg('获取更新数据失败，请检查网络后重试！', {icon: 2});
    });
}

function showUpdateUI(version, title, content, speedName) {
    layer.open({
        type: 1,
        title: title,
        area: '650px',
        shadeClose: false,
        closeBtn: 1,
        content: '<style>'
                + '  .update-markdown-wrapper .markdown-body ul, .update-markdown-wrapper .markdown-body ol {'
                + '      padding-left: 1.2em !important;'
                + '      margin-bottom: 12px;'
                + '  }'
                + '  .update-markdown-wrapper .markdown-body li {'
                + '      margin-top: 6px;'
                + '  }'
                + '  .update-markdown-wrapper .markdown-body p {'
                + '      margin-bottom: 12px;'
                + '  }'
                + '  .update-markdown-wrapper .markdown-body h3, .update-markdown-wrapper .markdown-body h4 {'
                + '      margin-top: 16px;'
                + '      margin-bottom: 12px;'
                + '  }'
                + '</style>'
                + '<div class="setchmod bt-form pd20 pb70 update-markdown-wrapper" style="background: #fcfcfc;">'
                + (content ? '<div class="markdown-body" style="padding: 15px 20px; line-height: 1.6; max-height: 400px; overflow-y: auto; margin-bottom: 20px; background: rgba(255, 255, 255, 0.8); border-radius: 8px; backdrop-filter: blur(10px); box-shadow: 0 4px 15px rgba(0, 0, 0, 0.03); border: 1px solid rgba(0,0,0,0.03);">' + content + '</div>' : '')
                + '<div class="update-progress-group" style="padding: 15px 20px; background: #fff; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.02); border: 1px solid rgba(0,0,0,0.04);">'
                + '    <div style="margin-bottom: 12px;">'
                + '        <div style="display:flex; justify-content: space-between; margin-bottom: 6px;"><span class="f12" style="color:#555; font-weight:500;">1. 下载并解压更新包<span id="download-tip-bracket" style="color: #20a53a; font-size: 11px; margin-left: 5px;">（请耐心等待，预计时间5分钟，具体根据您的网络情况而定）</span></span><span id="download-percent" class="f12" style="color:#20a53a; font-weight:600;">0%</span></div>'
                + '        <div style="height: 6px; background: #f0f2f5; border-radius: 6px; overflow: hidden; box-shadow: inset 0 1px 2px rgba(0,0,0,0.02);"><div id="download-bar" class="bt-progress-bar" style="width: 0%; height: 100%; position: relative; background: linear-gradient(90deg, #42d392, #20a53a); border-radius: 6px; transition: width 0.4s ease, background 0.4s ease;"></div></div>'
                + '    </div>'
                + '    <div style="margin-bottom: 12px;">'
                + '        <div style="display:flex; justify-content: space-between; margin-bottom: 6px;"><span class="f12" style="color:#555; font-weight:500;">2. 备份系统核心文件</span><span id="backup-percent" class="f12" style="color:#20a53a; font-weight:600;">0%</span></div>'
                + '        <div style="height: 6px; background: #f0f2f5; border-radius: 6px; overflow: hidden; box-shadow: inset 0 1px 2px rgba(0,0,0,0.02);"><div id="backup-bar" class="bt-progress-bar" style="width: 0%; height: 100%; position: relative; background: linear-gradient(90deg, #42d392, #20a53a); border-radius: 6px; transition: width 0.4s ease, background 0.4s ease;"></div></div>'
                + '    </div>'
                + '    <div style="margin-bottom: 4px;">'
                + '        <div style="display:flex;flex-wrap:wrap; justify-content: space-between; margin-bottom: 6px;"><span class="f12" style="color:#555; font-weight:500;">3. 安装更新并重启服务</span><span id="install-percent" class="f12" style="color:#20a53a; font-weight:600;">0%</span></div>'
                + '        <div style="height: 6px; background: #f0f2f5; border-radius: 6px; overflow: hidden; box-shadow: inset 0 1px 2px rgba(0,0,0,0.02);"><div id="install-bar" class="bt-progress-bar" style="width: 0%; height: 100%; position: relative; background: linear-gradient(90deg, #42d392, #20a53a); border-radius: 6px; transition: width 0.4s ease, background 0.4s ease;"></div></div>'
                + '    </div>'
                + '</div>'
                + '<div class="bt-form-submit-btn" style="margin-top: 20px;">'
                + '<button type="button" class="btn btn-danger btn-sm btn-title" style="border-radius:6px; padding: 6px 18px; font-weight: 500; transition: all 0.2s;" onclick="layer.closeAll()">取消</button>'
                + '<button type="button" id="start-update-btn" class="btn btn-success btn-sm btn-title" style="border-radius:6px; padding: 6px 18px; margin-left: 10px; font-weight: 500; background-color: #20a53a; border-color: #20a53a; transition: all 0.2s;" onclick="executeSteps(\''+version+'\')" >开始执行</button>'
                + '<button type="button" id="hard-refresh-btn" class="btn btn-default btn-sm btn-title" style="display:none; border-radius:6px; padding: 6px 18px; margin-left: 10px;" onclick="location.href=location.pathname+\'?t=\'+new Date().getTime()" >强制刷新</button>'
                + '</div>'
                + '</div>',
        success: function() {
            var bracket = $("#download-tip-bracket");
            bracket.text("（请耐心等待，预计时间5分钟，具体根据您的网络情况而定）");
        }
    });
}

function executeSteps(version) {
    $("#start-update-btn").attr("disabled", true).addClass("disabled").text("正在处理...");
    $(".layui-layer-close").hide(); // 过程中禁止手动关闭
    
    updateStep('download', version, '#download-bar', '#download-percent', function() {
        updateStep('backup', version, '#backup-bar', '#backup-percent', function() {
            updateStep('install', version, '#install-bar', '#install-percent', function() {
                $("#start-update-btn").hide();
                $("#hard-refresh-btn").show().removeClass("btn-default").addClass("btn-success");
                $(".layui-layer-close").show();
                layer.msg("操作成功完成！请点击强制刷新。", {icon: 1, time: 5000});
            });
        });
    });
}

function hardRefreshWithCountdown() {
    var count = 10;
    var msgBox = layer.msg('服务正在重启中，请等待... <span id="restart-countdown">' + count + '</span> 秒', { icon: 16, time: 0, shade: [0.3, '#000'] });
    var timer = setInterval(function() {
        count--;
        if (count <= 0) {
            clearInterval(timer);
            layer.close(msgBox);
            window.location.href = window.location.pathname + '?t=' + new Date().getTime();
        } else {
            $('#restart-countdown').text(count);
        }
    }, 1000);
}

function updateStep(step, version, barId, textId, callback) {
    $(textId).text("处理中...");
    var intervalId = null;

    if (step == 'download') {
        $(barId).css("width", "0%");
        var startTime = new Date().getTime();
        var tenMinutes = 10 * 60 * 1000;
        var twentyMinutes = 20 * 60 * 1000;
        
        var bracket = $("#download-tip-bracket");
        var nodeName = "获取中...";
        
        bracket.text("（当前下载节点：" + nodeName + "，当前下载速度为0.00 mbps）");
        setTimeout(function() {
            $.get('/system/update_server?type=info', function(rdata) {
                if (rdata && rdata.data && rdata.data.speed_name) {
                    if (rdata.data.speed_name === 'Direct') {
                        nodeName = 'github.com';
                    } else {
                        nodeName = rdata.data.speed_name;
                    }
                } else {
                    nodeName = 'github.com';
                }
            }, 'json');
        }, 500);
        
        intervalId = setInterval(function() {
            var now = new Date().getTime();
            var elapsed = now - startTime;
            
            // 请求全局网速更新面板UI
            $.get('/system/network', function(netData) {
                if (netData && netData.network && netData.network.ALL && netData.network.ALL.down) {
                    var speed = (netData.network.ALL.down / 1048576).toFixed(2);
                    bracket.text("（当前下载节点：" + nodeName + "，当前下载速度为" + speed + " mbps）");
                }
            }, 'json');
            
            if (elapsed >= twentyMinutes) {
                clearInterval(intervalId);
                $(textId).text("超时").css("color", "#ff4d4f");
                $(barId).css("background", "#ff4d4f");
                layer.alert("您当前的网络状态欠佳，请稍后再试", {icon: 2, title: '下载超时'}, function(index){
                    layer.close(index);
                    location.reload();
                });
                return;
            }
            
            var progress = 0;
            if (elapsed < tenMinutes) {
                progress = (elapsed / tenMinutes) * 95;
            } else {
                progress = 95;
            }
            $(barId).css("width", progress.toFixed(2) + "%");
            $(textId).text(Math.floor(progress) + "%");
        }, 1000);
    } else {
        $(barId).css("width", "40%");
    }
    
    $.get('/system/update_server?type=update&version=' + version + '&step=' + step, function(rdata) {
        if (intervalId) clearInterval(intervalId);
        if (rdata.status) {
            $(barId).css("width", "100%");
            $(textId).text("已完成").css("color", "#20a53a");
            if (callback) callback();
        } else {
            $(textId).text("失败").css("color", "#ff4d4f");
            $(barId).css("background", "#ff4d4f");
            layer.msg(rdata.msg, {icon: 2});
            $("#start-update-btn").attr("disabled", false).removeClass("disabled").text("重试");
            $(".layui-layer-close").show();
        }
    }, 'json').fail(function() {
        if (intervalId) clearInterval(intervalId);
        $(textId).text("连接失败").css("color", "#ff4d4f");
        $(barId).css("background", "#ff4d4f");
        layer.msg("与服务器连接断开，升级结果未知。请刷新页面确认版本，勿重复执行安装。", {icon: 2, time: 8000});
        if (step == 'install') {
            $("#start-update-btn").attr("disabled", true).addClass("disabled").text("请刷新确认结果");
        } else {
            $("#start-update-btn").attr("disabled", false).removeClass("disabled").text("重试");
        }
        $(".layui-layer-close").show();
    });
}



function pluginIndexService(pname,pfunc, callback){
    $.post('/plugins/run', {name:'openresty', func:pfunc}, function(data) {
        if (!data.status){
            layer.msg(data.msg,{icon:0,time:2000,shade: [0.3, '#000']});
            return;
        }

        if(typeof(callback) == 'function'){
            callback(data);
        }
    },'json'); 
}

//重启服务器
function reBoot() {
    var title = t('index.reboot_server_title', '重启/修复 服务器');
    var btnServer = t('index.reboot_server', '重启服务器');
    var btnPanel = t('index.reboot_panel', '重启面板');
    var btnRepair = t('index.reboot_repair_btn', '修复服务器');
    var repairTip = t('index.reboot_repair_tip', '注意：修复服务器会覆盖安装bt_simple面板');

    var contentHtml = '<div class="rebt-con">\
        <a data-id="panel" class="rebt-btn-item rebt-panel btn-reboot-panel" href="javascript:;" title="' + btnPanel + '">\
            <div class="rebt-icon-wrapper">\
                <span class="glyphicon glyphicon-refresh"></span>\
            </div>\
            <span class="rebt-btn-text">' + btnPanel + '</span>\
            <span class="rebt-btn-arrow glyphicon glyphicon-chevron-right"></span>\
        </a>\
        <a data-id="server" class="rebt-btn-item rebt-server btn-reboot-server" href="javascript:;" title="' + btnServer + '">\
            <div class="rebt-icon-wrapper">\
                <span class="glyphicon glyphicon-off"></span>\
            </div>\
            <span class="rebt-btn-text">' + btnServer + '</span>\
            <span class="rebt-btn-arrow glyphicon glyphicon-chevron-right"></span>\
        </a>\
        <a data-id="repair" class="rebt-btn-item rebt-repair btn-reboot-repair" href="javascript:;" title="' + btnRepair + '">\
            <div class="rebt-icon-wrapper">\
                <span class="glyphicon glyphicon-wrench"></span>\
            </div>\
            <span class="rebt-btn-text">' + btnRepair + '</span>\
            <span class="rebt-btn-arrow glyphicon glyphicon-chevron-right"></span>\
        </a>\
        <div class="rebt-warning-box">\
            <span class="glyphicon glyphicon-alert rebt-warning-icon"></span>\
            <span class="rebt-warning-text">' + repairTip + '</span>\
        </div>\
    </div>';

    layer.open({
        type: 1,
        title: title,
        area: ['420px', 'auto'],
        closeBtn: 1,
        shadeClose: false,
        content: contentHtml
    });

    $('.rebt-con a').on('click', function () {
        var type = $(this).attr('data-id');
        switch (type) {
            case 'panel':
                var panelConfirmTitle = t('index.reboot_panel_title', '重启面板服务');
                var panelConfirmMsg = t('index.reboot_panel_confirm', '即将重启面板服务，继续吗？');
                layer.confirm(panelConfirmMsg, { title: panelConfirmTitle, closeBtn: 1, icon: 3 }, function () {
                    var loadT = layer.load();
                    $.post('/system/restart', '', function (rdata) {
                        layer.close(loadT);
                        var count = 10;
                        var waitTpl = t('index.reboot_panel_wait_msg', '面板正在重启中，请等待... <span id="restart-countdown">{1}</span> 秒');
                        var initialMsg = waitTpl.replace('{1}', count);
                        var msgBox = layer.msg(initialMsg, { icon: 16, time: 0, shade: [0.3, '#000'] });
                        var timer = setInterval(function() {
                            count--;
                            if (count <= 0) {
                                clearInterval(timer);
                                layer.close(msgBox);
                                window.location.href = window.location.pathname + '?t=' + new Date().getTime();
                            } else {
                                $('#restart-countdown').text(count);
                            }
                        }, 1000);
                    }, 'json');
                });
                break;
            case 'repair':
                var repairDialogTitle = t('index.reboot_repair_dialog_title', '修复服务器');
                var repairConfirmMsg = t('index.reboot_repair_confirm', '确定要修复服务器吗？这将会重新覆盖安装当前版本的面板文件。');
                var repairBadge = t('index.reboot_repair_badge', '系统修复');
                var repairPreparing = t('index.reboot_repair_preparing', '正在准备修复系统核心文件...');
                layer.confirm(repairConfirmMsg, { title: repairDialogTitle, closeBtn: 1, icon: 3 }, function () {
                    var version = $("#version").text();
                    showUpdateUI(version, '<span class="badge badge-inverse">' + repairBadge + ' [' + version + ']</span>', repairPreparing);
                });
                break;
            case 'server':
                var safeTitle = t('index.reboot_server_safe_title', '安全重启服务器');
                var containerTip = t('index.reboot_server_container_tip', '注意：若您的服务器是一个容器，请取消。');
                var safeDesc = t('index.reboot_server_safe_desc', '安全重启有利于保障文件安全，将执行以下操作：');
                var step1 = t('index.reboot_step_stop_web', '1. 停止Web服务');
                var step2 = t('index.reboot_step_stop_mysql', '2. 停止MySQL服务');
                var step3 = t('index.reboot_step_reboot_server', '3. 开始重启服务器');
                var step4 = t('index.reboot_step_wait_server', '4. 等待服务器启动');
                var cancelText = t('public.cancel', '取消');
                var confirmText = t('public.confirm', '确定');

                var serverContent = "<div class='bt-form bt-window-restart'>\
                        <div class='pd15'>\
                            <div class='rebt-warning-box' style='margin-top:0; margin-bottom:12px;'>\
                                <span class='glyphicon glyphicon-alert rebt-warning-icon'></span>\
                                <span class='rebt-warning-text'>" + containerTip + "</span>\
                            </div>\
                            <div class='SafeRestart' style='line-height:26px'>\
                                <p style='font-weight:600; margin-bottom:6px; color:#334155;'>" + safeDesc + "</p>\
                                <p>" + step1 + "</p>\
                                <p>" + step2 + "</p>\
                                <p>" + step3 + "</p>\
                                <p>" + step4 + "</p>\
                            </div>\
                        </div>\
                        <div class='bt-form-submit-btn'>\
                            <button type='button' class='btn btn-sm btn-neu-cancel btn-reboot'>" + cancelText + "</button>\
                            <button type='button' class='btn btn-sm btn-neu-confirm WSafeRestart'>" + confirmText + "</button>\
                        </div>\
                    </div>";

                var rebootbox = layer.open({
                    type: 1,
                    title: safeTitle,
                    area: ['480px', 'auto'],
                    closeBtn: 1,
                    shadeClose: false,
                    content: serverContent
                });

                var statusStopWeb = t('index.reboot_status_stopping_web', '正在停止Web服务...');
                var statusStopMysql = t('index.reboot_status_stopping_mysql', '正在停止MySQL服务...');
                var statusStartReboot = t('index.reboot_status_starting_reboot', '开始重启服务器...');
                var statusWaitStart = t('index.reboot_status_waiting_start', '等待服务器启动...');
                var statusSuccess = t('index.reboot_status_success', '服务器重启成功!...');

                setTimeout(function () {
                    $(".btn-reboot").on('click', function () {
                        layer.close(rebootbox);
                    });
                    $(".WSafeRestart").on('click', function () {
                        var body = '<div class="SafeRestartCode pd15" style="line-height:26px"></div>';
                        $(".bt-window-restart").html(body);
                        $(".SafeRestartCode").append("<p>" + statusStopWeb + "</p>");
                        pluginIndexService('openresty', 'stop', function (r1) {
                            $(".SafeRestartCode p").addClass('c9');
                            $(".SafeRestartCode").append("<p>" + statusStopMysql + "</p>");
                            pluginIndexService('mysql', 'stop', function (r2) {
                                $(".SafeRestartCode p").addClass('c9');
                                $(".SafeRestartCode").append("<p>" + statusStartReboot + "</p>");
                                $.post('/system/restart_server', '', function (rdata) {
                                    $(".SafeRestartCode p").addClass('c9');
                                    $(".SafeRestartCode").append("<p>" + statusWaitStart + "</p>");
                                    var sEver = setInterval(function () {
                                        $.get("/system/system_total", function (info) {
                                            clearInterval(sEver);
                                            $(".SafeRestartCode p").addClass('c9');
                                            $(".SafeRestartCode").append("<p>" + statusSuccess + "</p>");
                                            setTimeout(function () {
                                                layer.closeAll();
                                            }, 3000);
                                        });
                                    }, 3000);
                                });
                            });
                        });
                    });
                }, 100);
                break;
        }
    });
}


//修复面板
function repPanel() {
    layer.confirm(lan.index.rep_panel_msg, { title: lan.index.rep_panel_title, closeBtn: 1, icon: 3 }, function() {
        var loadT = layer.msg(lan.index.rep_panel_the, { icon: 16, time: 0, shade: [0.3, '#000'] });
        $.get('/system?action=RepPanel', function(rdata) {
            layer.close(loadT);
            layer.msg(lan.index.rep_panel_ok, { icon: 1 });
        }).fail(function() {
            layer.close(loadT);
            layer.msg(lan.index.rep_panel_ok, { icon: 1 });
        });
    });
}

//获取警告信息
function getWarning() {
    $.get('/ajax?action=GetWarning', function(wlist) {
        var num = 0;
        for (var i = 0; i < wlist.data.length; i++) {
            if (wlist.data[i].ignore_count >= wlist.data[i].ignore_limit) continue;
            if (wlist.data[i].ignore_time != 0 && (wlist.time - wlist.data[i].ignore_time) < wlist.data[i].ignore_timeout) continue;
            var btns = '';
            for (var n = 0; n < wlist.data[i].btns.length; n++) {
                if (wlist.data[i].btns[n].type == 'javascript') {
                    btns += '<a href="javascript:WarningTo(\'' + wlist.data[i].btns[n].url + '\',' + wlist.data[i].btns[n].reload + ');" class="' + wlist.data[i].btns[n].class + '"> ' + wlist.data[i].btns[n].title + '</a>'
                } else {
                    btns += '<a href="' + wlist.data[i].btns[n].url + '" class="' + wlist.data[i].btns[n].class + '" target="' + wlist.data[i].btns[n].target + '"> ' + wlist.data[i].btns[n].title + '</a>'
                }
            }
            $("#messageError").append('<p><img src="' + wlist.icon[wlist.data[i].icon] + '" style="margin-right:14px;vertical-align:-3px">' + wlist.data[i].body + btns + '</p>');
            num++;
        }
        if (num > 0) $("#messageError").show();
    });
}

//按钮调用
function warningTo(to_url, def) {
    var loadT = layer.msg(lan.public.the_get, { icon: 16, time: 0, shade: [0.3, '#000'] });
    $.post(to_url, {}, function(rdata) {
        layer.close(loadT);
        layer.msg(rdata.msg, { icon: rdata.status ? 1 : 2 });
        if (rdata.status && def) setTimeout(function() { location.reload(); }, 1000);
    },'json');
}

function setSafeHide() {
    setCookie('safeMsg', '1');
    $("#safeMsg").remove();
}

//查看报告
function showDanger(num, port) {
    var atxt = "因未使用安全隔离登录，所有IP都可以尝试连接，存在较高风险，请立即处理。";
    if (port == "22") {
        atxt = "因未修改SSH默认22端口，且未使用安全隔离登录，所有IP都可以尝试连接，存在较高风险，请立即处理。";
    }
    layer.open({
        type: 1,
        area: ['720px', 'auto'],
        title: '安全提醒(如你想放弃任何安全提醒通知，请删除宝塔安全登录插件)',
        closeBtn: 1,
        shift: 5,
        content: '<div class="pd20">\
                <table class="f14 showDanger">\
                    <tbody>\
                    <tr><td class="text-right" width="150">风险类型：</td><td class="f16" style="color:red">暴力破解 <a href="https://www.bt.cn/bbs/thread-9562-1-1.html" class="btlink f14" style="margin-left:10px" target="_blank">说明</a></td></tr>\
                    <tr><td class="text-right">累计遭遇攻击总数：</td><td class="f16" style="color:red">' + num + ' <a href="javascript:showDangerIP();" class="btlink f14" style="margin-left:10px">详细</a><span class="c9 f12" style="margin-left:10px">（数据直接来源本服务器日志）</span></td></tr>\
                    <tr><td class="text-right">风险等级：</td><td class="f16" style="color:red">较高风险</td></tr>\
                    <tr><td class="text-right" style="vertical-align:top">风险描述：</td><td style="line-height:20px">' + atxt + '</td></tr>\
                    <tr><td class="text-right" style="vertical-align:top">可参考解决方案：</td><td><p style="margin-bottom:8px">方案一：修改SSH默认端口，修改SSH验证方式为数字证书，清除近期登陆日志。</p><p>方案二：购买宝塔企业运维版，一键部署安全隔离服务，高效且方便。</p></td></tr>\
                    </tbody>\
                </table>\
            </div>'
    });
    $(".showDanger td").css("padding", "8px");
}

function pluginInit(){
    try {
        if (localStorage.getItem('yf_recommended_shown') === '1') {
            return false;
        }
    } catch(e) {}

    $.post('/plugins/init', function(data){
        if (!data.status){
            return false;
        }

        var rdata = data.data;
        var plugin_list = '';

        for (var i = 0; i < rdata.length; i++) {
            var ver = rdata[i]['versions'];
            var select_list = '';
            if (typeof(ver)=='string'){
                select_list = '<option value="' + ver +'">' + rdata[i]['title'] + ' - ' + ver + '</option>';
            } else {
                for (var vi = 0; vi < ver.length; vi++) {

                    if (ver[vi] == rdata[i]['default_ver']){
                        select_list += '<option value="'+ver[vi]+'" selected="selected">'+ rdata[i]['title'] + ' - '+ ver[vi] + '</option>';
                    } else {
                        select_list += '<option value="'+ver[vi]+'">'+ rdata[i]['title'] + ' - '+ ver[vi] + '</option>';
                    }
                }
            }

            var pn_checked = '<input id="data_'+rdata[i]['name']+'" type="checkbox" checked>';
            if (rdata[i]['name'] == 'swap'){
                var pn_checked = '<input id="data_'+rdata[i]['name']+'" type="checkbox" disabled="disabled" checked>';
            }
            
            plugin_list += '<li><span class="ico"><img src="/plugins/file?name='+rdata[i]['name']+'&f=ico.png"></span>\
            <span class="name">\
                <select id="select_'+rdata[i]['name']+'" class="sl-s-info">'+select_list+'</select>\
            </span>\
            <span class="pull-right">'+pn_checked+'</span></li>';
        }

        layer.open({
            type: 1,
            title: '推荐安装',
            area: ["380px", "auto"],
            skin: 'layui-layer-modern',
            closeBtn: 1,
            shadeClose: false,
            content:"\
        <div class='rec-install'>\
            <div class='important-title'>\
                <p><span class='glyphicon glyphicon-info-sign' style='color: #10b981; margin-right: 8px;'></span>推荐以下一键套件，或在<a href='javascript:jump()' style='color:#10b981'>软件管理</a>按需选择。</p>\
                <!-- <button style='margin-top: 8px;height: 30px;' type='button' class='btn btn-sm btn-default no-show-rec-btn'>不再显示推荐</button> -->\
            </div>\
            <div class='rec-box'>\
                <h3 style='text-align: center'>经典LNMP</h3>\
                <div class='rec-box-con'>\
                    <ul class='rec-list'>" + plugin_list + "</ul>\
                    <div class='onekey'>一键安装</div>\
                </div>\
            </div>\
        </div>",
            success:function(l,index){
                try {
                    localStorage.setItem('yf_recommended_shown', '1');
                } catch(e) {}

                $('.rec-box-con .onekey').on('click', function(){
                    var _this = $(this);
                    if (_this.hasClass('disabled')) return;
                    _this.addClass('disabled');
                    var post_data = [];
                    for (var i = 0; i < rdata.length; i++) {
                        var key_ver = '#select_'+rdata[i]['name'];
                        var key_checked = '#data_'+rdata[i]['name'];

                        var val_checked = $(key_checked).prop("checked");
                        if (val_checked){

                            var tmp = {};
                            var val_key = $(key_ver).val();

                            tmp['version'] = val_key;
                            tmp['name'] = rdata[i]['name'];
                            post_data.push(tmp);
                        }
                    }

                    $.post('/plugins/init_install', 'list='+JSON.stringify(post_data), function(data){
                        try {
                            localStorage.setItem('yf_recommended_shown', '1');
                        } catch(e) {}
                        showMsg(data.msg, function(){
                            if (data.status){
                                layer.closeAll();
                                getTaskCount();
                                messageBox();
                            } else {
                                $('.rec-box-con .onekey').removeClass('disabled');
                            }
                        },{ icon: data.status ? 1 : 2 },2000);
                    },'json').fail(function() {
                        $('.rec-box-con .onekey').removeClass('disabled');
                    });
                });   
            },
            cancel:function(){
                try {
                    localStorage.setItem('yf_recommended_shown', '1');
                } catch(e) {}
                layer.confirm('是否不再显示推荐安装套件?', {btn : ['确定', '取消'],title: "不再显示推荐?"}, function() {
                    try {
                        localStorage.setItem('yf_recommended_shown', '1');
                    } catch(e) {}
                    $.post('/plugins/not_recommend', function(){});
                    $.post('/files/create_dir', 'path=/www/server/php', function(rdata) {
                        layer.closeAll();
                    },'json');
                });
            }
        });
    },'json');
}

// 概览数字展示：xx/xx 形式的比值统一格式化为 xx / xx，提升可读性
function formatOverviewCount(value) {
    var str = (value === undefined || value === null) ? '0' : String(value);
    if (str.indexOf('/') === -1) return str;
    return str.replace(/\s*\/\s*/g, ' / ');
}

// 概览模块 0ms 瞬间秒开：从本地 localStorage 缓存优先渲染已有卡片
function renderOverviewFromCache() {
    var $overview = $('#index_overview');
    if (!$overview.length) return;
    var cached = localStorage.getItem('index_overview_cache');
    if (!cached) return;
    try {
        var list = JSON.parse(cached);
        if (!Array.isArray(list)) return;
        for (var i = 0; i < list.length; i++) {
            var item = list[i];
            if (!item || !item.pname) continue;
            // 若 DOM 中已经存在该卡片，跳过不重复添加
            if ($overview.find('[data-overview-plugin="' + item.pname + '"]').length > 0) {
                continue;
            }
            // 概览卡片名称一律重新走多语言解析，避免旧的 localStorage 缓存把中文名带进外文界面
            var cachedName = item.show_name || item.pname;
            if (item.pname == 'op_waf') {
                cachedName = t('index.yufeng_op_firewall', '御风OP防火墙');
            } else if (item.pname == 'fail2ban') {
                cachedName = t('index.yufeng_layer_firewall', '御风F2B底层防火墙');
            }
            var cardHtml = '<li class="sys-li-box neu-btn-card col-xs-3 col-sm-3 col-md-3 col-lg-3" data-overview-plugin="' + item.pname + '">\
                    <p class="name c9">' + cachedName + '</p>\
                    <div class="val"><a class="btlink" onclick="' + (item.onclick_str || '') + '">' + formatOverviewCount(item.count) + '</a></div>\
                </li>';
            $overview.append(cardHtml);
        }
    } catch(e) {}
}

function loadKeyDataCount(){
    var $overview = $('#index_overview');
    var plist = ['mysql', 'gogs', 'gitea', 'op_waf', 'fail2ban', 'pg_docker'];
    var post_data = [];
    for (var i = 0; i < plist.length; i++) {
        post_data.push({name: plist[i], func: 'get_total_statistics'});
    }

    $.post('/plugins/run_batch', {list: JSON.stringify(post_data)}, function(data) {
        var fresh_list = [];
        var active_pnames = {};

        for (var i = 0; i < plist.length; i++) {
            var pname = plist[i];
            var rdata_raw = data[pname];
            if (!rdata_raw) continue;
            
            var rdata;
            try {
                if (typeof rdata_raw === 'string') {
                    rdata_raw = JSON.parse(rdata_raw);
                }
                rdata = typeof rdata_raw.data === 'string' ? JSON.parse(rdata_raw.data) : rdata_raw.data;
            } catch(e) {
                continue;
            }
            if (!rdata || !rdata['status']) continue;

            var show_name = pname;
            if (pname == 'op_waf') {
                show_name = t('index.yufeng_op_firewall', '御风OP防火墙');
            } else if (pname == 'mysql') {
                show_name = 'MySQL';
            } else if (pname == 'gogs') {
                show_name = 'Gogs';
            } else if (pname == 'gitea') {
                show_name = 'Gitea';
            } else if (pname == 'fail2ban') {
                show_name = t('index.yufeng_layer_firewall', '御风F2B底层防火墙');
            } else if (pname == 'pg_docker') {
                show_name = 'PostgreSQL (Docker)';
            }
            var count_str = formatOverviewCount(rdata['data'] && rdata['data']['count'] !== undefined ? rdata['data']['count'] : '0');
            var ver_str = rdata['data'] && rdata['data']['ver'] !== undefined ? rdata['data']['ver'] : '';
            var onclick_str = 'softMain(\''+pname+'\',\''+show_name+'\',\''+ver_str+'\')';
            if (pname == 'mysql') {
                onclick_str = 'window.DEFAULT_ACTIVE_TAB = \'dbList\'; ' + onclick_str;
            }
            if (pname == 'op_waf') {
                onclick_str = 'window.DEFAULT_ACTIVE_TAB = \'wafIndex\'; ' + onclick_str;
            }

            active_pnames[pname] = true;
            fresh_list.push({
                pname: pname,
                show_name: show_name,
                count: count_str,
                onclick_str: onclick_str
            });

            // 检查 DOM 中是否已经有该卡片（来自缓存秒开或前次渲染）
            var $card = $overview.find('[data-overview-plugin="' + pname + '"]');
            if ($card.length > 0) {
                // 1. 已有卡片：平滑更新数字和事件，不触发布局抖动
                var $valLink = $card.find('.val a');
                if ($valLink.text() !== count_str) {
                    $valLink.text(count_str);
                }
                $valLink.attr('onclick', onclick_str);
                $card.find('.name').text(show_name);
            } else {
                // 2. 新出现的概览模块：立即动态追加卡片
                var html = '<li class="sys-li-box neu-btn-card col-xs-3 col-sm-3 col-md-3 col-lg-3" data-overview-plugin="' + pname + '">\
                        <p class="name c9">' + show_name + '</p>\
                        <div class="val"><a class="btlink" onclick="' + onclick_str + '">' + count_str + '</a></div>\
                    </li>';
                $overview.append(html);
            }
        }

        // 3. 自愈清理：如果用户卸载/停用了某个插件，将其从 DOM 中移除
        $overview.find('li[data-overview-plugin]').each(function() {
            var p = $(this).attr('data-overview-plugin');
            if (!active_pnames[p]) {
                $(this).remove();
            }
        });

        // 4. 实时持久化回写本地缓存
        try {
            localStorage.setItem('index_overview_cache', JSON.stringify(fresh_list));
        } catch(e) {}
    }, 'json');
}

$(function() {
    renderOverviewFromCache();
    initDiskPlaceholder();
    $(".mem-release").on('mouseenter', function() {
        $(this).addClass("shine_green");
        if (!($(this).hasClass("mem-action"))) {
            $(this).find(".mem-re-min").hide();
            $(this).find(".mask").css({ "color": "#d2edd8" });
            $(this).find(".mem-re-con").css({ "display": "block" });
            $(this).find(".mem-re-con").animate({ "top": "0", opacity: 1 });
            $("#memory").text('内存释放');
        }
    }).on('mouseleave', function() {
        $(this).removeClass("shine_green");
        $(this).find(".mask").css({ "color": "#20a53a" });
        $(this).find(".mem-re-con").css({ "top": "15px", opacity: 1, "display": "none" });
        $("#memory").text(getCookie("mem-before"));
        $(this).find(".mem-re-min").hide();
    }).on('click', function() {
        $(this).find(".mem-re-min").hide();
        if (!($(this).hasClass("mem-action"))) {
            reMemory();
            var btlen = $(".mem-release").find(".mask span").text();
            $(this).addClass("mem-action");
            $(this).find(".mask").css({ "color": "#20a53a" });
            $(this).find(".mem-re-con").animate({ "top": "-400px", opacity: 0 });
            $(this).find(".pie_right .right").css({ "transform": "rotate(3deg)" });
            for (var i = 0; i < btlen; i++) {
                setTimeout("rocket(" + btlen + "," + i + ")", i * 30);
            }
        }
    });

    $("select[name='network-io'],select[name='disk-io']").on('change', function () {
        var key = $(this).val(), type = $(this).attr('name');
        if (type == 'network-io') {
            if (key == 'ALL') {
                key = '';
            }
            setCookie('network_io_key', key);
            if (index && index.net && typeof index.net.reset === 'function') {
                index.net.reset(key);
                index.net.render();
                index.getData();
            }
        } else {
            if (key == 'ALL') {
                key = '';
            }
            setCookie('disk_io_key', key);
            if (index && index.iostat && typeof index.iostat.reset === 'function') {
                index.iostat.reset(key);
                index.iostat.render();
                index.getData();
            }
        }
    });

    $('.tabs-nav span').on('click', function () {
        var indexs = $(this).index();
        $(this).addClass('active').siblings().removeClass('active');
        $('.tabs-content .tabs-item:eq(' + indexs + ')').addClass('tabs-active').siblings().removeClass('tabs-active');
        $('.tabs-down select:eq(' + indexs + ')').removeClass('hide').siblings().addClass('hide');
        switch (indexs) {
        case 0:
          index.net.table.resize();
          break;
        case 1:
          index.iostat.table.resize();
          break;
        }
    });

    // 首页概览卡片支持整块点击跳转事件委托
    $('#index_overview').on('click', '.sys-li-box', function(e) {
        if ($(e.target).is('a') || $(e.target).parents('a').length > 0) {
            return;
        }
        var $a = $(this).find('a.btlink');
        if ($a.length) {
            var href = $a.attr('href');
            if (href) {
                window.location.href = href;
                return;
            }
            $a.trigger('click');
        }
    });
});

var index = {
    common:{
        ts:function (m) { return m < 10 ? '0' + m : m },
        format:function (sjc) {
            var time = new Date(sjc);
            var h = time.getHours();
            var mm = time.getMinutes();
            var s = time.getSeconds();
            return h+ ':' + mm + ':' +s;
        },
        getTime:function () {
            var now = new Date();
            var hour = now.getHours();
            var minute = now.getMinutes();
            var second = now.getSeconds();
            if (minute < 10) {
                minute = "0" + minute;
            }
            if (second < 10) {
                second = "0" + second;
            }
            var nowdate = hour + ":" + minute + ":" + second;
            return nowdate;
        },
        scaleSeries: function (yRaw, zRaw) {
            var units = ['B/s', 'KB/s', 'MB/s', 'GB/s', 'TB/s'];
            var maxVal = 0;
            for (var i = 0; i < yRaw.length; i++) {
                if (yRaw[i] > maxVal) maxVal = yRaw[i];
            }
            for (var j = 0; j < zRaw.length; j++) {
                if (zRaw[j] > maxVal) maxVal = zRaw[j];
            }
            var pos = 0;
            var tmp = maxVal;
            while (tmp >= 1024 && pos < units.length - 1) {
                tmp /= 1024;
                pos++;
            }
            var factor = Math.pow(1024, pos);
            var yData = [];
            var zData = [];
            for (var k = 0; k < yRaw.length; k++) {
                var yv = (yRaw[k] || 0) / factor;
                var zv = (zRaw[k] || 0) / factor;
                yData.push(pos === 0 ? Math.round(yv) : Number(yv.toFixed(2)));
                zData.push(pos === 0 ? Math.round(zv) : Number(zv.toFixed(2)));
            }
            return { unit: units[pos], yData: yData, zData: zData };
        },
    },
    net: {
        table: null,
        data: {
          xData: [],
          yData: [],
          zData: [],
          yRaw: [],
          zRaw: []
        },
        default_unit : 'KB/s',
        init_select : false,
        reset: function (key) {
            var now = Date.now();
            this.data.xData = [];
            this.data.yRaw = [];
            this.data.zRaw = [];
            for (var i = 8; i >= 0; i--) {
                this.data.xData.push(index.common.format(now - (i * 3 * 1000)));
                this.data.yRaw.push(0);
                this.data.zRaw.push(0);
            }
            this.syncScaled();
            if (!window.__yfIndexChartCache) window.__yfIndexChartCache = {};
            window.__yfIndexChartCache.net = {
                key: key || '',
                lastTs: 0,
                xData: this.data.xData.slice(),
                yRaw: this.data.yRaw.slice(),
                zRaw: this.data.zRaw.slice()
            };
        },
        syncScaled: function () {
            var scaled = index.common.scaleSeries(this.data.yRaw, this.data.zRaw);
            this.default_unit = scaled.unit;
            this.data.yData = scaled.yData;
            this.data.zData = scaled.zData;
        },
        init: function(){
            var curKey = getCookie('network_io_key') || '';
            var cached = window.__yfIndexChartCache && window.__yfIndexChartCache.net;
            if (cached && cached.key === curKey && cached.lastTs && (Date.now() - cached.lastTs) <= 15000 && cached.xData && cached.xData.length > 0) {
                index.net.data.xData = cached.xData.slice();
                index.net.data.yRaw = cached.yRaw.slice();
                index.net.data.zRaw = cached.zRaw.slice();
                index.net.syncScaled();
            } else {
                index.net.reset(curKey);
            }

            index.net.table = echarts.init(document.getElementById('netImg'));
            var option = index.net.defaultOption();
            index.net.table.setOption(option);

            if (window.__yfIndexNetResize) {
                window.removeEventListener("resize", window.__yfIndexNetResize);
            }
            window.__yfIndexNetResize = function () {
                if (index.net.table && !index.net.table.isDisposed()) {
                    index.net.table.resize();
                }
            };
            window.addEventListener("resize", window.__yfIndexNetResize);
        },
        render:function(){
            index.net.table.setOption({
                yAxis: {
                    name:  '单位 '+ index.net.default_unit,
                    splitLine: { lineStyle: { color: "#eee" } },
                    axisLine: { lineStyle: { color: "#666" } }
                },
                xAxis: {
                    data: index.net.data.xData
                },
                series: [{
                    name: lan.index.net_up,
                    data: index.net.data.yData
                }, {
                    name: lan.index.net_down,
                    data: index.net.data.zData
                }]
            });
        },
        defaultOption:function(){
            var option = {
                title: {
                    text: "",
                    left: 'center',
                    textStyle: {
                        color: '#888888',
                        fontStyle: 'normal',
                        fontFamily: "宋体",
                        fontSize: 16,
                    }
                },
                tooltip: {
                    trigger: 'axis',
                    formatter :function (config) {
                        var _config = config, _tips = "时间：" + _config[0].axisValue + "<br />";
                        for (var i = 0; i < config.length; i++) {
                            if (typeof config[i].data == "undefined") {
                                return false;
                            }
                            _tips += '<span style="display: inline-block;width: 10px;height: 10px;border-radius: 50%;background: ' + config[i].color + ';"></span>&nbsp;&nbsp;<span>' + config[i].seriesName + '：' + config[i].data + ' '+ index.net.default_unit + '</span><br />'
                        }
                        return _tips;
                    }

                },
                legend: {
                    show: false
                },
                grid: {
                    left: 16,
                    right: 28,
                    top: 36,
                    bottom: 10,
                    containLabel: true
                },
                xAxis: {
                    type: 'category',
                    boundaryGap: false,
                    data: index.net.data.xData,
                    axisLine: {
                        lineStyle: {
                            color: "#666"
                        }
                    }
                },
                yAxis: {
                    name:  '单位 '+ index.net.default_unit,
                    splitLine: {
                        lineStyle: { color: "#eee" }
                    },
                    axisLine: {
                        lineStyle: { color: "#666" }
                    }
                },
                series: [{
                    name: '上行',
                    type: 'line',
                    data: index.net.data.yData,
                    smooth: true,
                    showSymbol: false,
                    symbol: 'circle',
                    symbolSize: 6,
                    areaStyle: {
                        normal: {
                            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{
                                offset: 0,
                                color: 'rgba(255, 140, 0,0.5)'
                            }, {
                                offset: 1,
                                color: 'rgba(255, 140, 0,0.8)'
                            }], false)
                        }
                    },
                    itemStyle: {
                        normal: {
                            color: '#f7b851'
                        }
                    },
                    lineStyle: {
                        normal: {
                            width: 1
                        }
                    }
                },
                {
                    name: '下行',
                    type: 'line',
                    data: index.net.data.zData,
                    smooth: true,
                    showSymbol: false,
                    symbol: 'circle',
                    symbolSize: 6,
                    areaStyle: {
                        normal: {
                            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{
                                offset: 0,
                                color: 'rgba(30, 144, 255,0.5)',
                            }, {
                                offset: 1,
                                color: 'rgba(30, 144, 255,0.8)',
                            }], false)
                        }
                    },
                    itemStyle: {
                        normal: {
                            color: '#52a9ff',
                        }
                    },
                    lineStyle: {
                        normal: {
                            width: 1,
                        }
                    }
                }]
            };
            return option;
        },

        
        add: function (up, down) {
            var _net = this;
            var limit = 9;
            var d = new Date();
            var upVal = Math.max(0, Number(up) || 0);
            var downVal = Math.max(0, Number(down) || 0);

            if (_net.data.xData.length >= limit) _net.data.xData.splice(0, 1);
            if (_net.data.yRaw.length >= limit) _net.data.yRaw.splice(0, 1);
            if (_net.data.zRaw.length >= limit) _net.data.zRaw.splice(0, 1);

            _net.data.xData.push(d.getHours() + ':' + d.getMinutes() + ':' + d.getSeconds());
            _net.data.yRaw.push(upVal);
            _net.data.zRaw.push(downVal);
            _net.syncScaled();

            if (!window.__yfIndexChartCache) window.__yfIndexChartCache = {};
            window.__yfIndexChartCache.net = {
                key: getCookie('network_io_key') || '',
                lastTs: Date.now(),
                xData: _net.data.xData.slice(),
                yRaw: _net.data.yRaw.slice(),
                zRaw: _net.data.zRaw.slice()
            };
        },
        renderSelect:function(net){
            // console.log(net);
            if (!index.net.init_select){
                var option = '';
                var network = net.network;
                var network_io_key = getCookie('network_io_key');

                for (var name in network) {
                    if (name == 'ALL'){
                        option += '<option value="'+name+'">全部</option>';
                    } else if (network_io_key == name){
                        option += '<option value="'+name+'" selected>'+name+'</option>';
                    } else {
                        option += '<option value="'+name+'">'+name+'</option>';
                    }
                }
                $('select[name="network-io"]').html(option);
                index.net.init_select = true;
            }
        }
    },

    iostat:{
        table: null,
        data: {
          xData: [],
          yData: [],
          zData: [],
          yRaw: [],
          zRaw: [],
          tipsData: []
        },
        init_select:false,
        default_unit : 'KB/s',
        reset: function (key) {
            var now = Date.now();
            this.data.xData = [];
            this.data.yRaw = [];
            this.data.zRaw = [];
            this.data.tipsData = [];
            for (var i = 8; i >= 0; i--) {
                this.data.xData.push(index.common.format(now - (i * 3 * 1000)));
                this.data.yRaw.push(0);
                this.data.zRaw.push(0);
                this.data.tipsData.push({});
            }
            this.syncScaled();
            if (!window.__yfIndexChartCache) window.__yfIndexChartCache = {};
            window.__yfIndexChartCache.iostat = {
                key: key || '',
                lastTs: 0,
                xData: this.data.xData.slice(),
                yRaw: this.data.yRaw.slice(),
                zRaw: this.data.zRaw.slice(),
                tipsData: this.data.tipsData.slice()
            };
        },
        syncScaled: function () {
            var scaled = index.common.scaleSeries(this.data.yRaw, this.data.zRaw);
            this.default_unit = scaled.unit;
            this.data.yData = scaled.yData;
            this.data.zData = scaled.zData;
        },
        init:function(){
            var curKey = getCookie('disk_io_key') || '';
            var cached = window.__yfIndexChartCache && window.__yfIndexChartCache.iostat;
            if (cached && cached.key === curKey && cached.lastTs && (Date.now() - cached.lastTs) <= 15000 && cached.xData && cached.xData.length > 0) {
                index.iostat.data.xData = cached.xData.slice();
                index.iostat.data.yRaw = cached.yRaw.slice();
                index.iostat.data.zRaw = cached.zRaw.slice();
                index.iostat.data.tipsData = cached.tipsData ? cached.tipsData.slice() : [];
                index.iostat.syncScaled();
            } else {
                index.iostat.reset(curKey);
            }

            index.iostat.table = echarts.init(document.getElementById('ioStat'));
            var option = index.iostat.defaultOption();
            index.iostat.table.setOption(option);

            if (window.__yfIndexIoResize) {
                window.removeEventListener("resize", window.__yfIndexIoResize);
            }
            window.__yfIndexIoResize = function () {
                if (index.iostat.table && !index.iostat.table.isDisposed()) {
                    index.iostat.table.resize();
                }
            };
            window.addEventListener("resize", window.__yfIndexIoResize);
        },

        render:function(){
            index.iostat.table.setOption({
                tooltip: {
                    trigger: 'axis',
                    formatter :function (config) {
                        var _config = config, _tips = "时间：" + _config[0].axisValue + "<br />", options = {
                            read_bytes: '读取字节数',
                            read_count: '读取次数 ',
                            read_merged_count: '合并读取次数',
                            read_time: '读取延迟',
                            write_bytes: '写入字节数',
                            write_count: '写入次数',
                            write_merged_count: '合并写入次数',
                            write_time: '写入延迟',
                        }, data = index.iostat.data.tipsData[config[0].dataIndex], list = ['read_count', 'write_count', 'read_merged_count', 'write_merged_count', 'read_time', 'write_time',];
                        for (var i = 0; i < config.length; i++) {
                            if (typeof config[i].data == "undefined") {
                                return false;
                            }
                            _tips += '<span style="display: inline-block;width: 10px;height: 10px;border-radius: 50%;background: ' + config[i].color + ';"></span>&nbsp;&nbsp;<span>' + config[i].seriesName + '：' + config[i].data + ' ' + index.iostat.default_unit + '</span><br />'
                        }
                        $.each(list, function (index, item) {

                            if (typeof data[item] != 'undefined'){
                                _tips += '<span style="display: inline-block;width: 10px;height: 10px;"></span>&nbsp;&nbsp;<span style="' + (item.indexOf('time') > -1 ? ('color:' + ((data[item] > 100 && data[item] < 1000) ? '#ff9900' : (data[item] >= 1000 ? 'red' : '#20a53a'))) : '') + '">' + options[item] + '：' + data[item] + (item.indexOf('time') > -1 ? ' ms' : ' 次/秒') + '</span><br />';
                            }
                        })
                        return _tips;
                    }
                },
                yAxis: {
                    name:  '单位 '+ index.iostat.default_unit,
                    splitLine: { lineStyle: { color: "#eee" } },
                    axisLine: { lineStyle: { color: "#666" } }
                },
                xAxis: {
                    data: index.iostat.data.xData
                },
                series: [{
                    name: "读取",
                    data: index.iostat.data.yData
                }, {
                    name: "写入",
                    data: index.iostat.data.zData
                }]
            });
        },
        defaultOption:function(){
            var option = {
                title: {
                    text: "",
                    left: 'center',
                    textStyle: {
                        color: '#888888',
                        fontStyle: 'normal',
                        fontFamily: "宋体",
                        fontSize: 16,
                    }
                },
                tooltip: {
                    trigger: 'axis'
                },
                legend: {
                    show: false
                },
                grid: {
                    left: 16,
                    right: 28,
                    top: 36,
                    bottom: 10,
                    containLabel: true
                },
                xAxis: {
                    type: 'category',
                    boundaryGap: false,
                    data: index.iostat.data.xData,
                    axisLine: {
                        lineStyle: {
                            color: "#666"
                        }
                    }
                },
                yAxis: {
                    name:  '单位 '+ index.iostat.default_unit,
                    splitLine: {
                        lineStyle: { color: "#eee" }
                    },
                    axisLine: {
                        lineStyle: { color: "#666" }
                    }
                },
                series: [{
                    name: '读取',
                    type: 'line',
                    data: index.iostat.data.yData,
                    smooth: true,
                    showSymbol: false,
                    symbol: 'circle',
                    areaStyle: {
                        normal: {
                            color: 'rgb(255, 70, 131)'
                        }
                    },
                    itemStyle: {
                        normal: {
                            color: 'rgb(255, 70, 131)'
                        }
                    },
                    lineStyle: {
                        normal: {
                            width: 1,
                        }
                    }
                },
                {
                    name: '写入',
                    type: 'line',
                    data: index.iostat.data.zData,
                    smooth: true,
                    showSymbol: false,
                    symbol: 'circle',
                    symbolSize: 6,
                    areaStyle: {
                        normal: {
                            color: 'rgba(46, 165, 186, .7)'
                        }
                    },
                    itemStyle: {
                        normal: {
                            color: 'rgba(46, 165, 186, .7)'
                        }
                    },
                    lineStyle: {
                        normal: {
                            width: 1,
                        }
                    }
                }]
            };
            return option;
        },

        renderSelect:function(data){
            if (!index.iostat.init_select){
                var option = '';
                var iostat = data.iostat;
                var disk_io_key = getCookie('disk_io_key');

                for (var name in iostat) {
                    if (name == 'ALL'){
                        option += '<option value="'+name+'">全部</option>';
                    } else if (disk_io_key == name){
                        option += '<option value="'+name+'" selected>'+name+'</option>';
                    } else {
                        option += '<option value="'+name+'">'+name+'</option>';
                    }
                }
                $('select[name="disk-io"]').html(option);
                index.iostat.init_select = true;
            }
        },
        add: function (read, write, data) {
            var _iostat = this;
            var limit = 9;
            var d = new Date();
            var readVal = Math.max(0, Number(read) || 0);
            var writeVal = Math.max(0, Number(write) || 0);

            if (_iostat.data.xData.length >= limit) _iostat.data.xData.splice(0, 1);
            if (_iostat.data.yRaw.length >= limit) _iostat.data.yRaw.splice(0, 1);
            if (_iostat.data.zRaw.length >= limit) _iostat.data.zRaw.splice(0, 1);
            if (_iostat.data.tipsData.length >= limit) _iostat.data.tipsData.splice(0, 1);

            _iostat.data.yRaw.push(readVal);
            _iostat.data.zRaw.push(writeVal);
            _iostat.data.tipsData.push(data || {});
            _iostat.data.xData.push(d.getHours() + ':' + d.getMinutes() + ':' + d.getSeconds());
            _iostat.syncScaled();

            if (!window.__yfIndexChartCache) window.__yfIndexChartCache = {};
            window.__yfIndexChartCache.iostat = {
                key: getCookie('disk_io_key') || '',
                lastTs: Date.now(),
                xData: _iostat.data.xData.slice(),
                yRaw: _iostat.data.yRaw.slice(),
                zRaw: _iostat.data.zRaw.slice(),
                tipsData: _iostat.data.tipsData.slice()
            };
        },

    },
    getData:function(){

        $.get("/system/network", function(net) {
            // 缓存最近一次系统状态，供消息盒子复用，避免同一页面重复请求 /system/network
            window.__lastNetworkStat = { data: net, __ts: Date.now() };
            // 自动更新左侧与顶部的排队任务总数（合并自原 getNet 的接口大合并逻辑）
            if (typeof(net.task_count) !== 'undefined') {
                $(".task").text(net.task_count);
                // 任务队列计数下降 = 某个安装/升级任务刚结束：派发 yf:tasks-changed，
                // 由 public.js 的监听器重拉软件快照（否则「新版本」角标会一直挂着）
                if (typeof yfWatchTaskIdle === 'function') {
                    yfWatchTaskIdle(net.task_count);
                }
            }

            //网络IO
            var network_io_key = getCookie('network_io_key');
            var network_data = net.network;
            var network_select = network_data['ALL'];
            if (network_io_key && network_io_key != '' && network_data[network_io_key]){
                network_select = network_data[network_io_key];
            }

            index.net.add(network_select.up,network_select.down);
            index.net.render();
            index.net.renderSelect(net);

            $("#upSpeed").html(toSize(network_select.up));
            $("#downSpeed").html(toSize(network_select.down));

            $("#downAll").html(toSize(network_select.downTotal));
            $("#downAll").attr('title','数据包:' + network_select.downPackets)
            $("#upAll").html(toSize(network_select.upTotal));
            $("#upAll").attr('title','数据包:' + network_select.upPackets)


            //磁盘IO
            var disk_io_key = getCookie('disk_io_key');
            var iostat_data = net.iostat;
            var iostat_select = iostat_data['ALL'];
            if (disk_io_key && disk_io_key != '' && iostat_data[disk_io_key]){
                iostat_select = iostat_data[disk_io_key];
            }

            index.iostat.add(iostat_select.read_bytes,iostat_select.write_bytes, iostat_select);
            index.iostat.render();
            index.iostat.renderSelect(net);

            $("#readBytes").html(toSize(iostat_select.read_bytes));
            $("#writeBytes").html(toSize(iostat_select.write_bytes));
            $("#diskIops").html(iostat_select.read_count+":"+iostat_select.write_count+ " 次");
            $("#diskTime").html(iostat_select.read_time+":"+iostat_select.write_time +" ms");


            $("#core").html(net.cpu[1] + " " + lan.index.core);
            $("#state").html(net.cpu[0]);
            
            setcolor(net.cpu[0], "#state", 30, 70, 90);
            //负载
            getLoad(net.load);
            //内存
            setMemImg(net.mem);
            //绑定hover事件
            setImg();
            showCpuTips(net);
            
            if ($("#gpuChart").length > 0 && !window._yfNoGpu) {
                getGpuInfo();
            }

        },'json');
    },
    _timer: null,
    task:function(){
        if (index._timer) {
            clearInterval(index._timer);
            index._timer = null;
        }
        // 启动时立即拉取一次，避免首屏干等 3 秒才出现第一个真实采样点
        if (document.visibilityState === 'visible') {
            index.getData();
        }
        index._timer = setInterval(function() {
            if (document.visibilityState !== 'visible') {
                return; // 后台标签页暂停首页高频轮询，回到前台自动恢复
            }
            index.getData();
        }, 3000);
    },
    init: function(){
        index.net.init();
        index.iostat.init();
        index.task();
    }
}

function showSystemDetails() {
    var loadT = layer.msg(t('public.getting', '正在获取中...'), { icon: 16, time: 0, shade: 0.3 });
    $.get('/system/get_system_details', function(res) {
        layer.close(loadT);
        if (!res.status) {
            layer.msg((t('public.error', '获取系统信息失败') + ': ' + res.msg), { icon: 2 });
            return;
        }
        var data = res.data;

        var css = '<style>' +
            '.glass-layer { background: rgba(255,255,255,0.65) !important; backdrop-filter: blur(15px); -webkit-backdrop-filter: blur(15px); border: 1px solid rgba(255,255,255,0.8) !important; box-shadow: 0 10px 30px rgba(0,0,0,0.1) !important; border-radius: 12px !important; will-change: transform, opacity; transform: translateZ(0); }' +
            '.glass-layer .layui-layer-title { background: transparent !important; border-bottom: 1px solid rgba(0,0,0,0.08) !important; font-weight: bold; color: #333; font-size:15px; border-radius: 12px 12px 0 0 !important; }' +
            '.glass-card { background: rgba(255,255,255,0.5); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); border: 1px solid rgba(255,255,255,0.7); border-radius: 10px; padding: 15px; box-shadow: 0 4px 15px rgba(0,0,0,0.03); height: 100%; transition: all 0.3s ease; will-change: transform, box-shadow; transform: translateZ(0); }' +
            '.glass-card:hover { transform: translateY(-3px); box-shadow: 0 8px 20px rgba(0,0,0,0.08); background: rgba(255,255,255,0.7); }' +
            '.glass-card h4 { margin-top: 0; margin-bottom: 12px; color: #222; font-size: 15px; font-weight: bold; display: flex; align-items: center; }' +
            '.glass-card table td { border: none !important; color: #555; padding: 5px 0 !important; font-size: 13px; }' +
            '.glass-card table td:last-child { text-align: right; font-weight: 500; color: #111; }' +
            '.glass-card table tr:not(:last-child) td { border-bottom: 1px dashed rgba(0,0,0,0.06) !important; }' +
            '.glass-progress-bg { height: 6px; background: rgba(0,0,0,0.08); border-radius: 3px; margin: 5px 0; overflow: hidden; box-shadow: inset 0 1px 2px rgba(0,0,0,0.05); }' +
            '.glass-progress-bar { height: 100%; border-radius: 3px; transition: width 0.6s ease; }' +
            '</style>';

        var renderProgress = function(percent, type) {
            var color = '#20a53a';
            if (percent > 80) color = '#e74c3c';
            else if (percent > 60) color = '#f39c12';
            return '<div class="glass-progress-bg">' +
                   '<div class="glass-progress-bar" style="width: ' + percent + '%; background-color: ' + color + ';"></div>' +
                   '</div>';
        };

        var renderFlags = function(flags) {
            if (!flags) flags = {'AES': false, 'VMX': false, 'AVX2': false, 'AVX512': false};
            var getDesc = function(k) {
                if (k === 'AES') return t('index.aes_desc', 'AES：决定了 HTTPS、SSH 等加密解密性能是否有硬件加速。');
                if (k === 'VMX') return t('index.vmx_desc', 'VMX：决定了服务器是否支持硬件级虚拟化（能否开虚拟机）。');
                if (k === 'AVX2') return t('index.avx2_desc', 'AVX2：决定了服务器基础的向量运算和浮点运算性能。');
                if (k === 'AVX512') return t('index.avx512_desc', 'AVX512：决定了是否支持最新的高性能科学计算与 AI 推理指令。');
                return k;
            };
            var supportedTxt = t('index.supported', '支持');
            var unsupportedTxt = t('index.unsupported', '不支持');
            var html = '';
            for (var key in flags) {
                var desc = getDesc(key);
                if (flags[key]) {
                    html += '<span style="color:#20a53a; font-weight:bold; margin-right:6px; " title="[' + supportedTxt + '] ' + desc + '">' + key + '</span>';
                } else {
                    html += '<span style="color:#ccc; margin-right:6px; " title="[' + unsupportedTxt + '] ' + desc + '">' + key + '</span>';
                }
            }
            return html;
        };

        var renderTcpCc = function(activeCc) {
            if (!activeCc || activeCc === "未知" || activeCc === "X") return "-";
            var algorithms = ['BBR', 'Cubic', 'Reno'];
            var getDesc = function(a) {
                if (a === 'BBR') return t('index.bbr_desc', 'BBR：由 Google 开发，能最大化利用带宽，降低延迟。');
                if (a === 'Cubic') return t('index.cubic_desc', 'Cubic：Linux 默认算法，适合高带宽、低延迟环境。');
                if (a === 'Reno') return t('index.reno_desc', 'Reno：传统的拥塞算法，对丢包较敏感。');
                return a;
            };
            var activeTxt = t('index.active', '当前生效');
            var inactiveTxt = t('index.inactive', '未生效');
            var html = '';
            var activeLower = activeCc.toLowerCase();
            var found = false;
            for (var i = 0; i < algorithms.length; i++) {
                var algo = algorithms[i];
                var desc = getDesc(algo);
                if (algo.toLowerCase() === activeLower) {
                    html += '<span style="color:#20a53a; font-weight:bold; margin-right:6px; " title="[' + activeTxt + '] ' + desc + '">' + algo + '</span>';
                    found = true;
                } else {
                    html += '<span style="color:#ccc; margin-right:6px; " title="[' + inactiveTxt + '] ' + desc + '">' + algo + '</span>';
                }
            }
            if (!found) {
                html += '<span style="color:#20a53a; font-weight:bold; margin-right:6px; " title="[' + activeTxt + ']">' + activeCc + '</span>';
            }
            return html;
        };

        var coresThreadsVal = t('index.cores_threads_val', [data.cpu.cores, data.cpu.threads], data.cpu.cores + ' 核 / ' + data.cpu.threads + ' 线程');

        var html = css + '<div style="padding: 15px 20px; overflow:hidden;">' +
            '<div class="row">' +
            
            // 操作系统
            '<div class="col-sm-4" style="margin-bottom:15px;">' +
                '<div class="glass-card">' +
                    '<h4><i class="glyphicon glyphicon-modal-window" style="color:#20a53a; margin-right:8px;"></i>' + t('index.operating_system', '操作系统') + '</h4>' +
                    '<table class="table table-condensed" style="margin-bottom:0;">' +
                        '<tr title="' + t('index.distro_version_tip', '操作系统具体的发行版及版本号') + '"><td style="width:70px;">' + t('index.distro_version', '发行版本') + '</td><td>' + data.os.system + '</td></tr>' +
                        '<tr title="' + t('index.kernel_version_tip', '系统核心程序版本，影响底层功能和驱动支持') + '"><td>' + t('index.kernel_version', '内核版本') + '</td><td>' + data.os.kernel + '</td></tr>' +
                        '<tr title="' + t('index.system_arch_tip', 'CPU和操作系统的位数架构，通常为x86_64或aarch64') + '"><td>' + t('index.system_arch', '系统架构') + '</td><td>' + data.os.arch + '</td></tr>' +
                        '<tr title="' + t('index.virtualization_tip', '当前系统运行的物理机或虚拟机环境平台') + '"><td>' + t('index.virtualization', '底层环境') + '</td><td>' + data.os.virtualization + '</td></tr>' +
                    '</table>' +
                '</div>' +
            '</div>' +

            // CPU
            '<div class="col-sm-4" style="margin-bottom:15px;">' +
                '<div class="glass-card">' +
                    '<h4><i class="glyphicon glyphicon-tasks" style="color:#20a53a; margin-right:8px;"></i>' + t('index.processor', '处理器') + '</h4>' +
                    '<table class="table table-condensed" style="margin-bottom:0;">' +
                        '<tr title="' + t('index.hardware_model_tip', '处理器具体的品牌和型号名称') + '"><td style="width:70px;">' + t('index.hardware_model', '硬件型号') + '</td><td>' + data.cpu.model + '</td></tr>' +
                        '<tr title="' + t('index.cores_threads_tip', '处理器的物理核心数与逻辑线程总数') + '"><td>' + t('index.cores_threads', '核心线程') + '</td><td>' + coresThreadsVal + '</td></tr>' +
                        '<tr title="' + t('index.base_freq_tip', '处理器当前运行的基础时钟频率') + '"><td>' + t('index.base_freq', '基础频率') + '</td><td>' + data.cpu.freq + '</td></tr>' +
                        '<tr title="' + t('index.instruction_sets_tip', '处理器支持的高级指令集特性，影响加解密、虚拟化及AI运算性能') + '"><td>' + t('index.instruction_sets', '指令集') + '</td><td>' + renderFlags(data.cpu.flags) + '</td></tr>' +
                    '</table>' +
                '</div>' +
            '</div>' +

            // 网络与状态
            '<div class="col-sm-4" style="margin-bottom:15px;">' +
                '<div class="glass-card">' +
                    '<h4><i class="glyphicon glyphicon-globe" style="color:#20a53a; margin-right:8px;"></i>' + t('index.network_and_status', '网络与状态') + '</h4>' +
                    '<table class="table table-condensed" style="margin-bottom:0;">' +
                        '<tr title="' + t('index.ipv4_v6_tip', '服务器对外的公网或内网IP地址') + '"><td style="width:70px;">' + t('index.ipv4_v6', 'IPv4/v6') + '</td><td style="word-break:break-all; font-size:11.5px; line-height:1.3; padding:2px 0 !important;">' + (data.network.ipv4 === "X" ? "-" : data.network.ipv4) + '<br>' + (data.network.ipv6 === "X" ? "-" : data.network.ipv6.split("%")[0]) + '</td></tr>' +
                        '<tr title="' + t('index.network_node_tip', '服务器所在机房的网络运营商及地理位置') + '"><td>' + t('index.network_node', '网络节点') + '</td><td>' + data.network.isp + ' (' + data.network.location + ')</td></tr>' +
                        '<tr title="' + t('index.tcp_cc_tip', '决定网络传输速度和稳定性的 TCP 拥塞控制策略') + '"><td>' + t('index.tcp_cc', '拥塞算法') + '</td><td>' + renderTcpCc(data.network.tcp_cc) + '</td></tr>' +
                        '<tr title="' + t('index.load_average_tip', '系统近 1 / 5 / 15 分钟内的平均活跃进程数，反映系统繁忙程度') + '"><td>' + t('index.load_average', '负载平均') + '</td><td>' + data.status.load + '</td></tr>' +
                    '</table>' +
                '</div>' +
            '</div>' +

            // 内存
            '<div class="col-sm-6" style="margin-bottom:0;">' +
                '<div class="glass-card">' +
                    '<h4><i class="glyphicon glyphicon-hdd" style="color:#20a53a; margin-right:8px;"></i>' + t('index.memory_and_swap', '物理内存 & Swap') + '</h4>' +
                    '<table class="table table-condensed" style="margin-bottom:0;">' +
                        '<tr title="' + t('index.physical_memory_tip', '服务器安装的实际物理内存容量及当前使用率') + '"><td style="width:70px;">' + t('index.physical_memory', '物理内存') + '</td><td>' + data.memory.used + ' / ' + data.memory.total + ' (' + data.memory.percent.toFixed(1) + '%)</td></tr>' +
                        '<tr><td colspan="2" style="padding-top:2px !important; padding-bottom:8px !important;">' + renderProgress(data.memory.percent) + '</td></tr>' +
                        '<tr title="' + t('index.swap_space_tip', '当物理内存不足时充当临时内存的磁盘虚拟空间(Swap)') + '"><td>' + t('index.swap_space', '交换分区') + '</td><td>' + data.memory.swap_used + ' / ' + data.memory.swap_total + ' (' + data.memory.swap_percent.toFixed(1) + '%)</td></tr>' +
                        '<tr><td colspan="2" style="padding-top:2px !important; padding-bottom:0 !important;">' + renderProgress(data.memory.swap_percent) + '</td></tr>' +
                    '</table>' +
                '</div>' +
            '</div>' +

            // 磁盘
            '<div class="col-sm-6" style="margin-bottom:0;">' +
                '<div class="glass-card">' +
                    '<h4><i class="glyphicon glyphicon-floppy-disk" style="color:#20a53a; margin-right:8px;"></i>' + t('index.disk_capacity', '磁盘容量') + '</h4>' +
                    '<table class="table table-condensed" style="margin-bottom:0;">' +
                        '<tr title="' + t('index.root_directory_tip', '系统根目录所在磁盘的总容量与已用空间') + '"><td>' + t('index.root_directory', '根目录') + '</td><td>' + data.disk.used + ' / ' + data.disk.total + '</td></tr>' +
                        '<tr><td colspan="2" style="padding-top:2px !important; padding-bottom:8px !important;">' + renderProgress(data.disk.percent) + '</td></tr>' +
                        '<tr title="' + t('index.free_available_tip', '磁盘当前尚未被占用、可供存储的剩余物理空间') + '"><td>' + t('index.free_available', '剩余可用') + '</td><td>' + data.disk.free + ' (' + (100 - data.disk.percent).toFixed(1) + '%)</td></tr>' +
                        '<tr><td colspan="2" style="padding-top:2px !important; padding-bottom:0 !important;"><div style="height:6px; margin:5px 0;"></div></td></tr>' +
                    '</table>' +
                '</div>' +
            '</div>' +

            '</div>' +
            '</div>';

        layer.open({
            type: 1,
            title: t('index.system_details', '系统详情'),
            area: ['900px', '500px'],
            shadeClose: true,
            closeBtn: 1,
            skin: 'glass-layer',
            content: html
        });
    }, 'json');
}

// 辅助节点名称多语言转换
// 辅助清洗磁盘 IO 速率，仅保留最终的数字与单位 (例如 "205 MB/s", "709 MB/s")
// 辅助格式化内存文本（支持未知、当前面板全局内存联动及国际化）
function formatMemString(memStr) {
    if (!memStr || typeof memStr !== 'string' || memStr.trim() === '' || memStr === '未知' || memStr.toLowerCase() === 'unknown') {
        if (window.server_system_info && window.server_system_info.memTotal) {
            var mb = Math.round(window.server_system_info.memTotal / 1024 / 1024);
            if (mb >= 1024) {
                return mb + ' MB (' + (mb / 1024).toFixed(1) + ' GB)';
            }
            return mb + ' MB';
        }
        return t('public.unknown', '未知');
    }
    memStr = memStr.trim();
    return memStr;
}

// 辅助格式化磁盘空间文本（支持多语言根分区/已用/剩余插值）
function formatDiskSizeString(diskStr) {
    if (!diskStr || typeof diskStr !== 'string') return '-';
    diskStr = diskStr.trim();
    if (diskStr === '未知' || diskStr.toLowerCase() === 'unknown') {
        return t('public.unknown', '未知');
    }
    var regZh = /(?:根分区共|总共|共|Root)?\s*([0-9.]+[kMGTP]?B?)[,，]\s*(?:已用|使用|Used)?\s*([0-9.]+[kMGTP]?B?)[,，]\s*(?:剩余|可用|Free)?\s*([0-9.]+[kMGTP]?B?)/i;
    var match = diskStr.match(regZh);
    if (match) {
        var total = match[1];
        var used = match[2];
        var free = match[3];
        return t('index.disk_size_format', [total, used, free], '根分区共 ' + total + ', 已用 ' + used + ', 剩余 ' + free);
    }
    return diskStr;
}

function cleanDiskSpeed(rawStr) {
    if (!rawStr || typeof rawStr !== 'string') return '';
    rawStr = rawStr.trim();
    var allMatches = rawStr.match(/(\d+(?:\.\d+)?\s*(?:[KMGTP]?B\/s|[KMGTP]iB\/s|bps|Kbps|Mbps|Gbps))/gi);
    if (allMatches && allMatches.length > 0) {
        return allMatches[allMatches.length - 1].trim();
    }
    if (rawStr.indexOf(',') > -1 || rawStr.indexOf('，') > -1) {
        var parts = rawStr.split(/[,，]/);
        return parts[parts.length - 1].trim();
    }
    return rawStr;
}

function getNodeDisplayName(rawNodeName) {
    if (rawNodeName === '阿里云杭州镜像源') return t('index.node_aliyun_hangzhou', '阿里云杭州镜像源');
    if (rawNodeName === '腾讯云南京镜像源') return t('index.node_tencent_nanjing', '腾讯云南京镜像源');
    if (rawNodeName === '华为云深圳镜像源') return t('index.node_huawei_shenzhen', '华为云深圳镜像源');
    if (rawNodeName === '美国官方节点') return t('index.node_us_official', '美国官方节点');
    if (rawNodeName === '英国官方节点') return t('index.node_uk_official', '英国官方节点');
    if (rawNodeName === '德国官方节点') return t('index.node_de_official', '德国官方节点');
    if (rawNodeName === '日本官方节点') return t('index.node_jp_official', '日本官方节点');
    return rawNodeName;
}

// 运行服务器测速
function runSpeedTest() {
    var cacheDataStr = localStorage.getItem('bt_speed_test_result');
    var cacheData = null;
    if (cacheDataStr) {
        try {
            cacheData = JSON.parse(cacheDataStr);
        } catch(e) {
            cacheData = null;
        }
    }
    
    // 如果存在缓存且有基本 CPU 信息，说明上次测速成功，直接展示历史数据
    if (cacheData && cacheData.cpu) {
        renderSpeedTestModal(cacheData);
    } else {
        // 否则直接发起新测速
        renderSpeedTestModal(null);
    }
}

// 重置界面并启动新测速
function triggerSpeedReTest() {
    $("#btn-re-test").hide();
    
    // 重置系统配置卡片
    $("#sp-sys-table").hide();
    $("#sp-sys-loader").show();
    $("#sp-os").text('-');
    $("#sp-cpu-model").text('-');
    $("#sp-cpu-detail").hide();
    $("#sp-mem").text('-');
    $("#sp-disk").text('-');
    
    // 重置磁盘IO卡片
    $("#sp-io-container").hide();
    $("#sp-io-loader").show();
    $("#sp-write-val").text(t('index.testing', '测试中...'));
    $("#sp-write-bar").css('width', '0%');
    $("#sp-read-val").text(t('index.waiting', '等待中...')).css('color', '#94a3b8');
    $("#sp-read-bar").css('width', '0%');
    
    // 重置云节点状态
    $('.node-row').each(function() {
        $(this).css({
            'background': '#f8fafc',
            'border-color': '#f1f5f9'
        });
        $(this).find('.node-icon').attr('class', 'node-icon glyphicon glyphicon-time').css({
            'animation': '',
            'color': '#94a3b8'
        });
        $(this).find('.node-speed').text(t('index.queuing', '排队中')).css('color', '#64748b');
    });
    
    startRealNewTest();
}

// 发起后台测速并开启轮询
function startRealNewTest() {
    var loadT = layer.msg(t('index.env_initializing', '正在初始化测速环境...'), { icon: 16, time: 0, shade: [0.3, '#000'] });
    $.post('/system/speed_test', {}, function(rdata) {
        layer.close(loadT);
        if (!rdata.status) {
            layer.msg(rdata.msg, { icon: 2 });
            $("#btn-re-test").show();
            return;
        }
        runLogPolling(rdata.data);
    }, 'json');
}

// 渲染测速弹窗公共方法
function renderSpeedTestModal(historyData) {
    var elegantHtml = 
        '<div class="elegant-speed-container" style="padding: 20px; background: #fafafa; font-family: -apple-system,BlinkMacSystemFont,PingFang SC,Hiragino Sans GB,Microsoft YaHei,Helvetica Neue,Helvetica,Arial,sans-serif; color: #333; height: 100%; overflow-y: auto;">' +
        '    <div class="row" style="margin-left: -10px; margin-right: -10px;">' +
        '        <!-- 系统配置 -->' +
        '        <div class="col-xs-6" style="padding-left: 10px; padding-right: 10px;">' +
        '            <div style="background: #fff; border-radius: 8px; border: 1px solid #eef2f6; padding: 15px; box-shadow: 0 4px 12px rgba(0,0,0,0.02); height: 195px;">' +
        '                <div style="font-weight: 600; color: #475569; margin-bottom: 12px; font-size: 13px; display: flex; align-items: center; gap: 6px;">' +
        '                    <span class="glyphicon glyphicon-info-sign" style="color: #20a53a; font-size:14px;"></span> ' + t('index.sys_basic_info', '系统基本信息') +
        '                </div>' +
        '                <div id="sp-sys-loader" style="color: #94a3b8; text-align: center; padding-top: 40px; font-size: 12px;">' +
        '                    <span class="glyphicon glyphicon-refresh" style="animation: spin 1.2s linear infinite; display: inline-block; margin-right: 6px;"></span>' + t('index.env_preparing', '环境准备中...') +
        '                </div>' +
        '                <table id="sp-sys-table" class="table table-condensed" style="font-size: 12px; margin-bottom: 0; display: none; border:none;">' +
        '                    <tr style="border:none;"><td style="color:#64748b; width:95px; border-top:none; padding:6px 0; white-space: nowrap;">' + t('index.sys_version', '系统版本') + '</td><td id="sp-os" style="font-weight:500; color:#1e293b; border-top:none; padding:6px 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 280px;">-</td></tr>' +
        '                    <tr>' +
        '                        <td style="color:#64748b; width:95px; border-top:none; padding:6px 0; white-space: nowrap; vertical-align: top;">' + t('index.cpu_model', 'CPU型号') + '</td>' +
        '                        <td id="sp-cpu" style="font-weight:500; color:#1e293b; border-top:none; padding:6px 0; line-height: 1.4;">' +
        '                            <div id="sp-cpu-model" style="white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 280px;">-</div>' +
        '                            <div id="sp-cpu-detail" style="font-size: 11px; color: #64748b; margin-top: 2px; font-weight: normal; display: none;">-</div>' +
        '                        </td>' +
        '                    </tr>' +
        '                    <tr><td style="color:#64748b; width:95px; border-top:none; padding:6px 0; white-space: nowrap;">' + t('index.physical_memory', '物理内存') + '</td><td id="sp-mem" style="font-weight:500; color:#1e293b; border-top:none; padding:6px 0; white-space: nowrap;">-</td></tr>' +
        '                    <tr><td style="color:#64748b; width:95px; border-top:none; padding:6px 0; white-space: nowrap;">' + t('index.disk_size', '硬盘大小') + '</td><td id="sp-disk" style="font-weight:500; color:#1e293b; border-top:none; padding:6px 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 280px;">-</td></tr>' +
        '                </table>' +
        '            </div>' +
        '        </div>' +
        '        <!-- 磁盘IO -->' +
        '        <div class="col-xs-6" style="padding-left: 10px; padding-right: 10px;">' +
        '            <div style="background: #fff; border-radius: 8px; border: 1px solid #eef2f6; padding: 15px; box-shadow: 0 4px 12px rgba(0,0,0,0.02); height: 195px;">' +
        '                <div style="font-weight: 600; color: #475569; margin-bottom: 12px; font-size: 13px; display: flex; align-items: center; gap: 6px;">' +
        '                    <span class="glyphicon glyphicon-hdd" style="color: #20a53a; font-size:14px;"></span> ' + t('index.disk_io_perf', '磁盘 I/O 读写性能') +
        '                </div>' +
        '                <div id="sp-io-loader" style="color: #94a3b8; text-align: center; padding-top: 40px; font-size: 12px;">' +
        '                    <span class="glyphicon glyphicon-refresh" style="animation: spin 1.2s linear infinite; display: inline-block; margin-right: 6px;"></span>' + t('index.waiting_signal', '等待测速信号...') +
        '                </div>' +
        '                <div id="sp-io-container" style="display: none; padding-top: 8px;">' +
        '                    <div style="margin-bottom: 15px;">' +
        '                        <div style="display:flex; justify-content: space-between; font-size:12px; margin-bottom: 4px;">' +
        '                            <span style="color:#64748b;">' + t('index.disk_write_speed', '磁盘写入速度') + '</span>' +
        '                            <span id="sp-write-val" style="font-weight:600; color:#20a53a;">' + t('index.testing', '测试中...') + '</span>' +
        '                        </div>' +
        '                        <div style="height: 6px; background: #f1f5f9; border-radius: 3px; overflow: hidden;">' +
        '                            <div id="sp-write-bar" style="width: 0%; height: 100%; background: linear-gradient(90deg, #42d392, #20a53a); transition: width 0.5s ease;"></div>' +
        '                        </div>' +
        '                    </div>' +
        '                    <div>' +
        '                        <div style="display:flex; justify-content: space-between; font-size:12px; margin-bottom: 4px;">' +
        '                            <span style="color:#64748b;">' + t('index.disk_read_speed', '磁盘读取速度') + '</span>' +
        '                            <span id="sp-read-val" style="font-weight:600; color:#94a3b8;">' + t('index.waiting', '等待中...') + '</span>' +
        '                        </div>' +
        '                        <div style="height: 6px; background: #f1f5f9; border-radius: 3px; overflow: hidden;">' +
        '                            <div id="sp-read-bar" style="width: 0%; height: 100%; background: linear-gradient(90deg, #38bdf8, #0284c7); transition: width 0.5s ease;"></div>' +
        '                        </div>' +
        '                    </div>' +
        '                </div>' +
        '            </div>' +
        '        </div>' +
        '    </div>' +
        '    <!-- 下载速度 -->' +
        '    <div style="background: #fff; border-radius: 8px; border: 1px solid #eef2f6; padding: 15px; margin-top: 15px; box-shadow: 0 4px 12px rgba(0,0,0,0.02);">' +
        '        <div style="font-weight: 600; color: #475569; margin-bottom: 12px; font-size: 13px; display: flex; align-items: center; justify-content: space-between;">' +
        '            <div style="display: flex; align-items: center; gap: 6px;">' +
        '                <span class="glyphicon glyphicon-globe" style="color: #20a53a; font-size:14px;"></span> ' + t('index.multi_region_download', '多区域节点下载测速') +
        '            </div>' +
        '            <span style="font-size: 11px; color: #94a3b8; font-weight: normal;">' + t('index.speed_test_benchmark_tip', '(统一下载 15.4MB 的 ls-lR.gz 文件作为测速基准)') + '</span>' +
        '        </div>' +
        '        <div style="display: flex; flex-direction: column; gap: 8px;" id="sp-nodes-list">' +
        '            <div class="node-row" data-node="阿里云杭州镜像源" style="display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; background: #f8fafc; border-radius: 6px; border: 1px solid #f1f5f9; transition: all 0.3s ease;">' +
        '                <div style="display:flex; align-items:center; gap: 8px; font-size: 12px; font-weight: 500; color: #334155;">' +
        '                    <span class="node-icon glyphicon glyphicon-time" style="color:#94a3b8; font-size: 12px;"></span>' +
        '                    <span>' + getNodeDisplayName('阿里云杭州镜像源') + '</span>' +
        '                </div>' +
        '                <div class="node-speed" style="font-size: 12px; font-weight: 600; color:#64748b;">' + t('index.queuing', '排队中') + '</div>' +
        '            </div>' +
        '            <div class="node-row" data-node="腾讯云南京镜像源" style="display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; background: #f8fafc; border-radius: 6px; border: 1px solid #f1f5f9; transition: all 0.3s ease;">' +
        '                <div style="display:flex; align-items:center; gap: 8px; font-size: 12px; font-weight: 500; color: #334155;">' +
        '                    <span class="node-icon glyphicon glyphicon-time" style="color:#94a3b8; font-size: 12px;"></span>' +
        '                    <span>' + getNodeDisplayName('腾讯云南京镜像源') + '</span>' +
        '                </div>' +
        '                <div class="node-speed" style="font-size: 12px; font-weight: 600; color:#64748b;">' + t('index.queuing', '排队中') + '</div>' +
        '            </div>' +
        '            <div class="node-row" data-node="华为云深圳镜像源" style="display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; background: #f8fafc; border-radius: 6px; border: 1px solid #f1f5f9; transition: all 0.3s ease;">' +
        '                <div style="display:flex; align-items:center; gap: 8px; font-size: 12px; font-weight: 500; color: #334155;">' +
        '                    <span class="node-icon glyphicon glyphicon-time" style="color:#94a3b8; font-size: 12px;"></span>' +
        '                    <span>' + getNodeDisplayName('华为云深圳镜像源') + '</span>' +
        '                </div>' +
        '                <div class="node-speed" style="font-size: 12px; font-weight: 600; color:#64748b;">' + t('index.queuing', '排队中') + '</div>' +
        '            </div>' +
        '            <!-- 境内外分割线 -->' +
        '            <div style="margin: 14px 0 10px 0; border-top: 1px dashed #e2e8f0; text-align: center; position: relative; height: 10px;">' +
        '                <span style="background: #fff; padding: 0 14px; font-size: 11px; color: #94a3b8; font-weight: 600; position: absolute; top: -10px; left: 50%; transform: translateX(-50%); letter-spacing: 0.5px;">' + t('index.overseas_nodes_divider', '境外测试节点 (US / UK / DE / JP)') + '</span>' +
        '            </div>' +
        '            <div class="node-row" data-node="美国官方节点" style="display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; background: #f8fafc; border-radius: 6px; border: 1px solid #f1f5f9; transition: all 0.3s ease;">' +
        '                <div style="display:flex; align-items:center; gap: 8px; font-size: 12px; font-weight: 500; color: #334155;">' +
        '                    <span class="node-icon glyphicon glyphicon-time" style="color:#94a3b8; font-size: 12px;"></span>' +
        '                    <span>' + getNodeDisplayName('美国官方节点') + '</span>' +
        '                </div>' +
        '                <div class="node-speed" style="font-size: 12px; font-weight: 600; color:#64748b;">' + t('index.queuing', '排队中') + '</div>' +
        '            </div>' +
        '            <div class="node-row" data-node="英国官方节点" style="display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; background: #f8fafc; border-radius: 6px; border: 1px solid #f1f5f9; transition: all 0.3s ease;">' +
        '                <div style="display:flex; align-items:center; gap: 8px; font-size: 12px; font-weight: 500; color: #334155;">' +
        '                    <span class="node-icon glyphicon glyphicon-time" style="color:#94a3b8; font-size: 12px;"></span>' +
        '                    <span>' + getNodeDisplayName('英国官方节点') + '</span>' +
        '                </div>' +
        '                <div class="node-speed" style="font-size: 12px; font-weight: 600; color:#64748b;">' + t('index.queuing', '排队中') + '</div>' +
        '            </div>' +
        '            <div class="node-row" data-node="德国官方节点" style="display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; background: #f8fafc; border-radius: 6px; border: 1px solid #f1f5f9; transition: all 0.3s ease;">' +
        '                <div style="display:flex; align-items:center; gap: 8px; font-size: 12px; font-weight: 500; color: #334155;">' +
        '                    <span class="node-icon glyphicon glyphicon-time" style="color:#94a3b8; font-size: 12px;"></span>' +
        '                    <span>' + getNodeDisplayName('德国官方节点') + '</span>' +
        '                </div>' +
        '                <div class="node-speed" style="font-size: 12px; font-weight: 600; color:#64748b;">' + t('index.queuing', '排队中') + '</div>' +
        '            </div>' +
        '            <div class="node-row" data-node="日本官方节点" style="display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; background: #f8fafc; border-radius: 6px; border: 1px solid #f1f5f9; transition: all 0.3s ease;">' +
        '                <div style="display:flex; align-items:center; gap: 8px; font-size: 12px; font-weight: 500; color: #334155;">' +
        '                    <span class="node-icon glyphicon glyphicon-time" style="color:#94a3b8; font-size: 12px;"></span>' +
        '                    <span>' + getNodeDisplayName('日本官方节点') + '</span>' +
        '                </div>' +
        '                <div class="node-speed" style="font-size: 12px; font-weight: 600; color:#64748b;">' + t('index.queuing', '排队中') + '</div>' +
        '            </div>' +
        '        </div>' +
        '    </div>' +
        '    <pre id="speed_log_lst" style="display:none;"></pre>' +
        '    <!-- 底部控制栏与出品信息 -->' +
        '    <div style="display: flex;flex-wrap:wrap; justify-content: space-between; align-items: center; margin-top: 18px; user-select: none;">' +
        '        <div>' +
        '            <button id="btn-re-test" class="btn btn-default btn-xs" style="display: none; padding: 4px 12px; font-size: 11px; color: #475569; background: #fff; border: 1px solid #cbd5e1; border-radius: 4px; transition: all 0.2s ease; font-weight: 600; box-shadow: 0 1px 2px rgba(0,0,0,0.05);" onclick="triggerSpeedReTest()">' +
        '                <span class="glyphicon glyphicon-repeat" style="font-size: 10px; margin-right: 4px;"></span>' + t('index.re_test', '再次测试') +
        '            </button>' +
        '        </div>' +
        '        <div style="display: flex; align-items: center; gap: 4px; font-size: 11px; color: #94a3b8; font-weight: 500;">' +
        '            <span class="glyphicon glyphicon-copyright-mark" style="font-size: 10px;"></span>' +
        '            <span>' + t('public.company_signature', '衢州御风科技有限公司出品') + '</span>' +
        '        </div>' +
        '    </div>' +
        '    <style>' +
        '        @keyframes spin {' +
        '            0% { transform: rotate(0deg); }' +
        '            100% { transform: rotate(360deg); }' +
        '        }' +
        '    </style>' +
        '</div>';

    // 打开弹出层
    layer.open({
        title: '<span style="display: inline-flex; align-items: center; gap: 6px;"><svg viewBox="0 0 64 64" width="16" height="16" fill="none" stroke="currentColor" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" style="vertical-align: middle;"><path d="M16 22 h32 v30 h-32 z" /><path d="M26 22 L28 8 h8 L38 22" /><path d="M23 36 v16 M29 36 v16 M35 36 v16 M41 36 v16" stroke-width="3.5" /><path d="M24 52 v6 h16 v-6" /></svg>' + t('index.server_performance_and_bandwidth', '服务器性能与带宽测速') + '</span>',
        type: 1,
        closeBtn: 1,
        shade: 0.3,
        area: ["860px", "760px"],
        content: elegantHtml,
        success: function(layers, index) {
            if (historyData) {
                // 有历史缓存，直接渲染还原数据
                $("#sp-sys-loader").hide();
                $("#sp-sys-table").show();
                if (historyData.os) $("#sp-os").text(historyData.os).attr('title', historyData.os);
                
                if (historyData.cpu) {
                    var cpuRaw = historyData.cpu;
                    var cpuModel = cpuRaw;
                    var cpuDetail = '';
                    if (cpuRaw.indexOf(' @ ') > -1) {
                        var parts = cpuRaw.split(' @ ');
                        cpuModel = parts[0].trim();
                        cpuDetail = parts[1].trim();
                    } else if (cpuRaw.indexOf('@') > -1) {
                        var parts = cpuRaw.split('@');
                        cpuModel = parts[0].trim();
                        cpuDetail = parts[1].trim();
                    }
                    
                    if (cpuDetail) {
                        var cleanDetail = cpuDetail.replace('(', '').replace(')', '');
                        var detailParts = cleanDetail.split(' ');
                        if (detailParts.length >= 2) {
                            cpuDetail = t('index.cpu_freq_cores', [detailParts[0], detailParts[1]], '主频 ' + detailParts[0] + ' | 核心数 ' + detailParts[1]);
                        } else {
                            cpuDetail = cleanDetail;
                        }
                        $("#sp-cpu-detail").text(cpuDetail).show();
                    } else {
                        $("#sp-cpu-detail").hide();
                    }
                    $("#sp-cpu-model").text(cpuModel).attr('title', cpuRaw);
                }
                if (historyData.mem) $("#sp-mem").text(formatMemString(historyData.mem));
                if (historyData.disk) $("#sp-disk").text(formatDiskSizeString(historyData.disk));
                
                // 还原磁盘IO
                if (historyData.write_speed) {
                    var cleanedWrite = cleanDiskSpeed(historyData.write_speed);
                    $("#sp-io-loader").hide();
                    $("#sp-io-container").show();
                    $("#sp-write-val").text(cleanedWrite);
                    var wSpeed = parseFloat(cleanedWrite);
                    var wPercent = Math.min(100, Math.round((wSpeed / 600) * 100));
                    if (cleanedWrite.indexOf('GB/s') > -1) wPercent = 100;
                    $("#sp-write-bar").css('width', wPercent + '%');
                }
                
                if (historyData.read_speed) {
                    var cleanedRead = cleanDiskSpeed(historyData.read_speed);
                    $("#sp-read-val").text(cleanedRead).css('color', '#20a53a');
                    var rSpeed = parseFloat(cleanedRead);
                    var rPercent = Math.min(100, Math.round((rSpeed / 800) * 100));
                    if (cleanedRead.indexOf('GB/s') > -1) rPercent = 100;
                    $("#sp-read-bar").css('width', rPercent + '%');
                }
                
                // 还原云节点
                if (historyData.nodes) {
                    Object.keys(historyData.nodes).forEach(function(nodeName) {
                        var node = historyData.nodes[nodeName];
                        var $row = $('.node-row[data-node="' + nodeName + '"]');
                        if ($row.length > 0) {
                            if (node.status === 'finished') {
                                $row.find('.node-icon').attr('class', 'node-icon glyphicon glyphicon-ok-sign').css({
                                    'animation': '',
                                    'color': '#20a53a'
                                });
                                $row.find('.node-speed').text(node.speed).css('color', '#20a53a');
                                $row.css({
                                    'background': 'rgba(32,165,58,0.05)',
                                    'border-color': 'rgba(32,165,58,0.2)'
                                });
                            } else if (node.status === 'failed') {
                                $row.find('.node-icon').attr('class', 'node-icon glyphicon glyphicon-remove-sign').css({
                                    'animation': '',
                                    'color': '#ef4444'
                                });
                                $row.find('.node-speed').text(t('index.timeout_failed', '超时/失败')).css('color', '#ef4444');
                                $row.css({
                                    'background': 'rgba(239,68,68,0.03)',
                                    'border-color': 'rgba(239,68,68,0.15)'
                                });
                            } else if (node.status === 'skipped') {
                                $row.find('.node-speed').text(t('index.skipped', '已跳过')).css('color', '#94a3b8');
                                $row.find('.node-icon').attr('class', 'node-icon glyphicon glyphicon-ban-circle').css({
                                    'animation': '',
                                    'color': '#94a3b8'
                                });
                            }
                        }
                    });
                }
                
                // 历史记录下，默认展示再次测试按钮
                $("#btn-re-test").show();
            } else {
                // 无历史缓存，直接触发一次全新的真实测速
                startRealNewTest();
            }
        }
    });
}

// 轮询并渲染测速日志
function runLogPolling(log_path) {
    var speedTimer = setInterval(function() {
        if ($("#speed_log_lst").length < 1) {
            clearInterval(speedTimer);
            return;
        }
        
        $.post('/files/get_last_body', { path: log_path, line: '150' }, function(res) {
            if (res.status && res.data) {
                $("#speed_log_lst").html(res.data);
                
                var data = parseSpeedLog(res.data);
                
                // 渲染系统配置
                if (data.os || data.cpu || data.mem || data.disk) {
                    $("#sp-sys-loader").hide();
                    $("#sp-sys-table").show();
                    if (data.os) $("#sp-os").text(data.os).attr('title', data.os);
                    if (data.cpu) {
                        var cpuRaw = data.cpu;
                        var cpuModel = cpuRaw;
                        var cpuDetail = '';
                        if (cpuRaw.indexOf(' @ ') > -1) {
                            var parts = cpuRaw.split(' @ ');
                            cpuModel = parts[0].trim();
                            cpuDetail = parts[1].trim();
                        } else if (cpuRaw.indexOf('@') > -1) {
                            var parts = cpuRaw.split('@');
                            cpuModel = parts[0].trim();
                            cpuDetail = parts[1].trim();
                        }
                        
                        if (cpuDetail) {
                            var cleanDetail = cpuDetail.replace('(', '').replace(')', '');
                            var detailParts = cleanDetail.split(' ');
                            if (detailParts.length >= 2) {
                                cpuDetail = t('index.cpu_freq_cores', [detailParts[0], detailParts[1]], '主频 ' + detailParts[0] + ' | 核心数 ' + detailParts[1]);
                            } else {
                                cpuDetail = cleanDetail;
                            }
                            $("#sp-cpu-detail").text(cpuDetail).show();
                        } else {
                            $("#sp-cpu-detail").hide();
                        }
                        $("#sp-cpu-model").text(cpuModel).attr('title', cpuRaw);
                    }
                    if (data.mem) $("#sp-mem").text(formatMemString(data.mem));
                    if (data.disk) $("#sp-disk").text(formatDiskSizeString(data.disk));
                }
                
                // 磁盘IO渲染
                if (data.write_speed) {
                    var cleanedWrite = cleanDiskSpeed(data.write_speed);
                    $("#sp-io-loader").hide();
                    $("#sp-io-container").show();
                    $("#sp-write-val").text(cleanedWrite);
                    var wSpeed = parseFloat(cleanedWrite);
                    var wPercent = Math.min(100, Math.round((wSpeed / 600) * 100));
                    if (cleanedWrite.indexOf('GB/s') > -1) wPercent = 100;
                    $("#sp-write-bar").css('width', wPercent + '%');
                }
                
                if (data.read_speed) {
                    var cleanedRead = cleanDiskSpeed(data.read_speed);
                    $("#sp-read-val").text(cleanedRead).css('color', '#20a53a');
                    var rSpeed = parseFloat(cleanedRead);
                    var rPercent = Math.min(100, Math.round((rSpeed / 800) * 100));
                    if (cleanedRead.indexOf('GB/s') > -1) rPercent = 100;
                    $("#sp-read-bar").css('width', rPercent + '%');
                } else if (data.write_speed) {
                    $("#sp-read-val").text(t('index.testing', '测试中...')).css('color', '#94a3b8');
                }
                
                // 节点状态渲染
                Object.keys(data.nodes).forEach(function(nodeName) {
                    var node = data.nodes[nodeName];
                    var $row = $('.node-row[data-node="' + nodeName + '"]');
                    if ($row.length > 0) {
                        if (node.status === 'running') {
                            $row.find('.node-icon').attr('class', 'node-icon glyphicon glyphicon-refresh').css({
                                'animation': 'spin 1.2s linear infinite',
                                'color': '#20a53a'
                            });
                            $row.find('.node-speed').text(node.speed).css('color', '#20a53a');
                            $row.css({
                                'background': 'rgba(32,165,58,0.03)',
                                'border-color': 'rgba(32,165,58,0.15)'
                            });
                        } else if (node.status === 'finished') {
                            $row.find('.node-icon').attr('class', 'node-icon glyphicon glyphicon-ok-sign').css({
                                'animation': '',
                                'color': '#20a53a'
                            });
                            $row.find('.node-speed').text(node.speed).css('color', '#20a53a');
                            $row.css({
                                'background': 'rgba(32,165,58,0.05)',
                                'border-color': 'rgba(32,165,58,0.2)'
                            });
                        } else if (node.status === 'failed') {
                            $row.find('.node-icon').attr('class', 'node-icon glyphicon glyphicon-remove-sign').css({
                                'animation': '',
                                'color': '#ef4444'
                            });
                            $row.find('.node-speed').text(t('index.timeout_failed', '超时/失败')).css('color', '#ef4444');
                            $row.css({
                                'background': 'rgba(239,68,68,0.03)',
                                'border-color': 'rgba(239,68,68,0.15)'
                            });
                        }
                    }
                });
                
                // 判断结束
                if (res.data.indexOf('测速完毕') > -1 || res.data.indexOf('结束时间:') > -1) {
                    clearInterval(speedTimer);
                    $('.node-row').each(function() {
                        var nodeName = $(this).attr('data-node');
                        var txt = $(this).find('.node-speed').text();
                        if (txt === '排队中' || txt === '等待中' || txt === t('index.queuing', '排队中') || txt === t('index.waiting', '等待中...')) {
                            $(this).find('.node-speed').text(t('index.skipped', '已跳过')).css('color', '#94a3b8');
                            $(this).find('.node-icon').attr('class', 'node-icon glyphicon glyphicon-ban-circle').css('color', '#94a3b8');
                            data.nodes[nodeName] = { status: 'skipped', speed: t('index.skipped', '已跳过') };
                        }
                    });
                    
                    // 序列化测速完毕的真实数据并持久化到浏览器 localStorage
                    localStorage.setItem('bt_speed_test_result', JSON.stringify(data));
                    $("#btn-re-test").fadeIn(300);
                }
            }
        }, 'json');
    }, 1000);
}


function parseSpeedLog(logText) {
    var data = {
        cpu: '',
        mem: '',
        disk: '',
        os: '',
        write_speed: '',
        read_speed: '',
        nodes: {}
    };
    
    var lines = logText.split('\n');
    for (var i = 0; i < lines.length; i++) {
        var line = lines[i].trim();
        
        if (line.indexOf('CPU 型号:') > -1) {
            data.cpu = line.replace('CPU 型号:', '').trim();
        } else if (line.indexOf('物理内存:') > -1) {
            data.mem = line.replace('物理内存:', '').trim();
        } else if (line.indexOf('硬盘分区:') > -1) {
            data.disk = line.replace('硬盘分区:', '').trim();
        } else if (line.indexOf('操作系统:') > -1) {
            data.os = line.replace('操作系统:', '').trim();
        } else if (line.indexOf('磁盘写入速度:') > -1) {
            data.write_speed = cleanDiskSpeed(line.replace('磁盘写入速度:', '').trim());
        } else if (line.indexOf('磁盘读取速度:') > -1) {
            data.read_speed = cleanDiskSpeed(line.replace('磁盘读取速度:', '').trim());
        } else if (line.indexOf('-> 节点:') > -1 || line.indexOf('-&gt; 节点:') > -1) {
            var nodePart = line.replace('-> 节点:', '').replace('-&gt; 节点:', '').trim();
            var parts = nodePart.split('...');
            if (parts.length >= 1) {
                var nodeName = parts[0].trim();
                var nodeStatus = 'running';
                var nodeSpeed = '下载中...';
                if (parts.length >= 2 && parts[1].trim() !== '') {
                    var val = parts[1].trim();
                    if (val.indexOf('正在测试') > -1 || val.indexOf('测试中') > -1) {
                        nodeStatus = 'running';
                        nodeSpeed = '下载中...';
                    } else if (val.indexOf('连接超时') > -1 || val.indexOf('失败') > -1) {
                        nodeStatus = 'failed';
                        nodeSpeed = '超时/失败';
                    } else {
                        nodeStatus = 'finished';
                        nodeSpeed = val;
                    }
                }
                data.nodes[nodeName] = { status: nodeStatus, speed: nodeSpeed };
            }
        }
    }
    return data;
}

// 获取 IP 归属地缓存（localStorage，有效期 30 天，且自动过滤未知脏缓存）
function getIpLocationFromCache(ip) {
    if (!ip) return null;
    try {
        var cacheStr = localStorage.getItem('bt_ip_loc_cache');
        if (cacheStr) {
            var cache = JSON.parse(cacheStr);
            var item = cache[ip];
            if (item && item.loc && (Date.now() - (item.t || 0) < 30 * 86400000)) {
                // 若历史缓存为“未知归属地”或“未知”，视为失效并重新向后端拉取
                if (item.loc === '未知归属地' || item.loc === '未知' || item.loc === '海外/未知') {
                    return null;
                }
                return item.loc;
            }
        }
    } catch (e) {}
    return null;
}

// 保存 IP 归属地到 localStorage
function saveIpLocationToCache(ip, loc) {
    if (!ip || !loc) return;
    // 若解析为未知归属地，不写入长期缓存，留待下一次重试自愈
    if (loc === '未知归属地' || loc === '未知' || loc === '海外/未知') return;
    try {
        var cache = {};
        var cacheStr = localStorage.getItem('bt_ip_loc_cache');
        if (cacheStr) {
            cache = JSON.parse(cacheStr);
        }
        cache[ip] = { loc: loc, t: Date.now() };
        localStorage.setItem('bt_ip_loc_cache', JSON.stringify(cache));
    } catch (e) {}
}

// 异步按需拉取公网 IP 归属地并更新缓存与视图
function fetchAndRenderIpLocations(ipsToFetch) {
    if (!ipsToFetch || ipsToFetch.length === 0) return;
    var uniqueIps = Array.from(new Set(ipsToFetch));
    for (var i = 0; i < uniqueIps.length; i++) {
        (function(targetIp) {
            $.post('/get_ip_location', { ip: targetIp }, function(res) {
                if (res && res.status && res.data && res.data.location) {
                    var loc = res.data.location;
                    saveIpLocationToCache(targetIp, loc);
                    // 局部更新视图中所有该 IP 的位置占位符
                    var $targets = $('[data-ip-loc="' + targetIp + '"]');
                    $targets.text(loc).attr('title', loc).removeClass('ip-loc-pending').addClass('ip-loc-text');
                }
            }, 'json').fail(function() {
                var $targets = $('[data-ip-loc="' + targetIp + '"]');
                $targets.text(t('index.ip_type_public', '公网接入')).removeClass('ip-loc-pending');
            });
        })(uniqueIps[i]);
    }
}

// 客户端本地时区时间转换格式化 (根据用户浏览器所在时区动态格式化 YYYY-MM-DD HH:mm:ss)
function formatClientLocalTime(timestamp, fallbackStr) {
    if (!timestamp) return fallbackStr || '-';
    try {
        var ts = parseInt(timestamp, 10);
        if (isNaN(ts) || ts <= 0) return fallbackStr || '-';
        if (ts < 10000000000) ts = ts * 1000;
        
        var date = new Date(ts);
        if (isNaN(date.getTime())) return fallbackStr || '-';
        
        var y = date.getFullYear();
        var m = (date.getMonth() + 1 < 10 ? '0' : '') + (date.getMonth() + 1);
        var d = (date.getDate() < 10 ? '0' : '') + date.getDate();
        var h = (date.getHours() < 10 ? '0' : '') + date.getHours();
        var min = (date.getMinutes() < 10 ? '0' : '') + date.getMinutes();
        var s = (date.getSeconds() < 10 ? '0' : '') + date.getSeconds();
        
        return y + '-' + m + '-' + d + ' ' + h + ':' + min + ':' + s;
    } catch (e) {
        return fallbackStr || '-';
    }
}

// 登录记录：网络归属地多语言格式化
function formatLoginIpType(item) {
    if (!item) return '-';
    var key = item.ip_type_key;
    if (!key) {
        if (item.ip_type === '本地回环') key = 'loopback';
        else if (item.ip_type === '局域网内网' || item.ip_type === '局域网') key = 'lan';
        else if (item.ip_type === '公网接入') key = 'public';
    }
    if (key === 'loopback') return t('index.ip_type_loopback', '本地回环');
    if (key === 'lan') return t('index.ip_type_lan', '局域网内网');
    if (key === 'public') return t('index.ip_type_public', '公网接入');
    return item.location || item.ip_type || t('index.lan_network', '局域网');
}

// 登录记录：详情说明多语言格式化
function formatLoginDetails(item) {
    if (!item) return '-';
    if (item.details_key) {
        return t('index.' + item.details_key, item.details || '-');
    }
    var detailMap = {
        'Web密码登录': t('index.login_details_web', 'Web密码登录'),
        'SSH终端登录': t('index.login_details_ssh', 'SSH终端登录'),
        '2FA二次验证': t('index.login_details_2fa', '2FA二次验证'),
        '安全入口快捷': t('index.login_details_entrance', '安全入口快捷'),
        '验证码错误': t('index.login_details_captcha_err', '验证码错误'),
        '密码错误': t('index.login_details_password_err', '密码错误'),
        '当前活跃会话': t('index.login_details_active_session', '当前活跃会话')
    };
    return (item.details && detailMap[item.details]) ? detailMap[item.details] : (item.details || '-');
}

// 渲染首页右下角最近登录微表格
function renderRecentLoginsTable(data) {
    if (!data) return;
    if (data.current_ip) {
        $('#recentLoginCurrentIp').text(data.current_ip);
    }
    var list = data.list || [];
    if (list.length === 0) {
        $('#recentLoginsTableBody').html('<div class="text-center c9" style="padding: 8px 0; font-size: 11px;">' + t('index.no_login_logs', '暂无登录记录') + '</div>');
        return;
    }

    var html = '<table class="table recent-logins-table">';
    html += '<thead><tr>';
    html += '<th style="width: 55px;">' + t('public.status', '状态') + '</th>';
    html += '<th style="width: 55px;">' + t('index.method', '方式') + '</th>';
    html += '<th>' + t('index.login_ip', '登录IP') + '</th>';
    html += '<th style="width: 110px;">' + t('index.location', '归属地') + '</th>';
    html += '<th style="text-align: right; width: 130px;">' + t('index.login_time', '登录时间') + '</th>';
    html += '</tr></thead><tbody>';

    var ipsToQuery = [];

    for (var i = 0; i < list.length; i++) {
        var item = list[i];
        var isSuccess = (item.status === 'success');
        var statusBadge = isSuccess 
            ? '<span class="login-tag login-tag-success"><span class="tag-dot"></span>' + t('index.success', '成功') + '</span>'
            : '<span class="login-tag login-tag-fail"><span class="tag-dot"></span>' + t('index.fail', '失败') + '</span>';
        
        var formattedDetails = formatLoginDetails(item);
        var methodBadge = (item.method === 'SSH')
            ? '<span class="login-method-badge method-ssh" title="' + formattedDetails + '">SSH</span>'
            : '<span class="login-method-badge method-web" title="' + formattedDetails + '">Web</span>';

        var currentMark = item.is_current 
            ? '<span class="login-curr-tag">' + t('index.current_session', '本次') + '</span>' 
            : '';

        // 归属地计算与本地缓存
        var locationHtml = '';
        if (item.is_local) {
            var locText = formatLoginIpType(item);
            locationHtml = '<span class="f11 c9" title="' + locText + '">' + locText + '</span>';
        } else {
            var cachedLoc = getIpLocationFromCache(item.ip);
            if (cachedLoc) {
                locationHtml = '<span class="f11 c6 ip-loc-text" data-ip-loc="' + item.ip + '" title="' + cachedLoc + '">' + cachedLoc + '</span>';
            } else {
                locationHtml = '<span class="f11 c9 ip-loc-pending" data-ip-loc="' + item.ip + '">' + t('index.querying', '查询中...') + '</span>';
                ipsToQuery.push(item.ip);
            }
        }

        var localDisplayTime = formatClientLocalTime(item.timestamp, item.log_time);
        var timeTitle = t('index.client_time', '客户端时间: ') + localDisplayTime + (item.log_time ? '\n' + t('index.server_time', '服务器时间: ') + item.log_time : '');

        html += '<tr>';
        html += '<td>' + statusBadge + '</td>';
        html += '<td>' + methodBadge + '</td>';
        html += '<td><span class="login-ip-code">' + (item.ip || '-') + '</span>' + currentMark + '</td>';
        html += '<td>' + locationHtml + '</td>';
        html += '<td style="text-align: right;" class="c9 f11" title="' + timeTitle + '">' + localDisplayTime + '</td>';
        html += '</tr>';
    }
    html += '</tbody></table>';

    $('#recentLoginsTableBody').html(html);

    // 异步查询未缓存的公网 IP 归属地
    if (ipsToQuery.length > 0) {
        fetchAndRenderIpLocations(ipsToQuery);
    }

    // 保持左侧安全模块高度与右侧登录记录完全等高
    if (window.btSecurityCenter && typeof btSecurityCenter.syncHeight === 'function') {
        btSecurityCenter.syncHeight();
    }
}

// 获取并渲染首页右下角最近 2 次登录记录 (SWR 会话缓存机制：切菜单秒开 + 60s 智能冷却)
function getRecentLogins(forceRefresh) {
    var langSuffix = (window.getCookie && getCookie('yf_lang')) || (window.CONFIG && CONFIG.LANG) || 'default';
    var CACHE_KEY = 'bt_recent_logins_cache_' + langSuffix;
    var TTL = 60 * 1000; // 60秒智能冷却
    var cachedData = null;
    var lastTime = 0;

    try {
        var raw = sessionStorage.getItem(CACHE_KEY);
        if (raw) {
            var parsed = JSON.parse(raw);
            if (parsed && parsed.data) {
                cachedData = parsed.data;
                lastTime = parsed.t || 0;
            }
        }
    } catch (e) {}

    // 1. 若有会话缓存，第一时间 0ms 瞬间渲染（切换菜单时实现 0 延迟秒开，无闪烁）
    if (cachedData) {
        renderRecentLoginsTable(cachedData);
    }

    // 2. 检查是否处于冷却期内（且非强制刷新）
    var now = Date.now();
    if (!forceRefresh && cachedData && (now - lastTime < TTL)) {
        // 在 60 秒有效期内直接复用缓存，不再向后端发送请求
        return;
    }

    // 3. 超过冷却期或无缓存时，发起网络请求
    $.post('/get_recent_logins', { limit: 2 }, function(rdata) {
        if (!rdata || !rdata.status) {
            if (!cachedData) {
                $('#recentLoginsTableBody').html('<div class="text-center c9" style="padding: 8px 0; font-size: 11px;">' + t('index.no_login_logs', '暂无登录记录') + '</div>');
            }
            return;
        }
        var data = rdata.data || {};
        try {
            sessionStorage.setItem(CACHE_KEY, JSON.stringify({
                data: data,
                t: Date.now()
            }));
        } catch (e) {}

        renderRecentLoginsTable(data);
    }, 'json').fail(function() {
        if (!cachedData) {
            $('#recentLoginsTableBody').html('<div class="text-center c9" style="padding: 8px 0; font-size: 11px;">' + t('public.fetch_fail_retry', '获取失败，请稍后重试') + '</div>');
        }
    });
}

// 弹窗展示全部登录记录 (支持分页与多维筛选)
function showAllLoginLogs() {
    var modalHtml = '<div class="pd15 all-login-logs-modal" style="padding: 15px 20px;">\
        <div class="tootls_group" style="display: flex;flex-wrap:wrap; justify-content: space-between; align-items: center; margin-bottom: 12px;">\
            <div style="display: flex; align-items: center; gap: 8px;">\
                <span class="f12 c6">' + t('index.status_filter', '状态筛选:') + '</span>\
                <select id="loginLogStatusFilter" class="bt-input-text" style="height: 28px; font-size: 12px; padding: 2px 8px; border-radius: 3px;">\
                    <option value="all">' + t('index.all_status', '全部状态') + '</option>\
                    <option value="success">' + t('index.success', '成功') + '</option>\
                    <option value="fail">' + t('index.fail', '失败') + '</option>\
                </select>\
                <span class="f12 c6" style="margin-left: 8px;">' + t('index.method_filter', '方式筛选:') + '</span>\
                <select id="loginLogMethodFilter" class="bt-input-text" style="height: 28px; font-size: 12px; padding: 2px 8px; border-radius: 3px;">\
                    <option value="all">' + t('index.all_methods', '全部方式') + '</option>\
                    <option value="web">Web</option>\
                    <option value="ssh">SSH</option>\
                </select>\
            </div>\
            <div>\
                <button type="button" class="btn btn-default btn-sm" onclick="getAllLoginLogs(1);" title="' + t('logs.refresh_logs', '刷新日志') + '">\
                    <span class="glyphicon glyphicon-refresh" style="margin-right: 4px; font-size: 11px;"></span>' + t('public.refresh', '刷新') + '\
                </button>\
            </div>\
        </div>\
        <div class="divtable" style="max-height: 380px; min-height: 330px; overflow-y: auto;">\
            <table class="table table-hover" id="allLoginLogsTable" style="margin-bottom: 0;">\
                <thead>\
                    <tr>\
                        <th style="width: 65px;">' + t('public.status', '状态') + '</th>\
                        <th style="width: 65px;">' + t('index.method', '方式') + '</th>\
                        <th style="width: 140px;">' + t('index.login_ip', '登录IP') + '</th>\
                        <th style="width: 120px;">' + t('index.location', '归属地') + '</th>\
                        <th>' + t('logs.details', '详情') + '</th>\
                        <th style="text-align: right; width: 140px;">' + t('index.login_time', '登录时间') + '</th>\
                    </tr>\
                </thead>\
                <tbody id="allLoginLogsList">\
                    <tr><td colspan="6" class="text-center c9" style="padding: 35px 0;"><img src="/static/img/ings.gif" style="margin-right: 4px;"> ' + t('index.loading_logs', '正在获取日志...') + '</td></tr>\
                </tbody>\
            </table>\
        </div>\
        <div id="allLoginLogsPage" class="page" style="margin-top: 12px; text-align: right;"></div>\
    </div>';

    layer.open({
        type: 1,
        title: t('index.login_audit_title', '登录记录审计'),
        area: ['780px', '530px'],
        closeBtn: 1,
        shadeClose: false,
        content: modalHtml,
        success: function() {
            $('#loginLogStatusFilter, #loginLogMethodFilter').on('change', function() {
                getAllLoginLogs(1);
            });
            getAllLoginLogs(1);
        }
    });
}

// 分页拉取登录记录
function getAllLoginLogs(page) {
    var p = page || 1;
    var status = $('#loginLogStatusFilter').val() || 'all';
    var method = $('#loginLogMethodFilter').val() || 'all';

    $('#allLoginLogsList').html('<tr><td colspan="6" class="text-center c9" style="padding: 30px 0;"><img src="/static/img/ings.gif" style="margin-right: 4px;"> ' + t('public.loading', '正在加载...') + '</td></tr>');

    $.post('/get_recent_logins', {
        p: p,
        limit: 10,
        status: status,
        method: method,
        tojs: 'getAllLoginLogs'
    }, function(rdata) {
        if (!rdata || !rdata.status) {
            $('#allLoginLogsList').html('<tr><td colspan="6" class="text-center c9" style="padding: 25px 0;">' + t('index.no_login_logs', '暂无登录记录') + '</td></tr>');
            $('#allLoginLogsPage').html('');
            return;
        }

        var data = rdata.data || {};
        var list = data.list || [];
        if (list.length === 0) {
            $('#allLoginLogsList').html('<tr><td colspan="6" class="text-center c9" style="padding: 25px 0;">' + t('index.no_matching_logs', '未找到符合条件的登录记录') + '</td></tr>');
            $('#allLoginLogsPage').html('');
            return;
        }

        var tbodyHtml = '';
        var ipsToQuery = [];

        for (var i = 0; i < list.length; i++) {
            var item = list[i];
            var isSuccess = (item.status === 'success');
            var statusBadge = isSuccess 
                ? '<span class="login-tag login-tag-success"><span class="tag-dot"></span>' + t('index.success', '成功') + '</span>'
                : '<span class="login-tag login-tag-fail"><span class="tag-dot"></span>' + t('index.fail', '失败') + '</span>';
            
            var methodBadge = (item.method === 'SSH')
                ? '<span class="login-method-badge method-ssh">SSH</span>'
                : '<span class="login-method-badge method-web">Web</span>';

            var currentMark = item.is_current 
                ? '<span class="login-curr-tag">' + t('index.current_session', '本次') + '</span>' 
                : '';

            var locationHtml = '';
            if (item.is_local) {
                var locText = formatLoginIpType(item);
                locationHtml = '<span class="f12 c9" title="' + locText + '">' + locText + '</span>';
            } else {
                var cachedLoc = getIpLocationFromCache(item.ip);
                if (cachedLoc) {
                    locationHtml = '<span class="f12 c6 ip-loc-text" data-ip-loc="' + item.ip + '" title="' + cachedLoc + '">' + cachedLoc + '</span>';
                } else {
                    locationHtml = '<span class="f12 c9 ip-loc-pending" data-ip-loc="' + item.ip + '">' + t('index.querying', '查询中...') + '</span>';
                    ipsToQuery.push(item.ip);
                }
            }

            var formattedDetails = formatLoginDetails(item);
            var localDisplayTime = formatClientLocalTime(item.timestamp, item.log_time);
            var timeTitle = t('index.client_time', '客户端时间: ') + localDisplayTime + (item.log_time ? '\n' + t('index.server_time', '服务器时间: ') + item.log_time : '');

            tbodyHtml += '<tr>';
            tbodyHtml += '<td>' + statusBadge + '</td>';
            tbodyHtml += '<td>' + methodBadge + '</td>';
            tbodyHtml += '<td><span class="login-ip-code">' + (item.ip || '-') + '</span>' + currentMark + '</td>';
            tbodyHtml += '<td>' + locationHtml + '</td>';
            tbodyHtml += '<td><span class="f12 c6" title="' + formattedDetails + '">' + formattedDetails + '</span></td>';
            tbodyHtml += '<td style="text-align: right;" class="c9 f12" title="' + timeTitle + '">' + localDisplayTime + '</td>';
            tbodyHtml += '</tr>';
        }

        $('#allLoginLogsList').html(tbodyHtml);
        $('#allLoginLogsPage').html(data.page || '');

        if (ipsToQuery.length > 0) {
            fetchAndRenderIpLocations(ipsToQuery);
        }
    }, 'json').fail(function() {
        $('#allLoginLogsList').html('<tr><td colspan="6" class="text-center c9" style="padding: 25px 0;">' + t('public.fetch_fail_retry', '获取失败，请稍后重试') + '</td></tr>');
        $('#allLoginLogsPage').html('');
    });
}

// 首页软件状态即时刷新（带旋转动画与触觉反馈）
function refreshIndexSoft(el) {
    var $btn = $(el || '.soft-refresh-btn');
    $btn.addClass('rotating');
    
    // 清除本地前端缓存以保证拉取最新后端数据
    try {
        localStorage.removeItem('index_soft_cache_html');
        localStorage.removeItem('index_soft_cache_html_v3');
    } catch(e) {}

    if (typeof indexSoft === 'function') {
        indexSoft(function() {
            setTimeout(function() {
                $btn.removeClass('rotating');
            }, 400);
        });
        setTimeout(function() {
            $btn.removeClass('rotating');
        }, 800);
    } else {
        setTimeout(function() {
            $btn.removeClass('rotating');
        }, 400);
    }
}
// =====================================================================================
// P0-2：首页「PHP 安全基线」告警卡片
//
// 背景：面板以前只显示 PHP 的**大版本目录名**（82 / 83 / 84），用户看不出自己跑的是
// 8.2.30 还是 8.2.35；而 CVE-2026-109618/109619 只有 8.2.35 / 8.3.36 / 8.4.27 / 8.5.12
// 起才修。本卡片把「已装小版本 vs 安全基线」直接摆到首页，并给出一键升级入口。
//
// 数据来自 /get_php_security_status（优先读每日巡检快照，见 panel_task.py）。
// 三态口径（后端已定，前端只呈现）：
//   empty -> 未检测到 PHP，不告警，只显示空态；
//   ok    -> 全部达标（apt/yum 渠道按回移补丁标记判，不按上游数字判危）；
//   alarm -> 有风险，红色危险条 + 逐条升级入口。
// =====================================================================================

// PHP 安全卡片用到的状态 -> i18n 键
var PHP_SEC_STATUS_KEYS = {
    need_upgrade: 'index.php_sec_need_upgrade',
    backport_missing: 'index.php_sec_backport_missing',
    backport_unverified: 'index.php_sec_backport_unverified',
    no_official_fix: 'index.php_sec_no_official_fix',
    unknown: 'index.php_sec_unknown_version'
};

function phpSecEscape(s) {
    if (window.YfI18n && typeof YfI18n.escapeHtml === 'function') {
        return YfI18n.escapeHtml(s);
    }
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function phpSecChannelLabel(channel) {
    if (channel === 'src') return 'compiled';
    return channel || '';
}

// 渲染单条 PHP 实例（版本 / 结论 / 基线 / 迁移建议或升级入口）
function phpSecRenderItem(item) {
    var version = phpSecEscape(item.version || '-');
    var branch = phpSecEscape(item.branch || '');
    var floor = item.floor ? (t('index.php_sec_baseline', '基线') + ' ' + phpSecEscape(item.floor)) : '';
    var key = PHP_SEC_STATUS_KEYS[item.status] || '';
    var args = [item.migrate_to || ''];
    var statusText = key ? t(key, args, item.text || '') : '';
    var color = (item.status === 'ok') ? '#20a53a' : '#ff2020';
    var isUpgrading = !!item.upgrading;
    try {
        if (sessionStorage.getItem('php_upgrading_' + branch)) {
            isUpgrading = true;
        }
    } catch(e) {}
    if (isUpgrading) {
        statusText = t('index.php_sec_upgrading_notice', '后台编译升级中（约需15~30分钟）...');
        color = '#fa8c16';
    }
    var html = '<div class="php-sec-item" style="display:flex; align-items:center; gap:10px; padding:6px 0; border-top:1px dashed var(--border-color, #edf2f7); font-size:12px;">';
    html += '<span class="php-sec-branch" style="font-weight:600; min-width:104px;">PHP ' + branch +
        ' <span class="c9 f11">(' + phpSecEscape(phpSecChannelLabel(item.channel)) + ')</span></span>';
    html += '<span class="php-sec-version" style="font-family: Consolas, monospace; min-width:76px;">' + version + '</span>';
    if (statusText) {
        html += '<span class="php-sec-status" style="color:' + color + ';">' + phpSecEscape(statusText) + '</span>';
    }
    if (floor) {
        html += '<span class="c9 f11">' + floor + '</span>';
    }
    if (isUpgrading) {
        html += '<span class="f11" style="margin-left:auto; color:#fa8c16; font-weight:600;">' +
            '<span class="glyphicon glyphicon-refresh php-sec-spin" style="margin-right:4px;"></span>' +
            (item.upgrading_target ? t('index.php_sec_building_target', [item.upgrading_target], '正在构建 ' + phpSecEscape(item.upgrading_target)) : phpSecEscape(t('index.php_sec_building', '正在构建中...'))) +
            '</span>' +
            '<a class="btlink f11" style="margin-left:8px;" href="javascript:;" onclick="messageBox();" title="' + phpSecEscape(t('index.php_sec_view_log', '查看编译实时日志')) + '">' +
            '[' + phpSecEscape(t('public.execution_log', '执行日志')) + ']</a>';
    } else if (item.migrate_to) {
        // 可点击：跳到「软件商店」里这个 PHP 版本的那一行并打开管理面板，
        // 用户在那里直接点卸载（官方无修复，唯一出路就是卸了换 8.2+）。
        var adviceText = t('index.php_sec_migrate_advice', args, '');
        var storeUrl = '/plugins/index?soft_type=0&soft_search=php'
            + '&soft_name=' + encodeURIComponent(item.plugin || '')
            + '&soft_version=' + encodeURIComponent(item.branch || '');
        // 直接用普通链接跳转：不需要确认，也避免把一个 URL 拼进 inline onclick
        html += '<a class="f11 php-sec-migrate" href="' + phpSecEscape(storeUrl) + '"' +
            ' style="margin-left:auto; color:#fa8c16; font-weight:600; cursor:pointer; text-decoration:underline;"' +
            ' title="' + phpSecEscape(adviceText) + '">' +
            phpSecEscape(adviceText) + '</a>';
    } else if (item.upgrade_hint && item.upgrade_hint !== 'no_fix') {
        html += '<a class="btlink f11" style="margin-left:auto;" href="javascript:;"' +
            ' data-php-sec-branch="' + branch + '"' +
            ' data-php-sec-plugin="' + phpSecEscape(item.plugin || '') + '"' +
            ' onclick="upgradePhpToBaseline(this)">' +
            phpSecEscape(t('index.php_sec_upgrade', '升级到安全版本')) + '</a>';
    } else if (item.upgrade_hint === 'no_fix') {
        html += '<span class="f11" style="margin-left:auto; color:#ff2020;">' +
            phpSecEscape(t('index.php_sec_no_official_fix', '该分支无官方安全修复，禁止公网使用')) + '</span>';
    }
    html += '</div>';
    return html;
}

function phpSecRenderCard(data) {
    var $card = $('#phpSecCard');
    var $body = $('#phpSecBody');
    if (!$card.length || !$body.length) return;
    if (!data) {
        $card.hide();
        return;
    }
    var items = data.items || [];
    var meta = [];
    if (data.baseline_date) {
        meta.push(t('index.php_sec_baseline_date', '基线表日期') + ': ' + data.baseline_date);
    }
    if (data.offline) {
        meta.push(t('index.php_sec_offline', '未联网，使用内置基线表'));
    }
    if (data.scan_time_text) {
        meta.push(t('index.php_sec_scan_time', '巡检时间') + ': ' + data.scan_time_text);
    }
    $('#phpSecMeta').text(meta.length ? '（' + meta.join(' · ') + '）' : '');

    var html = '';
    if (data.state === 'empty' || items.length === 0) {
        // 三态之一：没有任何 PHP -> 不告警，只显示空态
        html = '<div class="c9 f12" style="padding:4px 0;">' +
            phpSecEscape(t('index.php_sec_empty', '未检测到已安装的 PHP')) + '</div>';
    } else if (data.state === 'alarm') {
        var danger = [];
        var safe = [];
        for (var i = 0; i < items.length; i++) {
            (items[i].alarm ? danger : safe).push(items[i]);
        }
        html += '<div class="alert alert-warning" style="background-color:#ffe0e0;border-color:#ffb0b0;color:#ff2020;margin:0 0 6px 0;padding:8px 12px;font-size:12px;">' +
            phpSecEscape(t('index.php_sec_alarm', '发现存在安全风险的 PHP 版本')) + '</div>';
        for (var d = 0; d < danger.length; d++) {
            html += phpSecRenderItem(danger[d]);
        }
        for (var s = 0; s < safe.length; s++) {
            html += phpSecRenderItem(safe[s]);
        }
    } else {
        html += '<div class="f12" style="color:#20a53a;padding:4px 0;">' +
            phpSecEscape(t('index.php_sec_ok', '全部已装 PHP 均达到安全基线')) + '</div>';
        for (var k = 0; k < items.length; k++) {
            html += phpSecRenderItem(items[k]);
        }
    }
    $body.html(html);
    // 不直接在首页大块展开，由软件模块下方的安全模块统一呈现
    $card.hide();
    if (window.btSecurityCenter && typeof window.btSecurityCenter.updatePhpStatus === 'function') {
        window.btSecurityCenter.updatePhpStatus(data);
    }
}

var _phpSecScanning = false;

function setPhpSecBtnScanning(isScanning) {
    var $btn = $('#phpSecRescanBtn');
    if (!$btn.length) return;
    if (isScanning) {
        $btn.prop('disabled', true).addClass('disabled').css('opacity', '0.75');
        $btn.html('<span class="glyphicon glyphicon-refresh php-sec-spin" style="margin-right:4px;"></span>' +
            phpSecEscape(t('index.php_sec_refresh', '再次巡检')));
    } else {
        $btn.prop('disabled', false).removeClass('disabled').css('opacity', '1');
        $btn.html(phpSecEscape(t('index.php_sec_refresh', '再次巡检')));
    }
}

// 拉取巡检结果并渲染（forceRefresh 只影响前端缓存，后端始终返回最新快照）
function getPhpSecurityStatus(forceRefresh) {
    if (forceRefresh && _phpSecScanning) {
        return;
    }
    var CACHE_KEY = 'bt_php_sec_status_cache';
    var TTL = 5 * 60 * 1000;
    var cached = null;
    var lastTime = 0;
    try {
        var raw = sessionStorage.getItem(CACHE_KEY);
        if (raw) {
            var parsed = JSON.parse(raw);
            if (parsed && parsed.data) {
                cached = parsed.data;
                lastTime = parsed.t || 0;
            }
        }
    } catch (e) {}

    if (cached) {
        if (!forceRefresh) {
            phpSecRenderCard(cached);
            if (Date.now() - lastTime < TTL) return;
        }
    }

    if (forceRefresh) {
        _phpSecScanning = true;
        setPhpSecBtnScanning(true);
    }

    $.post('/get_php_security_status', { force: forceRefresh ? 1 : 0 }, function(rdata) {
        if (!rdata || !rdata.status) {
            // 接口失败时不要把卡片当成「无风险」隐藏，明确提示失败
            var msg = (rdata && rdata.msg) ? rdata.msg : 'PHP security baseline scan failed';
            if (!cached) {
                $('#phpSecMeta').text('');
                $('#phpSecBody').html('<div class="c9 f12" style="padding:4px 0;">' +
                    phpSecEscape(msg) + '</div>');
                $('#phpSecCard').show();
            }
            if ($('#phpSecModalBody').length && !cached) {
                $('#phpSecModalBody').html('<div class="c9 f12" style="padding:4px 0;">' +
                    phpSecEscape(msg) + '</div>');
            }
            return;
        }
        var data = rdata.data || {};
        try {
            sessionStorage.setItem(CACHE_KEY, JSON.stringify({ data: data, t: Date.now() }));
        } catch (e) {}
        phpSecRenderCard(data);
    }, 'json').fail(function() {
        if (!cached) {
            var failMsg = t('public.fetch_fail_retry', '获取失败，请稍后重试');
            $('#phpSecBody').html('<div class="c9 f12" style="padding:4px 0;">' +
                phpSecEscape(failMsg) + '</div>');
            $('#phpSecCard').show();
            if ($('#phpSecModalBody').length && !$('#phpSecModalBody .php-sec-item').length) {
                $('#phpSecModalBody').html('<div class="c9 f12" style="padding:4px 0;">' +
                    phpSecEscape(failMsg) + '</div>');
            }
        }
    }).always(function() {
        if (forceRefresh) {
            _phpSecScanning = false;
            setPhpSecBtnScanning(false);
        }
    });
}

// 「升级到安全版本」：调用对应插件的一键升级入口
//   compiled -> plugins/php  submit_baseline_upgrade（投递任务，编译十几分钟，后台跑）
//   apt/yum  -> php-apt / php-yum 的 submit_baseline_upgrade（同步执行 + 回读断言）
function upgradePhpToBaseline(el) {
    var branch = $(el).attr('data-php-sec-branch') || '';
    var plugin = $(el).attr('data-php-sec-plugin') || '';
    if (!branch || !plugin) return;

    var doUpgrade = function() {
        var $el = $(el);
        if ($el.length) {
            $el.prop('disabled', true).addClass('disabled').css({ 'opacity': '0.85', 'cursor': 'not-allowed' })
                .html('<span class="glyphicon glyphicon-refresh php-sec-spin" style="margin-right:4px;"></span>' + phpSecEscape(t('index.php_sec_upgrading', '正在升级...')));
        }
        var loadT = layer.msg(t('public.getting', '正在获取中...'), { icon: 16, time: 0, shade: 0.2 });
        $.post('/plugins/run', { name: plugin, func: 'submit_baseline_upgrade', version: branch }, function(rdata) {
            if (loadT) layer.close(loadT);
            var info = null;
            if (rdata && typeof rdata.data === 'string' && rdata.data.charAt(0) === '{') {
                try { info = JSON.parse(rdata.data); } catch (e) { info = null; }
            }
            var ok = info ? !!info.status : !!(rdata && rdata.status);
            var msg = (info && info.msg) ? info.msg : ((rdata && rdata.msg) || '');
            var isBusy = !!(info && (info.busy || (info.data && info.data.busy)));

            if (isBusy) {
                // 已有任务或物理锁正在运行
                layer.msg(t('index.php_sec_already_busy', '当前版本正在后台编译升级中，请勿重复操作'), { icon: 7, time: 5000, shade: [0.3, '#000'] });
                if (plugin === 'php') {
                    try { sessionStorage.setItem('php_upgrading_' + branch, '1'); } catch (e) {}
                    if (typeof messageBox === 'function') {
                        setTimeout(function() { messageBox(); }, 800);
                    }
                }
                try { sessionStorage.removeItem('bt_php_sec_status_cache'); } catch (e) {}
                setTimeout(function() { getPhpSecurityStatus(true); }, 1200);
            } else if (ok) {
                layer.msg(t('index.php_sec_task_submitted', '升级任务已提交后台执行'), { icon: 1, time: 3500, shade: [0.3, '#000'] });
                if (plugin === 'php') {
                    try { sessionStorage.setItem('php_upgrading_' + branch, '1'); } catch (e) {}
                    if (typeof messageBox === 'function') {
                        setTimeout(function() { messageBox(); }, 800);
                    }
                }
                if (typeof getTaskCount === 'function') {
                    getTaskCount();
                }
                try { sessionStorage.removeItem('bt_php_sec_status_cache'); } catch (e) {}
                setTimeout(function() { getPhpSecurityStatus(true); }, 1200);
            } else {
                layer.msg(msg || 'ERROR', { icon: 0, time: 4000, shade: [0.3, '#000'] });
                if ($el.length) {
                    $el.prop('disabled', false).removeClass('disabled').css({ 'opacity': '1', 'cursor': 'pointer' })
                        .html(phpSecEscape(t('index.php_sec_upgrade', '升级到安全版本')));
                }
            }
        }, 'json').fail(function() {
            if (loadT) layer.close(loadT);
            layer.msg(t('public.fetch_fail_retry', '获取失败，请稍后重试'), { icon: 0, time: 2000 });
            if ($el.length) {
                $el.prop('disabled', false).removeClass('disabled').css({ 'opacity': '1', 'cursor': 'pointer' })
                    .html(phpSecEscape(t('index.php_sec_upgrade', '升级到安全版本')));
            }
        });
    };

    if (plugin === 'php') {
        var vDisplay = (branch.length === 2) ? (branch.charAt(0) + '.' + branch.charAt(1)) : branch;
        var confirmMsg = '<div style="padding:10px 5px;line-height:22px;">' +
            '<p style="font-weight:bold;color:#333;margin-bottom:8px;">' +
            '<span class="glyphicon glyphicon-info-sign" style="color:#20a53a;margin-right:6px;"></span>' +
            t('index.php_sec_confirm_question', [vDisplay], '确认将 PHP ' + phpSecEscape(vDisplay) + ' 升级到安全基线版本？') + '</p>' +
            '<p class="c9" style="font-size:12px;margin-bottom:6px;">• <b>' +
            phpSecEscape(t('index.php_sec_confirm_label_compile', '源码编译')) + '</b>：' +
            phpSecEscape(t('index.php_sec_confirm_tip_compile', '该版本为源码编译安装，将在后台下载源码并现场编译（预计耗时 15~30 分钟，期间 CPU 占用较高属正常现象）。')) + '</p>' +
            '<p class="c9" style="font-size:12px;margin-bottom:6px;">• <b>' +
            phpSecEscape(t('index.php_sec_confirm_label_backup', '自动保护')) + '</b>：' +
            phpSecEscape(t('index.php_sec_confirm_tip_backup', '面板会自动备份现有执行文件，若编译失败将自动还原旧版本。')) + '</p>' +
            '<p class="c9" style="font-size:12px;">• <b>' +
            phpSecEscape(t('index.php_sec_confirm_label_log', '实时日志')) + '</b>：' +
            phpSecEscape(t('index.php_sec_confirm_tip_log', '任务提交后将自动打开消息盒子，可随时查看实时编译进度。')) + '</p>' +
            '</div>';
        layer.confirm(confirmMsg,
            {
                title: t('index.php_sec_confirm_title', [vDisplay], 'PHP ' + vDisplay + ' 升级确认'),
                area: ['440px', 'auto'],
                btn: [t('index.php_sec_confirm_btn', '立即开始升级'), t('public.cancel', '取消')],
                icon: 3
            },
            function(index) {
                layer.close(index);
                doUpgrade();
            }
        );
        return;
    }
    // apt/yum：包管理器升级后无法保证回退，必须明示
    layer.confirm(t('index.php_sec_no_auto_rollback', 'APT/YUM 渠道升级后无法自动回退到旧版本，确认继续？'),
        { btn: [t('public.confirm', '确认'), t('public.cancel', '取消')], icon: 0 },
        function(index) { layer.close(index); doUpgrade(); });
}

// 拉取 JDK 安全漏洞巡检结果 (首页安全监控专用)
function getJdkSecurityStatus(forceRefresh) {
    var CACHE_KEY = 'bt_jdk_sec_status_cache';
    var TTL = 5 * 60 * 1000;
    var cached = null;
    var lastTime = 0;
    try {
        var raw = sessionStorage.getItem(CACHE_KEY);
        if (raw) {
            var parsed = JSON.parse(raw);
            if (parsed && parsed.data) {
                cached = parsed.data;
                lastTime = parsed.t || 0;
            }
        }
    } catch (e) {}

    // 解析并提取 JDK 安全数据的统一工具方法（支持直接路由返回值与 /plugins/run 双重序列化格式）
    function parseJdkSecurityData(res) {
        if (!res) return null;
        var cur = res;
        for (var i = 0; i < 3; i++) {
            if (typeof cur === 'string') {
                try { cur = JSON.parse(cur); } catch (e) { break; }
            }
            if (cur && typeof cur === 'object') {
                if (typeof cur.alarm_count === 'number' || Array.isArray(cur.items)) {
                    return cur;
                }
                if (cur.data && typeof cur.data === 'object' && (typeof cur.data.alarm_count === 'number' || Array.isArray(cur.data.items))) {
                    return cur.data;
                }
                if (cur.msg && typeof cur.msg === 'object' && (typeof cur.msg.alarm_count === 'number' || Array.isArray(cur.msg.items))) {
                    return cur.msg;
                }
                if (cur.data) {
                    cur = cur.data;
                } else if (cur.msg) {
                    cur = cur.msg;
                } else {
                    break;
                }
            } else {
                break;
            }
        }
        return (cur && typeof cur === 'object') ? cur : null;
    }

    function applySuccess(data) {
        if (!data || typeof data !== 'object') return;
        try {
            sessionStorage.setItem(CACHE_KEY, JSON.stringify({ data: data, t: Date.now() }));
        } catch (e) {}
        if (window.btSecurityCenter && typeof btSecurityCenter.updateJdkStatus === 'function') {
            btSecurityCenter.updateJdkStatus(data);
        }
    }

    // 降级兜底通道：通过面板通用的 /plugins/run 接口获取（即使面板后台未重启加载新路由亦能 100% 成功）
    function fetchViaPluginsRun() {
        $.post('/plugins/run', { name: 'jdk', func: 'get_security_overview' }, function(pdata) {
            var extracted = parseJdkSecurityData(pdata);
            if (extracted) {
                applySuccess(extracted);
            }
        }, 'json').fail(function() {
            if (cached && window.btSecurityCenter && typeof btSecurityCenter.updateJdkStatus === 'function') {
                btSecurityCenter.updateJdkStatus(cached);
            }
        });
    }

    // 存在有效缓存且在有效期内（且非强制刷新），先立即呈现
    if (cached) {
        if (window.btSecurityCenter && typeof btSecurityCenter.updateJdkStatus === 'function') {
            btSecurityCenter.updateJdkStatus(cached);
        }
        // 如果缓存命中且距上次巡检小于 TTL，无需再次发网络请求（若缓存记录问题数为 0，则后台允许静默再校准一次）
        if (!forceRefresh && (Date.now() - lastTime < TTL) && (cached.alarm_count > 0 || (cached.items && cached.items.length > 0))) {
            return;
        }
    }

    // 首选请求快捷仪表盘路由，若 404/500/失败则自动无缝降级至 /plugins/run
    $.post('/get_jdk_security_status', { force: forceRefresh ? 1 : 0 }, function(rdata) {
        var extracted = parseJdkSecurityData(rdata);
        if (rdata && rdata.status && extracted) {
            applySuccess(extracted);
        } else {
            fetchViaPluginsRun();
        }
    }, 'json').fail(function() {
        // 关键自愈：当后端未重启导致 404 或网络波动时，立即触发 /plugins/run 降级
        fetchViaPluginsRun();
    });
}

// =====================================================================================
// 首页安全监控中心（Security Center）
// 汇聚系统安全风险（目前包括：明文 HTTP、PHP 安全基线等），
// 统一在首页「软件」模块下方以图标按钮+右上角问题数角标（Badge）呈现，不在首页直接平铺
// =====================================================================================
var btSecurityCenter = {
    plainHttp: false,
    phpAlarmCount: 0,
    phpData: null,
    jdkAlarmCount: 0,
    jdkData: null,
    modalIndex: null,

    // 初始化检查
    init: function() {
        this.plainHttp = ($('#plainHttpWarning').length > 0);
        this.render();
    },

    // 更新 JDK 安全漏洞数据
    updateJdkStatus: function(data) {
        this.jdkData = data;
        var count = 0;
        if (data) {
            if (typeof data.alarm_count === 'number') {
                count = data.alarm_count;
            } else if (Array.isArray(data.items)) {
                count = data.items.length;
            }
        }
        this.jdkAlarmCount = count;
        this.render();
        if (this.modalIndex && $('#jdkSecModalBody').length) {
            this.updateJdkModalContent();
        }
    },

    // 更新 PHP 安全基线数据
    updatePhpStatus: function(data) {
        this.phpData = data;
        var count = 0;
        if (data && data.state === 'alarm' && Array.isArray(data.items)) {
            for (var i = 0; i < data.items.length; i++) {
                if (data.items[i].alarm) {
                    count++;
                }
            }
        }
        this.phpAlarmCount = count;
        this.render();
        // 如果当前已打开 PHP 安全基线详情弹窗，则同步更新弹窗内容
        if (this.modalIndex && $('#phpSecModalBody').length) {
            this.updateModalContent();
        }
    },

    // 渲染安全模块
    render: function() {
        var $box = $('#indexSecurityBox');
        var $container = $('#securityItemsContainer');
        if (!$box.length || !$container.length) return;

        var totalProblems = (this.plainHttp ? 1 : 0) + this.phpAlarmCount + this.jdkAlarmCount;

        // 若无任何安全问题，整块安全模块隐藏不占位
        if (totalProblems <= 0) {
            $box.hide();
            $container.empty();
            return;
        }

        var html = '';

        // 1. 明文 HTTP 按钮（有问题才显示）
        if (this.plainHttp) {
            html += '<a href="javascript:;" class="sec-btn-card" onclick="btSecurityCenter.showPlainHttpModal()">' +
                '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="color: #ff4d4f; flex-shrink: 0;">' +
                    '<rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect>' +
                    '<path d="M7 11V7a5 5 0 0 1 9.9-1"></path>' +
                '</svg>' +
                '<span>' + phpSecEscape(t('index.sec_item_plain_http', '明文 HTTP')) + '</span>' +
                '<span class="sec-btn-badge">1</span>' +
            '</a>';
        }

        // 2. PHP 安全基线按钮（存在风险版本才显示）
        if (this.phpAlarmCount > 0) {
            html += '<a href="javascript:;" class="sec-btn-card" onclick="btSecurityCenter.showPhpSecModal()">' +
                '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="color: #ff4d4f; flex-shrink: 0;">' +
                    '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path>' +
                    '<line x1="12" y1="8" x2="12" y2="12"></line>' +
                    '<line x1="12" y1="16" x2="12.01" y2="16"></line>' +
                '</svg>' +
                '<span>' + phpSecEscape(t('index.sec_item_php_sec', 'PHP 安全基线')) + '</span>' +
                '<span class="sec-btn-badge">' + this.phpAlarmCount + '</span>' +
            '</a>';
        }

        // 3. JDK 安全漏洞按钮（存在漏洞才显示）
        if (this.jdkAlarmCount > 0) {
            html += '<a href="javascript:;" class="sec-btn-card" onclick="btSecurityCenter.showJdkSecModal()">' +
                '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="color: #ff4d4f; flex-shrink: 0;">' +
                    '<path d="M18 8h1a4 4 0 0 1 0 8h-1"></path>' +
                    '<path d="M2 8h16v9a4 4 0 0 1-4 4H6a4 4 0 0 1-4-4V8z"></path>' +
                    '<line x1="6" y1="1" x2="6" y2="4"></line>' +
                    '<line x1="10" y1="1" x2="10" y2="4"></line>' +
                    '<line x1="14" y1="1" x2="14" y2="4"></line>' +
                '</svg>' +
                '<span>' + phpSecEscape(t('index.sec_item_jdk_sec', 'JDK 漏洞风险')) + '</span>' +
                '<span class="sec-btn-badge">' + this.jdkAlarmCount + '</span>' +
            '</a>';
        }

        $container.html(html);
        $box.show();
        this.syncHeight();
    },

    // 保持左侧安全模块与右侧最近登录模块高度精准一致
    syncHeight: function() {
        var $loginBox = $('.recent-logins-box');
        var $secBox = $('#indexSecurityBox');
        if ($loginBox.length && $secBox.length && $secBox.is(':visible')) {
            var h = $loginBox.outerHeight();
            if (h && h > 40) {
                if ($secBox[0] && $secBox[0].style) {
                    $secBox[0].style.setProperty('height', h + 'px', 'important');
                    $secBox[0].style.setProperty('min-height', h + 'px', 'important');
                }
            }
        }
    },

    // 一键启用自签名证书并重启面板
    applySelfSignedSsl: function() {
        var loadT = layer.load(2);
        $.post('/setting/set_panel_local_ssl', { 'cert_type': 0 }, function(rdata) {
            layer.close(loadT);
            if (!rdata || !rdata.status) {
                layer.msg((rdata && rdata.msg) || t('public.error', '操作失败'), { icon: 2 });
                return;
            }
            // 后端返回 { url, urls: [{type, host, url}] }：内网 / 外网（+ 绑定域名）
            // 逐条列出，点击任一行都能复制该地址。旧版纯字符串返回值同样兼容。
            var sslData = rdata.data;
            var urlsHtml = window.YfPanelSsl ? window.YfPanelSsl.urlsHtml(sslData) : '';
            if (!urlsHtml) {
                var single = (typeof sslData === 'string' ? sslData : (sslData && sslData.url)) || '';
                if (single.indexOf('127.0.0.1') != -1 || single.indexOf('0.0.0.0') != -1) {
                    single = single.replace(/127\.0\.0\.1|0\.0\.0\.0/, window.location.hostname);
                }
                urlsHtml = '<div id="sslDomainCopyBox" style="background:#f8f9fa;border:1px dashed #20a53a;' +
                    'color:#20a53a;padding:10px 14px;font-size:14px;font-weight:bold;border-radius:6px;' +
                    'cursor:pointer;margin-bottom:12px;word-break:break-all;">' + phpSecEscape(single) + '</div>';
            }
            var stepsHtml = window.YfPanelSsl ? window.YfPanelSsl.stepsHtml() : '';
            var targetUrl = window.YfPanelSsl ? window.YfPanelSsl.pickTarget(sslData) : '';

            var content = '<div class="bt-form pd20" style="text-align: center; padding: 20px 25px;">' +
                '<div style="color: #20a53a; font-size: 15px; font-weight: bold; margin-bottom: 12px;">' +
                    '<span class="glyphicon glyphicon-ok-sign" style="margin-right: 6px;"></span>' +
                    phpSecEscape(t('config.locally_self_signed_ssl', '本地自签SSL') + ' ' + t('config.ssl_certificate_deployment_successful', '部署成功')) +
                '</div>' +
                '<p style="color: #666; margin-bottom: 10px; font-size: 13px;">' +
                    phpSecEscape(t('config.you_will_use_the', '后续您将使用如下安全加密协议访问（点击地址即可复制）：')) +
                '</p>' +
                urlsHtml +
                stepsHtml +
                '<div style="text-align: center;">' +
                    '<button type="button" class="btn btn-success" id="btnRestartAfterSsl" style="padding: 6px 20px; border-radius: 4px;">' +
                        '<span class="glyphicon glyphicon-refresh" style="margin-right: 5px;"></span>' +
                        phpSecEscape(t('config.confirm_and_restart_the', '确定并重启面板')) +
                    '</button>' +
                '</div>' +
            '</div>';

            layer.open({
                type: 1,
                title: [t('config.enable_ssl_certificate', '开启SSL证书'), 'font-weight:600; font-size:14px;'],
                area: ['580px', 'auto'],
                closeBtn: 1,
                shadeClose: false,
                content: content,
                success: function(layero, index) {
                    if (window.YfPanelSsl) {
                        window.YfPanelSsl.bindCopy(layero);
                    }
                    $('#sslDomainCopyBox').on('click', function() {
                        if (window.YfPanelSsl) {
                            window.YfPanelSsl.copy($(this).text());
                        } else if (typeof copyTextToClipboard === 'function') {
                            copyTextToClipboard($(this).text());
                        } else {
                            var $temp = $('<input>');
                            $('body').append($temp);
                            $temp.val($(this).text()).select();
                            document.execCommand('copy');
                            $temp.remove();
                            layer.msg(t('config.copied_successfully', '复制成功'), { icon: 1 });
                        }
                    });
                    $('#btnRestartAfterSsl').on('click', function() {
                        layer.close(index);
                        if (!targetUrl) {
                            layer.msg(t('public.error', '操作失败'), { icon: 2 });
                            return;
                        }
                        var rebootLoad = layer.load(2);
                        $.post('/system/restart', '', function() {
                            layer.close(rebootLoad);
                            var count = 10;
                            var msgBox = layer.msg(t('config.the_dashboard_is_restarting', '面板正在重启并开启 SSL，倒计时完成后将自动跳转加密地址...') +
                                ' <span id="restartSslCountdown" style="font-weight: bold; color: #20a53a;">' + count + '</span> ' +
                                t('config.seconds_1', '秒'), {
                                icon: 16,
                                time: 0,
                                shade: [0.3, '#000']
                            });
                            var timer = setInterval(function() {
                                count--;
                                if (count <= 0) {
                                    clearInterval(timer);
                                    layer.close(msgBox);
                                    window.location.href = targetUrl;
                                } else {
                                    $('#restartSslCountdown').text(count);
                                }
                            }, 1000);
                        });
                    });
                }
            });
        }, 'json').fail(function() {
            layer.close(loadT);
            layer.msg(t('public.fetch_fail_retry', '获取失败，请稍后重试'), { icon: 2 });
        });
    },

    // 弹窗展示明文 HTTP 风险详情
    showPlainHttpModal: function() {
        var that = this;
        var title = t('public.plain_http_warning_title', '当前为明文 HTTP，登录 Cookie 可被嗅探');
        var desc = t('public.plain_http_warning_desc', '请尽快在「面板设置」中启用 HTTPS；在启用前不要通过公网使用此面板。');
        var content = '<div style="padding: 22px 24px; font-size: 13px; line-height: 22px; color: #333;">' +
            // 1. 风险警告框
            '<div style="display:flex; align-items:flex-start; gap:14px; padding:14px; background:#fff1f0; border:1px solid #ffa39e; border-radius:6px; margin-bottom:14px;">' +
                '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="#cf1322" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="flex-shrink:0; margin-top:2px;">' +
                    '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/>' +
                    '<line x1="12" y1="9" x2="12" y2="13"/>' +
                    '<line x1="12" y1="17" x2="12.01" y2="17"/>' +
                '</svg>' +
                '<div>' +
                    '<div style="font-weight: 700; color: #cf1322; font-size: 14px;">' + phpSecEscape(title) + '</div>' +
                    '<div style="margin-top: 4px; color: #595959;">' + phpSecEscape(desc) + '</div>' +
                '</div>' +
            '</div>' +
            // 2. 官方推荐方案：配置标准 SSL 证书（首选）
            '<div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 12px 14px; color: #475569; font-size: 12px; margin-bottom: 12px; line-height: 20px;">' +
                '<div style="font-weight: 600; color: #1e293b; margin-bottom: 5px; display: flex; align-items: center; gap: 6px;">' +
                    '<span style="display:inline-block; width:7px; height:7px; border-radius:50%; background:#20a53a; flex-shrink:0;"></span>' +
                    '<span>' + phpSecEscape(t('index.sec_plain_http_rec_title', '推荐方案：配置标准 SSL 证书（首选）')) + '</span>' +
                '</div>' +
                '<p style="margin: 0 0 6px 0;">' + phpSecEscape(t('index.sec_plain_http_why_desc', '在未开启 SSL 的明文 HTTP 连接下，网络链路上任意节点均可能截获您的登录凭证与会话 Cookie，导致面板被未授权控制。')) + '</p>' +
                '<p style="margin: 0 0 6px 0; color: #0f766e;">' + phpSecEscape(t('index.sec_plain_http_rec_desc', '由权威 CA 机构签发，受现代浏览器完全信任，具备安全绿锁，彻底杜绝劫持与嗅探。')) + '</p>' +
                '<div style="font-weight: 600; color: #1e293b; margin-bottom: 2px;">' + phpSecEscape(t('index.sec_plain_http_rec_steps_title', '标准 SSL 证书配置步骤：')) + '</div>' +
                '<div>' + phpSecEscape(t('index.sec_plain_http_rec_step1', '1. 域名解析：将专属域名（如 panel.xxx.com）A 记录解析至服务器公网 IP')) + '</div>' +
                '<div>' + phpSecEscape(t('index.sec_plain_http_rec_step2', '2. 绑定域名：点击右下角【前往面板设置】，在「安全设置」绑定该域名')) + '</div>' +
                '<div>' + phpSecEscape(t('index.sec_plain_http_rec_step3', '3. 申请部署：开启「面板 SSL」，选择“90天证书(ACME免费申请)”或导入已有证书')) + '</div>' +
                '<div>' + phpSecEscape(t('index.sec_plain_http_rec_step4', '4. 加密访问：确认重启面板，使用 https://域名:端口 安全访问（地址栏绿锁受信）')) + '</div>' +
            '</div>' +
            // 3. 自签证书：应急过渡方案（无奈之举，告知作用与局限性）
            '<div style="background: #fffbe6; border: 1px solid #ffe58f; border-radius: 6px; padding: 11px 14px; font-size: 12px; color: #8c6b00; line-height: 19px;">' +
                '<div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 5px;">' +
                    '<span style="font-weight: 600; color: #ad6800;">' + phpSecEscape(t('index.sec_plain_http_self_ssl_title', '自签证书（应急过渡方案 · 不推荐长期使用）')) + '</span>' +
                    '<span style="font-size: 11px; background: #fff1b8; color: #d46b08; padding: 0 6px; border-radius: 3px; line-height: 18px;">' + phpSecEscape(t('index.sec_plain_http_self_ssl_badge', '无奈之举')) + '</span>' +
                '</div>' +
                '<div style="margin-bottom: 7px; color: #614700; line-height: 18px;">' +
                    phpSecEscape(t('index.sec_plain_http_self_ssl_role_limit', '【作用与局限性】自签证书仅能提供基础传输加密，防止密码和 Cookie 明文裸传；但因缺乏权威 CA 认证，浏览器必然提示红标警告，且无法防范中间人欺骗。建议仅作无域名时的临时应急过渡，后续请尽快切换为标准 SSL 证书。')) +
                '</div>' +
                '<div style="font-weight: 600; color: #ad6800; margin-bottom: 2px;">' + phpSecEscape(t('config.steps_for_accessing_self', '自签证书访问步骤：')) + '</div>' +
                '<div>' + phpSecEscape(t('index.sec_step_1_enable_self', '1. 点击底部左侧【一键启用自签证书】并确认重启面板')) + '</div>' +
                '<div>' + phpSecEscape(t('config.change_the_address_in', '2. 浏览器地址栏修改为https://访问')) + '</div>' +
                '<div>' + phpSecEscape(t('config.if_risk_warning_appears', '3. 如提醒风险（正常现象）点击【高级】或【详情】')) + '</div>' +
                '<div>' + phpSecEscape(t('config.continue_or_accept_the', '4.【继续访问】或【接收风险并继续】')) + '</div>' +
            '</div>' +
        '</div>';

        layer.open({
            type: 1,
            title: [t('index.sec_modal_plain_http_title', '明文传输安全风险告警'), 'font-weight:600; font-size:14px;'],
            area: ['580px', 'auto'],
            btn: [
                t('index.sec_goto_setting', '前往面板设置'),
                t('public.close', '关闭'),
                t('index.sec_enable_self_ssl', '一键启用自签证书')
            ],
            content: content,
            success: function(layero, index) {
                var btnRow = layero.find('.layui-layer-btn');
                var btn0 = btnRow.find('.layui-layer-btn0'); // 前往面板设置（推荐主操作）
                var btn1 = btnRow.find('.layui-layer-btn1'); // 关闭（取消）
                var btn2 = btnRow.find('.layui-layer-btn2'); // 一键启用自签证书（应急次要操作）

                // 清除浮动溢出并规范内边距
                btnRow.css({
                    'overflow': 'hidden',
                    'padding': '10px 20px 15px'
                });

                // 1. 【一键启用自签证书】样式与位置对调：放置底部左边，次要灰白按钮样式（无奈之举）
                btn2.css({
                    'float': 'left',
                    'margin-left': '0',
                    'background-color': '#f5f5f5',
                    'border': '1px solid #d9d9d9',
                    'color': '#666',
                    'font-weight': 'normal',
                    'border-radius': '4px',
                    'padding': '0 15px',
                    'height': '32px',
                    'line-height': '30px'
                }).hover(function() {
                    $(this).css({ 'background-color': '#e8e8e8', 'color': '#333', 'border-color': '#ccc' });
                }, function() {
                    $(this).css({ 'background-color': '#f5f5f5', 'color': '#666', 'border-color': '#d9d9d9' });
                });

                // 2. 【前往面板设置】样式与位置对调：高亮绿色主按钮样式（官方推荐）
                btn0.css({
                    'background-color': '#20a53a',
                    'border': '1px solid #20a53a',
                    'color': '#fff',
                    'font-weight': '600',
                    'border-radius': '4px',
                    'padding': '0 16px',
                    'height': '32px',
                    'line-height': '30px'
                }).hover(function() {
                    $(this).css({ 'background-color': '#1b8c31', 'border-color': '#1b8c31' });
                }, function() {
                    $(this).css({ 'background-color': '#20a53a', 'border-color': '#20a53a' });
                });

                // 3. 【关闭】标准取消按钮
                btn1.css({
                    'background-color': '#fff',
                    'border': '1px solid #dedede',
                    'color': '#555',
                    'border-radius': '4px',
                    'padding': '0 16px',
                    'height': '32px',
                    'line-height': '30px'
                }).hover(function() {
                    $(this).css({ 'background-color': '#f8f8f8', 'color': '#333' });
                }, function() {
                    $(this).css({ 'background-color': '#fff', 'color': '#555' });
                });
            },
            yes: function(index) {
                layer.close(index);
                window.location.href = '/setting/index';
                return false;
            },
            btn2: function(index) {
                layer.close(index);
                return false;
            },
            btn3: function(index) {
                layer.close(index);
                that.applySelfSignedSsl();
                return false;
            }
        });
    },

    // 构建 PHP 安全弹窗内容
    buildPhpModalHtml: function() {
        var data = this.phpData;
        var meta = [];
        if (data) {
            if (data.baseline_date) {
                meta.push(t('index.php_sec_baseline_date', '基线表日期') + ': ' + data.baseline_date);
            }
            if (data.offline) {
                meta.push(t('index.php_sec_offline', '未联网，使用内置基线表'));
            }
            if (data.scan_time_text) {
                meta.push(t('index.php_sec_scan_time', '巡检时间') + ': ' + data.scan_time_text);
            }
        }
        var metaStr = meta.length ? '（' + meta.join(' · ') + '）' : '';
        var bodyHtml = $('#phpSecBody').html() || '';

        var btnAttr = _phpSecScanning ? ' disabled style="padding:2px 10px; font-size:12px; opacity:0.75;"' : ' style="padding:2px 10px; font-size:12px;"';
        var btnIcon = _phpSecScanning ? '<span class="glyphicon glyphicon-refresh php-sec-spin" style="margin-right:4px;"></span>' : '';

        // flex-wrap 必须有：标题区右侧现在是「再次巡检」按钮，德/法文长文案下不换行会把按钮压成两行
        return '<style>@keyframes phpSecSpin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } } .php-sec-spin { display: inline-block; animation: phpSecSpin 1.2s linear infinite; }</style>' +
            '<div style="display:flex; flex-wrap:wrap; gap:6px; align-items:center; justify-content:space-between; margin-bottom: 12px; padding-bottom: 8px; border-bottom: 1px solid #f0f0f0;">' +
                '<span class="c9 f12">' + phpSecEscape(metaStr) + '</span>' +
                // 「再次巡检」= 按钮样式 + 后端**强制重扫**（force=1）。
                // 以前是个文字链接，而且 forceRefresh 只绕过浏览器缓存、后端照旧发旧快照：
                // 用户卸了 PHP7.4 点一百次也还是报它。
                '<button type="button" class="btn btn-success btn-xs" id="phpSecRescanBtn"' +
                    btnAttr +
                    ' onclick="getPhpSecurityStatus(true);">' +
                    btnIcon + phpSecEscape(t('index.php_sec_refresh', '再次巡检')) +
                '</button>' +
            '</div>' +
            '<div class="php-sec-content-list">' + bodyHtml + '</div>';
    },

    updateModalContent: function() {
        if ($('#phpSecModalBody').length) {
            $('#phpSecModalBody').html(this.buildPhpModalHtml());
        }
    },

    // 弹窗展示 PHP 安全基线详情（每次点开均自动执行一次最新检测）
    showPhpSecModal: function() {
        var data = this.phpData;
        var modalContent = '';
        if (data) {
            modalContent = this.buildPhpModalHtml();
        } else {
            modalContent = '<style>@keyframes phpSecSpin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } } .php-sec-spin { display: inline-block; animation: phpSecSpin 1.2s linear infinite; }</style>' +
                '<div style="text-align:center; padding:40px 0; color:#666;">' +
                    '<span class="glyphicon glyphicon-refresh php-sec-spin" style="margin-right:8px; font-size:14px;"></span>' +
                    phpSecEscape(t('index.php_sec_loading', '正在巡检 PHP 版本...')) +
                '</div>';
        }

        var modalHtml = '<div id="phpSecModalBody" style="padding: 16px 20px 24px; font-size: 12px; max-height: 480px; overflow-y: auto;">' +
            modalContent +
        '</div>';

        var that = this;
        this.modalIndex = layer.open({
            type: 1,
            title: [t('index.php_sec_title', 'PHP 安全基线') + ' - ' + t('index.sec_modal_details_suffix', '风险处理'), 'font-weight:600; font-size:14px;'],
            area: ['640px', 'auto'],
            btn: [t('public.close', '关闭')],
            content: modalHtml,
            end: function() {
                that.modalIndex = null;
            }
        });

        // 每次点开，自动进行一次检测（强制重扫）
        getPhpSecurityStatus(true);
    },

    // 构建 JDK 安全弹窗内容
    buildJdkModalHtml: function() {
        var data = this.jdkData || {};
        var hwInfo = data.hw_info || null;
        var isMitigated = !!data.mitigation;
        var items = Array.isArray(data.items) ? data.items : [];

        var hwText = '';
        var hwColor = '#52c41a';
        if (hwInfo) {
            if (hwInfo.status === 'arm_immune') {
                hwText = 'ARM64 (' + t('index.jdk_sec_hw_immune', '硬件免疫') + ')';
            } else if (hwInfo.status === 'exposed') {
                hwText = 'x86-64 + VBMI (' + t('index.jdk_sec_high_risk_exposure', '高危利用风险') + ')';
                hwColor = '#ff4d4f';
            } else {
                hwText = 'x86-64 (' + t('index.jdk_sec_hw_immune', '硬件免疫') + ')';
            }
        } else {
            hwText = 'Linux x86-64';
            hwColor = '#64748b';
        }

        var headerHtml = '<div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px; padding:10px 14px; margin-bottom:12px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">' +
            '<div>' +
                '<span style="font-weight:600; font-size:12px; color:#1e293b;">' + phpSecEscape(t('index.jdk_sec_hardware_exposure', '服务器硬件暴露面')) + ': </span>' +
                '<span style="font-size:12px; color:' + hwColor + '; font-weight:600; margin-right:12px;">' + phpSecEscape(hwText) + '</span>' +
                '<span style="font-weight:600; font-size:12px; color:#1e293b;">' + phpSecEscape(t('index.jdk_sec_global_mitigation', '全局启动缓解')) + ': </span>' +
                '<span style="font-size:12px; color:' + (isMitigated ? '#20a53a' : '#d97706') + '; font-weight:600;">' +
                    (isMitigated ? phpSecEscape(t('index.jdk_sec_mitigation_enabled', '已启用')) : phpSecEscape(t('index.jdk_sec_mitigation_disabled', '未配置'))) +
                '</span>' +
            '</div>' +
            '<div>' +
                '<button type="button" class="btn btn-default btn-xs" onclick="getJdkSecurityStatus(true);">' +
                    '<span class="glyphicon glyphicon-refresh" style="margin-right:4px;"></span>' + phpSecEscape(t('index.jdk_sec_refresh', '再次巡检')) +
                '</button>' +
            '</div>' +
        '</div>';

        var listHtml = '';
        if (items.length === 0) {
            listHtml = '<div style="text-align:center; padding:30px 0; color:#52c41a; font-size:13px;">' +
                '<span class="glyphicon glyphicon-ok-circle" style="font-size:24px; margin-bottom:8px; display:block;"></span>' +
                phpSecEscape(t('index.jdk_sec_no_vuln', '未检测到 JDK 安全漏洞')) +
            '</div>';
        } else {
            for (var i = 0; i < items.length; i++) {
                var it = items[i];
                var nameStr = (it.name || '') + (it.installed_version ? ' (' + it.installed_version + ')' : '');
                var descLines = [];
                if (it.is_upgrading) {
                    descLines.push('<div style="color:#d46b08; line-height:20px;"><span class="glyphicon glyphicon-refresh php-sec-spin" style="margin-right:6px;"></span>' +
                        phpSecEscape(t('index.jdk_sec_upgrading_desc', '核心版本：升级任务已在后台执行，请查看左上角任务栏')) + '</div>');
                } else if (it.can_upgrade) {
                    descLines.push('<div style="color:#cf1322; line-height:20px;"><span style="font-weight:bold; margin-right:6px;">✕</span>' +
                        phpSecEscape(t('index.jdk_sec_upgrade_tip', '核心版本：发现新版本 {1}，建议升级修复').replace('{1}', it.latest_version || '')) + '</div>');
                }
                if (it.has_ca_vuln) {
                    descLines.push('<div style="color:#d46b08; line-height:20px;"><span style="font-weight:bold; margin-right:6px;">✕</span>' +
                        phpSecEscape(t('index.jdk_sec_ca_tip', 'CA证书库：检测到弱私钥根证书，建议加固')) + '</div>');
                }
                if (it.java4shell_status && it.java4shell_status !== 'safe') {
                    descLines.push('<div style="color:#ff4d4f; line-height:20px;"><span style="font-weight:bold; margin-right:6px;">✕</span>' +
                        phpSecEscape(it.java4shell_title || t('index.jdk_sec_j4s_tip', 'Java4Shell防御：存在漏洞缺陷')) + '</div>');
                }

                var upgradeBtnHtml = '';
                if (it.is_upgrading) {
                    upgradeBtnHtml = '<button class="btn btn-default btn-xs" disabled style="opacity:0.85; cursor:not-allowed;"><span class="glyphicon glyphicon-refresh php-sec-spin" style="margin-right:4px;"></span>' + phpSecEscape(t('index.jdk_sec_upgrading', '正在升级...')) + '</button>';
                } else if (it.can_upgrade) {
                    upgradeBtnHtml = '<button class="btn btn-warning btn-xs" style="background-color:#d46b08; border-color:#d46b08; color:#fff;" onclick="btSecurityCenter.handleUpgradeJdk(this,\'' + phpSecEscape(it.name) + '\',\'' + phpSecEscape(it.installed_version) + '\',\'' + phpSecEscape(it.latest_version) + '\',\'' + phpSecEscape(it.download_url) + '\')">' + phpSecEscape(t('index.jdk_sec_upgrade_btn', '立即升级')) + '</button>';
                }

                listHtml += '<div style="background:#ffffff; border:1px solid #e2e8f0; border-radius:6px; padding:12px 14px; margin-bottom:10px;">' +
                    '<div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:6px;">' +
                        '<div>' +
                            '<span style="font-weight:bold; font-size:13px; color:#1e293b;">' + phpSecEscape(nameStr) + '</span>' +
                            '<span style="font-size:11px; color:#888; margin-left:8px;">(' + phpSecEscape(it.type || '') + ')</span>' +
                            '<span class="label label-danger" style="margin-left:8px; font-size:10px; background-color:#ff4d4f; color:#fff; padding:1px 5px; border-radius:3px;">' + phpSecEscape(t('index.jdk_sec_danger_tag', '高危')) + '</span>' +
                        '</div>' +
                        '<div style="display:flex; gap:8px;">' +
                            upgradeBtnHtml +
                            (it.has_ca_vuln ? '<button class="btn btn-warning btn-xs" onclick="btSecurityCenter.handleFixCa(this,\'' + phpSecEscape(it.path) + '\')">' + phpSecEscape(t('index.jdk_sec_fix_ca_btn', '加固CA')) + '</button>' : '') +
                            '<button class="btn btn-default btn-xs" onclick="btSecurityCenter.openJdkManager()">' + phpSecEscape(t('index.jdk_sec_manage_btn', '管理')) + '</button>' +
                        '</div>' +
                    '</div>' +
                    '<div style="font-size:11px; color:#64748b; margin-bottom:6px; font-family:Consolas, monospace;">' + phpSecEscape(it.path || '') + '</div>' +
                    '<div style="font-size:12px; background:#fff1f0; padding:8px 10px; border-radius:4px; border:1px dashed #ffa39e;">' +
                        descLines.join('') +
                    '</div>' +
                '</div>';
            }
        }

        return headerHtml + '<div class="jdk-sec-content-list" style="max-height:360px; overflow-y:auto;">' + listHtml + '</div>';
    },

    updateJdkModalContent: function() {
        if ($('#jdkSecModalBody').length) {
            $('#jdkSecModalBody').html(this.buildJdkModalHtml());
        }
    },

    openJdkManager: function() {
        if (this.modalIndex) {
            layer.close(this.modalIndex);
            this.modalIndex = null;
        }
        if (typeof softMain === 'function') {
            softMain('jdk', t('plugins.jdk.title', '御风JDK管理器'));
        }
    },

    handleUpgradeJdk: function(btn, version, curVer, newVer, url) {
        var that = this;
        var confirmMsg = t('index.jdk_sec_confirm_upgrade_to', '确认将【{1}】升级至 {2} 吗？').replace('{1}', version).replace('{2}', newVer);
        layer.confirm(confirmMsg, { icon: 3, title: t('index.jdk_sec_version_upgrade', '版本升级') }, function(index) {
            layer.close(index);
            var $btn = $(btn);
            if ($btn.length) {
                $btn.prop('disabled', true).addClass('disabled').css({ 'opacity': '0.85', 'cursor': 'not-allowed', 'background-color': '#e2e8f0', 'border-color': '#cbd5e1', 'color': '#64748b' })
                    .html('<span class="glyphicon glyphicon-refresh php-sec-spin" style="margin-right:4px;"></span>' + phpSecEscape(t('index.jdk_sec_upgrading', '正在升级...')));
            }
            if (that.jdkData && Array.isArray(that.jdkData.items)) {
                for (var i = 0; i < that.jdkData.items.length; i++) {
                    if (that.jdkData.items[i].name === version) {
                        that.jdkData.items[i].is_upgrading = true;
                        that.jdkData.items[i].can_upgrade = false;
                        break;
                    }
                }
            }

            var loadT = layer.msg(t('public.getting', '正在获取...'), { icon: 16, time: 0, shade: 0.3 });
            $.post('/plugins/run', { name: 'jdk', func: 'upgrade_jdk', args: JSON.stringify({ version: version, download_url: url }) }, function(res) {
                layer.close(loadT);
                layer.msg((res && res.msg) || t('public.success', '操作成功'), { icon: (res && res.status) ? 1 : 2, time: 2500 });
                if (typeof getTaskCount === 'function') {
                    getTaskCount();
                }
                that.updateJdkModalContent();
                setTimeout(function() { getJdkSecurityStatus(true); }, 1200);
            }, 'json').fail(function() {
                layer.close(loadT);
                layer.msg(t('public.fetch_fail_retry', '获取失败，请稍后重试'), { icon: 2 });
                if ($btn.length) {
                    $btn.prop('disabled', false).removeClass('disabled').css({ 'opacity': '1', 'cursor': 'pointer', 'background-color': '#d46b08', 'border-color': '#d46b08', 'color': '#fff' })
                        .html(phpSecEscape(t('index.jdk_sec_upgrade_btn', '立即升级')));
                }
            });
        });
    },

    handleFixCa: function(btn, path) {
        var that = this;
        var confirmMsg = t('index.jdk_sec_confirm_fix_ca', '确认对该 JDK 进行证书库安全加固？');
        layer.confirm(confirmMsg, { icon: 3, title: t('index.jdk_sec_security_hardening', '安全加固') }, function(index) {
            layer.close(index);
            var $btn = $(btn);
            if ($btn.length) {
                $btn.prop('disabled', true).addClass('disabled').css({ 'opacity': '0.85', 'cursor': 'not-allowed' })
                    .html('<span class="glyphicon glyphicon-refresh php-sec-spin" style="margin-right:4px;"></span>' + phpSecEscape(t('index.jdk_sec_hardening_ca', '加固中...')));
            }
            var loadT = layer.msg(t('public.getting', '正在获取...'), { icon: 16, time: 0, shade: 0.3 });
            $.post('/plugins/run', { name: 'jdk', func: 'fix_ca_security', args: JSON.stringify({ path: path }) }, function(res) {
                layer.close(loadT);
                layer.msg((res && res.msg) || t('public.success', '加固完成'), { icon: (res && res.status) ? 1 : 2, time: 2000 });
                setTimeout(function() { getJdkSecurityStatus(true); }, 1000);
            }, 'json').fail(function() {
                layer.close(loadT);
                layer.msg(t('public.fetch_fail_retry', '获取失败，请稍后重试'), { icon: 2 });
                if ($btn.length) {
                    $btn.prop('disabled', false).removeClass('disabled').html(phpSecEscape(t('index.jdk_sec_fix_ca_btn', '加固CA')));
                }
            });
        });
    },

    // 弹窗展示 JDK 安全漏洞详情
    showJdkSecModal: function() {
        var that = this;
        var modalContent = this.buildJdkModalHtml();
        var modalHtml = '<div id="jdkSecModalBody" style="padding: 16px 20px 24px; font-size: 12px;">' +
            modalContent +
        '</div>';

        this.modalIndex = layer.open({
            type: 1,
            title: [t('index.jdk_sec_title', 'JDK 安全漏洞检测') + ' - ' + t('index.sec_modal_details_suffix', '风险处理'), 'font-weight:600; font-size:14px;'],
            area: ['640px', 'auto'],
            btn: [t('index.jdk_sec_open_manager', '打开JDK管理器'), t('public.close', '关闭')],
            content: modalHtml,
            yes: function(index) {
                that.openJdkManager();
                return false;
            },
            btn2: function(index) {
                layer.close(index);
                return false;
            },
            end: function() {
                that.modalIndex = null;
            }
        });

        // 每次点开，自动进行一次检测（强制重扫）
        getJdkSecurityStatus(true);
    }
};

window.btSecurityCenter = btSecurityCenter;
window.getJdkSecurityStatus = getJdkSecurityStatus;

// 页面加载或脚本初始化时自动尝试启动
$(function() {
    if (window.btSecurityCenter && typeof window.btSecurityCenter.init === 'function') {
        window.btSecurityCenter.init();
    }
    $(window).on('resize.btSecurity', function() {
        if (window.btSecurityCenter && typeof window.btSecurityCenter.syncHeight === 'function') {
            window.btSecurityCenter.syncHeight();
        }
    });
});

