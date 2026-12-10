$(function () {
  logsLoad();
});
function changeLogsViewH() {
  var l = $(window).height();
  $('.container-fluid .tab-view-box').css('height', l - 80 - 40);
  $('#panelLogs').css('height', l - 80 - 40 - 50);
  $('#logAudit .logAuditTab').css('height', l - 80 - 40 - 50);
  $('#logAudit .logAuditContent').css('height', l - 80 - 40 - 50);
}
function logsLoad() {
  changeLogsViewH();
  $(window).on('resize', function () {
    changeLogsViewH();
  });
  getLogs(1);
}
$('#cutTab .tabs-item').on('click', function () {
  var type = $(this).data('name');
  $('#cutTab .tabs-item').removeClass('active');
  $(this).addClass('active');
  $('.tab-view-box .tab-con').addClass('hide').removeClass('show').removeClass('w-full');
  $('#' + type).addClass('show').addClass('w-full');
  switch (type) {
    case 'panelLogs':
      getLogs(1);
      break;
    case 'logAudit':
      getAuditLogsFiles();
      break;
  }
});
$('#panelLogs .refresh').on('click', function () {
  getLogs(1);
});
$('#panelLogs .clear').on('click', function () {
  delLogs(1);
});
function logsEsc(v) {
  return String(v == null ? '' : v)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
function getAuditLogsFiles() {
  var loadT = layer.msg(lan && lan.logs && t('logs.retrieving_the_log_audit') || "", {
    icon: 16,
    time: 0,
    shade: 0.3
  });
  $.post('/logs/get_audit_logs_files', {}, function (rdata) {
    layer.close(loadT);
    var data = (rdata && rdata.data) || [];
    if (!data.length) {
      $('#logAudit .logAuditTab').html('');
      $('#logAudit .logAuditContent').html('');
      return;
    }
    var option = '';
    for (var i = 0; i < data.length; i++) {
      var tip = data[i]['name'] + ' - ' + data[i]['title'] + '(' + toSize(data[i]['size']) + ')';
      var tipEsc = logsEsc(tip);
      option += '<div class="logAuditItem' + (i == 0 ? ' active' : '') + '" title="' + tipEsc + '" data-file="' + logsEsc(data[i]['name']) + '">' + tipEsc + '</div>';
    }
    $("#logAudit .logAuditTab").html(option);
    getAuditFile(data[0]['name']);
    $('#logAudit .logAuditItem').on('click', function () {
      $('#logAudit .logAuditItem').removeClass('active');
      $(this).addClass('active');
      getAuditFile($(this).data('file'));
    });
  }, 'json').fail(function () {
    layer.close(loadT);
    layer.msg((lan && lan.logs && t('logs.the_log_file_does')) || "", {
      icon: 2,
      time: 3000
    });
  });
}
function getAuditFile(log_name) {
  var loadT = layer.msg(lan && lan.logs && t('logs.retrieving_log_audit_data') || "", {
    icon: 16,
    time: 0,
    shade: 0.3
  });
  $.post('/logs/get_audit_file', {
    log_name: log_name
  }, function (data) {
    layer.close(loadT);
    // console.log(data);
    try {
      if (typeof data == 'object' && data !== null) {
        if (data.status === false) {
          layer.msg(data.msg || '', { icon: 2, time: 5000, shade: [0.3, '#000'] });
          return;
        }
        var plist = data.data;
        if (!plist || typeof plist.length == 'undefined') {
          plist = [];
        }
        var pre_html = '<div id="logAuditTable" style="position: relative;display: block;">' +
          '<div class="tootls_group tootls_top">' +
          '<div class="pull-left">' +
          '<button type="button" title="' + (lan && lan.public && lan.public.refresh_list || '刷新列表') + '" class="refresh btn btn-success btn-sm mr5"><span>' + (lan && lan.public && lan.public.refresh_list || '刷新列表') + '</span></button>' +
          '</div>' +
          '</div>' +
          '<div class="divtable mtb10" style="max-height: 83px;">' +
          '<table class="table table-hover">' +
          '<thead style="position: relative;z-index: 1;">' +
          '<tr>' +
          '<th><span data-index="0"><span>' + (lan && lan.public && lan.public.user || '用户') + '</span></span></th>' +
          '<th><span data-index="1"><span>' + (lan && lan.public && lan.public.source || '来源') + '</span></span></th>' +
          '<th><span data-index="2"><span>' + (lan && lan.public && lan.public.port || '端口') + '</span></span></th>' +
          '<th><span data-index="3"><span>' + (lan && lan.public && lan.public.time || '时间') + '</span></span></th>' +
          '</tr>' +
          '</thead>' +
          '<tbody>' +
          '<tr><td><span>root</span></td>' +
          '<td><span>117.139.193.29</span></td>' +
          '<td><span>pts/0</span></td>' +
          '<td><span>2023-08-25 13:27 still logged in</span></td>' +
          '</tr>' +
          '</tbody>' +
          '</table>' +
          '</div>' +
          '<div class="tootls_group tootls_bottom"><div class="pull-left"></div><div class="pull-right"></div></div></div>';

        // var pre_html = '<table class="table table-hover" width="100%" cellspacing="0" cellpadding="0" border="0">\
        //         <thead><tr><th>时间</th><th>角色</th><th>事件</th></tr></thead>\
        //         <tbody></tbody>\
        //     </table>';
        $('#logAudit .logAuditContent').html(pre_html);
        var tbody = '';
        for (var i = 0; i < plist.length; i++) {
          tbody += '<tr>';
          for (var vv in plist[i]) {
            tbody += '<td>' + logsEsc(plist[i][vv]) + '</td>';
          }
          tbody += '</tr>';
        }
        $('#logAudit .logAuditContent tbody').html(tbody);
        $('#logAudit .refresh').on('click', function () {
          getAuditFile(log_name);
        });
      } else if (typeof data == 'string') {
        var cc = '<div id="logAuditPre">\
            		<pre style="height: 100%; background-color: rgb(51, 51, 51); color: rgb(255, 255, 255); overflow-x: hidden; overflow-wrap: break-word; white-space: pre-wrap;"><code>' + logsEsc(data) + '</code></pre>\
            	</div>';
        $('#logAudit .logAuditContent').html(cc);
      }
    } catch (e) {
      layer.msg(String(e), {
        icon: 2,
        time: 10000,
        shade: [0.3, '#000']
      });
    }
  }).fail(function () {
    layer.close(loadT);
    layer.msg((lan && lan.logs && t('logs.the_log_file_does')) || "", {
      icon: 2,
      time: 3000
    });
  });
}
function getLogs(page, search) {
  search = search == undefined ? '' : search;
  var loadT = layer.load();
  $.post('/logs/get_log_list', 'limit=10&p=' + page + "&search=" + search, function (data) {
    layer.close(loadT);
    var rows = (data && data.data) || [];
    var body = '';
    for (var i = 0; i < rows.length; i++) {
      body += "<tr>\
						<td><em class='dlt-num'>" + logsEsc(rows[i].id) + "</em></td>\
						<td>" + logsEsc(rows[i].type) + "</td>\
						<td>" + logsEsc(rows[i].log) + "</td>\
						<td>" + logsEsc(rows[i].add_time) + "</td>\
					</tr>";
    }
    $("#operationLog tbody").html(body);
    $("#panelLogs .page").html((data && data.page) || '');
  }, 'json').fail(function () {
    layer.close(loadT);
    layer.msg((lan && lan.public && t('public.load_fail')) || "", {
      icon: 2,
      time: 3000
    });
  });
}
function delLogs() {
  layer.confirm(lan && lan.logs && t('logs.the_panel_logs_are') || "", {
    title: lan && lan.logs && t('logs.clear_logs_1') || "",
    closeBtn: 2
  }, function () {
    var loadT = layer.msg(lan && lan.logs && t('logs.clearing_data_please_wait') || "", {
      icon: 16
    });
    $.post('/logs/del_panel_logs', '', function (rdata) {
      layer.close(loadT);
      layer.msg(rdata.msg, {
        icon: rdata.status ? 1 : 2
      });
      if (rdata.status) {
        getLogs(1);
      }
    }, 'json').fail(function () {
      layer.close(loadT);
      layer.msg((lan && lan.public && t('public.ERROR')) || "", {
        icon: 2,
        time: 3000
      });
    });
  });
}