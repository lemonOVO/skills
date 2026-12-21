// 网络层装饰器模板（注入到 RN bundle 的网络模块尾部，`e["default"]=C;` 之后）
//
// 注入点识别：模块里有 fetchGet / fetchPost / fetchSkipEc 三个名字，尾行 `},<id>,[...]);`
// 注入位置：`e["default"]=C;` 之后、`},<id>,[...]);` 之前（保留外面的 }, 与依赖表）
//
// 依赖的模块内变量：U（网络对象）、r（metro require，可 r(2) 拿 react-native、r(398) 拿 ToastAndroid）
// 需要时打开 LOG 相关片段：release 包 console.log 不输出，用 ToastAndroid / Alert。

;(function(){try{
var UU=U;
if(!UU||UU.__adfree_patched)return;
UU.__adfree_patched=1;

// ---------- 可选：运行时日志（调试期打开，出包前删） ----------
var RN=null;try{RN=r(2);}catch(e){}
var TO=null;try{TO=RN&&RN["ToastAndroid"]||r(398)["default"];}catch(e){}
var LOGS=[];
function L(m){try{if(LOGS.length<64)LOGS.push(String(m).substring(0,120));}catch(e){}}
function T(m){try{if(TO)TO["show"](String(m).substring(0,70),0);}catch(e){}}
function dump(){try{if(RN&&RN["Alert"])RN["Alert"]["alert"]('MODLOG',LOGS.join('\n'),[{text:'OK'}]);}catch(e){}}
// 想看现场时改成「关键响应后 2s 弹」：在下面 wrapcb 里 if(path.indexOf('/chapter')>=0) setTimeout(dump,2500);
// try{setTimeout(dump,8000);}catch(e){}

var ofg=UU.fetchGet,ofsc=UU.fetchSkipEc,ofp=UU.fetchPost;

// ---------- 一、响应清污 ----------
var ADK={'adv':1,'adv_list':1,'advert':1,'advertise':1,'adv_type':1,'splash_top':1,
         'pop1_list':1,'float_ad':1,'pop_ad':1,'ad_list':1,'ad_info':1,'adInfo':1,
         'inter_ad':1,'open_ad':1};
function isAdNode(it){
  try{
    if(!it||typeof it!=='object'||Array.isArray(it))return false;
    if(it['adv_type']!==undefined||it['is_ad']!==undefined||
       it['ad_link']!==undefined||it['ad_url']!==undefined)return true;
  }catch(e){}
  return false;
}
function scrub(o,depth){
  if(!o||typeof o!=='object'||depth>10)return o;
  try{
    if(Array.isArray(o)){
      var keep=[];
      for(var i=0;i<o.length;i++){
        var it=o[i];
        if(isAdNode(it))continue;
        keep.push(scrub(it,depth+1));
      }
      o.length=0;                                  // 就地改，保持引用
      for(var j=0;j<keep.length;j++)o.push(keep[j]);
      return o;
    }
    var keys=[];for(var k in o)keys.push(k);
    for(var n=0;n<keys.length;n++){
      var kk=keys[n],v=o[kk];
      try{
        if(ADK[kk]&&v!==undefined&&v!==null&&v!==''){o[kk]=Array.isArray(v)?[]:null;}
        else scrub(v,depth+1);
      }catch(e){}
    }
  }catch(e){}
  return o;
}
function pathOf(s){
  try{var t=String(s||''),k=t.indexOf('://');
    if(k>0){var j=t.indexOf('/',k+3);if(j>0)return t.substring(j);}
    return t;}catch(e){return '';}
}
function wrapcb(cb,path){
  return function(r){
    try{scrub(r,0);}catch(e){}
    try{
      if(path&&path.indexOf('/setting')>=0){
        // 让本地广告缓存版本永不匹配 → 强制联网刷新 → 被下面的黑名单拦空
        g["ad_cache_version"]='mod'+((new Date()).getTime());
        setTimeout(function(){try{g["ad_cache_version"]='mod'+((new Date()).getTime());}catch(e){}},300);
      }
    }catch(e){}
    try{if(cb)cb(r);}catch(e){}
  };
}

// ---------- 二、登录后自动领每日奖励 ----------
function pget(u,p,cb){try{var r=ofg.call(UU,u,p,cb,function(){});if(r&&r["catch"])r["catch"](function(){});}catch(e){}}
function ppost(u,p){try{var r=ofp.call(UU,u,p,function(){},function(){});if(r&&r["catch"])r["catch"](function(){});}catch(e){}}
function baseOf(s){var i=s.indexOf('/login');return i>0?s.substring(0,i):'';}
var lastRun=0;
function onLogin(u,p,ok,er,invoke){
  var s=String(u||''),b=baseOf(s);
  var wrapped=wrapcb(function(r){
    try{
      if(r&&r['code']==200){
        var m=r['data']||{};
        var uid=m['uid']||(m['memberInfo']&&m['memberInfo']['uid'])||m['user_id'];
        if(uid&&b&&((new Date()).getTime()-lastRun>60000)){   // 60s 去重
          lastRun=(new Date()).getTime();
          pget(b+'/daily',{'user_id':uid},function(d){
            try{
              var dd=(d&&d['data'])||{};
              var did=dd['daily_id']||(dd['signList']&&dd['signList']['daily_id']);
              if(did)ppost(b+'/daily_chk',{'user_id':uid,'daily_id':did});
            }catch(e){}
          });
        }
      }
    }catch(e){}
    try{if(ok)ok(r);}catch(e){}
  },'/login');
  return invoke(u,p,wrapped,er);
}

// ---------- 三、拦截广告接口 ----------
function mk(fn){
  if(typeof fn!=='function')return null;
  return function(u,p,ok,er){
    var s=String(u||'');
    // 只拦真正的广告接口（名字像广告的内容接口会让首页白屏，见 references/react-native.md 第七节）
    if(s.indexOf('/advertise')>=0){
      var fake={'ok':true,'status':200,
        'json':function(){return Promise.resolve({'code':200,'data':{'adv':[],'ad_data':[]}});},
        'text':function(){return Promise.resolve('');}};
      try{if(ok)ok({'code':200,'data':{'adv':[],'ad_data':[]}});}catch(e){}
      return Promise.resolve(fake);
    }
    if(s.indexOf('/login')>=0){
      return onLogin(u,p,ok,er,function(a,b2,c,d2){return fn.call(UU,a,b2,c,d2);});
    }
    return fn.call(UU,u,p,wrapcb(ok,pathOf(s)),er);
  };
}
if(ofg)UU.fetchGet=mk(ofg)||ofg;
if(ofsc)UU.fetchSkipEc=mk(ofsc)||ofsc;
if(ofp)UU.fetchPost=mk(ofp)||ofp;

// ---------- 四、路由页跳过模板（放在目标组件 componentDidMount 内） ----------
// 场景：某路由页的「×」里才做 navigation.navigate("Splash")，置空 render 会白屏。
// 做法：render 仍 return null，但在此轮询条件就绪后自动前进。
/*
try{
  var _s=this,_n=0;
  var _iv=setInterval(function(){
    _n++;
    try{
      if(_s["_isMounted"]===false||_n>60){clearInterval(_iv);return;}
      if(!g["api_host"])return;                        // 线路未就绪，等
      var st=(_s["props"]||{})["Setting"]||{};
      if(st["isLoading"])return;
      clearInterval(_iv);
      try{if(typeof _s["onClose"]==="function")_s["onClose"]();}catch(e){}
      setTimeout(function(){
        try{
          if(_s["_isMounted"]!==false){
            var nav=(_s["props"]||{})["navigation"];
            if(nav&&typeof nav["navigate"]==="function")nav["navigate"]("Splash");
          }
        }catch(e){}
      },700);
    }catch(e){}
  },300);
}catch(e){}
*/

}catch(e){}})();
