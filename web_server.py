#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal local web console for the attendance helper.

Pure stdlib. Serves one HTML page and a small JSON API. Binds 127.0.0.1 by default.

    python web_server.py            # http://127.0.0.1:8765
    python app.py web --port 8765
"""

import argparse
import base64
import hmac
import secrets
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
AUTH_TOKEN = ""
MAX_BODY_BYTES = 5 * 1024 * 1024
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

PAGE = r"""
<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>工学云 / 蘑菇丁 助手 · 控制台</title>
<style>
:root{
  --bg:#f6f8fa; --card:#ffffff; --card-2:#f6f8fa; --line:#d0d7de;
  --text:#1f2328; --sub:#59636e; --pri:#0969da; --pri-dark:#0550ae; --pri-soft:#ddf4ff;
  --ok:#1a7f37; --ok-bg:#dafbe1; --ok-line:#aceebb;
  --bad:#d1242f; --bad-bg:#ffebe9; --warn:#9a6700; --warn-bg:#fff8c5; --warn-line:#eac54f;
  --code-bg:#f6f8fa; --code-text:#1f2328;
}
body.dark{
  --bg:#0d1117; --card:#0d1117; --card-2:#161b22; --line:#30363d;
  --text:#e6edf3; --sub:#7d8590; --pri:#2f81f7; --pri-dark:#1f6feb; --pri-soft:#121d2f;
  --ok:#3fb950; --ok-bg:#12261e; --ok-line:#238636;
  --bad:#f85149; --bad-bg:#2d1215; --warn:#d29922; --warn-bg:#2b2111; --warn-line:#9e6a03;
  --code-bg:#161b22; --code-text:#e6edf3;
}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;background:var(--bg);color:var(--text);
  font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
header{background:var(--card);border-bottom:1px solid var(--line)}
.hwrap{max-width:1080px;margin:0 auto;padding:12px 20px;display:flex;align-items:center;gap:12px}
.logo{width:32px;height:32px;border-radius:6px;flex:none;display:grid;place-items:center;
  color:var(--text);background:var(--card-2);border:1px solid var(--line)}
.logo svg{width:18px;height:18px}
.htitle h1{font-size:16px;margin:0;font-weight:600}
.htitle p{margin:0;font-size:12px;color:var(--sub)}
.ver{font-size:12px;color:var(--sub);border:1px solid var(--line);padding:1px 7px;border-radius:999px;white-space:nowrap}
.sp{flex:1}
main{max-width:1080px;margin:0 auto;padding:20px 20px 48px}
.tabs{display:flex;gap:2px;flex-wrap:wrap;border-bottom:1px solid var(--line);margin-bottom:20px}
.tabs button{border:0;background:transparent;color:var(--sub);padding:8px 14px;font-size:14px;cursor:pointer;
  border-bottom:2px solid transparent;margin-bottom:-1px;border-radius:0}
