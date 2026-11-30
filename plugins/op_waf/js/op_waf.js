var api = YfPlugin.createApi('op_waf');
var pt = YfI18n.createPluginTranslator('op_waf');

/**
 * 后端返回消息的多语言渲染。
 *
 * 后端消息是「可翻译的完整键」，带参数的消息统一用 {1} 占位，
 * 由前端插值 —— 这样德/法/意等语序不同的语言才不会语义破碎。
 *
 * 少数消息为保留调试信息，会以「可翻译前缀 + 动态参数」的形式返回
 * （如 `删除失败: <异常详情>`）。这类消息整串拼死后查不到译文，
 * 因此先把动态部分拆出来，再用带 {1} 的完整键查表。
 *
 * pt() 对未命中键的输入原样返回，因此本函数对任意字符串都是安全的。
 */
var WAF_MSG_PATTERNS = [
    [/^缺少必要参数:\s*(.+)$/, '缺少必要参数: {1}'],
    [/^删除失败:\s*(.+)$/, '删除失败: {1}'],
    [/^读取日志失败:\s*(.+)$/, '读取日志失败: {1}'],
    [/^同步成功，当前共\s*(\d+)\s*条权威蜘蛛规则（已保留自定义规则）!$/,
        '同步成功，当前共 {1} 条权威蜘蛛规则（已保留自定义规则）!']
];

function wafMsg(msg) {
    msg = String(msg == null ? '' : msg);
    for (var i = 0; i < WAF_MSG_PATTERNS.length; i++) {
        var m = msg.match(WAF_MSG_PATTERNS[i][0]);
        if (m) {
            return msgTpl(pt(WAF_MSG_PATTERNS[i][1]), [m[1]]);
        }
    }
    return pt(msg);
}


function getRuleByName(rule_name, callback){
    api.post('get_rule', {rule_name:rule_name}, function(data){
        callback(data);
    });
}


function setRequestCode(ruleName, statusCode){
    layer.open({
        type: 1,
        title:  pt("设置响应代码【") + ruleName + "】",
        area: '300px',
        shift: 5,
        closeBtn: 1,
        shadeClose: true,
        content: '<div class="bt-form pd20 pb70">\
                    <div class="line">\
                        <span class="tname">' + pt('响应代码') + '</span>\
                        <div class="info-r">\
                            <select id="statusCode" class="bt-input-text mr5" style="width:150px;">\
                                <option value="200" '+ (statusCode == 200 ? 'selected' : '') + '>' + pt('正常(200)') + '</option>\
                                <option value="404" '+ (statusCode == 404 ? 'selected' : '') + '>' + pt('文件不存在(404)') + '</option>\
                                <option value="403" '+ (statusCode == 403 ? 'selected' : '') + '>' + pt('拒绝访问(403)') + '</option>\
                                <option value="444" '+ (statusCode == 444 ? 'selected' : '') + '>' + pt('关闭连接(444)') + '</option>\
                                <option value="500" '+ (statusCode == 500 ? 'selected' : '') + '>' + pt('应用程序错误(500)') + '</option>\
                                <option value="502" '+ (statusCode == 502 ? 'selected' : '') + '>' + pt('连接超时(502)') + '</option>\
                                <option value="503" '+ (statusCode == 503 ? 'selected' : '') + '>' + pt('服务器不可用(503)') + '</option>\
                            </select>\
                        </div>\
                    </div>\
                    <div class="bt-form-submit-btn">\
                        <button type="button" class="btn btn-success btn-sm btn-title" onclick="setState(\''+ ruleName + '\')">' + pt('确定') + '</button>\
                    </div>\
                </div>'
    });
}

function setState(ruleName){
    var statusCode = $('#statusCode').val();
    api.post('set_obj_status', {obj:ruleName,statusCode:statusCode},function(data){
        var rdata = JSON.parse(data.data);
        if (rdata.status){
            layer.msg(wafMsg(rdata.msg),{icon:0,time:2000,shade: [0.3, '#000']});
            wafGloabl();
        } else {
            layer.msg(pt('设置失败!'),{icon:0,time:2000,shade: [0.3, '#000']});
        }
    });
}

function setObjOpen(ruleName){
    api.post('set_obj_open', {obj:ruleName},function(data){
        var rdata = JSON.parse(data.data);
        if (rdata.status){

            showMsg(rdata.msg, function(){
                wafGloabl();
            },{icon:1,time:2000,shade: [0.3, '#000']},2000);
        } else {
            layer.msg(pt('设置失败!'),{icon:0,time:2000,shade: [0.3, '#000']});
        }
    });
}


//保存CC规则
function saveCcRule(siteName,is_open_global, type) {
    var increase = "0";
    if(type == 2){
        // set_aicc_open('start');
        increase = "0";
    } else {
        // set_aicc_open('stop');
        increase = type;
    }
    increase = "0";
    var pdata = {
        siteName:siteName,
        cycle: $("input[name='cc_cycle']").val(),
        limit: $("input[name='cc_limit']").val(),
        endtime: $("input[name='cc_endtime']").val(),
        is_open_global:is_open_global,
        increase:increase
    }
    console.log(pdata);
    var act = 'set_cc_conf';
    if (siteName != 'undefined') act = 'set_site_cc_conf';

    api.post(act, pdata, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        setTimeout(function(){
            if (siteName != 'undefined') {
                siteWafConfig(siteName, 1);
            } else {
                wafGloabl();
            }
        },1000);
    });
}


function setCcRule(cycle, limit, endtime, siteName, increase){
    var incstr = '<li style="color:red;">' + pt('此处设置仅对当前站点有效。') + '</li>';
    if (siteName == 'undefined') {
        incstr = '<li style="color:red;">' + pt('此处设置的是初始值，新添加站点时将继承，对现有站点无效。') + '</li>';
    }
    // <div class="line">\
    //     <span class="tname">增强模式</span>\
    //     <div class="info-r">\
    //         <select class="bt-input-text mr5" style="width:80px" name="enhance_mode">\
    //             <option value="0" '+ (enhance_mode == 0?'selected':'') +'>' + pt('关闭') + '</option>\
    //             <option value="1" '+ (enhance_mode == 1?'selected':'') +'>' + pt('开启') + '</option>\
    //         </select>\
    //     </div>\
    // </div>\
    // <div class="line" style="display:'+ (siteName == 'undefined'?'block':'none') +'">\
    //     <span class="tname">四层防御</span>\
    //     <div class="info-r">\
    //         <select class="bt-input-text mr5" style="width:80px" name="cc_four_defense">\
    //             <option value="0">' + pt('关闭') + '</option>\
    //             <option value="1">' + pt('开启') + '</option>\
    //         </select>\
    //     </div>\
    // </div>\
    //<li><font style="color:red;">增强模式:CC防御加强版，开启后可能会影响用户体验，建议在用户受到CC攻击时开启。</font></li>\

    create_l = layer.open({
        type: 1,
        title:  pt("设置CC规则"),
        area: '540px',
        closeBtn: 1,
        shadeClose: false,
        content: '<form class="bt-form pd20 pb70">\
                <div class="line">\
                    <span class="tname">' + pt('周期') + '</span>\
                    <div class="info-r"><input class="bt-input-text" name="cc_cycle" type="number" value="'+ cycle + '" /> ' + pt('秒') + '</div>\
                </div>\
                <div class="line">\
                    <span class="tname">' + pt('频率') + '</span>\
                    <div class="info-r"><input class="bt-input-text" name="cc_limit" type="number" value="'+ limit + '" /> ' + pt('次') + '</div>\
                </div>\
                <div class="line">\
                    <span class="tname">' + pt('封锁时间') + '</span>\
                    <div class="info-r"><input class="bt-input-text" name="cc_endtime" type="number" value="'+ endtime + '" /> ' + pt('秒') + '</div>\
                </div>\
                <ul class="help-info-text c7 ptb10">'+ incstr + '\
                    <li><font style="color:red;">'+ cycle + '</font> ' + pt('秒内累计请求同一URL超过') + '  <font style="color:red;">' + limit + '</font> ' + pt('次,触发CC防御,封锁此IP') + ' <font style="color:red;">' + endtime + '</font> ' + pt('秒') + '</li>\
                    <li>' + pt('请不要设置过于严格的CC规则,以免影响正常用户体验') + '</li>\
                    <li><font style="color:red;display:'+ (siteName == 'undefined'?'display: inline-block;':'none') +';">' + pt('全局应用:全局设置当前CC规则，且覆盖当前全部站点的CC规则') + '</font></li>\
                </ul>\
                <div class="bt-form-submit-btn">\
                    <button type="button" class="btn btn-danger btn-sm btn_cc_all" style="margin-right:10px;display:'+ (siteName == 'undefined'?'display: inline-block;':'none') +';">' + pt('全局应用') + '</button>\
                    <button type="button" class="btn btn-success btn-sm btn_cc_present">' + pt('应用') + '</button>\
                </div>\
            </form>',
            success:function(layero,index){
                $('.btn_cc_all').on('click', function(){
                    saveCcRule(siteName,1,$('[name="enhance_mode"]').val());
                });
                $('.btn_cc_present').on('click', function(){
                    saveCcRule(siteName,0,$('[name="enhance_mode"]').val());
                });
            }
    });
}


//设置retry规则
function setRetry(retry_cycle, retry, retry_time, siteName) {
    create_layer = layer.open({
        type: 1,
        title:  pt("设置恶意容忍规则"),
        area: '500px',
        closeBtn: 1,
        shadeClose: false,
        content: '<form class="bt-form pd20 pb70">\
                <div class="line">\
                    <span class="tname">' + pt('周期') + '</span>\
                    <div class="info-r"><input class="bt-input-text" name="retry_cycle" type="number" value="'+ retry_cycle + '" /> ' + pt('秒') + '</div>\
                </div>\
                <div class="line">\
                    <span class="tname">' + pt('频率') + '</span>\
                    <div class="info-r"><input class="bt-input-text" name="retry" type="number" value="'+ retry + '" /> ' + pt('次') + '</div>\
                </div>\
                <div class="line">\
                    <span class="tname">' + pt('封锁时间') + '</span>\
                    <div class="info-r"><input class="bt-input-text" name="retry_time" type="number" value="'+ retry_time + '" /> ' + pt('秒') + '</div>\
                </div>\
                <ul class="help-info-text c7 ptb10">\
                    <li><font style="color:red;">'+ retry_cycle + '</font> ' + pt('秒内累计恶意请求超过') + '  <font style="color:red;">' + retry + '</font> ' + pt('次,封锁') + ' <font style="color:red;">' + retry_time + '</font> ' + pt('秒') + '</li>\
                    <li><font style="color:red;">' + pt('全局应用:全局设置当前恶意容忍规则，且覆盖当前全部站点的恶意容忍规则') + '</font></li>\
                </ul>\
                <div class="bt-form-submit-btn">\
                    <button type="button" class="btn btn-danger btn-sm btn_retry_all" style="margin-right:10px;display:'+ (siteName == undefined?'inline-block;':'none') +';">' + pt('全局应用') + '</button>\
                    <button type="button" class="btn btn-success btn-sm btn_retry_present">' + pt('应用') + '</button>\
                </div>\
            </form>',
        success:function(){
            $('.btn_retry_all').on('click', function(){
                saveRetry(siteName,1);
            });
            $('.btn_retry_present').on('click', function(){
                saveRetry(siteName,0);
            });
        }
    });
}



//设置safe_verify规则
function setSafeVerify(auto, cpu, time, mode,siteName) {
    var svlayer = layer.open({
        type: 1,
        title:  pt("设置强制安全验证"),
        area: '500px',
        closeBtn: 1,
        shadeClose: false,
        content: '<form class="bt-form pd20 pb70">\
                <div class="line">\
                    <span class="tname">CPU</span>\
                    <div class="info-r"><input class="bt-input-text" name="cpu" type="number" max-number="100" value="'+ cpu + '" /> %</div>\
                </div>\
                <div class="line">\
                    <span class="tname">' + pt('通行时间') + '</span>\
                    <div class="info-r">\
                        <input class="bt-input-text" name="time" type="number" value="'+ time + '" /> 秒\
                    </div>\
                </div>\
                <div class="line">\
                    <span class="tname">' + pt('验证模式') + '</span>\
                    <div class="info-r">\
                        <select class="bt-input-text mr5" style="width:200px" name="mode">\
                        <option value="url" '+(mode=='url'?"selected=selected":"")+'>' + pt('URL跳转验证') + '</option>\
                        <option value="local" '+(mode=='local'?"selected=selected":"")+'>' + pt('本地验证') + '</option>\
                        </select>\
                    </div>\
                </div>\
                <div class="line">\
                    <span class="tname">' + pt('开启自动') + '</span>\
                    <div class="info-r">\
                        <select class="bt-input-text mr5" style="width:80px" name="auto">\
                        <option value="0" '+(auto==false?"selected=selected":"")+'>' + pt('关闭') + '</option>\
                        <option value="1" '+(auto==true?"selected=selected":"")+'>' + pt('开启') + '</option>\
                        </select>\
                    </div>\
                </div>\
                <ul class="help-info-text c7 ptb10">\
                    <li><font style="color:red;">' + pt('全局设置强制安全验证') + '</font></li>\
                    <li>' + pt('开启自动后:cpu超过[')+cpu+'%]后，强制验证。</li>\
                </ul>\
                <div class="bt-form-submit-btn">\
                    <button type="button" class="btn btn-success btn-sm btn_sv_present">' + pt('应用') + '</button>\
                </div>\
            </form>',
        success:function(index){
            $('.btn_sv_present').on('click', function(){
                var pdata = {
                    siteName: siteName,
                    cpu: $("input[name='cpu']").val(),
                    auto: $("select[name='auto']").val(),
                    mode: $("select[name='mode']").val(),
                    time: $("input[name='time']").val(),
                }
                var act = 'set_safe_verify';
                api.post(act, pdata, function(data){
                    var rdata = JSON.parse(data.data);
                    showMsg(rdata.msg, function() {
                       layer.close(svlayer);
                       wafGloabl();
                    },{ icon: rdata.status ? 1 : 2 },1000);
                });
            });   

            
        },
    });
}


//保存retry规则
function saveRetry(siteName,type) {
    var pdata = {
        siteName: siteName,
        retry: $("input[name='retry']").val(),
        retry_time: $("input[name='retry_time']").val(),
        retry_cycle: $("input[name='retry_cycle']").val(),
        is_open_global:type
    }

    var act = 'set_retry';
    if (siteName != undefined) act = 'set_site_retry';
    api.post(act, pdata, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        layer.close(create_layer);
        wafGloablRefresh(1000);
    });
}

function addRule(ruleName) {
    var pdata = {
        'ruleValue': $("input[name='ruleValue']").val(),
        'ps': $("input[name='rulePs']").val(),
        'ruleName': ruleName
    }

    api.post('add_rule', pdata, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if (rdata.status) {
            setTimeout(function(){
                setObjConf(ruleName, 1);
            },1000);
        }
    });
}

function modifyRule(index, ruleName) {
    var ruleValue = $('.rule_body_' + index).text();
    $('.rule_body_' + index).html('<textarea class="bt-input-text" name="rule_body_' + index + '" style="margin: 0px; height: 70px; width: 99%;line-height:20px">' + ruleValue + '</textarea>');
    var rulePs = $('.rule_ps_' + index).text();
    $('.rule_ps_' + index).html('<input class="bt-input-text" type="text" name="rule_ps_' + index + '" value="' + rulePs + '" />');
    $('.rule_modify_' + index).html('<a class="btlink" onclick="modifyRuleSave(' + index + ',\'' + ruleName + '\')">' + pt('保存') + '</a> | <a class="btlink modr_cancel_' + index + '">' + pt('取消') + '</a>');
    $(".modr_cancel_" + index).on('click', function () {
        $('.rule_body_' + index).html(ruleValue);
        $('.rule_ps_' + index).html(rulePs);
        $('.rule_modify_' + index).html('<a class="btlink" onclick="modifyRule(' + index + ',\'' + ruleName + '\')">' + pt('编辑') + '</a>');
    })
}

function modifyRuleSave(index, ruleName) {
    var pdata = {
        index: index,
        ruleName: ruleName,
        ruleBody: $("textarea[name='rule_body_" + index + "']").val(),
        rulePs: $("input[name='rule_ps_" + index + "']").val()
    }

    api.post('modify_rule', pdata, function(data){
        var rdata = JSON.parse(data.data);

        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if (rdata.status) {
            setTimeout(function(){
                setObjConf(ruleName, 1);
            },1000);
        }
    });
}

function removeRule(ruleName, index) {
    var pdata = {
        'index': index,
        'ruleName': ruleName
    }
    safeMessage(pt('删除规则'), pt('您真的要删除这条过滤规则吗？'), function () {
        api.post('remove_rule', pdata, function(data){
            var rdata = JSON.parse(data.data);
            layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
            if (rdata.status) {
                setTimeout(function(){
                    setObjConf(ruleName, 1);
                },1000);
            }
        });
    });
}

function setRuleState(ruleName, index) {
    var pdata = {
        'index': index,
        'ruleName': ruleName
    }
    
    api.post('set_rule_state', pdata, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if (rdata.status) {
            setTimeout(function(){
                setObjConf(ruleName, 1);
            },1000);
        }
    });
}

