#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal local web console for the attendance helper.

Pure stdlib. Serves one HTML page and a small JSON API. Binds 127.0.0.1 by default.

    python web_server.py            # http://127.0.0.1:8765
    python app.py web --port 8765
"""

import argparse
import base64
import io
import json
import os
import sys
import threading
import time
import urllib.parse
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import app as A
except Exception:
    import __main__ as A
import captcha_runner as CR
import gxy_v6 as G
import mgd_auto as M
import report_gen as RG

LOCK = threading.Lock()

PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>工学云助手 · 控制台</title>
<style>
:root{--bg:#f5f6f8;--card:#fff;--line:#e3e6ec;--text:#1f2329;--sub:#6b7280;--pri:#2563eb;--ok:#16a34a;--bad:#dc2626;--warn:#d97706}
*{box-sizing:border-box}
body{margin:0;font:14px/1.55 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;background:var(--bg);color:var(--text)}
header{background:#fff;border-bottom:1px solid var(--line);padding:12px 20px;display:flex;align-items:center;gap:12px}
header h1{font-size:16px;margin:0;font-weight:600}
header .ver{font-size:12px;color:var(--sub)}
header .sp{flex:1}
main{max-width:1080px;margin:0 auto;padding:16px 16px 48px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:14px}
.card h2{font-size:13px;margin:0 0 10px;color:var(--sub);font-weight:600;letter-spacing:.5px}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
button{border:1px solid var(--line);background:#fff;border-radius:7px;padding:6px 12px;font-size:13px;cursor:pointer}
button:hover{border-color:#c3c9d4}
button.pri{background:var(--pri);color:#fff;border-color:var(--pri)}
button.dan{color:var(--bad)}
button:disabled{opacity:.45;cursor:not-allowed}
input,select,textarea{border:1px solid var(--line);border-radius:7px;padding:6px 9px;font-size:13px;font-family:inherit;background:#fff;color:var(--text)}
textarea{width:100%;min-height:120px;resize:vertical}
label{font-size:12px;color:var(--sub);display:block;margin-bottom:3px}
.f{flex:1 1 150px;min-width:130px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:middle}
th{color:var(--sub);font-weight:500;font-size:12px}
.pill{font-size:11px;padding:1px 7px;border-radius:99px;border:1px solid var(--line);color:var(--sub)}
.pill.on{color:var(--ok);border-color:#bbf7d0;background:#f0fdf4}
.pill.off{color:var(--sub);background:#f3f4f6}
.pill.warn{color:var(--warn);border-color:#fde68a;background:#fffbeb}
pre{background:#0f172a;color:#e2e8f0;padding:10px 12px;border-radius:8px;overflow:auto;max-height:280px;font-size:12px;margin:0}
.muted{color:var(--sub);font-size:12px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px}
.kv{font-size:12px;color:var(--sub)}
.kv b{display:block;font-size:15px;color:var(--text);font-weight:600;margin-top:2px}
.split{display:grid;grid-template-columns:1fr 1fr;gap:12px}
@media(max-width:760px){.split{grid-template-columns:1fr}}
#toast{position:fixed;right:16px;bottom:16px;display:flex;flex-direction:column;gap:8px;z-index:9}
#toast div{background:#111827;color:#fff;padding:8px 12px;border-radius:8px;font-size:12px;max-width:340px}
canvas#cap{background:#fff;border:1px solid var(--line);border-radius:8px;max-width:100%}
.tabs{display:flex;gap:6px;margin-bottom:12px;flex-wrap:wrap}
.tabs button.on{background:#eef2ff;border-color:#c7d2fe;color:#3730a3}
section.pane{display:none}
section.pane.on{display:block}
</style>
</head>
<body>
<header>
  <h1>工学云助手</h1><span class="ver" id="ver"></span>
  <span class="sp"></span>
  <button onclick="loadAll()">刷新</button>
</header>
<main>
  <div class="tabs">
    <button data-t="over" class="on" onclick="tab('over',this)">概览</button>
    <button data-t="acc" onclick="tab('acc',this)">账号</button>
    <button data-t="act" onclick="tab('act',this)">打卡与数据</button>
    <button data-t="rep" onclick="tab('rep',this)">报告</button>
    <button data-t="cap" onclick="tab('cap',this)">验证码</button>
    <button data-t="log" onclick="tab('log',this)">日志</button>
  </div>

  <section class="pane on" id="p-over">
    <div class="grid" id="stats"></div>
    <div class="card"><h2>诊断</h2><div id="diag" class="muted">…</div></div>
  </section>

  <section class="pane" id="p-acc">
    <div class="card">
      <h2>账号列表</h2>
      <table><thead><tr><th>代号</th><th>手机号</th><th>状态</th><th>地址</th><th>操作</th></tr></thead>
      <tbody id="accBody"></tbody></table>
      <p class="muted">密码只写不读；留空表示不修改。</p>
    </div>
    <div class="card">
      <h2>新增 / 编辑</h2>
      <div class="row">
        <div class="f"><label>代号</label><input id="u_name" placeholder="user1"></div>
        <div class="f"><label>手机号</label><input id="u_phone"></div>
        <div class="f"><label>密码</label><input id="u_pwd" type="password" placeholder="留空不改"></div>
      </div>
      <div class="row" style="margin-top:10px">
        <div class="f" style="flex:1 1 100%"><label>地址</label><input id="u_addr"></div>
      </div>
      <div class="row" style="margin-top:10px">
        <div class="f"><label>纬度</label><input id="u_lat"></div>
        <div class="f"><label>经度</label><input id="u_lng"></div>
        <div class="f"><label>省</label><input id="u_prov"></div>
        <div class="f"><label>市</label><input id="u_city"></div>
      </div>
      <div class="row" style="margin-top:10px">
        <div class="f"><label>上班</label><input id="u_in" value="08:30"></div>
        <div class="f"><label>下班</label><input id="u_out" value="17:30"></div>
        <div class="f"><label>星期 1-7</label><input id="u_days" value="1,2,3,4,5,6,7"></div>
        <div class="f"><label>滑块 x（可选）</label><input id="u_sx" placeholder="无 cv2 时手填"></div>
      </div>
      <div class="row" style="margin-top:12px">
        <button class="pri" onclick="saveUser()">保存</button>
        <button onclick="resetForm()">清空</button>
      </div>
    </div>
  </section>

  <section class="pane" id="p-act">
    <div class="card">
      <h2>操作</h2>
      <div class="row">
        <select id="act_user"></select>
        <button onclick="doAct('login')">登录</button>
        <button onclick="doAct('data')">取数据</button>
        <button onclick="doAct('state')">今日状态</button>
        <button onclick="doAct('addr')">地址</button>
        <button onclick="doAct('syncaddr')">回填坐标</button>
      </div>
      <div class="row" style="margin-top:10px">
        <button onclick="doAct('in')">上班打卡</button>
        <button onclick="doAct('out')">下班打卡</button>
        <button onclick="doAct('auto')">按排程判定</button>
        <button onclick="doAct('auto', true)">只判定不提交</button>
      </div>
      <pre id="actOut" style="margin-top:12px">…</pre>
    </div>
  </section>

  <section class="pane" id="p-rep">
    <div class="card">
      <h2>生成报告</h2>
      <div class="row">
        <select id="rep_user"></select>
        <select id="rep_type">
          <option value="week">周报</option><option value="day">日报</option><option value="month">月报</option>
        </select>
        <button onclick="genPaper()">生成预览</button>
        <button class="pri" onclick="submitPaper()">提交</button>
      </div>
      <div style="margin-top:10px"><textarea id="repText" placeholder="生成后可编辑再提交"></textarea></div>
      <div class="muted" id="repMeta"></div>
    </div>
  </section>

  <section class="pane" id="p-cap">
    <div class="split">
      <div class="card">
        <h2>离线识别</h2>
        <canvas id="cap" width="310" height="155"></canvas>
        <div class="row" style="margin-top:10px">
          <input type="file" id="capFile" accept="image/png,image/jpeg">
        </div>
        <div class="row" style="margin-top:8px">
          <input id="capWords" class="f" placeholder="词列表，逗号分隔，如 河,报,拿">
          <button class="pri" onclick="solveCap()">识别</button>
        </div>
      </div>
      <div class="card">
        <h2>结果</h2>
        <pre id="capOut" style="margin:0">…</pre>
        <div class="row" style="margin-top:10px">
          <select id="capUser"></select>
          <button onclick="fetchCap()">从平台取题并识别</button>
        </div>
      </div>
    </div>
  </section>

  <section class="pane" id="p-log">
    <div class="card"><h2>运行日志（最近 200 行）</h2><pre id="logBox">…</pre></div>
  </section>
</main>
<div id="toast"></div>
<script>
const $ = id => document.getElementById(id);
let OV = {};
function toast(m){const d=document.createElement('div');d.textContent=m;$('toast').appendChild(d);setTimeout(()=>d.remove(),3500)}
async function api(path, body){
  const r = await fetch(path, body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});
  const t = await r.text();
  let j; try{ j=JSON.parse(t) }catch(e){ j={ok:false,error:t.slice(0,300)} }
  if(!r.ok && j.ok===undefined) j={ok:false,error:'HTTP '+r.status};
  return j;
}
function tab(name, btn){
  document.querySelectorAll('.pane').forEach(p=>p.classList.remove('on'));
  $('p-'+name).classList.add('on');
  document.querySelectorAll('.tabs button').forEach(b=>b.classList.remove('on'));
  btn.classList.add('on');
}
async function loadAll(){
  OV = await api('/api/overview');
  $('ver').textContent = 'v' + (OV.version||'');
  const users = OV.users||[];
  const on = users.filter(u=>u.enabled).length;
  $('stats').innerHTML = [
    ['版本', OV.version||'-'],
    ['账号', users.length + ' 个 / 启用 ' + on],
    ['配置', OV.config_path||'-'],
    ['验证码后端', (OV.backends||[]).join(' + ')||'无'],
  ].map(x=>`<div class="card kv" style="margin:0">${x[0]}<b>${x[1]}</b></div>`).join('');
  $('diag').textContent = JSON.stringify(OV.diag||{}, null, 2);
  const opts = users.map(u=>`<option value="${u.name}">${u.name} · ${u.phone||'-'}</option>`).join('');
  ['act_user','rep_user','capUser'].forEach(id=>{$(id).innerHTML = opts || '<option value="">无账号</option>'});
  $('accBody').innerHTML = users.map(u=>`<tr>
    <td>${u.name}</td><td>${u.phone||'-'}</td>
    <td><span class="pill ${u.enabled?'on':'off'}">${u.enabled?'启用':'停用'}</span>
        <span class="pill ${u.logged?'on':'off'}">${u.logged?'已登录':'未登录'}</span>
        ${u.cooldown?`<span class="pill warn">冷却 ${u.cooldown}s</span>`:''}</td>
    <td class="muted">${(u.address||'-').slice(0,26)}</td>
    <td>
      <button onclick="toggleUser('${u.name}',${u.enabled?1:0})">${u.enabled?'停用':'启用'}</button>
      <button onclick="editUser('${u.name}')">编辑</button>
      <button class="dan" onclick="delUser('${u.name}')">删除</button>
    </td></tr>`).join('') || '<tr><td colspan="5" class="muted">暂无账号</td></tr>';
  loadLog();
}
function editUser(name){
  const u = (OV.users||[]).find(x=>x.name===name); if(!u) return;
  $('u_name').value=u.name; $('u_phone').value=u.phone||''; $('u_pwd').value='';
  $('u_addr').value=u.address||''; $('u_lat').value=u.latitude||''; $('u_lng').value=u.longitude||'';
  $('u_prov').value=u.province||''; $('u_city').value=u.city||'';
  $('u_in').value=u.in_time||'08:30'; $('u_out').value=u.out_time||'17:30';
  $('u_days').value=(u.days||[1,2,3,4,5,6,7]).join(','); $('u_sx').value=u.slider_x||'';
  tab('acc', document.querySelector('.tabs button[data-t="acc"]'));
}
function resetForm(){['u_name','u_phone','u_pwd','u_addr','u_lat','u_lng','u_prov','u_city','u_sx'].forEach(i=>$(i).value='')}
async function saveUser(){
  const body = {
    name:$('u_name').value.trim(), phone:$('u_phone').value.trim(), password:$('u_pwd').value,
    address:$('u_addr').value.trim(), latitude:$('u_lat').value.trim(), longitude:$('u_lng').value.trim(),
    province:$('u_prov').value.trim(), city:$('u_city').value.trim(),
    in_time:$('u_in').value.trim()||'08:30', out_time:$('u_out').value.trim()||'17:30',
    days:$('u_days').value.trim(), slider_x:$('u_sx').value.trim()
  };
  if(!body.name){ toast('代号必填'); return }
  const r = await api('/api/user/save', body);
  toast(r.ok ? '已保存' : ('失败: '+(r.error||'')));
  if(r.ok){ loadAll() }
}
async function toggleUser(name, cur){
  const r = await api('/api/user/toggle', {name, enabled: !cur});
  toast(r.ok ? '已切换' : ('失败: '+(r.error||''))); loadAll();
}
async function delUser(name){
  if(!confirm('删除账号 '+name+' ?')) return;
  const r = await api('/api/user/delete', {name});
  toast(r.ok ? '已删除' : ('失败: '+(r.error||''))); loadAll();
}
async function doAct(action, dry){
  const name = $('act_user').value; if(!name){ toast('先选账号'); return }
  $('actOut').textContent = '执行中…';
  const r = await api('/api/action', {name, action, dry: !!dry});
  $('actOut').textContent = (r.ok?'':'[FAIL] '+(r.error||'')+'\n') + (r.text||'');
  loadAll();
}
async function genPaper(){
  const name=$('rep_user').value, rtype=$('rep_type').value;
  if(!name){ toast('先选账号'); return }
  const r = await api('/api/paper', {name, rtype});
  if(!r.ok){ toast('失败: '+(r.error||'')); return }
  $('repText').value = r.text||''; $('repMeta').textContent = JSON.stringify(r.meta||{});
}
async function submitPaper(){
  const name=$('rep_user').value, rtype=$('rep_type').value, text=$('repText').value;
  if(!name || !text.trim()){ toast('先生成内容'); return }
  const r = await api('/api/paper/submit', {name, rtype, content: text});
  toast(r.ok ? '提交成功' : ('提交失败: '+(r.error||'')));
  if(r.text) $('repMeta').textContent = r.text;
}
$('capFile').addEventListener('change', e=>{
  const f = e.target.files[0]; if(!f) return;
  const img = new Image();
  img.onload = ()=>{ const c=$('cap'), x=c.getContext('2d'); x.clearRect(0,0,310,155); x.drawImage(img,0,0,310,155) };
  img.src = URL.createObjectURL(f);
});
function capB64(){
  const c = $('cap'); return c.toDataURL('image/png').split(',')[1];
}
async function solveCap(){
  const words = $('capWords').value.trim(); if(!words){ toast('填词列表'); return }
  $('capOut').textContent='识别中…';
  const r = await api('/api/captcha/solve', {image: capB64(), words});
  $('capOut').textContent = JSON.stringify(r, null, 2);
}
async function fetchCap(){
  const name = $('capUser').value; if(!name){ toast('先选账号'); return }
  $('capOut').textContent='取题中…';
  const r = await api('/api/captcha/fetch', {name});
  $('capOut').textContent = JSON.stringify(r, null, 2);
  if(r.image){ const img = new Image(); img.onload=()=>{const c=$('cap'),x=c.getContext('2d');x.clearRect(0,0,310,155);x.drawImage(img,0,0,310,155)}; img.src='data:image/png;base64,'+r.image; }
  if(r.words) $('capWords').value = (r.words||[]).join(',');
}
async function loadLog(){
  const r = await api('/api/log?n=200');
  $('logBox').textContent = r.text||'（空）';
}
loadAll();
setInterval(()=>{ if($('p-log').classList.contains('on')) loadLog() }, 5000);
</script>
</body>
</html>
"""