.tabs button:hover{color:var(--text)}
.tabs button.on{color:var(--text);font-weight:600;border-bottom-color:#fd8c73}
.card{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:16px;margin-bottom:16px}
.card h2{font-size:14px;margin:0 0 2px;font-weight:600}
.card .hint{margin:0 0 12px;font-size:12.5px;color:var(--sub)}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
button{border:1px solid var(--line);background:var(--card-2);color:var(--text);border-radius:6px;
  padding:6px 14px;font-size:13px;font-weight:500;cursor:pointer}
button:hover:not(:disabled){background:var(--pri-soft)}
button.pri{background:#1f883d;border-color:rgba(31,35,40,.15);color:#fff}
button.pri:hover:not(:disabled){background:#1a7f37}
body.dark button.pri{background:#238636}
body.dark button.pri:hover:not(:disabled){background:#2ea043}
button.dan{color:var(--bad);background:var(--card)}
button.dan:hover:not(:disabled){background:var(--bad-bg)}
button:disabled{opacity:.5;cursor:not-allowed}
button:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{
  outline:2px solid var(--pri);outline-offset:1px}
input,select,textarea{border:1px solid var(--line);border-radius:6px;padding:7px 10px;font-size:13.5px;
  font-family:inherit;background:var(--card);color:var(--text);width:100%}
input:focus,select:focus,textarea:focus{border-color:var(--pri);outline:2px solid var(--pri-soft)}
select{width:auto;min-width:180px}
textarea{width:100%;min-height:180px;resize:vertical;line-height:1.7}
label.check{display:flex;gap:8px;align-items:center;font-size:13.5px;font-weight:500;color:var(--text);margin:0;cursor:pointer}
label.check input{width:auto;margin:0}
.checks{display:flex;gap:18px;flex-wrap:wrap;padding:12px 0}
label{font-size:12.5px;font-weight:600;color:var(--text);display:block;margin-bottom:4px}
.f{flex:1 1 160px;min-width:140px}
.f.wide{flex:1 1 100%}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th,td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line);vertical-align:middle}
th{color:var(--sub);font-weight:600;font-size:12px;background:var(--card-2)}
tbody tr:hover{background:var(--card-2)}
tbody tr:last-child td{border-bottom:0}
.pill{display:inline-block;font-size:11.5px;font-weight:500;padding:1px 8px;border-radius:999px;
  border:1px solid var(--line);color:var(--sub);white-space:nowrap}
.pill.on{color:var(--ok);border-color:var(--ok-line);background:var(--ok-bg)}
.pill.off{background:var(--card-2)}
.pill.warn{color:var(--warn);border-color:var(--warn-line);background:var(--warn-bg)}
pre{background:var(--code-bg);color:var(--code-text);border:1px solid var(--line);padding:14px;border-radius:6px;
  overflow:auto;max-height:320px;font-size:12.5px;line-height:1.6;margin:0;
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;white-space:pre-wrap;word-break:break-word}
.muted{color:var(--sub);font-size:12.5px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:0;margin-bottom:16px;
  background:var(--card);border:1px solid var(--line);border-radius:6px;overflow:hidden}
.kv{padding:14px 16px;font-size:12.5px;color:var(--sub);border-right:1px solid var(--line)}
.kv:last-child{border-right:0}
.kv b{display:block;font-size:19px;color:var(--text);font-weight:600;margin-top:3px;word-break:break-all}
.split{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.split .card{margin-bottom:0}
#toast{position:fixed;right:16px;bottom:16px;display:flex;flex-direction:column;gap:8px;z-index:50}
#toast div{background:#1f2328;color:#fff;padding:10px 14px;border-radius:6px;font-size:13px;max-width:360px;
  border:1px solid var(--line)}
canvas#cap{background:#fff;border:1px solid var(--line);border-radius:6px;max-width:100%;width:100%;height:auto}
section.pane{display:none}
section.pane.on{display:block}
.actgroup{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.actgroup+.actgroup{margin-top:12px;padding-top:12px;border-top:1px solid var(--line)}
.themebtn{width:34px;height:32px;padding:0;display:grid;place-items:center}
.themebtn svg{width:16px;height:16px}
footer{max-width:1080px;margin:0 auto;padding:0 20px 24px;color:var(--sub);font-size:12px}
@media(max-width:760px){
  .hwrap{padding:10px 14px}.htitle p{display:none}
  main{padding:14px 12px 40px}
  .split{grid-template-columns:1fr}
  .tabs{overflow-x:auto;flex-wrap:nowrap}
  .tabs button{white-space:nowrap;padding:8px 11px}
  .kv{border-right:0;border-bottom:1px solid var(--line)}
  .kv:last-child{border-bottom:0}
  table,thead,tbody,tr,td{display:block;width:100%}
  thead{display:none}
  tbody tr{border:1px solid var(--line);border-radius:6px;padding:6px 12px;margin-bottom:10px}
  td{border:0;padding:5px 0}
  select{width:100%}
  .actgroup button{flex:1 1 42%}
}
</style>
</head>
<body>
<header>
  <div class="hwrap">
    <div class="logo" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg></div>
    <div class="htitle">
      <h1>工学云 / 蘑菇丁 助手</h1>
      <p>多账号打卡 · 报告生成 · 本机控制台</p>
    </div>
    <span class="ver" id="ver"></span>
    <span class="sp"></span>
    <button class="themebtn" id="themeBtn" title="切换深色 / 浅色" aria-label="切换深色或浅色主题">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>
    </button>
    <button onclick="loadAll()">刷新</button>
  </div>
</header>
<main>
  <nav class="tabs" aria-label="控制台页签">
    <button data-t="over" class="on" onclick="tab('over',this)">概览</button>
    <button data-t="acc" onclick="tab('acc',this)">账号</button>
    <button data-t="act" onclick="tab('act',this)">打卡与数据</button>
    <button data-t="rep" onclick="tab('rep',this)">报告</button>
    <button data-t="cap" onclick="tab('cap',this)">验证码</button>
    <button data-t="auto" onclick="tab('auto',this)">自动任务</button>
    <button data-t="log" onclick="tab('log',this)">日志</button>
  </nav>

  <section class="pane on" id="p-over">
    <div class="grid" id="stats"></div>
    <div class="card"><h2>诊断信息</h2><p class="hint">版本、验证码后端与配置路径。反馈问题时请先检查这里是否含个人信息。</p><pre id="diag">加载中…</pre></div>
  </section>

  <section class="pane" id="p-acc">
    <div class="card">
      <h2>账号列表</h2>
      <p class="hint">密码只写不读，编辑时留空表示不修改；更换手机号或密码后旧登录态自动失效。</p>
      <table><thead><tr><th>代号</th><th>手机号</th><th>状态</th><th>地址</th><th>操作</th></tr></thead>
      <tbody id="accBody"></tbody></table>
    </div>
    <div class="card">
      <h2>新增 / 编辑账号</h2>
      <p class="hint">地址与经纬度必须属于同一地点，并落在实习单位地理围栏内。</p>
      <div class="row">
        <div class="f"><label for="u_name">代号</label><input id="u_name" placeholder="user1" autocomplete="off"></div>
        <div class="f"><label for="u_phone">手机号</label><input id="u_phone" inputmode="tel" autocomplete="off"></div>
        <div class="f"><label for="u_pwd">密码</label><input id="u_pwd" type="password" placeholder="留空不改" autocomplete="new-password"></div>
      </div>
      <div class="row" style="margin-top:12px">
        <div class="f wide"><label for="u_addr">打卡地址</label><input id="u_addr" autocomplete="off"></div>
      </div>
      <div class="row" style="margin-top:12px">
        <div class="f"><label for="u_lat">纬度</label><input id="u_lat" inputmode="decimal"></div>
        <div class="f"><label for="u_lng">经度</label><input id="u_lng" inputmode="decimal"></div>
        <div class="f"><label for="u_prov">省</label><input id="u_prov"></div>
        <div class="f"><label for="u_city">市</label><input id="u_city"></div>
      </div>
      <div class="row" style="margin-top:12px">
        <div class="f"><label for="u_in">上班时间</label><input id="u_in" value="08:30"></div>
        <div class="f"><label for="u_out">下班时间</label><input id="u_out" value="17:30"></div>
        <div class="f"><label for="u_days">打卡星期（1=周一）</label><input id="u_days" value="1,2,3,4,5,6,7"></div>
        <div class="f"><label for="u_sx">滑块 x（可选）</label><input id="u_sx" placeholder="无 cv2 时手填"></div>
      </div>
      <div class="row" style="margin-top:16px">
        <button class="pri" onclick="saveUser()">保存账号</button>
        <button onclick="resetForm()">清空表单</button>
      </div>
    </div>
  </section>

  <section class="pane" id="p-act">
    <div class="card">
      <h2>打卡与数据</h2>
      <p class="hint">先登录并核对数据，再执行打卡；不确定时先用「只判定不提交」预演。</p>
      <div class="actgroup">
        <select id="act_user" aria-label="选择账号"></select>
        <button onclick="doAct('login')">登录</button>
        <button onclick="doAct('data')">取数据</button>
        <button onclick="doAct('state')">今日状态</button>
        <button onclick="doAct('addr')">查看地址</button>
        <button onclick="doAct('syncaddr')">回填真实坐标</button>
      </div>
      <div class="actgroup">
        <button class="pri" onclick="doAct('in')">上班打卡</button>
        <button class="pri" onclick="doAct('out')">下班打卡</button>
        <button onclick="doAct('auto')">按排程判定</button>
        <button onclick="doAct('auto', true)">只判定不提交</button>
      </div>
      <pre id="actOut" style="margin-top:16px">执行结果会显示在这里。</pre>
    </div>
  </section>

  <section class="pane" id="p-rep">
    <div class="card">
      <h2>生成报告</h2>
      <p class="hint">生成预览后可以先编辑正文，确认无误再提交。</p>
      <div class="row">
        <select id="rep_user" aria-label="选择账号"></select>
        <select id="rep_type" aria-label="报告类型">
          <option value="week">周报</option><option value="day">日报</option><option value="month">月报</option>
        </select>
        <button onclick="genPaper()">生成预览</button>
        <button class="pri" onclick="submitPaper()">提交报告</button>
      </div>
      <div style="margin-top:14px"><textarea id="repText" placeholder="点击「生成预览」后，正文会出现在这里，可直接编辑。"></textarea></div>
      <div class="muted" id="repMeta" style="margin-top:8px"></div>
    </div>
  </section>

  <section class="pane" id="p-cap">
    <div class="split">
      <div class="card">
        <h2>离线识别</h2>
        <p class="hint">上传验证码图片并填写词列表，本地识别点位。</p>
        <canvas id="cap" width="310" height="155"></canvas>
        <div class="row" style="margin-top:12px">
          <input type="file" id="capFile" accept="image/png,image/jpeg" aria-label="选择验证码图片">
        </div>
        <div class="row" style="margin-top:10px">
          <input id="capWords" class="f" placeholder="词列表，逗号分隔，如 河,报,拿">
          <button class="pri" onclick="solveCap()">开始识别</button>
        </div>
      </div>
      <div class="card">
        <h2>识别结果</h2>
        <p class="hint">也可以选账号从平台取一道题直接识别。</p>
        <pre id="capOut">结果会显示在这里。</pre>
        <div class="row" style="margin-top:12px">
          <select id="capUser" aria-label="选择账号"></select>
          <button onclick="fetchCap()">从平台取题并识别</button>
        </div>
      </div>
    </div>
  </section>

  <section class="pane" id="p-auto">
    <div class="card">
      <h2>自动任务</h2>
      <p class="hint">输入运行天数，勾选要自动执行的项目。提交后立即开始按要求定时执行，到期自动停止；同一周期的报告只提交一次。</p>
      <div class="row">
        <div class="f"><label for="a_days">运行天数（从今天算起）</label><input id="a_days" type="number" min="1" max="365" value="30"></div>
        <div class="f"><label for="a_time">报告提交时间</label><input id="a_time" type="time" value="18:30"></div>
        <div class="f"><label for="a_weekday">周报提交日</label>
          <select id="a_weekday">
            <option value="1">星期一</option><option value="2">星期二</option>
            <option value="3">星期三</option><option value="4">星期四</option>
            <option value="5" selected>星期五</option><option value="6">星期六</option>
            <option value="7">星期日</option>
          </select>
        </div>
      </div>
      <div class="checks">
        <label class="check"><input type="checkbox" id="a_in" checked>上班打卡</label>
        <label class="check"><input type="checkbox" id="a_out" checked>下班打卡</label>
        <label class="check"><input type="checkbox" id="a_day">日报</label>
        <label class="check"><input type="checkbox" id="a_week" checked>周报</label>
        <label class="check"><input type="checkbox" id="a_month" checked>月报</label>
      </div>
      <p class="muted">月报在每月最后一天提交；打卡时间与星期仍按各账号的作息设置。执行期间请保持本控制台或 exe 窗口打开；关机或关窗口期间不会执行，重新打开后会自动继续。</p>
      <div class="row" style="margin-top:12px">
        <button class="pri" onclick="saveAutomation(true)">保存并开启</button>
        <button onclick="saveAutomation(false)">关闭自动任务</button>
      </div>
      <div class="muted" id="a_status" style="margin-top:10px"></div>
    </div>
  </section>

  <section class="pane" id="p-log">
    <div class="card">
      <h2>运行日志</h2>
      <p class="hint">最近 200 行，每 5 秒自动刷新。日志可能含手机号与地址，请勿直接外发。</p>
      <pre id="logBox">加载中…</pre>
    </div>
  </section>
</main>
<footer>本机控制台 · 仅通过带令牌链接访问 · 请勿分享访问链接</footer>
<div id="toast"></div>
<script>
const $ = id => document.getElementById(id);
let OV = {};
function initTheme(){
  try{
    const saved = localStorage.getItem('gxy-theme');
    if(saved === 'dark' || (!saved && window.matchMedia('(prefers-color-scheme: dark)').matches)){
      document.body.classList.add('dark');
    }
  }catch(e){}
}
$('themeBtn').addEventListener('click', ()=>{
  const dark = document.body.classList.toggle('dark');
  try{ localStorage.setItem('gxy-theme', dark ? 'dark' : 'light'); }catch(e){}
});
initTheme();
function toast(m){const d=document.createElement('div');d.textContent=m;$('toast').appendChild(d);setTimeout(()=>d.remove(),3500)}
async function api(path, body){
  const r = await fetch(path, body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json','X-GXY-Request':'1'},body:JSON.stringify(body||{})});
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
  if(name==='log') loadLog();
}
function el(tag, text, cls){
  const n=document.createElement(tag);
  if(text!==undefined) n.textContent=text;
  if(cls) n.className=cls;
  return n;
}
async function loadAll(){
  OV = await api('/api/overview');
  $('ver').textContent = 'v' + (OV.version||'');
  const users = OV.users||[];
  const on = users.filter(u=>u.enabled).length;
  const logged = users.filter(u=>u.logged).length;
  const stats=$('stats'); stats.replaceChildren();
  [['当前版本', OV.version||'-'],
   ['账号总数', users.length + ' 个'],
   ['已启用 / 已登录', on + ' / ' + logged],
   ['验证码后端', (OV.backends||[]).join(' + ')||'无']].forEach(x=>{
    const card=el('div', x[0], 'kv');
    card.appendChild(el('b', String(x[1]))); stats.appendChild(card);
  });
  $('diag').textContent = JSON.stringify(OV.diag||{}, null, 2);
  ['act_user','rep_user','capUser'].forEach(id=>{
    const sel=$(id); const prev=sel.value; sel.replaceChildren();
    if(!users.length){ sel.appendChild(new Option('无账号','')); return; }
    users.forEach(u=>sel.appendChild(new Option(u.name + ' · ' + (u.phone||'-'), u.name)));
    if(prev && users.some(u=>u.name===prev)) sel.value=prev;
  });
  const body=$('accBody'); body.replaceChildren();
  if(!users.length){
    const tr=el('tr'); const td=el('td','暂无账号，先在下方新增一个。','muted'); td.colSpan=5;
    tr.appendChild(td); body.appendChild(tr);
  }
  users.forEach(u=>{
    const tr=el('tr');
    tr.appendChild(el('td', u.name||''));
    tr.appendChild(el('td', u.phone||'-'));
    const status=el('td');
    status.appendChild(el('span', u.enabled?'启用':'停用', 'pill '+(u.enabled?'on':'off')));
    status.appendChild(document.createTextNode(' '));
    status.appendChild(el('span', u.logged?'已登录':'未登录', 'pill '+(u.logged?'on':'off')));
    if(u.cooldown){
      status.appendChild(document.createTextNode(' '));
      status.appendChild(el('span', '冷却 '+u.cooldown+'s', 'pill warn'));
    }
    tr.appendChild(status);
    tr.appendChild(el('td', (u.address||'-').slice(0,26), 'muted'));
    const ops=el('td');
    const toggle=el('button', u.enabled?'停用':'启用');
    toggle.addEventListener('click', ()=>toggleUser(u.name, u.enabled?1:0));
    const edit=el('button', '编辑');
    edit.addEventListener('click', ()=>editUser(u.name));
    const del=el('button', '删除', 'dan');
    del.addEventListener('click', ()=>delUser(u.name));
    ops.append(toggle, document.createTextNode(' '), edit,
               document.createTextNode(' '), del);
    tr.appendChild(ops);
    body.appendChild(tr);
  });
  const au = OV.automation || {};
  $('a_days').value = au.days || 30;
  $('a_time').value = au.report_time || '18:30';
  $('a_weekday').value = String(au.weekly_day || 5);
  $('a_in').checked = au.punch_in !== false;
  $('a_out').checked = au.punch_out !== false;
  $('a_day').checked = !!au.daily_report;
  $('a_week').checked = au.weekly_report !== false;
  $('a_month').checked = au.monthly_report !== false;
  $('a_status').textContent = au.enable
    ? ('已开启：' + au.start_date + ' 至 ' + au.end_date + '，共 ' + au.days + ' 天')
    : '当前未开启';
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
  $('u_name').focus();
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
  toast(r.ok ? '账号已保存' : ('保存失败: '+(r.error||'')));
  if(r.ok){ $('u_pwd').value=''; loadAll() }
}
async function toggleUser(name, cur){
  const r = await api('/api/user/toggle', {name, enabled: !cur});
  toast(r.ok ? '状态已切换' : ('切换失败: '+(r.error||''))); loadAll();
}
async function delUser(name){
  if(!confirm('确定删除账号 '+name+' 吗？此操作不可恢复。')) return;
  const r = await api('/api/user/delete', {name});
  toast(r.ok ? '账号已删除' : ('删除失败: '+(r.error||''))); loadAll();
}
async function doAct(action, dry){
  const name = $('act_user').value; if(!name){ toast('请先选择账号'); return }
  $('actOut').textContent = '执行中，请稍候…';
  const r = await api('/api/action', {name, action, dry: !!dry});
  $('actOut').textContent = (r.ok?'':'[失败] '+(r.error||'')+'\n') + (r.text||'（无输出）');
  loadAll();
}
async function genPaper(){
  const name=$('rep_user').value, rtype=$('rep_type').value;
  if(!name){ toast('请先选择账号'); return }
  $('repMeta').textContent = '生成中…';
  const r = await api('/api/paper', {name, rtype});
  if(!r.ok){ toast('生成失败: '+(r.error||'')); $('repMeta').textContent=''; return }
  $('repText').value = r.text||'';
  $('repMeta').textContent = '共 ' + ($('repText').value.length) + ' 字 · ' + JSON.stringify(r.meta||{});
}
async function submitPaper(){
  const name=$('rep_user').value, rtype=$('rep_type').value, text=$('repText').value;
  if(!name || !text.trim()){ toast('请先生成报告内容'); return }
  if(!confirm('确定提交这份报告吗？')) return;
  const r = await api('/api/paper/submit', {name, rtype, content: text});
  toast(r.ok ? '报告提交成功' : ('提交失败: '+(r.error||'')));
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
  const words = $('capWords').value.trim(); if(!words){ toast('请填写词列表'); return }
  $('capOut').textContent='识别中…';
  const r = await api('/api/captcha/solve', {image: capB64(), words});
  $('capOut').textContent = JSON.stringify(r, null, 2);
}
async function fetchCap(){
  const name = $('capUser').value; if(!name){ toast('请先选择账号'); return }
  $('capOut').textContent='取题中…';
  const r = await api('/api/captcha/fetch', {name});
  $('capOut').textContent = JSON.stringify(r, null, 2);
  if(r.image){ const img = new Image(); img.onload=()=>{const c=$('cap'),x=c.getContext('2d');x.clearRect(0,0,310,155);x.drawImage(img,0,0,310,155)}; img.src='data:image/png;base64,'+r.image; }
  if(r.words) $('capWords').value = (r.words||[]).join(',');
}
async function saveAutomation(enable){
  const body = {
    enable: !!enable,
    days: parseInt($('a_days').value, 10),
    punch_in: $('a_in').checked,
    punch_out: $('a_out').checked,
    daily_report: $('a_day').checked,
    weekly_report: $('a_week').checked,
    monthly_report: $('a_month').checked,
    report_time: $('a_time').value || '18:30',
    weekly_day: parseInt($('a_weekday').value, 10)
  };
  if(enable && !(body.punch_in || body.punch_out || body.daily_report || body.weekly_report || body.monthly_report)){
    toast('至少勾选一项'); return;
  }
  const r = await api('/api/automation/save', body);
  toast(r.ok ? (enable ? '已提交，开始定时执行' : '自动任务已关闭') : ('保存失败: ' + (r.error || '')));
  loadAll();
}
async function loadLog(){
  const r = await api('/api/log?n=200');
  $('logBox').textContent = r.text||'（暂无日志）';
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
        key = M.state_key(u)
        s = sess.get(key) or {}
        if str(s.get("_phone") or "") != str(u.get("phone") or "").strip():
            s = {}
        left = 0
        if cool.get(key):
            left = max(0, int(cool[key] + M.COOLDOWN_SEC - now))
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
            "automation": A.automation_cfg(c),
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
        M.clear_session(u)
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




# ---------------------------------------------------------- automation worker
_auto_thread = None
_auto_thread_lock = threading.Lock()


def _automation_worker():
    """Run the submitted automation schedule while the console is open.

    Uses the same single-instance lock as the CLI daemon: if a daemon
    process already holds it, that process is executing the schedule
    (it reloads config every minute) and this worker just waits.
    """
    try:
        while True:
            c = _cfg()
            auto = A.automation_cfg(c)
            if not auto.get("enable"):
                break
            if not A.M._acquire_daemon_lock():
                time.sleep(30)
                continue
            try:
                A.apply_cfg(c)
                current = A.M.users(None)
                if A.automation_tick(current, stop_when_disabled=True) is False:
                    break
            except Exception as e:
                A.M.log("automation worker error: %s: %s" % (type(e).__name__, e))
            time.sleep(30)
    finally:
        try:
            A.M._release_daemon_lock()
        except Exception:
            pass


def ensure_automation_worker():
    global _auto_thread
    with _auto_thread_lock:
        if _auto_thread is not None and _auto_thread.is_alive():
            return True
        _auto_thread = threading.Thread(target=_automation_worker, daemon=True,
                                        name="gxy-automation")
        _auto_thread.start()
        return True

def validate_automation(body):
    """Return normalized automation settings or raise ValueError."""
    enable = bool(body.get("enable"))
    try:
        days = int(body.get("days"))
    except Exception:
        raise ValueError("天数必须是 1-365 的整数")
    if not 1 <= days <= 365:
        raise ValueError("天数必须是 1-365 的整数")
    flags = {k: bool(body.get(k)) for k in
             ("punch_in", "punch_out", "daily_report", "weekly_report", "monthly_report")}
    if enable and not any(flags.values()):
        raise ValueError("至少勾选一项")
    report_time = str(body.get("report_time") or "18:30")
    parts = report_time.split(":")
    try:
        h, m = int(parts[0]), int(parts[1])
        if len(parts) != 2 or not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError
    except Exception:
        raise ValueError("报告时间格式应为 HH:MM")
    try:
        weekly_day = int(body.get("weekly_day") or 5)
    except Exception:
        raise ValueError("周报提交日必须是 1-7")
    if not 1 <= weekly_day <= 7:
        raise ValueError("周报提交日必须是 1-7")
    return enable, days, flags, "%02d:%02d" % (h, m), weekly_day


def automation_save(body):
    try:
        enable, days, flags, report_time, weekly_day = validate_automation(body)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    c = _cfg()
    if enable:
        auto = A.set_automation(c, days, report_time=report_time,
                                weekly_day=weekly_day, **flags)
    else:
        auto = A.automation_cfg(c)
        auto["enable"] = False
        c["automation"] = auto
    A.save_cfg(c)
    A.apply_cfg(c)
    started = ensure_automation_worker() if enable else False
    return {"ok": True, "automation": auto, "worker_started": started}

POST = {
    "/api/user/save": user_save,
    "/api/user/delete": user_delete,
    "/api/user/toggle": user_toggle,
    "/api/action": action,
    "/api/paper": paper_preview,
    "/api/paper/submit": paper_submit,
    "/api/captcha/solve": cap_solve,
    "/api/captcha/fetch": cap_fetch,
    "/api/automation/save": automation_save,
}



def _is_loopback(host):
    return str(host or "").strip().lower() in LOOPBACK_HOSTS


def _parse_host_header(value):
    value = str(value or "").strip()
    if not value or any(c in value for c in " \t\r\n/\\@"):
        return None, None
    try:
        parsed = urllib.parse.urlsplit("//" + value)
        return (parsed.hostname or "").lower(), parsed.port
    except Exception:
        return None, None


def valid_host_header(value, bind_host, bind_port):
    host, port = _parse_host_header(value)
    if not host:
        return False
    if port is not None and int(port) != int(bind_port):
        return False
    if _is_loopback(bind_host):
        return host in LOOPBACK_HOSTS
    return host == str(bind_host).strip().lower()


def valid_origin(origin, host_header):
    if not origin:
        return True
    try:
        parsed = urllib.parse.urlsplit(origin)
    except Exception:
        return False
    return parsed.scheme == "http" and parsed.netloc.lower() == str(host_header or "").strip().lower()


def token_matches(candidate):
    return bool(AUTH_TOKEN and candidate
                and hmac.compare_digest(str(candidate), AUTH_TOKEN))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
            "form-action 'self'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _host_ok(self):
        bind_host, bind_port = self.server.server_address[:2]
        return valid_host_header(self.headers.get("Host"), bind_host, bind_port)

    def _authed(self):
        if token_matches(self.headers.get("X-GXY-Token")):
            return True
        cookie = self.headers.get("Cookie") or ""
        for part in cookie.split(";"):
            name, _, value = part.strip().partition("=")
            if name == "gxy_token" and token_matches(urllib.parse.unquote(value)):
                return True
        return False

    def _require_auth(self):
        if not self._host_ok():
            self._json({"ok": False, "error": "invalid host"}, 403)
            return False
        if not self._authed():
            self._json({"ok": False, "error": "unauthorized"}, 401)
            return False
        return True

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        if u.path in ("/", "/index.html"):
            if not self._host_ok():
                return self._json({"ok": False, "error": "invalid host"}, 403)
            query_token = (urllib.parse.parse_qs(u.query).get("token") or [""])[0]
            if token_matches(query_token):
                cookie = ("gxy_token=%s; HttpOnly; SameSite=Strict; Path=/"
                          % urllib.parse.quote(AUTH_TOKEN, safe=""))
                return self._send(302, b"", "text/plain; charset=utf-8",
                                  {"Location": "/", "Set-Cookie": cookie})
            if not self._authed():
                return self._send(
                    401,
                    "未授权：请打开终端里打印的带 token 的控制台链接。",
                    "text/plain; charset=utf-8")
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if not self._require_auth():
            return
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
        if not self._require_auth():
            return
        if self.headers.get("X-GXY-Request") != "1":
            return self._json({"ok": False, "error": "missing request header"}, 403)
        if not valid_origin(self.headers.get("Origin"), self.headers.get("Host")):
            return self._json({"ok": False, "error": "invalid origin"}, 403)
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            return self._json({"ok": False, "error": "content-type must be application/json"}, 415)
        try:
            ln = int(self.headers.get("Content-Length") or 0)
        except Exception:
            return self._json({"ok": False, "error": "invalid content-length"}, 400)
        if ln < 0 or ln > MAX_BODY_BYTES:
            # Drain a bounded amount so well-behaved clients get the 413
            # instead of a reset connection, then close.
            remaining = min(ln, MAX_BODY_BYTES * 4) if ln > 0 else 0
            try:
                while remaining > 0:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            except Exception:
                pass
            self.close_connection = True
            return self._json({"ok": False, "error": "request body too large"}, 413)
        try:
            raw = self.rfile.read(ln) if ln else b"{}"
            payload = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(payload, dict):
                raise ValueError("payload must be an object")
        except Exception as e:
            return self._json({"ok": False, "error": "bad json: %s" % e}, 400)
        try:
            with LOCK:
                res = fn(payload)
        except Exception as e:
            res = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
        return self._json(res)


def make_server(host="127.0.0.1", port=8765, token=None):
    global AUTH_TOKEN
    token = token or os.environ.get("GXY_WEB_TOKEN") or ""
    if not _is_loopback(host) and not token:
        raise ValueError(
            "refusing to bind a non-loopback address without a token; "
            "set GXY_WEB_TOKEN or pass --web-token")
    AUTH_TOKEN = token or secrets.token_urlsafe(32)
    httpd = ThreadingHTTPServer((host, port), Handler)
    return httpd, AUTH_TOKEN


def serve(host="127.0.0.1", port=8765, token=None):
    try:
        if A.automation_cfg(_cfg()).get("enable"):
            ensure_automation_worker()
    except Exception:
        pass
    httpd, auth_token = make_server(host, port, token=token)
    actual_port = httpd.server_address[1]
    display_host = "127.0.0.1" if host in ("0.0.0.0", "") else host
    print("[web] http://%s:%d/?token=%s  (Ctrl+C to stop)"
          % (display_host, actual_port, urllib.parse.quote(auth_token, safe="")),
          flush=True)
    print("[web] 上面链接含访问令牌，不要分享；打开后浏览器会保存登录 cookie。",
          flush=True)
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
    ap.add_argument("--token", default=None,
                    help="required for non-loopback hosts; prefer GXY_WEB_TOKEN")
    a = ap.parse_args()
    try:
        serve(a.host, a.port, token=a.token)
    except ValueError as e:
        ap.exit(2, "[!] %s\n" % e)


if __name__ == "__main__":
    main()