//设置规则
function setObjConf(ruleName, type) {
    if (type == undefined) {
        create_l = layer.open({
            type: 1,
            title:  pt("编辑规则【") + ruleName + "】",
            area: ['700px', '530px'],
            closeBtn: 1,
            shadeClose: false,
            content: '<div class="pd15">\
                <div style="border-bottom:#ccc 1px solid;margin-bottom:10px;padding-bottom:10px">\
                <input class="bt-input-text" name="ruleValue" type="text" value="" style="width:470px;margin-right:12px;" placeholder="' + pt('规则内容,请使用正则表达式') + '">\
                <input class="bt-input-text mr5" name="rulePs" type="text" style="width:120px;" placeholder="' + pt('描述') + '">\
                <button class="btn btn-success btn-sm va0 pull-right" onclick="addRule(\''+ ruleName + '\');">' + pt('添加') + '</button>\</div>\
                <div class="divtable">\
                <div id="jc-file-table" class="table_head_fix" style="max-height:300px;overflow:auto;border:#ddd 1px solid">\
                <table class="table table-hover" style="border:none">\
                    <thead>\
                        <tr>\
                            <th width="360">' + pt('规则') + '</th>\
                            <th>' + pt('说明') + '</th>\
                            <th>' + pt('操作') + '</th>\
                            <th style="text-align: right;">' + pt('状态') + '</th>\
                        </tr>\
                    </thead>\
                    <tbody id="set_obj_conf_con" class="gztr"></tbody>\
                </table>\
                </div>\
            </div>\
            <ul class="help-info-text c7 ptb10">\
                <li style="color:red;">' + pt('注意:如果您不了解正则表达式,请不要随意修改规则内容') + '</li>\
                <li>' + pt('您可以添加或修改规则内容,但请使用正则表达式') + '</li>\
                <li>' + pt('内置规则允许修改,但不可以直接删除,您可以设置规则状态来定义防火墙是否使用此规则') + '</li>\
            </ul></div>'
        });
        tableFixed("jc-file-table");
    }

    getRuleByName(ruleName, function(data){
        var tmp = JSON.parse(data.data);
        var rdata = JSON.parse(tmp.data);
        var tbody = ''
        for (var i = 0; i < rdata.length; i++) {
            var removeRule = ''
            if (rdata[i][3] != 0) removeRule = ' | <a class="btlink" onclick="removeRule(\'' + ruleName + '\',' + i + ')">' + pt('删除') + '</a>';
            tbody += '<tr>\
                    <td class="rule_body_'+ i + '">' + rdata[i][1] + '</td>\
                    <td class="rule_ps_'+ i + '">' + rdata[i][2] + '</td>\
                    <td class="rule_modify_'+ i + '"><a class="btlink" onclick="modifyRule(' + i + ',\'' + ruleName + '\')">' + pt('编辑') + '</a>' + removeRule + '</td>\
                    <td class="text-right">\
                        <div class="pull-right">\
                        <input class="btswitch btswitch-ios" id="closeua_'+ i + '" type="checkbox" ' + (rdata[i][0] ? 'checked' : '') + '>\
                        <label class="btswitch-btn" style="width:2.0em;height:1.2em;margin-bottom: 0" for="closeua_'+ i + '" onclick="setRuleState(\'' + ruleName + '\',' + i + ')"></label>\
                        </div>\
                    </td>\
                </tr>'
        }
        $("#set_obj_conf_con").html(tbody);
    });
}


// CDN增强检测
function cdnEnhancedRule() {
    api.post('waf_conf', {}, function(data){
        var tmp = JSON.parse(data.data);
        var trusted_proxies = tmp.trusted_proxy || [];
        var tbody = '';
        for (var i = 0; i < trusted_proxies.length; i++) {
            tbody += '<tr>\
                    <td>'+ trusted_proxies[i] + '</td>\
                    <td class="text-right"><a class="btlink" onclick="removeTrustedProxy('+ i + ')">' + pt('删除') + '</a></td>\
                </tr>'
        }
        create_l = layer.open({
            type: 1,
            title: pt("CDN增强检测 - 可信代理设置"),
            area: ['500px', '500px'],
            closeBtn: 1,
            shadeClose: false,
            content: '<div class="pd15">\
                <div style="border-bottom:#ccc 1px solid;margin-bottom:10px;padding-bottom:10px">\
                    <input class="bt-input-text" name="trusted_proxy_ip" type="text" value="" style="width:380px;margin-right:15px;margin-left:5px" placeholder="' + pt('CDN节点IP或CIDR，如 10.0.0.0/8') + '">\
                    <button class="btn btn-success btn-sm va0 pull-right" onclick="addTrustedProxy();">' + pt('添加') + '</button>\</div>\
                <div class="divtable">\
                <div id="trustedProxyAdmin" style="max-height:273px;overflow:auto;border:#ddd 1px solid">\
                <table class="table table-hover" style="border:none">\
                    <thead>\
                        <tr>\
                            <th>' + pt('可信IP/CIDR') + '</th>\
                            <th style="text-align: right;">' + pt('操作') + '</th>\
                        </tr>\
                    </thead>\
                    <tbody id="trusted_proxy_con" class="gztr">'+tbody+'</tbody>\
                </table>\
                </div>\
            </div>\
            <ul class="help-info-text c7 ptb10">\
                <li>' + pt('请输入CDN服务商提供的节点IP白名单。支持单个IP或CIDR格式。') + '</li>\
                <li style="color:red">' + pt('注意: 开启CDN增强检测后，必须在此添加正确的IP段，否则所有经过CDN的访客都将丢失真实IP。') + '</li>\
            </ul></div>'
        });
        tableFixed("trustedProxyAdmin");
    });
}

function addTrustedProxy() {
    var pdata = { ip: $("input[name='trusted_proxy_ip']").val() };
    if (!pdata.ip) { layer.msg(pt("IP不能为空")); return; }
    api.post('add_trusted_proxy', pdata, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if(rdata.status){ layer.close(create_l); cdnEnhancedRule(); }
    });
}

function removeTrustedProxy(index) {
    api.post('remove_trusted_proxy', { index: index }, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if(rdata.status){ layer.close(create_l); cdnEnhancedRule(); }
    });
}


//常用扫描器
function scanRule() {

    getRuleByName('scan_black', function(data){
        var tmp = JSON.parse(data.data);
        var rdata = JSON.parse(tmp.data);

        create_l = layer.open({
            type: 1,
            title:  pt("常用扫描器过滤规则"),
            area: '650px',
            closeBtn: 1,
            shadeClose: false,
            content: '<form class="bt-form pd20 pb70">\
                    <div class="line">\
                        <span class="tname">Header</span>\
                        <div class="info-r"><textarea style="margin: 0px;width:475px;height: 75px;line-height:20px" class="bt-input-text" name="scan_header" >'+ rdata.header + '</textarea></div>\
                    </div>\
                    <div class="line">\
                        <span class="tname">Cookie</span>\
                        <div class="info-r"><textarea style="margin: 0px;width:475px;height: 75px;line-height:20px" class="bt-input-text" name="scan_cookie" >'+ rdata.cookie + '</textarea></div>\
                    </div>\
                    <div class="line">\
                        <span class="tname">Args</span>\
                        <div class="info-r"><textarea style="margin: 0px;width:475px;height: 75px;line-height:20px" class="bt-input-text" name="scan_args" >'+ rdata.args + '</textarea></div>\
                    </div>\
                    <ul class="help-info-text c7 ptb10">\
                        <li>' + pt('会同时过滤key和value,请谨慎设置') + '</li>\
                        <li>' + pt('请使用正则表达式,提交前应先备份原有表达式') + '</li>\
                    </ul>\
                    <div class="bt-form-submit-btn">\
                        <button type="button" class="btn btn-success btn-sm btn-title" onclick="saveScanRule()">' + pt('确定') + '</button>\
                    </div>\
                </form>'
        });
    });
}

//保存扫描器规则
function saveScanRule() {
    pdata = {
        header: $("textarea[name='scan_header']").val(),
        cookie: $("textarea[name='scan_cookie']").val(),
        args: $("textarea[name='scan_args']").val()
    }
    api.post('save_scan_rule', pdata,function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        layer.close(create_l);
        wafGloablRefresh(1000);
    });
}

//添加IP段到IP白名单
function addIpWhite() {
    var pdata = {
        start_ip: $("input[name='start_ip']").val(),
        end_ip: $("input[name='end_ip']").val()
    }

    if (pdata['start_ip'].split('.').length < 4 || pdata['end_ip'].split('.').length < 4) {
        layer.msg(pt('起始IP或结束IP格式不正确!'));
        return;
    }

    api.post('add_ip_white', pdata, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if (rdata.status) {
            setTimeout(function(){
               ipWhite(1); 
            },1000);
        }
    });
}

//从IP白名单删除IP段
function removeIpWhite(index) {
    api.post('remove_ip_white', { index: index }, function(data){
        var rdata = JSON.parse(data.data);
        if (rdata.status) {
            setTimeout(function(){
                ipWhite(1);
            },1000);   
        }
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
    });
}


function funDownload(content, filename) {
    // 创建隐藏的可下载链接
    var eleLink = document.createElement('a');
    eleLink.download = filename;
    eleLink.style.display = 'none';
    // 字符内容转变成blob地址
    var blob = new Blob([content]);
    eleLink.href = URL.createObjectURL(blob);
    // 触发点击
    document.body.appendChild(eleLink);
    eleLink.click();
    // 然后移除
    document.body.removeChild(eleLink);
}

function outputLayer(rdata, name, type) {
    window.Load_layer = layer.open({
        type: 1,
        title: type ? pt("导出数据") : pt("导入数据"),
        area: ['400px', '370px'],
        shadeClose: false,
        content: '<div class="soft-man-con" style="padding:10px;">' +
            '<div class="line">' +
            '<div class="ml0" style="position:relative;" id="focus_tips">' +
            '<textarea class="bt-input-text mr20 config" name="config" style="width: 300px; height: 250px; line-height: 22px; display: none;" id="lead_data">' + (rdata != '' ? JSON.stringify(rdata) : '') + '</textarea>' +
            '<div class="placeholder c9" style="top: 15px; left: 15px; display:' + (rdata == "" ? "block;" : "none;") + '">' + pt('导入格式如下：') +
            (name == 'ip_white' || name == 'ip_black' ? "[[[127, 0, 0, 1],[127, 0, 0, 255]],[[192, 0, 0, 1],[192, 0, 0, 255]]]" : "[\"^/test\",\"^/web\"]") +
            '</div>' +
            '</div>' +
            '</div>' +
            '<div class="line "><div class="ml0">' +
            (type ? '<button name="btn_save_to" class="btn btn-success btn-sm mr5 btn_save_to" >' + pt('导出配置') + '</button>' : '<button name="btn_save" class="btn btn-success btn-sm mr5 btn_save">' + pt('保存') + '</button>') +
            '</div></div>' +
            '</div>',
    });
    var lead_error = CodeMirror.fromTextArea(document.getElementById("lead_data"), {
        mode: 'html',
        matchBrackets: true,
        matchtags: true,
        autoMatchParens: true
    });
    setTimeout(function () {
        $('.btn_save').on('click', function () {
            importData(name, lead_error.getValue(), function(){
                layer.close(window.Load_layer);
                ipWhiteLoadList();
            });
        })
        $('.btn_save_to').on('click', function () {
            funDownload(lead_error.getValue(), name + '.json');
        });
        $('#focus_tips').on('click', function () {
            $('.placeholder').hide();
        });
    }, 100);
}


//导出数据
function outputData(name, callback) {
    var loadT = layer.msg(pt('正在导出数据..'), { icon: 16, time: 0 });

    api.post('output_data', { sname: name } , function(data){
        var tmp = JSON.parse(data.data);
        var rdata = JSON.parse(tmp.data);
        if (callback) callback(rdata,res);
        outputLayer(rdata, name, true);
    });
}

//导入数据
function importData(name, pdata, callback) {
    api.post('import_data', { sname: name, pdata: pdata } , function(data){
        var rdata = JSON.parse(data.data);   
        if (callback) callback();
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
    });
}

function fileInput(name) {
    outputLayer('', name, false);
}


function ipWhiteLoadList(){
    getRuleByName('ip_white', function(data){
        var tmp = JSON.parse(data.data);
        var rdata = JSON.parse(tmp.data);
        var tbody = ''
        for (var i = 0; i < rdata.length; i++) {
            tbody += '<tr>\
                    <td>'+ rdata[i][0].join('.') + '</td>\
                    <td>'+ rdata[i][1].join('.') + '</td>\
                    <td class="text-right"><a class="btlink" onclick="removeIpWhite('+ i + ')">' + pt('删除') + '</a></td>\
                </tr>'
        }
        $("#ip_white_con").html(tbody);
    });
}
//IP白名单
function ipWhite(type) {
    if (type == undefined) {
        create_l = layer.open({
            type: 1,
            title:  pt("管理IP白名单"),
            area: ['500px', '500px'],
            closeBtn: 1,
            shadeClose: false,
            content: '<div class="pd15 ipv4_list">\
                        <div style="border-bottom:#ccc 1px solid;margin-bottom:10px;padding-bottom:10px">\
                            <input class="bt-input-text" name="start_ip" type="text" value="" style="width:180px;margin-right:15px;margin-left:5px" placeholder="' + pt('起始IP地址') + '">\
                            <input class="bt-input-text mr5" name="end_ip" type="text" style="width:180px;margin-left:5px;margin-right:20px" placeholder="' + pt('结束IP地址') + '">\
                            <button class="btn btn-success btn-sm va0 pull-right" onclick="addIpWhite();">' + pt('添加') + '</button>\</div>\
                        <div class="divtable">\
                        <div id="ipWhite" style="max-height:300px;overflow:auto;border:#ddd 1px solid">\
                            <table class="table table-hover" style="border:none">\
                                <thead>\
                                    <tr>\
                                        <th>' + pt('超始IP') + '</th>\
                                        <th>' + pt('结束IP') + '</th>\
                                        <th style="text-align: right;">' + pt('操作') + '</th>\
                                    </tr>\
                                </thead>\
                                <tbody id="ip_white_con" class="gztr"></tbody>\
                            </table>\
                        </div>\
                    </div>\
                    <div style="width:100%" class="mt5">\
                        <button class="btn btn-success btn-sm va0 mr5 mt10" onclick="fileInput(\'ip_white\')" >' + pt('导入') + '</button>\
                        <button class="btn btn-success btn-sm va0 mt10" onclick="outputData(\'ip_white\')">' + pt('导出') + '</button>\
                    </div>\
                    <ul class="help-info-text c7 ptb10">\
                        <li>' + pt('所有规则对白名单中的IP段无效,包括IP黑名单和URL黑名单,IP白名单具备最高优先权') + '</li>\
                    </ul>\
                </div>\
                <div class="pd15 ipv6_list">\
                </div>',
            success:function(index,layero){
                // $('.tab_list .tab_block').on('click', function(){
                //     $(this).addClass('active').siblings().removeClass('active');
                //     console.log($(this).index());
                //     if($(this).index() === 0){
                //         $('.ipv4_list').show().next().hide();
                //     }else{
                //         $('.ipv4_list').hide().next().show();
                //     }
                // });
                // <div class="tab_list"><div class="tab_block active">IPv4白名单</div><div class="tab_block">IPv6白名单</div></div>\
            }
        });
        tableFixed("ipWhite");
    }
    ipWhiteLoadList();
}

//IP白名单
function urlWhite(type) {

    var ruleName = "url_white";

    if (type == undefined) {
        create_l = layer.open({
            type: 1,
            title:  pt("管理URL白名单"),
            area: ['700px', '530px'],
            closeBtn: 1,
            shadeClose: false,
            content: '<div class="pd15">\
                <div style="border-bottom:#ccc 1px solid;margin-bottom:10px;padding-bottom:10px">\
                <input class="bt-input-text" name="ruleValue" type="text" value="" style="width:470px;margin-right:12px;" placeholder="' + pt('规则内容,请使用正则表达式') + '">\
                <input class="bt-input-text mr5" name="rulePs" type="text" style="width:120px;" placeholder="' + pt('描述') + '">\
                <button class="btn btn-success btn-sm va0 pull-right" onclick="addRule(\''+ ruleName + '\');">' + pt('添加') + '</button>\</div>\
                <div class="divtable">\
                <div id="jc-file-table" class="table_head_fix" style="max-height:300px;overflow:auto;border:#ddd 1px solid">\
                <table class="table table-hover" style="border:none">\
                    <thead>\
                        <tr>\
                            <th width="360">' + pt('规则') + '</th>\
                            <th>' + pt('说明') + '</th>\
                            <th>' + pt('操作') + '</th>\
                            <th style="text-align: right;">' + pt('状态') + '</th>\
                        </tr>\
                    </thead>\
                    <tbody id="set_obj_conf_con" class="gztr"></tbody>\
                </table>\
                </div>\
            </div>\
            <ul class="help-info-text c7 ptb10">\
                <li style="color:red;">' + pt('注意:如果您不了解正则表达式,请不要随意修改规则内容') + '</li>\
                <li>' + pt('您可以添加或修改规则内容,但请使用正则表达式') + '</li>\
                <li>' + pt('内置规则允许修改,但不可以直接删除,您可以设置规则状态来定义防火墙是否使用此规则') + '</li>\
            </ul></div>'
        });
        tableFixed("jc-file-table");
    }

    getRuleByName(ruleName, function(data){
        var tmp = JSON.parse(data.data);
        var rdata = JSON.parse(tmp.data);
        console.log(rdata);
        var tbody = ''
        for (var i = 0; i < rdata.length; i++) {
            var removeRule = ''
            if (rdata[i][3] != 0) removeRule = ' | <a class="btlink" onclick="removeRule(\'' + ruleName + '\',' + i + ')">' + pt('删除') + '</a>';
            tbody += '<tr>\
                    <td class="rule_body_'+ i + '">' + rdata[i][1] + '</td>\
                    <td class="rule_ps_'+ i + '">' + rdata[i][2] + '</td>\
                    <td class="rule_modify_'+ i + '"><a class="btlink" onclick="modifyRule(' + i + ',\'' + ruleName + '\')">' + pt('编辑') + '</a>' + removeRule + '</td>\
                    <td class="text-right">\
                        <div class="pull-right">\
                        <input class="btswitch btswitch-ios" id="closeua_'+ i + '" type="checkbox" ' + (rdata[i][0] ? 'checked' : '') + '>\
                        <label class="btswitch-btn" style="width:2.0em;height:1.2em;margin-bottom: 0" for="closeua_'+ i + '" onclick="setRuleState(\'' + ruleName + '\',' + i + ')"></label>\
                        </div>\
                    </td>\
                </tr>'
        }
        $("#set_obj_conf_con").html(tbody);
    });
}


// 获取IPV4黑名单
function getIpv4Address(callback){
    getRuleByName('ip_black', function(data){
        var tmp = JSON.parse(data.data);
        var rdata = JSON.parse(tmp.data);
        callback(rdata);
    });
}

// 获取IPV6黑名单
function getIpv6Address(callback){
    getRuleByName('ipv6_black', function(data){
        var tmp = JSON.parse(data.data);
        var rdata = JSON.parse(tmp.data);
        callback(rdata);
    });
}


// 添加ipv6请求
function addIpv6Req(ip,callback){
    var ip = ip.replace(/:/g, '_');
    api.post('set_ipv6_black', {addr:ip}, function(data){
        var rdata = JSON.parse(data.data);
        if(callback) callback(rdata);
    });
}