def _cfg():
    return A.load_cfg()


def _save(c):
    A.save_cfg(c)


def _store():
    return os.path.join(A.BASE, "state.json")


def _state():
    p = _store()
    if not os.path.exists(p):
        return {}
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}


def _mask_users(c):
    st = _state()
    sess = st.get("sessions", {})
    cool = st.get("cooldown", {})
    now = time.time()
    out = []
    for u in c.get("users", []):
        loc = u.get("location") or {}
        sch = u.get("schedule") or {}
        s = sess.get(u.get("name")) or {}
        left = 0
        if cool.get(u.get("name")):
            left = max(0, int(cool[u["name"]] + M.COOLDOWN_SEC - now))
        out.append({
            "name": u.get("name"), "phone": u.get("phone"), "enabled": bool(u.get("enabled")),
            "logged": bool(s and s.get("token")), "cooldown": left,
            "address": loc.get("address", ""), "latitude": loc.get("latitude", ""),
            "longitude": loc.get("longitude", ""), "province": loc.get("province", ""),
            "city": loc.get("city", ""), "lastDetailAddress": loc.get("lastDetailAddress", ""),
            "in_time": sch.get("in_time", "08:30"), "out_time": sch.get("out_time", "17:30"),
            "days": sch.get("days", [1, 2, 3, 4, 5, 6, 7]),
            "slider_x": (u.get("captcha") or {}).get("slider_x", ""),
            "planId": u.get("planId", ""),
        })
    return out


