//判断磁盘数量超出宽度
function isDiskWidth(){
    // $("#comlist").css({"width":(body_width-520)+"px","height":"34px","overflow":"auto"});
    $("#comlist").css({"max-width":"500px","height":"34px","overflow":"auto","display":"inline-block"});
}

/**
 * 文件名/目录名/软链目标都来自用户可控的磁盘目录，可含 <>&"' 任意字符，
 * 直接拼进 HTML 文本或属性就是存储型 XSS。文本上下文用本函数。
 */
function yfFilesText(v) {
    if (typeof YfI18n !== 'undefined' && YfI18n && typeof YfI18n.escapeHtml === 'function') {
        return YfI18n.escapeHtml(v == null ? '' : String(v));
    }
    return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/**
 * 行内 onclick="fn('...')" 里的 JS 字符串字面量：引号必须走实体（否则会终止 HTML 属性），
 * 反斜杠与 & 先转义；浏览器 HTML 解码后 JS 拿到的仍是原始名字。
 */
function yfFilesJsStr(v) {
    return String(v == null ? '' : v)
        .replace(/\\/g, '\\\\')
        .replace(/&/g, '&amp;')
        .replace(/'/g, "\\'")
        .replace(/"/g, '&quot;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/\r/g, '\\r')
        .replace(/\n/g, '\\n');
}

/**
 * 回收站条目：rname 只出现在行内 onclick（走 JS 转义），name/dname 只做展示（走 HTML 转义）
 */
function yfFilesRecycleItem(it) {
    return {
        rname: yfFilesJsStr(it.rname),
        name: yfFilesText(it.name),
        dname: yfFilesText(it.dname),
        size: it.size,
        time: it.time
    };
}


//打开回收站
function recycleBin(type){
    $.post('/files/get_recycle_bin','',function(data){
        // console.log(rdata);
        var rdata = data['data'];
        // 条目名派生自被删除文件的文件名（用户可控）：统一转义后再拼 HTML/onclick
        rdata.dirs = (rdata.dirs || []).map(yfFilesRecycleItem);
        rdata.files = (rdata.files || []).map(yfFilesRecycleItem);
        var body = ''
        switch(type){
            case 1:
                for(var i=0;i<rdata.dirs.length;i++){
                    var shortwebname = rdata.dirs[i].name.replace(/'/,"\\'");
                    var shortpath = rdata.dirs[i].dname;
                    if(shortwebname.length > 20) shortwebname = shortwebname.substring(0, 20) + "...";
                    if(shortpath.length > 20) shortpath = shortpath.substring(0, 20) + "...";
                    body += '<tr>\
                        <td><span class=\'ico ico-folder\'></span><span class="tname" title="'+rdata.dirs[i].name+'">'+shortwebname+'</span></td>\
                        <td><span title="'+rdata.dirs[i].dname+'">'+shortpath+'</span></td>\
                        <td>'+toSize(rdata.dirs[i].size)+'</td>\
                        <td>'+getLocalTime(rdata.dirs[i].time)+'</td>\
                        <td style="text-align: right;">\
                            <a class="btlink" href="javascript:;" onclick="reRecycleBin(\'' + rdata.dirs[i].rname.replace(/'/,"\\'") + '\',this)">'+lan.files.recycle_bin_re+'</a>\
                             | <a class="btlink" href="javascript:;" onclick="delRecycleBin(\'' + rdata.dirs[i].rname.replace(/'/,"\\'") + '\',this)">'+lan.files.recycle_bin_del+'</a>\
                        </td>\
                    </tr>';
                }
                var _rcEscHtml = function(s) {
                    return String(s == null ? '' : s)
                        .replace(/&/g, '&amp;')
                        .replace(/</g, '&lt;')
                        .replace(/>/g, '&gt;')
                        .replace(/"/g, '&quot;')
                        .replace(/'/g, '&#39;');
                };
                var _rcEscJsAttr = function(s) {
                    return _rcEscHtml(String(s == null ? '' : s).replace(/\\/g, '\\\\').replace(/'/g, "\\'"));
                };
                for(var i=0;i<rdata.files.length;i++){
                    if(rdata.files[i].name.indexOf('BTDB_') != -1){
                        var shortwebname = String(rdata.files[i].name || '');
                        var shortpath = String(rdata.files[i].dname || '');
                        if(shortwebname.length > 20) shortwebname = shortwebname.substring(0, 20) + "...";
                        if(shortpath.length > 20) shortpath = shortpath.substring(0, 20) + "...";
                        body += '<tr>\
                            <td><span class="ico ico-'+_rcEscHtml(getExtName(rdata.files[i].name))+'"></span><span class="tname" title="'+_rcEscHtml(rdata.files[i].name)+'">'+_rcEscHtml(shortwebname.replace('BTDB_',''))+'</span></td>\
                            <td><span title="'+_rcEscHtml(rdata.files[i].dname)+'">mysql://'+_rcEscHtml(shortpath.replace('BTDB_',''))+'</span></td>\
                            <td>-</td>\
                            <td>'+_rcEscHtml(getLocalTime(rdata.files[i].time))+'</td>\
                            <td style="text-align: right;">\
                                <a class="btlink" href="javascript:;" onclick="reRecycleBin(\'' + _rcEscJsAttr(rdata.files[i].rname) + '\',this)">'+lan.files.recycle_bin_re+'</a>\
                                 | <a class="btlink" href="javascript:;" onclick="delRecycleBin(\'' + _rcEscJsAttr(rdata.files[i].rname) + '\',this)">'+lan.files.recycle_bin_del+'</a>\
                            </td>\
                        </tr>';
                            
                        continue;
                    }
                    var shortwebname = String(rdata.files[i].name || '');
                    var shortpath = String(rdata.files[i].dname || '');
                    if(shortwebname.length > 20) shortwebname = shortwebname.substring(0, 20) + "...";
                    if(shortpath.length > 20) shortpath = shortpath.substring(0, 20) + "...";
                    body += '<tr>\
                                <td><span class="ico ico-'+_rcEscHtml(getExtName(rdata.files[i].name))+'"></span><span class="tname" title="'+_rcEscHtml(rdata.files[i].name)+'">'+_rcEscHtml(shortwebname)+'</span></td>\
                                <td><span title="'+_rcEscHtml(rdata.files[i].dname)+'">'+_rcEscHtml(shortpath)+'</span></td>\
                                <td>'+_rcEscHtml(toSize(rdata.files[i].size))+'</td>\
                                <td>'+_rcEscHtml(getLocalTime(rdata.files[i].time))+'</td>\
                                <td style="text-align: right;">\
                                    <a class="btlink" href="javascript:;" onclick="reRecycleBin(\'' + _rcEscJsAttr(rdata.files[i].rname) + '\',this)">'+lan.files.recycle_bin_re+'</a>\
                                     | <a class="btlink" href="javascript:;" onclick="delRecycleBin(\'' + _rcEscJsAttr(rdata.files[i].rname) + '\',this)">'+lan.files.recycle_bin_del+'</a>\
                                </td>\
                            </tr>'
                }
                $("#RecycleBody").html(body);
                return;
                break;
            case 2:
                var _rcEscHtml2 = function(s) {
                    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
                };
                var _rcEscJsAttr2 = function(s) {
                    return _rcEscHtml2(String(s == null ? '' : s).replace(/\\/g, '\\\\').replace(/'/g, "\\'"));
                };
                for(var i=0;i<rdata.dirs.length;i++){
                    var shortwebname = String(rdata.dirs[i].name || '');
                    var shortpath = String(rdata.dirs[i].dname || '');
                    if(shortwebname.length > 20) shortwebname = shortwebname.substring(0, 20) + "...";
                    if(shortpath.length > 20) shortpath = shortpath.substring(0, 20) + "...";
                    body += '<tr>\
                        <td><span class=\'ico ico-folder\'></span><span class="tname" title="'+_rcEscHtml2(rdata.dirs[i].name)+'">'+_rcEscHtml2(shortwebname)+'</span></td>\
                        <td><span title="'+_rcEscHtml2(rdata.dirs[i].dname)+'">'+_rcEscHtml2(shortpath)+'</span></td>\
                        <td>'+_rcEscHtml2(toSize(rdata.dirs[i].size))+'</td>\
                        <td>'+_rcEscHtml2(getLocalTime(rdata.dirs[i].time))+'</td>\
                        <td style="text-align: right;">\
                            <a class="btlink" href="javascript:;" onclick="reRecycleBin(\'' + _rcEscJsAttr2(rdata.dirs[i].rname) + '\',this)">'+lan.files.recycle_bin_re+'</a>\
                             | <a class="btlink" href="javascript:;" onclick="delRecycleBin(\'' + _rcEscJsAttr2(rdata.dirs[i].rname) + '\',this)">'+lan.files.recycle_bin_del+'</a>\
                        </td>\
                    </tr>'
                }
                $("#RecycleBody").html(body);
                return;
                break;
            case 3:
                var _rcEscHtml3 = function(s) {
                    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
                };
                var _rcEscJsAttr3 = function(s) {
                    return _rcEscHtml3(String(s == null ? '' : s).replace(/\\/g, '\\\\').replace(/'/g, "\\'"));
                };
                for(var i=0;i<rdata.files.length;i++){
                    if(rdata.files[i].name.indexOf('BTDB_') != -1) continue;
                    var shortwebname = String(rdata.files[i].name || '');
                    var shortpath = String(rdata.files[i].dname || '');
                    if(shortwebname.length > 20) shortwebname = shortwebname.substring(0, 20) + "...";
                    if(shortpath.length > 20) shortpath = shortpath.substring(0, 20) + "...";
                    body += '<tr>\
                        <td><span class="ico ico-'+_rcEscHtml3(getExtName(rdata.files[i].name))+'"></span><span class="tname" title="'+_rcEscHtml3(rdata.files[i].name)+'">'+_rcEscHtml3(shortwebname)+'</span></td>\
                        <td><span title="'+_rcEscHtml3(rdata.files[i].dname)+'">'+_rcEscHtml3(shortpath)+'</span></td>\
                        <td>'+_rcEscHtml3(toSize(rdata.files[i].size))+'</td>\
                        <td>'+_rcEscHtml3(getLocalTime(rdata.files[i].time))+'</td>\
                        <td style="text-align: right;">\
                            <a class="btlink" href="javascript:;" onclick="reRecycleBin(\'' + _rcEscJsAttr3(rdata.files[i].rname) + '\',this)">'+lan.files.recycle_bin_re+'</a>\
                             | <a class="btlink" href="javascript:;" onclick="delRecycleBin(\'' + _rcEscJsAttr3(rdata.files[i].rname) + '\',this)">'+lan.files.recycle_bin_del+'</a>\
                        </td>\
                    </tr>';
                }
                $("#RecycleBody").html(body);
                return;
                break;
            case 4:
                var _rcEscHtml4 = function(s) {
                    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
                };
                var _rcEscJsAttr4 = function(s) {
                    return _rcEscHtml4(String(s == null ? '' : s).replace(/\\/g, '\\\\').replace(/'/g, "\\'"));
                };
                for(var i=0;i<rdata.files.length;i++){
                    if(reisImage(getFileName(rdata.files[i].name))){
                        var shortwebname = String(rdata.files[i].name || '');
                        var shortpath = String(rdata.files[i].dname || '');
                        if(shortwebname.length > 20) shortwebname = shortwebname.substring(0, 20) + "...";
                        if(shortpath.length > 20) shortpath = shortpath.substring(0, 20) + "...";
                        body += '<tr>\
                            <td><span class="ico ico-'+_rcEscHtml4(getExtName(rdata.files[i].name))+'"></span><span class="tname" title="'+_rcEscHtml4(rdata.files[i].name)+'">'+_rcEscHtml4(shortwebname)+'</span></td>\
                            <td><span title="'+_rcEscHtml4(rdata.files[i].dname)+'">'+_rcEscHtml4(shortpath)+'</span></td>\
                            <td>'+_rcEscHtml4(toSize(rdata.files[i].size))+'</td>\
                            <td>'+_rcEscHtml4(getLocalTime(rdata.files[i].time))+'</td>\
                            <td style="text-align: right;">\
                                <a class="btlink" href="javascript:;" onclick="reRecycleBin(\'' + _rcEscJsAttr4(rdata.files[i].rname) + '\',this)">'+lan.files.recycle_bin_re+'</a>\
                                 | <a class="btlink" href="javascript:;" onclick="delRecycleBin(\'' + _rcEscJsAttr4(rdata.files[i].rname) + '\',this)">'+lan.files.recycle_bin_del+'</a>\
                            </td>\
                        </tr>';
                    }
                }
                $("#RecycleBody").html(body);
                return;
                break;
            case 5:
                var _rcEscHtml5 = function(s) {
                    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
                };
                var _rcEscJsAttr5 = function(s) {
                    return _rcEscHtml5(String(s == null ? '' : s).replace(/\\/g, '\\\\').replace(/'/g, "\\'"));
                };
                for(var i=0;i<rdata.files.length;i++){
                    if(rdata.files[i].name.indexOf('BTDB_') != -1) continue;
                    if(!(reisImage(getFileName(rdata.files[i].name)))){
                        var shortwebname = String(rdata.files[i].name || '');
                        var shortpath = String(rdata.files[i].dname || '');
                        if(shortwebname.length > 20) shortwebname = shortwebname.substring(0, 20) + "...";
                        if(shortpath.length > 20) shortpath = shortpath.substring(0, 20) + "...";
                        body += '<tr>\
                                <td><span class="ico ico-'+_rcEscHtml5(getExtName(rdata.files[i].name))+'"></span><span class="tname" title="'+_rcEscHtml5(rdata.files[i].name)+'">'+_rcEscHtml5(shortwebname)+'</span></td>\
                                <td><span title="'+_rcEscHtml5(rdata.files[i].dname)+'">'+_rcEscHtml5(shortpath)+'</span></td>\
                                <td>'+_rcEscHtml5(toSize(rdata.files[i].size))+'</td>\
                                <td>'+_rcEscHtml5(getLocalTime(rdata.files[i].time))+'</td>\
                                <td style="text-align: right;">\
                                    <a class="btlink" href="javascript:;" onclick="reRecycleBin(\'' + _rcEscJsAttr5(rdata.files[i].rname) + '\',this)">'+lan.files.recycle_bin_re+'</a>\
                                     | <a class="btlink" href="javascript:;" onclick="delRecycleBin(\'' + _rcEscJsAttr5(rdata.files[i].rname) + '\',this)">'+lan.files.recycle_bin_del+'</a>\
                                </td>\
                            </tr>'
                    }
                }
                $("#RecycleBody").html(body);
                return;
        }
                
        
        var rbTitle = (window.lan && lan.files && lan.files.recycle_bin) || t('files.recycle_bin', '文件回收站');
        var rbNote = (window.lan && lan.files && lan.files.note_once_you_empty) || t('files.note_once_you_empty', '注意：关闭回收站，删除的文件无法恢复！');
        var rbEmpty = (window.lan && lan.files && lan.files.empty_the_recycle_bin) || t('files.empty_the_recycle_bin', '清空回收站');
        var rbAll = (window.lan && lan.files && lan.files.all) || t('files.all', '全部');
        var rbFolder = (window.lan && lan.files && lan.files.folder) || t('files.folder', '文件夹');
        var rbDocs = (window.lan && lan.files && lan.files.documents) || t('files.documents', '文件');
        var rbImg = (window.lan && lan.files && lan.files.image) || t('files.image', '图片');
        var rbDoc = (window.lan && lan.files && lan.files.document) || t('files.document', '文档');
        var rbName = (window.lan && lan.files && lan.files.file_name) || t('files.file_name', '文件名');
        var rbOrig = (window.lan && lan.files && lan.files.original_location) || t('files.original_location', '原位置');
        var rbSize = (window.lan && lan.files && lan.files.size) || t('files.size', '大小');
        var rbDelTime = (window.lan && lan.files && lan.files.time_of_deletion) || t('files.time_of_deletion', '删除时间');
        var rbAction = (window.lan && lan.files && lan.files.operations) || t('files.operations', '操作');

        var tablehtml = '<div class="re-head">\
                <div style="margin-left: 3px;" class="ss-text">\
                        <em>' + rbTitle + '</em>\
                        <div class="ssh-item">\
                                <input class="btswitch btswitch-ios" id="setRecycleBin" type="checkbox" '+(rdata.status?'checked':'')+'>\
                                <label class="btswitch-btn" for="setRecycleBin" onclick="setRecycleBin()"></label>\
                        </div>\
                </div>\
                <span style="line-height: 32px; margin-left: 30px;">' + rbNote + '</span>\
                <button style="float: right" class="btn btn-default btn-sm" onclick="closeRecycleBin();">' + rbEmpty + '</button>\
                </div>\
                <div class="re-con">\
                    <div class="re-con-menu">\
                        <p class="on" onclick="recycleBin(1)">' + rbAll + '</p>\
                        <p onclick="recycleBin(2)">' + rbFolder + '</p>\
                        <p onclick="recycleBin(3)">' + rbDocs + '</p>\
                        <p onclick="recycleBin(4)">' + rbImg + '</p>\
                        <p onclick="recycleBin(5)">' + rbDoc + '</p>\
                    </div>\
                    <div class="re-con-con">\
                    <div style="margin: 15px;" class="divtable">\
                    <table width="100%" class="table table-hover">\
                        <thead>\
                            <tr>\
                                <th>' + rbName + '</th><th>' + rbOrig + '</th>\
                                <th>' + rbSize + '</th><th width="150">' + rbDelTime + '</th>\
                                <th style="text-align: right;" width="110">' + rbAction + '</th>\
                            </tr>\
                        </thead>\
                    <tbody id="RecycleBody" class="list-list">'+body+'</tbody>\
            </table></div></div></div>';
        if(type == 'open'){
            layer.open({
                type: 1,
                shift: 5,
                closeBtn: 1,
                area: ['80%','606px'],
                title: lan.files.recycle_bin_title,
                content: tablehtml
            });
            
            if(window.location.href.indexOf("database") != -1){
                recycleBin(6);
                $(".re-con-menu p:last-child").addClass("on").siblings().removeClass("on");
            }else{
                recycleBin(1);
            }
        }
        $(".re-con-menu p").on('click', function(){
            $(this).addClass("on").siblings().removeClass("on");
        })
    },'json');
}

//去扩展名不处理
function getFileName(name){
    var text = name.split("/");
    var n = text.length-1;
    text = text[n];
    return text;
}

//判断图片文件
function reisImage(fileName){
    var exts = ['jpg','jpeg','png','bmp','gif','tiff','ico'];
    for(var i=0; i<exts.length; i++){
        if(fileName == exts[i]) {
            return true;
        }
    }
    return false;
}

//从回收站恢复文件
function reRecycleBin(path,obj){
    layer.confirm(lan.files.recycle_bin_re_msg,{title:lan.files.recycle_bin_re_title,closeBtn:2,icon:3},function(){
        var loadT = layer.msg(lan.files.recycle_bin_re_the,{icon:16,time:0,shade: [0.3, '#000']});
        $.post('/files/re_recycle_bin','path='+encodeURIComponent(path),function(rdata){
            layer.close(loadT);
            layer.msg(rdata.msg,{icon:rdata.status?1:5});
            $(obj).parents('tr').remove();
        },'json');
    });
}

//从回收站删除
function delRecycleBin(path,obj){
    layer.confirm(lan.files.recycle_bin_del_msg,{title:lan.files.recycle_bin_del_title,closeBtn:2,icon:3},function(){
        var loadT = layer.msg(lan.files.recycle_bin_del_the,{icon:16,time:0,shade: [0.3, '#000']});
        $.post('/files/del_recycle_bin','path='+encodeURIComponent(path),function(rdata){
            layer.close(loadT);
            layer.msg(rdata.msg,{icon:rdata.status?1:5});
            $(obj).parents('tr').remove();
        },'json');
    });
}

//清空回收站
function closeRecycleBin(){
    var confirmMsg = (window.lan && lan.files && lan.files.emptying_the_recycle_bin) || t('files.emptying_the_recycle_bin', '清空回收站操作会永久删除回收站中的文件，继续吗？');
    var titleText = (window.lan && lan.files && lan.files.empty_the_recycle_bin) || t('files.empty_the_recycle_bin', '清空回收站');
    var delWaitText = (window.lan && lan.files && lan.files.deleting_please_wait) || t('files.deleting_please_wait', '正在删除,请稍候...');
    layer.confirm(confirmMsg, {title: titleText, closeBtn: 1, icon: 3}, function(){
        var loadT = layer.msg("<div class='myspeed'>" + delWaitText + "</div>", {icon: 16, time: 0, shade: [0.3, '#000']});
        setTimeout(function(){
            getSpeed('.myspeed');
        }, 1000);
        $.post('/files/close_recycle_bin', '', function(rdata){
            layer.close(loadT);
            layer.msg(rdata.msg, {icon: rdata.status ? 1 : 5});
            $("#RecycleBody").html('');
        }, 'json');
    });
}


//回收站开关
function setRecycleBin(db){
    var procText = (window.lan && lan.files && lan.files.processing_please_wait) || t('files.processing_please_wait', '正在处理,请稍候...');
    var loadT = layer.msg(procText, {icon: 16, time: 0, shade: [0.3, '#000']});
    var data = {}
    if(db == 1){
        data = {db:db};
    }
    $.post('/files/recycle_bin',data,function(rdata){
        layer.close(loadT);
        layer.msg(rdata.msg,{icon:rdata.status?1:5});
    },'json');
}

function openFilename(obj){
    var $el = $(obj);
    var path = $el.attr('data-path') || $el.closest('[data-path]').attr('data-path');
    if(!path) return;

    var sizeStr = $el.attr('data-size') || $el.closest('[data-size]').attr('data-size');
    var fileSize = parseInt(sizeStr || '0', 10);

    var ext = (getSuffixName(path) || '').toLowerCase();
    if (!ext) {
        var dotIdx = path.lastIndexOf('.');
        if (dotIdx !== -1 && dotIdx < path.length - 1) {
            ext = path.substring(dotIdx + 1).toLowerCase();
        }
    }

    // 1. 图片格式 -> 图片预览
    if (inArray(ext, ['png', 'jpeg', 'jpg', 'gif', 'webp', 'bmp', 'ico'])) {
        getImage(path);
        return;
    }

    // 2. SVG 矢量图 -> SVG 专用预览窗口
    if (ext === 'svg') {
        var url = '/files/download?filename=' + encodeURIComponent(path);
        var svgTitle = (window.lan && lan.files && lan.files.svg_preview) || t('files.svg_preview', 'SVG预览');
        layer.open({
            type: 1,
            closeBtn: 1,
            title: svgTitle,
            area: ['600px', '500px'],
            maxmin: true,
            shadeClose: true,
            content: '<iframe width="100%" height="100%"\
                src="' + url + '"\
                frameborder="0"\
                border="0"\
                marginwidth="0"\
                marginheight="0"\
                scrolling="yes"\
                noresize=""\
                allowfullscreen="allowfullscreen"\
                mozallowfullscreen="mozallowfullscreen"\
                msallowfullscreen="msallowfullscreen"\
                oallowfullscreen="oallowfullscreen"\
                webkitallowfullscreen="webkitallowfullscreen"\
                allowfullscreen="true"></iframe>'
        });
        return;
    }

    // 3. 压缩包格式 -> 调起解压弹窗
    if (isCompressFile(path)) {
        unCompressFile(path);
        return;
    }

    // 4. 明确不支持文本在线查看的二进制/多媒体/办公文档格式黑名单
    var binaryExts = [
        'exe', 'dll', 'so', 'dylib', 'bin', 'pyc', 'pyo', 'class', 'o', 'obj',
        'db', 'sqlite', 'sqlite3', 'iso', 'img', 'dmg',
        'woff', 'woff2', 'ttf', 'eot', 'otf',
        'avi', 'mp4', 'mp3', 'flv', 'mkv', 'mov', 'wav', 'wmv', 'rmvb',
        'pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx'
    ];
    if (inArray(ext, binaryExts)) {
        var unsuppMsg = (window.lan && lan.files && lan.files.binary_preview_unsupported) || t('files.binary_preview_unsupported', '该类型文件不支持在线查看，请下载后使用对应软件打开');
        layer.msg(unsuppMsg, {icon: 0, maxWidth: 650});
        return;
    }

    // 5. 大于 2MB 的大文件防护拦截
    if (fileSize > 2097152) {
        var tooLargeMsg = (window.lan && lan.files && lan.files.file_too_large) || t('files.file_too_large', '文件大于2MB，暂不支持在线查看，建议下载或在终端中查看');
        layer.msg(tooLargeMsg, {icon: 0, maxWidth: 650});
        return;
    }

    // 6. 其余所有小文件（包含常规文本/脚本、以及无后缀如 config/HEAD/Dockerfile 等）放行在线编辑
    onlineEditFile(0, path);
}

function searchFile(p){
    getFiles(p);
}

//处理排序
function listFileOrder(skey, obj){
    var or = getCookie('file_order');
    var orderType = 'desc';
    if(or){
        var or_arr = or.split('|');
        if(or.split('|')[1] == 'desc'){
            orderType = 'asc';
        } else if (or_arr[1] == 'asc'){
            orderType = 'none';
        } else {
            orderType = 'desc';
        }
    }
    setCookie('file_order',skey + '|' + orderType);
    getFiles(1);
    // console.log(obj,orderType);
    // if(orderType == 'desc'){
    //  $(obj).find(".glyphicon-triangle-top").remove();
    //  $(obj).append("<span class='glyphicon glyphicon-triangle-bottom' style='margin-left:5px;color:#bbb'></span>");
    // } else {
    //  $(obj).find(".glyphicon-triangle-bottom").remove();
    //  $(obj).append("<span class='glyphicon glyphicon-triangle-top' style='margin-left:5px;color:#bbb'></span>");
    // }
}

function makeFilePage(showRow, page = ''){
    var rows = ['10','50','100','200','500','1000','2000'];
    var rowOption = '';
    for(var i=0;i<rows.length;i++){
        var rowSelected = '';
        if(showRow == rows[i]) rowSelected = 'selected';
        rowOption += '<option value="'+rows[i]+'" '+rowSelected+'>'+rows[i]+'</option>';
    }
    
    var perPageText = (window.lan && lan.files && lan.files.per_page) || t('files.per_page', '每页');
    var itemText = (window.lan && lan.files && lan.files.item) || t('files.item', '条');

    //分页
    $("#filePage").html(page);
    $("#filePage div").append("<span class='Pcount-item'>" + perPageText + "<select name='file_page' style='margin-left: 3px;margin-right: 3px;border:#ddd 1px solid;' class='showRow'>"+rowOption+"</select>" + itemText + "</span>");
    $("#filePage .Pcount").css("left","16px"); 
}
function getMatchTime(a) {
    var fileTimeStr = getLocalTime(a);
    var currentTimeStr = new Date().format("yyyy/MM/dd hh:mm:ss");
    
    var fileParts = fileTimeStr.split(/([\/\s:])/);
    var currParts = currentTimeStr.split(/([\/\s:])/);
    
    var matchStr = "";
    var restStr = "";
    var matched = true;
    
    for (var i = 0; i < fileParts.length; i++) {
        if (matched && fileParts[i] === currParts[i]) {
            if (i % 2 !== 0) {
                if (i + 1 < fileParts.length && fileParts[i+1] === currParts[i+1]) {
                    matchStr += fileParts[i];
                } else {
                    matched = false;
                    restStr += fileParts[i];
                }
            } else {
                matchStr += fileParts[i];
            }
        } else {
            matched = false;
            restStr += fileParts[i];
        }
    }
    
    if (matchStr !== "") {
        return "<span style='color:red;'>" + matchStr + "</span>" + restStr;
    }
    return restStr;
}

//取数据
function getFiles(Path) {
    if(isNaN(Path)){
        var p = 1;
    } else {
        var p = Path;
        Path = getCookie('open_dir_path');
    }

    var post = {};
    post['path'] = Path;
    post['p'] = p;

    var file_row = $.cookie('file_row');
    if(!file_row) {
        file_row = '100';
    }
    post['row'] = file_row;

    var body = '';
    var totalSize = 0;

    var search = '';
    var search_file = $("#search_file").val();

    if(search_file.length > 0){
        post['search'] = search_file;
    }

    var search_all = '';
    var all = $('#search_all').hasClass('active');
    if(all){
        post['all'] = 'yes';
    }

    var file_order = $.cookie('file_order');
    if (file_order){
        post['order'] = file_order.replace('|',' ');
    } else {
        post['order'] = 'fname asc';
    }


    var loadT = layer.load();
    $.post('/files/get_dir', post, function(rdata) {
        layer.close(loadT);

        // 列举失败时后端回的是 {status:false, msg:...}：safePath 会拒 /www、/www/server
        // 以及面板敏感子目录（如 <面板根>/data），登录态失效同理。这种 payload 里没有
        // dir 也没有 files。点面包屑上层路径（/www/server/xxx -> www -> server）就走到
        // 这里；以前会一路落到「按文件列表渲染」那一步，对 undefined 取 length 直接
        // 抛 TypeError，列表停在上一个目录、loading 已关闭，用户只看到控制台红字。
        // 这里必须早退并给出提示。
        if (!rdata || typeof rdata !== 'object' || rdata.status === false) {
            var dirFailMsg = (rdata && rdata.msg) ? rdata.msg : t('files.msg_dir_unavailable', '该目录无法打开');
            layer.msg(yfMsgEscape(dirFailMsg), {icon: 5, time: 3000});
            return;
        }
        // 正常返回也兜一层：dir/files 缺失按空列表处理（空目录后端会给 []，
        // 但历史版本/插件回调不保证），避免下面任何一处 .length 再炸
        if (rdata.dir == null) {
            rdata.dir = [];
        }
        if (rdata.files == null) {
            rdata.files = [];
        }

        // 路径与条目名都来自用户可控目录：模板拼接统一用转义后的值，
        // 地址栏/标签页/cookie/后续请求仍用原始值（rawPath / rawName）避免影响正常路径
        var rawPath = rdata.path;
        if (typeof rdata.path === 'string') {
            rdata.path = yfFilesJsStr(rdata.path);
        }

        window.currentFiles = [];
        window.currentFilesMap = {};
        if (rdata.dir) {
            for (var i = 0; i < rdata.dir.length; i++) {
                var fmp = rdata.dir[i].split(";");
                window.currentFiles.push(fmp[0]);
                window.currentFilesMap[fmp[0]] = {
                    size: parseInt(fmp[1]),
                    isDir: true
                };
            }
        }
        if (rdata.files) {
            for (var i = 0; i < rdata.files.length; i++) {
                if (rdata.files[i] == null) continue;
                var fmp = rdata.files[i].split(";");
                window.currentFiles.push(fmp[0]);
                window.currentFilesMap[fmp[0]] = {
                    size: parseInt(fmp[1]),
                    isDir: false
                };
            }
        }

        //构建分页
        makeFilePage(file_row,rdata.page);

        var calcText = (window.lan && lan.files && lan.files.calculate) || t('files.calculate', '计算');
        var copyPathText = (window.lan && lan.files && lan.files.copy_path) || t('files.copy_path', '复制路径');
        var copyText = (window.lan && lan.files && lan.files.copy) || t('files.copy', '复制');
        var cutText = (window.lan && lan.files && lan.files.cut) || t('files.cut', '剪切');
        var renameText = (window.lan && lan.files && lan.files.rename) || t('files.rename', '重命名');
        var permText = (window.lan && lan.files && lan.files.permissions) || t('files.permissions', '权限');
        var zipText = (window.lan && lan.files && lan.files.compress) || t('files.compress', '压缩');
        var unzipText = (window.lan && lan.files && lan.files.unzip) || t('files.unzip', '解压');
        var editText = (window.lan && lan.files && lan.files.edit) || t('files.edit', '编辑');
        var previewText = (window.lan && lan.files && lan.files.preview) || t('files.preview', '预览');
        var downloadText = (window.lan && lan.files && lan.files.download) || t('files.download', '下载');
        var deleteText = (window.lan && lan.files && lan.files.delete) || t('files.delete', '删除');
        var fileNameLabel = (window.lan && lan.files && lan.files.file_name) || t('files.file_name', '文件名');
        var fileSizeLabel = (window.lan && lan.files && lan.files.size) || t('files.size', '大小');
        var fileMtimeLabel = (window.lan && lan.files && lan.files.last_modified) || t('files.last_modified', '修改时间');
        var filePermLabel = (window.lan && lan.files && lan.files.permissions) || t('files.permissions', '权限');
        var fileOwnLabel = (window.lan && lan.files && lan.files.owner) || t('files.owner', '所有者');
        var fileActionLabel = (window.lan && lan.files && lan.files.operations) || t('files.operations', '操作');

        for (var i = 0; i < rdata.dir.length; i++) {
            var fmp = rdata.dir[i].split(";");
            var rawName = fmp[0];
            var cnametext = rawName + fmp[5];

            if(cnametext.length>100){
                cnametext = cnametext.substring(0,100) + '...';
            }

            if(isChineseChar(cnametext)){
                if(cnametext.length>60){
                    cnametext = cnametext.substring(0,60) + '...';
                }
            }

            // 截断按原始名长度算，转义放在进模板前
            cnametext = yfFilesText(cnametext);
            fmp[5] = yfFilesText(fmp[5]);
            fmp[0] = yfFilesJsStr(rawName);

            var timetext ='--';
            if(getCookie('rank') == 'a'){
                //列表展示
                $("#set_list").addClass("active");
                $("#set_icon").removeClass("active");
                body += "<tr class='folderBoxTr' data-path='" + rdata.path + "/" + fmp[0] + "' filetype='dir'>\
                    <td><input type='checkbox' name='id' value='"+fmp[0]+"'></td>\
                    <td class='column-name'><span class='cursor' onclick=\"getFiles('" + rdata.path + "/" + fmp[0] + "')\">\
                    <span class='ico ico-folder'></span><a class='text' title='" + fmp[0] + fmp[5] + "'>" + cnametext + "</a></span></td>\
                    <td style='text-align: center;'><a class='btlink calculate-size-btn' onclick=\"calculateDirSize(event, this, '" + rdata.path + "/" + fmp[0] + "')\">" + calcText + "</a></td>\
                    <td style='text-align: center;'>"+getMatchTime(fmp[2])+"</td>\
                    <td style='text-align: center;'>"+fmp[3]+"</td>\
                    <td style='text-align: center;'>"+fmp[4]+"</td>\
                    <td class='editmenu' style='text-align: right; padding-right: 15px;'><span>\
                        <a class='btlink' href='javascript:;' onclick=\"copyFilenameText('" + rdata.path +"/"+ fmp[0] + "')\">" + copyPathText + "</a> | \
                        <a class='btlink' href='javascript:;' onclick=\"copyFile('" + rdata.path +"/"+ fmp[0] + "')\">" + copyText + "</a> | \
                        <a class='btlink' href='javascript:;' onclick=\"cutFile('" + rdata.path +"/"+ fmp[0]+ "')\">" + cutText + "</a> | \
                        <a class='btlink' href='javascript:;' onclick=\"reName(0,'" + fmp[0] + "');\">" + renameText + "</a> | \
                        <a class='btlink' href='javascript:;' onclick=\"setChmod(0,'" + rdata.path + "/"+fmp[0] + "');\">" + permText + "</a> | \
                        <a class='btlink' href='javascript:;' onclick=\"zip('" + rdata.path +"/" +fmp[0] + "');\">" + zipText + "</a> | \
                        <a class='btlink' href='javascript:;' onclick=\"deleteDir('" + rdata.path +"/"+ fmp[0] + "')\">" + deleteText + "</a></span>\
                    </td>\
                </tr>";
            } else {
                //图标展示
                $("#set_icon").addClass("active");
                $("#set_list").removeClass("active");
                body += "<div class='file folderBox menufolder' data-path='" + rdata.path + "/" + fmp[0] + "' filetype='dir' title='"+fileNameLabel+"：" + fmp[0]+"&#13;"+fileSizeLabel+"：" 
                        + toSize(fmp[1])+"&#13;"+fileMtimeLabel+"："+getLocalTime(fmp[2])+"&#13;"+filePermLabel+"："+fmp[3]+"&#13;"+fileOwnLabel+"："+fmp[4]+"'>\
                        <input type='checkbox' name='id' value='"+fmp[0]+"'>\
                        <div class='ico ico-folder' ondblclick=\"getFiles('" + rdata.path + "/" + fmp[0] + "')\"></div>\
                        <div class='titleBox' onclick=\"getFiles('" + rdata.path + "/" + fmp[0] + "')\">\
                            <span class='tname'>" + fmp[0] + "</span>\
                        </div>\
                    </div>";
            }
        }

        for (var i = 0; i < rdata.files.length; i++) {
            if(rdata.files[i] == null) continue;
            var fmp = rdata.files[i].split(";");
            var bodyZip = '';
            var download = '';
            var rawName = fmp[0];
            var cnametext = rawName + fmp[5];

            if(isChineseChar(cnametext)){
                if(cnametext.length>60){
                    cnametext = cnametext.substring(0,60) + '...';
                }
            } else{
                if( cnametext.length > 100 ){
                    cnametext = cnametext.substring(0,100) + '...';
                }
            }

            // 截断按原始名长度算，转义放在进模板前
            cnametext = yfFilesText(cnametext);
            fmp[5] = yfFilesText(fmp[5]);
            fmp[0] = yfFilesJsStr(rawName);

            var displayCompress = 1;
            if(isCompressFile(fmp[0])){
                bodyZip = "<a class='btlink' href='javascript:;' onclick=\"unCompressFile('" + rdata.path +"/" +fmp[0] + "')\">" + unzipText + "</a> | ";
            } else {
                bodyZip = "<a class='btlink' href='javascript:;' onclick=\"zip('" + rdata.path +"/" +fmp[0] + "');\">" + zipText + "</a> | ";
            }
            
            if(isText(fmp[0])){
                bodyZip += "<a class='btlink' href='javascript:;' onclick=\"onlineEditFile(0,'" + rdata.path +"/"+ fmp[0] + "')\">" + editText + "</a> | ";
            }

            if(isImage(fmp[0])){
                download = "<a class='btlink' href='javascript:;' onclick=\"getImage('" + rdata.path +"/"+ fmp[0] + "')\">" + previewText + "</a> | ";
            } else {
                download = "<a class='btlink' href='javascript:;' onclick=\"getFileBytes('" + rdata.path +"/"+ fmp[0] + "',"+fmp[1]+")\">" + downloadText + "</a> | ";
            }
            
            totalSize +=  parseInt(fmp[1]);
            if(getCookie("rank")=="a"){
                body += "<tr style='cursor:pointer;' class='folderBoxTr' data-path='" + rdata.path +"/"+ fmp[0] + "' data-size='" + fmp[1] + "' filetype='" + fmp[0] + "' ondblclick='openFilename(this)'>\
                    <td><label><input type='checkbox' name='id' value='"+fmp[0]+"'></label></td>\
                    <td class='column-name'><span class='ico ico-"+(getExtName(fmp[0]))+"'></span><a class='text' title='" + fmp[0] + fmp[5] + "'>" + cnametext + "</a></td>\
                    <td style='text-align: center;'>" + (toSize(fmp[1])) + "</td>\
                    <td style='text-align: center;'>"+ ((fmp[2].length > 11)?fmp[2]:getMatchTime(fmp[2])) + "</td>\
                    <td style='text-align: center;'>"+fmp[3]+"</td>\
                    <td style='text-align: center;'>"+fmp[4]+"</td>\
                    <td class='editmenu' style='text-align: right; padding-right: 15px;'>\
                    <span><a class='btlink' href='javascript:;' onclick=\"copyFilenameText('" + rdata.path +"/"+ fmp[0] + "')\">" + copyPathText + "</a> | \
                    <a class='btlink' href='javascript:;' onclick=\"copyFile('" + rdata.path +"/"+ fmp[0] + "')\">" + copyText + "</a> | \
                    <a class='btlink' href='javascript:;' onclick=\"cutFile('" + rdata.path +"/"+ fmp[0] + "')\">" + cutText + "</a> | \
                    <a class='btlink' href='javascript:;' onclick=\"reName(0,'" + fmp[0] + "')\">" + renameText + "</a> | \
                    <a class='btlink' href=\"javascript:setChmod(0,'" + rdata.path +"/"+ fmp[0] + "');\">" + permText + "</a> | "
                    + bodyZip
                    + download
                    + "<a class='btlink' href='javascript:;' onclick=\"deleteFile('" + rdata.path +"/"+ fmp[0] + "')\">" + deleteText + "</a>\
                    </span></td>\
                </tr>";
            }
            else{
                body += "<div class='file folderBox menufile' data-path='" + rdata.path +"/"+ fmp[0] + "' data-size='" + fmp[1] + "' filetype='"+fmp[0]+"' title='"+fileNameLabel+"：" + fmp[0]+"&#13;"+fileSizeLabel+"："
                    + toSize(fmp[1])+"&#13;"+fileMtimeLabel+"："+getLocalTime(fmp[2])+"&#13;"+filePermLabel+"："+fmp[3]+"&#13;"+fileOwnLabel+"："+fmp[4]+"' >\
                    <input type='checkbox' name='id' value='"+fmp[0]+"' />\
                    <div data-path='" + rdata.path +"/"+ fmp[0] + "' data-size='" + fmp[1] + "' filetype='"+fmp[0]+"' class='ico ico-"+(getExtName(fmp[0]))+"' ondblclick='javascript;openFilename(this);'></div>\
                    <div class='titleBox' data-path='" + rdata.path +"/"+ fmp[0] + "' data-size='" + fmp[1] + "' ondblclick='javascript:openFilename(this);'>\
                        <span class='tname'>" + fmp[0] + "</span>\
                    </div>\
                </div>";
            }
        }
        var totalInfoTpl = (window.lan && lan.files && lan.files.total_of_directory_and) || t('files.total_of_directory_and', '目录: {1} 个, 文件: {2} 个, 大小: ');
        var getText = (window.lan && lan.files && lan.files.get) || t('files.get', '获取');
        var calcBtnHtml = '';
        if (rdata.dir && rdata.dir.length > 0) {
            calcBtnHtml = '<a class="btlink ml5" onClick="getPathSize()">' + getText + '</a>';
        }
        var dirInfo = totalInfoTpl.replace('{1}',rdata.dir.length+'').replace('{2}',rdata.files.length+'')+'<font id="pathSize">'
            + (toSize(totalSize)) + calcBtnHtml + '</font>';
        $("#dir_info").html(dirInfo);
        calcPathWidth();
        if( getCookie('rank') == 'a' ){

            // console.log(post['order']);
            var size_icon = '<span class="glyphicon glyphicon-triangle-top" style="margin-left:5px;color:#bbb">';
            if (post['order'] == 'size desc'){
                size_icon = '<span class="glyphicon glyphicon-triangle-bottom" style="margin-left:5px;color:#bbb">';
            } else if (post['order'] == 'size asc'){
                size_icon = '<span class="glyphicon glyphicon-triangle-top" style="margin-left:5px;color:#bbb">';
            } else {
                size_icon = '<span class="glyphicon glyphicon-option-horizontal" style="top:3px;margin-left:5px;color:#bbb">';
            }

            var mtime_icon = '<span class="glyphicon glyphicon-triangle-top" style="margin-left:5px;color:#bbb">';
            if (post['order'] == 'mtime desc'){
                mtime_icon = '<span class="glyphicon glyphicon-triangle-bottom" style="margin-left:5px;color:#bbb">';
            } else if (post['order'] == 'mtime asc'){
                mtime_icon = '<span class="glyphicon glyphicon-triangle-top" style="margin-left:5px;color:#bbb">';
            } else {
                mtime_icon = '<span class="glyphicon glyphicon-option-horizontal" style="top:3px;margin-left:5px;color:#bbb">';
            }

            var fname_icon = '<span class="glyphicon glyphicon-triangle-top" style="margin-left:5px;color:#bbb">';
            if (post['order'] == 'fname desc'){
                fname_icon = '<span class="glyphicon glyphicon-triangle-bottom" style="margin-left:5px;color:#bbb">';
            } else if (post['order'] == 'fname asc'){
                fname_icon = '<span class="glyphicon glyphicon-triangle-top" style="margin-left:5px;color:#bbb">';
            } else {
                fname_icon = '<span class="glyphicon glyphicon-option-horizontal" style="top:3px;margin-left:5px;color:#bbb">';
            }

            var tablehtml = '<table width="100%" border="0" cellpadding="0" cellspacing="0" class="table table-hover">\
                <thead>\
                    <tr>\
                        <th width="30"><label><input type="checkbox" id="setBox" placeholder=""></label></th>\
                        <th onclick="listFileOrder(\'fname\',this)" style="cursor: pointer;">' + fileNameLabel + fname_icon + '</th>\
                        <th onclick="listFileOrder(\'size\',this)" style="cursor: pointer; text-align: center;" width="90">' + fileSizeLabel + size_icon + '</th>\
                        <th onclick="listFileOrder(\'mtime\',this)" style="cursor: pointer; text-align: center;" width="150">' + fileMtimeLabel + mtime_icon + '</th>\
                        <th style="text-align: center;" width="70">' + filePermLabel + '</th>\
                        <th style="text-align: center;" width="80">' + fileOwnLabel + '</th>\
                        <th style="text-align: right; padding-right: 15px;" width="380">' + fileActionLabel + '</th>\
                    </tr>\
                </thead>\
                <tbody id="filesBody" class="list-list">'+body+'</tbody>\
            </table>';
            $("#fileCon").removeClass("fileList").html(tablehtml);
            $("#tipTools").css({"box-sizing": "border-box", "width": "100%", "left": "0", "right": "0"});
        } else {
            $("#fileCon").addClass("fileList").html(body);
            $("#tipTools").css({"box-sizing": "border-box", "width": "100%", "left": "0", "right": "0"});
        }
        calcPathWidth();
        $("#DirPathPlace input").val(rawPath);
        var newLabel = (window.lan && lan.files && lan.files.new) || t('files.new', '新建');
        var createFolderLabel = (window.lan && lan.files && lan.files.create_new_folder) || t('files.create_new_folder', '新建目录');
        var createFileLabel = (window.lan && lan.files && lan.files.create_new_blank_file) || t('files.create_new_blank_file', '新建空白文件');
        var backLabel = (window.lan && lan.files && lan.files.back_parent) || t('files.back_parent', '返回上一级');
        var refreshLabel = (window.lan && lan.public && lan.public.refresh) || t('public.refresh', '刷新');

        var BarTools = '<div class="btn-group">\
            <button class="btn btn-default btn-sm dropdown-toggle" type="button" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false">\
                ' + newLabel + '<span class="caret"></span>\
            </button>\
            <ul class="dropdown-menu">\
                <li><a href="javascript:createDir(0,\'' + yfFilesJsStr(Path) + '\');"><span class="glyphicon glyphicon-folder-open"></span> ' + createFolderLabel + '</a></li>\
                <li><a href="javascript:createFile(0,\'' + yfFilesJsStr(Path) + '\');"><span class="glyphicon glyphicon-file"></span> ' + createFileLabel + '</a></li>\
            </ul>\
        </div>';
        if (rawPath != '/') {
            BarTools += ' <button onclick="javascript:backDir();" class="btn btn-default btn-sm glyphicon glyphicon-arrow-left" title="' + backLabel + '"></button>';
        }
        setCookie('open_dir_path',rawPath);
        BarTools += ' <button onclick="javascript:yfRefreshBtn(this, function(){ getFiles(\'' + rdata.path + '\'); });" class="btn btn-default btn-sm glyphicon glyphicon-refresh" title="' + refreshLabel + '"></button>\
            <button onclick="webShell(\'' + rdata.path + '\')" title="终端" type="button" class="btn btn-default btn-sm"><em class="ico-cmd"></em></button>';

        $("#setBox").prop("checked", false);
        $("#BarTools").html(BarTools);
        showSeclect();
        
        $("input[name=id]").off("click").on('click', function(e){
            e.stopPropagation();
            if($(this).prop("checked")) {
                $(this).parents("tr").addClass("ui-selected");
            }
            else{
                $(this).parents("tr").removeClass("ui-selected");
            }
            showSeclect();
        });

        $("#filesBody td:first-child").off("click").on('click', function(e){
            e.stopPropagation();
            if (e.target.tagName !== 'INPUT') {
                var $checkbox = $(this).find('input[name=id]');
                var isChecked = !$checkbox.prop("checked");
                $checkbox.prop("checked", isChecked);
                if(isChecked) {
                    $(this).parents("tr").addClass("ui-selected");
                }
                else{
                    $(this).parents("tr").removeClass("ui-selected");
                }
                showSeclect();
            }
        });

        $("#setBox").off("click").on('click', function(e) {
            e.stopPropagation();
            if ($(this).prop("checked")) {
                $("input[name=id]").prop("checked", true);
                $("#filesBody > tr").addClass("ui-selected");
                
            } else {
                $("input[name=id]").prop("checked", false);
                $("#filesBody > tr").removeClass("ui-selected");
            }
            showSeclect();
        });
        //阻止冒泡
        $("#filesBody .btlink").off("click").on('click', function(e){
            e.stopPropagation();
        });
        $("#filesBody td:first-child").off("dblclick").on('dblclick', function(e){
            e.stopPropagation();
        });


        //禁用右键
        $("#fileCon").off("contextmenu").on("contextmenu", function(e){
            return false;
        });
        bindselect();

        // //绑定右键
        $("#fileCon").off("mousedown").on('mousedown', function(e){
            var count = totalFile();
            if(e.which == 3) {
                if(count>1){
                    rightMenuClickAll(e);
                } else {
                    return;
                }
            }
        });

        $(".folderBox,.folderBoxTr").off("mousedown").on('mousedown', function(e){
            var box = $(this);
            var option = rightMenuClick(box.attr("filetype"),box.attr("data-path"),box.find("input").val());
            box.contextify(option);
        });
        
        //每页行数
        $(".showRow").off("change").on('change', function(){
            setCookie('file_row',$(this).val());
            getFiles(p);
        });
        pathPlaceBtn(rawPath);
        if(typeof(updateActiveTabPath) == "function") updateActiveTabPath(rawPath);
        if(typeof(renderFileTabs) == "function") renderFileTabs();
        calcPathWidth();
        setTimeout(calcPathWidth, 50);
    },'json');
    // setTimeout(function(){getCookie('open_dir_path');},200);
}


//统计选择数量
function totalFile(){
    var el = $("input[name='id']");
    var len = el.length;
    var count = 0;
    for(var i=0;i<len;i++){
        if(el[i].checked == true){
            count++;
        }
    }
    return count;
}
//绑定操作
function bindselect(){
    $("#filesBody,#fileCon").selectable({
        autoRefresh: false,
        filter:"tr,.folderBox",
        cancel: "a,span,input,label,.ico-folder",
        selecting:function(e){
            $(".ui-selecting").find("input").prop("checked", true);
            showSeclect();
        },
        selected:function(e){
            $(".ui-selectee").find("input").prop("checked", false);
            $(".ui-selected", this).each(function() {
                $(this).find("input").prop("checked", true);
                showSeclect();
            });
        },
        unselecting:function(e){
            $(".ui-selectee").find("input").prop("checked", false);
            $(".ui-selecting").find("input").prop("checked", true);
            showSeclect();
            $("#rmenu").hide();
        }
    });
    $("#filesBody,#fileCon").selectable("refresh");
    //重绑图标点击事件
    $(".ico-folder").on('click', function(){
        $(this).parent().addClass("ui-selected").siblings().removeClass("ui-selected");
        $(".ui-selectee").find("input").prop("checked", false);
        $(this).prev("input").prop("checked", true);
        showSeclect();
    })
}
//选择操作
function showSeclect(){
    var count = totalFile();
    var batchTools = '';
    var $batch = $("#Batch");

    // 动态定位：拉开与回收站的距离（>=20px），杜绝粘连
    var $trash = $("#recycle_bin");
    var rightPos = 216; // 默认保底间隙位置 (107 + 88 + 21)
    if ($trash.length && $trash.is(':visible')) {
        var $parent = $batch.offsetParent();
        var parentW = ($parent && $parent.length) ? $parent.width() : 0;
        var trashPos = $trash.position();
        if (parentW > 0 && trashPos && typeof trashPos.left === 'number') {
            // 回收站左边框距离包含块右边缘的像素距离
            var trashLeftFromRight = parentW - trashPos.left;
            var gap = 20; // 宽裕明显的呼吸间距
            rightPos = Math.max(216, trashLeftFromRight + gap);
        } else {
            var trashRight = parseInt($trash.css('right')) || 107;
            var trashMarginRight = parseInt($trash.css('margin-right')) || 0;
            var trashWidth = $trash.outerWidth() || 88;
            var gap = 20;
            rightPos = Math.max(216, trashRight + trashMarginRight + trashWidth + gap);
        }
    }
    $batch.css('right', rightPos + 'px');

    if(count > 1){
        var copyText = (window.lan && lan.files && lan.files.copy) || t('files.copy', '复制');
        var cutText = (window.lan && lan.files && lan.files.cut) || t('files.cut', '剪切');
        var permText = (window.lan && lan.files && lan.files.permission) || t('files.permission', '权限');
        var zipText = (window.lan && lan.files && lan.files.compress) || t('files.compress', '压缩');
        var delText = (window.lan && lan.files && lan.files.delete) || t('files.delete', '删除');
        batchTools = '<button onclick="javascript:batch(1);" class="btn btn-default btn-sm">' + copyText + '</button>\
          <button onclick="javascript:batch(2);" class="btn btn-default btn-sm">' + cutText + '</button>\
          <button onclick="javascript:batch(3);" class="btn btn-default btn-sm">' + permText + '</button>\
          <button onclick="javascript:batch(5);" class="btn btn-default btn-sm">' + zipText + '</button>\
          <button onclick="javascript:batch(4);" class="btn btn-default btn-sm">' + delText + '</button>';
    } else {
        // 未勾选或单选时，判断是否有待粘贴项目（单文件或批量）
        var copyName = getCookie('copyFileName');
        var cutName = getCookie('cutFileName');
        var isSinglePaste = (copyName && copyName !== 'null') ? copyName : ((cutName && cutName !== 'null') ? cutName : null);
        var isBatch = getCookie('BatchSelected');
        var batchType = getCookie('BatchPaste');
        var hasBatchPaste = (isBatch == 1 || isBatch == '1') && (batchType == 1 || batchType == '1' || batchType == 2 || batchType == '2');

        if (isSinglePaste) {
            var pasteLabel = (window.lan && lan.files && lan.files.paste) || t('files.paste', '粘贴');
            var fn = getFileName(isSinglePaste).replace(/'/g, "\\'");
            batchTools = '<button id="btnPasteFile" onclick="javascript:pasteFile(\'' + fn + '\');" class="btn btn-success btn-sm" style="display:inline-flex;align-items:center;height:30px;"><span class="glyphicon glyphicon-paste" style="margin-right:4px;"></span>' + pasteLabel + '</button>';
        } else if (hasBatchPaste) {
            var pasteAllLabel = (window.lan && lan.files && (lan.files.paste_all || lan.files.paste)) || t('files.paste_all', '粘贴所有');
            batchTools = '<button id="btnBatchPaste" onclick="javascript:batchPaste();" class="btn btn-success btn-sm" style="display:inline-flex;align-items:center;height:30px;"><span class="glyphicon glyphicon-paste" style="margin-right:4px;"></span>' + pasteAllLabel + '</button>';
        }
    }
    $batch.html(batchTools);

    // 计算已选中文件大小
    var total_size = 0;
    $("input[name='id']:checked").each(function(){
        var filename = $(this).val();
        if (window.currentFilesMap && window.currentFilesMap[filename]) {
            var fInfo = window.currentFilesMap[filename];
            if (fInfo.size && fInfo.size > 0) {
                total_size += fInfo.size;
            }
        }
    });

    if (count > 0) {
        var size_text = "";
        if (total_size === 0) {
            size_text = "0B";
        } else {
            var mb = total_size / 1024 / 1024;
            if (mb < 1024) {
                size_text = parseFloat(mb.toFixed(2)) + "MB";
            } else {
                var gb = mb / 1024;
                size_text = parseFloat(gb.toFixed(2)) + "G";
            }
        }
        $("#selectSize").html("选中文件: " + size_text).show();
    } else {
        $("#selectSize").hide();
    }
}

//滚动条事件
$(window).on('scroll', function () {
    if($(window).scrollTop() > 16){
        var boxW = $(".file-box").width();
        $("#tipTools").css({
            "position":"fixed",
            "top":"0",
            "left":"195px",
            "width": boxW + "px",
            "box-sizing": "border-box",
            "box-shadow":"0 1px 10px 3px #ccc"
        });
    }else{
        $("#tipTools").css({
            "position":"absolute",
            "top":"42px",
            "left":"0",
            "right":"0",
            "width":"100%",
            "box-sizing": "border-box",
            "box-shadow":"none"
        });
    }
});

function calcPathWidth() {
    var containerWidth = $("#tipTools").innerWidth() || $(".file-box").width() || 1000;
    var contentWidth = containerWidth - 30;
    var rightSearchWidth = $(".search").outerWidth(true) || 320;
    if (rightSearchWidth < 300) rightSearchWidth = 300;
    var $dirInfoParent = $("#dir_info").parent();
    var dirInfoWidth = $dirInfoParent.outerWidth(true) || 240;
    if (dirInfoWidth < 240) dirInfoWidth = 240;
    var leftBtnsWidth = ($("#backBtn").outerWidth(true) || 32) + ($(".refreshBtn").outerWidth(true) || 32);
    var safeGap = 45;
    var available = contentWidth - rightSearchWidth - dirInfoWidth - leftBtnsWidth - safeGap;
    if (available < 140) available = 140;
    $("#PathPlaceBtn").width(available);
    $("#DirPathPlace input").width(available);
    pathLeft();
}

$("#tipTools").css({"box-sizing": "border-box", "width": "100%", "left": "0", "right": "0"});
calcPathWidth();
window.onresize = function(){
    $("#tipTools").css({"box-sizing": "border-box", "width": "100%", "left": "0", "right": "0"});
    calcPathWidth();
    isDiskWidth();
    showSeclect();
}

//批量操作
function batch(type,access){
    var path = $("#DirPathPlace input").val();
    var el = document.getElementsByTagName('input');
    var len = el.length;
    var data='path='+path+'&type='+type;
    var name = 'data';
    var datas = [];
    
    var oldType = getCookie('BatchPaste');

    for(var i=0;i<len;i++){
        if(el[i].checked == true && el[i].value != 'on'){
            datas.push(el[i].value)
        }
    }
    data += "&data=" + encodeURIComponent(JSON.stringify(datas))
    
    if(type == 3 && access == undefined){
        setChmod(0,lan.files.all);
        return;
    }
    
    if(type < 3) {
        setCookie('BatchSelected', '1');
        setCookie('BatchPaste',type);
        setCookie('copyFileName', null);
        setCookie('cutFileName', null);
    }
    
    if(access == 1){
        var access = $("#access").val();
        var chown = $("#chown").val();
        data += '&access='+access+'&user='+chown;
        layer.closeAll();
    }
    if(type == 4){
        allDeleteFileSub(data,path);
        setCookie('BatchPaste',oldType);
        return;
    }
    
    if(type == 5){
        var names = '';
        for(var i=0;i<len;i++){
            if(el[i].checked == true && el[i].value != 'on'){
                names += path + "/" + el[i].value + ',';
            }
        }
        // console.log(names);
        zip(names);
        return;
    }
        
    myloadT = layer.msg("<div class='myspeed'>正在处理,请稍候...</div>",{icon:16,time:0,shade: [0.3, '#000']});
    setTimeout(function(){getSpeed('.myspeed');},1000);
    // console.log(data);
    $.post('/files/set_batch_data',data,function(rdata){
        layer.close(myloadT);
        getFiles(path);
        layer.msg(rdata.msg,{icon:1});
    },'json');
}

//批量粘贴
function batchPaste(){
    var path = $("#DirPathPlace input").val();
    var type = getCookie('BatchPaste');
    if(!type || type === 'null') return;
    var data = 'type='+type+'&path='+path;

    // 立即消费批量剪贴板并隐藏粘贴按钮，确保一次批量复制或剪切仅能粘贴一次
    setCookie('BatchSelected', null);
    setCookie('BatchPaste', null);
    showSeclect();

    $.post('/files/check_exists_files',{dfile:path},function(rdata){
        var result = (rdata && rdata.data) ? rdata.data : (Array.isArray(rdata) ? rdata : []);
        if(result.length > 0){
            var mbody = renderFileOverwriteHtml(result);
            safeMessage(t('files.overwrite_title', '即将覆盖以下文件'), mbody, function(){
                batchPasteTo(data,path);
            });
            var modalWidth = Math.min(540, $(window).width() * 0.95);
            var modalLeft = ($(window).width() - modalWidth) / 2;
            $(".layui-layer-page").css({"width": modalWidth + "px", "left": modalLeft + "px"});
        }else{
            batchPasteTo(data,path);
        }
    },'json');
}
    
function batchPasteTo(data,path){
    myloadT = layer.msg("<div class='myspeed'>正在处理,请稍候...</div>",{icon:16,time:0,shade: [0.3, '#000']});
    setTimeout(function(){getSpeed('.myspeed');},1000);
    $.post('/files/batch_paste',data,function(rdata){
        layer.close(myloadT);
        setCookie('BatchSelected', null);
        setCookie('BatchPaste', null);
        getFiles(path);
        layer.msg(rdata.msg,{icon:1});
    },'json');
}


function getSuffixName(fileName){
    var extArr = fileName.split(".");   
    var exts = ['folder-unempty','sql','c','cpp','cs','flv','css','js',
    'htm','html','java','log','mht','url','xml','ai','bmp','cdr','gif','ico',
    'jpeg','jpg','JPG','png','psd','webp','ape','avi','mkv','mov','mp3','mp4',
    'mpeg','mpg','rm','rmvb','swf','wav','webm','wma','wmv','rtf','docx','fdf','potm',
    'pptx','txt','xlsb','xlsx','7z','cab','iso','rar','zip','gz','bt','file','apk','bookfolder',
    'folder','folder-empty','fromchromefolder','documentfolder','fromphonefolder',
    'mix','musicfolder','picturefolder','videofolder','sefolder','access','mdb','accdb',
    'fla','doc','docm','dotx','dotm','dot','pdf',
    'ppt','pptm','pot','xls','csv','xlsm','scss','svg','pl','py','php','md','json','sh','conf'];
    var extLastName = extArr[extArr.length - 1];
    for(var i=0; i<exts.length; i++){
        if(exts[i]==extLastName){
            return exts[i];
        }
    }
    return 'file';
}

//取扩展名
function getExtName(fileName){
    var extArr = fileName.split(".");   
    var exts = ['folder','folder-unempty','sql','c','cpp','cs','flv','css','js',
    'htm','html','java','log','mht','php','url','xml','ai','bmp','cdr','gif','ico',
    'jpeg','jpg','JPG','png','psd','webp','ape','avi','flv','mkv','mov','mp3','mp4',
    'mpeg','mpg','rm','rmvb','swf','wav','webm','wma','wmv','rtf','docx','fdf','potm',
    'pptx','txt','xlsb','xlsx','7z','cab','iso','rar','zip','gz','bt','file','apk','bookfolder',
    'folder-empty','fromchromefolder','documentfolder','fromphonefolder',
    'mix','musicfolder','picturefolder','videofolder','sefolder','access','mdb','accdb',
    'fla','flv','doc','docm','dotx','dotm','dot','pdf','ppt','pptm','pot','xls','csv','xlsm','md','MD',
    'py','PY','json','JSON','sh','SH'];
    var extLastName = extArr[extArr.length - 1];
    for(var i=0; i<exts.length; i++){
        if(exts[i]==extLastName){
            return exts[i];
        }
    }
    return 'file';
}

//操作显示
function ShowEditMenu(){
    $("#filesBody > tr").on('mouseenter', function(){
        $(this).addClass("hover");
    }).on('mouseleave', function(){
        $(this).removeClass("hover");
    }).on('click', function(){
        $(this).addClass("on").siblings().removeClass("on");
    });
}

//取磁盘
function getDisk() {
    var LBody = '';

    $.get('/system/disk_info', function(rdata) {
        var rdata = rdata.data;
        var rootText = (window.lan && lan.files && (lan.files.path_root || lan.files.root)) || t('files.path_root', '根目录');
        var trashText = (window.lan && lan.files && (lan.files.recycle_bin || lan.files.recycle_bin_title)) || t('files.recycle_bin', '回收站');
        for (var i = 0; i < rdata.length; i++) {
            LBody += "<span onclick=\"getFiles('" + rdata[i].path + "')\" style=\"cursor:pointer;margin-right:10px;\">\
                <span class='glyphicon glyphicon-hdd'></span>&nbsp;" + (rdata[i].path=='/'?rootText:rdata[i].path) + "(" + rdata[i].size[2] + ")</span>";
        }
        var trash = '<span id="recycle_bin" onclick="recycleBin(\'open\')" title="' + trashText + '" style="position: absolute; border-color: #ccc; right: 107px; margin-right: 0;">\
            <span class="glyphicon glyphicon-trash"></span>&nbsp;' + trashText + '</span>';
        $("#comlist").html(LBody+trash);
        isDiskWidth();
        showSeclect();
    },'json');
}

//返回上一级
function backDir() {
    var str = $("#DirPathPlace input").val().replace('//','/');
    if(str.substr(str.length-1,1) == '/'){
            str = str.substr(0,str.length-1);
    }
    var Path = str.split("/");
    var back = '/';
    if (Path.length > 2) {
        var count = Path.length - 1;
        for (var i = 0; i < count; i++) {
            back += Path[i] + '/';
        }
        if(back.substr(back.length-1,1) == '/'){
            back = back.substr(0,back.length-1);
        }
        getFiles(back);
    } else {
        back += Path[0];
        getFiles(back);
    }
    setTimeout('pathPlaceBtn(getCookie("open_dir_path"));',200);
}
//新建文件
function createFile(type, path) {
    if (type == 1) {
        var fileName = $("#newFileName").val();
        layer.msg(lan.public.the, {
            icon: 16,
            time: 10000
        });
        $.post('/files/create_file', 'path=' + encodeURIComponent(path + '/' + fileName), function(rdata) {
            layer.closeAll();
            layer.msg(rdata.msg, {
                icon: rdata.status ? 1 : 2
            });
            if(rdata.status){
                getFiles($("#DirPathPlace input").val());
                onlineEditFile(0,path + '/' + fileName);
            }
        },'json');
        return;
    }
    layer.open({
        type: 1,
        shift: 5,
        closeBtn: 1,
        area: '320px', 
        title: '新建空白文件',
        content: '<div class="bt-form pd20 pb70">\
                    <div class="line">\
                    <input type="text" class="bt-input-text" name="Name" id="newFileName" value="" placeholder="文件名" style="width:100%" />\
                    </div>\
                    <div class="bt-form-submit-btn">\
                    <button type="button" class="btn btn-danger btn-sm" onclick="layer.closeAll()">关闭</button>\
                    <button id="createFileBtn" type="button" class="btn btn-success btn-sm" onclick="createFile(1,\'' + path + '\')">新建</button>\
                    </div>\
                </div>',
        success:function(){
            $("#newFileName").trigger('focus').on('keyup', function(e){
                if(e.keyCode == 13) $("#createFileBtn").click();
            });
        }
    });
    
}
//新建目录
function createDir(type, path) {
    if (type == 1) {
        var dirName = $("#newDirName").val();
        layer.msg('正在处理,请稍候...', {
            icon: 16,
            time: 10000
        });
        $.post('/files/create_dir', 'path=' + encodeURIComponent(path + '/' + dirName), function(rdata) {
            layer.closeAll();
            layer.msg(rdata.msg, {
                icon: rdata.status ? 1 : 2
            });
            getFiles($("#DirPathPlace input").val());
        },'json');
        return;
    }
    layer.open({
        type: 1,
        shift: 5,
        closeBtn: 1,
        area: '320px',
        title: '新建目录',
        content: '<div class="bt-form pd20 pb70">\
                    <div class="line">\
                    <input type="text" class="bt-input-text" name="Name" id="newDirName" value="" placeholder="目录名称" style="width:100%" />\
                    </div>\
                    <div class="bt-form-submit-btn">\
                    <button type="button" class="btn btn-danger btn-sm btn-title" onclick="layer.closeAll()">关闭</button>\
                    <button type="button" id="createDirBtn" class="btn btn-success btn-sm btn-title" onclick="createDir(1,\'' + path + '\')">新建</button>\
                    </div>\
                </div>',
        success:function(){
            $("#newDirName").trigger('focus').on('keyup', function(e){
                if(e.keyCode == 13) {
                    $("#createDirBtn").click();
                }
            });
        }
    });
    
}

//删除文件
function deleteFile(fileName){
    var confirmMsg = t('files.recycle_bin_confirm', [fileName], '您确实要把此文件[' + fileName + ']放入回收站吗?');
    var titleText = t('files.delete_file', '删除文件');
    var waitMsg = t('files.deleting_please_wait', '正在处理,请稍候...');
    layer.confirm(confirmMsg, {title: titleText, closeBtn: 1, icon: 3}, function(){
        layer.msg(waitMsg, {icon: 16, time: 0, shade: [0.3, '#000']});
        $.post('/files/delete', 'path=' + encodeURIComponent(fileName), function(rdata) {
            layer.closeAll();
            layer.msg(rdata.msg, {
                icon: rdata.status ? 1 : 2,
            });
            getFiles($("#DirPathPlace input").val());
        }, 'json');
    });
}

//删除目录
function deleteDir(dirName){
    var confirmMsg = t('files.recycle_bin_confirm_dir', [dirName], '您确实要把此目录[' + dirName + ']放入回收站吗?');
    var titleText = t('files.delete_directory', '删除目录');
    var waitMsg = t('files.deleting_please_wait', '正在处理,请稍候...');
    layer.confirm(confirmMsg, {title: titleText, closeBtn: 1, icon: 3}, function(){
        layer.msg(waitMsg, {icon: 16, time: 0, shade: [0.3, '#000']});
        $.post('/files/delete_dir', 'path=' + encodeURIComponent(dirName), function(rdata) {
            layer.closeAll();
            layer.msg(rdata.msg, {
                icon: rdata.status ? 1 : 2
            });
            getFiles($("#DirPathPlace input").val());
        }, 'json');
    });
}
//批量删除文件
function allDeleteFileSub(data,path){
    var confirmMsg = t('files.are_you_sure_you', '您确实要把这些文件放入回收站吗?');
    var titleText = t('files.batch_delete_files', '批量删除文件');
    var waitMsg = t('files.deleting_please_wait', '正在处理,请稍候...');
    layer.confirm(confirmMsg, {title: titleText, closeBtn: 1, icon: 3}, function(){
        layer.msg("<div class='myspeed'>" + waitMsg + "</div>", {icon: 16, time: 0, shade: [0.3, '#000']});
        setTimeout(function(){getSpeed('.myspeed');}, 1000);
        $.post('/files/set_batch_data', data, function(rdata){
            layer.closeAll();
            getFiles(path);
            layer.msg(rdata.msg, {icon: 1});
        }, 'json');
    });
}

//重载文件列表
var reloadFilesTimer = null;
function reloadFiles(){
    // 先清理旧定时器，避免重复调用时轮询叠加
    if (reloadFilesTimer) {
        clearInterval(reloadFilesTimer);
    }
    reloadFilesTimer = setInterval(function(){
        if (document.visibilityState !== 'visible') return; // 后台标签页暂停
        var path = $("#DirPathPlace input").val();
        getFiles(path);
    },3000);
}
            
//下载文件
function downloadFile(action){
    
    if(action == 1){
        var fUrl = $("#mUrl").val();
        fUrl = encodeURIComponent(fUrl);

        var fpath = $("#dpath").val();
        fname = encodeURIComponent($("#dfilename").val());

        if (fUrl == "" ){
            layer.msg("URL地址不能为空!",{icon:2});
            return;
        }

        layer.closeAll();
        layer.msg(lan.files.down_task,{time:0,icon:16,shade: [0.3, '#000']});

        $.post('/files/download_file','path='+fpath+'&url='+fUrl+'&filename='+fname,function(rdata){
            layer.closeAll();
            getFiles(fpath);
            getTaskCount();
            layer.msg(rdata.msg,{icon:rdata.status?1:2});
        },'json');
        return;
    }

    var path = $("#DirPathPlace input").val();
    layer.open({
        type: 1,
        shift: 5,
        closeBtn: 1,
        area: '500px',
        btn:["确定","关闭"],
        title: lan.files.down_title,
        content: '<form class="bt-form pd20">\
                    <div class="line">\
                        <span class="tname">URL地址:</span>\
                        <input type="text" class="bt-input-text" name="url" id="mUrl" placeholder="URL地址" style="width:330px" />\
                    </div>\
                    <div class="line">\
                        <span class="tname ">下载到:</span>\
                        <input type="text" class="bt-input-text" name="path" id="dpath" value="'+path+'" placeholder="下载到" style="width:330px" />\
                    </div>\
                    <div class="line">\
                        <span class="tname">文件名:</span>\
                        <input type="text" class="bt-input-text" name="filename" id="dfilename" value="" placeholder="文件名" style="width:330px" />\
                    </div>\
                </form>',
        success:function(){
            $("#mUrl").on('keyup', function(){
                durl = $(this).val();
                tmp = durl.split('/');
                $("#dfilename").val(tmp[tmp.length-1]);
            });
        },
        yes:function(){
            downloadFile(1);
        }
    });
}

//重命名
function reName(type, fileName) {
    if (type == 1) {
        var path = $("#DirPathPlace input").val();
        var newFileName = encodeURIComponent(path + '/' + $("#newFileName").val());
        var oldFileName = encodeURIComponent(path + '/' + fileName);
        layer.msg(lan.public.the, {
            icon: 16,
            time: 10000
        });
        $.post('/files/mv_file', 'sfile=' + oldFileName + '&dfile=' + newFileName, function(rdata) {
            layer.closeAll();
            layer.msg(rdata.msg, {
                icon: rdata.status ? 1 : 2
            });
            getFiles(path);
        },'json');
        return;
    }
    layer.open({
        type: 1,
        shift: 5,
        closeBtn: 1,
        area: '320px', 
        title: '重命名',
        btn:["确定","取消"],
        content: '<div class="bt-form pd20">\
                    <div class="line">\
                    <input type="text" class="bt-input-text" name="Name" id="newFileName" value="' + fileName + '" placeholder="文件名" style="width:100%" />\
                    </div>\
                </div>',
        success:function(){
            $("#newFileName").trigger('focus').on('keyup', function(e){
                if(e.keyCode == 13) $(".layui-layer-btn0").click();
            });
        },
        yes:function(){
            reName(1,fileName.replace(/'/,"\\'"));
        }
    });
    
}
//剪切
function cutFile(fileName) {
    setCookie('cutFileName', fileName);
    setCookie('copyFileName', null);
    setCookie('BatchSelected', null);
    setCookie('BatchPaste', null);
    showSeclect();
    var cutMsg = (window.lan && lan.files && lan.files.cut_3) || t('files.cut_3', '已剪切');
    layer.msg(cutMsg, {
        icon: 1,
        time: 1000,
    });
}
//复制路径
function copyFilenameText(text) {
    var textarea = document.createElement("textarea");
    textarea.value = text.replace(/\/\//g, '/');
    document.body.appendChild(textarea);
    textarea.select();
    document.execCommand("Copy");
    document.body.removeChild(textarea);
    layer.msg('已复制路径', {icon: 1});
}
//复制
function copyFile(fileName) {
    setCookie('copyFileName', fileName);
    setCookie('cutFileName', null);
    setCookie('BatchSelected', null);
    setCookie('BatchPaste', null);
    showSeclect();
    var copyMsg = (window.lan && lan.files && lan.files.copy_3) || t('files.copy_3', '已复制');
    layer.msg(copyMsg, {
        icon: 1,
        time: 1000,
    });
}
// 渲染覆盖确认对比表格
function renderFileOverwriteHtml(result) {
    var tipMsg = t('files.overwrite_tip', '目标目录已存在以下同名文件，继续操作将直接覆盖现有文件：');
    var fileNameLabel = (window.lan && lan.files && lan.files.file_name_2) || t('files.file_name_2', '文件名');
    var sizeCompareLabel = t('files.size_compare', '大小 (现有 ⇐ 覆盖)');
    var mtimeLabel = (window.lan && lan.files && lan.files.last_modified_1) || t('files.last_modified_1', '最后修改时间');

    var list = (result && result.data) ? result.data : (Array.isArray(result) ? result : []);
    var tbody = '';
    for (var i = 0; i < list.length; i++) {
        var item = list[i];
        // 文件名来自用户上传 / 磁盘，且这里同时落在 title 属性位与文本位，
        // 必须转义后再拼接（含 " ' < > &），否则形如 `"><img src=x onerror=…>` 的文件名可越出属性执行脚本。
        var safeFileName = yfMsgEscape(item.filename);
        var oldSizeStr = toSize(item.size);
        var sizeHtml = '';
        if (item.new_size !== undefined && item.new_size !== null) {
            var newSizeStr = toSize(item.new_size);
            sizeHtml = '<span style="color: #64748b; font-size: 12px;" title="' + t('files.old_file_size', '现有文件大小') + '">' + oldSizeStr + '</span> ' +
                       '<span style="color: #20a53a; font-weight: bold; margin: 0 4px; font-size: 13px;">&lt;=</span> ' +
                       '<span style="color: #20a53a; font-weight: 600; font-size: 12px; background: rgba(32, 165, 58, 0.1); padding: 2px 7px; border-radius: 4px; display: inline-block;" title="' + t('files.new_file_size', '来源覆盖文件大小') + '">' + newSizeStr + '</span>';
        } else {
            sizeHtml = '<span style="color: #64748b; font-size: 12px;">' + oldSizeStr + '</span>';
        }
        var mtimeStr = item.mtime ? ((item.mtime.length > 11) ? item.mtime : getMatchTime(item.mtime)) : '';
        mtimeStr = yfMsgEscape(mtimeStr);

        tbody += '<tr style="border-bottom: 1px solid #f1f5f9;">' +
                 '<td style="padding: 10px 12px; max-width: 170px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #334155; font-weight: 500;" title="' + safeFileName + '">' + safeFileName + '</td>' +
                 '<td style="padding: 10px 8px; text-align: center; white-space: nowrap;">' + sizeHtml + '</td>' +
                 '<td style="padding: 10px 12px; text-align: right; white-space: nowrap; color: #64748b; font-size: 12px;">' + mtimeStr + '</td>' +
                 '</tr>';
    }

    var html = '<div style="padding: 4px 0;">' +
        '<div style="background: rgba(230, 162, 60, 0.08); border: 1px solid rgba(230, 162, 60, 0.25); border-radius: 6px; padding: 9px 12px; margin-bottom: 12px; color: #b45309; font-size: 12px; display: flex; align-items: center;">' +
            '<span class="glyphicon glyphicon-exclamation-sign" style="font-size: 15px; margin-right: 8px; color: #d97706; flex-shrink: 0;"></span>' +
            '<span>' + tipMsg + '</span>' +
        '</div>' +
        '<div class="divtable" style="max-height: 220px; overflow-y: auto; border: 1px solid #e2e8f0; border-radius: 6px; margin-bottom: 6px; background: #fff;">' +
            '<table class="table table-hover" style="width: 100%; margin: 0; font-size: 12px;">' +
                '<thead style="background: #f8fafc; border-bottom: 1px solid #e2e8f0;">' +
                    '<tr>' +
                        '<th style="padding: 9px 12px; color: #475569; font-weight: 600; width: 34%;">' + fileNameLabel + '</th>' +
                        '<th style="padding: 9px 8px; color: #475569; font-weight: 600; text-align: center; width: 38%;">' + sizeCompareLabel + '</th>' +
                        '<th style="padding: 9px 12px; color: #475569; font-weight: 600; text-align: right; width: 28%;">' + mtimeLabel + '</th>' +
                    '</tr>' +
                '</thead>' +
                '<tbody>' + tbody + '</tbody>' +
            '</table>' +
        '</div>' +
    '</div>';
    return html;
}

//粘贴
function pasteFile(fileName) {
    var path = $("#DirPathPlace input").val();
    var copyName = getCookie('copyFileName');
    var cutName = getCookie('cutFileName');
    if ((!copyName || copyName === 'null') && (!cutName || cutName === 'null')) return;

    var sfile = (cutName && cutName !== 'null') ? cutName : copyName;

    // 立即消费剪贴板并隐藏粘贴按钮，确保一次复制或剪切仅能粘贴一次
    setCookie('copyFileName', null);
    setCookie('cutFileName', null);
    showSeclect();

    var filename = sfile.split('/').pop();
    $.post('/files/check_exists_files', {dfile: path, filename: filename, sfile: sfile}, function(result){
        var list = (result && result.data) ? result.data : (Array.isArray(result) ? result : []);
        if(list.length > 0){
            var mbody = renderFileOverwriteHtml(list);
            safeMessage(t('files.overwrite_title', '即将覆盖以下文件'), mbody, function(){
                pasteTo(path, copyName, cutName, fileName);
            });
            var modalWidth = Math.min(540, $(window).width() * 0.95);
            var modalLeft = ($(window).width() - modalWidth) / 2;
            $(".layui-layer-page").css({"width": modalWidth + "px", "left": modalLeft + "px"});
        } else {
            pasteTo(path, copyName, cutName, fileName);
        }
    }, 'json');
}


function pasteTo(path,copyName,cutName,fileName){
    if (copyName != 'null' && copyName != undefined) {
        layer.msg(lan.files.copy_the, {
            icon: 16,
            time: 0,shade: [0.3, '#000']
        });

        //同目录下
        if (copyName == path +'/'+ fileName){
            fileName = '__copy__'+ fileName;
        }

        $.post('/files/copy_file', 'sfile=' + encodeURIComponent(copyName) + '&dfile=' + encodeURIComponent(path +'/'+ fileName), function(rdata) {
            layer.closeAll();
            layer.msg(rdata.msg, {
                icon: rdata.status ? 1 : 2
            });
            getFiles(path);
        },'json');
        setCookie('copyFileName', null);
        setCookie('cutFileName', null);
        return;
    }
    
    if (cutName != 'null' && cutName != undefined) {
        layer.msg(lan.files.mv_the, {
            icon: 16,
            time: 0,shade: [0.3, '#000']
        });
        $.post('/files/mv_file', 'sfile=' + encodeURIComponent(cutName) + '&dfile=' + encodeURIComponent(path + '/'+fileName), function(rdata) {
            layer.closeAll();
            layer.msg(rdata.msg, {icon: rdata.status ? 1 : 2});
            getFiles(path);
        },'json');
        setCookie('copyFileName', null);
        setCookie('cutFileName', null);
    }
}


// 获取压缩包时间戳格式 (yyMMddHHmmss，共12位纯数字)
function getCompressTimeString() {
    var d = new Date();
    var yy = String(d.getFullYear()).slice(-2);
    var MM = ('0' + (d.getMonth() + 1)).slice(-2);
    var dd = ('0' + d.getDate()).slice(-2);
    var HH = ('0' + d.getHours()).slice(-2);
    var mm = ('0' + d.getMinutes()).slice(-2);
    var ss = ('0' + d.getSeconds()).slice(-2);
    return yy + MM + dd + HH + mm + ss;
}

// 获取指定压缩类型对应的标准扩展名
function getCompressExt(z_type) {
    var extMap = {
        'tar_gz': '.tar.gz',
        'zip': '.zip',
        'rar': '.rar',
        'gz': '.gz',
        '7z': '.7z',
        'xz': '.xz',
        'bz2': '.tar.bz2'
    };
    return extMap[z_type] || ('.' + (z_type || 'tar.gz').replace('_', '.'));
}

// 根据序号格式化压缩文件名（序号0无后缀，序号>=1追加 -01, -02 等两位及以上数字）
function getCompressFileNameWithIndex(baseName, index, ext) {
    if (index <= 0) {
        return baseName + ext;
    }
    var numStr = index < 10 ? '0' + index : String(index);
    return baseName + '-' + numStr + ext;
}

// 在已知已存在的文件集合中找出第一个未使用的递增序号
function findAvailableCompressIndex(baseName, ext, existsSet) {
    var idx = 0;
    while (existsSet && existsSet.has(getCompressFileNameWithIndex(baseName, idx, ext))) {
        idx++;
    }
    return idx;
}

// 双层防重名解析：本地快速估算 + 后端 check_exists_files 精确校准
function resolveCompressFileName(targetDir, baseName, z_type, callback) {
    var ext = getCompressExt(z_type);
    var existsSet = new Set();

    // 本地优先：若目标目录与当前浏览目录一致且存在当前文件列表，先用本地文件计算
    var curDirPath = $("#DirPathPlace input").val();
    if (window.currentFiles && Array.isArray(window.currentFiles) && (!curDirPath || curDirPath === targetDir)) {
        for (var i = 0; i < window.currentFiles.length; i++) {
            if (window.currentFiles[i]) {
                existsSet.add(window.currentFiles[i]);
            }
        }
    }
    var initialIdx = findAvailableCompressIndex(baseName, ext, existsSet);
    var initialFileName = getCompressFileNameWithIndex(baseName, initialIdx, ext);

    // 服务端精确探测：向 /files/check_exists_files 查询候选集合，确保分页及异地目录零冲突
    var candidates = [];
    for (var c = 0; c < 30; c++) {
        candidates.push(getCompressFileNameWithIndex(baseName, c, ext));
    }

    if (window.$ && typeof $.post === 'function') {
        $.post('/files/check_exists_files', {
            dfile: targetDir,
            filename: JSON.stringify(candidates)
        }, function(rdata) {
            if (rdata && rdata.status && Array.isArray(rdata.data)) {
                for (var j = 0; j < rdata.data.length; j++) {
                    if (rdata.data[j] && rdata.data[j].filename) {
                        existsSet.add(rdata.data[j].filename);
                    }
                }
            }
            var finalIdx = findAvailableCompressIndex(baseName, ext, existsSet);
            var finalFileName = getCompressFileNameWithIndex(baseName, finalIdx, ext);
            if (typeof callback === 'function') {
                callback(finalFileName, finalIdx);
            }
        }, 'json').fail(function() {
            if (typeof callback === 'function') {
                callback(initialFileName, initialIdx);
            }
        });
    } else {
        if (typeof callback === 'function') {
            callback(initialFileName, initialIdx);
        }
    }

    return initialFileName;
}

// 导出至 window 方便全局调用及自动化测试
if (typeof window !== 'undefined') {
    window.getCompressTimeString = getCompressTimeString;
    window.getCompressExt = getCompressExt;
    window.getCompressFileNameWithIndex = getCompressFileNameWithIndex;
    window.findAvailableCompressIndex = findAvailableCompressIndex;
    window.resolveCompressFileName = resolveCompressFileName;
}

//压缩目录
function zip(dirName,submits) {
    if(submits != undefined){
        var sfile = $("#sfile").val();
        var path = $("#path").val();
        var ztype = $('select[name="z_type"]').val();
        var dfile = $("#dfile").val();

        layer.msg('正在压缩,请稍候...', {icon: 16,time: 0,shade: [0.3, '#000']});
        $.post('/files/zip', 'sfile=' + sfile + '&dfile=' + dfile + '&type='+ztype+'&path='+encodeURIComponent(path), function(rdata) {
            layer.closeAll();
            if(rdata == null || rdata == undefined){
                layer.msg('服务器正在后台压缩文件,请稍候刷新文件列表查看进度!',{icon:1});
                getFiles($("#DirPathPlace input").val());
                reloadFiles();
                return;
            }

            showMsg(rdata.msg, function(){
                if(rdata.status) {
                    getFiles($("#DirPathPlace input").val());
                }
            },{icon: rdata.status ? 1 : 2});
        },'json');
        return;
    }

    if(dirName.indexOf(',') != -1){
        dirNameArrs = dirName.split(',');
        dirNameArr = dirNameArrs[0].replace(/\/+$/, '').split('/');
        fileName = dirNameArr[dirNameArr.length-1];
        sfile = dirName;
        pathName = dirNameArrs[0].replace(new RegExp('/' + fileName + '/?$'), '');
    } else {
        var cleanDirName = dirName.replace(/\/+$/, '');
        dirNameArr = cleanDirName.split('/');
        fileName = dirNameArr[dirNameArr.length-1];
        sfile = fileName;
        pathName = cleanDirName.replace(new RegExp('/' + fileName + '$'), '');
    }

    var timeStr = getCompressTimeString();
    var baseName = fileName + '_' + timeStr;
    var defaultZType = 'tar_gz';
    var defaultExt = getCompressExt(defaultZType);

    // 本地优先计算默认文件名
    var localExistsSet = new Set();
    if (window.currentFiles && Array.isArray(window.currentFiles)) {
        for (var i = 0; i < window.currentFiles.length; i++) {
            if (window.currentFiles[i]) localExistsSet.add(window.currentFiles[i]);
        }
    }
    var localIdx = findAvailableCompressIndex(baseName, defaultExt, localExistsSet);
    var defaultFileName = getCompressFileNameWithIndex(baseName, localIdx, defaultExt);
    var defaultDfile = pathName + '/' + defaultFileName;
    var lastAutoDfile = defaultDfile;
    var isUserEdited = false;

    layer.open({
        type: 1,
        shift: 5,
        closeBtn: 1,
        area: '650px',
        title: '压缩文件['+fileName+']',
        btn: ['确定','取消'],
        content: '<div class="bt-form pd20">'
                    + '<div class="line noborder">'
                    + '<span class="tname">压缩类型</span>\
                        <div class="info-r">\
                            <select class="bt-input-text mr5" name="z_type" style="width:458px;">\
                            <option value="tar_gz" selected>tar.gz (推荐)</option>\
                            <option value="zip">zip (通用格式)</option>\
                            <option value="rar">rar (WinRAR对中文兼容较好)</option>\
                            <option value="7z">7z (压缩率极高的压缩格式)</option>\
                            <option value="xz">xz (压缩率极高的压缩格式)</option>\
                            <option value="bz2">bz2 (压缩率极高的压缩格式)</option>\
                            </select>\
                        </div>\
                    </div>'
                    //
                    + '<div class="line noborder">'
                    + '<input type="text" id="sfile" value="' + sfile + '" style="display:none" />'
                    + '<input type="text" id="path" value="' + pathName + '" style="display:none" />'
                    + '<span class="tname">压缩路径</span>\
                    <input type="text" class="bt-input-text" id="dfile" value="' + defaultDfile + '" placeholder="压缩到" style="width: 75%; display: inline-block; margin: 0px 10px 0px 0px;" />\
                    <span  id="change_dir" class="glyphicon glyphicon-folder-open cursor"></span>'
                    + '</div>'
                +'</div>',
        success:function(){
            // 记录用户是否有手动修改，若有则不再自动覆盖
            $('#dfile').on('input propertychange', function(){
                isUserEdited = true;
            });

            // 异步向后端精准校准重名状态（覆盖分页其他页或异地文件）
            resolveCompressFileName(pathName, baseName, defaultZType, function(finalFileName) {
                var checkedDfile = pathName + '/' + finalFileName;
                if (!isUserEdited || $('#dfile').val() === lastAutoDfile) {
                    $('#dfile').val(checkedDfile);
                    lastAutoDfile = checkedDfile;
                }
            });

            $('#change_dir').on('click', function(){
                changePathCallback('dfile', function(val){
                    var z_type = $('select[name="z_type"]').val();
                    $('#path').val(val);
                    isUserEdited = false;
                    resolveCompressFileName(val, baseName, z_type, function(finalFileName) {
                        var checkedDfile = val + '/' + finalFileName;
                        if (!isUserEdited || $('#dfile').val() === lastAutoDfile) {
                            $('#dfile').val(checkedDfile);
                            lastAutoDfile = checkedDfile;
                        }
                    });
                });
            });

            $('select[name="z_type"]').on('change', function(){
                var z_type = $(this).val();
                var curPath = $('#path').val();
                resolveCompressFileName(curPath, baseName, z_type, function(finalFileName) {
                    var checkedDfile = curPath + '/' + finalFileName;
                    if (!isUserEdited || $('#dfile').val() === lastAutoDfile) {
                        $('#dfile').val(checkedDfile);
                        lastAutoDfile = checkedDfile;
                    }
                });
            });

            $("#dfile").on('change', function(){
                var dfile = $(this).val();
                $(this).val(dfile.replace(/\/\//g,'/'));
            });
        },
        btn1: function(index){
            zip(dirName,1);
            return false;
        }
    });
    
}
        
//解压目录
function unZip(fileName, type) {
    var path = $("#DirPathPlace input").val();
    if(type.length ==3){
        var sfile = encodeURIComponent($("#sfile").val());
        var dfile = encodeURIComponent($("#dfile").val());
        var coding = $("select[name='coding']").val();
        var tip = layer.msg(lan.files.unzip_the, {icon: 16,time: 0,shade: [0.3, '#000']});
        $.post('/files/unzip', 'sfile=' + sfile + '&dfile=' + dfile +'&type=' + type + '&path='+encodeURIComponent(path), function(rdata) {
            layer.close(tip);
            showMsg(rdata.msg, function(){
                getFiles(path);
            },{icon: rdata.status ? 1 : 2},2000);
        },'json');
        return;
    }
    
    type = (type == 1) ? 'tar':'zip';
    var umpass = '';
    if(type == 'zip'){
        umpass = '<div class="line">\
            <span class="tname">'+lan.files.zip_pass_title+'</span>\
            <input type="text" class="bt-input-text" id="unpass" value="" placeholder="'+lan.files.zip_pass_msg+'" style="width:330px" />\
        </div>';
    }
    layer.open({
        type: 1,
        shift: 5,
        closeBtn: 1,
        area: '490px',
        title: '解压文件',
        content: '<div class="bt-form pd20 pb70">'
            +'<div class="line unzipdiv">'
            +'<span class="tname">'+lan.files.unzip_name+'</span><input type="text" class="bt-input-text" id="sfile" value="' +fileName + '" placeholder="'+lan.files.unzip_name_title+'" style="width:330px" /></div>'
            +'<div class="line"><span class="tname">'+lan.files.unzip_to+'</span><input type="text" class="bt-input-text" id="dfile" value="'+path + '" placeholder="'+lan.files.unzip_to+'" style="width:330px" /></div>' 
            + umpass +'<div class="line"><span class="tname">'+lan.files.unzip_coding+'</span><select class="bt-input-text" name="coding">'
                +'<option value="UTF-8">UTF-8</option>'
                +'<option value="gb18030">GBK</option>'
            +'</select>'
            +'</div>'
            +'<div class="bt-form-submit-btn">'
            +'<button type="button" class="btn btn-danger btn-sm btn-title" onclick="layer.closeAll()">'+lan.public.close+'</button>'
            +'<button type="button" id="ReNameBtn" class="btn btn-success btn-sm btn-title" onclick="unZip(\'' + fileName + '\',\''+type+'\')">'+lan.files.file_menu_unzip+'</button>'
            +'</div>'
        +'</div>'
    });
}

function isCompressFile(fileName){
    var ext = fileName.split('.');
    var extName = ext[ext.length-1].toLowerCase();
    var support = ['zip','gz','tgz','rar','7z','xz','bz2'];
    for (x in support) {
        if (support[x]==extName){
            return true;
        }
    }
    return false;
}

function unCompressFile(fileName, type = 0){
    // 解压文件
    var path = $("#DirPathPlace input").val();
    if(type == 3){
        var sfile = encodeURIComponent($("#sfile").val());
        var dfile = encodeURIComponent($("#dfile").val());
        var coding = $("select[name='coding']").val();
        var tip = layer.msg('正在解压,请稍候...', {icon: 16,time: 0,shade: [0.3, '#000']});
        $.post('/files/uncompress', 'sfile=' + sfile + '&dfile=' + dfile +'&type=' + type + '&path='+encodeURIComponent(path), function(rdata) {
            layer.close(tip);
            showMsg(rdata.msg, function(){
                layer.closeAll();
                getFiles(path);
            },{icon: rdata.status ? 1 : 2},2000);
        },'json');
        return;
    }
    
    // var umpass = '<div class="line">\
    //      <span class="tname">解压密码</span>\
    //      <input type="text" class="bt-input-text" id="unpass" value="" placeholder="不需要请留空" style="width:330px" />\
    //  </div>';
    layer.open({
        type: 1,
        shift: 5,
        closeBtn: 1,
        area: '490px',
        title: '解压文件',
        content: '<div class="bt-form pd20 pb70">\
            <div class="line unzipdiv">\
                <span class="tname">文件名</span>\
                <input type="text" class="bt-input-text" id="sfile" value="' +fileName + '" placeholder="压缩文件名" style="width:330px" />\
            </div>\
            <div class="line">\
                <span class="tname">解压到</span>\
                <input type="text" class="bt-input-text" id="dfile" value="'+path + '" placeholder="解压到" style="width:330px" />\
            </div>\
            <div class="line">\
                <span class="tname">编码</span>\
                <select class="bt-input-text" name="coding">\
                    <option value="UTF-8">UTF-8</option>\
                    <option value="gb18030">GBK</option>\
                </select>\
            </div>\
            <div class="bt-form-submit-btn">\
                <button type="button" class="btn btn-danger btn-sm btn-title" onclick="layer.closeAll()">关闭</button>\
                <button type="button" id="ReNameBtn" class="btn btn-success btn-sm btn-title" onclick="unCompressFile(\'' + fileName + '\',\'3\')">解压</button>\
            </div>\
        </div>'
    });
}

//是否压缩文件
function isZip(fileName){
    var ext = fileName.split('.');
    var extName = ext[ext.length-1].toLowerCase();
    if( extName == 'zip') return 0;
    if( extName == 'gz' || extName == 'tgz') return 1;
    return -1;
}

//是否文本文件
function isText(fileName){
    var exts = ['rar','zip','tar.gz','gz','iso','xsl','doc','xdoc','jpeg',
        'jpg','png','gif','bmp','tiff','exe','so','7z','bz'];
    return isExts(fileName,exts)?false:true;
}

//是否图片文件
function isImage(fileName){
    var exts = ['jpg','jpeg','png','bmp','gif','tiff','ico'];
    return isExts(fileName,exts);
}

//是否为指定扩展名
function isExts(fileName,exts){
    var ext = fileName.split('.');
    if(ext.length < 2) return false;
    var extName = ext[ext.length-1].toLowerCase();
    for(var i=0;i<exts.length;i++){
        if(extName == exts[i]) return true;
    }
    return false;
}

//图片预览
function getImage(fileName){
    var imgUrl = '/files/download?filename='+fileName;
    layer.open({
        type:1,
        offset: '150px',
        closeBtn: 1,
        title:"图片预览",
        area: '400px',
        shadeClose: true,
        content: '<div class="showpicdiv"><img style="max-width:400px;" src="'+imgUrl+'"></div>'
    });
}

//获取文件数据
function getFileBytes(fileName, fileSize){
    window.open('/files/download?filename='+encodeURIComponent(fileName));
}


//上传文件
function uploadFiles(){
    pendingUploadFiles = [];
    showConfirmUpload();
}

//设置权限
function setChmod(action,fileName){
    if(action == 1){
        var chmod = $("#access").val();
        var chown = $("#chown").val();
        var data = 'filename='+ encodeURIComponent(fileName)+'&user='+chown+'&access='+chmod;
        var loadT = layer.msg('正在设置...',{icon:16,time:0,shade: [0.3, '#000']});
        $.post('/files/set_file_access',data,function(rdata){
            layer.close(loadT);
            if(rdata.status) layer.closeAll();
            layer.msg(rdata.msg,{icon:rdata.status?1:2});
            var path = $("#DirPathPlace input").val();
            getFiles(path)
        },'json');
        return;
    }
    
    var toExec = fileName == lan.files.all?'batch(3,1)':'setChmod(1,\''+fileName+'\')';
    $.post('/files/file_access','filename='+encodeURIComponent(fileName),function(rdata){
        // console.log(rdata);
        var sys_users = rdata.sys_users;
        var own_html = '';
        var is_find_own_option = false;
        for (var i = 0; i < sys_users.length; i++) {
            var own = sys_users[i];
            if (rdata.chown==own){
                is_find_own_option = true;
                own_html += '<option value="'+own+'" selected="selected">'+own+'</option>';
            } else {
                own_html += '<option value="'+own+'">'+own+'</option>';
            }
        }
        if (!is_find_own_option){
            own_html += '<option value="'+rdata.chown+'" selected="selected">'+rdata.chown+'</option>';
        }

        layer.open({
            type:1,
            closeBtn: 1,
            title: '设置权限['+fileName+']',
            area: '400px', 
            shadeClose:false,
            content:'<div class="setchmod bt-form ptb15 pb70">\
                        <fieldset>\
                            <legend>所有者</legend>\
                            <p><input type="checkbox" id="owner_r" />读取</p>\
                            <p><input type="checkbox" id="owner_w" />写入</p>\
                            <p><input type="checkbox" id="owner_x" />执行</p>\
                        </fieldset>\
                        <fieldset>\
                            <legend>用户组</legend>\
                            <p><input type="checkbox" id="group_r" />读取</p>\
                            <p><input type="checkbox" id="group_w" />写入</p>\
                            <p><input type="checkbox" id="group_x" />执行</p>\
                        </fieldset>\
                        <fieldset>\
                            <legend>公共</legend>\
                            <p><input type="checkbox" id="public_r" />读取</p>\
                            <p><input type="checkbox" id="public_w" />写入</p>\
                            <p><input type="checkbox" id="public_x" />执行</p>\
                        </fieldset>\
                        <div class="setchmodnum"><input class="bt-input-text" type="text" id="access" maxlength="3" value="'+rdata.chmod+'">权限，\
                        <span>所有者\
                        <select id="chown" class="bt-input-text" style="width:100px;">\
                            '+own_html+'\
                        </select></span></div>\
                        <div class="bt-form-submit-btn">\
                            <button type="button" class="btn btn-danger btn-sm btn-title" onclick="layer.closeAll()">关闭</button>\
                            <button type="button" class="btn btn-success btn-sm btn-title" onclick="'+toExec+'" >确定</button>\
                        </div>\
                    </div>'
        });
        
        onAccess();
        $("#access").on('keyup', function(){
            onAccess();
        });
        
        $("input[type=checkbox]").on('change', function(){
            var idName = ['owner','group','public'];
            var onacc = '';
            for(var n=0;n<idName.length;n++){
                var access = 0;
                access += $("#"+idName[n]+"_x").prop('checked')?1:0;
                access += $("#"+idName[n]+"_w").prop('checked')?2:0;
                access += $("#"+idName[n]+"_r").prop('checked')?4:0;
                onacc += access;
            }
            $("#access").val(onacc);
        });

    },'json');
}

function onAccess(){
    var access = $("#access").val();
    var idName = ['owner','group','public'];                
    for(var n=0;n<idName.length;n++){
        $("#"+idName[n]+"_x").prop('checked',false);
        $("#"+idName[n]+"_w").prop('checked',false);
        $("#"+idName[n]+"_r").prop('checked',false);
    }
    for(var i=0;i<access.length;i++){
        var onacc = access.substr(i,1);
        if(i > idName.length) continue;
        if(onacc > 7) $("#access").val(access.substr(0,access.length-1));
        switch(onacc){
            case '1':
                $("#"+idName[i]+"_x").prop('checked',true);
                break;
            case '2':
                $("#"+idName[i]+"_w").prop('checked',true);
                break;
            case '3':
                $("#"+idName[i]+"_x").prop('checked',true);
                $("#"+idName[i]+"_w").prop('checked',true);
                break;
            case '4':
                $("#"+idName[i]+"_r").prop('checked',true);
                break;
            case '5':
                $("#"+idName[i]+"_r").prop('checked',true);
                $("#"+idName[i]+"_x").prop('checked',true);
                break;
            case '6':
                $("#"+idName[i]+"_r").prop('checked',true);
                $("#"+idName[i]+"_w").prop('checked',true);
                break;
            case '7':
                $("#"+idName[i]+"_r").prop('checked',true);
                $("#"+idName[i]+"_w").prop('checked',true);
                $("#"+idName[i]+"_x").prop('checked',true);
                break;
        }
    }
}

function forcePpageRefresh(){
    location.reload(true);
}

//右键菜单
function rightMenuClick(type,path,name){
    // console.log(type,path,name);
    var displayZip = isZip(type);
    var options = {items:[
        {text: t('files.copy', '复制'), onclick: function() {copyFile(path)}},
        {text: t('files.cut', '剪切'),    onclick: function() {cutFile(path)}},
        {text: t('files.rename', '重命名'), onclick: function() {reName(0,name)}},
        {text: lan.files.file_menu_auth, onclick: function() {setChmod(0,path)}},
        {text: lan.files.file_menu_zip, onclick: function() {zip(path)}},
    ]};
    if(type == "dir"){
        options.items.push({text: lan.files.file_menu_del, onclick: function() {
            deleteDir(path)}
        });
    } else if(isText(type)){
        options.items.push({text: lan.files.file_menu_edit, onclick: function() {
            onlineEditFile(0,path);
        }},{text: lan.files.file_menu_down, onclick: function() {
            getFileBytes(path);
        }},{ text: lan.files.file_menu_del, onclick: function() {
            deleteFile(path);
        }});
    } else if(displayZip != -1){
        options.items.push({text: lan.files.file_menu_unzip, onclick: function() {
            unZip(path,displayZip);
        }},{text: lan.files.file_menu_down, onclick: function() {
            getFileBytes(path);
        }},{text: lan.files.file_menu_del, onclick: function() {
            deleteFile(path);
        }});
    } else if(isImage(type)){
        options.items.push({text: lan.files.file_menu_img, onclick: function() {
            getImage(path);
        }},{text: lan.files.file_menu_down, onclick: function() {
            getFileBytes(path);
        }},{text: lan.files.file_menu_del, onclick: function() {
            deleteFile(path);
        }});
    } else {
        options.items.push({text: lan.files.file_menu_down, onclick: function() {
            getFileBytes(path);
        }},{text: lan.files.file_menu_del, onclick: function() {
            deleteFile(path);
        }});
    }

    options.items.push({text: t('files.force_refresh', '强制刷新页面'), onclick: function() {
        forcePpageRefresh();
    }});
    return options;
}

//右键批量操作
function rightMenuClickAll(e){
    var menu = $("#rmenu");
    var windowWidth = $(window).width(),
        windowHeight = $(window).height(),
        menuWidth = menu.outerWidth(),
        menuHeight = menu.outerHeight(),
        x = (menuWidth + e.clientX < windowWidth) ? e.clientX : windowWidth - menuWidth,
        y = (menuHeight + e.clientY < windowHeight) ? e.clientY : windowHeight - menuHeight;

    menu.css('top', y)
        .css('left', x)
        .css('position', 'fixed')
        .css("z-index","1")
        .show();
}
//取目录大小
function getPathSize(){
    var path = encodeURIComponent($("#DirPathPlace input").val());
    layer.msg("正在计算，请稍候...",{icon:16,time:0,shade: [0.3, '#000']})
    $.post("/files/get_dir_size","path="+path,function(rdata){
        layer.closeAll();
        $("#pathSize").text(rdata.msg);
    },'json');
}

$("body").not(".def-log").on('click', function(){
    $("#rmenu").hide();
});

//指定路径
$("#DirPathPlace input").on('keyup', function(e){
    if(e.keyCode == 13) {
        var fpath = $(this).val();
        fpath = filterPath(fpath);
        getFiles(fpath);
    }
});

function pathPlaceBtn(path){
    var rootText = (window.lan && lan.files && (lan.files.path_root || lan.files.root)) || t('files.path_root', '根目录');
    var html = '<li><a title="/" data-path="/">' + rootText + '</a></li>';
    
    if(path && path !== '/'){
        var cleanPath = path.replace(/^\/+|\/+$/g, '');
        if (cleanPath.length > 0) {
            var parts = cleanPath.split('/');
            var currentPath = '';
            for(var i = 0; i < parts.length; i++){
                if (!parts[i]) continue;
                currentPath += '/' + parts[i];
                html += '<li><a title="' + yfFilesText(currentPath) + '" data-path="' + yfFilesText(currentPath) + '">' + yfFilesText(parts[i]) + '</a></li>';
            }
        }
    }
    
    html = '<div style="width:2000px;height:26px"><ul>' + html + '</ul></div>';
    $("#PathPlaceBtn").html(html);
    $("#PathPlaceBtn ul li a").on('click', function(e){
        var go_path = $(this).attr("data-path") || $(this).attr("title");
        getFiles(go_path);
        e.stopPropagation();
    });
    pathLeft();
}
//计算当前目录偏移
function pathLeft(){
    var UlWidth = $("#PathPlaceBtn ul").width();
    var SpanPathWidth = $("#PathPlaceBtn").width() - 50;
    var Ml = UlWidth - SpanPathWidth;
    if(UlWidth > SpanPathWidth ){
        $("#PathPlaceBtn ul").css("left",-Ml);
    }
    else{
        $("#PathPlaceBtn ul").css("left",0);
    }
}

//路径快捷点击
$("#PathPlaceBtn").on("click", function(e){
    if($("#DirPathPlace").css("display") === "none"){
        $("#DirPathPlace").css("display","inline");
        $("#DirPathPlace input").trigger('focus');
        $(this).hide();
    }else{
        $("#DirPathPlace").hide();
        $(this).css("display","inline");
    }
    $(document).one("click", function(){
        $("#DirPathPlace").hide();
        $("#PathPlaceBtn").css("display","inline");
    });
    e.stopPropagation(); 
}); 
$("#DirPathPlace").on("click", function(e){
    e.stopPropagation();
});

/**
 * 初始化拖拽上传
 */
var pendingUploadFiles = [];

function initDragDrop() {
    var dropOverlay = document.getElementById('dropOverlay');
    var dragTimer;

    window.addEventListener('dragenter', function(e) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();
        $(dropOverlay).addClass('active');
    }, true);

    window.addEventListener('dragover', function(e) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();
        $(dropOverlay).addClass('active');
    }, true);

    window.addEventListener('dragleave', function(e) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();
        dragTimer = window.setTimeout(function() {
            $(dropOverlay).removeClass('active');
        }, 100);
    }, true);

    window.addEventListener('drop', function(e) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();
        $(dropOverlay).removeClass('active');
        if (dragTimer) window.clearTimeout(dragTimer);

        var items = e.dataTransfer.items;
        if (items) {
            handleDroppedItems(items);
        }
    }, true);

    $('#manual_upload_files').on('change', function(e) {
        handleManualSelect(e.target.files);
        $(this).val('');
    });
    $('#manual_upload_dir').on('change', function(e) {
        handleManualSelect(e.target.files);
        $(this).val('');
    });
}

function handleManualSelect(files) {
    var filesToUpload = [];
    for (var i = 0; i < files.length; i++) {
        var file = files[i];
        file.fullPath = file.webkitRelativePath || file.name;
        filesToUpload.push(file);
    }
    if (filesToUpload.length > 0) {
        addFilesToPending(filesToUpload);
        showConfirmUpload();
    }
}

/**
 * 将新文件添加到待上传列表，并根据 fullPath 去重
 */
function addFilesToPending(newFiles) {
    var existingPaths = pendingUploadFiles.map(function(f) { return f.fullPath; });
    for (var i = 0; i < newFiles.length; i++) {
        var idx = existingPaths.indexOf(newFiles[i].fullPath);
        if (idx >= 0) {
            // 如果已存在同名文件，覆盖它
            pendingUploadFiles[idx] = newFiles[i];
        } else {
            pendingUploadFiles.push(newFiles[i]);
            existingPaths.push(newFiles[i].fullPath);
        }
    }
}

/**
 * 处理拖拽落下的项
 */
function handleDroppedItems(items) {
    var filesToUpload = [];
    var loadingIndex = layer.msg('正在解析文件结构...', { icon: 16, time: 0, shade: [0.3, '#000'] });

    var promises = [];
    for (var i = 0; i < items.length; i++) {
        var entry = items[i].webkitGetAsEntry();
        if (entry) {
            promises.push(traverseFileTree(entry, filesToUpload));
        }
    }

    Promise.all(promises).then(function() {
        layer.close(loadingIndex);
        if (filesToUpload.length > 0) {
            addFilesToPending(filesToUpload);
            showConfirmUpload();
        } else if (pendingUploadFiles.length === 0) {
            layer.msg('未发现可上传的文件', { icon: 5 });
        }
    });
}

/**
 * 递归遍历目录树
 */
function traverseFileTree(item, filesToUpload, path) {
    path = path || "";
    return new Promise(function(resolve) {
        if (item.isFile) {
            item.file(function(file) {
                file.fullPath = path + file.name;
                filesToUpload.push(file);
                resolve();
            });
        } else if (item.isDirectory) {
            var dirReader = item.createReader();
            var readEntries = function() {
                dirReader.readEntries(function(entries) {
                    if (entries.length > 0) {
                        var subPromises = [];
                        for (var i = 0; i < entries.length; i++) {
                            subPromises.push(traverseFileTree(entries[i], filesToUpload, path + item.name + "/"));
                        }
                        Promise.all(subPromises).then(readEntries);
                    } else {
                        resolve();
                    }
                });
            };
            readEntries();
        } else {
            resolve();
        }
    });
}

/**
 * 显示上传确认对话框
 */
function showConfirmUpload(existMap) {
    var files = pendingUploadFiles;
    var path = $("#DirPathPlace input").val();
    if (path.substring(path.length - 1) != '/') path += '/';
    
    // 若没有传入检测缓存且存在待上传文件，先发起异步批量覆盖检测
    if (!existMap && files.length > 0) {
        var relativePaths = [];
        for (var i = 0; i < files.length; i++) {
            relativePaths.push(files[i].fullPath);
        }
        
        var loadingIndex = layer.msg('正在检测文件覆盖状态...', { icon: 16, time: 0, shade: [0.3, '#000'] });
        $.post('/files/check_exists_files', {
            dfile: path,
            filename: JSON.stringify(relativePaths)
        }, function(rdata) {
            layer.close(loadingIndex);
            var map = {};
            if (rdata && rdata.status && Array.isArray(rdata.data)) {
                for (var j = 0; j < rdata.data.length; j++) {
                    var item = rdata.data[j];
                    map[item.filename] = item;
                }
            }
            showConfirmUpload(map);
        }, 'json').fail(function() {
            layer.close(loadingIndex);
            showConfirmUpload({});
        });
        return;
    }
    
    existMap = existMap || {};
    var fileListHtml = '';
    var totalSize = 0;
    var maxDisplay = 200;
    
    // 双通道提取当前目录下已有的全部文件名列表，实现多重保险检测
    var existFiles = [];
    if (window.currentFiles && Array.isArray(window.currentFiles)) {
        existFiles = [...window.currentFiles];
    }
    // 防御性策略：从当前文件列表 DOM 复选框的 value 中提取文件名
    $("input[name='id']").each(function() {
        var val = $(this).val();
        if (val && existFiles.indexOf(val) < 0) {
            existFiles.push(val);
        }
    });

    for (var i = 0; i < files.length; i++) {
        totalSize += files[i].size;
        if (i < maxDisplay) {
            var fileName = files[i].fullPath;
            // 清洗掉相对路径前缀
            var cleanName = fileName;
            if (fileName.indexOf('/') >= 0) {
                cleanName = fileName.split('/').pop();
            }
            
            // 是否覆盖的判断：高精度路径匹配优先，同级匹配为兜底
            var isOverwrite = false;
            var origFileInfo = null;
            if (existMap.hasOwnProperty(fileName)) {
                isOverwrite = true;
                origFileInfo = existMap[fileName];
            } else if (fileName.indexOf('/') < 0 && (existFiles.indexOf(fileName) >= 0 || existMap.hasOwnProperty(cleanName))) {
                isOverwrite = true;
                origFileInfo = existMap[cleanName];
            }
            
            // 获取原文件大小并展示对比
            var sizeHtml = toSize(files[i].size);
            if (isOverwrite) {
                var sizeBytes = null;
                if (origFileInfo && typeof origFileInfo.size === 'number') {
                    sizeBytes = origFileInfo.size;
                } else if (window.currentFilesMap) {
                    var mapFile = window.currentFilesMap[fileName] || window.currentFilesMap[cleanName];
                    if (mapFile && typeof mapFile.size === 'number') {
                        sizeBytes = mapFile.size;
                    }
                }
                
                if (sizeBytes !== null) {
                    sizeHtml = toSize(sizeBytes) + ' <= ' + toSize(files[i].size);
                }
            }
            
            var overwriteHtml = isOverwrite ? '<span class="overwrite-warn" style="color:#5cb85c;margin-left:10px;">(会覆盖)</span>' : '';
            fileListHtml += '<li>\
                <span class="filename" title="' + fileName + '">' + fileName + '</span>\
                <span class="filesize">' + sizeHtml + '</span>\
                ' + overwriteHtml + '\
                <a class="del_up_file" href="javascript:;" onclick="removeFileFromUpload(' + i + ')">移除</a>\
            </li>';
        }
    }
    
    if (files.length === 0) {
        fileListHtml = '<div style="text-align:center; padding: 50px 0; color: #999;">\
            <div class="glyphicon glyphicon-cloud-upload" style="font-size: 40px; margin-bottom: 15px; opacity: 0.2;"></div>\
            <p>暂无待上传项目</p>\
            <p style="font-size:12px;">请拖拽文件到此处或点击左下角添加</p>\
        </div>';
    } else if (files.length > maxDisplay) {
        fileListHtml += '<li><em style="color: #999;">... 还有 ' + (files.length - maxDisplay) + ' 个项目</em></li>';
    }

    layer.close(window.confirmLayerIndex);
    window.confirmLayerIndex = layer.open({
        type: 1,
        closeBtn: 1,
        title: '确认上传 (' + files.length + ' 个项目)',
        area: '600px',
        shadeClose: false,
        cancel: function(){
            pendingUploadFiles = [];
        },
        content: '<div class="fileUploadDiv confirmUpload">\
                <style>\
                    .confirmUpload .up_box li { padding: 8px 10px; border-bottom: 1px solid #eee; display: flex; justify-content: space-between; align-items: center; transition: background-color 0.1s; }\
                    .confirmUpload .up_box li:hover { background-color: #C6F5C9 !important; cursor: pointer; }\
                </style>\
                <div class="upload-target">上传到目录: <code>' + path + '</code></div>\
                <ul id="confirm_up_box" class="up_box">' + fileListHtml + '</ul>\
                <div class="upload-footer">\
                    <div class="footer-left">\
                        <span class="total-info">总大小: ' + toSize(totalSize) + '</span>\
                        <button type="button" class="btn btn-default btn-xs ml10" onclick="showAddMoreMenu(this)" style="color:#20a53a;border-color:#20a53a;padding: 2px 8px;">添加项目 <span class="caret"></span></button>\
                    </div>\
                    <div class="footer-right">\
                        <button type="button" class="btn btn-default btn-sm" onClick="pendingUploadFiles=[];layer.closeAll()">取消</button>\
                        <button type="button" id="confirmUpBtn" class="btn btn-success btn-sm ml10">开始上传</button>\
                    </div>\
                </div>\
            </div>',
        success: function(layero, index) {
            layero.find('#confirmUpBtn').on('click', function() {
                if (pendingUploadFiles.length === 0) {
                    layer.msg('请先添加要上传的项目', { icon: 0 });
                    return;
                }
                var filesToUpload = [...pendingUploadFiles];
                pendingUploadFiles = [];
                executeUpload(filesToUpload, path);
            });
        }
    });
}

/**
 * 显示添加更多文件的菜单
 */
function showAddMoreMenu(obj) {
    var tips = layer.tips('<div class="add-more-menu">\
        <a href="javascript:;" onclick="$(\'#manual_upload_files\').click(); layer.closeAll(\'tips\')">添加文件</a>\
        <a href="javascript:;" onclick="$(\'#manual_upload_dir\').click(); layer.closeAll(\'tips\')">添加文件夹</a>\
    </div>', obj, {
        tips: [1, '#fff'],
        time: 0,
        shade: 0.1,
        shadeClose: true,
        success: function(layero, index) {
            $(layero).find('.add-more-menu a').css({
                'display': 'block',
                'padding': '8px 15px',
                'color': '#333',
                'text-decoration': 'none',
                'border-bottom': '1px solid #f0f0f0',
                'transition': 'all 0.2s'
            }).on('mouseenter', function() {
                $(this).css('background-color', '#f5f5f5');
            }).on('mouseleave', function() {
                $(this).css('background-color', '#fff');
            });
            $(layero).find('.add-more-menu a:last-child').css('border-bottom', 'none');
        }
    });
}

/**
 * 从待上传列表中移除文件
 */
function removeFileFromUpload(index) {
    pendingUploadFiles.splice(index, 1);
    showConfirmUpload();
}

/**
 * 实现带目录结构的上传逻辑
 */
function executeUpload(files, basePath) {
    layer.closeAll();
    layer.open({
        type: 1,
        closeBtn: 0,
        title: '正在上传...',
        area: '500px',
        shadeClose: false,
        content: '<div class="fileUploadDiv">\
                <div id="totalProgress"></div>\
                <ul id="up_box"></ul>\
                <div style="text-align:center; margin-top:10px;"><button class="btn btn-default btn-sm" id="stopUp" style="display:none">停止</button></div>\
            </div>'
    });

    var up_box = document.getElementById("up_box");
    var totalProgress = document.getElementById("totalProgress");
    var ajax = new MyAjax();
    var isStop = false;

    $('#stopUp').show().on('click', function() {
        isStop = true;
        ajax.stop = true;
        layer.msg('已停止上传');
        setTimeout(function() { layer.closeAll(); getFiles(getCookie("open_dir_path")); }, 1000);
    });

    function uploadNext(index) {
        if (isStop) return;
        if (index >= files.length) {
            layer.msg('全部上传完成', { icon: 1 });
            setTimeout(function() { layer.closeAll(); getFiles(getCookie("open_dir_path")); }, 1000);
            return;
        }

        var file = files[index];
        var parts = file.fullPath.split('/');
        parts.pop();
        var subDir = parts.join('/');
        var targetPath = basePath + (subDir ? subDir + "/" : "");

        var li = document.createElement("li");
        li.innerHTML = "<span class='filename'>" + file.fullPath + "</span><span class='filesize'>" + toSize(file.size) + "</span><em>等待上传...</em>";
        up_box.appendChild(li);
        up_box.scrollTop = up_box.scrollHeight;

        var em = li.getElementsByTagName("em")[0];
        var formData = new FormData();
        formData.append("zunfile", file);

        var url = "/files/upload_file?path=" + encodeURIComponent(targetPath);
        totalProgress.innerHTML = "<p>上传进度: " + (index + 1) + "/" + files.length + "</p><progress value='" + (index + 1) + "' max='" + files.length + "'></progress>";

        ajax.carry({
            url: url,
            data: formData,
            type: "POST",
            async: true,
            progress: function(e) {
                var progress = Math.floor(e.loaded / e.total * 100) + "%";
                em.innerHTML = "上传中: " + progress;
                em.style.color = "#005100";
            },
            success: function(res) {
                em.innerHTML = "已成功";
                em.style.color = "#005100";
                uploadNext(index + 1);
            },
            error: function(err) {
                em.innerHTML = "上传失败";
                em.style.color = "red";
                uploadNext(index + 1);
            }
        });
    }

    uploadNext(0);
}

/**
 * 初始化标签页功能
 */
function initFileTabs() {
    var tabs = loadFileTabs();
    if (tabs.length === 0) {
        var currentPath = getCookie('open_dir_path') || '/www/wwwroot';
        var name = currentPath.replace(/\/$/, '').split('/').pop() || '根目录';
        tabs.push({ name: name, path: currentPath, active: true });
        saveFileTabs(tabs);
    }
    renderFileTabs();
}

/**
 * 从 localStorage 加载标签页
 */
function loadFileTabs() {
    var tabsJson = localStorage.getItem('bt_file_tabs');
    if (tabsJson) {
        try {
            return JSON.parse(tabsJson);
        } catch (e) {
            return [];
        }
    }
    return [];
}

/**
 * 保存标签页到 localStorage
 */
function saveFileTabs(tabs) {
    localStorage.setItem('bt_file_tabs', JSON.stringify(tabs));
}

/**
 * 渲染标签页
 */
function renderFileTabs() {
    var tabs = loadFileTabs();
    var html = '';
    
    for (var i = 0; i < tabs.length; i++) {
        var isActive = tabs[i].active ? 'active' : '';
        html += '<div class="file-tab ' + isActive + '" data-index="' + i + '" onclick="switchFileTab(' + i + ')">\
                    <span class="tab-icon glyphicon glyphicon-folder-open"></span>\
                    <span class="tab-name" title="' + yfFilesText(tabs[i].path) + '">' + yfFilesText(tabs[i].name) + '</span>\
                    <span class="close-tab glyphicon glyphicon-remove" onclick="removeFileTab(event, ' + i + ')"></span>\
                </div>';
    }
    
    html += '<button class="add-tab-btn" onclick="addNewFileTab()" title="新建标签页">+</button>';
    
    $('#file-tabs').html(html);
}

/**
 * 更新当前激活标签的路径
 */
function updateActiveTabPath(path) {
    var tabs = loadFileTabs();
    var changed = false;
    for (var i = 0; i < tabs.length; i++) {
        if (tabs[i].active) {
            if (tabs[i].path !== path) {
                tabs[i].path = path;
                tabs[i].name = path.replace(/\/$/, '').split('/').pop() || '根目录';
                changed = true;
            }
            break;
        }
    }
    if (changed) {
        saveFileTabs(tabs);
    }
}

/**
 * 切换标签页
 */
function switchFileTab(index) {
    var tabs = loadFileTabs();
    for (var i = 0; i < tabs.length; i++) {
        tabs[i].active = (i === index);
    }
    saveFileTabs(tabs);
    if (tabs[index]) {
        getFiles(tabs[index].path);
    }
}

/**
 * 新建标签页
 */
function addNewFileTab() {
    var tabs = loadFileTabs();
    for (var i = 0; i < tabs.length; i++) {
        tabs[i].active = false;
    }
    
    var path = getCookie('open_dir_path') || '/www/wwwroot';
    var name = path.replace(/\/$/, '').split('/').pop() || '根目录';
    tabs.push({ name: name, path: path, active: true });
    saveFileTabs(tabs);
    getFiles(path);
}

/**
 * 删除标签页
 */
function removeFileTab(event, index) {
    event.stopPropagation();
    var tabs = loadFileTabs();
    if (tabs.length <= 0) return;
    
    var wasActive = tabs[index].active;
    tabs.splice(index, 1);
    
    if (tabs.length === 0) {
        var path = '/www/wwwroot';
        tabs.push({ name: 'wwwroot', path: path, active: true });
        getFiles(path);
    } else if (wasActive) {
        var newActiveIndex = Math.min(index, tabs.length - 1);
        tabs[newActiveIndex].active = true;
        getFiles(tabs[newActiveIndex].path);
    }
    
    saveFileTabs(tabs);
    renderFileTabs();
}

/**
 * 动态计算目录大小并更新前端显示
 */
function calculateDirSize(event, obj, path) {
    if (event) {
        event.stopPropagation();
    }
    
    // 显示优雅的 loading 动效
    $(obj).html("<img src='/static/img/loading.gif' style='width: 14px; height: 14px; vertical-align: middle; margin-right: 4px;' />计算中...");
    // 移除点击事件，防止重复点击
    $(obj).attr("onclick", "");
    
    $.post('/files/get_dir_size', { path: path }, function(rdata) {
        if (rdata.status) {
            var sizeStr = rdata.msg;
            if (sizeStr) {
                sizeStr = sizeStr.toUpperCase();
                // 格式化单位：如果以 K/M/G/T 结尾，自动加 B；如果是字节数字，也可以合理转换
                if (sizeStr.endsWith('K') || sizeStr.endsWith('M') || sizeStr.endsWith('G') || sizeStr.endsWith('T')) {
                    sizeStr += 'B';
                }
            } else {
                sizeStr = '0B';
            }
            // 完美替换原来的“计算”二字，直接显示具体的容量
            $(obj).parent().html(sizeStr);
        } else {
            // 失败时还原
            $(obj).html("计算");
            $(obj).attr("onclick", "calculateDirSize(event, this, '" + path.replace(/'/g, "\\'") + "')");
            layer.msg(rdata.msg, { icon: 5 });
        }
    }, 'json').fail(function() {
        $(obj).html("计算");
        $(obj).attr("onclick", "calculateDirSize(event, this, '" + path.replace(/'/g, "\\'") + "')");
        layer.msg("获取目录大小失败", { icon: 5 });
    });
}