// 添加ipv6请求
function removeIpv6Black(ip,callback){
    var ip = ip.replace(/:/g, '_');
    api.post('del_ipv6_black', {addr:ip}, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg),{icon:rdata.status?1:2});
        $('.tab_list .tab_block:eq(1)').click();

        if(callback) callback(rdata);
    });
}

//添加IP段到IP黑名单
function addIpBlack() {
    var pdata = {
        start_ip: $("input[name='start_ip']").val(),
        end_ip: $("input[name='end_ip']").val()
    }

    if (pdata['start_ip'].split('.').length < 4 || pdata['end_ip'].split('.').length < 4) {
        layer.msg(pt('起始IP或结束IP格式不正确!'));
        return;
    }

    api.post('add_ip_black', pdata, function(data){
        var rdata = JSON.parse(data.data);
        if (rdata.status) {
            ipBlack(1);
        }
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
    });
}

function confirmAddIpBlackArgs(ip) {
    layer.confirm('<div style="line-height:22px; font-size:13px;">' +
        '<b>' + pt('是否确认将该 IP 永久拉黑？') + '</b><br><br>' +
        '<span style="color:#666;">' + pt('加入永久黑名单后，该 IP 对本服务器的所有访问将被防火墙直接阻断（拦截响应代码 444），且该操作长期有效。') + '<br><br>' +
        msgTpl(pt('后续如需解除封禁，请前往面板的「{1}」进行手动删除解封。'), ['<b>' + pt('全局配置 ➔ IP黑名单') + '</b>']) + '</span></div>', 
    {
        title:  pt('永久拉黑确认'),
        icon: 3,
        btn: [pt('确认拉黑'), pt('取消')]
    }, function(index){
        layer.close(index);
        addIpBlackArgs(ip);
    });
}

function addIpBlackArgs(ip) {
    var pdata = {
        start_ip: ip,
        end_ip: ip,
    }

    if (pdata['start_ip'].split('.').length < 4 || pdata['end_ip'].split('.').length < 4) {
        layer.msg(pt('起始IP或结束IP格式不正确!'));
        return;
    }

    api.post('add_ip_black', pdata, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
    });
}


//从IP黑名单删除IP段
function removeIpBlack(index) {
    api.post('remove_ip_black', { index: index }, function (data) {
        var rdata = JSON.parse(data.data);
        if (rdata.status) {
            ipBlack(1);
        }
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
    });
}

//IP黑名单
function ipBlack(type) {
    if (type == undefined) {
        create_l = layer.open({
            type: 1,
            title:  pt("管理IP黑名单"),
            area: ['500px', '500px'],
            closeBtn: 1,
            shadeClose: false,
            content: '<div class="tab_list"><div class="tab_block active">' + pt('IPv4黑名单') + '</div><div class="tab_block">' + pt('IPv6黑名单') + '</div></div>\
                <div class="pd15 ipv4_block">\
                    <div style="border-bottom:#ccc 1px solid;margin-bottom:10px;padding-bottom:10px">\
                        <input class="bt-input-text" name="start_ip" type="text" value="" style="width:150px;margin-right:15px;margin-left:5px" placeholder="' + pt('起始IP地址') + '">\
                        <input class="bt-input-text mr5" name="end_ip" type="text" style="width:150px;margin-left:5px;margin-right:20px" placeholder="' + pt('结束IP地址') + '">\
                        <button class="btn btn-success btn-sm va0 pull-right" onclick="addIpBlack();">' + pt('添加') + '</button>\</div>\
                    <div class="divtable">\
                    <div id="ipBlack" style="max-height:300px;overflow:auto;border:#ddd 1px solid">\
                    <table class="table table-hover" style="border:none">\
                        <thead>\
                            <tr>\
                                <th>' + pt('超始IP') + '</th>\
                                <th>' + pt('结束IP') + '</th>\
                                <th style="text-align: right;">' + pt('操作') + '</th>\
                            </tr>\
                        </thead>\
                        <tbody id="ip_black_con" class="gztr"></tbody>\
                    </table>\
                    </div>\
                    <div style="width:100%" class="mt10">\
                        <button class="btn btn-success btn-sm va0 mr5 mt10" onclick="fileInput(\'ip_black\')" >' + pt('导入') + '</button>\
                        <button class="btn btn-success btn-sm va0 mt10" onclick="outputData(\'ip_black\')">' + pt('导出') + '</button>\
                    </div>\
                </div>\
                <ul class="help-info-text c7 ptb10">\
                    <li>' + pt('黑名单中的IP段将被禁止访问,IP白名单中已存在的除外') + '</li>\
                </ul>\
            </div>\
            <div class="pd15 ipv6_block">\
                <div style="border-bottom:#ccc 1px solid;margin-bottom:10px;padding-bottom:10px">\
                    <input class="bt-input-text" name="ipv6_address" type="text" style="width:380px;margin-right:15px;margin-left:5px" placeholder="' + pt('ipv6地址') + '">\
                    <button class="btn btn-success btn-sm va0 btn_add_ipv6" style="margin-left:15px;">' + pt('添加') + '</button>\
                </div>\
                <div class="divtable">\
                    <div id="ipv6_black" style="max-height:300px;overflow:auto;border:#ddd 1px solid">\
                        <table class="table table-hover" style="border:none">\
                            <thead><tr><th>' + pt('IPv6地址') + '</th><th style="text-align: right;">' + pt('操作') + '</th></tr></thead>\
                            <tbody id="ipv6_black_con" class="gztr"></tbody>\
                        </table>\
                    </div>\
                </div>\
                <ul class="help-info-text c7 ptb10">\
                    <li>' + pt('黑名单中的IP段将被禁止访问,IP白名单中已存在的除外') + '</li>\
                </ul>\
            </div>',
            success:function(index,layero){
                $('.tab_list .tab_block').on('click', function(){
                    $(this).addClass('active').siblings().removeClass('active');
                    if($(this).index() === 0){
                        $('.ipv4_block').show().next().hide();
                        getIpv4Address(function(rdata){
                            var tbody = ''
                            for (var i = 0; i < rdata.length; i++) {
                                tbody += '<tr>\
                                        <td>'+ rdata[i][0].join('.') + '</td>\
                                        <td>'+ rdata[i][1].join('.') + '</td>\
                                        <td class="text-right"><a class="btlink" onclick="removeIpBlack('+ i + ')">' + pt('删除') + '</a></td>\
                                    </tr>'
                            }
                            $("#ip_black_con").html(tbody);
                        });
                    }else{
                        $('.ipv4_block').hide().next().show();
                        getIpv6Address(function(res){
                            var tbody = '',rdata = res;
                            for (var i = 0; i < rdata.length; i++) {
                                tbody += '<tr>\
                                    <td>'+ rdata[i] + '</td>\
                                    <td class="text-right"><a class="btlink" onclick="removeIpv6Black(\''+ rdata[i] + '\')">' + pt('删除') + '</a></td>\
                                </tr>'
                            }
                            $("#ipv6_black_con").html(tbody);
                        });
                    }
                });
                $('.btn_add_ipv6').on('click', function(){
                    var ipv6 = $('[name="ipv6_address"]').val();
                    addIpv6Req(ipv6, function(res){
                        layer.msg(wafMsg(res.msg),{icon:res.status?1:2});
                        if(res.status){
                            $('[name="ipv6_address"]').val('');
                            $('.tab_list .tab_block:eq(1)').click();
                        }
                    });
                });
                $('.tab_list .tab_block:eq(0)').click();
            }
        });
        tableFixed("ipBlack");
    } else {
        $('.tab_list .tab_block:eq(0)').click();
    }
}

function wafScreen(){

    api.post('waf_srceen', {}, function(data){
        var rdata = JSON.parse(data.data);

        var end_time = Date.now();
        var cos_time = (end_time/1000) - parseInt(rdata['start_time']);
        var cos_day = parseInt(parseInt(cos_time)/86400);

        var d = new Date();
        var year = d.getFullYear();
        var month = ('0' + (d.getMonth() + 1)).slice(-2);
        var day = ('0' + d.getDate()).slice(-2);
        var today_str = year + '-' + month + '-' + day;
        var today_total = 0;
        if (rdata.today_date === today_str) {
            today_total = rdata.today_total || 0;
        } else if (rdata.today_total !== undefined) {
            // 容错时区微小偏差与服务端权威对账校准值
            today_total = rdata.today_total || 0;
        }
        var total_val = (rdata.total !== undefined) ? rdata.total : 0;
        var rules = rdata.rules || {};

        var css = `<style>
            .waf-dashboard { padding: 0 15px 5px 5px; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; animation: wafFadeIn 0.4s ease; }
            @keyframes wafFadeIn { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }
            
            .waf-top-cards { display: flex; gap: 15px; margin-bottom: 15px; }
            .waf-card-primary, .waf-card-info, .waf-card-warning {
                flex: 1; border-radius: 10px; padding: 15px 20px; color: #fff; text-align: center;
                box-shadow: 0 4px 12px rgba(0,0,0,0.08); position: relative; overflow: hidden;
                transition: transform 0.2s ease;
            }
            .waf-card-primary:hover, .waf-card-info:hover, .waf-card-warning:hover { transform: translateY(-2px); }
            .waf-card-primary { background: linear-gradient(135deg, #10b981 0%, #059669 100%); }
            .waf-card-info { background: linear-gradient(135deg, #3b82f6 0%, #2563eb 100%); }
            .waf-card-warning { background: linear-gradient(135deg, #f97316 0%, #ea580c 100%); }
            .waf-card-title { font-size: 14px; opacity: 0.9; margin-bottom: 5px; font-weight: 500; letter-spacing: 1px; }
            .waf-card-val { font-size: 32px; font-weight: 700; line-height: 1.1; font-family: Arial, sans-serif; }
            
            .waf-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 15px; }
            .waf-stat-box { 
                background: #fff; border: 1px solid #edf2f9; border-radius: 8px; padding: 12px 10px;
                text-align: center; transition: all 0.2s ease; box-shadow: 0 2px 4px rgba(227,233,243,0.4);
                position: relative; overflow: hidden;
            }
            .waf-stat-box::after { content: ''; position: absolute; left: 0; bottom: 0; width: 100%; height: 3px; background: #3b82f6; transform: scaleX(0); transition: transform 0.3s ease; transform-origin: left; }
            .waf-stat-box:hover::after { transform: scaleX(1); }
            .waf-stat-box:hover { transform: translateY(-2px); box-shadow: 0 6px 12px rgba(200,210,230,0.6); border-color: transparent; }
            .waf-stat-name { font-size: 13px; color: #6b7280; margin-bottom: 5px; font-weight: 600; }
            .waf-stat-val { font-size: 22px; color: #111827; font-weight: 700; font-family: Arial, sans-serif; }
            
            .waf-help-list { background: #f0fdf4; border-left: 4px solid #10b981; padding: 12px 20px; border-radius: 6px; color: #374151; list-style-type: none; margin:0; box-shadow: 0 2px 4px rgba(0,0,0,0.02); }
            .waf-help-list li { margin-bottom: 5px; font-size: 13px; position: relative; padding-left: 18px; line-height: 1.5; }
            .waf-help-list li:before { content: '\\2713'; position: absolute; left: 0; color: #10b981; font-weight: bold; font-size: 14px; }
            .waf-help-list li:last-child { margin-bottom: 0; }
        </style>`;

        var con = css + '<div class="waf-dashboard">';
        
        con += '<div class="waf-top-cards">\
            <div class="waf-card-warning">\
                <div class="waf-card-title">' + pt('今日拦截 (次)') + '</div>\
                <div class="waf-card-val">' + today_total + '</div>\
            </div>\
            <div class="waf-card-primary">\
                <div class="waf-card-title">' + pt('总拦截 (次)') + '</div>\
                <div class="waf-card-val">' + total_val + '</div>\
            </div>\
            <div class="waf-card-info">\
                <div class="waf-card-title">' + pt('安全防护 (天)') + '</div>\
                <div class="waf-card-val">' + cos_day + '</div>\
            </div>\
        </div>';

        con += '<div class="waf-grid">\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('POST渗透') + '</div><div class="waf-stat-val">' + (rules.post || 0) + '</div></div>\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('GET渗透') + '</div><div class="waf-stat-val">' + (rules.args || 0) + '</div></div>\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('CC攻击') + '</div><div class="waf-stat-val">' + (rules.cc || 0) + '</div></div>\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('恶意User-Agent') + '</div><div class="waf-stat-val">' + (rules.user_agent || 0) + '</div></div>\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('Cookie渗透') + '</div><div class="waf-stat-val">' + (rules.cookie || 0) + '</div></div>\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('恶意扫描') + '</div><div class="waf-stat-val">' + (rules.scan || 0) + '</div></div>\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('恶意HEAD请求') + '</div><div class="waf-stat-val">' + (rules.method || 0) + '</div></div>\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('URI自定义拦截') + '</div><div class="waf-stat-val">' + (rules.url || 0) + '</div></div>\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('URI保护') + '</div><div class="waf-stat-val">' + (rules.args || 0) + '</div></div>\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('恶意文件上传') + '</div><div class="waf-stat-val">' + (rules.upload_ext || 0) + '</div></div>\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('禁止的扩展名') + '</div><div class="waf-stat-val">' + (rules.path || 0) + '</div></div>\
            <div class="waf-stat-box"><div class="waf-stat-name">' + pt('禁止PHP脚本') + '</div><div class="waf-stat-val">' + (rules.php_path || 0) + '</div></div>\
        </div>';

        con += '<ul class="waf-help-list">\
            <li>' + pt('在此处关闭防火墙后，所有站点将失去保护') + '</li>\
            <li>' + pt('网站防火墙会使nginx有一定的性能损失（&lt;5% 10C静态并发测试结果）') + '</li>\
            <li>' + pt('网站防火墙主要针对网站渗透攻击，暂时不具备系统加固功能') + '</li>\
        </ul></div>';

        $(".soft-man-con").html(con);
    });
}

function wafGloablRefresh(time){
    setTimeout(function(){
        wafGloabl();
    }, time);
}