def overview():
    c = _cfg()
    A.apply_cfg(c)
    sc = CR.selftest()
    diag = {"version": A.VERSION, "backends": sc.get("backends"), "config": A.CFG_PATH,
            "state": os.path.exists(_store())}
    if sc.get("stdlib_error"):
        diag["stdlib_error"] = sc["stdlib_error"]
    if sc.get("ddddocr_error"):
        diag["ddddocr_error"] = sc["ddddocr_error"]
    return {"ok": True, "version": A.VERSION, "users": _mask_users(c), "backends": sc.get("backends"),
            "config_path": A.CFG_PATH, "diag": diag, "contact": A.MAIL, "group": A.GROUP}


def capture(fn, *args, **kw):
    buf = io.StringIO()
    with redirect_stdout(buf):
        try:
            res = fn(*args, **kw)
            err = ""
        except Exception as e:
            res = None
            err = "%s: %s" % (type(e).__name__, e)
    text = buf.getvalue()
    return res, text, err


def _find(c, name):
    for u in c.get("users", []):
        if u.get("name") == name:
            return u
    return None


def user_save(p):
    c = _cfg()
    name = (p.get("name") or "").strip()
    if not name:
        return {"ok": False, "error": "name required"}
    u = _find(c, name)
    if u is None:
        import copy
        u = copy.deepcopy(A.USER_TPL)
        u["name"] = name
        u["enabled"] = True
        c.setdefault("users", []).append(u)
    if p.get("phone") is not None:
        u["phone"] = str(p.get("phone") or "").strip()
    if p.get("password"):
        u["password"] = str(p.get("password"))
    loc = u.setdefault("location", {})
    for k_cfg, k_p in (("address", "address"), ("latitude", "latitude"), ("longitude", "longitude"),
                       ("province", "province"), ("city", "city")):
        if p.get(k_p) is not None:
            loc[k_cfg] = str(p.get(k_p) or "").strip()
    loc.setdefault("country", "中国")
    sch = u.setdefault("schedule", {})
    if p.get("in_time"):
        sch["in_time"] = p["in_time"]
    if p.get("out_time"):
        sch["out_time"] = p["out_time"]
    if p.get("days"):
        try:
            ds = [int(x) for x in str(p["days"]).replace("，", ",").split(",") if x.strip()]
            if ds:
                sch["days"] = ds
        except Exception:
            pass
    cap = u.setdefault("captcha", {"enable": True, "max_try": 2, "min_score": 0.42})
    if p.get("slider_x") not in (None, ""):
        try:
            cap["slider_x"] = float(p["slider_x"])
        except Exception:
            pass
    _save(c)
    return {"ok": True}


