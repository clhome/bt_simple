// ============================================
// 全局 Layer 弹窗多语言无缝增强与防中文硬编码
// ============================================
// ============================================
// 自适应轮询公共助手（第 0 层轮询治理）
// ============================================
// yfVisible(): 页面是否处于前台可见状态（后台标签页不执行高频轮询）
function yfVisible() {
  return (typeof document === 'undefined' || document.visibilityState !== 'hidden');
}

// yfPacer(maxIdle): 配合 setInterval 使用的"可见性感知 + 空闲退避"节拍器。
//   var pacer = yfPacer(4);
//   var timer = setInterval(function () {
//     if (!pacer.tick()) return;          // 后台标签页 / 退避期 → 跳过本拍
//     doPoll(function (hasWork) {
//       pacer.setIdle(!hasWork);          // 上报无活跃工作，下次进入退避
//     });
//   }, 2000);
// 保留原生 interval id 语义，clearInterval(timer) 仍可直接停止。
function yfPacer(maxIdle) {
  var idle = 0;
  var max = (typeof maxIdle === 'number' && maxIdle > 0) ? maxIdle : 3;
  return {
    tick: function () {
      if (!yfVisible()) return false;
      if (idle > 0) {
        idle--;
        return false;
      }
      return true;
    },
    setIdle: function (isIdle) {
      idle = isIdle ? max : 0;
    }
  };
}
function initLayerI18n() {
  if (!window.layer || window.layer._i18nEnhanced) return;
  window.layer._i18nEnhanced = true;

  function getI18nText(key, fallback) {
    return (typeof window.t === 'function') ? window.t(key, fallback) : fallback;
  }

  function getConfirmBtn() {
    return [getI18nText('public.confirm', '确定'), getI18nText('public.cancel', '取消')];
  }

  function getAlertBtn() {
    return [getI18nText('public.confirm', '确定')];
  }

  function getInfoTitle() {
    return getI18nText('public.info', '信息');
  }

  function localizeTitle(title) {
    if (!title || typeof title !== 'string') return title;
    var trimmed = title.trim();
    if (trimmed === '信息' || trimmed === '&#x4FE1;&#x606F;') {
      return getInfoTitle();
    }
    if (trimmed === '删除文件') {
      return getI18nText('files.delete_file', '删除文件');
    }
    if (trimmed === '删除目录') {
      return getI18nText('files.delete_directory', '删除目录');
    }
    if (trimmed === '批量删除文件') {
      return getI18nText('files.batch_delete_files', '批量删除文件');
    }
    if (trimmed === '清空回收站') {
      return getI18nText('files.empty_the_recycle_bin', '清空回收站');
    }
    return title;
  }

  function localizeButtons(btnArr) {
    if (!Array.isArray(btnArr)) return btnArr;
    // 过滤掉 undefined / null / 空等无效按钮项，防止 Layer 渲染出 "undefined" 无效按钮
    var validButtons = btnArr.filter(function (item) {
      return item !== undefined && item !== null && item !== false && item !== '';
    });
    return validButtons.map(function (item) {
      if (typeof item === 'string') {
        var trimmed = item.trim();
        if (trimmed === '确定' || trimmed === '确认' || trimmed === '&#x786E;&#x5B9A;') {
          return getI18nText('public.confirm', '确定');
        }
        if (trimmed === '取消' || trimmed === '&#x53D6;&#x6D88;') {
          return getI18nText('public.cancel', '取消');
        }
        if (trimmed === '关闭') {
          return getI18nText('public.close', '关闭');
        }
        if (trimmed === '保存') {
          return getI18nText('public.save', '保存');
        }
        if (trimmed === '提交') {
          return getI18nText('public.submit', '提交');
        }
      }
      return item;
    });
  }

  // 1. 劫持 layer.confirm
  var origConfirm = window.layer.confirm;
  window.layer.confirm = function (content, options, yes, cancel) {
    var isFn = typeof options === 'function';
    if (isFn) {
      cancel = yes;
      yes = options;
      options = {};
    } else {
      options = options || {};
    }

    if (!options.maxWidth || options.maxWidth === 360) {
      options.maxWidth = 600;
    }

    if (!options.btn) {
      options.btn = getConfirmBtn();
    } else {
      options.btn = localizeButtons(options.btn);
    }

    if (!options.title) {
      options.title = getInfoTitle();
    } else {
      options.title = localizeTitle(options.title);
    }
    if (options.closeBtn === 2) {
      options.closeBtn = 1;
    }

    return origConfirm.call(this, content, options, yes, cancel);
  };

  // 2. 劫持 layer.alert
  var origAlert = window.layer.alert;
  window.layer.alert = function (content, options, yes) {
    var isFn = typeof options === 'function';
    if (isFn) {
      yes = options;
      options = {};
    } else {
      options = options || {};
    }

    if (!options.maxWidth || options.maxWidth === 360) {
      options.maxWidth = 600;
    }

    if (!options.btn) {
      options.btn = getAlertBtn();
    } else {
      options.btn = localizeButtons(options.btn);
    }

    if (!options.title) {
      options.title = getInfoTitle();
    } else {
      options.title = localizeTitle(options.title);
    }
    if (options.closeBtn === 2) {
      options.closeBtn = 1;
    }

    return origAlert.call(this, content, options, yes);
  };

  // 3. 劫持 layer.prompt
  if (window.layer.prompt) {
    var origPrompt = window.layer.prompt;
    window.layer.prompt = function (options, yes) {
      var isFn = typeof options === 'function';
      if (isFn) {
        yes = options;
        options = {};
      } else {
        options = options || {};
      }
      if (!options.btn) {
        options.btn = getConfirmBtn();
      } else {
        options.btn = localizeButtons(options.btn);
      }
      if (!options.title) {
        options.title = getInfoTitle();
      } else {
        options.title = localizeTitle(options.title);
      }
      if (options.closeBtn === 2) {
        options.closeBtn = 1;
      }
      return origPrompt.call(this, options, yes);
    };
  }

  // 4. 增强 layer.open 中的按钮与标题本地化
  var origOpen = window.layer.open;
  window.layer.open = function (options) {
    options = options || {};
    if (options.btn) {
      options.btn = localizeButtons(options.btn);
    }
    if (options.title) {
      options.title = localizeTitle(options.title);
    }
    if (options.closeBtn === 2) {
      options.closeBtn = 1;
    }

    var userSuccess = options.success;
    options.success = function (layero, index) {
      // DOM 层面兜底检测
      try {
        if (layero && layero.find) {
          var titleEl = layero.find('.layui-layer-title');
          if (titleEl.length && (titleEl.text().trim() === '信息' || titleEl.text().trim() === '')) {
            titleEl.text(getInfoTitle());
          }
          var btn0 = layero.find('.layui-layer-btn0');
          if (btn0.length) {
            var b0Text = btn0.text().trim();
            if (b0Text === '确定' || b0Text === '确认') {
              btn0.text(getI18nText('public.confirm', '确定'));
            }
          }
          var btn1 = layero.find('.layui-layer-btn1');
          if (btn1.length) {
            var b1Text = btn1.text().trim();
            if (b1Text === '取消') {
              btn1.text(getI18nText('public.cancel', '取消'));
            }
          }
        }
      } catch (e) {}
      if (typeof userSuccess === 'function') {
        return userSuccess.apply(this, arguments);
      }
    };

    return origOpen.call(this, options);
  };

  // 5. 增强 layer.msg 国际化与空内容/loading 异常保底及自适应宽度
  var origMsg = window.layer.msg;
  window.layer.msg = function (content, options, end) {
    if (typeof options === 'function') {
      end = options;
      options = {};
    } else {
      options = options || {};
    }

    if (!options.maxWidth || options.maxWidth === 360) {
      options.maxWidth = 650;
    }

    // 针对 loading 类型(icon: 16)进行内容安全保底，绝不传空字符串
    if (!content || (typeof content === 'string' && content.trim() === '')) {
      if (options.icon === 16) {
        content = getI18nText('public.loading_1') || getI18nText('public.loading', '正在获取...');
      }
    } else if (typeof content === 'string') {
      var trans = getI18nText(content);
      if (trans && trans !== content) {
        content = trans;
      } else {
        // 回退：插件后端 returnJson 返回的中文消息，其原文即插件语言包的键，
        // 由 YfI18n.translateAny() 在所有已加载插件字典中精确匹配。
        try {
          var anyFn = window.YfI18n && window.YfI18n.translateAny;
          if (typeof anyFn === 'function') {
            var trans2 = anyFn(content);
            if (trans2 && trans2 !== content) {
              content = trans2;
            }
          }
        } catch (e) {}
      }
    }

    return origMsg.call(this, content, options, end);
  };
}

// 立即尝试初始化，如果 layer 异步加载则等待 DOM 就绪或再次尝试
initLayerI18n();
if (typeof $ === 'function') {
  $(function () {
    initLayerI18n();
    $(document).on('yf:langChanged', function () {
      initLayerI18n();
    });
  });
}

// ============================================
// 动态资源加载器（按需加载 JS/CSS，带缓存防重复）
// ============================================
var _loadedResources = {};

/**
 * 动态加载单个 JS 文件，返回 Promise
 * @param {string} url - JS 文件 URL
 * @returns {Promise}
 */
function loadScript(url) {
  if (_loadedResources[url]) return _loadedResources[url];
  _loadedResources[url] = new Promise(function (resolve, reject) {
    var s = document.createElement('script');
    s.src = url;
    s.onload = resolve;
    s.onerror = function () {
      delete _loadedResources[url];
      reject(new Error('Failed to load: ' + url));
    };
    document.head.appendChild(s);
  });
  return _loadedResources[url];
}

/**
 * 动态加载单个 CSS 文件，返回 Promise
 * @param {string} url - CSS 文件 URL
 * @returns {Promise}
 */
function loadCSS(url) {
  if (_loadedResources[url]) return _loadedResources[url];
  _loadedResources[url] = new Promise(function (resolve, reject) {
    var link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = url;
    link.onload = resolve;
    link.onerror = function () {
      delete _loadedResources[url];
      reject(new Error('Failed to load: ' + url));
    };
    document.head.appendChild(link);
  });
  return _loadedResources[url];
}

/**
 * 批量加载多个资源，返回 Promise
 * @param {Array} urls - [{type:'js'|'css', url:'...'}]
 * @returns {Promise}
 */
function loadResources(urls) {
  var promises = [];
  for (var i = 0; i < urls.length; i++) {
    if (urls[i].type === 'css') {
      promises.push(loadCSS(urls[i].url));
    } else {
      promises.push(loadScript(urls[i].url));
    }
  }
  return Promise.all(promises);
}

/**
 * 获取带版本号的静态资源URL（从页面已有 script 标签提取版本号用于缓存控制）
 */
var _staticVersion = '';
(function () {
  var scripts = document.querySelectorAll('script[src*="v="]');
  for (var i = 0; i < scripts.length; i++) {
    var match = scripts[i].src.match(/[?&]v=([^&]+)/);
    if (match) {
      _staticVersion = match[1];
      break;
    }
  }
})();
function staticUrl(path) {
  var sep = path.indexOf('?') > -1 ? '&' : '?';
  return path + (_staticVersion ? sep + 'v=' + _staticVersion : '');
}

// WebSSH 终端资源按需加载（约 510KB，仅在打开终端时才加载）
var _webshellReady = null;
function loadWebShellResources() {
  if (_webshellReady) return _webshellReady;
  _webshellReady = loadResources([{
    type: 'css',
    url: staticUrl('/static/build/xterm.css')
  }, {
    type: 'css',
    url: staticUrl('/static/build/addons/fullscreen/fullscreen.css')
  }, {
    type: 'js',
    url: staticUrl('/static/build/xterm.js')
  }, {
    type: 'js',
    url: staticUrl('/static/js/socket.io.min.js')
  }]).then(function () {
    return loadResources([{
      type: 'js',
      url: staticUrl('/static/build/addons/attach/attach.js')
    }, {
      type: 'js',
      url: staticUrl('/static/build/addons/fit/fit.js')
    }, {
      type: 'js',
      url: staticUrl('/static/build/addons/fullscreen/fullscreen.js')
    }, {
      type: 'js',
      url: staticUrl('/static/build/addons/winptyCompat/winptyCompat.js')
    }, {
      type: 'js',
      url: staticUrl('/static/js/term-websocketio.js')
    }]);
  });
  return _webshellReady;
}
$(function () {
  $(".sub-menu a.sub-menu-a").on('click', function () {
    $(this).next(".sub").slideToggle("slow").siblings(".sub").filter(":visible").slideUp("slow");
  });

  // 事件委托：选择目录弹窗中的文件夹点击
  $(document).on('click', '#tbody td.folder-link', function () {
    var path = $(this).attr('data-path');
    getDiskList(path);
  });

  // 事件委托：选择目录弹窗中的删除文件夹
  $(document).on('click', '#tbody .delfile-btn', function () {
    var path = $(this).attr('data-path');
    newDelFile(path);
  });

  // 事件委托：新建文件夹确定按钮
  $(document).on('click', '#tbody .nameOk', function () {
    var c = $("#newFolderName").val();
    var b = $("#PathPlace").find("span").text();
    var newTxt = b.replace(new RegExp(/(\/\/)/g), "/") + c;
    var d = "path=" + newTxt;
    $.post("/files/create_dir", d, function (e) {
      if (e.status == true) {
        layer.msg(e.msg, {
          icon: 1
        });
      } else {
        layer.msg(e.msg, {
          icon: 2
        });
      }
      getDiskList(b);
    }, 'json');
  });

  // 事件委托：新建文件夹取消按钮
  $(document).on('click', '#tbody .nameNOk', function () {
    $(this).parents("tr").remove();
  });
});
function toSize(a) {
  var d = [" B", " KB", " MB", " GB", " TB", " PB"];
  var e = 1024;
  for (var b = 0; b < d.length; b++) {
    if (a < e) {
      return (b == 0 ? a : a.toFixed(2)) + d[b];
    }
    a /= e;
  }
}
function toSizePos(a, pos = 0) {
  var d = [" B", " KB", " MB", " GB", " TB", " PB"];
  var e = 1024;
  var r = {};
  for (var b = 0; b < d.length; b++) {
    if (pos > 0) {
      if (b == pos) {
        r['name'] = (b == 0 ? a : a.toFixed(2)) + d[b];
        r['pos'] = b;
        return r;
      }
    } else {
      if (a < e) {
        r['name'] = (b == 0 ? a : a.toFixed(2)) + d[b];
        r['pos'] = b;
        return r;
      }
    }
    a /= e;
  }
}
function toSizeMB(a) {
  var d = [" KB", " MB"];
  var e = 1024;
  var i = 0;
  for (var b = 0; b < d.length; b++) {
    a /= e;
    i = b;
  }
  return a.toFixed(2) + d[i];
}
function toTrim(x) {
  return x.replace(/^\s+|\s+$/gm, '');
}
function inArray(f, arr) {
  for (var i = 0; i < arr.length; i++) {
    if (f == arr[i]) {
      return true;
    }
  }
  return false;
}

//表格头固定
// 修复：原来使用 transform: translateY() 实现表头固定，
// 但 CSS transform 会创建新的层叠上下文，导致 layer 弹窗的
// position:fixed 定位基准变为该元素而非视口，弹窗跑到页面底部。
// 改用 position: sticky 实现，不影响 fixed 定位。
function tableFixed(name) {
  var tableName = document.querySelector('#' + name);
  $(tableName).find('thead tr th').css({
    'position': 'sticky',
    'top': '0',
    'z-index': '1'
  });
}
function escapeHTML(a) {
  a = "" + a;
  return a.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, '&quot;').replace(/'/g, "&#x27;").replace(/\(/g, "&#40;").replace(/\&&#60;/g, "&lt;").replace(/\&&#62;/g, "&gt;").replace(/`/g, "&#96;").replace(/=/g, "＝");
}

// scrollHandle 已废弃，保留空函数以防外部调用（不再对 thead 施加 transform）
function scrollHandle(e) {
  // 原来: $(this).find("thead").css({ "transform": "translateY(" + scrollTop + "px)", ... });
  // transform 会破坏 position:fixed 弹窗定位，已改用 sticky 方案
}

//转换单们到MB
function toSizeM(byteLen) {
  var a = parseInt(byteLen) / 1024 / 1024;
  return a || 0;
}

//字节单位转换MB
function toSizeG(bytes) {
  var c = 1024 * 1024;
  var b = 0;
  if (bytes > 0) {
    var b = (bytes / c).toFixed(2);
  }
  return b;
}

//to unixtime
function toUnixTime(txt) {
  var unix = new Date(Date.parse(txt.replace(/-/g, '/'))).getTime();
  return unix / 1000;
}
function randomStrPwd(b) {
  b = b || 32;
  // &!@%
  var c = "AaBbCcDdEeFfGHhiJjKkLMmNnPpRSrTsWtXwYxZyz2345678";
  var a = c.length;
  var d = "";
  for (i = 0; i < b; i++) {
    d += c.charAt(Math.floor(Math.random() * a));
  }
  return d;
}
function getRandomString(len) {
  len = len || 32;
  var chars = 'ABCDEFGHJKMNPQRSTWXYZabcdefhijkmnprstwxyz2345678'; // 默认去掉了容易混淆的字符oOLl,9gq,Vv,Uu,I1  
  var maxPos = chars.length;
  var pwd = '';
  for (i = 0; i < len; i++) {
    pwd += chars.charAt(Math.floor(Math.random() * maxPos));
  }
  return pwd;
}

//验证IP地址
function isValidIP(ip) {
  var reg = /^(\d{1,2}|1\d\d|2[0-4]\d|25[0-5])\.(\d{1,2}|1\d\d|2[0-4]\d|25[0-5])\.(\d{1,2}|1\d\d|2[0-4]\d|25[0-5])\.(\d{1,2}|1\d\d|2[0-4]\d|25[0-5])$/;
  return reg.test(ip);
}
function isContains(str, substr) {
  return str.indexOf(substr) >= 0;
}
function filterPath(path) {
  var path_arr = path.split('/');
  var path_new = [];
  for (var i = 0; i < path_arr.length; i++) {
    if (path_arr[i] != '') {
      path_new.push(path_arr[i]);
    }
  }
  var rdata = "/" + path_new.join('/');
  return rdata;
}
function msgTpl(msg, args) {
  if (typeof args == 'string') {
    return msg.replace('{1}', args);
  } else if (typeof args == 'object') {
    for (var i = 0; i < args.length; i++) {
      rep = '{' + (i + 1) + '}';
      msg = msg.replace(rep, args[i]);
    }
  }
  return msg;
}
function refresh() {
  window.location.reload();
}
function mwsPost(path, args, callback) {
  $.post(path, args, function (rdata) {
    if (typeof callback == 'function') {
      callback(rdata);
    }
  }, 'json');
}
async function syncPost(path, args) {
  try {
    return await $.ajax({
      type: 'post',
      url: path,
      data: args,
      dataType: 'json'
    });
  } catch (e) {
    console.error("syncPost error:", e);
    return null;
  }
}
function repeatPwd(a) {
  $("#MyPassword").val(randomStrPwd(a));
}
$(".menu-icon").on('click', function () {
  $(".sidebar-scroll").toggleClass("sidebar-close");
  $(".main-content").toggleClass("main-content-open");
  if ($(".sidebar-close")) {
    $(".sub-menu").find(".sub").css("display", "none");
  }
});
var Upload, percentage;
Date.prototype.format = function (b) {
  var c = {
    "M+": this.getMonth() + 1,
    "d+": this.getDate(),
    "h+": this.getHours(),
    "m+": this.getMinutes(),
    "s+": this.getSeconds(),
    "q+": Math.floor((this.getMonth() + 3) / 3),
    S: this.getMilliseconds()
  };
  if (/(y+)/.test(b)) {
    b = b.replace(RegExp.$1, (this.getFullYear() + "").substr(4 - RegExp.$1.length));
  }
  for (var a in c) {
    if (new RegExp("(" + a + ")").test(b)) {
      b = b.replace(RegExp.$1, RegExp.$1.length == 1 ? c[a] : ("00" + c[a]).substr(("" + c[a]).length));
    }
  }
  return b;
};
function getLocalTime(a) {
  if (a === undefined || a === null) {
    return "-";
  }
  a = a.toString();
  if (a.length > 10) {
    a = a.substring(0, 10);
  }
  var num = parseInt(a);
  if (isNaN(num)) {
    return "-";
  }
  return new Date(num * 1000).format("yyyy/MM/dd hh:mm:ss");
}