function wafGloabl(){
    api.post('waf_conf', {}, function(data){
        var rdata = JSON.parse(data.data);

        // 御风F2B防火墙情报联动状态（后端注入的运行时只读字段）
        var f2bInstalled = !!rdata.f2b_installed;
        var banSyncOpen = !!(rdata.ban_sync && rdata.ban_sync.open);
        var banSyncHint = f2bInstalled
            ? ''
            : '<br><span style="color:#d9534f; font-size:12px;">' + pt('未检测到「御风F2B防火墙」插件，请先安装后再开启联动。') + '</span>';

        var con = '<div class="divtable">\
            <table class="table table-hover waftable">\
                <thead><tr><th width="18%">' + pt('名称') + '</th>\
                <th width="44%">' + pt('描述') + '</th>\
                <th width="10%">' + pt('响应') + '</th>\
                <th style="text-align: center;" width="10%">' + pt('状态') + '</th>\
                <th style="text-align: right;">' + pt('操作') + '</th></tr>\
                </thead>\
                <tbody>\
                    <tr>\
                        <td><span style="color:#20a53a;font-weight:bold;">' + pt('联动御风F2B防火墙') + '</span><br><span style="font-size:10px;color:#999;">' + pt('内核层持久封禁') + '</span></td>\
                        <td>' + pt('开启后，本插件识别到的攻击 IP 将同步给「御风F2B防火墙」，在内核层以 iptables 全端口持久封禁，即使 Nginx 重启也不会失效。') + banSyncHint + '</td>\
                        <td style="text-align: center;">--</td>\
                        <td><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="close_ban_sync" type="checkbox" ' + (banSyncOpen ? 'checked' : '') + ' onchange="setBanSync()">\
                            <label class="btswitch-btn" for="close_ban_sync"></label>\
                        </div></td>\
                        <td class="text-right">--</td>\
                    </tr>\
                    <tr><td>' + pt('CC防御') + '</td>\
                        <td>' + pt('防御CC攻击，具体防御参数请到站点配置中调整') + '</td>\
                        <td><a class="btlink" onclick="setRequestCode(\'cc\','+rdata.cc.status+')">'+rdata.cc.status+'</a></td>\
                        <td><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="closecc" type="checkbox" '+(rdata.cc.open ? 'checked' : '')+'>\
                            <label class="btswitch-btn" for="closecc" onclick="setObjOpen(\'cc\')"></label></div>\
                        </td>\
                        <td class="text-right"><a class="btlink" onclick="setCcRule('+rdata.cc.cycle+','+rdata.cc.limit+','+rdata.cc.endtime+',\'undefined\','+rdata.cc.increase+')">' + pt('初始规则') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('恶意容忍度') + '</td>\
                        <td>' + pt('封锁连续恶意请求，请到站点配置中调整容忍阈值') + '</td>\
                        <td><a class="btlink" onclick="setRequestCode(\'cc\','+ rdata.cc.status + ')">' + rdata.cc.status + '</a></td>\
                        <td style="text-align: center;">--</td>\
                        <td class="text-right"><a class="btlink" onclick="setRetry('+ rdata.retry.retry_cycle + ',' + rdata.retry.retry + ',' + rdata.retry.retry_time + ')">' + pt('初始规则') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('强制安全验证') + '</td>\
                        <td>'+pt(rdata.safe_verify.ps)+'</td>\
                        <td>--</td>\
                        <td style="text-align: center;"><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="close_safe_verify" type="checkbox" '+(rdata.safe_verify.open ? 'checked' : '')+'>\
                            <label class="btswitch-btn" for="close_safe_verify" onclick="setObjOpen(\'safe_verify\')"></label></div>\
                        </td>\
                        <td class="text-right"><a class="btlink" onclick="setSafeVerify('+ rdata.safe_verify.auto + ',' + rdata.safe_verify.cpu + ',' + rdata.safe_verify.time + ',\'' + rdata.safe_verify.mode + '\')">' + pt('设置') + '</a> | <a class="btlink" href="javascript:;" onclick="onlineEditFile(0,\''+rdata['reqfile_path']+'/safe_js.html\')">' + pt('响应内容') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('GET-URI过滤') + '</td>\
                        <td>'+ pt(rdata.get.ps) + '</td>\
                        <td><a class="btlink" onclick="setRequestCode(\'get\',' + rdata.get.status + ')">' + rdata.get.status + '</a></td>\
                        <td><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="closeget" type="checkbox" '+ (rdata.get.open ? 'checked' : '') + '>\
                            <label class="btswitch-btn" for="closeget" onclick="setObjOpen(\'get\')"></label>\
                        </div></td>\
                        <td class="text-right"><a class="btlink" onclick="setObjConf(\'url\')">' + pt('规则') + '</a> | <a class="btlink" href="javascript:;" onclick="onlineEditFile(0,\''+rdata['reqfile_path']+'/get.html\')">' + pt('响应内容') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('GET-参数过滤') + '</td><td>'+ pt(rdata.get.ps) + '</td><td><a class="btlink" onclick="setRequestCode(\'get\',' + rdata.get.status + ')">' + rdata.get.status + '</a></td><td><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="closeget" type="checkbox" '+ (rdata.get.open ? 'checked' : '') + '>\
                            <label class="btswitch-btn" for="closeget" onclick="setObjOpen(\'get\')"></label>\
                        </div></td><td class="text-right"><a class="btlink" onclick="setObjConf(\'args\')">' + pt('规则') + '</a> | <a class="btlink" href="javascript:;" onclick="onlineEditFile(0,\''+rdata['reqfile_path']+'/get.html\')">' + pt('响应内容') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('POST过滤') + '</td><td>'+ pt(rdata.post.ps) + '</td><td><a class="btlink" onclick="setRequestCode(\'post\',' + rdata.post.status + ')">' + rdata.post.status + '</a></td><td><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="closepost" type="checkbox" '+ (rdata.post.open ? 'checked' : '') + '>\
                            <label class="btswitch-btn" for="closepost" onclick="setObjOpen(\'post\')"></label>\
                        </div></td><td class="text-right"><a class="btlink" onclick="setObjConf(\'post\')">' + pt('规则') + '</a> | <a class="btlink" href="javascript:;" onclick="onlineEditFile(0,\''+rdata['reqfile_path']+'/post.html\')">' + pt('响应内容') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('User-Agent过滤') + '</td><td>'+ pt(rdata['user-agent'].ps) + '</td><td><a class="btlink" onclick="setRequestCode(\'user-agent\',' + rdata['user-agent'].status + ')">' + rdata['user-agent'].status + '</a></td><td><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="closeua" type="checkbox" '+ (rdata['user-agent'].open ? 'checked' : '') + '>\
                            <label class="btswitch-btn" for="closeua" onclick="setObjOpen(\'user-agent\')"></label>\
                        </div></td><td class="text-right"><a class="btlink" onclick="setObjConf(\'user_agent\')">' + pt('规则') + '</a> | <a class="btlink" href="javascript:;" onclick="onlineEditFile(0,\''+rdata['reqfile_path']+'/user_agent.html\')">' + pt('响应内容') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('Cookie过滤') + '</td><td>'+ pt(rdata.cookie.ps) + '</td><td><a class="btlink" onclick="setRequestCode(\'cookie\',' + rdata.cookie.status + ')">' + rdata.cookie.status + '</a></td><td><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="closecookie" type="checkbox" '+ (rdata.cookie.open ? 'checked' : '') + '>\
                            <label class="btswitch-btn" for="closecookie" onclick="setObjOpen(\'cookie\')"></label>\
                        </div></td><td class="text-right"><a class="btlink" onclick="setObjConf(\'cookie\')">' + pt('规则') + '</a> | <a class="btlink" href="javascript:;" onclick="onlineEditFile(0,\''+rdata['reqfile_path']+'/cookie.html\')">' + pt('响应内容') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('常见扫描器') + '</td><td>'+ pt(rdata.scan.ps) + '</td><td><a class="btlink" onclick="setRequestCode(\'scan\',' + rdata.scan.status + ')">' + rdata.scan.status + '</a></td><td><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="closescan" type="checkbox" '+ (rdata.scan.open ? 'checked' : '') + '>\
                            <label class="btswitch-btn" for="closescan" onclick="setObjOpen(\'scan\')"></label>\
                        </div></td><td class="text-right"><a class="btlink" onclick="scanRule()">' + pt('设置') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td><span style="color:#ff5722; font-weight:bold;">' + pt('蜜罐') + '</span><br><span style="font-size:10px;color:#999;">' + pt('强检测') + '</span></td><td>'+ pt(rdata.honeypot ? rdata.honeypot.ps : '自动蜜罐防护，拦截自动扫描器和嗅探脚本') + '</td><td><a class="btlink" onclick="setRequestCode(\'honeypot\',' + (rdata.honeypot ? rdata.honeypot.status : 444) + ')">' + (rdata.honeypot ? rdata.honeypot.status : 444) + '</a></td><td><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="closehoneypot" type="checkbox" '+ ((rdata.honeypot && rdata.honeypot.open) ? 'checked' : '') + '>\
                            <label class="btswitch-btn" for="closehoneypot" onclick="setObjOpen(\'honeypot\')"></label>\
                        </div></td><td class="text-right"><a class="btlink" onclick="setHoneypotDialog()">' + pt('设置') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td><span style="color:#20a53a; font-weight:bold;">' + pt('智能蜘蛛白名单') + '</span><br><span style="font-size:10px;color:#999;">' + pt('引擎加速/防伪造') + '</span></td><td>' + pt('对主流搜索引擎爬虫放行免检（穿透CC/拦截），并提供伪造蜘蛛校验与降级模式') + '</td><td><a class="btlink" onclick="setRequestCode(\'spider\',' + ((rdata.spider && rdata.spider.status) ? rdata.spider.status : 444) + ')">' + ((rdata.spider && rdata.spider.status) ? rdata.spider.status : 444) + '</a></td><td><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="closespider" type="checkbox" '+ ((rdata.spider && rdata.spider.open) ? 'checked' : '') + '>\
                            <label class="btswitch-btn" for="closespider" onclick="setObjOpen(\'spider\')"></label>\
                        </div></td><td class="text-right"><a class="btlink" onclick="setSpiderDialog()">' + pt('设置') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td style="color:#fc6d26;font-weight:bold;">' + pt('CDN增强检测') + '</td><td>' + pt('未开启时，站点开启CDN将会放行部分包含X-Forwarded-For的IP') + '</td><td style="text-align: center;">--</td><td><div class="ssh-item">\
                            <input class="btswitch btswitch-ios" id="closecdn_enhanced" type="checkbox" '+ (rdata.cdn_enhanced && rdata.cdn_enhanced.open ? 'checked' : '') + '>\
                            <label class="btswitch-btn" for="closecdn_enhanced" onclick="setObjOpen(\'cdn_enhanced\')"></label>\
                        </div></td><td class="text-right"><a class="btlink" onclick="cdnEnhancedRule()">' + pt('设置') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('URL白名单') + '</td><td>' + pt('所有规则对URL白名单无效') + '</td><td style="text-align: center;">--</td>\
                        <td style="text-align: center;">--</td>\
                        <td class="text-right"><a class="btlink" onclick="urlWhite()">' + pt('设置') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('IP白名单') + '</td><td>' + pt('所有规则对IP白名单无效') + '</td><td style="text-align: center;">--</td>\
                        <td style="text-align: center;">--</td>\
                        <td class="text-right"><a class="btlink" onclick="ipWhite()">' + pt('设置') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('IP黑名单') + '</td><td>' + pt('禁止访问的IP') + '</td><td><a class="btlink" onclick="setRequestCode(\'cc\','+ rdata.cc.status + ')">' + rdata.cc.status + '</a></td>\
                        <td style="text-align: center;">--</td>\
                        <td class="text-right"><a class="btlink" onclick="ipBlack()">' + pt('设置') + '</a></td>\
                    </tr>\
                    <tr>\
                        <td>' + pt('其它') + '</td><td>'+ pt(rdata.other.ps) + '</td><td>--</td>\
                        <td style="text-align: center;">--</td>\
                        <td class="text-right"><a class="btlink" href="javascript:;" onclick="onlineEditFile(0,\''+rdata['reqfile_path']+'/other.html\')">' + pt('响应内容') + '</a></td>\
                    </tr>\
                </tbody>\
            </table>\
            </div>';


        con += '<div style="width:645px;margin-top:10px;"><ul class="help-info-text c7">\
            <li>' + pt('继承: 全局设置将在站点配置中自动继承为默认值') + '</li>\
            <li>' + pt('优先级: IP白名单>IP黑名单>URL白名单>URL黑名单>CC防御>User-Agent>URI过滤>URL参数>Cookie>POST') + '</li>\
            <li>' + pt('职责边界：应用层（CC / 扫描 / 注入 / 地区限制）由本插件负责，内核层全端口持久封禁交给「御风F2B防火墙」，无需在两处重复配置。') + '</li>\
            </ul></div>';
        $(".soft-man-con").html(con);
    });
}

// 开启 / 关闭「联动御风F2B防火墙持久封禁」
//
// 【重要】本函数必须挂在 input 的 onchange 上，不能挂在 label 的 onclick 上。
// 浏览器对 <label for=...> 的处理顺序是：先派发 label 自身的 click 事件（此时
// 处理器同步执行），再执行「转发给关联控件」的默认动作去翻转 checkbox。
// 因此写在 label onclick 里读 $().is(':checked') 只会拿到「点击前」的旧值，
// 表现为：开关视觉上拨动了，提交的却永远是旧状态 → 用户怎么点都开不了联动。
// 实测证据见 test/tmp_banner_preview/bansync_switch_bug.html。
function setBanSync() {
    var wantOpen = $('#close_ban_sync').is(':checked');
    // 用户取消 / 点右上角关闭时，把开关恢复成操作前的状态，
    // 避免「视觉已切换、配置未变」的两侧不一致
    var revert = function () { $('#close_ban_sync').prop('checked', !wantOpen); };
    var msg = wantOpen
        ? pt('确定要开启与「御风F2B防火墙」的联动吗？开启后本插件识别到的攻击 IP 将在内核层被持久封禁。')
        : pt('确定要关闭与「御风F2B防火墙」的联动吗？关闭后内核层将不再同步封禁新的攻击 IP（已封禁的 IP 需到 F2B 侧手动解除）。');

    layer.confirm(msg, {title: pt('提示'), icon: 3, cancel: revert}, function(index) {
        layer.close(index);
        var loadT = layer.msg(pt('正在设置...'), {icon: 16, time: 0, shade: 0.3});
        api.post('set_ban_sync', {open: wantOpen ? '1' : '0'}, function(res_raw) {
            layer.close(loadT);
            var res = JSON.parse(res_raw.data);
            layer.msg(wafMsg(res.msg), {icon: res.status ? 1 : 2});
            // 失败时也要把开关拨回去，不能让界面显示成已生效
            if (!res.status) { revert(); return; }
            wafGloabl();
        });
    }, revert);
}

//返回css
function back_css(v) {
    if (v > 0) {
        return 'tipsval'
    }
    else {
        return 'tipsval tipsvalnull'
    }
}

function html_encode(value) {
    return $('<div></div>').html(value).text();
}

function html_decode(value) {
    return $('<div></div>').text(value).html();
}

//添加站点过滤规则
function addSiteRule(siteName, ruleName) {
    var pdata = {
        ruleValue: $("input[name='site_rule_value']").val(),
        siteName: siteName,
        ruleName: ruleName
    }

    if (pdata['ruleValue'] == '') {
        layer.msg(pt('过滤规则不能为空'));
        $("input[name='site_rule_value']").focus();
        return;
    }

    api.post('add_site_rule', pdata, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if (rdata.status) {
            setTimeout(function(){
                siteRuleAdmin(siteName, ruleName, 1);
            },1000);
        }
    });
}

//删除站点过滤规则
function removeSiteRule(siteName, ruleName, index) {
    var pdata = {
        index: index,
        siteName: siteName,
        ruleName: ruleName
    }

    api.post('remove_site_rule', pdata, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if (rdata.status) {
            if (ruleName == 'url_tell') {
                site_url_tell(siteName, 1);
                return;
            }

            if (ruleName == 'url_rule') {
                site_url_rule(siteName, 1);
                return;
            }

            setTimeout(function(){
                siteRuleAdmin(siteName, ruleName, 1);
            },1000);
        }
    });
}

//网站规则管理
function siteRuleAdmin(siteName, ruleName, type) {
    var placeho = '';
    var ps = '';
    var title = '';
    switch (ruleName) {
        case 'disable_php_path':
            placeho = pt('URI地址,支持正则表达式');
            ps = '<li>' + pt('此处请不要包含URI参数,一般针对目录URL,示例：/admin') + '</li>'
            title='' + pt('禁止运行PHP的URL地址') + ''
            break;
        case 'disable_path':
            placeho = pt('URI地址,支持正则表达式');
            ps = '<li>' + pt('此处请不要包含URI参数,一般针对目录URL,示例：/admin') + '</li>'
            title='' + pt('禁止访问的URL地址') + ''
            break;
        case 'disable_ext':
            placeho = pt('扩展名，不包含点(.)，示例：sql');
            ps = '<li>' + pt('直接填要被禁止访问的扩展名，如我希望禁止访问*.sql文件：sql') + '</li>'
            title='' + pt('禁止访问的扩展名') + ''
            break;
        case 'disable_upload_ext':
            placeho = pt('扩展名，不包含点(.)，示例：sql');
            ps = '<li>' + pt('直接填要被禁止访问的扩展名，如我希望禁止上传*.php文件：php') + '</li>'
            title='' + pt('禁止上传的文件类型') + ''
            break;
    }
    if (type == undefined) {
        create_l = layer.open({
            type: 1,
            title:  pt("管理网站过滤规则【") + title + "】",
            area: ['500px', '500px'],
            closeBtn: 1,
            shadeClose: false,
            content: '<div class="pd15">\
                <div style="border-bottom:#ccc 1px solid;margin-bottom:10px;padding-bottom:10px">\
                    <input class="bt-input-text" name="site_rule_value" type="text" value="" style="width:400px;margin-right:15px;margin-left:5px" placeholder="'+ placeho + '">\
                    <button class="btn btn-success btn-sm va0 pull-right" onclick="addSiteRule(\''+ siteName + '\',\'' + ruleName + '\');">' + pt('添加') + '</button>\</div>\
                <div class="divtable">\
                <div id="siteRuleAdmin" class="siteRuleAdmin" style="max-height:273px;overflow:auto;border:#ddd 1px solid">\
                <table class="table table-hover" style="border:none">\
                    <thead>\
                        <tr>\
                            <th>' + pt('规则') + '</th>\
                            <th style="text-align: right;">' + pt('操作') + '</th>\
                        </tr>\
                    </thead>\
                    <tbody id="site_rule_admin_con" class="gztr"></tbody>\
                </table>\
                </div>\
            </div>\
            <ul class="help-info-text c7 ptb10">\
                <li>' + pt('除正则表达式语句外规则值对大小写不敏感,建议统一使用小写') + '</li>'+ ps + '\
            </ul></div>'
        });
        tableFixed("siteRuleAdmin");
    }

    api.post('get_site_rule', { siteName: siteName, ruleName: ruleName }, function(data){
        var tmp = JSON.parse(data.data);
        var rdata = JSON.parse(tmp.data);
        var tbody = ''
        for (var i = 0; i < rdata.length; i++) {
            tbody += '<tr>\
                    <td>'+ rdata[i] + '</td>\
                    <td class="text-right"><a class="btlink" onclick="removeSiteRule(\''+ siteName + '\',\'' + ruleName + '\',' + i + ')">' + pt('删除') + '</a></td>\
                </tr>'
        }
        $("#site_rule_admin_con").html(tbody);
    });
}

//CDN-Header配置
function cdnHeader(siteName, type) {
    if (type == undefined) {
        create_l = layer.open({
            type: 1,
            title:  pt("管理网站【") + siteName + "】CDN-Headers",
            area: ['500px', '500px'],
            closeBtn: 1,
            shadeClose: false,
            content: '<div class="pd15">\
                <div style="border-bottom:#ccc 1px solid;margin-bottom:10px;padding-bottom:10px">\
                    <input class="bt-input-text" name="cdn_header_key" type="text" value="" style="width:400px;margin-right:15px;margin-left:5px" placeholder="' + pt('header名称') + '">\
                    <button class="btn btn-success btn-sm va0 pull-right" onclick="addCdnHeader(\''+ siteName + '\');">' + pt('添加') + '</button>\</div>\
                <div class="divtable">\
                <div id="cdnHeader" style="max-height:300px;overflow:auto;border:#ddd 1px solid">\
                <table class="table table-hover" style="border:none">\
                    <thead>\
                        <tr>\
                            <th>header</th>\
                            <th style="text-align: right;">' + pt('操作') + '</th>\
                        </tr>\
                    </thead>\
                    <tbody id="cdn_header_con" class="gztr"></tbody>\
                </table>\
            </div>\
            </div>\
            <ul class="help-info-text c7 ptb10">\
                <li>' + pt('防火墙将尝试在以上header中获取客户IP') + '</li>\
            </ul></div>'
        });
        tableFixed("cdnHeader");
    }

    api.post('get_site_config_byname', { siteName: siteName }, function(data){
        var tmp = JSON.parse(data.data);
        var t1 = tmp.data;
        var rdata = t1['cdn_header'];
        var tbody = ''
        for (var i = 0; i < rdata.length; i++) {
            tbody += '<tr>\
                    <td>'+ rdata[i] + '</td>\
                    <td class="text-right"><a class="btlink" onclick="removeCdnHeader(\''+ siteName + '\',\'' + rdata[i] + '\')">' + pt('删除') + '</a></td>\
                </tr>'
        }
        $("#cdn_header_con").html(tbody);
    });
}

//添加CDN-Header
function addCdnHeader(siteName) {
    var pdata = {
        cdn_header: $("input[name='cdn_header_key']").val(),
        siteName: siteName
    }

    if (pdata['cdn_header'] == '') {
        layer.msg(pt('header不能为空'));
        $("input[name='cdn_header_key']").focus();
        return;
    }

    api.post('add_site_cdn_header', pdata, function(data){
        var rdata = JSON.parse(data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if (rdata.status) {
            setTimeout(function(){
                cdnHeader(siteName, 1);
            },1000);
        }
    });
}

 //删除CDN-Header
function removeCdnHeader(siteName, cdn_header_key) {
    api.post('remove_site_cdn_header', { siteName: siteName, cdn_header: cdn_header_key }, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if (rdata.status) {
            setTimeout(function(){
                cdnHeader(siteName, 1);
            },1000);
        }
    });
}