def user_delete(p):
    c = _cfg()
    c["users"] = [u for u in c.get("users", []) if u.get("name") != p.get("name")]
    _save(c)
    return {"ok": True}


def user_toggle(p):
    c = _cfg()
    u = _find(c, p.get("name"))
    if not u:
        return {"ok": False, "error": "not found"}
    u["enabled"] = bool(p.get("enabled"))
    _save(c)
    return {"ok": True}


def action(p):
    c = _cfg()
    A.apply_cfg(c)
    name = p.get("name")
    cmd = p.get("action")
    u = _find(c, name)
    if not u:
        return {"ok": False, "error": "unknown account"}
    us = [u]
    dry = bool(p.get("dry"))
    if cmd == "login":
        res, text, err = capture(A.do_login, us)
        ok = err == ""
    elif cmd in ("in", "out", "auto"):
        mode = {"in": "in", "out": "out", "auto": "auto"}[cmd]
        res, text, err = capture(A.do_punch, us, mode, dry=dry)
        ok = err == ""
    elif cmd == "data":
        res, text, err = capture(A.do_data, us)
        ok = err == ""
    elif cmd == "state":
        def _st():
            s = M.session(u)
            M.show_state(u, s, M.ensure_plan(u, s))
        res, text, err = capture(_st)
        ok = err == ""
    elif cmd == "addr":
        res, text, err = capture(A.do_addr, us)
        ok = err == ""
    elif cmd == "syncaddr":
        res, text, err = capture(A.syncaddr, us, bool(not dry))
        ok = err == ""
    else:
        return {"ok": False, "error": "unknown action"}
    return {"ok": ok and not err, "text": text.strip(), "error": err}


