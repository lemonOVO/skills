#!/usr/bin/env node
/**
 * rn_deob_bundle.js — Metro bundle 字符串表反混淆（javascript-obfuscator 风格）
 *
 * 用法:
 *   node scripts/rn_deob_bundle.js <assets/index.android.bundle> [outDir=out]
 *
 * 产物:
 *   out/bundle_final.js   字符串已内联（可 grep 得到 /setting、API_XXX、中文文案）
 *   out/deltas.json       每个解码器的 {delta, raw}，供二次调试
 *   out/posmap.json       [[deobStart,newLen,origStart,origLen], ...] 供打补丁时映射回原包
 *
 * 原理:
 *   1) 按 __d(function( 切模块
 *   2) 解码器 = function _0xA(a,b){var arr=_0xG(); ...} + 紧跟的轮转 IIFE
 *      → 拼成一段可 vm 执行的代码，直接把数组转正，再用真函数枚举索引
 *   3) 跑不起来（依赖模块外变量）→ 词表+对象键一致性打分，暴力枚举 delta
 *   4) 全量替换，同时记录位置映射（这是后面能精确插补丁的前提）
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');

const srcPath = process.argv[2];
const outDir = process.argv[3] || 'out';
if (!srcPath) { console.error('usage: node rn_deob_bundle.js <bundle.js> [outDir]'); process.exit(1); }
const src = fs.readFileSync(srcPath, 'utf8');
fs.mkdirSync(outDir, { recursive: true });

/* ---------- 工具 ---------- */
function mg(s, start) { // 匹配 ()[]{} 到闭合
  let d = 0;
  for (let i = start; i < s.length; i++) {
    const c = s[i];
    if ('([{'.includes(c)) d++;
    else if (')]}'.includes(c)) { d--; if (d === 0) return i; }
  }
  return -1;
}
function scanBracket(s, i) { // 只在字符串感知下扫 []，用于取数组字面量
  let d = 0, q = 0;
  for (; i < s.length; i++) {
    const c = s[i];
    if (q) { if (c === '\\') i++; else if (c === q) q = 0; continue; }
    if (c === "'" || c === '"') { q = c; continue; }
    if (c === '[') d++;
    else if (c === ']') { d--; if (d === 0) return i; }
  }
  return -1;
}
function moduleStart(pos) {
  const i = src.lastIndexOf('__d(function(', pos);
  return i < 0 ? 0 : i;
}