//设置网站防御功能
// element：被点击的元素（label 开关或普通 checkbox）
// refresh：成功后刷新方式，'detail' = 刷新站点详情弹窗，'list' = 刷新站点列表
// 开关的「忙」状态：立即回到旧态 + 转圈，后端确认后才显示新态，防止重复点击
function setSwitchBusy(el, busy) {
    if (!el) return;
    var wrap = el.parentNode;
    if (busy) {
        el.setAttribute('data-waf-busy', '1');
        el.style.opacity = '0.35';
        el.style.pointerEvents = 'none';
        if (el.tagName === 'INPUT') el.disabled = true;
        if (wrap && !wrap.querySelector('[data-waf-busy-icon]')) {
            var sp = document.createElement('span');
            sp.className = 'waf-busy-icon';
            sp.setAttribute('data-waf-busy-icon', '1');
            wrap.insertBefore(sp, el.nextSibling);
        }
    } else {
        el.removeAttribute('data-waf-busy');
        el.style.opacity = '';
        el.style.pointerEvents = '';
        if (el.tagName === 'INPUT') el.disabled = false;
        if (wrap) {
            var icons = wrap.querySelectorAll('[data-waf-busy-icon]');
            for (var i = 0; i < icons.length; i++) {
                if (icons[i].parentNode) icons[i].parentNode.removeChild(icons[i]);
            }
        }
    }
}

function setSiteObjState(siteName, obj, element, refresh) {
    if (!element && typeof event !== 'undefined') element = event.currentTarget;

    // 站点详情/列表里的开关是 <input class="btswitch"> + <label>，而 .btswitch 在
    // 样式里是 display:none —— 真正能点的只有 label。历史实现在 label 的 onclick 里
    // 读取关联 input 的 checked，此刻浏览器尚未翻转（display:none 的控件在部分浏览器
    // 里根本不会翻转）→ 读到的是旧值，于是“关闭”请求实际写回了“开启”，
    // 站点总开关永远关不掉。这里统一按「当前已渲染状态取反」计算目标状态。
    var box = null;
    var target = null;
    var visual = null;
    if (element && element.tagName === 'LABEL') {
        // 用相邻节点而不是 id/element.control 查找：详情弹窗里的 id（closecc、closeget…）
        // 与全局配置页重名，按 id 查找可能命中另一个页面的 input。
        box = element.previousElementSibling;
        if (!box || typeof box.checked !== 'boolean') {
            box = element.control || null;
        }
        if (box) target = !box.checked;
        visual = element;
    } else if (element && typeof element.checked === 'boolean') {
        // 普通复选框：click 事件触发时 checked 已经是新状态
        box = element;
        target = element.checked;
        visual = element;
    }

    if (target === null) {
        layer.msg(pt('无法读取开关状态，请刷新页面后重试'), { icon: 2 });
        return;
    }
    // 已有请求在飞：忽略重复点击
    if (visual && visual.getAttribute('data-waf-busy') === '1') return;

    // 先把界面恢复到「旧态」并转圈，等后端真正返回后再显示目标状态
    if (box) box.checked = !target;
    setSwitchBusy(visual, true);

    api.post('set_site_obj_open', { siteName: siteName, obj: obj, open: target ? 1 : 0 }, function(data){
        var rdata;
        try { rdata = JSON.parse(data.data); } catch (e) { rdata = {status: false, msg: '返回数据格式错误'}; }
        setSwitchBusy(visual, false);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if (!rdata.status) {
            // 失败：保持旧态（不回显用户刚点的状态）
            if (box) box.checked = !target;
            return;
        }
        if (box) box.checked = target;
        setTimeout(function(){
            if (typeof refresh === 'function') {
                refresh();
            } else if (refresh === 'list') {
                wafSite();
            } else if (refresh === 'detail') {
                if ($('#s_w_c').length) siteWafConfig(siteName, 1);
            }
        }, 800);
    });
}


// 站点级逐条规则：该规则在「当前站点」是否启用。
// rule_state[规则组][下标] = 0 表示该站点跳过这条规则（全局规则本身仍启用）。
function siteRuleOn(ruleName, i) {
    var rs = nginx_config && nginx_config.rule_state;
    if (!rs || !rs[ruleName]) return true;
    var g = rs[ruleName];
    var v = g[i];
    if (v === undefined) v = g[String(i)];
    if (v === undefined || v === null) return true;
    return !(v === 0 || v === '0' || v === false || v === 'false');
}

function renderSiteObjConf(siteName, ruleName) {
    getRuleByName(ruleName, function(data){
        var tmp = JSON.parse(data.data);
        var rdata = JSON.parse(tmp.data);
        var tbody = '';
        for (var i = 0; i < rdata.length; i++) {
            if (rdata[i][0] == -1) continue;
            var ctrl = '--';
            if (rdata[i][0]) {
                ctrl = '<div class="pull-right"><input class="btswitch btswitch-ios" id="close_' + i + '" type="checkbox" ' + (siteRuleOn(ruleName, i) ? 'checked' : '') + '>\
                        <label class="btswitch-btn" for="close_' + i + '" style="width:2em;height:1.2em;margin-bottom: 0" onclick="set_site_rule_state(\'' + siteName + '\',\'' + ruleName + '\',' + i + ',this)"></label></div>';
            }
            tbody += '<tr>\
                    <td>'+ escapeHTML(rdata[i][1]) + '</td>\
                    <td>'+ escapeHTML(rdata[i][2]) + '</td>\
                    <td style="text-align: right;">'+ ctrl + '</td>\
                </tr>';
        }
        $("#set_site_obj_conf_con").html(tbody);
    });
}

function setSiteObjConf(siteName, ruleName, type) {
    if (type == undefined) {
        create_l = layer.open({ 
            type: 1,
            title:  pt("编辑网站【") + siteName + pt("】规则【") + ruleName + "】",
            area: ['700px', '530px'],
            closeBtn: 1,
            shadeClose: false,
            content: '<div class="pd15">\
                <div class="divtable">\
                <div id="SetSiteObjConf" class="table_head_fix" style="max-height:375px;overflow:auto;border:#ddd 1px solid">\
                <table class="table table-hover" style="border:none">\
                    <thead>\
                        <tr>\
                            <th width="450">' + pt('规则') + '</th>\
                            <th>' + pt('说明') + '</th>\
                            <th style="text-align: right;">' + pt('状态') + '</th>\
                        </tr>\
                    </thead>\
                    <tbody id="set_site_obj_conf_con" class="gztr"></tbody>\
                </table>\
                </div>\
            </div>\
            <ul class="help-info-text c7 ptb10">\
                <li>' + pt('此处继承全局设置中已启用的规则') + '</li>\
                <li>' + pt('此处的设置仅对当前站点有效') + '</li>\
            </ul></div>'
        });
        tableFixed("SetSiteObjConf");
    }

    renderSiteObjConf(siteName, ruleName);
}

// 站点级逐条规则开关（历史遗留的 undefined 死链接，现在真正落到后端 + Lua 引擎）
function set_site_rule_state(siteName, ruleName, index, element) {
    var box = null;
    var target = null;
    var visual = null;
    if (element && element.tagName === 'LABEL') {
        // label 点击时相邻 input 可能尚未翻转，按「当前渲染状态取反」计算目标值
        box = element.previousElementSibling;
        if (!box || typeof box.checked !== 'boolean') box = document.getElementById('close_' + index);
        if (box) target = !box.checked;
        visual = element;
    } else {
        box = document.getElementById('close_' + index);
        if (box) target = box.checked;
        visual = box;
    }

    if (target === null) {
        layer.msg(pt('无法读取开关状态，请刷新页面后重试'), { icon: 2 });
        return;
    }
    if (visual && visual.getAttribute('data-waf-busy') === '1') return;

    // 先回到旧态 + 转圈，后端确认后再显示新态
    if (box) box.checked = !target;
    setSwitchBusy(visual, true);

    api.post('set_site_rule_state', { siteName: siteName, ruleName: ruleName, index: index, open: target ? 1 : 0 }, function(data){
        var rdata;
        try { rdata = JSON.parse(data.data); } catch (e) { rdata = {status: false, msg: '返回数据格式错误'}; }
        setSwitchBusy(visual, false);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
        if (!rdata.status) {
            if (box) box.checked = !target;
            return;
        }
        if (box) box.checked = target;
        // 同步本地缓存，避免重开弹窗时状态回滚
        if (nginx_config) {
            nginx_config.rule_state = nginx_config.rule_state || {};
            var g = nginx_config.rule_state[ruleName] || (nginx_config.rule_state[ruleName] = {});
            if (target) { delete g[index]; delete g[String(index)]; }
            else { g[String(index)] = 0; }
        }
    });
}

//网站设置
function siteWafConfig(siteName, type) {
    if (type == undefined) {
        create_2 = layer.open({
            type: 1,
            title:  pt("网站配置【") + siteName + "】",
            area: ['700px', '500px'],
            closeBtn: 1,
            shadeClose: false,
            content: '<div id="s_w_c"></div>'
        });
    }

    api.post('get_site_config_byname', { siteName: siteName }, function(data){
        var tmp = JSON.parse(data.data);
        var rdata = tmp.data;
        nginx_config = rdata;
        var con = '<div class="pd15">\
                <div class="lib-con-title" style="display: flex; align-items: center; height: 32px; border-bottom: #ccc 1px solid; margin-bottom: 10px; padding-bottom: 5px;">\
                    <span style="font-weight: bold; margin-right: 10px; line-height: 20px; float: none;">' + pt('网站防火墙开关') + '</span>\
                    <div class="ssh-item" style="margin-top: 0; padding: 0; margin-right: 30px; display: inline-block; vertical-align: middle;">\
                        <input class="btswitch btswitch-ios" id="swconf_open" type="checkbox" '+ (rdata.open ? 'checked' : '') + '>\
                        <label class="btswitch-btn" for="swconf_open" onclick="setSiteObjState(\''+ siteName + '\',\'open\',this,\'detail\')" style="width:2.4em;height:1.4em;margin-bottom: 0"></label>\
                    </div>\
                    <span style="font-weight: bold; margin-right: 10px; line-height: 20px; float: none;">' + pt('Curl保护') + '</span>\
                    <div class="ssh-item" style="margin-top: 0; padding: 0; display: inline-block; vertical-align: middle;">\
                        <input class="btswitch btswitch-ios" id="swconf_curl_protection" type="checkbox" '+ (rdata.curl_protection ? 'checked' : '') + '>\
                        <label class="btswitch-btn" for="swconf_curl_protection" onclick="setSiteObjState(\''+ siteName + '\',\'curl_protection\',this,\'detail\')" style="width:2.4em;height:1.4em;margin-bottom: 0"></label>\
                    </div>\
                </div>\
                <div class="lib-con">\
                    <div class="divtable">\
                        <table class="table table-hover waftable">\
                            <thead>\
                                <tr>\
                                    <th>' + pt('名称') + '</th>\
                                    <th>' + pt('描述') + '</th>\
                                    <th width="80">' + pt('状态') + '</th>\
                                    <th style="text-align: right;">' + pt('操作') + '</th>\
                                </tr>\
                            </thead>\
                            <tbody>\
                                <tr>\
                                    <td>' + pt('CC防御') + '</td>\
                                    <td><font style="color:red;">'+ rdata.cc.cycle + '</font> ' + pt('秒内,请求同一URI累计超过') + ' <font style="color:red;">' + rdata.cc.limit + '</font> ' + pt('次,封锁IP') + ' <font style="color:red;">' + rdata.cc.endtime + '</font> ' + pt('秒') + '</td>\
                                    <td>\
                                        <div class="ssh-item" style="margin-left:0">\
                                            <input class="btswitch btswitch-ios" id="swconf_cc" type="checkbox" '+ (rdata.cc.open ? 'checked' : '') + '>\
                                            <label class="btswitch-btn" for="swconf_cc" onclick="setSiteObjState(\''+ siteName + '\',\'cc\',this,\'detail\')"></label>\
                                        </div>\
                                    </td>\
                                    <td class="text-right"><a class="btlink" onclick="setCcRule('+ rdata.cc.cycle + ',' + rdata.cc.limit + ',' + rdata.cc.endtime + ',\'' + siteName + '\',' + rdata.cc.increase + ')">' + pt('设置') + '</a></td>\
                                </tr>\
                                <tr>\
                                    <td>' + pt('恶意容忍设置') + '</td>\
                                    <td><font style="color:red;">'+ rdata.retry.retry_cycle + '</font> ' + pt('秒内,累计超过') + ' <font style="color:red;">' + rdata.retry.retry + '</font> ' + pt('次恶意请求,封锁IP') + ' <font style="color:red;">' + rdata.retry.retry_time + '</font> ' + pt('秒') + '</td>\
                                    <td style="text-align: left;">&nbsp;&nbsp;--</td>\
                                    <td class="text-right"><a class="btlink" onclick="setRetry('+ rdata.retry.retry_cycle + ',' + rdata.retry.retry + ',' + rdata.retry.retry_time + ',\'' + siteName + '\')">' + pt('设置') + '</a></td>\
                                </tr>\
                                <tr>\
                                    <td>' + pt('GET-URI过滤') + '</td>\
                                    <td>'+ pt(rdata.get.ps) + '</td>\
                                    <td>\
                                        <div class="ssh-item" style="margin-left:0">\
                                            <input class="btswitch btswitch-ios" id="swconf_get" type="checkbox" '+ ((rdata.get === true || rdata.get.open) ? 'checked' : '') + '>\
                                            <label class="btswitch-btn" for="swconf_get" onclick="setSiteObjState(\''+ siteName + '\',\'get\',this,\'detail\')"></label>\
                                        </div>\
                                    </td>\
                                    <td class="text-right"><a class="btlink" onclick="setSiteObjConf(\''+ siteName + '\',\'url\')">' + pt('规则') + '</a></td>\
                                </tr>\
                                <td>' + pt('GET-参数过滤') + '</td>\
                                    <td>'+ pt(rdata.get.ps) + '</td>\
                                    <td>\
                                        <div class="ssh-item" style="margin-left:0">\
                                            <input class="btswitch btswitch-ios" id="swconf_args" type="checkbox" '+ ((rdata.get === true || rdata.get.open) ? 'checked' : '') + '>\
                                            <label class="btswitch-btn" for="swconf_args" onclick="setSiteObjState(\''+ siteName + '\',\'get\',this,\'detail\')"></label>\
                                        </div>\
                                    </td>\
                                    <td class="text-right"><a class="btlink" onclick="setSiteObjConf(\''+ siteName + '\',\'args\')">' + pt('规则') + '</a></td>\
                                </tr>\
                                <tr>\
                                    <td>' + pt('POST过滤') + '</td>\
                                    <td>'+ pt(rdata.post.ps) + '</td>\
                                    <td>\
                                        <div class="ssh-item" style="margin-left:0">\
                                            <input class="btswitch btswitch-ios" id="swconf_post" type="checkbox" '+ ((rdata.post === true || rdata.post.open) ? 'checked' : '') + '>\
                                            <label class="btswitch-btn" for="swconf_post" onclick="setSiteObjState(\''+ siteName + '\',\'post\',this,\'detail\')"></label>\
                                        </div>\
                                    </td>\
                                    <td class="text-right"><a class="btlink" onclick="setSiteObjConf(\''+ siteName + '\',\'post\')">' + pt('规则') + '</a></td>\
                                </tr>\
                                <tr>\
                                    <td>' + pt('User-Agent过滤') + '</td>\
                                    <td>'+ pt(rdata['user-agent'].ps) + '</td>\
                                    <td>\
                                        <div class="ssh-item" style="margin-left:0">\
                                            <input class="btswitch btswitch-ios" id="swconf_ua" type="checkbox" '+ ((rdata['user-agent'] === true || rdata['user-agent'].open) ? 'checked' : '') + '>\
                                            <label class="btswitch-btn" for="swconf_ua" onclick="setSiteObjState(\''+ siteName + '\',\'user-agent\',this,\'detail\')"></label>\
                                        </div>\
                                    </td>\
                                    <td class="text-right"><a class="btlink" onclick="setSiteObjConf(\''+ siteName + '\',\'user_agent\')">' + pt('规则') + '</a></td>\
                                </tr>\
                                 <tr>\
                                    <td>' + pt('Cookie过滤') + '</td>\
                                    <td>'+ pt(rdata.cookie.ps) + '</td>\
                                    <td>\
                                    <div class="ssh-item" style="margin-left:0">\
                                        <input class="btswitch btswitch-ios" id="swconf_cookie" type="checkbox" '+ ((rdata.cookie === true || rdata.cookie.open) ? 'checked' : '') + '>\
                                        <label class="btswitch-btn" for="swconf_cookie" onclick="setSiteObjState(\''+ siteName + '\',\'cookie\',this,\'detail\')"></label>\
                                    </div>\
                                    </td>\
                                    <td class="text-right"><a class="btlink" onclick="setSiteObjConf(\''+ siteName + '\',\'cookie\')">' + pt('规则') + '</a></td>\
                                </tr>\
                                <tr>\
                                    <td>' + pt('常见扫描器') + '</td><td>'+ rdata.scan.ps + '</td>\
                                    <td>\
                                        <div class="ssh-item" style="margin-left:0">\
                                            <input class="btswitch btswitch-ios" id="swconf_scan" type="checkbox" '+ ((rdata.scan === true || rdata.scan.open) ? 'checked' : '') + '>\
                                            <label class="btswitch-btn" for="swconf_scan" onclick="setSiteObjState(\''+ siteName + '\',\'scan\',this,\'detail\')"></label>\
                                        </div>\
                                    </td>\
                                    <td class="text-right"><a class="btlink" onclick="scanRule()">' + pt('设置') + '</a></td>\
                                </tr>\
                                <tr>\
                                    <td>' + pt('使用CDN') + '</td>\
                                    <td>' + pt('该站点使用了CDN,启用后方可正确获取客户IP') + '</td>\
                                    <td>\
                                        <div class="ssh-item" style="margin-left:0">\
                                            <input class="btswitch btswitch-ios" id="swconf_cdn" type="checkbox" '+ (rdata.cdn ? 'checked' : '') + '>\
                                            <label class="btswitch-btn" for="swconf_cdn" onclick="setSiteObjState(\''+ siteName + '\',\'cdn\',this,\'detail\')"></label>\
                                        </div>\
                                    </td>\
                                    <td class="text-right"><a class="btlink" onclick="cdnHeader(\''+ siteName + '\')">' + pt('设置') + '</a></td>\
                                </tr>\
                                <tr>\
                                    <td>' + pt('禁止扩展名') + '</td>\
                                    <td>' + pt('禁止访问指定扩展名') + '</td>\
                                    <td style="text-align: left;">&nbsp;&nbsp;--</td>\
                                    <td class="text-right"><a class="btlink" onclick="siteRuleAdmin(\''+ siteName + '\',\'disable_ext\')">' + pt('设置') + '</a></td>\
                                </tr>\
                                <tr>\
                                    <td>' + pt('禁止上传的文件类型') + '</td>\
                                    <td>' + pt('禁止上传指定的文件类型') + '</td>\
                                    <td style="text-align: left;">&nbsp;&nbsp;--</td>\
                                    <td class="text-right"><a class="btlink" onclick="siteRuleAdmin(\''+ siteName + '\',\'disable_upload_ext\')">' + pt('设置') + '</a></td>\
                                </tr>\
                            </tbody>\
                        </table>\
                    </div>\
                </div>\
                <ul class="help-info-text c7">\
                    <li>' + pt('注意: 此处大部分配置,仅对当前站点有效!') + '</li>\
                </ul>\
            </div>';
        $("#s_w_c").html(con);
    });
}