def paper_preview(p):
    c = _cfg()
    A.apply_cfg(c)
    u = _find(c, p.get("name"))
    if not u:
        return {"ok": False, "error": "unknown account"}
    rtype = p.get("rtype") or "week"
    try:
        sess = M.session(u)
        pid = M.ensure_plan(u, sess)
        text, meta = RG.build(u, sess, pid, rtype)
        return {"ok": True, "text": text, "meta": meta}
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}


def paper_submit(p):
    c = _cfg()
    A.apply_cfg(c)
    u = _find(c, p.get("name"))
    if not u:
        return {"ok": False, "error": "unknown account"}
    rtype = p.get("rtype") or "week"
    text = (p.get("content") or "").strip()
    if not text:
        return {"ok": False, "error": "empty content"}
    try:
        sess = M.session(u)
        pid = M.ensure_plan(u, sess)
        _, meta = RG.build(u, sess, pid, rtype, custom=text)
        r = G.paper_save(sess["token"], sess["userId"], pid, rtype, meta["title"], text,
                         start_time=meta["startTime"], end_time=meta["endTime"],
                         weeks_str=meta.get("weeks"), yearmonth=meta.get("yearmonth"),
                         rolekey=u.get("rolekey", "student"))
        ok = r.get("code") == 200
        return {"ok": ok, "text": "code=%s msg=%s" % (r.get("code"), r.get("msg")),
                "error": "" if ok else str(r.get("msg"))}
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}


