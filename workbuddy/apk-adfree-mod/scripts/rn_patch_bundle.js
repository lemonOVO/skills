#!/usr/bin/env node
/**
 * rn_patch_bundle.js — 按「反混淆文件里的语义定位 → 映射回原包偏移 → 插入代码」打补丁
 *
 * 用法示例:
 *   # 0) 先看看某个字符串在哪些模块里、render/componentDidMount 的键名
 *   node scripts/rn_patch_bundle.js --orig o.bundle --deob bundle_final.js --map posmap.json \
 *        --inspect '/ad_templa'
 *
 *   # 1) 广告路由页：不渲染但自动前进（防白屏，见 references/react-native.md 第五节）
 *   node scripts/rn_patch_bundle.js --orig o.bundle --deob bundle_final.js --map posmap.json \
 *        --out patched.js --skip-route '/ad_templa' --forward Splash
 *
 *   # 2) 纯广告浮层：直接不渲染
 *   node scripts/rn_patch_bundle.js ... --out patched.js --null-overlay '/ad_templa'
 *
 *   # 3) 注入网络层装饰器（hook 文件见 references/rn-hook-template.js）
 *   node scripts/rn_patch_bundle.js ... --out patched.js \
 *        --hook hook.js --hook-anchor ',C=U;e["default"]=C;'
 *
 *   # 4) 门禁表达式整体替换（先 --dry-run 看命中数）
 *   node scripts/rn_patch_bundle.js ... --out patched.js \
 *        --gate-regex '(\w+)\[(key)\]&&!\1\[(key2)\](?=\?)' --gate-repl '!1'
 *
 * 注意:
 *   - 参数里的 marker/anchor 都是「反混淆文件 bundle_final.js 里的字面量」，不是原包里的混淆代码
 *   - 打完后务必 `node --check patched.js`
 */
const fs = require('fs');

function arg(name, def) {
  const i = process.argv.indexOf('--' + name);
  if (i < 0) return def;
  const v = process.argv[i + 1];
  return (v === undefined || v.startsWith('--')) ? true : v;
}
const origPath = arg('orig'), deobPath = arg('deob'), mapPath = arg('map'), outPath = arg('out');
const inspect = arg('inspect');
const skipRoute = arg('skip-route');
const nullOverlay = arg('null-overlay');
const forward = arg('forward', 'Splash');
const hookPath = arg('hook');
const hookAnchor = arg('hook-anchor');
const gateRe = arg('gate-regex');
const gateRepl = arg('gate-repl');
const dry = !!arg('dry-run', false);

if (!origPath || !deobPath || !mapPath) {
  console.error(fs.readFileSync(__filename, 'utf8').split('*/')[0]);
  process.exit(1);
}

const orig = fs.readFileSync(origPath, 'utf8');
const deob = fs.readFileSync(deobPath, 'utf8');
const MAP = JSON.parse(fs.readFileSync(mapPath, 'utf8')).sort((a, b) => a[0] - b[0]);

// 反混淆偏移 → 原包偏移
function deobToOrig(D) {
  let shift = 0;
  for (const [ds, nl, os, ol] of MAP) {
    if (ds + nl <= D) { shift += (ol - nl); continue; }
    if (D >= ds) return os;      // 命中替换段内部 → 取原起点
    break;
  }
  return D + shift;              // 注意是 +，写反会插到完全错的位置
}

function moduleOf(pos) {
  const ms = deob.lastIndexOf('__d(function(', pos);
  const me = deob.indexOf('__d(function(', pos + 10);
  return { ms, me, mod: deob.slice(ms, me === -1 ? deob.length : me) };
}

function renderKeys(mod) {
  return [...mod.matchAll(/'([A-Za-z0-9_$]{2,16})':"render"/g)].map(x => x[1]);
}
function didMountKeys(mod) {
  return [...mod.matchAll(/'([A-Za-z0-9_$]{2,16})':"componentD"\+"idMount"/g)].map(x => x[1]);
}
function isRouteScreen(mod) {
  return mod.indexOf('"navigation"') >= 0 && mod.indexOf('"' + forward + '"') >= 0;
}