function wafSelfCheckRender(data) {
    var d = data || {};
    var eng = d.engine || {};
    var site = d.site_config || {};
    var ng = d.nginx || {};
    function tag(ok) {
        return ok ? '<span style="color:#2d8a39">' + pt('正常') + '</span>'
                  : '<span style="color:#d9534f">' + pt('异常') + '</span>';
    }
    var sites = d.sites || {};
    var driftNames = (sites.missing || []).concat(sites.extra || []);
    var rows = '';
    rows += '<tr><td>' + pt('运行引擎') + '</td><td>' + escapeHTML(eng.source || '-') + '</td><td>' + escapeHTML(eng.runtime || pt('未找到')) + '</td><td>' + tag(eng.ok) + '</td></tr>';
    rows += '<tr><td>' + pt('站点配置对比') + '</td><td>' + pt('已同步') + '</td><td>' + (site.ok ? pt('已同步') : pt('不一致')) + '</td><td>' + tag(site.ok) + '</td></tr>';
    rows += '<tr><td>' + pt('站点列表') + '</td><td colspan="2">' + (sites.ok ? pt('已同步') : pt('不一致') + (driftNames.length ? ': ' + escapeHTML(driftNames.join(', ')) : '')) + '</td><td>' + tag(sites.ok) + '</td></tr>';
    rows += '<tr><td>Nginx</td><td colspan="2">' + escapeHTML(ng.msg || (ng.ok ? pt('正常') : pt('异常'))) + '</td><td>' + tag(ng.ok) + '</td></tr>';
    var html = '<div class="pd15">\
            <div class="divtable">\
            <table class="table table-hover">\
                <thead><tr><th>' + pt('项目') + '</th><th>' + pt('引擎版本') + '</th><th>' + pt('运行版本') + '</th><th>' + pt('状态') + '</th></tr></thead>\
                <tbody>' + rows + '</tbody>\
            </table>\
            </div>\
            <ul class="help-info-text c7 ptb10">\
                <li>' + pt('站点配置与运行 Lua 不一致时，引擎可能仍在按旧配置拦截，请点一键修复') + '</li>\
            </ul>\
            <div class="text-right ptb10">\
                <button class="btn btn-default btn-sm mr10" onclick="wafSelfCheckDialog()">' + pt('重新检测') + '</button>\
                <button class="btn btn-success btn-sm" onclick="wafSelfRepair()">' + pt('一键修复') + '</button>\
            </div>\
        </div>';
    if ($('#wafSelfCheckBox').length) {
        $('#wafSelfCheckBox').html(html);
    } else {
        layer.open({
            type: 1,
            title: pt('配置自检'),
            area: ['640px', '420px'],
            closeBtn: 1,
            shadeClose: false,
            content: '<div id="wafSelfCheckBox">' + html + '</div>'
        });
    }
}

function wafSelfCheckDialog() {
    api.post('self_check', {}, function(data) {
        var tmp = JSON.parse(data.data);
        if (!tmp.status) {
            layer.msg(wafMsg(tmp.msg), { icon: 2 });
            return;
        }
        wafSelfCheckRender(tmp.data);
    });
}

function wafSelfRepair() {
    api.post('self_repair', {}, function(data) {
        var tmp = JSON.parse(data.data);
        layer.msg(wafMsg(tmp.msg), { icon: tmp.status ? 1 : 2 });
        if (tmp.status) wafSelfCheckRender(tmp.data);
    });
}

function wafSite(){
    api.post('get_site_config', {}, function(data){
        var tmp = JSON.parse(data.data);
        var rdata = JSON.parse(tmp.data);
        var tbody = '';
        var i = 0;
        $.each(rdata, function (k, v) {
            i += 1;
            tbody += '<tr>\
                    <td><a onclick="siteWafConfig(\''+ k + '\')" class="sitename btlink" title="' + k + '">' + k + '</a></td>\
                    <td><input onclick="setSiteObjState(\''+ k + '\',\'curl_protection\',this,\'list\')" type="checkbox" ' + (v.curl_protection ? 'checked' : '') + '></td>\
                    <td><input onclick="setSiteObjState(\''+ k + '\',\'get\',this,\'list\')" type="checkbox" ' + ((v.get === true || v.get.open) ? 'checked' : '') + '><span class="' + back_css(v.total[1].value) + '" title="' + pt('拦截GET渗透次数:') + v.total[1].value + '">' + v.total[1].value + '</span></td>\
                    <td><input onclick="setSiteObjState(\''+ k + '\',\'post\',this,\'list\')"  type="checkbox" ' + ((v.post === true || v.post.open) ? 'checked' : '') + '><span class="' + back_css(v.total[0].value) + '"  title="' + pt('拦截POST渗透次数:') + v.total[0].value + '">' + v.total[0].value + '</span></td>\
                    <td><input onclick="setSiteObjState(\''+ k + '\',\'scan\',this,\'list\')"  type="checkbox" ' + ((v.scan === true || (v.scan && v.scan.open)) ? 'checked' : '') + '><span class="' + back_css(v.total[7] ? v.total[7].value : 0) + '" title="' + pt('拦截扫描器次数:') + (v.total[7] ? v.total[7].value : 0) + '">' + (v.total[7] ? v.total[7].value : 0) + '</span></td>\
                    <td><input onclick="setSiteObjState(\''+ k + '\',\'user-agent\',this,\'list\')"  type="checkbox" ' + ((v['user-agent'] === true || v['user-agent'].open) ? 'checked' : '') + '><span class="' + back_css(v.total[3].value) + '" title="' + pt('拦截恶意User-Agent次数:') + v.total[3].value + '">' + v.total[3].value + '</span></td>\
                    <td><input onclick="setSiteObjState(\''+ k + '\',\'cookie\',this,\'list\')"  type="checkbox" ' + ((v.cookie === true || v.cookie.open) ? 'checked' : '') + '><span class="' + back_css(v.total[4].value) + '" title="' + pt('拦截Cookie渗透次数:') + v.total[4].value + '">' + v.total[4].value + '</span></td>\
                    <td><input onclick="setSiteObjState(\''+ k + '\',\'cdn\',this,\'list\')"  type="checkbox" ' + (v.cdn ? 'checked' : '') + '></td>\
                    <td><input onclick="setSiteObjState(\''+ k + '\',\'cc\',this,\'list\')"  type="checkbox" ' + (v.cc.open ? 'checked' : '') + '><span class="' + back_css(v.total[2].value) + '" title="' + pt('拦截CC攻击次数:') + v.total[2].value + '">' + v.total[2].value + '</span></td>\
                    <td>\
                        <div class="ssh-item" style="margin-left:0">\
                            <input class="btswitch btswitch-ios" id="closeget_'+ i + '" type="checkbox" ' + (v.open ? 'checked' : '') + '>\
                            <label class="btswitch-btn" for="closeget_'+ i + '" onclick="setSiteObjState(\'' + k + '\',\'open\',this,\'list\')"></label>\
                        </div>\
                    </td>\
                    <td class="text-right"><a onclick="wafLogs(\''+ k + '\')" class="btlink ' + (v.log_size > 0 ? 'dot' : '') + '">' + pt('日志') + '</a> </td>\
                </tr>';
            //| <a onclick="siteWafConfig(\'' + k + '\')" class="btlink">' + pt('设置') + '</a>
        });

        var con = '<div class="lib-box">\
                    <div id="wafSiteSyncTip"></div>\
                    <div class="lib-con">\
                        <div class="divtable">\
                        <div id="siteCon_fix" style="max-height:580px; overflow:auto;border:#ddd 1px solid">\
                        <table class="table table-hover waftable" style="border:none">\
                            <thead>\
                                <tr>\
                                    <th>' + pt('站点') + '</th>\
                                    <th>curl</th>\
                                    <th>GET</th>\
                                    <th>POST</th>\
                                    <th>SCAN</th>\
                                    <th>UA</th>\
                                    <th>Cookie</th>\
                                    <th title="' + pt('这个网站使用了CDN或其它代理时请勾选') + '">CDN</th>\
                                    <th>' + pt('CC防御') + '</th>\
                                    <th>' + pt('状态') + '</th>\
                                    <th style="text-align: right;">' + pt('操作') + '</th>\
                                </tr>\
                            </thead>\
                            <tbody>'+ tbody + '</tbody>\
                        </table>\
                        </div>\
                        </div>\
                    </div>\
            </div>';
        $(".soft-man-con").html(con);
        tableFixed("siteCon_fix");
        wafSiteSyncCheck();
    });
}

// 打开站点列表时做一次轻量体检：DB 活跃站点与 domains.json 不一致时给出提示
function wafSiteSyncCheck() {
    api.post('site_sync_status', {}, function(data) {
        var tmp = JSON.parse(data.data);
        var d = tmp.data || {};
        if (!tmp.status || d.ok) {
            $('#wafSiteSyncTip').html('');
            return;
        }
        var names = (d.missing || []).concat(d.extra || []);
        $('#wafSiteSyncTip').html('<div style="color:#d9534f;padding:6px 0">' + pt('检测到站点变更未同步，请点击配置自检') +
            (names.length ? '：' + escapeHTML(names.join(', ')) : '') + '</div>');
    });
}


function wafAreaLimitRender(){
    function keyVal(obj){
        var str = [];
        $.each(obj, function (index, item) {
            if (item == 1) {
                if (index == 'allsite') index = pt('所有站点');
                if (index == '海外') index = pt('中国大陆以外的地区(包括[港,澳,台])');
                if (index == '中国') index = pt('中国大陆(不包括[港,澳,台])');
                str.push(pt(index));
            }
        });
        return str.toString();
    }
    api.post('get_area_limit', {}, function(rdata) {
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        if (!rdata.status) {
            layer.msg(wafMsg(rdata.msg), { icon: 2, time: 2000 });
            return;
        }

        var list = '';
        var rlist = rdata.data;

        for (var i = 0; i < rlist.length; i++) {
            var op = '';
            var type = rlist[i]['types'] === 'refuse' ? pt('拦截') : pt('只放行');
            var region_str = keyVal(rlist[i]['region']);
            var site_str = keyVal(rlist[i]['site']);

            op += '<a  data-id="'+i+'" href="javascript:;" class="area_limit_del btlink">' + pt('删除') + '</a>';

            list += '<tr>';
            list += '<td><span class="overflow_hide" style="width: 303px;" title="'+region_str+'"">' + region_str + '</span></td>';
            list += '<td>' + site_str + '</td>';
            list += '<td>' + type + '</td>';
        
            list += '<td class="text-right">' + op + '</td>';
            list += '</tr>';
        }

        $('#con_list tbody').html(list);
        $('.area_limit_del').on('click', function(){
            var data_id = $(this).data('id');

            var site = [],region = [];
            $.each(rlist[data_id]['site'], function (index, item) {
                site.push(index);
            });
            $.each(rlist[data_id]['region'], function (index, item) {
                region.push(index);
            });

            var type = rlist[data_id]['types'];

            api.post('del_area_limit', {
                site:site.toString(),
                region:region.toString(),
                types:type,
            }, function(rdata) {
                var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
                showMsg(rdata.msg, function(){
                    if (rdata.status){
                        wafAreaLimit();
                    }
                },{ icon: rdata.status ? 1 : 2 });
            });
        });
    });
}

function wafAreaLimitSwitch(){
    api.postSilent('waf_conf', {}, function(data){
        var rdata = JSON.parse(data.data);
        if (rdata['area_limit']){
            $('#area_limit_switch').prop('checked', true);
        } else{
            $('#area_limit_switch').prop('checked',false);
        }
    });
}

// 切换「地区限制」总开关。
// 同 setBanSync：必须挂在 input 的 onchange 上，写在 label onclick 里会读到翻转前的旧值。
function setWafAreaLimitSwitch(){
    var area_limit_switch = $('#area_limit_switch').prop('checked');
    // console.log(area_limit_switch);
    var area_limit = 'off';
    if (!area_limit_switch){
        area_limit = 'on';
    }
    api.postSilent('area_limit_switch', {'area_limit': area_limit}, function(data){
        var rdata = JSON.parse(data.data);
        layer.msg(wafMsg(rdata.msg), { icon: rdata.status ? 1 : 2 });
    });
}

// 地区限制
function wafAreaLimit(){
    var con = '<div class="safe bgw">\
            <button id="create_area_limit" class="btn btn-success btn-sm" type="button" style="margin-right: 5px;">' + pt('添加地区限制') + '</button>\
            <input class="btswitch btswitch-ios" id="area_limit_switch" type="checkbox" onchange="setWafAreaLimitSwitch();">\
            <label class="btswitch-btn" for="area_limit_switch" style="display: inline-flex;line-height:38px;margin-left: 4px;float: right;"></label>\
            <div class="divtable mtb10">\
                <div class="tablescroll">\
                    <table id="con_list" class="table table-hover" width="100%" cellspacing="0" cellpadding="0" border="0" style="border: 0 none;">\
                    <thead><tr>\
                    <th>' + pt('地区') + '</th>\
                    <th>' + pt('站点') + '</th>\
                    <th>' + pt('类型') + '</th>\
                    <th style="text-align:right;">' + pt('操作') + '</th></tr></thead>\
                    <tbody></tbody></table>\
                </div>\
            </div>\
        </div>';
    $(".soft-man-con").html(con);
    wafAreaLimitRender();
    wafAreaLimitSwitch();

    $('#create_area_limit').on('click', function(){
        var site_list;
        var area_list;
        var site_length = 0;
        layer.open({
            type: 1,
            title:  pt('添加地区限制'),
            area: ['600px','450px'],
            closeBtn: 1,
            btn: [pt('添加'), pt('取消')],
            content: '<div class="waf-form pd20">\
                <div class="line">\
                    <span class="tname">' + pt('类型') + '</span>\
                    <div class="info-r c4">\
                        <select name="type" class="bt-input-text" style="width:400px">\
                            <option value="refuse" selected="">' + pt('拦截') + '</option>\
                            <option value="accept">' + pt('只放行') + '</option>\
                        </select>\
                    </div>\
                </div>\
                <div class="line">\
                    <span class="tname">' + pt('站点') + '</span>\
                    <div class="info-r">\
                        <div id="site_list" style="width:400px"></div>\
                    </div>\
                </div>\
                <div class="line">\
                    <span class="tname">' + pt('地区') + '</span>\
                    <div class="info-r" id="area_list" style="width:400px"></div>\
                </div>\
            </div>',
            success: function (layers, index) {
                document.getElementById('layui-layer' + index).getElementsByClassName('layui-layer-content')[0].style.overflow = 'unset';

                site_list = xmSelect.render({
                    el: '#site_list',
                    language: 'zn',
                    toolbar: {show: true,},
                    paging: true,
                    pageSize: 10,
                    data: [],
                });

                api.postSilent('get_default_site','', function(rdata){
                    var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
                    var rlist = rdata.data.list;


                    var pdata = [];
                    for (var i = 0; i < rlist.length; i++) {
                        var tval = rlist[i];
                        if (tval != 'unset' && tval != 'ALL'){
                            var t = {name:rlist[i],value:rlist[i]};
                            pdata.push(t);
                        }
                    }
                    site_length = pdata.length;
                    site_list.update({data:pdata});
                });

                area_list = xmSelect.render({
                    el: '#area_list',
                    language: 'zn',
                    toolbar: {show: true,},
                    filterable: true,
                    data: [],
                });
                api.postSilent('get_country','', function(rdata){
                    var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
                    var rlist = rdata.data;

                    var pdata = [];
                    for (var i = 0; i < rlist.length; i++) {
                        var tval = rlist[i];
                        if (tval != 'unset' && tval != 'ALL'){
                            var t = {name:pt(tval),value:tval};
                            pdata.push(t);
                        }
                    }

                    area_list.update({data:pdata});
                });
            },
            yes: function (indexs) {

                var reg_type = $('select[name="type"]').val();
                var site_val = site_list.getValue('value');
                var area_val = area_list.getValue('value');

                if (area_val.length <1) return layer.msg(pt('地区最少选一个!'), { icon: 2 });
                if (site_val.length <1) return layer.msg(pt('站点最少选一个!'), { icon: 2 });

                var site = '';
                if (site_length === site_val.length) {
                    site = 'allsite';
                } else {
                    site = site_val.join();
                }

                var area = area_val.join();
                var region = area.replace('中国大陆以外的地区(包括[中国特别行政区:港,澳,台])', '海外')
                    .replace('中国大陆(不包括[中国特别行政区:港,澳,台])', '中国')
                    .replace('中国香港', '香港')
                    .replace('中国澳门', '澳门')
                    .replace('中国台湾', '台湾');

                api.post('add_area_limit',{
                    site:site,
                    types:reg_type,
                    region:region,
                }, function(rdata){
                    var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
                    showMsg(rdata.msg, function(){
                        if (rdata.status){
                            layer.close(indexs);
                            wafAreaLimit();
                        }
                    },{ icon: rdata.status ? 1 : 2 });
                });

            },
        });
    });
}