//获取符合当前时间的高亮时间字符串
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
        if (i + 1 < fileParts.length && fileParts[i + 1] === currParts[i + 1]) {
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
function getFormatTime(tm, format) {
  if (format == undefined) format = "yyyy/MM/dd hh:mm:ss";
  tm = tm.toString();
  if (tm.length > 10) {
    tm = tm.substring(0, 10);
  }
  var data = new Date(parseInt(tm) * 1000);
  var o = {
    "M+": data.getMonth() + 1,
    //month
    "d+": data.getDate(),
    //day
    "h+": data.getHours(),
    //hour
    "m+": data.getMinutes(),
    //minute
    "s+": data.getSeconds(),
    //second
    "q+": Math.floor((data.getMonth() + 3) / 3),
    //quarter
    "S": data.getMilliseconds() //millisecond
  };
  if (/(y+)/.test(format)) format = format.replace(RegExp.$1, (data.getFullYear() + "").substr(4 - RegExp.$1.length));
  for (var k in o) if (new RegExp("(" + k + ")").test(format)) format = format.replace(RegExp.$1, RegExp.$1.length == 1 ? o[k] : ("00" + o[k]).substr(("" + o[k]).length));
  return format;
}
function changePathCallback(default_dir, callback) {
  var c = layer.open({
    type: 1,
    area: "650px",
    title: lan && lan.public && t('public.select_path') || '选择目录',
    closeBtn: 1,
    shift: 5,
    shadeClose: false,
    content: "<div class='changepath'>\
			<div class='path-top'>\
				<button type='button' class='btn btn-default btn-sm' onclick='backFile()'>\
					<span class='glyphicon glyphicon-share-alt'></span>" + (lan && lan.public && t('public.back') || '返回') + "\
				</button>\
				<div class='place' id='PathPlace'>" + (lan && lan.public && t('public.curr_path') || '当前路径：') + "<span></span></div>\
			</div>\
			<div class='path-con'>\
				<div class='path-con-left'>\
					<dl><dt id='changecomlist' onclick='backMyComputer()'>" + (lan && lan.public && t('public.server') || '服务器') + "</dt></dl>\
				</div>\
				<div class='path-con-right'>\
					<ul class='default' id='computerDefautl'></ul>\
					<div class='file-list divtable'>\
						<table class='table table-hover' style='border:0 none'>\
							<thead>\
								<tr class='file-list-head'>\
									<th width='40%'>" + (lan && lan.public && t('public.file_name') || '文件名') + "</th>\
									<th width='20%'>" + (lan && lan.public && t('public.time') || '修改时间') + "</th>\
									<th width='10%'>" + (lan && lan.files && t('files.permission') || '权限') + "</th>\
									<th width='10%'>" + (lan && lan.public && t('public.owner') || '所有者') + "</th>\
									<th width='10%'></th>\
								</tr>\
							</thead>\
							<tbody id='tbody' class='list-list'></tbody>\
						</table>\
					</div>\
				</div>\
			</div>\
		</div>\
		<div class='getfile-btn' style='margin-top:0'>\
			<button type='button' class='btn btn-default btn-sm pull-left' onclick='createFolder()'>" + (lan && lan.public && t('public.create_folder') || '新建文件夹') + "</button>\
			<button type='button' class='btn btn-danger btn-sm mr5 btn-close'>" + (lan && lan.public && t('public.close') || '关闭') + "</button>\
			<button type='button' class='btn btn-success btn-sm btn-choose'>" + (lan && lan.public && t('public.select') || '选择') + "</button>\
		</div>",
    success: function (layero, layer_index) {
      $('.btn-close').on('click', function () {
        layer.close(layer_index);
      });
      $('.btn-choose').on('click', function () {
        var a = $("#PathPlace").find("span").text();
        a = a.replace(new RegExp(/(\\)/g), "/");
        a_len = a.length;
        if (a[a_len - 1] == '/') {
          a = a.substr(0, a_len - 1);
        }
        callback(a);
        layer.close(layer_index);
      });
    }
  });
  getDiskList(default_dir);
  activeDisk();
}
function changePath(d) {
  setCookie('SetId', d);
  setCookie('SetName', '');
  var c = layer.open({
    type: 1,
    area: "650px",
    title: lan && lan.public && t('public.select_path') || '选择目录',
    closeBtn: 1,
    shift: 5,
    shadeClose: false,
    content: "<div class='changepath'>\
			<div class='path-top'>\
				<button type='button' class='btn btn-default btn-sm' onclick='backFile()'><span class='glyphicon glyphicon-share-alt'></span>" + (lan && lan.public && t('public.back') || '返回') + "</button>\
				<div class='place' id='PathPlace'>" + (lan && lan.public && t('public.curr_path') || '当前路径：') + "<span></span></div>\
			</div>\
			<div class='path-con'>\
				<div class='path-con-left'><dl><dt id='changecomlist' onclick='backMyComputer()'>" + (lan && lan.public && t('public.server') || '服务器') + "</dt></dl></div>\
				<div class='path-con-right'>\
					<ul class='default' id='computerDefautl'></ul>\
					<div class='file-list divtable'>\
						<table class='table table-hover' style='border:0 none'>\
							<thead>\
								<tr class='file-list-head'>\
									<th width='40%'>" + (lan && lan.public && t('public.file_name') || '文件名') + "</th>\
									<th width='20%'>" + (lan && lan.public && t('public.time') || '修改时间') + "</th>\
									<th width='10%'>" + (lan && lan.files && t('files.permission') || '权限') + "</th>\
									<th width='10%'>" + (lan && lan.public && t('public.owner') || '所有者') + "</th>\
									<th width='10%'></th>\
								</tr>\
							</thead>\
							<tbody id='tbody' class='list-list'></tbody>\
						</table>\
					</div>\
				</div>\
			</div>\
		</div>\
		<div class='getfile-btn' style='margin-top:0'>\
			<button type='button' class='btn btn-default btn-sm pull-left' onclick='createFolder()'>" + (lan && lan.public && t('public.create_folder') || '新建文件夹') + "</button>\
			<button type='button' class='btn btn-danger btn-sm mr5' onclick=\"layer.close(getCookie('changePath'))\">" + (lan && lan.public && t('public.close') || '关闭') + "</button>\
			<button type='button' class='btn btn-success btn-sm' onclick='getfilePath()'>" + (lan && lan.public && t('public.select') || '选择') + "</button>\
		</div>"
  });
  setCookie("changePath", c);
  var b = $("#" + d).val();
  tmp = b.split(".");
  if (tmp[tmp.length - 1] == "gz") {
    tmp = b.split("/");
    b = "";
    for (var a = 0; a < tmp.length - 1; a++) {
      b += "/" + tmp[a];
    }
    setCookie("SetName", tmp[tmp.length - 1]);
  }
  b = b.replace(/\/\//g, "/");
  getDiskList(b);
  activeDisk();
}
function getDiskList(b) {
  var d = "";
  var a = "";
  var c = "path=" + b + "&disk=True&row=1000";
  $.post("/files/get_dir", c, function (h) {
    // console.log(h);
    // if(h.dir != undefined) {
    // 	for(var f = 0; f < h.dir.length; f++) {
    // 		a += "<dd onclick=\"getDiskList('" + h.dir[f].path + "')\"><span class='glyphicon glyphicon-hdd'></span>&nbsp;" + h.dir[f].path + "</dd>";
    // 	}
    // 	$("#changecomlist").html(a);
    // }
    for (var f = 0; f < h.dir.length; f++) {
      var g = h.dir[f].split(";");
      var e = g[0];
      if (isChineseChar(e)) {
        if (e.length > 10) {
          e = e.substring(0, 10) + "...";
        }
      } else {
        if (e.length > 20) {
          e = e.substring(0, 20) + "...";
        }
      }
      d += "<tr>\
				<td class='folder-link' data-path='" + h.path + "/" + g[0] + "' title='" + g[0] + "'>\
					<span class='glyphicon glyphicon-folder-open'></span>" + e + "</td><td>" + getMatchTime(g[2]) + "</td>\
				<td>" + g[3] + "</td>\
				<td>" + g[4] + "</td>\
				<td><span class='delfile-btn' data-path='" + h.path + "/" + g[0] + "'>X</span></td>\
			</tr>";
    }
    if (h.files != null && h.files != "") {
      for (var f = 0; f < h.files.length; f++) {
        var g = h.files[f].split(";");
        var e = g[0];
        if (isChineseChar(e)) {
          if (e.length > 10) {
            e = e.substring(0, 10) + "...";
          }
        } else {
          if (e.length > 20) {
            e = e.substring(0, 20) + "...";
          }
        }
        d += "<tr>\
					<td title='" + g[0] + "'><span class='glyphicon glyphicon-file'></span>" + e + "</td>\
					<td>" + getMatchTime(g[2]) + "</td>\
					<td>" + g[3] + "</td>\
					<td>" + g[4] + "</td>\
					<td></td>\
				</tr>";
      }
    }
    $(".default").hide();
    $(".file-list").show();
    $("#tbody").html(d);
    if (h.path.substr(h.path.length - 1, 1) != "/") {
      h.path += "/";
    }
    $("#PathPlace").find("span").html(h.path);
    activeDisk();
    return;
  }, 'json');
}
function createFolder() {
  var a = YfI18n.renderTemplateToString(window.YF_TPL && window.YF_TPL.newFolderRow || '<tr><td colspan="2"><span class="glyphicon glyphicon-folder-open"></span><input id="newFolderName" class="newFolderName" type="text" value=""></td><td colspan="3"><button id="nameOk" type="button" class="btn btn-success btn-sm nameOk" data-i18n="public.confirm"></button>&nbsp;&nbsp;<button id="nameNOk" type="button" class="btn btn-default btn-sm nameNOk" data-i18n="public.cancel"></button></td></tr>');
  if ($("#tbody tr").length == 0) {
    $("#tbody").append(a);
  } else {
    $("#tbody tr:first-child").before(a);
  }
  $(".newFolderName").trigger('focus');
}
function newDelFile(c) {
  var a = $("#PathPlace").find("span").text();
  newTxt = c.replace(new RegExp(/(\/\/)/g), "/");
  var b = "path=" + newTxt + "&empty=True";
  $.post("/files/delete_dir", b, function (d) {
    if (d.status == true) {
      layer.msg(d.msg, {
        icon: 1
      });
    } else {
      layer.msg(d.msg, {
        icon: 2
      });
    }
    getDiskList(a);
  }, 'json');
}
function activeDisk() {
  var a = $("#PathPlace").find("span").text().substring(0, 1);
  switch (a) {
    case "C":
      $(".path-con-left dd:nth-of-type(1)").css("background", "#eee").siblings().removeAttr("style");
      break;
    case "D":
      $(".path-con-left dd:nth-of-type(2)").css("background", "#eee").siblings().removeAttr("style");
      break;
    case "E":
      $(".path-con-left dd:nth-of-type(3)").css("background", "#eee").siblings().removeAttr("style");
      break;
    case "F":
      $(".path-con-left dd:nth-of-type(4)").css("background", "#eee").siblings().removeAttr("style");
      break;
    case "G":
      $(".path-con-left dd:nth-of-type(5)").css("background", "#eee").siblings().removeAttr("style");
      break;
    case "H":
      $(".path-con-left dd:nth-of-type(6)").css("background", "#eee").siblings().removeAttr("style");
      break;
    default:
      $(".path-con-left dd").removeAttr("style");
  }
}
function backMyComputer() {
  // $(".default").show();
  // $(".file-list").hide();
  // $("#PathPlace").find("span").html("");
  // activeDisk();
  return;
}
function backFile() {
  var c = $("#PathPlace").find("span").text();
  if (c.substr(c.length - 1, 1) == "/") {
    c = c.substr(0, c.length - 1);
  }
  var d = c.split("/");
  var a = "";
  if (d.length > 1) {
    var e = d.length - 1;
    for (var b = 0; b < e; b++) {
      a += d[b] + "/";
    }
    getDiskList(a.replace("//", "/"));
  } else {
    a = d[0];
  }
  if (d.length == 1) {}
}
function getfilePath() {
  var a = $("#PathPlace").find("span").text();
  a = a.replace(new RegExp(/(\\)/g), "/");
  a_len = a.length;
  if (a[a_len - 1] == '/') {
    a = a.substr(0, a_len - 1);
  }
  $("#" + getCookie("SetId")).val(a + getCookie("SetName"));
  layer.close(getCookie("changePath"));
  return a;
}
function setCookie(a, c) {
  var b = 30;
  var d = new Date();
  d.setTime(d.getTime() + b * 24 * 60 * 60 * 1000);
  document.cookie = a + "=" + escape(c) + ";path=/;expires=" + d.toGMTString();
}
function getCookie(b) {
  var a,
    c = new RegExp("(^| )" + b + "=([^;]*)(;|$)");
  if (a = document.cookie.match(c)) {
    return unescape(a[2]);
  } else {
    return null;
  }
}
function autoHeight() {
  var a = $("body").height() - 40;
  $(".main-content").css("min-height", a);
}
function showMsg(msg, callback, icon, time) {
  if (typeof time == 'undefined') {
    time = 2000;
  }
  if (typeof icon == 'undefined') {
    icon = {};
  }
  var loadT = layer.msg(msg, icon);
  setTimeout(function () {
    layer.close(loadT);
    if (typeof callback == 'function') {
      callback();
    }
  }, time);
}
function openPath(a) {
  setCookie("open_dir_path", a);
  window.location.href = "/files/index";
}
function onlineEditFile(k, f, callback) {
  if (k != 0) {
    var l = $("#PathPlace input").val();
    var h = encodeURIComponent($("#textBody").val());
    var a = $("select[name=encoding]").val();
    var loadT = layer.msg(t('public.saving_please_wait', '正在保存，请稍候...'), {
      icon: 16,
      time: 0
    });
    $.post("/files/save_body", "data=" + h + "&path=" + encodeURIComponent(f) + "&encoding=" + a, function (data) {
      if (k == 1) {
        layer.close(loadT);
      }
      layer.msg(data.msg, {
        icon: data.status ? 1 : 2
      });
      if (data.status && typeof callback == 'function') {
        callback(k, f);
      }
    }, 'json');
    return;
  }
  var g = f.split(".");
  var b = g[g.length - 1];
  var d;
  switch (b) {
    case "html":
      var j = {
        name: "htmlmixed",
        scriptTypes: [{
          matches: /\/x-handlebars-template|\/x-mustache/i,
          mode: null
        }, {
          matches: /(text|application)\/(x-)?vb(a|script)/i,
          mode: "vbscript"
        }]
      };
      d = j;
      break;
    case "htm":
      var j = {
        name: "htmlmixed",
        scriptTypes: [{
          matches: /\/x-handlebars-template|\/x-mustache/i,
          mode: null
        }, {
          matches: /(text|application)\/(x-)?vb(a|script)/i,
          mode: "vbscript"
        }]
      };
      d = j;
      break;
    case "js":
      d = "text/javascript";
      break;
    case "json":
      d = "application/ld+json";
      break;
    case "css":
      d = "text/css";
      break;
    case "php":
      d = "application/x-httpd-php";
      break;
    case "tpl":
      d = "application/x-httpd-php";
      break;
    case "xml":
      d = "application/xml";
      break;
    case "sql":
      d = "text/x-sql";
      break;
    case "conf":
      d = "text/x-nginx-conf";
      break;
    case "py":
      d = "text/x-python";
      break;
    case "sh":
    case "bash":
      d = "text/x-sh";
      break;
    case "md":
      d = "text/x-markdown";
      break;
    case "yaml":
    case "yml":
      d = "text/x-yaml";
      break;
    case "ini":
      d = "text/x-ini";
      break;
    default:
      var j = {
        name: "htmlmixed",
        scriptTypes: [{
          matches: /\/x-handlebars-template|\/x-mustache/i,
          mode: null
        }, {
          matches: /(text|application)\/(x-)?vb(a|script)/i,
          mode: "vbscript"
        }]
      };
      d = j;
  }
  var codding = ["utf-8", "GBK", "GB2312", "BIG5"];
  var code_mirror = null;
  var code_timer = null;
  function getBody(callback) {
    $.post("/files/get_body", "path=" + encodeURIComponent(f), function (rdata) {
      if (typeof callback == 'function') {
        callback(rdata);
      }
    }, 'json');
  }
  function renderBody(callback) {
    getBody(function (rdata) {
      if (rdata.status === false) {
        layer.close(r);
        layer.msg(rdata.msg, {
          icon: 5
        });
        return;
      }
      if (typeof callback == 'function') {
        callback(rdata);
      }
      var coding_html = "";
      for (var p = 0; p < codding.length; p++) {
        var coding_selected = rdata.data.encoding == codding[p] ? "selected" : "";
        coding_html += '<option value="' + codding[p] + '" ' + coding_selected + ">" + codding[p] + "</option>";
      }
      $("select[name=encoding]").html(coding_html);
    });
  }
  var r = layer.open({
    type: 1,
    shift: 5,
    closeBtn: 1,
    area: ["90%", "90%"],
    btn: ['<span class="glyphicon glyphicon-floppy-disk"></span> ' + t('public.save_1', '保存'), '<span class="glyphicon glyphicon-refresh"></span> ' + t('public.refresh_1', '刷新')],
    title: t('public.edit_online', '在线编辑') + ' [' + f + ']',
    shade: 0.0000001,
    content: (window.YfI18n && YfI18n.renderTemplateToString && window.YF_TPL && YF_TPL.onlineEdit
      ? YfI18n.renderTemplateToString(YF_TPL.onlineEdit)
      : '<form class="bt-form pd20"><div class="line"><p style="color:red;margin-bottom:10px">' + t('public.editor_tip', '提示：Ctrl+F 搜索关键字，Ctrl+G 查找下一个，Ctrl+S 保存，Ctrl+H 查找替换!') + '<select class="bt-input-text" name="encoding" style="width: 74px;position: absolute;top: 31px;right: 19px;height: 22px;z-index: 9999;border-radius: 0;"><option value="utf-8" selected>utf-8</option></select></p><textarea class="mCustomScrollbar bt-input-text" id="textBody" style="width:100%;margin:0 auto;line-height: 1.8;position: relative;top: 10px;"></textarea></div></form>'),
    success: function (layero) {
      $(layero).hide();
      var layer_id = $(layero).attr('id').replace("layui-layer", "");
      var loading = layer.msg(t('public.loading_the_file_please', '正在读取文件，请稍候...'), {
        icon: 16,
        time: 0
      });
      renderBody(function (rdata) {
        $('#layui-layer-shade' + layer_id).css('opacity', 0.3);
        $(layero).show();
        layer.close(loading);
        $("#textBody").text(rdata.data.data);
        var q = $(window).height() * 0.9;
        $("#textBody").height(q - 190);
        code_mirror = CodeMirror.fromTextArea(document.getElementById("textBody"), {
          extraKeys: {
            "Ctrl-F": function (cm) {
              showAdvancedSearchDialog(cm, false);
            },
            "Ctrl-H": function (cm) {
              showAdvancedSearchDialog(cm, true);
            },
            "Ctrl-/": "toggleComment",
            "Ctrl-S": function () {
              $("#textBody").text(code_mirror.getValue());
              onlineEditFile(2, f, callback);
              code_mirror.markClean();
              layero.find('.layui-layer-btn0 .cm-dirty-mark').remove();
            },
            "Cmd-S": function () {
              $("#textBody").text(code_mirror.getValue());
              onlineEditFile(2, f, callback);
              code_mirror.markClean();
              layero.find('.layui-layer-btn0 .cm-dirty-mark').remove();
            }
          },
          mode: d,
          lineNumbers: true,
          matchBrackets: true,
          matchtags: true,
          autoMatchParens: true
        });
        code_mirror.focus();
        code_mirror.setSize("auto", q - 180);
        $(window).on('resize', function () {
          var q = $(window).height() * 0.9;
          code_mirror.setSize("auto", q - 180);
        });

        // 自动刷新滑块
        var toggleHtml = '<div class="auto-refresh-toggle" style="position: absolute; bottom: 12px; left: 15px; display: flex; align-items: center; height: 28px; padding: 0 12px; border-radius: 14px; cursor: pointer; user-select: none; transition: all 0.3s; background: transparent; z-index: 10000;">\
          <div class="toggle-track" style="width: 36px; height: 18px; border: 1px solid #ccc; border-radius: 10px; position: relative; margin-right: 8px; transition: all 0.3s; background: #fff;">\
            <div class="toggle-thumb" style="width: 14px; height: 14px; border: 1px solid #ccc; background: #fff; border-radius: 50%; position: absolute; top: 1px; right: 2px; transition: all 0.3s;"></div>\
          </div>\
          <span class="toggle-text" style="color: #999; font-size: 14px; transition: all 0.3s;">' + t('public.auto_refresh', '自动刷新') + '</span>\
        </div>';
        layero.append(toggleHtml);
        layero.find('.auto-refresh-toggle').on('click', function () {
          var $track = $(this).find('.toggle-track');
          var $thumb = $(this).find('.toggle-thumb');
          var $text = $(this).find('.toggle-text');
          var isActive = $(this).hasClass('active');
          if (isActive) {
            // 关闭自动刷新
            $(this).removeClass('active');
            $(this).css('background', 'transparent');
            $track.css({
              'border-color': '#ccc',
              'background': '#fff'
            });
            $thumb.css({
              'border-color': '#ccc',
              'right': '2px',
              'background': '#fff'
            });
            $text.css('color', '#999');
            clearInterval(code_timer);
          } else {
            // 开启自动刷新
            $(this).addClass('active');
            $(this).css('background', '#5FB878');
            $track.css({
              'border-color': '#fff',
              'background': 'transparent'
            });
            $thumb.css({
              'border-color': '#fff',
              'right': '18px',
              'background': '#fff'
            });
            $text.css('color', '#fff');
            code_timer = setInterval(function () {
              renderBody(function (rdata) {
                code_mirror.setValue(rdata.data.data);
                var scrollInfo = code_mirror.getScrollInfo();
                code_mirror.scrollTo(null, scrollInfo.height);
              });
            }, 5000);
          }
        });

        // 调整刷新按钮的背景色，并增加两个按钮之间的间距
        layero.find('.layui-layer-btn1').css({
          'background-color': '#7488bf',
          'border-color': '#7488bf',
          'color': '#fff',
          'margin-right': '15px'
        });
        code_mirror.on("change", function (cm) {
          var saveBtn = layero.find('.layui-layer-btn0');
          if (!cm.isClean()) {
            if (saveBtn.find('.cm-dirty-mark').length === 0) {
              saveBtn.append('<span class="cm-dirty-mark" style="display:inline-block; width:16px; height:16px; line-height:16px; text-align:center; border-radius:50%; background-color:#f58f00; color:#000; font-weight:bold; font-size:13px; margin-left:4px; vertical-align:middle; position:relative; top:-1px;">!</span>');
            }
          } else {
            saveBtn.find('.cm-dirty-mark').remove();
          }
        });
      });
    },
    end: function () {
      clearInterval(code_timer);
    },
    cancel: function (index, layero) {
      if (!code_mirror.isClean()) {
        layer.confirm(lan && lan.public && t('public.the_file_has_been') || "", {
          title: lan && lan.public && t('public.friendly_reminder') || "",
          icon: 0,
          btn: ['<span class="glyphicon glyphicon-remove"></span> ' + (lan && lan.public && t('public.do_not_save') || '不保存'), '<span class="glyphicon glyphicon-floppy-disk"></span> ' + (lan && lan.public && t('public.save_2') || '保存')],
          success: function (confirmLayero) {
            var outerSaveColor = layero.find('.layui-layer-btn0').css('background-color') || '#20a53a';
            var outerSaveBorder = layero.find('.layui-layer-btn0').css('border-color') || '#20a53a';
            confirmLayero.find('.layui-layer-btn').css({
              'display': 'flex',
              'justify-content': 'space-between',
              'padding': '10px 25px'
            });
            confirmLayero.find('.layui-layer-btn0').css({
              'border-color': '#a9a9a9',
              'background-color': '#a9a9a9',
              'color': '#fff'
            });
            confirmLayero.find('.layui-layer-btn1').css({
              'border-color': outerSaveBorder,
              'background-color': outerSaveColor,
              'color': '#fff',
              'margin-left': '0'
            });
          }
        }, function (confirmIndex) {
          layer.close(confirmIndex);
          layer.close(index);
        }, function (confirmIndex) {
          $("#textBody").text(code_mirror.getValue());
          onlineEditFile(1, f, callback);
          code_mirror.markClean();
          layer.close(confirmIndex);
          layer.close(index);
        });
        return false;
      }
    },
    yes: function (index, layero) {
      $("#textBody").text(code_mirror.getValue());
      onlineEditFile(1, f, callback);
      code_mirror.markClean();
      layero.find('.layui-layer-btn0 .cm-dirty-mark').remove();
    },
    btn2: function () {
      var loading_refresh = layer.msg(lan && lan.public && t('public.refreshing_please_wait') || "", {
        icon: 16,
        time: 0
      });
      renderBody(function (rdata) {
        layer.close(loading_refresh);
        code_mirror.setValue(rdata.data.data);
      });
      return false;
    }
  });
}
function divcenter() {
  $(".layui-layer").css("position", "absolute");
  var c = $(window).width();
  var b = $(".layui-layer").outerWidth();
  var g = $(window).height();
  var f = $(".layui-layer").outerHeight();
  var a = (c - b) / 2;
  var e = (g - f) / 2 > 0 ? (g - f) / 2 : 10;
  var d = $(".layui-layer").offset().left - $(".layui-layer").position().left;
  var h = $(".layui-layer").offset().top - $(".layui-layer").position().top;
  a = a + $(window).scrollLeft() - d;
  e = e + $(window).scrollTop() - h;
  $(".layui-layer").css("left", a + "px");
  $(".layui-layer").css("top", e + "px");
}
function copyText(value) {
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(value).then(function () {
      layer.msg(lan && lan.public && t('public.copied_successfully') || "", {
        icon: 1,
        time: 2000
      });
    }).catch(function () {
      layer.msg(lan && lan.public && t('public.copy_failed_browser_is') || "", {
        icon: 2,
        time: 2000
      });
    });
  } else {
    var textArea = document.createElement("textarea");
    textArea.value = value;
    textArea.style.top = "0";
    textArea.style.left = "0";
    textArea.style.position = "fixed";
    document.body.appendChild(textArea);
    textArea.focus();
    textArea.select();
    try {
      var successful = document.execCommand('copy');
      if (successful) {
        layer.msg(lan && lan.public && t('public.copied_successfully_1') || "", {
          icon: 1,
          time: 2000
        });
      } else {
        layer.msg(lan && lan.public && t('public.copy_failed_browser_is_1') || "", {
          icon: 2,
          time: 2000
        });
      }
    } catch (err) {
      layer.msg(lan && lan.public && t('public.copy_failed_browser_is_2') || "", {
        icon: 2,
        time: 2000
      });
    }
    document.body.removeChild(textArea);
  }
}
function copyPass(value) {
  if (value == '') {
    layer.msg(lan && lan.public && t('public.blank_cannot_be_copied') || "", {
      icon: 2,
      time: 2000
    });
    return;
  }
  copyText(value);
}
function isChineseChar(b) {
  var a = /[\u4E00-\u9FA5\uF900-\uFA2D]/;
  return a.test(b);
}

// ============================================================
// safeMessage 的 HTML 安全层
// ------------------------------------------------------------
// 背景：safeMessage 的 title 与正文最终都以 HTML 形式注入 layer 弹窗
//   （layer.js: '<div class="layui-layer-title">' + title + '</div>'，
//    content 亦走 innerHTML）。而正文里既有「有意的排版标签」
//   （调用方传入的 <a style="color:red;">…</a>、文件覆盖提示表格、
//     站点删除的选项块），也有「用户可控数据」
//   （容器名 / 库名 / 站点名 / 文件名 / IP）。
//   两者在调用点已拼成一个字符串，函数内部无法再区分，
//   因此这里采用**白名单净化**：只放行已知安全的标签与属性，
//   其余一律转义为纯文本 —— 既堵住 XSS，又保住既有样式。
//
// 为什么不用黑名单（过滤 script / on*）：黑名单永远漏 —— 大小写变形、
//   注释拆分、实体编码、SVG/MathML 命名空间、<img src=x onerror=…> 等。
//   白名单的失效方向是「多转义一段文本」，而不是「放行一段脚本」。
//
// 有意不做：
//   - 不放行 href / src / action / formaction / xlink:href 等可携带协议的属性
//     （javascript: / data: 的绕过手法太多；safeMessage 目前也不需要链接）
//   - 不放行 script / style / iframe / object / embed / svg / math / link / meta
//   - 不引入 DOMPurify 等外部依赖（面板前端是纯静态文件，无打包构建）
// ============================================================

// 转义为纯文本。**保留已成形的实体**（&lt; &nbsp; &#39; …）不重复转义，
// 否则 renderFileOverwriteHtml 里用于显示「<=」的 &lt;= 会变成字面 "&lt;="。
function yfMsgEscape(s) {
  if (s == null) return '';
  return String(s)
    .replace(/&(?!(?:[a-zA-Z][a-zA-Z0-9]{1,31}|#\d{1,7}|#[xX][0-9a-fA-F]{1,6});)/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// 严格档：用于 title 与正文（这两处会混入用户可控数据）
var YF_MSG_TAGS = ('a,span,div,p,br,hr,b,strong,i,em,u,s,small,sub,sup,code,pre,mark,font,'
  + 'blockquote,ul,ol,li,dl,dt,dd,table,thead,tbody,tfoot,tr,th,td,caption,'
  + 'h1,h2,h3,h4,h5,h6').split(',');
var YF_MSG_ATTRS = 'style,class,title,colspan,rowspan'.split(',');
// 宽松档：仅用于第 4 参「附加 HTML」。当前唯一调用方 site.js 传的是静态选项块，
// 需要 label/input 与 id/name 供页面脚本绑定 #delpath。
// 之所以分两档：正文/标题会混入用户数据，不允许凭空造出表单控件
// （<input id="toSubmit"> 可造成 DOM clobbering，干扰弹窗自身的按钮绑定）。
var YF_MSG_TAGS_EXT = YF_MSG_TAGS.concat(['label', 'input']);
var YF_MSG_ATTRS_EXT = YF_MSG_ATTRS.concat(['id', 'name', 'type', 'value', 'for',
  'checked', 'disabled', 'readonly', 'placeholder', 'maxlength', 'size']);

// 找到与 < 配对的 >，跳过引号内的 >（如 style="a>b"）
function yfMsgTagEnd(s, lt) {
  var q = null;
  for (var i = lt + 1; i < s.length; i++) {
    var ch = s.charAt(i);
    if (q) {
      if (ch === q) q = null;
    } else if (ch === '"' || ch === "'") {
      q = ch;
    } else if (ch === '>') {
      return i;
    }
  }
  return -1;
}

// 解析并重建单个标签：白名单内的按安全形式重写，其余整段转义为文本
function yfMsgCleanTag(raw, tags, attrs) {
  if (raw.indexOf('<!--') === 0) return '';              // 注释（含 IE 条件注释）整体丢弃
  var m = /^<\s*(\/?)\s*([a-zA-Z][a-zA-Z0-9]*)/.exec(raw);
  if (!m) return yfMsgEscape(raw);                       // <!doctype / <?xml … → 当文本
  var name = m[2].toLowerCase();
  if (tags.indexOf(name) < 0) return yfMsgEscape(raw);   // 非白名单标签 → 当文本
  if (m[1] === '/') return '</' + name + '>';

  var out = '<' + name;
  var body = raw.slice(m[0].length);
  var re = /([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*(?:=\s*("[^"]*"|'[^']*'|[^\s"'=<>`]+))?/g;
  var am;
  while ((am = re.exec(body)) !== null) {
    var an = am[1].toLowerCase();
    var av = am[2];
    if (attrs.indexOf(an) < 0) continue;                 // on* / href / src / … 一律丢弃
    if (av === undefined) { out += ' ' + an; continue; }
    if (av.charAt(0) === '"' || av.charAt(0) === "'") av = av.slice(1, -1);
    // style 里的 expression()/url()/javascript: 在老 IE 或某些浏览器可执行；
    // 现代浏览器已无害，但没必要留 —— 一并剥离，使「净化后的 style 不含可执行片段」可断言
    if (an === 'style') {
      av = av.replace(/expression\s*\(/gi, '').replace(/url\s*\(/gi, '').replace(/javascript\s*:/gi, '');
    }
    out += ' ' + an + '="' + yfMsgEscape(av) + '"';
  }
  return out + (/\/\s*>$/.test(raw) ? ' />' : '>');
}

// 白名单净化入口。extended=true 时额外放行表单控件（仅供第 4 参使用）
function yfMsgSanitize(html, extended) {
  if (html == null) return '';
  var tags = extended ? YF_MSG_TAGS_EXT : YF_MSG_TAGS;
  var attrs = extended ? YF_MSG_ATTRS_EXT : YF_MSG_ATTRS;
  var s = String(html);
  var out = '';
  var i = 0;
  while (i < s.length) {
    var lt = s.indexOf('<', i);
    if (lt < 0) { out += yfMsgEscape(s.slice(i)); break; }
    out += yfMsgEscape(s.slice(i, lt));
    var gt = yfMsgTagEnd(s, lt);
    if (gt < 0) { out += yfMsgEscape(s.slice(lt)); break; }  // 未闭合的 < → 当文本
    out += yfMsgCleanTag(s.slice(lt, gt + 1), tags, attrs);
    i = gt + 1;
  }
  return out;
}

function safeMessage(j, h, g, f, checkName) {
  if (f == undefined) {
    f = "";
  }
  var d = Math.round(Math.random() * 9 + 1);
  var c = Math.round(Math.random() * 9 + 1);
  var e = "";
  e = d + c;
  sumtext = d + " + " + c;
  setCookie("vcodesum", e);
  var checkHtml = "";
  var dbNameMsg = t('public.db_name_msg', '请输入数据库名称确认删除:');
  var dbNameErr = t('public.db_name_err', '输入的数据库名称不正确!');
  if (checkName) {
    checkHtml = "<div style='margin-top: 15px; font-size: 14px; color: #d9534f; font-weight: bold; text-align: left;'>" + dbNameMsg + " <input type='text' id='dbNameResult' value='' style='width: 120px; height: 28px; line-height: 28px; border: 1.5px solid #d9534f; border-radius: 8px; padding: 0 8px; color: #444; outline: none; margin-left: 5px; display: inline-block;'></div>";
  }
  // title 会以 HTML 形式注入 .layui-layer-title（layer.js 未做任何转义）→ 同样必须净化。
  // layui 的 title 还支持 false（无标题）与 [文本, 样式] 数组两种形态，需原样保留其语义。
  var safeTitle = j;
  if (typeof j === 'string') {
    safeTitle = yfMsgSanitize(j);
  } else if (j && typeof j === 'object' && typeof j[0] === 'string') {
    safeTitle = [yfMsgSanitize(j[0]), j[1]];
  }
  var mess = layer.open({
    type: 1,
    title: safeTitle,
    area: checkName ? "380px" : "350px",
    closeBtn: 1,
    shadeClose: true,
    content: "<div class='bt-form webDelete pd20 pb70'>\
			<p>" + yfMsgSanitize(h) + "</p>" + yfMsgSanitize(f, true) + "<div class='vcode'>" + t('public.cal_msg', '计算结果：') + "<span class='text'>" + sumtext + "</span>=<input type='number' id='vcodeResult' value=''></div>\
			" + checkHtml + "\
			<div class='bt-form-submit-btn'>\
				<button type='button' class='btn btn-danger btn-sm bt-cancel'>" + t('public.cancel', '取消') + "</button>\
				<button type='button' id='toSubmit' class='btn btn-success btn-sm' >" + t('public.ok', '确定') + "</button></div>\
			</div>"
  });
  $("#vcodeResult").trigger('focus').on('keyup', function (a) {
    if (a.keyCode == 13) {
      $("#toSubmit").click();
    }
  });
  if (checkName) {
    $("#dbNameResult").on('keyup', function (a) {
      if (a.keyCode == 13) {
        $("#toSubmit").click();
      }
    });
  }
  $(".bt-cancel").on('click', function () {
    layer.close(mess);
  });
  $("#toSubmit").on('click', function () {
    var a = $("#vcodeResult").val().replace(/ /g, "");
    if (a == undefined || a == "") {
      layer.msg(lan && lan.public && t('public.please_enter_the_correct') || "");
      return;
    }
    if (a != getCookie("vcodesum")) {
      layer.msg(lan && lan.public && t('public.please_enter_the_correct_1') || "");
      return;
    }
    if (checkName) {
      var b = $("#dbNameResult").val().replace(/ /g, "");
      if (b != checkName) {
        layer.msg(dbNameErr);
        return;
      }
    }
    if (typeof g === 'function') {
      g();
    }
    layer.close(mess);
  });
}
//isAction();

function isAction() {
  hrefs = window.location.href.split("/");
  name = hrefs[hrefs.length - 1];
  if (!name) {
    $("#memuA").addClass("current");
    return;
  }
  $("#memuA" + name).addClass("current");
}
var W_window = $(window).width();
if (W_window <= 980) {
  $(window).on('scroll', function () {
    var a = $(window).scrollTop();
    $(".sidebar-scroll").css({
      position: "absolute",
      top: a
    });
  });
} else {
  $(".sidebar-scroll").css({
    position: "fixed",
    top: "0"
  });
}
$(function () {
  $(".fb-ico").on('mouseenter', function () {
    $(".fb-text").css({
      left: "36px",
      top: 0,
      width: "80px"
    });
  }).on('mouseleave', function () {
    $(".fb-text").css({
      left: 0,
      width: "36px"
    });
  }).on('click', function () {
    $(".fb-text").css({
      left: 0,
      width: "36px"
    });
    $(".zun-feedback-suggestion").show();
  });
  $(".fb-close").on('click', function () {
    $(".zun-feedback-suggestion").hide();
  });
  $(".fb-attitudes li").on('click', function () {
    $(this).addClass("fb-selected").siblings().removeClass("fb-selected");
  });
});
$("#signout").on('click', function () {
  var confirmMsg = (typeof t === 'function') ? t('public.do_you_want_to', '是否要退出御风面板?') : '是否要退出御风面板?';
  var infoTitle = (typeof t === 'function') ? t('public.info', '信息') : '信息';
  var confirmBtn = (typeof t === 'function') ? t('public.confirm', '确定') : '确定';
  var cancelBtn = (typeof t === 'function') ? t('public.cancel', '取消') : '取消';

  layer.confirm(confirmMsg, {
    icon: 3,
    title: infoTitle,
    btn: [confirmBtn, cancelBtn],
    closeBtn: 1
  }, function () {
    try {
      sessionStorage.removeItem('bt_recent_logins_cache');
    } catch (e) {}
    $.post("/do_signout", {}, function (rdata) {
      layer.msg(rdata.msg, {
        icon: 1,
        time: 1000
      }, function () {
        window.location.href = "/logout_success";
      });
    }, 'json');
  });
  return false;
});
var openWindow = null;
var downLoad = null;
var speed = null;
function task() {
  messageBox();
}
function removeTask(b) {
  var a = layer.msg(lan && lan.public && t('public.deleting_please_wait') || "", {
    icon: 16,
    time: 0,
    shade: [0.3, "#000"]
  });
  $.post("/task/remove_task", "id=" + b, function (c) {
    layer.close(a);
    getTaskCount();
    layer.msg(c.msg, {
      icon: c.status ? 1 : 5
    });
  }, 'json').fail(function () {
    getTaskCount();
    layer.msg(t('public.task_close', '任务已取消'), {
      icon: 1
    });
  });
}

// 全局任务计数监听：任务队列「有任务结束」（计数下降）时派发 yf:tasks-changed。
//
// 为什么需要：安装/升级任务是在后台跑的，跑完之后面板里的「已装版本」已经变了，
// 但首页卡片与软件商店里的「新版本」角标来自服务端快照（/plugins/index_list、
// /plugins/list），不重新拉取就会一直挂着——用户会以为升级没生效。这里只用一个
// **通用信号**（计数下降 = 至少一个任务结束），不绑定具体插件。
// 数据源有两处：本文件的 getTaskCount（非首页 6s 轮询）与 index.js 的
// /system/network（首页 3s 轮询，返回 net.task_count）。
window.__yfTaskCountWatcher = { last: null, timer: null };
function yfWatchTaskIdle(count) {
  var w = window.__yfTaskCountWatcher;
  var cur = parseInt(count, 10);
  if (isNaN(cur) || cur < 0) return;
  var prev = w.last;
  w.last = cur;
  if (prev === null || cur >= prev) return;
  // 合并短时间内的连续完成（队列里连跑两个任务时只刷一次）
  clearTimeout(w.timer);
  w.timer = setTimeout(function () {
    try {
      window.dispatchEvent(new CustomEvent('yf:tasks-changed'));
    } catch (e) {}
  }, 800);
}

// 任务结束后重拉软件快照：让「新版本」角标 / 已装版本 / 运行状态立即对齐
(function () {
  // 防空环境：部分沙盒/探针只提供了极简 window对象，没有 addEventListener
  if (!window || typeof window.addEventListener !== 'function') return;
  if (window.__yfTasksChangedBound) return;
  window.__yfTasksChangedBound = true;
  window.addEventListener('yf:tasks-changed', function () {
    if (typeof getSList === 'function' && $('#softList').length > 0) {
      getSList(true);
    }
    if ($('#indexsoft').length > 0) {
      try {
        localStorage.removeItem('index_soft_cache_html');
        localStorage.removeItem('index_soft_cache_html_v3');
      } catch (e) {}
      if (typeof indexListHtml === 'function') {
        indexListHtml();
      } else if (typeof indexSoft === 'function') {
        indexSoft();
      }
    }
  });
})();

//获取任务总数
function getTaskCount() {
  $.get("/task/count?t=" + new Date().getTime(), '', function (data) {
    $(".task").text(data.data);
    yfWatchTaskIdle(data.data);
  }, 'json');
}
getTaskCount();
// 仅在非首页时，启动每 6 秒的任务数轮询（首页已由 index.getData 的高频接口大合并接管，彻底消除了首页并发 API 队头阻塞）
if (!(window.location.pathname === '/' || window.location.pathname === '/index' || window.location.pathname === '')) {
  setInterval(function () {
    if (document.visibilityState !== 'visible') {
      return; // 页面挂在后台，自动暂停高频轮询
    }
    getTaskCount();
  }, 6000);
}
function setSelectChecked(c, d) {
  var a = document.getElementById(c);
  for (var b = 0; b < a.options.length; b++) {
    if (a.options[b].innerHTML == d) {
      a.options[b].selected = true;
      break;
    }
  }
}
function jump() {
  layer.closeAll();
  window.location.href = "/soft";
}
function installTips() {
  $(".fangshi label").on('mouseover', function () {
    var a = $(this).attr("data-title");
    layer.tips(a, this, {
      tips: [1, "#787878"],
      time: 0
    });
  }).on('mouseout', function () {
    $(".layui-layer-tips").remove();
  });
}

function flySlow(a) {
  var taskEl = $("#task");
  var b = taskEl.length ? taskEl.offset() : null;
  var d = $("." + a);
  if (d.length === 0 || !d.offset() || !b) {
    layer.closeAll();
    layer.msg(t('public.task_add', '已添加至任务列表'), {
      icon: 1
    });
    getTaskCount();
    return;
  }
  try {
    var c = $('<span class="yuandian"></span>');
    c.fly({
      start: {
        left: d.offset().left,
        top: d.offset().top
      },
      end: {
        left: b.left + 10,
        top: b.top + 10,
        width: 0,
        height: 0
      },
      speed: 0.65,
      onEnd: function () {
        layer.closeAll();
        layer.msg(t('public.task_add', '已添加至任务列表'), {
          icon: 1
        });
        getTaskCount();
        $('.yuandian').remove();
      }
    });
  } catch (e) {
    layer.closeAll();
    layer.msg(t('public.task_add', '已添加至任务列表'), {
      icon: 1
    });
    getTaskCount();
  }
}
;
function readerTableChecked() {
  $('thead').find('input').off('click').on('click', function () {
    $('tbody').find('tr').each(function (i, obj) {
      var fin = $(this).find('td')[0];
      checked = $(fin).find('input').prop('checked');
      $(fin).find('input').prop('checked', !checked);
    });
  });
}

//检查选中项
function checkSelect() {
  setTimeout(function () {
    var num = $('tbody').find('input[type="checkbox"]:checked').length;
    if (num == 1) {
      $('button[batch="true"]').hide();
      $('button[batch="false"]').show();
    } else if (num > 1) {
      $('button[batch="true"]').show();
      $('button[batch="false"]').show();
    } else {
      $('button[batch="true"]').hide();
      $('button[batch="false"]').hide();
    }
  }, 5);
}

//处理排序
function listOrder(skey, type, obj) {
  or = getCookie('order');
  orderType = 'desc';
  if (or) {
    if (or.split(' ')[1] == 'desc') {
      orderType = 'asc';
    } else if (or.split(' ')[1] == 'asc') {
      orderType = 'none';
    }
  }
  setCookie('order', skey + ' ' + orderType);
  getWeb(1);
  $(obj).find(".glyphicon-triangle-bottom").remove();
  $(obj).find(".glyphicon-triangle-top").remove();
  $(obj).find(".glyphicon-stop").remove();
  if (orderType == 'none') {
    $(obj).append("<span class='glyphicon glyphicon glyphicon-stop' style='margin-left:5px;color:#bbb'></span>");
  } else if (orderType == 'asc') {
    $(obj).append("<span class='glyphicon glyphicon-triangle-bottom' style='margin-left:5px;color:#bbb'></span>");
  } else {
    $(obj).append("<span class='glyphicon glyphicon-triangle-top' style='margin-left:5px;color:#bbb'></span>");
  }
}

//向关联面板提交快捷登录：口令只进 POST body（URL 不含凭据），
//nonce 由源面板现签，目标面板记为一次性、短时效（防重放）
function quickLoginPanel(action, fields) {
  var form = document.createElement('form');
  form.method = 'POST';
  form.action = action;
  form.target = '_blank';
  form.style.display = 'none';
  for (var name in fields) {
    if (!Object.prototype.hasOwnProperty.call(fields, name)) {
      continue;
    }
    var input = document.createElement('input');
    input.type = 'hidden';
    input.name = name;
    input.value = fields[name];
    form.appendChild(input);
  }
  document.body.appendChild(form);
  form.submit();
  // 提交是异步排队执行的，立即摘除可能取消导航，延迟清理
  setTimeout(function () {
    if (form.parentNode) {
      form.parentNode.removeChild(form);
    }
  }, 1000);
}

//获取关联列表
function getPanelList() {
  var con = '';
  $.post("/setting/get_panel_list", function (rdata) {
    if (!rdata.status) {
      return;
    }
    var rdata = rdata.data;
    for (var i = 0; i < rdata.length; i++) {
      con += '<h3 class="mypcip mypcipnew" data-id="' + rdata[i].id + '" style="opacity:.6;cursor: pointer;">\
				<span class="f14 cw">' + rdata[i].title + '</span>\
				<em class="btedit" onclick="bindPanel(0,\'c\',\'' + rdata[i].title + '\',\'' + rdata[i].id + '\',\'' + rdata[i].url + '\',\'' + rdata[i].username + '\',\'\')"></em>\
				</h3>';
    }
    $("#newbtpc").html(con);
    $(".mypcipnew").on('mouseenter', function () {
      $(this).css("opacity", "1");
    }).on('mouseleave', function () {
      $(this).css("opacity", ".6");
    }).on('click', function () {
      // 服务端按需现签登录参数：口令只在提交给目标面板的 POST body 里，
      // 浏览器 URL / 访问日志不再出现凭据（旧机制把 base64(口令) 拼进安全入口 URL）
      var panel_id = $(this).attr("data-id");
      $.post("/setting/get_panel_login", {
        id: panel_id
      }, function (res) {
        if (res && res.status && res.data && res.data.url) {
          quickLoginPanel(res.data.url, res.data.fields || {});
        } else {
          layer.msg((res && res.msg) || t('public.ERROR'), {
            icon: 2
          });
        }
      }, 'json');
    });
    $(".btedit").on('click', function (e) {
      e.stopPropagation();
    });
  }, 'json');
}
getPanelList();

//添加面板快捷登录
function bindPanel(a, type, ip, btid, url, user, pw) {
  var titleName = lan && lan.public && t('public.related_panels') || "";
  if (type == "b") {
    btn = '<button type=\'button\' class=\'btn btn-success btn-sm\' onclick="bindPanel(1,\'b\')">' + t('public.add', '添加') + '</button>';
  } else {
    titleName = t('public.edit_association', '编辑关联') + ip;
    btn = "<button type='button' class='btn btn-default btn-sm' onclick=\"bindPaneldel('" + btid + "')\">" + t('public.delete_1', '删除') + "</button> <button type='button' class='btn btn-success btn-sm' onclick=\"bindPanel(1,'c','" + YfI18n.escapeHtml(ip) + "','" + btid + "')\" style='margin-left:7px'>" + t('public.edit', '修改') + "</button>";
  }
  if (url == undefined) url = "http://";
  if (user == undefined) user = "";
  if (pw == undefined) pw = "";
  if (ip == undefined) ip = "";
  if (a == 1) {
    var gurl = "/setting/add_panel_info";
    var btaddress = $("#btaddress").val();
    if (!btaddress.match(/^(http|https)+:\/\/([\w-]+\.)+[\w-]+:\d+/)) {
      layer.msg((t('public.panel_address_format_err', '面板地址格式不正确，示例：http://192.168.0.1:8888') || '面板地址格式不正确，示例：http://192.168.0.1:8888'), {
        icon: 5,
        time: 5000
      });
      return;
    }
    var btuser = encodeURIComponent($("#btuser").val());
    var btpassword = encodeURIComponent($("#btpassword").val());
    var bttitle = $("#bttitle").val();
    var data = "title=" + bttitle + "&url=" + encodeURIComponent(btaddress) + "&username=" + btuser + "&password=" + btpassword;
    // 编辑场景（type=c）密码留空表示不修改，不再强制必填
    if (btaddress == "" || btuser == "" || bttitle == "" || (btpassword == "" && type != "c")) {
      layer.msg(t('public.panel_err_empty', '所有字段均不能为空'), {
        icon: 8
      });
      return;
    }
    if (type == "c") {
      gurl = "/setting/set_panel_info";
      data = data + "&id=" + btid;
    }
    $.post(gurl, data, function (b) {
      if (b.status) {
        layer.closeAll();
        layer.msg(b.msg, {
          icon: 1
        });
        getPanelList();
      } else {
        layer.msg(b.msg, {
          icon: 2
        });
      }
    }, 'json');
    return;
  }
  layer.open({
    type: 1,
    area: "400px",
    title: titleName,
    closeBtn: 1,
    shift: 5,
    shadeClose: false,
    content: (window.YfI18n && YfI18n.renderTemplateToString && window.YF_TPL && YF_TPL.panelBind ? YfI18n.renderTemplateToString(YF_TPL.panelBind, {panel_url: YfI18n.escapeHtml(url), panel_user: YfI18n.escapeHtml(user), panel_pwd: YfI18n.escapeHtml(pw), panel_title: YfI18n.escapeHtml(ip), html_btns: btn}) : '<div class="bt-form pd20 pb70"><div class="line"><span class="tname">' + t('public.panel_address','面板地址') + '</span><div class="info-r"><input class="bt-input-text" type="text" name="btaddress" id="btaddress" value="' + YfI18n.escapeHtml(url) + '" style="width:100%"></div></div><div class="line"><span class="tname">' + t('public.username','用户名') + '</span><div class="info-r"><input class="bt-input-text" type="text" name="btuser" id="btuser" value="' + YfI18n.escapeHtml(user) + '" style="width:100%"></div></div><div class="line"><span class="tname">' + t('public.password','密码') + '</span><div class="info-r"><input class="bt-input-text" type="password" name="btpassword" id="btpassword" value="' + YfI18n.escapeHtml(pw) + '" style="width:100%"></div></div><div class="line"><span class="tname">' + t('public.notes','备注') + '</span><div class="info-r"><input class="bt-input-text" type="text" name="bttitle" id="bttitle" value="' + YfI18n.escapeHtml(ip) + '" style="width:100%"></div></div><div class="line"><ul class="help-info-text c7"><li>' + t('public.bind_panel_help_1') + '</li><li>' + t('public.bind_panel_help_2') + '</li><li><font style="color:red">' + t('public.bind_panel_help_3') + '</font></li></ul></div><div class="bt-form-submit-btn"><button type="button" class="btn btn-danger btn-sm" onclick="layer.closeAll()">' + t('public.close','关闭') + '</button> ' + btn + '</div></div>'),
    success: function () {
      $("#btaddress").on("input", function () {
        var str = $(this).val();
        var isip = /([\w-]+\.){2,6}\w+/;
        var iptext = str.match(isip);
        if (iptext) {
          var bttitle_val = $("#bttitle").val();
          if (bttitle_val == '') {
            $("#bttitle").val(iptext[0]);
          }
        }
      }).on('blur', function () {
        var str = $(this).val();
        var isip = /([\w-]+\.){2,6}\w+/;
        var iptext = str.match(isip);
        if (iptext) {
          var bttitle_val = $("#bttitle").val();
          if (bttitle_val == '') {
            $("#bttitle").val(iptext[0]);
          }
        }
      });
    }
  });
}
//删除快捷登录
function bindPaneldel(id) {
  $.post("/setting/del_panel_info", "id=" + id, function (rdata) {
    layer.closeAll();
    layer.msg(rdata.msg, {
      icon: rdata.status ? 1 : 2
    });
    getPanelList();
  }, 'json');
}
function getSpeed(sele) {
  var $elem = $(sele);
  // 核心防御：若当前进度容器不存在于 DOM 中（例如弹窗已关闭、操作已完成），立刻终止递归轮询，防止僵尸轮询与内存泄漏
  if (!$elem || $elem.length === 0) {
    return;
  }
  $.get('/files/get_speed', function (data) {
    // 再次确认容器是否仍在 DOM 中（网络请求返回期间弹窗可能已被关闭）
    if ($(sele).length === 0) {
      return;
    }
    var speed = (data && typeof data === 'object' && 'data' in data) ? data['data'] : data;
    if (!speed || speed.title === null || typeof speed.title === 'undefined') {
      setTimeout(function () {
        getSpeed(sele);
      }, yfVisible() ? 1000 : 3000);
      return;
    }
    var mspeed = '';
    if (speed.speed > 0) {
      mspeed = '<span class="pull-right">' + toSize(speed.speed) + '/s</span>';
    }
    var body = '<p>' + speed.title + ' <img src="/static/img/ing.gif"></p>\
		<div class="bt-progress"><div class="bt-progress-bar" style="width:' + speed.progress + '%"><span class="bt-progress-text">' + speed.progress + '%</span></div></div>\
		<p class="f12 c9"><span class="pull-left">' + speed.used + '/' + speed.total + '</span>' + mspeed + '</p>';
    $(sele).prev().hide();
    $(sele).css({
      "margin-left": "-37px",
      "width": "380px"
    });
    $(sele).parents(".layui-layer").css({
      "margin-left": "-100px"
    });
    $(sele).html(body);
    setTimeout(function () {
      getSpeed(sele);
    }, yfVisible() ? 1000 : 3000);
  }, 'json').fail(function () {
    if ($(sele).length > 0) {
      setTimeout(function () {
        getSpeed(sele);
      }, 3000);
    }
  });
}
function tasklist() {
  var con = '<div style="height: 100%; display: flex; flex-direction: column; position: relative;">\
    <ul class="cmdlist" style="margin: 0; padding: 0; flex: 1; min-height: 0; overflow-y: auto;"></ul>\
    <div style="margin-top: 10px; text-align: center; color: #999; font-size: 12px; line-height: 1.4; flex-shrink: 0;">' + (window.lan && lan.public && t('public.if_task_has_not') || '若任务长时间未执行，请尝试在首页点【重启面板】来重置任务队列') + '</div>\
  </div>';
  $("#msg_box .taskcon").html(con);
  $.post("/task/list", "tojs=getTaskList&table=tasks&limit=10&p=1", function (g) {
    $('#msg_box .msg_count').html(g.count);
  }, 'json');
  setTimeout(function () {
    getReloads();
  }, 100);
}

//消息盒子
function messageBox() {
  layer.open({
    type: 1,
    title: t('public.message_box', '消息盒子'),
    area: ["680px", "600px"],
    closeBtn: 1,
    shadeClose: false,
    content: (window.YfI18n && YfI18n.renderTemplateToString && window.YF_TPL && YF_TPL.msgBox ? YfI18n.renderTemplateToString(YF_TPL.msgBox) : '<div class="bt-form msg-box-form"><div class="bt-w-main" id="msg_box"><div class="bt-w-menu"><p class="bgw" id="taskList" onclick="tasklist()">' + t('public.task_list','任务列表') + '(<span class="task_count">0</span>)</p><p onclick="remind()">' + t('public.message_list','消息列表') + '(<span class="msg_count">0</span>)</p><p onclick="execLog()">' + t('public.execution_log','执行日志') + '</p></div><div class="bt-w-con pd15"><div class="taskcon"></div></div></div></div>'),
    success: function () {
      $(".bt-w-menu p").on('click', function () {
        $(this).addClass("bgw").siblings().removeClass("bgw");
      });
      tasklist();
      function renderMsgBoxSysInfo(net) {
        if ($("#msg_box_sys_info").length === 0) return;
        if (!net) return;
        if (net.cpu) {
          $("#msg_box_cpu").text(net.cpu[0] + "%");
        }
        if (net.mem) {
          var memUsed = net.mem.memRealUsed;
          var memTotal = net.mem.memTotal;
          var memPercent = memTotal > 0 ? (memUsed / memTotal * 100).toFixed(1) : 0;
          $("#msg_box_mem").text(memPercent + "% (" + toSize(memUsed) + "/" + toSize(memTotal) + ")");
        }
        if (net.network && net.network.ALL) {
          $("#msg_box_up").text(toSize(net.network.ALL.up) + "/s");
          $("#msg_box_down").text(toSize(net.network.ALL.down) + "/s");
        }
      }
      function updateSysInfo() {
        if ($("#msg_box_sys_info").length === 0) return;
        if (!yfVisible()) return; // 后台标签页暂停，回到前台后自动恢复
        // 首页 index.getData 已在轮询 /system/network，直接复用其最新结果避免重复请求
        var cached = window.__lastNetworkStat;
        if (window.location.pathname === '/' && cached && (Date.now() - (cached.__ts || 0)) < 6000) {
          renderMsgBoxSysInfo(cached.data);
          return;
        }
        $.get("/system/network", function (net) {
          renderMsgBoxSysInfo(net);
        }, 'json');
      }
      updateSysInfo();
      window.msgBoxSysInfoInterval = setInterval(updateSysInfo, 3000);
    },
    end: function () {
      if (window.msgBoxSysInfoInterval) {
        clearInterval(window.msgBoxSysInfoInterval);
      }
      if (speed) {
        clearInterval(speed);
        speed = null;
      }
    }
  });
}

//取执行日志
// 任务名/日志文本转义助手（任务名可由下载文件名带入，未转义会造成存储型 XSS）
function yfTaskEsc(v) {
  if (window.YfI18n && typeof YfI18n.escapeHtml === 'function') {
    return YfI18n.escapeHtml(v);
  }
  if (v == null) return '';
  return String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function execLog() {
  if (speed) {
    clearInterval(speed);
    speed = null;
  }
  $.post('/task/get_exec_log', {}, function (logs) {
    var lbody = '<textarea readonly="" style="margin: 0px; width: 100%; box-sizing: border-box; height: 100%; min-height: 460px; background-color: #2b2d30; color: #a9b7c6; padding: 10px; border-radius: 4px; border: 1px solid #3c3f41; font-family: Consolas, Monaco, monospace; font-size: 12px; line-height: 1.5; resize: none; outline: none;" id="exec_log">' + yfTaskEsc(logs) + '</textarea>';
    $(".taskcon").html(lbody);
    var ob = document.getElementById('exec_log');
    if (ob) {
      ob.scrollTop = ob.scrollHeight;
    }
  });
}

//查看指定任务的日志
function showTaskLog(id, name) {
  var loadT = layer.msg(t('public.retrieving_logs', '正在获取日志...'), {
    icon: 16,
    time: 0,
    shade: 0.3
  });
  $.post('/task/get_task_log_by_id', {
    id: id
  }, function (rdata) {
    layer.close(loadT);
    var logContent = yfTaskEsc(rdata && rdata.msg != null ? rdata.msg : '');
    layer.open({
      type: 1,
      title: yfTaskEsc(name) + t('public.execution_log', '执行日志'),
      area: ['670px', '500px'],
      shadeClose: false,
      closeBtn: 1,
      content: '<div class="pd15"><textarea readonly style="margin: 0px;width: 100%;height: 400px;background-color: #333;color:#fff; padding:5px; border:none">' + logContent + '</textarea></div>'
    });
  }, 'json').fail(function () {
    // 请求失败必须关闭 loading 遮罩，否则遮罩永久卡死（原实现缺 .fail()）
    layer.close(loadT);
    layer.msg(t('public.load_fail', '加载失败'), { icon: 2 });
  });
}

/**
 * 获取时分秒
 * @param {Number} seconds 总秒数
 * @param {String} dateFormat 返回的日期格式，默认为'H:i:s'
 */
function getSFM(seconds, dateFormat = 'H:i:s') {
  var obj = {};
  obj.H = Number.parseInt(seconds / 3600);
  obj.i = Number.parseInt((seconds - obj.H * 3600) / 60);
  obj.s = Number.parseInt(seconds - obj.H * 3600 - obj.i * 60);
  if (obj.H < 10) {
    obj.H = '0' + obj.H;
  }
  if (obj.i < 10) {
    obj.i = '0' + obj.i;
  }
  if (obj.s < 10) {
    obj.s = '0' + obj.s;
  }

  // 3.解析
  var rs = dateFormat.replace('H', obj.H).replace('i', obj.i).replace('s', obj.s);
  return rs;
}
function remind(a) {
  if (speed) {
    clearInterval(speed);
    speed = null;
  }
  a = a == undefined ? 1 : a;
  $(".taskcon").html('');
  $.post("/task/list", "table=tasks&result=2,4,6,8&limit=10&p=" + a, function (g) {
    var e = '';
    var f = false;
    for (var d = 0; d < g.data.length; d++) {
      var status = g.data[d].status;
      var status_text = t('public.completed', '已完成');
      var cos_text = '';
      var status_style = '';
      if (status == '1') {
        status_text = t('public.done', '已完成');
        cos_text = t('public.time_taken', '耗时[') + getSFM(g.data[d].end - g.data[d].start) + ']';
      } else if (status == '2') {
        status_text = t('public.task_failed', '失败');
        status_style = ' style="color:#ff2020;"';
        if (g.data[d].end >= g.data[d].start && g.data[d].start > 0) {
          cos_text = t('public.time_taken', '耗时[') + getSFM(g.data[d].end - g.data[d].start) + ']';
        }
      } else if (status == '0') {
        status_text = t('public.processing_1', '处理中');
        cos_text = t('public.waiting_1', '等待中');
      } else if (status == '-1') {
        status_text = t('public.installing_1', '安装中');
        cos_text = '..';
      }
      e += '<tr>\
				<td><input type="checkbox"></td>\
				<td>\
					<div class="titlename c3"><a href="javascript:;" class="btlink task-log-link" data-task-id="' + g.data[d].id + '" data-task-name="' + yfTaskEsc(g.data[d].name) + '">' + yfTaskEsc(g.data[d].name) + '</a>\
						<span class="rs-status"' + status_style + '>【' + status_text + '】</span>\
						<span class="rs-time">' + cos_text + '</span>\
					</div>\
				</td>\
				<td class="text-right c3">' + yfTaskEsc(g.data[d].add_time) + '</td>\
			</tr>';
    }
    var con = '<div class="divtable"><table class="table table-hover">\
					<thead>\
						<tr>\
							<th width="20"><input id="Rs-checkAll" type="checkbox" onclick="RscheckSelect()"></th>\
							<th>' + t('public.task_name', '任务名称') + '</th><th class="text-right">' + t('public.task_time', '添加时间') + '</th>\
						</tr>\
					</thead>\
					<tbody id="remind">' + e + '</tbody>\
					</table>\
				</div>\
				<div class="mtb15" style="height:32px">\
					<div class="pull-left buttongroup" style="display:none;">\
						<button class="btn btn-default btn-sm mr5 rs-del" disabled="disabled">' + t('public.del', '删除') + '</button>\
						<button class="btn btn-default btn-sm mr5 rs-read" disabled="disabled">' + t('public.task_tip_read', '标记已读') + '</button>\
						<button class="btn btn-default btn-sm">' + t('public.task_tip_all', '全部已读') + '</button>\
					</div>\
					<div id="taskPage" class="page"></div>\
				</div>';
    $(".taskcon").html(con);
    $(".msg_count").text(g.count);
    $("#taskPage").html(g.page);
    $(".taskcon").off('click', '.task-log-link').on('click', '.task-log-link', function () {
      showTaskLog($(this).data('task-id'), $(this).data('task-name'));
    });
    $("#Rs-checkAll").on('click', function () {
      if ($(this).prop("checked")) {
        $("#remind").find("input").prop("checked", true);
      } else {
        $("#remind").find("input").prop("checked", false);
      }
    });
  }, 'json');
}
function getReloads() {
  if (!$("#taskList").hasClass("bgw")) {
    clearInterval(speed);
    speed = null;
    return;
  }
  if (speed) {
    return;
  }
  function renderRunTask(pacer) {
    if (!$("#taskList").hasClass("bgw")) {
      clearInterval(speed);
      speed = null;
      return;
    }
    $.post('/task/get_task_speed', '', function (h) {
      if (h.task == undefined || h.task.length === 0) {
        if (pacer) pacer.setIdle(true); // 无任务时退避，避免 2s 空转
        $(".task_count").text(0);
        $(".cmdlist").html('<li style="border:none; text-align:center; padding-top:100px; color:#999;">' + t('public.there_are_currently_no', '当前没有任务!') + '</li>');
        return;
      }
      if (pacer) pacer.setIdle(false); // 有任务时恢复高频刷新
      var b = '';
      var d = '';
      var c = '';
      for (var g = 0; g < h.task.length; g++) {
        if (h.task[g].status == "-1") {
          if (h.task[g].type != "download") {
            c = "";
            var f = (h.msg || "").split("\n");
            for (var e = 0; e < f.length; e++) {
              c += yfTaskEsc(f[e]) + "<br>";
            }
            if (h.task[g].name.indexOf(t('public.scan', '扫描')) != -1) {
              b += "<li>\
								<span class='titlename'>" + yfTaskEsc(h.task[g].name) + "</span>\
								<span class='state'>" + t('public.scanning', '正在扫描') + "<img src='/static/img/ing.gif'> | <a href=\"javascript:removeTask(" + h.task[g].id + ")\">" + t('public.close', '关闭') + "</a></span>\
								<span class='opencmd'></span>\
								<div class='cmd'>" + c + "</div>\
							</li>";
            } else {
              b += "<li>\
								<span class='titlename'>" + yfTaskEsc(h.task[g].name) + "</span>\
								<span class='state'>" + t('public.installing_2', '正在安装') + "<img src='/static/img/ing.gif'> | <a href=\"javascript:removeTask(" + h.task[g].id + ")\">" + t('public.close', '关闭') + "</a></span>\
								<div class='cmd'>" + c + "</div>\
							</li>";
            }
          } else {
            b += "<li>\
								<div class='line-progress' style='width:" + h.msg.pre + "%'></div>\
								<span class='titlename'>" + yfTaskEsc(h.task[g].name) + "<a style='margin-left:130px;'>" + (toSize(h.msg.used) + "/" + toSize(h.msg.total)) + "</a></span>\
								<span class='com-progress'>" + h.msg.pre + "%</span>\
								<span class='state'>" + t('public.downloading', '下载中') + "<img src='/static/img/ing.gif'> | <a href=\"javascript:removeTask(" + h.task[g].id + ")\">" + t('public.close', '关闭') + "</a></span>\
							</li>";
          }
        } else if (h.task[g].status == "2") {
          // 失败任务：以前这里是「等待」，导致用户以为任务永远卡住、不知道已经失败。
          // 明确标红 + 直接给「日志」和「删除」，让失败可见、可诊断、可重试。
          d += "<li><span class='titlename'>" + yfTaskEsc(h.task[g].name) + "</span><span class='state' style='color:#ff2020;'>" + t('public.task_failed', '失败') + " | <a class='btlink task-log-link' href=\"javascript:;\" data-task-id=\"" + parseInt(h.task[g].id, 10) + "\" data-task-name=\"" + yfTaskEsc(h.task[g].name) + "\">" + t('public.task_log', '日志') + "</a> | <a style='color:green' href=\"javascript:removeTask(" + parseInt(h.task[g].id, 10) + ")\">" + t('public.del', '删除') + "</a></span></li>";
        } else {
          d += "<li><span class='titlename'>" + yfTaskEsc(h.task[g].name) + "</span><span class='state'>" + t('public.waiting', '等待') + " | <a style='color:green' href=\"javascript:removeTask(" + h.task[g].id + ")\">" + t('public.del', '删除') + "</a></span></li>";
        }
      }
      $("#task").text(h.count);
      // 角标只反映活跃任务数（失败任务不占角标，避免「一直有个数字消不掉」）
      $(".task_count").text(h.count);
      $(".cmdlist").html(b + d);
      // 失败任务的「日志」用 data 属性 + 事件委托（不把任务名拼进内联 JS，避免引号逃逸 XSS）
      $(".cmdlist").off('click', '.task-log-link').on('click', '.task-log-link', function () {
        showTaskLog($(this).data('task-id'), $(this).data('task-name'));
      });
      if (c) {
        $(".cmd").html(c);
        try {
          if ($(".cmd")[0] && $(".cmd")[0].scrollHeight) $(".cmd").scrollTop($(".cmd")[0].scrollHeight);
        } catch (e) {}
      }
    }, 'json').fail(function () {
      if (pacer) pacer.setIdle(true);
    });
  }
  renderRunTask();
  // 自适应：可见且存在任务时 2s 刷新；无任务时退避；后台标签页自动降频
  var taskPacer = yfPacer(4);
  speed = setInterval(function () {
    if (!taskPacer.tick()) return;
    renderRunTask(taskPacer);
  }, 2000);
}

//检查选中项
function RscheckSelect() {
  setTimeout(function () {
    var checkList = $("#remind").find("input");
    var count = 0;
    for (var i = 0; i < checkList.length; i++) {
      if (checkList[i].checked) count++;
    }
    if (count > 0) {
      $(".buttongroup .btn").removeAttr("disabled");
    } else {
      $(".rs-del,.rs-read").attr("disabled", "disabled");
    }
  }, 5);
}
function activeDisk() {
  var a = $("#PathPlace").find("span").text().substring(0, 1);
  switch (a) {
    case "C":
      $(".path-con-left dd:nth-of-type(1)").css("background", "#eee").siblings().removeAttr("style");
      break;
    case "D":
      $(".path-con-left dd:nth-of-type(2)").css("background", "#eee").siblings().removeAttr("style");
      break;
    case "E":
      $(".path-con-left dd:nth-of-type(3)").css("background", "#eee").siblings().removeAttr("style");
      break;
    case "F":
      $(".path-con-left dd:nth-of-type(4)").css("background", "#eee").siblings().removeAttr("style");
      break;
    case "G":
      $(".path-con-left dd:nth-of-type(5)").css("background", "#eee").siblings().removeAttr("style");
      break;
    case "H":
      $(".path-con-left dd:nth-of-type(6)").css("background", "#eee").siblings().removeAttr("style");
      break;
    default:
      $(".path-con-left dd").removeAttr("style");
  }
}

//检查登陆状态
function check_login() {
  $.post('/check_login', {}, function (rdata) {
    if (!rdata.status) {
      location.reload();
    }
  }, 'json');
}

//登陆跳转
function to_login() {
  layer.confirm(lan && lan.public && t('public.your_session_has_expired') || "", {
    title: lan && lan.public && t('public.the_session_has_expired') || "",
    icon: 2,
    closeBtn: 1,
    shift: 5
  }, function () {
    location.reload();
  });
}
//表格头固定
function table_fixed(name) {
  var tableName = document.querySelector('#' + name);
  tableName.addEventListener('scroll', scroll_handle);
}
function scroll_handle(e) {
  var scrollTop = this.scrollTop;
  $(this).find("thead").css({
    "transform": "translateY(" + scrollTop + "px)",
    "position": "relative",
    "z-index": "1"
  });
}
function asyncLoadImage(obj, url) {
  if (typeof url == 'undefined') {
    return;
  }
  function loadImage(obj, url, callback) {
    var img = new Image();
    img.src = url;
    if (img.complete) {
      callback.call(img, obj);
      return;
    }
    img.onload = function () {
      callback.call(img, obj);
    };
  }
  function showImage(obj) {
    obj.src = this.src;
    $(obj).attr('data-src', '');
  }
  loadImage(obj, url, showImage);
}
function loadImage() {
  $('img').each(function (i) {
    // console.log($(this).attr('data-src'));
    if ($(this).attr('data-src') != '') {
      asyncLoadImage(this, $(this).attr('data-src'));
    }
  });
}
var socket, gterm, _webShellInterval = null;
function webShell(dir) {
  var loadT = layer.msg(lan && lan.public && t('public.loading_terminal_components') || "", {
    icon: 16,
    time: 0,
    shade: [0.1, '#000']
  });
  loadWebShellResources().then(function () {
    layer.close(loadT);
    _webShellInit(dir);
  }).catch(function (err) {
    layer.close(loadT);
    layer.msg(lan && lan.public && t('public.the_terminal_component_failed') || "", {
      icon: 2
    });
    console.error(err);
  });
}
function _webShellInit(dir) {
  var termCols = 83;
  var termRows = 21;
  var sendTotal = 0;
  if (!socket) socket = io.connect();

  // 若已有旧定时器先清理
  if (_webShellInterval) {
    clearInterval(_webShellInterval);
    _webShellInterval = null;
  }

  // 移除已有的同一监听器，避免重复绑定内存泄漏和写冲突
  socket.off('server_response');
  var isFirstResponse = true;
  var term = new Terminal({
    cols: termCols,
    rows: termRows,
    screenKeys: true,
    useStyle: true,
    fontFamily: 'Consolas, "Courier New", Courier, monospace',
    fontSize: 14,
    lineHeight: 1.25,
    letterSpacing: 1
  });
  gterm = term;

  var cleanUpWebShell = function () {
    if (_webShellInterval) {
      clearInterval(_webShellInterval);
      _webShellInterval = null;
    }
    if (term) {
      try {
        term.destroy();
      } catch (e) {}
    }
  };

  socket.on('server_response', function (data) {
    term.write(data.data);

    // 自动切换工作目录
    if (isFirstResponse && dir) {
      var raw = (data.data || '').trim();
      // 精准过滤掉我们后端输出的 [SSH]、[错误] 等一系列安全认证和连接调试日志前缀
      // 只有当 Linux Shell 界面拉起输出非调试字符（如系统欢迎语或提示符）时，才执行 cd 并标记已响应
      if (raw && !raw.startsWith('[SSH]') && !raw.startsWith(lan && lan.public && t('public.error') || "") && !raw.startsWith(lan && lan.public && t('public.system') || "") && !raw.startsWith(lan && lan.public && t('public.suggestion') || "")) {
        isFirstResponse = false;
        setTimeout(function () {
          socket.emit('webssh', 'cd "' + dir + '"\r');
        }, 150);
      }
    }
    if (data.data == (lan && lan.public && t('public.log_out') || "") || data.data == (lan && lan.public && t('public.log_out_1') || "") || data.data == '\r\nlogout\r\n' || data.data == 'logout\r\n') {
      setTimeout(function () {
        layer.closeAll();
        cleanUpWebShell();
      }, 500);
    }
  });

  // 现代浏览器统一使用 beforeunload 与 pagehide，杜绝 unload 的 Permissions policy violation
  $(window).off('beforeunload.webshell pagehide.webshell').on('beforeunload.webshell pagehide.webshell', function () {
    cleanUpWebShell();
  });

  if (socket) {
    socket.emit('webssh', '');
    _webShellInterval = setInterval(function () {
      socket.emit('webssh', '');
    }, 500);
  }
  term.on('data', function (data) {
    socket.emit('webssh', data);
  });
  var tryFit = function () {
    try {
      if (typeof fit !== 'undefined') {
        Terminal.applyAddon(fit);
      }
      if (term && term.element && typeof term.fit === 'function') {
        term.fit();
        if (socket) {
          socket.emit('webssh', {
            resize: 1,
            cols: term.cols,
            rows: term.rows
          });
        }
      }
    } catch (e) {
      console.log(e);
    }
  };
  function resizeTerm(layero) {
    try {
      var content = layero.find('.layui-layer-content');
      var termBox = layero.find('.term-box');
      var termEl = layero.find('#term');
      var h = content.height();
      var w = content.width();
      termBox.css({
        width: w + 'px',
        height: h + 'px',
        padding: '5px 10px 10px',
        'box-sizing': 'border-box'
      });
      termEl.css({
        width: w - 20 + 'px',
        height: h - 15 + 'px'
      });
    } catch (e) {
      console.log(e);
    }
  }
  var term_box = layer.open({
    type: 1,
    title: lan && lan.public && t('public.local_terminal') || "",
    area: ['900px', '550px'],
    closeBtn: 1,
    shadeClose: false,
    maxmin: true,
    content: '<div class="term-box" style="overflow:hidden; box-sizing:border-box;"><div id="term" style="overflow:hidden;"></div></div>',
    success: function (layero, index) {
      layero.find('.layui-layer-content').css('overflow', 'hidden');

      // 动态向页面头部注入极致防跳与防滚动样式
      if ($("#webshell-prevent-jump-style").length === 0) {
        $("<style id='webshell-prevent-jump-style'>").prop("type", "text/css").html("\
                        .xterm-helper-textarea {\
                            position: fixed !important;\
                            top: 0px !important;\
                            left: 0px !important;\
                            width: 0px !important;\
                            height: 0px !important;\
                            opacity: 0 !important;\
                            pointer-events: none !important;\
                        }\
                        .term-box, #term {\
                            overflow: hidden !important;\
                        }\
                    ").appendTo("head");
      }
      var canEl = document.getElementById('term');
      var termBox = layero.find('.term-box')[0];

      // 锁定滚动容器：捕获任何滚动行为并强行重置为 0，双重保险
      if (canEl) {
        canEl.addEventListener('scroll', function () {
          canEl.scrollTop = 0;
          canEl.scrollLeft = 0;
        }, true);
      }
      if (termBox) {
        termBox.addEventListener('scroll', function () {
          termBox.scrollTop = 0;
          termBox.scrollLeft = 0;
        }, true);
      }

      // 3. 智能右击“有选中即复制，无选中弹出浮动粘贴气泡”高品质交互
      if (canEl) {
        canEl.addEventListener('contextmenu', function (e) {
          e.preventDefault();
          e.stopPropagation();
          var mouseX = e.pageX;
          var mouseY = e.pageY;

          // 清除残留气泡
          $("#term-paste-bubble").remove();

          // 判定是否有选中内容
          var selectText = term.getSelection();
          if (selectText) {
            // A 通道：智能自动复制
            var tempTextarea = $("<textarea>").val(selectText).css({
              position: "fixed",
              top: "0",
              left: "0",
              opacity: "0"
            }).appendTo("body");
            tempTextarea.select();
            try {
              document.execCommand("copy");
              layer.msg(lan && lan.public && t('public.the_selected_content_has') || "", {
                icon: 1,
                time: 1000
              });
            } catch (err) {
              layer.msg(lan && lan.public && t('public.automatic_copying_failed_browser') || "", {
                icon: 2
              });
            }
            tempTextarea.remove();
            term.focus();
            return false;
          }

          // B 通道：磨砂悬浮粘贴气泡（KISS 原则，100% 规避 HTTP 剪贴板安全屏蔽）
          var menudiv = '                        <div id="term-paste-bubble" style="position: absolute; z-index: 29891015; padding: 6px 10px; background: rgba(30, 30, 30, 0.85); backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px); border: 1px solid rgba(255, 255, 255, 0.15); border-radius: 6px; box-shadow: 0 8px 32px rgba(0, 0, 0, 0.36);">                            <input type="text" id="term-paste-input" placeholder="快捷粘贴：请在此处 Ctrl+V 并回车发送" style="width: 250px; background: transparent; border: none; outline: none; color: #fff; font-size: 13px; font-family: Consolas, monospace;" autocomplete="off" />                        </div>';
          $("body").append(menudiv);

          // 气泡溢出边界保护
          var bubbleW = 280;
          var bubbleH = 40;
          var winW = $(window).width();
          var winH = $(window).height();
          var leftPos = mouseX - 20;
          var topPos = mouseY - 20;
          if (leftPos + bubbleW > winW) leftPos = winW - bubbleW - 10;
          if (topPos + bubbleH > winH) topPos = winH - bubbleH - 10;
          $("#term-paste-bubble").css({
            "left": leftPos + "px",
            "top": topPos + "px"
          });
          var pInput = $("#term-paste-input");
          pInput.focus();

          // 监听粘贴（paste）和回车/Esc事件
          pInput.on('paste', function (pe) {
            setTimeout(function () {
              var text = pInput.val();
              if (text && socket) {
                socket.emit('webssh', text);
              }
              $("#term-paste-bubble").remove();
              term.focus();
            }, 50);
          });
          pInput.on('keydown', function (ke) {
            if (ke.keyCode === 13) {
              // Enter 发送
              var text = pInput.val();
              if (text && socket) {
                socket.emit('webssh', text);
              }
              $("#term-paste-bubble").remove();
              term.focus();
            } else if (ke.keyCode === 27) {
              // Esc 退出
              $("#term-paste-bubble").remove();
              term.focus();
            }
          });
        }, true);
      }

      // 点击外部或气泡外，自动关闭粘贴框并聚焦终端
      $(document).off('click.ssh_menu').on('click.ssh_menu', function (e) {
        if ($(e.target).closest("#term-paste-bubble").length === 0) {
          $("#term-paste-bubble").remove();
        }
      });
      resizeTerm(layero);
      setTimeout(function () {
        tryFit();
      }, 100);
      setTimeout(function () {
        tryFit();
      }, 300);
    },
    full: function (layero) {
      resizeTerm(layero);
      setTimeout(function () {
        tryFit();
      }, 100);
      setTimeout(function () {
        tryFit();
      }, 300);
    },
    restore: function (layero) {
      resizeTerm(layero);
      setTimeout(function () {
        tryFit();
      }, 100);
      setTimeout(function () {
        tryFit();
      }, 300);
    },
    cancel: function () {
      if (socket) {
        socket.emit('webssh', 'exit\r');
      }
      cleanUpWebShell();
    },
    end: function () {
      cleanUpWebShell();
      $(window).off('beforeunload.webshell pagehide.webshell');
      $(document).off('click.ssh_menu');
      $("#term-paste-bubble").remove();
    }
  });
  setTimeout(function () {
    term.open(document.getElementById('term'));
    $("#term").show();
    term.setOption('cursorBlink', true);
    term.setOption('fontSize', 14);
    term.setOption('fontFamily', 'Consolas, "Courier New", Courier, monospace');
    term.setOption('lineHeight', 1.25);
    term.setOption('letterSpacing', 1);
    $('#term').css('font-family', 'Consolas, "Courier New", Courier, monospace');
    tryFit();
    socket.emit('webssh', "\n");
    term.focus();
    setTimeout(function () {
      tryFit();
    }, 150);
    setTimeout(function () {
      tryFit();
    }, 300);
  }, 100);
}
function shell_to_baidu() {
  var selectText = getCookie('ssh_selection');
  remove_ssh_menu();
  window.open('https://www.baidu.com/s?wd=' + selectText);
  gterm.focus();
}
function shell_paste_text() {
  socket.emit('webssh', getCookie('ssh_selection'));
  remove_ssh_menu();
  gterm.focus();
}
function shell_paste_clipboard() {
  remove_ssh_menu();
  if (navigator.clipboard && navigator.clipboard.readText) {
    navigator.clipboard.readText().then(function (text) {
      if (socket) {
        socket.emit('webssh', text);
      }
      if (gterm) {
        gterm.focus();
      }
    }).catch(function (err) {
      layer.msg(lan && lan.public && t('public.pasting_failed_please_allow') || "", {
        icon: 2
      });
      if (gterm) {
        gterm.focus();
      }
    });
  } else {
    layer.msg(lan && lan.public && t('public.your_browser_security_settings') || "", {
      icon: 2
    });
    if (gterm) {
      gterm.focus();
    }
  }
}
function remove_ssh_menu() {
  $(".contextmenu").remove();
}

//显示进度
function showSpeed(filename) {
  $.post('/files/get_last_body', {
    num: 10,
    path: filename
  }, function (rdata) {
    if ($("#speed_log_lst").length < 1) {
      return;
    }
    if (rdata.status) {
      $("#speed_log_lst").html(rdata.data);
      $("#speed_log_lst").scrollTop($("#speed_log_lst")[0].scrollHeight);
    }
    setTimeout(function () {
      showSpeed(filename);
    }, 1000);
  }, 'json');
}
/**
 * 显示进度窗口
 */
function showSpeedWindow(msg, speed_log_func_name, callback) {
  var speed_msg = "<pre style='margin-bottom: 0px;height:250px;text-align: left;background-color: #000;\
		color: #fff;white-space: pre-wrap;' id='speed_log_lst'>[MSG]</pre>";
  var showSpeedKey = layer.open({
    title: false,
    type: 1,
    closeBtn: 2,
    shade: 0.3,
    area: "700px",
    offset: "30%",
    content: speed_msg.replace('[MSG]', msg),
    success: function (layers, index) {
      var url = speed_log_func_name.replace('.', '/');
      $.post('/' + url, {}, function (rdata) {
        if (rdata.status) {
          setTimeout(function () {
            showSpeed(rdata.data);
          }, 1000);
        } else {
          layer.msg(lan && lan.public && t('public.the_specified_file_is') || "");
        }
      }, 'json');
      if (callback) {
        callback(layers, index, showSpeedKey);
      }
    }
  });
}

/*** 其中功能,针对插件通过库使用 start ***/

function toUrlParam(json) {
  return Object.keys(json).map(key => key + '=' + json[key]).join('&');
}

//字符串转数组对象
function toArrayObject(str) {
  var data = {};
  kv = str.split('&');
  for (i in kv) {
    v = kv[i].split('=');
    data[v[0]] = v[1];
  }
  return data;
}

/**
* 实体字符编码
* @param {*} text 待编码的文本
* @returns
*/
function entitiesEncode(text) {
  if (text === undefined || text === null) {
    return "";
  }
  text = text.toString();
  text = text.replace(/&/g, "&amp;");
  text = text.replace(/</g, "&lt;");
  text = text.replace(/>/g, "&gt;");
  text = text.replace(/ /g, "&nbsp;");
  text = text.replace(/"/g, "&quot;");
  return text;
}
/**
* 实体字符解码
* @param {*} text 待解码的文本
* @returns
*/
function entitiesDecode(text) {
  text = text.replace(/&amp;/g, "&");
  text = text.replace(/&lt;/g, "<");
  text = text.replace(/&gt;/g, ">");
  text = text.replace(/&nbsp;/g, " ");
  text = text.replace(/&quot;/g, "'");
  return text;
}

// base64.js
// base64加密
function base64_encode(str) {
  var base64EncodeChars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  var out, i, len;
  var c1, c2, c3;
  len = str.length;
  i = 0;
  out = "";
  while (i < len) {
    c1 = str.charCodeAt(i++) & 0xff;
    if (i == len) {
      out += base64EncodeChars.charAt(c1 >> 2);
      out += base64EncodeChars.charAt((c1 & 0x3) << 4);
      out += "==";
      break;
    }
    c2 = str.charCodeAt(i++);
    if (i == len) {
      out += base64EncodeChars.charAt(c1 >> 2);
      out += base64EncodeChars.charAt((c1 & 0x3) << 4 | (c2 & 0xF0) >> 4);
      out += base64EncodeChars.charAt((c2 & 0xF) << 2);
      out += "=";
      break;
    }
    c3 = str.charCodeAt(i++);
    out += base64EncodeChars.charAt(c1 >> 2);
    out += base64EncodeChars.charAt((c1 & 0x3) << 4 | (c2 & 0xF0) >> 4);
    out += base64EncodeChars.charAt((c2 & 0xF) << 2 | (c3 & 0xC0) >> 6);
    out += base64EncodeChars.charAt(c3 & 0x3F);
  }
  return out;
}

// base64解密
function base64_decode(str) {
  var base64DecodeChars = new Array(-1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, 62, -1, -1, -1, 63, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, -1, -1, -1, -1, -1, -1, -1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, -1, -1, -1, -1, -1, -1, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, -1, -1, -1, -1, -1);
  var c1, c2, c3, c4;
  var i, len, out;
  len = str.length;
  i = 0;
  out = "";
  while (i < len) {
    /* c1 */
    do {
      c1 = base64DecodeChars[str.charCodeAt(i++) & 0xff];
    } while (i < len && c1 == -1);
    if (c1 == -1) break;

    /* c2 */
    do {
      c2 = base64DecodeChars[str.charCodeAt(i++) & 0xff];
    } while (i < len && c2 == -1);
    if (c2 == -1) break;
    out += String.fromCharCode(c1 << 2 | (c2 & 0x30) >> 4);

    /* c3 */
    do {
      c3 = str.charCodeAt(i++) & 0xff;
      if (c3 == 61) return out;
      c3 = base64DecodeChars[c3];
    } while (i < len && c3 == -1);
    if (c3 == -1) break;
    out += String.fromCharCode((c2 & 0XF) << 4 | (c3 & 0x3C) >> 2);

    /* c4 */
    do {
      c4 = str.charCodeAt(i++) & 0xff;
      if (c4 == 61) return out;
      c4 = base64DecodeChars[c4];
    } while (i < len && c4 == -1);
    if (c4 == -1) break;
    out += String.fromCharCode((c3 & 0x03) << 6 | c4);
  }
  return out;
}
function utf16to8(str) {
  var out, i, len, c;
  out = "";
  len = str.length;
  for (i = 0; i < len; i++) {
    c = str.charCodeAt(i);
    if (c >= 0x0001 && c <= 0x007F) {
      out += str.charAt(i);
    } else if (c > 0x07FF) {
      out += String.fromCharCode(0xE0 | c >> 12 & 0x0F);
      out += String.fromCharCode(0x80 | c >> 6 & 0x3F);
      out += String.fromCharCode(0x80 | c >> 0 & 0x3F);
    } else {
      out += String.fromCharCode(0xC0 | c >> 6 & 0x1F);
      out += String.fromCharCode(0x80 | c >> 0 & 0x3F);
    }
  }
  return out;
}
function utf8to16(str) {
  var out, i, len, c;
  var char2, char3;
  out = "";
  len = str.length;
  i = 0;
  while (i < len) {
    c = str.charCodeAt(i++);
    switch (c >> 4) {
      case 0:
      case 1:
      case 2:
      case 3:
      case 4:
      case 5:
      case 6:
      case 7:
        // 0xxxxxxx
        out += str.charAt(i - 1);
        break;
      case 12:
      case 13:
        // 110x xxxx 10xx xxxx
        char2 = str.charCodeAt(i++);
        out += String.fromCharCode((c & 0x1F) << 6 | char2 & 0x3F);
        break;
      case 14:
        // 1110 xxxx 10xx xxxx 10xx xxxx
        char2 = str.charCodeAt(i++);
        char3 = str.charCodeAt(i++);
        out += String.fromCharCode((c & 0x0F) << 12 | (char2 & 0x3F) << 6 | (char3 & 0x3F) << 0);
        break;
    }
  }
  return out;
}
function pluginService(_name, version, _suffix_name = '') {
  var default_name = 'status';
  if (_suffix_name != '') {
    default_name = 'status_' + _suffix_name;
  }
  var data = {
    name: _name,
    func: default_name
  };
  if (typeof version != 'undefined') {
    data['version'] = version;
  } else {
    version = '';
  }
  var loadT = layer.msg(t('public.loading_1', '正在获取服务状态...'), {
    icon: 16,
    time: 0,
    shade: 0.3
  });
  $.post('/plugins/run', data, function (data) {
    layer.close(loadT);
    if (!data.status) {
      layer.msg(data.msg, {
        icon: 0,
        time: 3000,
        shade: [0.3, '#000']
      });
      return;
    }
    if (data.data == 'start') {
      pluginSetService(_name, true, version, _suffix_name);
    } else {
      pluginSetService(_name, false, version, _suffix_name);
    }
  }, 'json');
}
function pluginInitDSwitchHtml(_name, version, _suffix_name = '') {
  var switchId = 'plugin_initd_switch_' + _name + (_suffix_name ? '_' + _suffix_name : '');
  var html = '<div class="plugin-initd-box" style="margin-top: 20px; padding: 10px 15px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; display: inline-flex; align-items: center; gap: 12px; box-shadow: 0 1px 2px rgba(0,0,0,0.03); user-select: none;">\
    <span style="font-size: 13px; font-weight: 500; color: #334155;">' + t('public.boot_start', '开机启动') + '</span>\
    <div style="display: inline-flex; align-items: center;">\
      <input class="btswitch btswitch-ios" id="' + switchId + '" type="checkbox" onchange="pluginToggleInitD(this, \'' + _name + '\',\'' + (version || '') + '\',\'' + _suffix_name + '\')">\
      <label class="btswitch-btn" for="' + switchId + '" style="margin-bottom: 0; cursor: pointer;"></label>\
    </div>\
    <span id="' + switchId + '_status" style="font-size: 12px; color: #64748b;">(' + t('public.loading_1', '正在获取...') + ')</span>\
  </div>';
  return html;
}

function pluginInitDSwitchRender(_name, version, _suffix_name = '') {
  var switchId = 'plugin_initd_switch_' + _name + (_suffix_name ? '_' + _suffix_name : '');
  var default_name = 'initd_status';
  if (_suffix_name != '') {
    default_name = 'initd_status_' + _suffix_name;
  }
  $.post('/plugins/run', {
    name: _name,
    func: default_name,
    version: version || ''
  }, function (data) {
    var $switch = $('#' + switchId);
    var $status = $('#' + switchId + '_status');
    if (data && data.status && data.data === 'ok') {
      $switch.prop('checked', true);
      $status.text('(' + t('public.boot_start_enabled', '已开启') + ')').css('color', '#20a53a');
    } else {
      $switch.prop('checked', false);
      $status.text('(' + t('public.boot_start_disabled', '已关闭') + ')').css('color', '#64748b');
    }
  }, 'json').fail(function () {
    $('#' + switchId + '_status').text('(' + t('public.boot_start_disabled', '已关闭') + ')').css('color', '#64748b');
  });
}

function pluginToggleInitD(el, _name, version, _suffix_name = '') {
  var switchId = 'plugin_initd_switch_' + _name + (_suffix_name ? '_' + _suffix_name : '');
  var $switch = $(el);
  var $status = $('#' + switchId + '_status');
  var isChecked = $switch.prop('checked');
  
  var funcName = isChecked ? 'initd_install' : 'initd_uninstall';
  if (_suffix_name != '') {
    funcName = funcName + '_' + _suffix_name;
  }
  
  var loadMsg = t('public.setting_boot_start', '正在设置开机启动...');
  var loadT = layer.msg(loadMsg, { icon: 16, time: 0, shade: 0.3 });
  
  $.post('/plugins/run', {
    name: _name,
    func: funcName,
    version: version || ''
  }, function (res) {
    layer.close(loadT);
    if (res && res.data === 'ok') {
      if (isChecked) {
        $status.text('(' + t('public.boot_start_enabled', '已开启') + ')').css('color', '#20a53a');
        layer.msg(t('public.boot_start', '开机启动') + ' ' + t('public.boot_start_enabled', '已开启'), { icon: 1, time: 2000 });
      } else {
        $status.text('(' + t('public.boot_start_disabled', '已关闭') + ')').css('color', '#64748b');
        layer.msg(t('public.boot_start', '开机启动') + ' ' + t('public.boot_start_disabled', '已关闭'), { icon: 1, time: 2000 });
      }
    } else {
      // 失败回滚
      $switch.prop('checked', !isChecked);
      var errMsg = (res && res.msg) || (res && res.data) || t('public.system_error', '系统错误');
      layer.msg(errMsg, { icon: 2, time: 3000 });
    }
  }, 'json').fail(function () {
    layer.close(loadT);
    $switch.prop('checked', !isChecked);
    layer.msg(t('public.system_error', '系统错误'), { icon: 0, time: 3000 });
  });
}

function pluginSetService(_name, status, version, _suffix_name = '') {
  var default_name = 'status';
  var restart_name = 'restart';
  var reload_name = 'reload';
  var status_ss = status ? 'stop' : 'start';
  if (_suffix_name != '') {
    default_name = 'status_' + _suffix_name;
    restart_name = 'restart_' + _suffix_name;
    reload_name = 'reload_' + _suffix_name;
    status_ss = status_ss + '_' + _suffix_name;
  }
  
  var statusText = status ? t('public.open', '开启') : t('public.close_3', '停止');
  var statusColor = status ? '#20a53a' : 'red';
  var statusIcon = status ? 'glyphicon-play' : 'glyphicon-pause';
  var statusBtnText = status ? t('public.stop', '停止') : t('public.start', '启动');

  var serviceCon = '<p class="status">' + t('public.current_status', '当前状态：') + '<span>' + statusText + '</span><span style="color: ' + statusColor + '; margin-left: 3px;" class="glyphicon ' + statusIcon + '"></span></p>\
  <div class="sfm-opt">\
    <button class="btn btn-default btn-sm" onclick="pluginOpService(\'' + _name + '\',\'' + status_ss + '\',\'' + version + '\',\'' + _suffix_name + '\')">' + statusBtnText + '</button>\
    <button class="btn btn-default btn-sm" onclick="pluginOpService(\'' + _name + '\',\'' + restart_name + '\',\'' + version + '\',\'' + _suffix_name + '\')">' + t('public.restart_1', '重启') + '</button>\
    <button class="btn btn-default btn-sm" onclick="pluginOpService(\'' + _name + '\',\'' + reload_name + '\',\'' + version + '\',\'' + _suffix_name + '\')">' + t('public.reload_configuration', '重载配置') + '</button>\
    ' + (isPhpRuntime ? '<button class="btn btn-warning btn-sm" style="margin-left: 6px;" onclick="pluginSelfHealing(\'' + _name + '\',\'' + version + '\',\'' + _suffix_name + '\')"><span class="glyphicon glyphicon-wrench" style="margin-right: 3px;"></span>' + t('public.self_healing', '自愈修复') + '</button>' : '') + '\
  </div>\
  ' + pluginInitDSwitchHtml(_name, version, _suffix_name);

  var isPhpRuntime = (_name === 'php' || _name === 'php-apt' || _name === 'php-yum');
  if (isPhpRuntime) {
    serviceCon += '<div class="service-notice" style="margin-top: 20px; padding: 15px; background-color: #f8f9fa; border-left: 4px solid #20a53a; border-radius: 4px; font-size: 13px; color: #555; line-height: 1.6; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">\
      <div style="margin-bottom: 6px; font-size: 14px; color: #333; font-weight: 600;"><span class="glyphicon glyphicon-info-sign" style="margin-right: 5px; color: #20a53a;"></span>' + t('public.operating_instructions', '操作指引') + '</div>\
      <div style="margin-bottom: 4px;"><b style="color:#333;">' + t('public.reload_configuration_reload', '重载配置 (Reload)') + '</b>' + t('public.smoothly_loads_the_latest', '：平滑加载最新配置。进程重新读取配置而不断开现有连接，实现') + '<b style="color:#20a53a;">' + t('public.zero_business_disruption', '业务零中断') + '</b>' + t('public.recommended_for_use_after', '，推荐日常修改配置后使用。') + '</div>\
      <div><b style="color:#333;">' + t('public.restart_the_service_restart', '重启服务 (Restart)') + '</b>' + t('public.forcibly_terminates_and_restarts', '：强制终止并重启所有进程。会导致进行中的请求（如订单提交、文件上传）瞬间中断并抛出 502 错误，仅在极少数异常恢复时使用。') + '</div>\
    </div>';

    serviceCon += '<div style="margin-top: 20px;">\
      <button class="btn btn-danger btn-sm" onclick="pluginOpService(\'' + _name + '\',\'kill_all_php\',\'' + version + '\',\'' + _suffix_name + '\')">' + t('public.kill_all_php_processes', 'kill所有php进程') + '</button>\
      <div class="service-notice" style="margin-top: 15px; padding: 15px; background-color: #fff3f3; border-left: 4px solid #d9534f; border-radius: 4px; font-size: 13px; color: #555; line-height: 1.6; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">\
        <div><b style="color:#d9534f;">' + t('public.note', '注意') + '</b>' + t('public.forcefully_terminate_all_php', '：强制杀掉服务器上所有的 PHP-FPM 进程（包括其他正常运行的 PHP 版本）。这会中断所有 PHP 网站的访问。此功能主要用于解决面板 PHP 启动时报“端口已被占用”、“Socket冲突”等异常问题，') + '<b style="color:red;">' + t('public.after_execution_you_ll', '执行后需要手动回到各个 PHP 版本中重新点击【启动】服务。') + '</b></div>\
      </div>\
    </div>';
  }
  $(".soft-man-con").html(serviceCon);
  pluginInitDSwitchRender(_name, version, _suffix_name);
}

// 通用插件大版本升级与异常拉起自愈修复流水线
function pluginSelfHealing(_name, version, _suffix_name = '') {
  var verText = version ? '【' + version + '】' : '';
  var confirmTitle = t('public.self_healing_title', '服务自愈修复');
  var confirmMsg = t('public.self_healing_confirm', '是否对 {1}{2} 执行全面服务自愈修复？自愈将自动健全运行目录、清理孤儿 Socket 与死锁 PID、重置服务异常状态并检测动态库。');
  confirmMsg = msgTpl(confirmMsg, [_name, verText]);

  layer.confirm('<div style="line-height:22px; font-size:13px; color:#475569;">' + confirmMsg + '</div>', {
    title: confirmTitle,
    icon: 3,
    area: '480px',
    btn: [t('public.start_repair', '开始自愈'), t('public.cancel', '取消')]
  }, function(index) {
    layer.close(index);
    var loadT = layer.msg(t('public.self_healing_running', '正在执行深度自愈诊断与修复，请稍候...'), {
      icon: 16,
      time: 0,
      shade: [0.3, '#000']
    });

    var postData = {
      name: _name,
      func: 'upgrade_self_healing'
    };
    if (version) {
      postData['version'] = version;
    }

    $.post('/plugins/run', postData, function(res) {
      layer.close(loadT);
      var isOk = (res && res.status);
      var reportHtml = '<div style="padding:15px; font-size:13px; line-height:1.6; max-height:360px; overflow-y:auto;">';
      
      if (isOk) {
        reportHtml += '<div style="color:#20a53a; font-weight:600; font-size:14px; margin-bottom:10px;"><span class="glyphicon glyphicon-ok-circle" style="margin-right:6px;"></span>' + (res.msg || t('public.self_healing_success', '自愈修复完成！')) + '</div>';
        if (res.data && typeof res.data === 'object') {
          reportHtml += '<div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px; padding:10px 12px; margin-top:8px;">';
          for (var verKey in res.data) {
            var items = res.data[verKey];
            reportHtml += '<div style="margin-bottom:6px;"><b style="color:#1e293b;">版本/模块: ' + verKey + '</b>';
            if (Array.isArray(items)) {
              reportHtml += '<ul style="margin:4px 0 0 16px; color:#475569; font-size:12px; list-style-type:disc;">';
              for (var i = 0; i < items.length; i++) {
                reportHtml += '<li>' + items[i] + '</li>';
              }
              reportHtml += '</ul>';
            } else if (typeof items === 'string') {
              reportHtml += '<div style="color:#475569; font-size:12px; margin-left:8px;">' + items + '</div>';
            }
            reportHtml += '</div>';
          }
          reportHtml += '</div>';
        }
      } else {
        reportHtml += '<div style="color:#dc2626; font-weight:600; font-size:14px; margin-bottom:10px;"><span class="glyphicon glyphicon-remove-circle" style="margin-right:6px;"></span>' + ((res && res.msg) || t('public.self_healing_failed', '自愈修复遇到问题')) + '</div>';
        if (res && res.data) {
          reportHtml += '<pre style="background:#fef2f2; border:1px solid #fecaca; color:#991b1b; padding:10px; font-size:12px; border-radius:4px; white-space:pre-wrap;">' + JSON.stringify(res.data, null, 2) + '</pre>';
        }
      }
      reportHtml += '</div>';

      layer.open({
        type: 1,
        title: confirmTitle + ' - ' + t('public.diagnostic_report', '诊断报告'),
        area: '540px',
        content: reportHtml,
        btn: [t('public.refresh_service', '刷新服务状态')],
        yes: function(idx) {
          layer.close(idx);
          pluginService(_name, version, _suffix_name);
        }
      });
      if (typeof window.refreshExternalPluginStatus === 'function') {
        window.refreshExternalPluginStatus(_name, null);
      }
    }, 'json').fail(function() {
      layer.close(loadT);
      layer.msg(t('public.system_error', '系统错误，无法连接到自愈接口'), { icon: 2, time: 3000 });
    });
  });
}

// 全局即时刷新外部插件状态（支持软件管理页与首页概览，0ms 精准DOM乐观更新 + 意图锁保护 + 异步穿透校验）
window.refreshExternalPluginStatus = function(plugin_name, target_status) {
  // 1. 0ms 纯 DOM 驱动乐观更新 + 3秒意图锁保护（消除物理耗时与异步网络颠簸）
  if (plugin_name && typeof target_status === 'boolean') {
    var pNameLower = String(plugin_name).toLowerCase();

    // 记录本地意图锁（3秒内防止过早到达的网络包颠簸回退）
    window.__plugin_pending_status = window.__plugin_pending_status || {};
    window.__plugin_pending_status[pNameLower] = {
      status: target_status,
      expire: Date.now() + 3000
    };

    var iconHtml = target_status === true
      ? '<span style="color:#20a53a" class="glyphicon glyphicon-play"></span>'
      : '<span style="color:red" class="glyphicon glyphicon-pause"></span>';

    // A. 软件管理列表页面：优先高精度属性选择器定位（0ms 零延迟）
    if ($("#softList").length > 0) {
      var $matchedCols = $('tr[data-name="' + pNameLower + '"] td.plugin-status-col, td.plugin-status-col[data-plugin="' + pNameLower + '"]');
      if ($matchedCols.length > 0) {
        $matchedCols.html(iconHtml);
      } else {
        // 保底行扫描（兼容极少数特殊或未带属性的行）
        $("#softList tr").each(function () {
          var $tr = $(this);
          var rowName = ($tr.attr("data-name") || "").toLowerCase();
          var firstColHtml = ($tr.find("td:first").html() || "").toLowerCase();
          if (
            rowName === pNameLower ||
            firstColHtml.indexOf("softmain('" + pNameLower + "'") !== -1 ||
            firstColHtml.indexOf('name=' + pNameLower + '&') !== -1 ||
            firstColHtml.indexOf('>' + pNameLower) !== -1 ||
            firstColHtml.indexOf(pNameLower) !== -1
          ) {
            $tr.find("td").eq(5).html(iconHtml);
          }
        });
      }
    }

    // B. 首页概览软件卡片列表
    if ($("#indexsoft").length > 0) {
      $("#indexsoft > div").each(function () {
        var $card = $(this);
        var dataId = ($card.attr("data-id") || "").toLowerCase();
        var cardHtml = ($card.html() || "").toLowerCase();
        if (
          dataId.indexOf(pNameLower) === 0 ||
          cardHtml.indexOf("softmain('" + pNameLower + "'") !== -1 ||
          cardHtml.indexOf('name=' + pNameLower + '&') !== -1 ||
          cardHtml.indexOf(pNameLower) !== -1
        ) {
          var $icon = $card.find(".sname .glyphicon");
          if ($icon.length > 0) {
            if (target_status === true) {
              $icon.removeClass("glyphicon-pause").addClass("glyphicon-play").css("color", "#20a53a");
            } else {
              $icon.removeClass("glyphicon-play").addClass("glyphicon-pause").css("color", "red");
            }
          }
        }
      });
    }
  }

  // 2. 异步网络拉取与后端真实状态校准
  function doNetworkRefresh() {
    // 软件管理列表页面
    if (typeof getSList === 'function' && $("#softList").length > 0) {
      getSList(true);
    }
    // 首页概览软件卡片列表
    if ($("#indexsoft").length > 0) {
      try {
        localStorage.removeItem('index_soft_cache_html');
        localStorage.removeItem('index_soft_cache_html_v3');
      } catch (e) {}
      if (typeof indexListHtml === 'function') {
        indexListHtml();
      } else if (typeof indexSoft === 'function') {
        indexSoft();
      }
    }
  }

  // 立即发起异步网络校准
  doNetworkRefresh();
  // 800ms 延时二次校验（适配守护进程平滑拉起）
  setTimeout(doNetworkRefresh, 800);
  // 2500ms 延时最终校验
  setTimeout(doNetworkRefresh, 2500);
};

// 全局无感网络拦截：当任意插件执行写操作或可能改变状态的操作时，自动触发外部状态刷新
$(document).ajaxSuccess(function (event, xhr, settings) {
  if (!settings || !settings.url) {
    return;
  }
  var isTargetUrl = settings.url.indexOf('/plugins/run') !== -1 || settings.url.indexOf('/plugins/callback') !== -1;
  if (!isTargetUrl) {
    return;
  }
  try {
    var reqData = settings.data || '';
    if (typeof reqData === 'object') {
      reqData = $.param(reqData);
    }
    reqData = decodeURIComponent(reqData);

    // 解析出插件名称与操作函数
    var matchedName = '';
    var nameMatch = reqData.match(/(?:^|&)name=([^&]+)/);
    if (nameMatch) {
      matchedName = nameMatch[1];
    }

    var targetStatus = null;
    if (/(?:^|&)(?:func|action)=start/i.test(reqData)) {
      targetStatus = true;
    } else if (/(?:^|&)(?:func|action)=stop/i.test(reqData) || /kill/i.test(reqData)) {
      targetStatus = false;
    } else if (/(?:^|&)(?:func|action)=(?:restart|reload)/i.test(reqData) || /restore/i.test(reqData)) {
      targetStatus = true;
    }

    var stateKeywords = ['start', 'stop', 'restart', 'reload', 'restore', 'kill', 'set_cfg'];
    var isStateAction = false;
    for (var i = 0; i < stateKeywords.length; i++) {
      if (reqData.indexOf(stateKeywords[i]) !== -1) {
        isStateAction = true;
        break;
      }
    }
    if (isStateAction && typeof window.refreshExternalPluginStatus === 'function') {
      window.refreshExternalPluginStatus(matchedName, targetStatus);
    }
  } catch (e) {}
});

function pluginOpService(a, b, v, _suffix_name = '') {
  var c = "name=" + a + "&func=" + b;
  if (v != '') {
    c = c + '&version=' + v;
  }
  b = b.split('_')[0];
  var opNameMap = {
    'stop': t('public.stop_1', '停止'),
    'start': t('public.start_1', '启动'),
    'restart': t('public.restart_2', '重启'),
    'reload': t('public.overload', '重载'),
    'kill': t('public.force_stop_kill', '强制停止(kill)')
  };
  var d = opNameMap[b] || (lan && lan.public && t('public.' + b)) || b;

  _ver = v;
  if (v != '') {
    _ver = '【' + v + '】';
  }
  var confirmTpl = t('public.are_you_sure_you', '您真的要{1}{2}{3}服务吗？');
  var confirmText = msgTpl(confirmTpl, [d, a, _ver]);
  var confirmHtml = '<div style="line-height: 24px; font-size: 14px; word-break: break-all; padding: 6px 0;">' + confirmText + '</div>';

  layer.confirm(confirmHtml, {
    title: t('public.title', '提示'),
    area: '420px',
    icon: 3,
    closeBtn: 1
  }, function () {
    var waitTpl = t('public.serving_please_wait_moment', '正在{1}{2}{3}服务,请稍候...');
    var waitMsg = msgTpl(waitTpl, [d, a, _ver]);
    var e = layer.msg(waitMsg, {
      icon: 16,
      time: 0,
      shade: [0.2, '#000']
    });
    $.post("/plugins/run", c, function (g) {
      layer.close(e);
      var successTpl = t('public.service_has', '{1}{2}服务已{3}');
      var failTpl = t('public.service_failed', '{1}{2}服务{3}失败!');
      var isOk = (g && (g.data == 'ok' || (g.status && (!g.data || g.data == ''))));
      var f = isOk ? msgTpl(successTpl, [a, _ver, d]) : (g && g.msg ? g.msg : msgTpl(failTpl, [a, _ver, d]));
      layer.msg(f, {
        icon: isOk ? 1 : 2
      });
      if (b != "reload" && isOk) {
        if (b == 'start' || b == 'restart') {
          pluginSetService(a, true, v, _suffix_name);
        } else if (b == 'stop') {
          pluginSetService(a, false, v, _suffix_name);
        }
      }
      if (g && g.status && g.data && g.data != 'ok') {
        layer.msg(g.data, {
          icon: 2,
          time: 6000,
          shade: 0.3,
          shadeClose: true
        });
      }
      // 0ms 立即执行外部状态乐观更新，并在 600ms、1800ms 进行递进网络复验
      if (typeof window.refreshExternalPluginStatus === 'function') {
        var opTargetStatus = (b == 'start' || b == 'restart') ? true : (b == 'stop' ? false : null);
        window.refreshExternalPluginStatus(a, opTargetStatus);
      }
    }, 'json').fail(function () {
      layer.close(e);
      layer.msg(t('public.operation_error', '操作异常!'), {
        icon: 2
      });
    });
  });
}

//配置修改 --- start
function pluginConfig(_name, version, func) {
  if (typeof version == 'undefined') {
    version = '';
  }
  var func_name = 'conf';
  if (typeof func != 'undefined') {
    func_name = func;
  }
  var con = '<p style="color: #666; margin-bottom: 7px">' + t('public.tip_use_ctrl_to_1', '提示：Ctrl+F 搜索关键字，Ctrl+G 查找下一个，Ctrl+S 保存，Ctrl+H 查找替换!') + '</p>\
    <textarea class="bt-input-text" style="height: 320px; line-height:18px;" id="textBody"></textarea>\
    <button id="onlineEditFileBtn" class="btn btn-success btn-sm" style="margin-top:10px;">' + t('public.save_4', '保存') + '</button>\
    <ul class="help-info-text c7 ptb15">\
      <li>' + t('public.this_is_1', '此处为') + ' ' + _name + (version ? ' ' + version : '') + ' ' + t('public.main_configuration_file_if', '主配置文件,若您不了解配置规则,请勿随意修改。') + '</li>\
    </ul>';
  var loadT = layer.msg(t('public.retrieving_profile_path', '正在获取配置文件路径...'), {
    icon: 16,
    time: 0,
    shade: [0.3, '#000']
  });
  var editor;
  $.post('/plugins/run', {
    name: _name,
    func: func_name,
    version: version
  }, function (data) {
    layer.close(loadT);
    try {
      var jdata = JSON.parse(data.data);
      if (!jdata['status']) {
        layer.msg(jdata.msg, {
          icon: 0,
          time: 2000,
          shade: [0.3, '#000']
        });
        return;
      }
    } catch (err) {/*console.log(err);*/}
    $(".soft-man-con").html(con);
    var loadT2 = layer.msg(t('public.retrieving_file_content', '正在获取文件内容...'), {
      icon: 16,
      time: 0,
      shade: [0.3, '#000']
    });
    var fileName = data.data;
    $.post('/files/get_body', 'path=' + fileName, function (rdata) {
      layer.close(loadT2);
      if (!rdata.status) {
        layer.msg(rdata.msg, {
          icon: 0,
          time: 2000,
          shade: [0.3, '#000']
        });
        return;
      }
      $("#textBody").empty().text(rdata.data.data);
      $(".CodeMirror").remove();
      function saveDataFunc() {
        $("#textBody").text(editor.getValue());
        pluginConfigSave(fileName);
      }
      editor = CodeMirror.fromTextArea(document.getElementById("textBody"), {
        lineNumbers: true,
        matchBrackets: true,
        extraKeys: {
          "Ctrl-Space": "autocomplete",
          "Ctrl-F": function (cm) {
            showAdvancedSearchDialog(cm, false);
          },
          "Ctrl-H": function (cm) {
            showAdvancedSearchDialog(cm, true);
          },
          "Ctrl-S": function () {
            saveDataFunc();
          },
          "Cmd-S": function () {
            saveDataFunc();
          }
        }
      });
      editor.focus();
      $(".CodeMirror-scroll").css({
        "height": "300px",
        "margin": 0,
        "padding": 0
      });
      $("#onlineEditFileBtn").on('click', function () {
        saveDataFunc();
      });
    }, 'json');
  }, 'json');
}

//配置修改模版 --- start
function pluginConfigTpl(_name, version, func, config_tpl_func, read_config_tpl_func, save_callback_func) {
  if (typeof version == 'undefined') {
    version = '';
  }
  var func_name = 'conf';
  if (typeof func != 'undefined') {
    func_name = func;
  }
  var _config_tpl_func = 'config_tpl';
  if (typeof config_tpl_func != 'undefined') {
    _config_tpl_func = config_tpl_func;
  }
  var _read_config_tpl_func = 'read_config_tpl';
  if (typeof read_config_tpl_func != 'undefined') {
    _read_config_tpl_func = read_config_tpl_func;
  }
  var tipText = t('public.tip_use_ctrl_to_2') || t('public.editor_tip') || '提示：Ctrl+F 搜索关键字，Ctrl+G 查找下一个，Ctrl+S 保存，Ctrl+H 查找替换!';
  var thisIsText = t('public.this_is_2') || '此处为【';
  var mainCfgText = t('public.main_configuration_file_if_1') || '】主配置文件,若您不了解配置规则,请勿随意修改。';
  var pleaseText = t('public.please') || '请选择';
  var saveText = t('public.save_5') || t('public.save') || '保存';

  var con = '<p style="color: #666; margin-bottom: 7px">' + tipText + '</p>\
    <select id="config_tpl" class="bt-input-text mr20" style="width:30%;margin-bottom: 3px;"><option value="0">' + pleaseText + '</option></select>\
    <textarea class="bt-input-text" style="height: 320px; line-height:18px;" id="textBody"></textarea>\
    <button id="onlineEditFileBtn" class="btn btn-success btn-sm" style="margin-top:10px;">' + saveText + '</button>\
    <ul class="help-info-text c7 ptb15">\
      <li>' + thisIsText + _name + (version ? ' ' + version : '') + mainCfgText + '</li>\
    </ul>';
  $(".soft-man-con").html(con);
  function getFileName(file) {
    var list = file.split('/');
    var f = list[list.length - 1];
    return f;
  }
  var editor;
  function saveDataFunc() {
    $("#textBody").text(editor.getValue());
    pluginConfigSave(fileName, save_callback_func);
  }
  var fileName = '';
  $.post('/plugins/run', {
    name: _name,
    func: _config_tpl_func,
    version: version
  }, function (data) {
    var rdata = JSON.parse(data.data);
    for (var i = 0; i < rdata.length; i++) {
      $('#config_tpl').append('<option value="' + rdata[i] + '">' + getFileName(rdata[i]) + '</option>');
    }
    $('#config_tpl').on('change', function () {
      var selected = $(this).val();
      if (selected != '0') {
        var loadMsg = t('public.retrieving_configuration_template') || '正在获取配置模版...';
        var loadT = layer.msg(loadMsg, {
          icon: 16,
          time: 0,
          shade: [0.3, '#000']
        });
        var _args = JSON.stringify({
          file: selected
        });
        $.post('/plugins/run', {
          name: _name,
          func: _read_config_tpl_func,
          version: version,
          args: _args
        }, function (data) {
          layer.close(loadT);
          var rdata = JSON.parse(data.data);
          if (!rdata.status) {
            layer.msg(rdata.msg, {
              icon: 0,
              time: 2000,
              shade: [0.3, '#000']
            });
            return;
          }
          $("#textBody").empty().text(rdata.data);
          $(".CodeMirror").remove();
          editor = CodeMirror.fromTextArea(document.getElementById("textBody"), {
            lineNumbers: true,
            matchBrackets: true,
            extraKeys: {
              "Ctrl-Space": "autocomplete",
              "Ctrl-F": function (cm) {
                showAdvancedSearchDialog(cm, false);
              },
              "Ctrl-H": function (cm) {
                showAdvancedSearchDialog(cm, true);
              },
              "Ctrl-S": function () {
                saveDataFunc();
              },
              "Cmd-S": function () {
                saveDataFunc();
              }
            }
          });
          editor.focus();
          $(".CodeMirror-scroll").css({
            "height": "300px",
            "margin": 0,
            "padding": 0
          });
          $("#onlineEditFileBtn").off('click').on('click', function () {
            saveDataFunc();
          });
        }, 'json');
      }
    });
  }, 'json');
  var loadT = layer.msg(t('public.retrieving_profile_path_1', '正在获取配置文件路径...'), {
    icon: 16,
    time: 0,
    shade: [0.3, '#000']
  });
  $.post('/plugins/run', {
    name: _name,
    func: func_name,
    version: version
  }, function (data) {
    layer.close(loadT);
    var loadT2 = layer.msg(t('public.retrieving_file_content_1', '正在获取文件内容...'), {
      icon: 16,
      time: 0,
      shade: [0.3, '#000']
    });
    fileName = data.data;
    $.post('/files/get_body', 'path=' + fileName, function (rdata) {
      layer.close(loadT2);
      if (!rdata.status) {
        layer.msg(rdata.msg, {
          icon: 0,
          time: 2000,
          shade: [0.3, '#000']
        });
        return;
      }
      $("#textBody").empty().text(rdata.data.data);
      $(".CodeMirror").remove();
      editor = CodeMirror.fromTextArea(document.getElementById("textBody"), {
        extraKeys: {
          "Ctrl-Space": "autocomplete",
          "Ctrl-F": "findPersistent",
          "Ctrl-H": "replaceAll",
          "Ctrl-S": function () {
            saveDataFunc();
          },
          "Cmd-S": function () {
            saveDataFunc();
          }
        },
        lineNumbers: true,
        matchBrackets: true
      });
      editor.focus();
      $(".CodeMirror-scroll").css({
        "height": "300px",
        "margin": 0,
        "padding": 0
      });
      $("#onlineEditFileBtn").on('click', function () {
        saveDataFunc();
      });
    }, 'json');
  }, 'json');
}

//配置模版列表 --- start
function pluginConfigListTpl(_name, version, config_tpl_func, read_config_tpl_func) {
  if (typeof version == 'undefined') {
    version = '';
  }
  var _config_tpl_func = 'config_tpl';
  if (typeof config_tpl_func != 'undefined') {
    _config_tpl_func = config_tpl_func;
  }
  var _read_config_tpl_func = 'read_config_tpl';
  if (typeof read_config_tpl_func != 'undefined') {
    _read_config_tpl_func = read_config_tpl_func;
  }
  var con = '<p style="color: #666; margin-bottom: 7px">' + t('public.tip_use_ctrl_to_3', '提示：Ctrl+F 搜索关键字，Ctrl+G 查找下一个，Ctrl+S 保存，Ctrl+H 查找替换!') + '</p>\
    <select id="config_tpl" class="bt-input-text mr20" style="width:30%;margin-bottom: 3px;"></select>\
    <textarea class="bt-input-text" style="height: 320px; line-height:18px;" id="textBody"></textarea>\
    <button id="onlineEditFileBtn" class="btn btn-success btn-sm" style="margin-top:10px;">' + t('public.save_3', '保存') + '</button>\
    <ul class="help-info-text c7 ptb15">\
      <li>' + t('public.this_is', '此处为') + ' ' + _name + (version ? ' ' + version : '') + ' ' + t('public.main_configuration_file_if_2', '主配置文件,若您不了解配置规则,请勿随意修改。') + '</li>\
    </ul>';
  $(".soft-man-con").html(con);
  function getFileName(file) {
    var list = file.split('/');
    var f = list[list.length - 1];
    return f;
  }
  var editor;
  function saveDataFunc() {
    $("#textBody").text(editor.getValue());
    pluginConfigSave(fileName);
  }
  function loadTextBody(fileName) {
    $.post('/files/get_body', 'path=' + fileName, function (rdata) {
      if (!rdata.status) {
        layer.msg(rdata.msg, {
          icon: 0,
          time: 2000,
          shade: [0.3, '#000']
        });
        return;
      }
      $("#textBody").empty().text(rdata.data.data);
      $(".CodeMirror").remove();
      editor = CodeMirror.fromTextArea(document.getElementById("textBody"), {
        extraKeys: {
          "Ctrl-Space": "autocomplete",
          "Ctrl-F": function (cm) {
            showAdvancedSearchDialog(cm, false);
          },
          "Ctrl-H": function (cm) {
            showAdvancedSearchDialog(cm, true);
          },
          "Ctrl-S": function () {
            saveDataFunc();
          },
          "Cmd-S": function () {
            saveDataFunc();
          }
        },
        lineNumbers: true,
        matchBrackets: true
      });
      editor.focus();
      $(".CodeMirror-scroll").css({
        "height": "300px",
        "margin": 0,
        "padding": 0
      });
      $("#onlineEditFileBtn").on('click', function () {
        saveDataFunc();
      });
    }, 'json');
  }
  var fileName = '';
  $.post('/plugins/run', {
    name: _name,
    func: _config_tpl_func,
    version: version
  }, function (data) {
    var rdata = JSON.parse(data.data);
    for (var i = 0; i < rdata.length; i++) {
      $('#config_tpl').append('<option value="' + rdata[i] + '">' + getFileName(rdata[i]) + '</option>');
    }
    if (rdata.length > 0) {
      loadTextBody(rdata[0]);
    }
    $('#config_tpl').on('change', function () {
      var selected = $(this).val();
      fileName = selected;
      var loadT = layer.msg(lan && lan.public && t('public.retrieving_configuration_template_1') || "", {
        icon: 16,
        time: 0,
        shade: [0.3, '#000']
      });
      var _args = JSON.stringify({
        file: selected
      });
      $.post('/plugins/run', {
        name: _name,
        func: _read_config_tpl_func,
        version: version,
        args: _args
      }, function (data) {
        layer.close(loadT);
        var rdata = JSON.parse(data.data);
        if (!rdata.status) {
          layer.msg(rdata.msg, {
            icon: 0,
            time: 2000,
            shade: [0.3, '#000']
          });
          return;
        }
        $("#textBody").empty().text(rdata.data);
        $(".CodeMirror").remove();
        editor = CodeMirror.fromTextArea(document.getElementById("textBody"), {
          extraKeys: {
            "Ctrl-Space": "autocomplete",
            "Ctrl-F": "findPersistent",
            "Ctrl-H": "replaceAll",
            "Ctrl-S": function () {
              saveDataFunc();
            },
            "Cmd-S": function () {
              saveDataFunc();
            }
          },
          lineNumbers: true,
          matchBrackets: true
        });
        editor.focus();
        $(".CodeMirror-scroll").css({
          "height": "300px",
          "margin": 0,
          "padding": 0
        });
        $("#onlineEditFileBtn").off('click').on('click', function () {
          saveDataFunc();
        });
      }, 'json');
    });
  }, 'json');
}

//配置保存
function pluginConfigSave(fileName, callback) {
  var data = encodeURIComponent($("#textBody").val());
  var encoding = 'utf-8';
  var loadT = layer.msg(lan && lan.public && t('public.saving') || "", {
    icon: 16,
    time: 0
  });
  $.post('/files/save_body', 'data=' + data + '&path=' + fileName + '&encoding=' + encoding, function (rdata) {
    layer.close(loadT);
    showMsg(rdata.msg, function () {
      if (rdata.status && typeof callback == 'function') {
        callback();
      }
    }, {
      icon: rdata.status ? 1 : 2
    });
  }, 'json');
}
function pluginInitD(_name, _version, _suffix_name = '') {
  if (typeof _version == 'undefined') {
    _version = '';
  }
  var default_name = 'initd_status';
  if (_suffix_name != '') {
    default_name = 'initd_status_' + _suffix_name;
  }
  var loadT = layer.msg(lan && lan.public && t('public.loading_2') || "", {
    icon: 16,
    time: 0,
    shade: 0.3
  });
  $.post('/plugins/run', {
    name: _name,
    func: default_name,
    version: _version
  }, function (data) {
    layer.close(loadT);
    if (!data.status) {
      layer.msg(data.msg, {
        icon: 0,
        time: 3000,
        shade: [0.3, '#000']
      });
      return;
    }
    if (data.data != 'ok' && data.data != 'fail') {
      layer.msg(data.data, {
        icon: 0,
        time: 3000,
        shade: [0.3, '#000']
      });
      return;
    }
    if (data.data == 'ok') {
      pluginSetInitD(_name, _version, true, _suffix_name);
    } else {
      pluginSetInitD(_name, _version, false, _suffix_name);
    }
  }, 'json');
}
function pluginSetInitD(_name, _version, status, _suffix_name = '') {
  var default_name = status ? 'initd_uninstall' : 'initd_install';
  if (_suffix_name != '') {
    default_name = default_name + '_' + _suffix_name;
  }
  var serviceCon = ('<p class="status">' + (lan && lan.public && t('public.current_status_1') || '当前状态:') + '<span>') + (status ? lan && lan.public && t('public.loaded') || "" : lan && lan.public && t('public.not_loaded') || "") + '</span><span style="color: ' + (status ? '#20a53a;' : 'red;') + ' margin-left: 3px;" class="glyphicon ' + (status ? 'glyphicon glyphicon-play' : 'glyphicon-pause') + '"></span></p><div class="sfm-opt">\
            <button class="btn btn-default btn-sm" onclick="pluginOpInitD(\'' + _name + '\',\'' + _version + '\',\'' + default_name + '\',\'' + _suffix_name + '\')">' + (status ? lan && lan.public && t('public.uninstall') || "" : lan && lan.public && t('public.loading_3') || "") + '</button>\
        </div>';
  $(".soft-man-con").html(serviceCon);
}
function pluginOpInitD(a, _version, b, _suffix_name = '') {
  var c = "name=" + a + "&func=" + b + "&version=" + _version;
  var d = "";
  b = b.split('_' + _suffix_name)[0];
  switch (b) {
    case "initd_install":
      d = lan && lan.public && t('public.loading_4') || "";
      break;
    case "initd_uninstall":
      d = lan && lan.public && t('public.uninstall_1') || "";
      break;
  }
  _ver = _version;
  if (_version != '') {
    _ver = '【' + _version + '】';
  }
  layer.confirm(msgTpl(lan && lan.public && t('public.are_you_sure_you_1') || "", [d, a, _ver]), {
    icon: 3,
    closeBtn: 1
  }, function () {
    var e = layer.msg(msgTpl(lan && lan.public && t('public.serving_please_wait_moment_1') || "", [d, a, _ver]), {
      icon: 16,
      time: 0
    });
    $.post("/plugins/run", c, function (g) {
      layer.close(e);
      var f = g.data == 'ok' ? msgTpl(lan && lan.public && t('public.service_has_1') || "", [a, d, _ver]) : msgTpl(lan && lan.public && t('public.service_failed_1') || "", [a, d, _ver]);
      layer.msg(f, {
        icon: g.data == 'ok' ? 1 : 2
      });
      if (b == 'initd_install' && g.data == 'ok') {
        pluginSetInitD(a, _version, true);
      } else {
        pluginSetInitD(a, _version, false);
      }
      if (g.data != 'ok') {
        layer.msg(g.data, {
          icon: 2,
          time: 0,
          shade: 0.3,
          shadeClose: true
        });
      }
    }, 'json').fail(function () {
      layer.close(e);
      layer.msg(lan && lan.public && t('public.system_error') || "", {
        icon: 0
      });
    });
  });
}
function pluginLogs(_name, version, func, line) {
  var _this = this;
  if (typeof version == 'undefined') {
    version = '';
  }
  var func_name = 'error_log';
  if (typeof func != 'undefined') {
    func_name = func;
  }
  var file_line = 100;
  if (typeof line != 'undefined') {
    file_line = line;
  }
  var loadT = layer.msg(lan && lan.public && t('public.retrieving_log_path') || "", {
    icon: 16,
    time: 0,
    shade: [0.3, '#000']
  });
  $.post('/plugins/run', {
    name: _name,
    func: func_name,
    version: version
  }, function (data) {
    layer.close(loadT);
    try {
      var jdata = JSON.parse(data.data);
      if (!jdata['status']) {
        layer.msg(jdata.msg, {
          icon: 0,
          time: 2000,
          shade: [0.3, '#000']
        });
        return;
      }
    } catch (err) {/*console.log(err);*/}
    var loadT2 = layer.msg(lan && lan.public && t('public.retrieving_file_content_2') || "", {
      icon: 16,
      time: 0,
      shade: [0.3, '#000']
    });
    var fileName = data.data;
    $.post('/files/get_last_body', 'path=' + fileName + '&line=' + file_line, function (rdata) {
      layer.close(loadT2);
      if (!rdata.status) {
        layer.msg(rdata.msg, {
          icon: 0,
          time: 2000,
          shade: [0.3, '#000']
        });
        return;
      }
      if (rdata.data == '') {
        rdata.data = lan && lan.public && t('public.there_are_currently_no_1') || "";
      }
      var h = parseInt($('.bt-w-menu').css('height')) - 40;
      var ebody = '<textarea readonly="" style="margin: 0px;height: ' + h + 'px;width: 100%;background-color: #333;color:#fff; padding:0 5px" id="info_log">' + rdata.data + '</textarea>';
      $(".soft-man-con").html(ebody);
      var ob = document.getElementById('info_log');
      ob.scrollTop = ob.scrollHeight;
    }, 'json');
  }, 'json');
}
function pluginRollingLogs(_name, version, func, _args, line) {
  if (typeof version == 'undefined') {
    version = '';
  }
  var func_name = 'error_log';
  if (typeof func != 'undefined') {
    func_name = func;
  }
  var file_line = 100;
  if (typeof line != 'undefined') {
    file_line = line;
  }
  var reqTimer = null;
  function requestLogs(fileName) {
    $.post('/files/get_last_body', 'path=' + fileName + '&line=' + file_line, function (rdata) {
      if (!rdata.status) {
        return;
      }
      if (rdata.data == '') {
        rdata.data = lan && lan.public && t('public.there_are_currently_no_2') || "";
      }
      var ebody = '<textarea readonly="readonly" style="margin: 0px;width: 100%;height: 360px;background-color: #333;color:#fff; padding:0 5px" id="roll_info_log">' + rdata.data + '</textarea>';
      $("#plugins_rolling_logs").html(ebody);
      var ob = document.getElementById('roll_info_log');
      ob.scrollTop = ob.scrollHeight;
    }, 'json');
  }
  layer.open({
    type: 1,
    title: _name + (lan && lan.public && t('public.log') || ""),
    area: '640px',
    end: function () {
      if (reqTimer) {
        clearInterval(reqTimer);
      }
    },
    content: '<div class="change-default pd20" id="plugins_rolling_logs">\
        	<textarea readonly="readonly" style="margin: 0px;width: 100%;height: 360px;background-color: #333;color:#fff; padding:0 5px" id="roll_info_log"></textarea>\
        </div>',
    success: function () {
      $.post('/plugins/run', {
        name: _name,
        func: func_name,
        version: version,
        args: _args
      }, function (data) {
        var fileName = data.data;
        requestLogs(fileName);
        reqTimer = setInterval(function () {
          requestLogs(fileName);
        }, 1000);
      }, 'json');
    }
  });
}
function pluginStandAloneLogs(_name, version, func, _args, line) {
  if (typeof version == 'undefined') {
    version = '';
  }
  var func_name = 'error_log';
  if (typeof func != 'undefined') {
    func_name = func;
  }
  var file_line = 100;
  if (typeof line != 'undefined') {
    file_line = line;
  }
  layer.open({
    type: 1,
    title: _name + (lan && lan.public && t('public.log_1') || ""),
    area: '640px',
    content: '<div class="change-default pd20" id="plugins_stand_alone_logs">\
        	<textarea readonly="readonly" style="margin: 0px;width: 100%;height: 360px;background-color: #333;color:#fff; padding:0 5px"></textarea>\
        	</div>'
  });
  $.post('/plugins/run', {
    name: _name,
    func: func_name,
    version: version,
    args: _args
  }, function (data) {
    var fileName = data.data;
    $.post('/files/get_last_body', 'path=' + fileName + '&line=' + file_line, function (rdata) {
      if (!rdata.status) {
        return;
      }
      if (rdata.data == '') {
        rdata.data = lan && lan.public && t('public.there_are_currently_no_3') || "";
      }
      var ebody = '<textarea readonly="" style="margin: 0px;width: 100%;height: 360px;background-color: #333;color:#fff; padding:0 5px">' + rdata.data + '</textarea>';
      $("#plugins_stand_alone_logs").html(ebody);
      var ob = document.getElementById('plugins_stand_alone_logs');
      ob.scrollTop = ob.scrollHeight;
    }, 'json');
  }, 'json');
}
/*** 其中功能,针对插件通过库使用 end ***/

$(function () {
  setInterval(function () {
    if (typeof yfVisible === 'function' && !yfVisible()) {
      return;
    }
    check_login();
  }, 6000);
  autoHeight();
});
$(window).on('resize', function () {
  autoHeight();
});
function aboutPanel() {
  var loadT = layer.msg(t('public.loading_instructions', '正在获取说明...'), {
    icon: 16,
    time: 0,
    shade: 0.3
  });
  $.get('/system/get_release_info', function (rdata) {
    layer.close(loadT);
    if (!rdata.status) {
      layer.msg(rdata.msg, {
        icon: 2
      });
      return;
    }
    var content = rdata.data;
    var renderContent = function () {
      var htmlContent = '';
      try {
        htmlContent = marked.parse(content);
      } catch (e) {
        htmlContent = '<pre>' + content + '</pre>';
      }
      return htmlContent;
    };
    var showRelease = function (htmlContent) {
      layer.open({
        type: 1,
        title: false,
        closeBtn: 0,
        area: ['850px', '812px'],
        shadeClose: true,
        content: '<div class="about-container" style="position: relative; padding-top: 0px;">' +
          '<div class="about-close" style="position: absolute; top: 15px; right: 20px; cursor: pointer; color: #999; font-size: 24px; font-weight: normal; transition: color 0.3s; line-height: 1;" onmouseover="this.style.color=\'#333\'" onmouseout="this.style.color=\'#999\'" onclick="layer.closeAll(\'page\')">×</div>' +
          '<div class="about-header" style="padding-top: 5px;">' +
          '<img src="/static/img/logo.webp" style="width: 160px; margin-bottom: 5px;">' +
          '<h2 style="margin-top: 5px;">' + t('public.yufeng_panel_btsimple', '御风面板（BtSimple）') + '</h2>' +
          '<p><a href="https://www.yftec.top" target="_blank" class="btlink" style="font-weight: bold;">' + t('public.quzhou_yufeng_technology_co', '衢州御风科技有限公司') + '</a> ' + t('public.proudly_presented_by', '荣誉出品') + '</p>' +
          '<div id="panel_resource_info" style="margin-top: 15px; height: 30px; line-height: 30px; margin-bottom: 10px;"></div>' +
          '</div>' +
          '<div class="about-content markdown-body" style="padding-top: 0;">' + htmlContent + '</div>' +
          '<div class="about-footer">' +
          '<p>&copy; 2026 <a href="https://www.yftec.top" target="_blank" class="btlink">' + t('public.quzhou_yufeng_technology_yftec', '衢州御风科技 (YFTEC)') + '</a> ' + t('public.all_rights_reserved_admin', '版权所有 | admin@yftec.top') + '</p>' +
          '</div>' +
          '</div>',
        success: function () {
          setTimeout(function () {
            $('#panel_resource_info').html('<span style="font-size: 13px; color: #666;"><img src="/static/img/loading.gif" style="width:14px; vertical-align:middle; margin-right:5px;" onerror="this.style.display=\'none\'">' + t('public.retrieving_panel_resource_usage', '正在获取面板占用资源...') + '</span>');
            $.get('/system/get_panel_resources', function (res) {
              if (res.status) {
                var resHtml = '<div style="display:inline-block; border-top: 1px solid #eaeaea; border-bottom: 1px solid #eaeaea; padding: 0 15px; font-size: 13px; background-color: #fcfcfc; border-radius: 2px;">' +
                  '<span style="color:#666; margin-right: 15px;">' + t('public.yufeng_panel_current_server', '御风面板当前占用服务器资源：') + '</span>' +
                  '<span><i class="glyphicon glyphicon-tasks" style="margin-right:4px; font-size:12px; color: #888;"></i>CPU <b style="color:#20a53a; font-family: \'Inter\', sans-serif;">' + res.data.cpu + '%</b></span>' +
                  '<span style="color:#ddd; margin: 0 15px;">|</span>' +
                  '<span><i class="glyphicon glyphicon-hdd" style="margin-right:4px; font-size:12px; color: #888;"></i>' + t('public.memory', '内存') + ' <b style="color:#20a53a; font-family: \'Inter\', sans-serif;">' + res.data.mem + ' MB</b></span>' +
                  '</div>';
                $('#panel_resource_info').html(resHtml);
              } else {
                $('#panel_resource_info').html('<span style="color: red;">' + t('public.failed_to_retrieve_resources', '获取资源失败') + '</span>');
              }
            }, 'json');
          }, 1000);
        }
      });
    };

    // 按需加载 marked（如果已全局可用则直接用，否则动态加载）
    if (typeof marked !== 'undefined') {
      showRelease(renderContent());
    } else {
      loadScript(staticUrl('/static/js/marked.min.js')).then(function () {
        showRelease(renderContent());
      }).catch(function () {
        showRelease('<pre>' + content + '</pre>');
      });
    }
  }, 'json');
}
function toggleMenuMini() {
  var body = document.body;
  var isMini = body.classList.toggle('sidebar-mini');
  localStorage.setItem('menuMini', isMini);
}
function showAdvancedSearchDialog(cm, isReplaceMode) {
  if (cm.state.advSearch) {
    if (isReplaceMode && !cm.state.advSearch.isReplaceMode) {
      cm.state.advSearch.replaceRow.style.display = 'flex';
      cm.state.advSearch.isReplaceMode = true;
    }
    cm.state.advSearch.searchInput.focus();
    return;
  }
  var wrapper = cm.getWrapperElement();
  var dialog = document.createElement('div');
  dialog.className = 'cm-advanced-search-dialog';
  dialog.style.cssText = 'position: absolute; top: 15px; right: 30px; z-index: 999; background: #fff; padding: 12px; border: 1px solid #ddd; box-shadow: 0 4px 12px rgba(0,0,0,0.15); border-radius: 4px; font-size: 13px; width: 320px; transition: all 0.2s;';
  var html = (window.YfI18n && YfI18n.renderTemplateToString && window.YF_TPL && YF_TPL.cmSearch ? ('<div style=\'display: flex; align-items: center; margin-bottom: 8px;\'>' + YfI18n.renderTemplateToString(YF_TPL.cmSearch.input) + YfI18n.renderTemplateToString(YF_TPL.cmSearch.prev) + YfI18n.renderTemplateToString(YF_TPL.cmSearch.next) + YfI18n.renderTemplateToString(YF_TPL.cmSearch.close) + '</div>' + '<div class=\'cm-replace-row\' style=\'display: ' + (isReplaceMode ? 'flex' : 'none') + '; align-items: center;\'>' + YfI18n.renderTemplateToString(YF_TPL.cmSearch.replaceInput) + YfI18n.renderTemplateToString(YF_TPL.cmSearch.replaceBtn) + YfI18n.renderTemplateToString(YF_TPL.cmSearch.replaceAllBtn) + '</div>' + '<div class=\'cm-search-info\' style=\'font-size: 12px; color: #999; margin-top: 5px; height: 16px;\'></div>') : '<div style=\'display: flex; align-items: center; margin-bottom: 8px;\'><input type=\'text\' class=\'cm-search-input bt-input-text\' placeholder=\'' + t('public.search_content','查找内容...') + '\' style=\'height:28px;line-height:28px;padding:0 8px;flex:1;margin-right:5px;min-width:0;\'><button type=\'button\' class=\'btn btn-default btn-sm cm-search-prev\' style=\'padding:4px 8px;margin-left:2px;\' title=\'' + t('public.previous','上一个') + '\'><i class=\'glyphicon glyphicon-chevron-up\'></i></button><button type=\'button\' class=\'btn btn-default btn-sm cm-search-next\' style=\'padding:4px 8px;margin-left:2px;\' title=\'' + t('public.next','下一个') + '\'><i class=\'glyphicon glyphicon-chevron-down\'></i></button><button type=\'button\' class=\'btn btn-default btn-sm cm-search-close\' style=\'padding:4px 8px;margin-left:5px;\' title=\'' + t('public.close','关闭') + '\'><i class=\'glyphicon glyphicon-remove\'></i></button></div><div class=\'cm-replace-row\' style=\'display: ' + (isReplaceMode ? 'flex' : 'none') + '; align-items: center;\'><input type=\'text\' class=\'cm-replace-input bt-input-text\' placeholder=\'' + t('public.replace_with','替换为...') + '\' style=\'height:28px;line-height:28px;padding:0 8px;flex:1;margin-right:5px;min-width:0;\'><button type=\'button\' class=\'btn btn-default btn-sm cm-replace-btn\' style=\'padding:4px 8px;margin-left:2px;\' title=\'' + t('public.replace_current','替换当前') + '\'>' + t('public.replace','替换') + '</button><button type=\'button\' class=\'btn btn-default btn-sm cm-replace-all-btn\' style=\'padding:4px 8px;margin-left:2px;\' title=\'' + t('public.replace_all','替换全部') + '\'>' + t('public.all_1','全部') + '</button></div><div class=\'cm-search-info\' style=\'font-size: 12px; color: #999; margin-top: 5px; height: 16px;\'></div>');
  dialog.innerHTML = html;

  wrapper.appendChild(dialog);
  var searchInput = dialog.querySelector('.cm-search-input');
  var replaceInput = dialog.querySelector('.cm-replace-input');
  var replaceRow = dialog.querySelector('.cm-replace-row');
  var infoText = dialog.querySelector('.cm-search-info');
  var state = {
    isReplaceMode: isReplaceMode,
    replaceRow: replaceRow,
    searchInput: searchInput,
    lastQuery: null,
    overlay: null,
    matchLine: null
  };
  cm.state.advSearch = state;
  function getQuery() {
    return searchInput.value;
  }
  function clearOverlay() {
    if (state.overlay) {
      cm.removeOverlay(state.overlay);
      state.overlay = null;
    }
  }
  function searchOverlay(query) {
    if (typeof query == 'string') query = new RegExp(query.replace(/[\-\[\]\/\{\}\(\)\*\+\?\.\\\^\$\|]/g, '\\$&'), 'gi');
    return {
      token: function (stream) {
        query.lastIndex = stream.pos;
        var match = query.exec(stream.string);
        if (match && match.index == stream.pos) {
          stream.pos += match[0].length || 1;
          return 'searching';
        } else if (match) {
          stream.pos = match.index;
        } else {
          stream.skipToEnd();
        }
      }
    };
  }
  function updateMatchCount(pos) {
    var query = getQuery();
    if (state.matchLine !== null) {
      cm.removeLineClass(state.matchLine, 'gutter', 'CodeMirror-search-match-line');
      state.matchLine = null;
    }
    if (!query) {
      infoText.innerText = '0 / 0';
      clearOverlay();
      return;
    }
    if (pos) {
      cm.addLineClass(pos.line, 'gutter', 'CodeMirror-search-match-line');
      state.matchLine = pos.line;
    }
    if (query !== state.lastQuery) {
      clearOverlay();
      state.overlay = searchOverlay(query);
      cm.addOverlay(state.overlay);
      state.lastQuery = query;
    }
    var cursor = cm.getSearchCursor(query, CodeMirror.Pos(cm.firstLine(), 0), false);
    var total = 0,
      current = 0;
    while (cursor.findNext()) {
      total++;
      if (current === 0 && CodeMirror.cmpPos(cursor.from(), pos) >= 0) {
        current = total;
      }
    }
    if (total > 0) {
      infoText.innerText = (current || 1) + ' / ' + total;
    } else {
      infoText.innerText = lan && lan.public && t('public.no_matches_found') || "";
    }
  }
  function findNext(reverse) {
    var query = getQuery();
    if (!query) return;
    var cursor = cm.getSearchCursor(query, reverse ? cm.getCursor('from') : cm.getCursor('to'), false);
    if (reverse ? !cursor.findPrevious() : !cursor.findNext()) {
      cursor = cm.getSearchCursor(query, reverse ? CodeMirror.Pos(cm.lastLine()) : CodeMirror.Pos(cm.firstLine(), 0), false);
      if (reverse ? !cursor.findPrevious() : !cursor.findNext()) return;
    }
    cm.setSelection(cursor.from(), cursor.to());
    cm.scrollIntoView({
      from: cursor.from(),
      to: cursor.to()
    }, 20);
    updateMatchCount(cursor.from());
  }
  function replaceNext() {
    var query = getQuery();
    if (!query) return;
    var replacement = replaceInput.value;
    var cursor = cm.getSearchCursor(query, cm.getCursor('from'), false);
    if (cursor.findNext()) {
      var selection = cm.getSelection();
      if (selection.toLowerCase() === query.toLowerCase()) {
        cursor.replace(replacement);
        findNext(false);
      } else {
        findNext(false);
      }
    }
  }
  function replaceAll() {
    var query = getQuery();
    if (!query) return;
    var replacement = replaceInput.value;
    cm.operation(function () {
      var cursor = cm.getSearchCursor(query, CodeMirror.Pos(cm.firstLine(), 0), false);
      while (cursor.findNext()) {
        cursor.replace(replacement);
      }
    });
    updateMatchCount(cm.getCursor('from'));
  }
  function closeDialog() {
    if (state.matchLine !== null) {
      cm.removeLineClass(state.matchLine, 'gutter', 'CodeMirror-search-match-line');
      state.matchLine = null;
    }
    clearOverlay();
    if (dialog.parentNode) dialog.parentNode.removeChild(dialog);
    delete cm.state.advSearch;
    cm.focus();
  }
  dialog.querySelector('.cm-search-next').onclick = function () {
    findNext(false);
  };
  dialog.querySelector('.cm-search-prev').onclick = function () {
    findNext(true);
  };
  dialog.querySelector('.cm-replace-btn').onclick = function () {
    replaceNext();
  };
  dialog.querySelector('.cm-replace-all-btn').onclick = function () {
    replaceAll();
  };
  dialog.querySelector('.cm-search-close').onclick = function () {
    closeDialog();
  };
  searchInput.onkeyup = function (e) {
    if (e.keyCode === 13) findNext(e.shiftKey);else if (e.keyCode === 27) closeDialog();else updateMatchCount(cm.getCursor('from'));
  };
  replaceInput.onkeyup = function (e) {
    if (e.keyCode === 13) replaceNext();else if (e.keyCode === 27) closeDialog();
  };
  var selection = cm.getSelection();
  if (selection && selection.indexOf('\n') === -1) {
    searchInput.value = selection;
    updateMatchCount(cm.getCursor('from'));
  }
  searchInput.focus();
}

/**
 * 御风面板全局统一现代化刷新按钮触发器（支持触觉反馈与平滑旋转动画）
 * @param {HTMLElement|string} el 触发按钮元素或选择器
 * @param {Function} [callback] 刷新业务回调，接收 done 回调函数参数
 */
function yfRefreshBtn(el, callback) {
  var $btn = $(el);
  $btn.addClass('rotating');

  var finished = false;
  var done = function () {
    if (!finished) {
      finished = true;
      setTimeout(function () {
        $btn.removeClass('rotating');
      }, 300);
    }
  };

  if (typeof callback === 'function') {
    try {
      var res = callback(done);
      if (res && typeof res.always === 'function') {
        res.always(done);
      } else if (res && typeof res.finally === 'function') {
        res.finally(done);
      } else {
        setTimeout(done, 500);
      }
    } catch (e) {
      console.error('yfRefreshBtn error:', e);
      done();
    }
  } else {
    setTimeout(done, 500);
  }
}

// 全局委托绑定：所有带有 .btn-refresh-icon 或 .yf-refresh-btn 类的按钮被点击时自动赋予旋转动画
$(document).on('click', '.btn-refresh-icon, .yf-refresh-btn, .soft-refresh-btn', function () {
  var $this = $(this);
  if (!$this.hasClass('rotating')) {
    $this.addClass('rotating');
    setTimeout(function () {
      $this.removeClass('rotating');
    }, 500);
  }
});