// 路由页：render 置空 + didMount 等条件就绪后自动前进（拿 onClose 走原逻辑，兜底自己 navigate）
function autoForward() {
  return 'try{var _s=this,_n=0;var _iv=setInterval(function(){_n++;try{' +
    'if(_s["_isMounted"]===false||_n>60){clearInterval(_iv);return;}' +
    'if(!g["api_host"])return;' +
    'var st=(_s["props"]||{})["Setting"]||{};if(st["isLoading"])return;' +
    'clearInterval(_iv);try{if(typeof _s["onClose"]==="function")_s["onClose"]();}catch(e){}' +
    'setTimeout(function(){try{if(_s["_isMounted"]!==false){var nav=(_s["props"]||{})["navigation"];' +
    'if(nav&&typeof nav["navigate"]==="function")nav["navigate"]("' + forward + '");}}catch(e){}},700);' +
    '}catch(e){}},300);}catch(e){}';
}

/* ---------- inspect 模式 ---------- */
if (inspect) {
  let p = -1, n = 0;
  while ((p = deob.indexOf(inspect, p + 1)) >= 0) {
    const { ms, mod } = moduleOf(p);
    const rk = renderKeys(mod), dk = didMountKeys(mod);
    console.log(`module@${ms}  route=${isRouteScreen(mod)}  render=${JSON.stringify(rk)}  didMount=${JSON.stringify(dk)}`);
    n++;
  }
  console.log(`hits: ${n}`);
  process.exit(0);
}

/* ---------- 收集插入点 ---------- */
const ins = [];
function pushInsert(dp, text, tag) { ins.push({ dp, text, tag }); }

const seen = new Set();   // 同一模块里 marker 可能出现多次（字符串表 + 代码），只处理一遍
function scan(marker, mode) {
  let p = -1;
  while ((p = deob.indexOf(marker, p + 1)) >= 0) {
    const { ms, mod } = moduleOf(p);
    const sig = marker + '|' + mode + '|' + ms;
    if (seen.has(sig)) continue;
    seen.add(sig);
    const route = isRouteScreen(mod);
    if (mode === 'route' && !route) continue;
    if (mode === 'overlay' && route) continue;
    for (const k of renderKeys(mod)) {
      const needle = '["' + k + '"],\'value\':function(){';
      const q = mod.indexOf(needle);
      if (q >= 0) pushInsert(ms + q + needle.length, 'return null;', `${mode}:render-null@${ms}`);
    }
    if (mode === 'route') {
      for (const k of didMountKeys(mod)) {
        const needle = '["' + k + '"],\'value\':function(){';
        const q = mod.indexOf(needle);
        if (q >= 0) pushInsert(ms + q + needle.length, autoForward(), `route:auto-forward@${ms}`);
      }
    }
  }
}
if (skipRoute) scan(skipRoute, 'route');
if (nullOverlay) scan(nullOverlay, 'overlay');

if (dry) {
  console.log('插入点统计:', ins.length);
  for (const o of ins) console.log(`  [dry] @deob${o.dp} (${o.tag}) -> ${o.text.slice(0, 50)}...`);
}
let out = orig;

// 插入（降序，避免偏移漂移）
const ops = ins.map(i => ({ op: deobToOrig(i.dp), text: i.text, tag: i.tag }))
  .sort((a, b) => b.op - a.op);
for (const o of ops) {
  if (dry) { console.log(`[dry] insert @${o.op} (${o.tag}) -> ${o.text.slice(0, 60)}...`); continue; }
  out = out.slice(0, o.op) + o.text + out.slice(o.op);
}

// hook 注入
if (hookPath) {
  if (!hookAnchor) { console.error('--hook 需要配 --hook-anchor（原包里唯一的锚点字符串）'); process.exit(1); }
  const hook = fs.readFileSync(hookPath, 'utf8').trim();
  const cnt = out.split(hookAnchor).length - 1;
  if (cnt !== 1) { console.error(`anchor 命中 ${cnt} 次，必须唯一。换一个更长的锚点。`); process.exit(1); }
  console.log('hook 注入 @anchor');
  if (!dry) {
    const idx = out.indexOf(hookAnchor) + hookAnchor.length;
    out = out.slice(0, idx) + hook + out.slice(idx);
  }
}

// 门禁替换
if (gateRe) {
  const re = new RegExp(gateRe, 'g');
  const hits = (out.match(re) || []).length;
  console.log('gate 命中:', hits);
  if (hits) {
    if (!gateRepl) { console.error('--gate-regex 需要配 --gate-repl'); process.exit(1); }
    if (!dry) out = out.replace(re, gateRepl);
  }
}

if (!dry) {
  if (!outPath) { console.error('缺少 --out'); process.exit(1); }
  fs.writeFileSync(outPath, out);
  console.log('written:', outPath, out.length);
  console.log('下一步: node --check ' + outPath);
} else {
  console.log('dry-run 结束（未写文件）');
}