function wafLogRequest(page){
    var args = {};   
    args['page'] = page;
    args['page_size'] = 10;
    args['site'] = $('select[name="site"]').val() || 'ALL';

    var query_date = 'today';
    if ($('#time_choose').attr("data-name") != ''){
        query_date = $('#time_choose').attr("data-name");
    } else {
        query_date = $('#search_time button.cur').attr("data-name");
    }

    args['query_date'] = query_date;
    args['tojs'] = 'wafLogRequest';

    api.post('get_logs_list', args, function(rdata){
        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        var list = '';
        var data = rdata.data.data;
        if (data && Array.isArray(data) && data.length > 0){
            for (var i = 0; i < data.length; i++) {
                list += '<tr>';
                list += '<td><span class="overflow_hide" title="' + getLocalTime(data[i]['time']) + '" style="width:125px;">' + getLocalTime(data[i]['time'])+'</span></td>';
                list += '<td><span class="overflow_hide" title="' + entitiesEncode(data[i]['domain'] || '') + '" style="width:150px;">' + entitiesEncode(data[i]['domain'] || '') +'</span></td>';
                list += '<td><span class="overflow_hide" title="' + entitiesEncode(data[i]['ip'] || '') + '" style="width:100px;">' + entitiesEncode(data[i]['ip'] || '') +'</span></td>';
                list += '<td><span class="overflow_hide" title="' + entitiesEncode(data[i]['uri'] || '') + '" style="width:90px;">' + entitiesEncode(data[i]['uri'] || '') +'</span></td>';
                list += '<td><span class="overflow_hide" title="' + entitiesEncode(data[i]['rule_name'] || '') + '" style="width:60px;">' + entitiesEncode(data[i]['rule_name'] || '') +'</span></td>';
                list += '<td><span class="overflow_hide" title="' + entitiesEncode(data[i]['reason'] || '') + '" style="width:220px;">' + entitiesEncode(data[i]['reason'] || '') +'</span></td>';
                list += '<td><a data-id="'+i+'" href="javascript:;" class="btlink details" title="' + pt('详情') + '">' + pt('详情') + '</a></td>';
                list += '</tr>';
            }
        } else{
             list += '<tr><td colspan="8" style="text-align:center;">' + pt('封锁日志为空') + '</td></tr>';
        }
        
        var table = '<div class="tablescroll">\
                            <table id="DataBody" class="table table-hover" width="100%" cellspacing="0" cellpadding="0" border="0" style="border: 0 none;">\
                            <thead><tr>\
                            <th>' + pt('时间') + '</th>\
                            <th>' + pt('域名') + '</th>\
                            <th>IP</th>\
                            <th>URI</th>\
                            <th>' + pt('规则名') + '</th>\
                            <th>' + pt('原因') + '</th>\
                            <th style="text-align:right;">' + pt('操作') + '</th></tr></thead>\
                            <tbody>\
                            '+ list +'\
                            </tbody></table>\
                        </div>\
                        <div style="display:flex;flex-wrap:wrap; justify-content:space-between; align-items:center;">\
                            <div><button id="exportExcel" class="btn btn-default btn-sm" style="margin-left:5px;">' + pt('导出excel') + '</button></div>\
                            <div id="wsPage" class="dataTables_paginate paging_bootstrap page" style="margin:0;"></div>\
                        </div>';
        $('#ws_table').html(table);
        $('#wsPage').html(rdata.data.page);

        $(".tablescroll .details").on('click', function(){
            var index = $(this).attr('data-id');
            var res = data[index];
            var ip = res.ip;
            var time = getLocalTime(res.time);
            layer.open({
                type: 1,
                title: "【"+res.domain + "】" + pt("详情"),
                area: '600px',
                closeBtn: 1,
                shadeClose: false,
                content: '<div class="pd15 lib-box">\
                        <table class="table" style="border:#ddd 1px solid; margin-bottom:10px">\
                        <tbody><tr><th>' + pt('时间') + '</th><td>'+ time + '</td><th>' + pt('用户IP') + '</th><td>' + escapeHTML(ip) + ' <a class="btlink" style="color:red; margin-left:10px;" href="javascript:confirmAddIpBlackArgs(\'' + escapeHTML(ip) + '\')" title="' + pt('永久拉黑此IP') + '">' + pt('永久拉黑') + '</a></td></tr><tr><th>' + pt('类型') + '</th><td>' + escapeHTML(res.method) + '</td><th>' + pt('过滤器') + '</th><td>' + escapeHTML(res.rule_name) + '</td></tr></tbody></table>\
                        <div><b style="margin-left:10px">' + pt('URI地址') + '</b></div>\
                        <div class="lib-con pull-left mt10"><div class="divpre">'+ escapeHTML(res.uri) + '</div></div>\
                        <div><b style="margin-left:10px">User-Agent</b></div>\
                        <div class="lib-con pull-left mt10"><div class="divpre">'+ escapeHTML(res.user_agent) + '</div></div>\
                        <div><b style="margin-left:10px">' + pt('过滤规则') + '</b></div>\
                        <div class="lib-con pull-left mt10"><div class="divpre">'+ escapeHTML(res.rule_name) + '</div></div>\
                         <div><b style="margin-left:10px">Reason</b></div>\
                        <div class="lib-con pull-left mt10"><div class="divpre">'+ escapeHTML(res.reason) + '</div></div>\
                    </div>'
            })
        });
    });
}

function wafLogs(site){
    // 自动高亮左侧的“封锁历史”菜单
    $('.bt-w-menu p').removeClass('bgw');
    $(".bt-w-menu p[onclick^='wafLogs']").addClass('bgw');

    var randstr = getRandomString(10);


    var html = '<div>\
                <div style="display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; padding-bottom:10px;">\
                    <div style="display: flex; align-items: center;">\
                        <span>' + pt('网站:') + ' </span>\
                        <select class="bt-input-text" name="site" style="margin-left:4px;width:160px;">\
                            <option value="ALL">ALL</option>\
                        </select>\
                        <span style="margin-left:10px">' + pt('时间:') + ' </span>\
                        <div class="input-group" style="margin-left:10px;width:350px;display: inline-table;vertical-align: top;">\
                            <div id="search_time" class="input-group-btn btn-group-sm">\
                                <button data-name="today" type="button" class="btn btn-default">' + pt('今日') + '</button>\
                                <button data-name="yesterday" type="button" class="btn btn-default">' + pt('昨日') + '</button>\
                                <button data-name="l7" type="button" class="btn btn-default">' + pt('近7天') + '</button>\
                                <button data-name="l30" type="button" class="btn btn-default">' + pt('近30天') + '</button>\
                            </div>\
                            <span class="last-span"><input data-name="" type="text" id="time_choose" lay-key="1000001_'+randstr+'" class="form-control btn-group-sm" autocomplete="off" placeholder="' + pt('自定义时间') + '" style="display: inline-block;font-size: 12px;padding: 0 10px;height:30px;width: 155px;"></span>\
                        </div>\
                    </div>\
                    <div style="margin-left: auto; flex-shrink: 0; white-space: nowrap;">\
                        <button id="UncoverAll" class="btn btn-success btn-sm" style="padding-left: 5px;padding-right: 5px;">' + pt('解封所有') + '</button>\
                        <button id="testRun" class="btn btn-default btn-sm" style="padding-left: 5px;padding-right: 5px;">' + pt('测试') + '</button>\
                        <button id="refreshLogs" class="btn btn-default btn-sm" style="padding-left: 5px;padding-right: 5px; margin-left: 5px;">' + pt('刷新') + '</button>\
                    </div>\
                </div>\
                <div class="divtable mtb10" id="ws_table"></div>\
            </div>';
    $(".soft-man-con").html(html);
    // wafLogRequest(1);
    
    $(".soft-man-con").off("click", "#exportExcel").on("click", "#exportExcel", function(){
        var args = {};
        args['page'] = 1;
        args['page_size'] = 100000;
        args['site'] = $('select[name="site"]').val();
        var query_date = 'today';
        if ($('#time_choose').attr("data-name") != ''){
            query_date = $('#time_choose').attr("data-name");
        } else {
            query_date = $('#search_time button.cur').attr("data-name");
        }
        args['query_date'] = query_date;
        args['tojs'] = 'wafLogRequest';

        var loadT = layer.msg(pt('正在导出，请稍候...'), { icon: 16, time: 0, shade: [0.3, '#000'] });
        api.post('get_logs_list', args, function(rdata){
            layer.close(loadT);
            var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
            var data = rdata.data.data;
            if(!data || data.length == 0) {
                layer.msg(pt("没有数据可导出"), {icon: 2});
                return;
            }
            var csv = "\uFEFF" + [pt('时间'), pt('域名'), 'IP', 'URI', pt('规则名'), pt('原因')].join(',') + "\n";
            for(var i=0; i<data.length; i++) {
                var d = data[i];
                csv += getLocalTime(d.time) + "," + d.domain + "," + d.ip + "," + '"' + entitiesEncode(d.uri||'').replace(/"/g, '""') + '",' + d.rule_name + "," + '"' + entitiesEncode(d.reason||'').replace(/"/g, '""') + '"\n';
            }
            var blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
            var url = URL.createObjectURL(blob);
            var a = document.createElement('a');
            a.href = url;
            a.download = pt("封锁历史_") + args['site'] + ".csv";
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
        });
    });

    $("#refreshLogs").on('click', function(){
        wafLogRequest(1);
    });

    $("#UncoverAll").on('click', function(){
        api.post('clean_drop_ip',{},function(data){
            var rdata = JSON.parse(data.data);
            var ndata = JSON.parse(rdata.data);
            if (ndata.status == 0){
                layer.msg(pt("解封所有成功"),{icon:1,time:2000,shade: [0.3, '#000']});
            } else{
                layer.msg(pt("解封所有异常:")+wafMsg(ndata.msg),{icon:5,time:2000,shade: [0.3, '#000']});
            }
        });
    });

    //测试demo
    $("#testRun").on('click', function(){
        api.post('test_run',{},function(data){
            var rdata = JSON.parse(data.data);
            showMsg(rdata.msg, function(){
                wafLogRequest(1);
            },{icon:1,shade: [0.3, '#000']},2000);
        });
    });

    //日期范围
    laydate.render({
        elem: '#time_choose',
        value:'',
        range:true,
        done:function(value, startDate, endDate){
            if(!value){
                return false;
            }

            $('#search_time button').each(function(){
                $(this).removeClass('cur');
            });

            var timeA  = value.split('-');
            var start = String(timeA[0]+'-'+timeA[1]+'-'+timeA[2]).trim()
            var end = String(timeA[3]+'-'+timeA[4]+'-'+timeA[5]).trim()
            query_txt = toUnixTime(start + " 00:00:00") + "-"+ toUnixTime(end + " 00:00:00")

            $('#time_choose').attr("data-name",query_txt);
            $('#time_choose').addClass("cur");

            wafLogRequest(1);
        },
    });

    $('#search_time button:eq(0)').addClass('cur');
    $('#search_time button').on('click', function(){
        $('#search_time button').each(function(){
            if ($(this).hasClass('cur')){
                $(this).removeClass('cur');
            }
        });
        $('#time_choose').attr("data-name",'');
        $('#time_choose').removeClass("cur");

        $(this).addClass('cur');

        wafLogRequest(1);
    });

    api.postSilent('get_default_site',{},function(rdata){
        $('select[name="site"]').html('');

        var rdata = typeof rdata.data === "string" ? JSON.parse(rdata.data) : rdata.data;
        var rdata = rdata.data;
        var default_site = rdata["default"];
        if (default_site) default_site = $.trim(default_site);
        
        // 优先使用传入的特定站点进行日志过滤，无传入则回退至默认站点
        var target_site = default_site;
        if (typeof site !== 'undefined' && site !== '' && site !== null) {
            target_site = site;
        }
        if (target_site) target_site = $.trim(target_site);

        var select = '';
        for (var i = 0; i < rdata["list"].length; i++) {
            var current_item = $.trim(rdata["list"][i]);
            var is_selected = (target_site == current_item) ? 'selected' : '';
            select += '<option value="'+current_item+'" ' + is_selected + '>'+current_item+'</option>';
        }
        $('select[name="site"]').html(select);
        wafLogRequest(1);

        $('select[name="site"]').on('change', function(){
            wafLogRequest(1);
        });
    });

}


function wafOpLogs(){
    var con = '<div class="divtable">\
        <table class="table table-hover waftable" style="color:#fff;">\
            <thead><tr><th width="18%">' + pt('名称') + '</th>\
            <th width="44%">' + pt('描述') + '</th>\
            <th width="10%">' + pt('响应') + '</th>\
            <th style="text-align: center;" width="10%">' + pt('状态') + '</th>\
            <th style="text-align: right;">' + pt('操作') + '</th></tr>\
            </thead>\
        </table>\
        </div>';    
    $(".soft-man-con").html(con);
}



function wafDropIpList() {
    var html = '<div class="waf-drop-ip-con">\
        <div style="margin-bottom: 15px; display: flex;flex-wrap:wrap; justify-content: space-between; align-items: center;">\
            <h4 style="margin:0; font-weight:bold;">' + pt('当前封禁 IP 列表') + '</h4>\
            <button class="btn btn-default btn-sm" onclick="wafDropIpList();"><i class="glyphicon glyphicon-refresh"></i> ' + pt('刷新') + '</button>\
        </div>\
        <div class="divtable">\
            <table class="table table-hover">\
                <thead>\
                    <tr>\
                        <th width="35%">' + pt('IP 地址') + '</th>\
                        <th width="35%">' + pt('IP归属') + '</th>\
                        <th width="30%" style="text-align: right;">' + pt('操作') + '</th>\
                    </tr>\
                </thead>\
                <tbody id="drop_ip_list_body">\
                    <tr><td colspan="3" style="text-align:center;">' + pt('正在加载数据...') + '</td></tr>\
                </tbody>\
            </table>\
        </div>\
    </div>';

    $('.soft-man-con').html(html);

    api.post('getDropIpList', {}, function(res_raw) {
        var res = JSON.parse(res_raw.data);
        if (!res.status) {
            $('#drop_ip_list_body').html('<tr><td colspan="3" style="text-align:center; color:red;">' + pt('获取失败:') + ' ' + res.msg + '</td></tr>');
            return;
        }

        var ipList = res.data;
        if (!ipList || ipList.length === 0) {
            $('#drop_ip_list_body').html('<tr><td colspan="3" style="text-align:center;">' + pt('暂无被封禁的 IP。') + '</td></tr>');
            return;
        }

        // 读取缓存
        var cacheStr = localStorage.getItem('waf_ip_loc_cache');
        var locCache = {};
        if (cacheStr) {
            try { locCache = JSON.parse(cacheStr); } catch(e) {}
        }

        var tbodyHtml = '';
        var pendingIps = [];
        
        for (var i = 0; i < ipList.length; i++) {
            var ip = ipList[i];
            var ipId = 'ip_loc_' + ip.replace(/\./g, '_').replace(/:/g, '_');
            var locStr = locCache[ip];
            var locDisplay = '';
            if (locStr) {
                locDisplay = locStr;
            } else {
                locDisplay = '<span style="color:#999;">' + pt('正在获取...') + '</span>';
                pendingIps.push(ip);
            }

            tbodyHtml += '<tr>\
                <td><span style="color:#d9534f; font-family: Consolas, monospace; font-weight:bold;">' + ip + '</span></td>\
                <td id="' + ipId + '">' + locDisplay + '</td>\
                <td style="text-align: right;">\
                    <a href="javascript:;" class="btlink" onclick="showDropIpLogs(\'' + ip + '\')">' + pt('详情') + '</a> | \
                    <a href="javascript:;" class="btlink" style="color:#20a53a;" onclick="releaseDropIp(\'' + ip + '\')">' + pt('释放并清零') + '</a>\
                </td>\
            </tr>';
        }
        $('#drop_ip_list_body').html(tbodyHtml);

        // 如果有未命中的，分片请求
        if (pendingIps.length > 0) {
            var chunkSize = 100;
            for (var i = 0; i < pendingIps.length; i += chunkSize) {
                var chunk = pendingIps.slice(i, i + chunkSize);
                (function(ips) {
                    api.post('getIpLocationBatch', {ips: JSON.stringify(ips)}, function(loc_res_raw) {
                        var loc_res = JSON.parse(loc_res_raw.data);
                        if (loc_res.status && loc_res.data) {
                            var batchData = loc_res.data;
                            for (var j = 0; j < batchData.length; j++) {
                                var item = batchData[j];
                                if (item && item.query && item.status === 'success') {
                                    var country = item.country || '';
                                    var regionName = item.regionName || '';
                                    var city = item.city || '';
                                    var org = item.org || '';
                                    
                                    var locParts = [];
                                    if (country) locParts.push(country);
                                    if (regionName && regionName !== country) locParts.push(regionName);
                                    if (city && city !== regionName) locParts.push(city);
                                    if (org) locParts.push(org);
                                    
                                    var finalStr = locParts.join('_');
                                    if (!finalStr) finalStr = pt('未知');
                                    
                                    locCache[item.query] = finalStr;
                                    var pId = 'ip_loc_' + item.query.replace(/\./g, '_').replace(/:/g, '_');
                                    $('#' + pId).html(finalStr);
                                } else if (item && item.query) {
                                    var pId = 'ip_loc_' + item.query.replace(/\./g, '_').replace(/:/g, '_');
                                    $('#' + pId).html(pt('局域网/保留地址'));
                                }
                            }
                            localStorage.setItem('waf_ip_loc_cache', JSON.stringify(locCache));
                        }
                    });
                })(chunk);
            }
        }
    });
}

function releaseDropIp(ip) {
    // 联动提示：让用户明确知道解封会同时作用于应用层与内核层，
    // 避免「在 op_waf 释放了却仍访问不了」的困惑。
    var confirmMsg = pt('确定要释放并清空该 IP') + ' (' + ip + pt(') 的所有惩罚记录吗？');
    confirmMsg += '<br><span style="color:#8a6100; font-size:12px;">' + pt('该 IP 若同时被「御风F2B防火墙」在内核层封禁，释放时会一并解除。') + '</span>';
    layer.confirm(confirmMsg, {title:  pt('释放 IP'), icon: 3}, function(index) {
        layer.close(index);
        var loadT = layer.msg(pt('正在释放...'), {icon: 16, time: 0, shade: 0.3});
        api.post('removeDropIp', {ip: ip}, function(res_raw) {
            layer.close(loadT);
            var res = JSON.parse(res_raw.data);
            layer.msg(wafMsg(res.msg), {icon: res.status ? 1 : 2});
            if (res.status) {
                wafDropIpList();
            }
        });
    });
}