/* ---------- 1) 收集解码器 ---------- */
const decRe = /function (_0x[0-9a-f]+)\((_0x[0-9a-f]+),(_0x[0-9a-f]+)\)\{var (_0x[0-9a-f]+)=(_0x[0-9a-f]+)\(\);/g;
let units = [], m;
while ((m = decRe.exec(src))) units.push({ pos: m.index, name: m[1], g1: m[2], g2: m[3], getter: m[5] });
console.error('decoders:', units.length);
if (!units.length) {
  fs.writeFileSync(path.join(outDir, 'bundle_final.js'), src);
  fs.writeFileSync(path.join(outDir, 'posmap.json'), '[]');
  console.error('没有解码器 —— 可能已是明文，直接复制');
  process.exit(0);
}

function getArrByGetter(getter) {
  const gi = src.indexOf('function ' + getter + '(){');
  if (gi < 0) return null;
  const chunk = src.slice(gi, gi + 30000);
  const b0 = chunk.indexOf('=[', 10);
  if (b0 < 0) return null;
  const st = b0 + 1, en = scanBracket(chunk, st);
  if (en < st) return null;
  try { return vm.runInNewContext('(' + chunk.slice(st, en + 1) + ')', {}, { timeout: 2000 }); }
  catch (e) { return null; }
}

/* ---------- 2) pass1: 直接跑解码器 ---------- */
let pass = {};        // getter -> {idx: string}
let deltas = {};      // getter -> {delta, raw}
for (const u of units) {
  const { pos, name, g1, g2, getter } = u;
  const base = Math.max(0, pos - 8000);
  const search = src.slice(base, pos + 900000);
  const marker = ',' + name + '(' + g1 + ',' + g2 + ');}';
  const de = search.indexOf(marker, pos - base);
  if (de < 0) continue;
  const decSrc = search.slice(pos - base, de + marker.length);
  const gi = search.indexOf('function ' + getter + '(){');
  if (gi < 0) continue;
  const gm = 'return ' + getter + '();}';
  const ge = search.indexOf(gm, gi);
  if (ge < 0) continue;
  const getterSrc = search.slice(gi, ge + gm.length);
  // 轮转 IIFE：((function(a,b){...})(GETTER, 0xNN)) 或 =GETTER()
  let rotSrc = '';
  for (const ps of ['\\(' + getter + '\\s*,', '=' + getter + '\\(\\)']) {
    const re = new RegExp(ps, 'g');
    let cm, brk = false;
    while ((cm = re.exec(search))) {
      const st = search.lastIndexOf('(function(', cm.index);
      if (st < 0 || cm.index - st > 5000) continue;
      const en = mg(search, st);
      if (en > cm.index) { rotSrc = search.slice(st, en + 1); brk = true; break; }
    }
    if (brk) break;
  }
  try {
    const ctx = {};
    vm.createContext(ctx);
    vm.runInContext(getterSrc + '\n' + decSrc + '\n' + rotSrc + '\n;this.__o=' + getter + '();', ctx, { timeout: 5000 });
    const arr = ctx.__o || [], fn = ctx[name];
    if (typeof fn === 'function' && arr.length) {
      const map = {};
      for (let i = 0; i < arr.length + 0x2000; i++) {
        try { const v = fn(i); if (typeof v === 'string') map[i] = v; } catch (e) {}
      }
      if (Object.keys(map).length) pass[getter] = map;
    }
  } catch (e) {}
}

/* ---------- 3) pass1b: 整模块 + 桩 执行（处理依赖外部变量的解码器） ---------- */
{
  const need = units.filter(u => !pass[u.getter]);
  for (const u of need) {
    const { pos, name, getter, g1, g2 } = u;
    const ms = moduleStart(pos);
    const search = src.slice(ms, pos + 900000);
    const marker = ',' + name + '(' + g1 + ',' + g2 + ');}';
    const de = search.indexOf(marker, pos - ms);
    if (de < 0) continue;
    const decEnd = ms + de + marker.length;
    let rotEnd = -1;
    for (const ps of ['\\(' + getter + '\\s*,', '=' + getter + '\\(\\)']) {
      const re = new RegExp(ps, 'g');
      let cm, brk = false;
      while ((cm = re.exec(search))) {
        const st = search.lastIndexOf('(function(', cm.index);
        if (st < 0 || cm.index - st > 5000) continue;
        const en = mg(search, st);
        if (en > cm.index) { rotEnd = ms + en + 1; brk = true; break; }
      }
      if (brk) break;
    }
    const cut = Math.max(decEnd, rotEnd > 0 ? rotEnd : 0);
    let body = src.slice(ms, cut).replace(/^__d\(function\(g,r,i,a,m,e,d\)\{/, '');
    const pre = "var g={},i=0,a=0,m={exports:{}},e={};" +
      "var d=new Proxy([],{get:function(){return 0;}});" +
      "var __stub=new Proxy(function(){},{get:function(){return __stub;},apply:function(){return __stub;}});" +
      "var r=function(){return __stub;};";
    const ctx = {};
    vm.createContext(ctx);
    try { vm.runInContext(pre + body, ctx, { timeout: 8000 }); } catch (e) {}
    try { vm.runInContext('this.__o=' + getter + '();', ctx, { timeout: 3000 }); } catch (e) {}
    try {
      const arr = ctx.__o || [], fn = ctx[name];
      if (typeof fn === 'function' && arr.length) {
        const map = {};
        for (let i2 = 0; i2 < arr.length + 0x2000; i2++) {
          try { const v = fn(i2); if (typeof v === 'string') map[i2] = v; } catch (e) {}
        }
        if (Object.keys(map).length) pass[getter] = map;
      }
    } catch (e) {}
  }
}

/* ---------- 4) 由 pass1 反推 delta ---------- */
for (const g in pass) {
  const raw = getArrByGetter(g);
  if (!raw) continue;
  const idxOf = {};
  raw.forEach((v, i) => { if (!(v in idxOf)) idxOf[v] = i; });
  const counts = {};
  for (const k in pass[g]) {
    const ri = idxOf[pass[g][k]];
    if (ri === undefined) continue;
    const d = ((parseInt(k, 10) - ri) % raw.length + raw.length) % raw.length;
    counts[d] = (counts[d] || 0) + 1;
  }
  let bd = -1, bs = -1;
  for (const d in counts) if (counts[d] > bs) { bs = counts[d]; bd = parseInt(d, 10); }
  if (bd >= 0) deltas[g] = { delta: bd, raw };
}

const VOC = new Set();
for (const g in pass) for (const k in pass[g]) VOC.add(pass[g][k]);
console.error('pass1 ok:', Object.keys(pass).length, '/ deltas:', Object.keys(deltas).length, '/ vocab:', VOC.size);

const WL = new Set(('defineProperty createElement prototype constructor undefined function stringify ' +
  'hasOwnProperty __esModule default push shift apply call length value get set object string number ' +
  'boolean style color width height flex center row column absolute relative Image Text View Component ' +
  'ScrollView TouchableOpacity StyleSheet Platform AsyncStorage then catch async await resolve reject ' +
  'Promise map filter forEach reduce concat split join replace substr substring toLowerCase toUpperCase ' +
  'indexOf parseInt parseFloat now floor random keys assign isArray from charCode atob btoa ' +
  'getItem setItem removeItem fetch JSON parse navigation navigate screen props state setState render ' +
  'componentDidMount componentWillUnmount onPress onLoad onError source uri title data status code ' +
  'message loading error success timeout interval request response headers body method credentials').split(/\s+/));

/* ---------- 5) pass2: 全量替换 + 位置映射 ---------- */
let out = [], cursor = 0, replaced = 0, okCnt = 0, failCnt = 0;
const MAP = [];
let globalShift = 0;
for (let u = 0; u < units.length; u++) {
  const { pos, getter } = units[u];
  const end = (u + 1 < units.length) ? units[u + 1].pos : src.length;
  out.push(src.slice(cursor, pos));
  let seg = src.slice(pos, end);
  let raw = null, delta = -1;
  if (deltas[getter]) { raw = deltas[getter].raw; delta = deltas[getter].delta; okCnt++; }
  else {
    raw = getArrByGetter(getter);
    if (raw && raw.length) {
      const keySet = new Set();
      for (const km of seg.matchAll(/'([A-Za-z_$][A-Za-z0-9_$]{2,30})'\s*:/g)) keySet.add(km[1]);
      const idxs = [...new Set([...seg.matchAll(/_0x[0-9a-f]+\s*\((0x[0-9a-f]+)\)/g)].map(x => parseInt(x[1], 16)))];
      let bd = -1, bs = -1;
      for (let d = 0; d < raw.length; d++) {
        let sc = 0;
        for (const ix of idxs) {
          const v = raw[((ix - d) % raw.length + raw.length) % raw.length];
          if (typeof v !== 'string') continue;
          if (VOC.has(v)) sc += 5;
          else if (keySet.has(v)) sc += 3;
          else if (WL.has(v)) sc += 1;
        }
        if (sc > bs) { bs = sc; bd = d; }
      }
      if (bd >= 0) { delta = bd; okCnt++; }
    }
  }
  if (delta >= 0 && raw) {
    let localShift = 0;
    seg = seg.replace(/_0x[0-9a-f]+\s*\((0x[0-9a-f]+)\)/g, (f, hex, off) => {
      const ix = parseInt(hex, 16);
      const v = raw[((ix - delta) % raw.length + raw.length) % raw.length];
      if (typeof v !== 'string') return f;
      const nv = JSON.stringify(v);
      MAP.push([pos + globalShift + off + localShift, nv.length, pos + off, f.length]);
      localShift += nv.length - f.length;
      replaced++;
      return nv;
    });
    globalShift += localShift;
  } else failCnt++;
  out.push(seg);
  cursor = end;
}
out.push(src.slice(cursor));

fs.writeFileSync(path.join(outDir, 'bundle_final.js'), out.join(''));
fs.writeFileSync(path.join(outDir, 'posmap.json'), JSON.stringify(MAP));
fs.writeFileSync(path.join(outDir, 'deltas.json'), JSON.stringify({
  deltas: Object.fromEntries(Object.entries(deltas).map(([g, v]) => [g, { delta: v.delta, len: v.raw.length }])),
  nameMap: Object.fromEntries(units.map(u => [u.name, u.getter]))
}));

const rest = (fs.readFileSync(path.join(outDir, 'bundle_final.js'), 'utf8')
  .match(/_0x[0-9a-f]+\(0x[0-9a-f]+\)/g) || []).length;
console.error('replaced:', replaced, '| decoders ok:', okCnt, 'fail:', failCnt, '| 残留调用:', rest);
console.error('产物:', path.join(outDir, 'bundle_final.js'), '(可以 grep /setting、API_、中文文案验证)');