def cap_solve(p):
    r = CR.locate(p.get("image") or "", p.get("words") or [], prefer=p.get("prefer"))
    return r


def cap_fetch(p):
    c = _cfg()
    A.apply_cfg(c)
    u = _find(c, p.get("name"))
    if not u:
        return {"ok": False, "error": "unknown account"}
    try:
        sess = M.session(u)
        pid = M.ensure_plan(u, sess)
        r = G.post("/attendence/clock/v1/get", {"planId": pid, "t": G.ts()},
                   sess["token"], sess["userId"], u.get("rolekey", "student"))
        d = r.get("data") or {}
        if not d.get("secretKey"):
            return {"ok": False, "error": "fetch challenge failed: %s" % r.get("msg")}
        words = d.get("wordList") or []
        rr = CR.locate(d.get("originalImageBase64") or "", words,
                       min_score=(u.get("captcha") or {}).get("min_score"))
        rr.update(image=d.get("originalImageBase64"), words=words)
        return rr
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}


def tail_log(n=200):
    p = os.path.join(A.BASE, "run.log")
    if not os.path.exists(p):
        return {"ok": True, "text": ""}
    try:
        lines = open(p, encoding="utf-8", errors="replace").read().splitlines()
        return {"ok": True, "text": "\n".join(lines[-n:])}
    except Exception as e:
        return {"ok": False, "error": str(e)}


POST = {
    "/api/user/save": user_save,
    "/api/user/delete": user_delete,
    "/api/user/toggle": user_toggle,
    "/api/action": action,
    "/api/paper": paper_preview,
    "/api/paper/submit": paper_submit,
    "/api/captcha/solve": cap_solve,
    "/api/captcha/fetch": cap_fetch,
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        if u.path in ("/", "/index.html"):
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if u.path == "/api/overview":
            with LOCK:
                return self._json(overview())
        if u.path == "/api/log":
            q = urllib.parse.parse_qs(u.query)
            try:
                n = int((q.get("n") or ["200"])[0])
            except Exception:
                n = 200
            with LOCK:
                return self._json(tail_log(max(1, min(n, 1000))))
        if u.path == "/api/diag":
            with LOCK:
                return self._json({"ok": True, "diag": overview().get("diag")})
        return self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        u = urllib.parse.urlsplit(self.path)
        fn = POST.get(u.path)
        if not fn:
            return self._json({"ok": False, "error": "not found"}, 404)
        try:
            ln = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(ln) if ln else b"{}"
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception as e:
            return self._json({"ok": False, "error": "bad json: %s" % e}, 400)
        try:
            with LOCK:
                res = fn(payload)
        except Exception as e:
            res = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
        return self._json(res)


def serve(host="127.0.0.1", port=8765):
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = "http://%s:%d/" % ("127.0.0.1" if host in ("0.0.0.0", "") else host, port)
    print("[web] %s  (Ctrl+C to stop)" % url, flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[web] stopped", flush=True)
    finally:
        httpd.server_close()


def main():
    ap = argparse.ArgumentParser(description="local web console")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    serve(a.host, a.port)


if __name__ == "__main__":
    main()