function showDropIpLogs(ip) {
    var loadT = layer.msg(pt('正在获取日志...'), {icon: 16, time: 0, shade: 0.3});
    api.post('getDropIpLogs', {ip: ip}, function(res_raw) {
        layer.close(loadT);
        var res = JSON.parse(res_raw.data);
        if (!res.status) {
            layer.msg(pt('获取日志失败: ') + wafMsg(res.msg), {icon: 2});
            return;
        }

        var logs = res.data;
        var tableHtml = '<div style="padding: 15px;"><div class="divtable"><table class="table table-hover">\
            <thead>\
                <tr>\
                    <th>' + pt('时间') + '</th>\
                    <th>' + pt('域名') + '</th>\
                    <th>' + pt('URL / 规则') + '</th>\
                    <th>' + pt('拦截原因') + '</th>\
                </tr>\
            </thead>\
            <tbody>';
            
        if (logs.length === 0) {
            tableHtml += '<tr><td colspan="4" style="text-align:center;">' + pt('本地 SQLite 库中无该 IP 的最近日志（可能完全通过内存封禁）') + '</td></tr>';
        } else {
            for (var i = 0; i < logs.length; i++) {
                var log = logs[i];
                // 日志里的 uri / rule_name / reason 直接来自被拦截请求（攻击者可控），
                // 不转义就是存储型 XSS（与 wafLogRequest 的 entitiesEncode 口径保持一致）
                var ruleOrUri = entitiesEncode(log.uri || '-');
                if (log.rule_name) ruleOrUri = '[' + entitiesEncode(log.rule_name) + '] ' + ruleOrUri;
                
                tableHtml += '<tr>\
                    <td>' + escapeHTML(log.time) + '</td>\
                    <td>' + escapeHTML(log.server_name || log.domain) + '</td>\
                    <td style="word-break: break-all; max-width: 200px;">' + ruleOrUri + '</td>\
                    <td><span style="color:#d9534f">' + escapeHTML(log.reason || '-') + '</span></td>\
                </tr>';
            }
        }
        
        tableHtml += '</tbody></table></div></div>';

        layer.open({
            type: 1,
            title: 'IP [' + ip + '] ' + pt('最近 50 条拦截行为'),
            area: ['800px', '500px'],
            content: tableHtml
        });
    });
}

function setHoneypotDialog() {
    api.post('waf_conf', {}, function(data){
        var rdata = JSON.parse(data.data);
        var paths = [];
        if (rdata.honeypot && rdata.honeypot.paths && rdata.honeypot.paths.length > 0) {
            paths = rdata.honeypot.paths;
        } else {
            paths = ['/.env', '/admin_test.php', '/backup.zip', '/config.php.bak', '/.git/'];
        }

        var html = '<div style="padding: 20px;">\
            <div style="margin-bottom: 15px; color:#666;">\
                请配置高危蜜罐路径（每行一个）。当访客尝试请求以下任意路径时，防火墙会立刻将其信誉积分扣满（默认 100 分）并触发封禁。推荐填入不存在的敏感路径。\
            </div>\
            <textarea id="honeypot_paths_input" style="width: 100%; height: 230px; line-height: 22px; padding: 10px; border: 1px solid #ccc; border-radius: 4px; resize: vertical; white-space: pre; font-family: Consolas, monospace;">' + paths.join('\n') + '</textarea>\
            <div style="margin-top: 15px; display: flex;flex-wrap:wrap; justify-content: space-between;">\
                <button class="btn btn-default btn-sm" style="color: #d9534f; border-color: #d9534f;" onclick="restoreHoneypotDefault()">' + pt('还原默认配置') + '</button>\
                <button class="btn btn-success btn-sm" onclick="saveHoneypotPaths()">' + pt('保存配置') + '</button>\
            </div>\
        </div>';

        layer.open({
            type: 1,
            title:  pt('蜜罐高危路径配置'),
            area: ['500px', '450px'],
            closeBtn: 1,
            shadeClose: false,
            content: html
        });
    });
}

function saveHoneypotPaths() {
    var rawText = $('#honeypot_paths_input').val();
    var lines = rawText.split('\n');
    var paths = [];
    for (var i = 0; i < lines.length; i++) {
        var line = String(lines[i]).trim();
        if (line !== '') {
            if (line.charAt(0) !== '/') {
                line = '/' + line;
            }
            paths.push(line);
        }
    }
    
    var loadT = layer.msg(pt('正在保存配置...'), {icon: 16, time: 0, shade: 0.3});
    api.post('setHoneypotPaths', {paths: JSON.stringify(paths)}, function(res_raw) {
        layer.close(loadT);
        var res = JSON.parse(res_raw.data);
        layer.msg(wafMsg(res.msg), {icon: res.status ? 1 : 2});
        if (res.status) {
            setTimeout(function(){
                layer.closeAll();
                wafGloabl();
            }, 1000);
        }
    });
}
function restoreHoneypotDefault() {
    var defaultPaths = [
        '/.env',
        '/admin_test.php',
        '/backup.zip',
        '/config.php.bak',
        '/.git/',
        '/.~~spring-boot!~/',
        '/.~~spring-boot!~/restart',
        '/WEB-INF/web.xml',
        '/WEB-INF/classes/',
        '/META-INF/',
        '/application.yml',
        '/application.properties',
        '/actuator/env',
        '/actuator/heapdump',
        '/actuator/gateway',
        '/actuator/jolokia'
    ];
    $('#honeypot_paths_input').val(defaultPaths.join('\n'));
}

function setSpiderDialog() {
    api.post('get_spider_conf', {}, function(res) {
        var raw = res.data;
        if (typeof raw === 'string') {
            try { raw = JSON.parse(raw); } catch(e) {}
        }
        var rdata = (raw && raw.data !== undefined) ? raw.data : raw;
        if (typeof rdata === 'string') {
            try { rdata = JSON.parse(rdata); } catch(e) {}
        }
        var conf = (rdata && rdata.config) ? rdata.config : { open: true, mode: 'downgrade', status: 444 };
        var stats = (rdata && rdata.stats) ? rdata.stats : {};
        var total = (rdata && rdata.total_rules !== undefined) ? rdata.total_rules : 0;

        var html = '<div style="padding: 20px; font-size: 13px; color: #333;">\
            <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 12px 16px; margin-bottom: 16px;">\
                <div style="font-weight: bold; margin-bottom: 6px; color: #0f172a;">🛡️ ' + pt('伪造蜘蛛与未知节点防御模式') + '</div>\
                <div style="margin-bottom: 10px; color: #64748b; font-size: 12px;">' + pt('当访客 User-Agent 声称是主流搜索引擎，但请求 IP 未在官方权威白名单中时的处理方式：') + '</div>\
                <div style="display: flex; gap: 12px; margin-top: 8px;">\
                    <label style="flex: 1; border: 1px solid ' + (conf.mode !== 'block' ? '#20a53a' : '#cbd5e1') + '; background: ' + (conf.mode !== 'block' ? '#f0fdf4' : '#fff') + '; border-radius: 6px; padding: 10px 14px; cursor: pointer; display: flex; align-items: flex-start; gap: 8px;">\
                        <input type="radio" name="spider_mode" value="downgrade" ' + (conf.mode !== 'block' ? 'checked' : '') + ' onchange="changeSpiderMode(\'downgrade\')" style="margin-top: 3px;">\
                        <div>\
                            <div style="font-weight: bold; color: ' + (conf.mode !== 'block' ? '#166534' : '#334155') + ';">' + pt('宽松降级模式 (推荐，防误杀)') + '</div>\
                            <div style="font-size: 11px; color: #64748b; margin-top: 4px;">' + pt('不走直通绿色免检，降级为普通请求执行常规 WAF 检测。绝不误杀搜索引擎新节点或未收录的官方爬虫。') + '</div>\
                        </div>\
                    </label>\
                    <label style="flex: 1; border: 1px solid ' + (conf.mode === 'block' ? '#ef4444' : '#cbd5e1') + '; background: ' + (conf.mode === 'block' ? '#fef2f2' : '#fff') + '; border-radius: 6px; padding: 10px 14px; cursor: pointer; display: flex; align-items: flex-start; gap: 8px;">\
                        <input type="radio" name="spider_mode" value="block" ' + (conf.mode === 'block' ? 'checked' : '') + ' onchange="changeSpiderMode(\'block\')" style="margin-top: 3px;">\
                        <div>\
                            <div style="font-weight: bold; color: ' + (conf.mode === 'block' ? '#991b1b' : '#334155') + ';">' + pt('严格阻断模式 (高安全)') + '</div>\
                            <div style="font-size: 11px; color: #64748b; margin-top: 4px;">' + pt('未在白名单的蜘蛛 UA 一律判定为假蜘蛛并直接 444 拒绝连接。如果搜索引擎分配了新节点可能存在误杀。') + '</div>\
                        </div>\
                    </label>\
                </div>\
            </div>\
            <div style="margin-bottom: 12px; font-weight: bold; color: #0f172a; display: flex;flex-wrap:wrap; justify-content: space-between; align-items: center;">\
                <span>🌐 ' + pt('当前权威蜘蛛 IP 池分布') + ' (' + pt('共') + ' <span style="color:#20a53a; font-weight:bold;">' + total + '</span> ' + pt('条网段') + ')</span>\
                <div>\
                    <button class="btn btn-default btn-xs" onclick="manageSpiderIpDialog()">' + pt('查看/编辑规则') + '</button>\
                    <button class="btn btn-success btn-xs" style="margin-left: 6px;" onclick="syncSpiderIpAction()">' + pt('一键同步官方库') + '</button>\
                </div>\
            </div>\
            <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 16px;">\
                <div style="background: #f1f5f9; padding: 8px 12px; border-radius: 4px; display: flex; justify-content: space-between;"><span>' + pt('百度 (Baiduspider)') + '</span><strong style="color:#2563eb;">' + (stats.baidu || 0) + '</strong></div>\
                <div style="background: #f1f5f9; padding: 8px 12px; border-radius: 4px; display: flex; justify-content: space-between;"><span>' + pt('谷歌 (Googlebot)') + '</span><strong style="color:#2563eb;">' + (stats.google || 0) + '</strong></div>\
                <div style="background: #f1f5f9; padding: 8px 12px; border-radius: 4px; display: flex; justify-content: space-between;"><span>' + pt('必应 (bingbot)') + '</span><strong style="color:#2563eb;">' + (stats.bing || 0) + '</strong></div>\
                <div style="background: #f1f5f9; padding: 8px 12px; border-radius: 4px; display: flex; justify-content: space-between;"><span>' + pt('字节/抖音 (Bytespider)') + '</span><strong style="color:#2563eb;">' + (stats.bytedance || 0) + '</strong></div>\
                <div style="background: #f1f5f9; padding: 8px 12px; border-radius: 4px; display: flex; justify-content: space-between;"><span>' + pt('华为花瓣 (PetalBot)') + '</span><strong style="color:#2563eb;">' + (stats.huawei || 0) + '</strong></div>\
                <div style="background: #f1f5f9; padding: 8px 12px; border-radius: 4px; display: flex; justify-content: space-between;"><span>' + pt('搜狗 (Sogou)') + '</span><strong style="color:#2563eb;">' + (stats.sogou || 0) + '</strong></div>\
                <div style="background: #f1f5f9; padding: 8px 12px; border-radius: 4px; display: flex; justify-content: space-between;"><span>' + pt('360 (360Spider)') + '</span><strong style="color:#2563eb;">' + (stats['360'] || 0) + '</strong></div>\
                <div style="background: #f1f5f9; padding: 8px 12px; border-radius: 4px; display: flex; justify-content: space-between;"><span>' + pt('神马 (YisouSpider)') + '</span><strong style="color:#2563eb;">' + (stats.shenma || 0) + '</strong></div>\
                <div style="background: #f1f5f9; padding: 8px 12px; border-radius: 4px; display: flex; justify-content: space-between;"><span>' + pt('其它/自定义') + '</span><strong style="color:#2563eb;">' + ((stats.custom || 0) + (stats.yandex || 0)) + '</strong></div>\
            </div>\
            <div style="font-size: 11px; color: #94a3b8; border-top: 1px solid #f1f5f9; padding-top: 10px;">\
                💡 ' + pt('提示：命中白名单的真实爬虫将享有专属绿色通道（自动豁免CC高频限制、人机JS验证等所有阻断），全力加速SEO索引收录。') + '\
            </div>\
        </div>';

        layer.open({
            type: 1,
            title: pt('智能搜索引擎蜘蛛与防伪造配置'),
            area: ['620px', '460px'],
            closeBtn: 1,
            shadeClose: false,
            content: html
        });
    });
}

function changeSpiderMode(mode) {
    api.post('set_spider_mode', { mode: mode }, function(res) {
        var raw = res.data;
        if (typeof raw === 'string') {
            try { raw = JSON.parse(raw); } catch(e) {}
        }
        var isSuccess = raw ? (raw.status !== undefined ? raw.status : (raw.data && raw.data.status)) : false;
        var msg = (raw && raw.msg) || (raw && raw.data && raw.data.msg) || '';
        if (isSuccess) {
            layer.msg(pt('切换模式成功!'), { icon: 1, time: 1000 });
            layer.closeAll();
            setTimeout(function(){ setSpiderDialog(); }, 200);
        } else {
            layer.msg(wafMsg(msg) || pt('设置失败!'), { icon: 2 });
        }
    });
}

function syncSpiderIpAction() {
    var loadT = layer.load(1, { shade: [0.1, '#fff'] });
    api.post('sync_spider_ip', {}, function(res) {
        layer.close(loadT);
        var raw = res.data;
        if (typeof raw === 'string') {
            try { raw = JSON.parse(raw); } catch(e) {}
        }
        var isSuccess = raw ? (raw.status !== undefined ? raw.status : (raw.data && raw.data.status)) : false;
        var msg = (raw && raw.msg) || (raw && raw.data && raw.data.msg) || pt('同步成功!');
        if (isSuccess) {
            layer.msg(wafMsg(msg), { icon: 1, time: 1500 });
            layer.closeAll();
            setTimeout(function(){ setSpiderDialog(); }, 200);
        } else {
            layer.msg(wafMsg(msg) || pt('同步失败!'), { icon: 2 });
        }
    });
}

function manageSpiderIpDialog() {
    api.post('get_spider_ip_list', {}, function(res) {
        var raw = res.data;
        if (typeof raw === 'string') {
            try { raw = JSON.parse(raw); } catch(e) {}
        }
        var rdata = (raw && raw.data !== undefined) ? raw.data : raw;
        if (typeof rdata === 'string') {
            try { rdata = JSON.parse(rdata); } catch(e) {}
        }
        var ipList = Array.isArray(rdata) ? rdata : (Array.isArray(raw) ? raw : []);
        var rows = '';
        for (var i = 0; i < ipList.length; i++) {
            var item = ipList[i];
            var ip = item[0] || '';
            var ps = item[1] || pt('无备注');
            rows += '<tr>\
                <td>' + ip + '</td>\
                <td><span class="label label-info" style="font-weight:normal;">' + ps + '</span></td>\
                <td style="text-align: right;"><a class="btlink" onclick="removeSpiderIpItem(' + i + ')">' + pt('删除') + '</a></td>\
            </tr>';
        }

        var html = '<div style="padding: 15px;">\
            <div style="display: flex; gap: 8px; margin-bottom: 12px;">\
                <input type="text" id="new_spider_ip" class="bt-input-text" style="flex: 2; height: 32px;" placeholder="' + pt('输入 IP 或 CIDR (如 110.249.201.0/24)') + '">\
                <input type="text" id="new_spider_ps" class="bt-input-text" style="flex: 1; height: 32px;" placeholder="' + pt('备注 (如 字节跳动)') + '">\
                <button class="btn btn-success btn-sm" onclick="addSpiderIpItem()">' + pt('添加') + '</button>\
            </div>\
            <div class="divtable" style="max-height: 320px; overflow-y: auto; border: 1px solid #eee;">\
                <table class="table table-hover">\
                    <thead><tr><th>' + pt('IP / 网段 (CIDR)') + '</th><th>' + pt('所属引擎 / 备注') + '</th><th style="text-align: right;">' + pt('操作') + '</th></tr></thead>\
                    <tbody>' + (rows || '<tr><td colspan="3" style="text-align:center; color:#999;">' + pt('暂无规则') + '</td></tr>') + '</tbody>\
                </table>\
            </div>\
        </div>';

        layer.open({
            type: 1,
            title: pt('搜索引擎蜘蛛 IP 库管理') + ' (' + ipList.length + ')',
            area: ['560px', '460px'],
            closeBtn: 1,
            shadeClose: false,
            content: html
        });
    });
}

function addSpiderIpItem() {
    var ip = $('#new_spider_ip').val().trim();
    var ps = $('#new_spider_ps').val().trim();
    if (!ip) {
        layer.msg(pt('请输入 IP 或 CIDR 网段!'), { icon: 2 });
        return;
    }
    api.post('add_spider_ip', { ip: ip, ps: ps }, function(res) {
        var raw = res.data;
        if (typeof raw === 'string') {
            try { raw = JSON.parse(raw); } catch(e) {}
        }
        var isSuccess = raw ? (raw.status !== undefined ? raw.status : (raw.data && raw.data.status)) : false;
        var msg = (raw && raw.msg) || (raw && raw.data && raw.data.msg) || pt('添加失败!');
        if (isSuccess) {
            layer.msg(pt('添加成功!'), { icon: 1, time: 1000 });
            layer.closeAll();
            setTimeout(function(){ manageSpiderIpDialog(); }, 200);
        } else {
            layer.msg(wafMsg(msg), { icon: 2 });
        }
    });
}

function removeSpiderIpItem(index) {
    layer.confirm(pt('确定要删除该蜘蛛网段吗？'), { title: pt('删除确认'), icon: 3 }, function(lIdx) {
        layer.close(lIdx);
        api.post('remove_spider_ip', { index: index }, function(res) {
            var raw = res.data;
            if (typeof raw === 'string') {
                try { raw = JSON.parse(raw); } catch(e) {}
            }
            var isSuccess = raw ? (raw.status !== undefined ? raw.status : (raw.data && raw.data.status)) : false;
            var msg = (raw && raw.msg) || (raw && raw.data && raw.data.msg) || pt('删除失败!');
            if (isSuccess) {
                layer.msg(pt('删除成功!'), { icon: 1, time: 1000 });
                layer.closeAll();
                setTimeout(function(){ manageSpiderIpDialog(); }, 200);
            } else {
                layer.msg(wafMsg(msg), { icon: 2 });
            }
        });
    });
}


