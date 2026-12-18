'use strict'
const $ = (s) => document.querySelector(s),
  root = $('#root'),
  modal = $('#modal')
const BASE = location.pathname.startsWith('/yonglian-ticket') ? '/yonglian-ticket' : ''
let S,
  D,
  day,
  tab = 'home',
  dirty = false,
  files = [],
  batch,
  opts = {},
  range = [],
  dates = [],
  periodData = {},
  page = 0,
  lookup = '',
  channel = '',
  timer
const esc = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  )
const money = (n) =>
  n == null ? '—' : (n / 100).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const yuan = (n) => (n == null ? '—' : '¥' + money(n))
const icons = {
  home: 'M3 3h7v8H3zM14 3h7v5h-7zM3 15h7v6H3zM14 12h7v9h-7z',
  edit: 'M15 4l5 5M4 20l5-1L22 6l-5-5L4 14l-1 7zM13 21h8',
  list: 'M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1',
  period: 'M3 3v18h18M8 16v-5m5 5V5m5 11V8',
  log: 'M4 5v5h5M4 10a9 9 0 1 1 1 7M12 7v6l4 2',
  down: 'M6 9l6 6 6-6',
  go: 'M4 12h16M14 6l6 6-6 6',
  chev: 'M9 5l7 7-7 7',
  upload: 'M12 16V3m-5 5 5-5 5 5M4 14v6h16v-6',
  download: 'M12 3v13m-5-5 5 5 5-5M4 15v5h16v-5',
  ok: 'M5 12l4 4L19 6',
  plus: 'M5 12h14M12 5v14',
  close: 'M6 6l12 12M6 18L18 6',
  time: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2',
  file: 'M5 2h10l5 5v15H5zM14 3v5h5M9 12h7M9 16h5',
  refresh: 'M20 10A8 8 0 1 0 20 15M20 4v6h-6',
  spark: 'M10 4Q9 12 2 13Q9 14 10 22Q12 14 19 13Q12 12 10 4M19 2v6M16 5h6',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2l-2 2v1m0 3v.2',
  user: 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21q0-7 8-7t8 7',
  calendar: 'M3 5h18v16H3zM8 3v5m8-5v5M3 11h18',
  exit: 'M9 4H3v16h6M8 12h13m-5-5 5 5-5 5',
  back: 'M9 5l-6 6 6 6M3 11h11q7 0 7 9',
}
const ic = (k, size = 18) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" aria-hidden="true"><path d="${icons[k]}"/></svg>`
const btn = (a, t, i = '', cl = '', v = '') =>
  `<button type="button" class="${cl}" data-a="${a}" data-v="${esc(v)}">${i ? ic(i) : ''}${t}</button>`
const pill = (t, cl = '') => `<span class="pill ${cl}">${esc(t)}</span>`
const title = (t, after = '') => `<div class="line"><h2>${t}</h2>${after}</div>`
const table = (heads, rows) =>
  `<div class="scroll"><table><thead><tr>${heads.map((x) => `<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.map((row) => `<tr>${row.map((v) => `<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table>${rows.length ? '' : '<p class="empty">暂无记录</p>'}</div>`
const field = (label, path, value, type = '', hint = '') =>
  `<label class="field"><span>${label}</span>${type == 'area' ? `<textarea rows="3" data-path="${path}" placeholder="${hint}">${esc(value)}</textarea>` : `<input data-path="${path}" value="${esc(value)}" placeholder="${hint}" ${type ? `inputmode="${type}"` : ''}>`}</label>`
const check = (t, path, val) =>
  `<label class="check"><input type="checkbox" data-path="${path}" ${val ? 'checked' : ''}>${t}</label>`
const weekday = (d) => '周' + '日一二三四五六'[new Date(d + 'T12:00:00').getDay()]
const brand = `<div class="brand"><img alt="苏州江南农耕文化园" src="${BASE}/assets/farming-garden.png"><span class="brand-copy"><b>永联村</b><small>江南田园经营台</small></span></div>`
const roleLabel = k => k=='ticket'?'客服主管（票务管理员）':S.roles[k]
function flash(t) {
  clearTimeout(timer)
  let e = $('#toast')
  e.textContent = t
  e.classList.add('show')
  if (modal.open) modal.append(e)
  else document.body.append(e)
  timer = setTimeout(() => e.classList.remove('show'), 3800)
}
function pop(t, body, foot = '', wide = false) {
  document.body.append($('#toast'))
  modal.className = wide ? 'wide' : ''
  modal.innerHTML = `<header><h2>${t}</h2>${btn('close', '<span class="sr">关闭</span>', 'close', 'plain')}</header><div class="body">${body}</div>${foot ? `<footer>${foot}</footer>` : ''}`
  if (!modal.open) modal.showModal()
}
modal.addEventListener('close', () => {
  if ($('#toast')) document.body.append($('#toast'))
})
async function api(path, data) {
  let form = data instanceof FormData
  let r = await fetch(
    BASE + '/api/' + path,
    data
      ? {
          method: 'POST',
          headers: { 'X-Report': '1', ...(!form ? { 'Content-Type': 'application/json' } : {}) },
          body: form ? data : JSON.stringify(data),
        }
      : {},
  )
  let v = await r.json().catch(() => ({ error: '服务暂时不可用' }))
  if (!r.ok || v.error) {
    if (r.status == 401 && path != 'login') {
      S.role = null
      modal.close()
      login()
    }
    throw Error(v.error || '操作失败')
  }
  return v
}
function login() {
  root.innerHTML = `<div class="login"><div class="card">${brand}<h1>登录经营工作台</h1><p>选择岗位后，使用对应的独立口令登录。</p><form id="login"><label class="field"><span>岗位</span><select name="role">${Object.entries(
    S.roles,
  )
    .map(([k, v]) => `<option value="${k}">${roleLabel(k)}</option>`)
    .join(
      '',
    )}</select></label><label class="field"><span>口令</span><input type="password" name="password" required autocomplete="current-password"></label><button class="primary">登录 ${ic('go')}</button></form></div></div>`
  $('#login').onsubmit = async (e) => {
    e.preventDefault()
    try {
      S = await api('login', Object.fromEntries(new FormData(e.target)))
      tab = 'home'
      await refresh()
    } catch (err) {
      flash(err.message)
    }
  }
}
const owner = () => S.owners[D.stage] === S.role
const next = () => S.actions[D.stage]
const stageP = (i) => pill(S.stages[i], i == 3 ? '' : 'amber')
async function refresh() {
  dirty = false
  D = await api('day/' + day)
  if (tab == 'period') await getPeriod()
  render()
}
function render() {
  let menu = { home: '经营日报', edit: '业务填报', list: '渠道明细', period: '报表中心', log: '流转记录' }
  if (S.role == 'ops') menu.edit='综管复核'
  if (S.role == 'leader') menu = {home:'经营总览', ...(!D.hidden&&D.stage===2?{edit:'领导终审'}:{}),period:'报表中心'}
  if (!menu[tab]) tab = 'home'
  const nav = Object.entries(menu)
    .map(([k, v]) => btn('tab', v, k, tab == k ? 'active' : '', k))
    .join('')
  const act = owner() && tab != 'period' && !D.hidden
  const datePicker = `<label class="date">${ic('calendar')}<span>${day.replaceAll('-', ' / ')}　${weekday(day)}</span>${ic('down', 15)}<input id="day" type="date" value="${day}" aria-label="营业日期"></label>`
  root.innerHTML = `<aside>${brand}<small class="navlabel">${S.role=='ticket'?'票务管理':S.role=='ops'?'综合管理':'业务决策'}</small><nav>${nav}</nav><div class="lower">${btn('help', '使用指南', 'help')}<small>永联村　·　景区经营系统</small></div></aside>
 <main><div class="bar"><div class="crumb">永联村 · 农耕园经营工作台 ${ic('chev', 14)} <b>${menu[tab]}</b></div><span class="mobilemark" role="img" aria-label="苏州江南农耕文化园"></span><div class="tools">${datePicker}${btn('refresh', '<span class="sr">刷新</span>', 'refresh', 'plain refresh')}<button class="role" data-a="roles"><span class="avatar">${S.roles[S.role][0]}</span>${roleLabel(S.role)}${ic('down', 15)}</button></div></div>
 <article><div class="heading"><div class="wrap"><h1>${menu[tab]}</h1>${(D.sample || D.training) && tab != 'period' ? pill('模拟数据', 'sky') : ''}${tab != 'period' && !D.hidden ? stageP(D.stage) : ''}</div><div class="wrap">
 ${tab != 'period' && D.ver && (S.role != 'leader'||D.stage===3) ? btn('export', '导出', 'download') : ''}
 ${act && D.stage === 0 && tab != 'edit' ? btn('import', '导入原表', 'upload', 'primary') : ''}
 ${act && tab == 'home' && D.stage !== 0 ? btn('tab', D.stage === 1 ? '去复核' : '去审核', 'edit', 'primary', 'edit') : ''}
 ${tab == 'edit' && act ? btn('save', '保存草稿', 'file') : ''}
 </div></div>
 ${D.returned && tab != 'period' ? `<div class="alert">退回意见　${esc(D.returned)}</div>` : ''}
 ${
   D.hidden && tab != 'period'
     ? `<section class="card empty"><h2>暂无待审日报</h2><p>综管主任提交后，业务领导可以在这里核对并归档。</p>${btn('tab', '查看历史报表', 'period', 'primary', 'period')}</section>`
     : `${!['period', 'log'].includes(tab) ? steps() : ''}${{ home, edit, list, period, log }[tab]()}`
 }
 </article></main><div class="dock">${nav}</div>`
}
function steps() {
  return `<div class="steps">${S.stages.map((v, i) => `<span class="${i < D.stage ? 'done' : i === D.stage ? 'current' : ''}"><b>${i < D.stage ? ic('ok', 14) : '0' + (i + 1)}</b>${i===3?v:S.roles[S.owners[i]]}<small>${['填报','复核','终审',''][i]}</small></span>`).join('<i></i>')}</div>`
}
function home() {
  let c = D.calc,
    lead = S.role == 'leader'
  let parts = [
    ['散客收入', c.scatter],
    ['团队收入', c.team],
    ['二次消费', c.extra],
  ]
  let total = `<div class="hero"><div class="hero-note"><span>永联村 · 江南田园度假</span><em>把每一次抵达，落成一份有温度的经营记录</em></div><div class="wrap"><strong>${c.issues.length ? '已录入小计' : '经营销售额'}（元）</strong>${c.issues.length ? pill('待核对', 'amber') : ''}</div><div class="big">${money(c.total)}</div><div class="parts">${parts.map(([k, v], i) => `<div><span><i class="dot c${i}"></i>${k}</span><b>${money(v)}</b></div>`).join('')}</div><div class="hero-stamp">耕<br>作<br>日<br>历</div></div>`
  let pending = owner()
    ? `<section class="card work">${title('我的待办', pill(S.roles[S.role], 'sky'))}<h3>${['核对并提交票务日报', '补齐综管日表', '终审经营日报'][D.stage]}</h3>
 ${
   D.stage == 0
     ? c.issues.length
       ? `<p>还有 ${c.issues.length} 项待办</p>${c.issues
           .slice(0, 3)
           .map((x) => `<div class="todo">${ic('time', 15)}${esc(x)}</div>`)
           .join('')}`
       : `<p class="success">${ic('ok')} 填报完成，请提交综管主任</p>`
     : `<p>${D.stage == 1 ? '核实闸机人数和天气，预览 18 列日表。' : '核对参考资料，确认后归档并发布。'}</p>`
 }
 <div class="wrap">${btn('tab', D.stage ? '去处理' : '查看填报', 'edit', D.stage || c.issues.length ? 'primary' : '', 'edit')}${!D.stage && !c.issues.length ? btn('send', next(), 'go', 'primary') : ''}</div></section>`
    : `<section class="card">${title(D.stage == 3 ? '入园人次' : '当前进度', stageP(D.stage))}<h3>${D.stage == 3 ? esc(D.ops.gate) + ' 人次　·　' + esc(D.ops.weather) : '等待' + S.stages[D.stage]}</h3><p>${D.stage == 3 ? '散客 ' + esc(D.ops.visitor) + ' 人，团队 ' + esc(D.ops.group) + ' 人。' : '提交后，下一岗位可直接复用数据。'}</p>${lead ? '' : btn('tab', '查看流转记录', 'log', '', 'log')}</section>`
  let entries = Object.entries(c.channels).sort((a, b) => b[1].amount - a[1].amount)
  let max = Math.max(1, ...entries.map((x) => Math.abs(x[1].amount)))
  let channels = `<section class="card channels">${title('线上渠道', lead ? '' : btn('tab', '明细 ' + ic('chev', 14), '', 'link', 'list'))}
 <div class="numbers"><strong>${yuan(c.online)}</strong><span>净票量　${c.onlineQty} 张 / 份</span></div>
 ${entries.length ? entries.map(([k, v]) => `<div class="channel"><span><b class="logo l${['抖音', '美团', '携程', '同程', 'i永联', '天天鲜'].indexOf(k)}">${k[0]}</b>${k}</span><div class="track"><i style="width:${(Math.abs(v.amount) / max) * 100}%"></i></div><small>${v.qty} 份</small><strong>${money(v.amount)}</strong></div>`).join('') : `<div class="empty">${ic('file', 32)}<p>暂无线上原表</p>${owner() && !D.stage ? btn('import', '选择 Excel', 'upload') : ''}</div>`}
 <div class="foot">已扣退款　${yuan(Math.abs(c.refund))}　·　票量与入园人次独立统计</div></section>`
  let mix = `<section class="card">${title('散客构成', lead ? '' : btn('tab', '追溯 ' + ic('chev', 14), '', 'link', 'list'))}
 ${[
   ['线上渠道', c.online],
   ['线下及独立接待', c.offline],
   ['散客合计', c.scatter],
 ]
   .map(([k, v]) => `<div class="pair"><span>${k}</span><b>${yuan(v)}</b></div>`)
   .join('')}</section>`
  return `${total}<div class="cols"><div class="stack">${channels}${D.ops.summary || D.admin.memo ? `<section class="card">${title('经营简报')}<p>${esc(D.ops.summary)}</p><p>审核意见　${esc(D.admin.memo)}</p></section>` : ''}</div><div class="stack">${pending}${gatePanel(c.check)}${mix}</div></div>
 ${D.sample && owner() && !D.stage ? `<div class="demo">当前为虚构示例。清空后可用原表从头演练。${btn('reset', '清空今日模拟数据', '', 'link')}</div>` : ''}`
}

function gatePanel(point) {
  const ok=point.diff===0
  return `<section class="card gatecheck">${title('闸机校验',pill(point.status,ok?'':'amber'))}<div class="gategrid"><div><small>${esc(point.origin)}</small><b>${point.machine??'—'} <small>人次</small></b></div><div><small>日报入园</small><b>${point.entered??'—'} <small>人次</small></b></div><div><small>差额</small><b>${point.diff??'—'}</b></div></div></section>`
}
function monthlyPanel(){
 const r=periodData
 if(!r.days.length)return ''
 const bad=r.invalid.length
 return `<section class="card">${title('月度分类报表',pill('已归档 '+r.days.length+' 天','sky'))}
 <div class="month-grid">${r.items.map((item,i)=>`<div class="metric"><span>${item.name}</span><b>${yuan(item.amount)}</b><small>${item.qty} ${item.unit}${i==3?' · 登记 '+yuan(item.registered):''}</small></div>`).join('')}</div>
 <p>接待金额只统计独立计收部分，已含接待保留登记。四项合计加二销 ${yuan(r.extra)}，即经营销售额。线上散客为日报累计，月结需重导整期原表。</p>
 <details><summary>闸机逐日校验　${bad?'有 '+bad+' 天待核':'全部一致'}　·　入园 ${r.entered??'—'} / 闸机 ${r.machine??'—'} 人次</summary>
 ${table(['营业日','闸机来源','闸机人次','日报入园','差额','结果'],r.days.map(x=>[x.day,x.origin,x.machine??'—',x.entered??'—',x.diff??'—',pill(x.status,x.diff===0?'':'amber')]))}</details>
 ${bad?`<div class="alert">请先复核历史闸机记录，当前不可导出月报。${r.invalid.join('、')}</div>`:''}</section>`
}
function ticketForm() {
  let t = D.ticket,
    c = D.calc
  function rows(k, titleText) {
    let shop = k == 'shops',
      visit = k == 'visits'
    return `<section class="card">${title(titleText, btn('add', '新增', 'plus', 'link', k))}
  ${visit ? '<p>已含在其他收入中的接待仅登记，独立计收须选择唯一归属。</p>' : ''}
  ${
    t[k]
      .map((r, i) => {
        let path = 'ticket.' + k + '.' + i + '.'
        return `<div class="manual ${visit ? 'visit' : ''}">${field(shop ? '项目' : '批次', path + 'name', r.name, '', '填写名称')}
   ${shop ? '' : field('人数', path + 'people', r.people, 'numeric', '人')}
   ${r.paused ? '<span class="muted">当日停业</span>' : field('金额（元）', path + 'amount', r.amount, 'decimal', '未报')}
   ${shop ? check('停业', path + 'paused', r.paused) : ''}
   ${
     visit
       ? `<label class="field"><span>归属</span><select data-path="${path}mode">${Object.entries({
           pending: '待核实',
           included: '其他已含',
           team: '新增团队',
           offline: '新增线下',
         })
           .map(([k, v]) => `<option value="${k}" ${r.mode == k ? 'selected' : ''}>${v}</option>`)
           .join('')}</select></label>`
       : ''
   }
   ${btn('del', '移除', '', 'link danger', k + ':' + i)}</div>`
      })
      .join('') || '<p>暂未登记批次</p>'
  }
  ${shop ? '' : check(visit ? '接待归属已核对，或当日无接待' : '团队已报齐，或当日无团队', 'ticket.' + (visit ? 'reception' : 'team') + 'Checked', visit ? t.receptionChecked : t.teamChecked)}
  </section>`
  }
  return `<div class="stack"><section class="card">${title('散客票务', btn('import', '导入原表', 'upload', 'link'))}
 <div class="pair">线上净额 <b>${yuan(c.online)}</b></div>${check('已核对所有线上渠道，或当日无线上销售', 'ticket.onlineChecked', t.onlineChecked)}
 ${c.imported ? `<p>现场出票已导入　${c.offlineQty} 张。需修改请撤销原表。</p>` : `<div class="grid">${field('线下散客金额（元）', 'ticket.offline', t.offline, 'decimal', '无收入填 0')}${field('线下售票张数', 'ticket.offlineQty', t.offlineQty, 'numeric', '无售票填 0')}</div>`}
 </section><section class="card">${title('检票闸机',pill(c.gateOrigin,'sky'))}${c.gateOrigin=='闸机原表'?`<p>原表合计 ${c.gate} 人次，已排除小计与合计。更正请先撤销该批次。</p>`:`<p>请优先导入闸机汇总表。若只能查看闸机凭证，请据实填入总人数和凭证来源。</p><div class="grid">${field('闸机入园人次','ticket.gateInput',t.gateInput,'numeric','实际人次')}${field('闸机凭证来源','ticket.gateSource',t.gateSource,'','如当班闸机凭证编号')}</div>`}</section>${rows('teams', '团队旅行社')}${rows('visits', '团队接待 · 商务及政务')}${rows('shops', '二次消费')}
 <section class="card">${field('票务备注', 'ticket.note', t.note, 'area', '说明例外、退款或特殊定价')}</section></div>`
}
function management() {
  let o = D.ops,
    c = D.calc
  return `<div class="stack"><section class="card">${title('综管日表', pill('18 列预填'))}<p>${esc(day)}　${weekday(day)}　·　${esc(c.gateOrigin)} ${c.gate == null ? '未导入' : c.gate + ' 人次'}</p>
 <div class="grid">${[
   ['weather', '天气'],
   ['visitor', '散客人数'],
   ['group', '团队人数'],
   ['gate', '实际入园人次'],
 ]
   .map(([k, name]) =>
     field(name, 'ops.' + k, o[k], k == 'weather' ? '' : 'numeric', k == 'weather' ? '晴 / 多云' : '独立核实'),
   )
   .join('')}</div>
 ${field('差异说明', 'ops.reason', o.reason, 'area', '分项合计不同时请说明原因。入园人次必须与闸机一致')}</section>
 <section class="card">${title('经营简报', btn('brief', '套用模板', 'spark', 'link'))}${field('可编辑，留空时自动使用本地模板', 'ops.summary', o.summary, 'area', '在上方补齐天气和人数后，点击套用模板')}
 ${S.ai ? btn('ai', 'AI 起草', 'spark') : '<small>本地核表模式 · 未连接外部模型</small>'}</section></div>`
}
function finalReview() {
  let a = D.admin,
    o = D.ops
  return `<div class="stack"><section class="card">${title('综管主任提交内容')}<p>${esc(o.weather)}　散客 ${esc(o.visitor)} 人 · 团队 ${esc(o.group)} 人 · 入园 ${esc(o.gate)} 人次</p><h3>${esc(o.summary)}</h3><p>差异说明　${esc(o.reason) || '无'}</p><p>票务备注　${esc(D.ticketNote) || '无'}</p></section>
 <section class="card">${title('业务领导终审')}<p>参考金额仅用于核对，不重复计入销售额。</p><label class="field"><span>读取参考表 · 匹配日期和总销售额（元）列</span><input type="file" id="reference" accept=".xlsx"></label><div id="diff" class="muted"></div>
 ${field('其他资料名称或凭证编号', 'admin.source', a.source, '', '如部门汇总单编号')}
 ${field('参考金额（元，可选）', 'admin.reference', a.reference, 'decimal')}
 ${field('审核意见（必填）', 'admin.memo', a.memo, 'area', '记录资料差异及确认结果')}</section></div>`
}
function edit() {
  let c = D.calc
  if (!owner())
    return `<div class="card">${title('当日填报已锁定', stageP(D.stage))}<p>${D.stage == 3 ? '已归档。' : '请由当前经办岗位处理。'}</p>${btn('mapping', '查看综管字段', 'file')}</div>${details()}`
  return `<div class="cols edit"><div>${[ticketForm, management, finalReview][D.stage]()}</div><section class="card sticky">${title('日报核对', pill('V' + D.ver, 'sky'))}
 ${D.stage?`<div class="pair"><span>闸机人次</span><b>${c.gate??'待补'}</b></div><div id="gate-live" class="muted">${c.check.status}</div>`:''}
 <div id="dirty" class="muted">${dirty ? '有未保存修改，以下为上次保存结果' : '已保存数据 · 金额单位为元'}</div>
 ${[
   ['散客', c.scatter],
   ['团队', c.team],
   ['二销', c.extra],
   ['待核接待', c.pending],
   ['已计小计', c.total],
 ]
   .map(([k, v]) => `<div class="pair"><span>${k}</span><b>${money(v)}</b></div>`)
   .join('')}
 ${c.issues.length ? `<p class="alert">${c.issues.map(esc).join('　·　')}</p>` : ''}
 <div class="actions">${btn('mapping', '预览综管字段', 'file', 'link')}${btn('save', '保存并重算', 'refresh')}${btn('send', next(), 'go', 'primary')}${D.stage ? btn('back', '退回上一步', 'back', 'danger') : ''}</div></section></div>`
}
function details() {
  let t = D.ticket
  let rows = ['teams', 'visits', 'shops'].flatMap((k, i) =>
    t[k].map((r) => [
      ['团队', '接待', '二销'][i],
      esc(r.name),
      esc(r.people ?? '—'),
      esc(r.amount || '—'),
      { pending: '待核实', included: '已含', team: '独立计团队', offline: '独立计线下' }[r.mode] ||
        (r.paused ? '停业' : r.amount ? '已报' : '未报'),
    ]),
  )
  return `<section class="card">${title('人工报数')}<p>线下散客　${D.calc.imported ? '来自现场出票原表' : esc(t.offline || '待填') + ' 元 · ' + esc(t.offlineQty || '待填') + ' 张'}　${esc(t.note)}</p>${table(['类别', '项目或批次', '人数', '金额（元）', '归属'], rows)}</section>`
}
function list() {
  let rows = D.rows.filter((r) => (!channel || channel == r.channel) && (!lookup || r.name.includes(lookup)))
  let types = {}
  for (let r of rows) {
    let k = r.channel + ' / ' + r.group
    let g = (types[k] ??= { qty: 0, amount: 0 })
    g.qty += r.qty
    g.amount += r.amount
  }
  let r = rows.slice(page * 40, page * 40 + 40)
  return `<div class="stack"><section class="card">${title('渠道与票类', pill(rows.length + ' 行', 'sky'))}
 <div class="tools filters"><select id="channel" aria-label="渠道"><option value="">全部渠道</option>${[...new Set(D.rows.map((x) => x.channel))].map((k) => `<option ${channel == k ? 'selected' : ''}>${esc(k)}</option>`).join('')}</select><input id="lookup" placeholder="搜索原始票名" value="${esc(lookup)}">${btn('find', '查询')}</div>
 <div class="wrap">${Object.entries(types)
   .map(([k, v]) => pill(k + '　' + v.qty + (k.startsWith('闸机') ? ' 人次' : ' 份　' + yuan(v.amount)), 'sky'))
   .join('')}</div>
 ${table(
   ['渠道', '原始票名', '票类', '数量', '金额（元）', '取值列', '来源定位', '备选列'],
   r.map((x) => [
     x.channel,
     esc(x.name),
     esc(x.group),
     x.qty,
     x.channel == '闸机' ? '—' : money(x.amount),
     esc(x.field),
     esc(x.file) + ' / ' + esc(x.sheet) + ' / 第 ' + x.line + ' 行',
     Object.entries(x.amounts || {})
       .map(([k, v]) => esc(k) + ' ' + esc(v))
       .join(' · ') || '—',
   ]),
 )}
 ${rows.length > 40 ? `<div class="wrap">${page ? btn('prev', '上一页') : ''}第 ${page + 1} 页 ${rows.length > (page + 1) * 40 ? btn('next', '下一页') : ''}</div>` : ''}</section>
 ${D.files.length ? `<section class="card">${title('原表批次')}${D.files.map((f) => `<div class="pair"><span>${esc(f.file)} · ${f.count} 行 · ${esc(f.field || '人数')}</span>${owner() && !D.stage ? btn('remove', '撤销', '', 'link danger', f.fp) : ''}</div>`).join('')}</section>` : ''}
 ${details()}</div>`
}
function log() {
  return `<section class="card">${title('交接与变更', pill('版本 ' + D.ver))}${D.logs.map((x) => `<div class="record"><b>${esc(x.action)}</b><p>${esc(x.note)}</p><small>${(S.roles[x.role]||'历史岗位')}　${x.time}</small></div>`).join('') || '<p>暂无操作</p>'}</section>`
}
async function getPeriod() {
  let res=await api('period?from=' + range[0] + '&to=' + range[1]); dates=res.days;periodData=res.summary
}
function period() {
  let done = dates.filter((x) => x.stage == 3)
  let sum = (k) => done.reduce((a, x) => a + Number(x[k]), 0)
  let max = Math.max(...done.map((x) => x.total), 1)
  return `<div class="stack"><section class="card">${title('按区间汇总', pill('仅累计已归档'))}
 <div class="wrap filters"><input aria-label="开始日期" type="date" id="start" value="${range[0]}">至<input aria-label="结束日期" type="date" id="end" value="${range[1]}">${btn('range', '查询', '', 'primary')}${btn('month', '自然月')}${btn('cycle', '26 日至次月 25 日')}</div>
 <div class="wrap">${S.role != 'leader' ? btn('reconcile', '整期原表对账', 'upload') : ''}${done.length && !periodData.invalid.length ? btn('exportPeriod', '导出月报', 'download') : ''}</div>
 <p>归档 ${done.length} 天 · 入园 ${sum('gate')} 人次 · 经营销售额 <b>${yuan(sum('total'))}</b>　${done.some((d) => d.sample) ? '含模拟日' : ''}</p>
 <div class="chart">${done.map((x) => `<button data-a="open" data-v="${x.day}" title="${x.day}　${yuan(x.total)}"><i style="height:${Math.max(1, (x.total / max) * 100)}%"></i><small>${x.day.slice(-2)}</small></button>`).join('')}</div></section>
 ${monthlyPanel()}<section class="card">${title('历史日报')}<p>点击日期进入日报。整期线上对账需重新导入区间原表，日报累计仅供经营分析。</p>
 ${table(
   ['营业日', '状态', '天气', '入园人次', '线上', '线下', '散客', '团队', '二销', '总额（元）'],
   [...dates]
     .reverse()
     .map((x) => [
       btn('open', x.day + (x.sample ? ' · 示例' : ''), '', 'link', x.day),
       stageP(x.stage),
       esc(x.weather || '—'),
       esc(x.gate || '—'),
       ...['online', 'offline', 'scatter', 'team', 'extra', 'total'].map((k) => money(x[k])),
     ]),
 )}</section></div>`
}

let comparing = false
function uploadStart(month = false) {
  comparing = month
  opts = { review: {}, field: {} }
  files = []
  batch = null
  let sample = `<p>演练原表可按当日生成，下载后解压并多选导入。</p><div class="wrap"><a href="${BASE}/api/samples?day=${day}">下载四份示例 ZIP</a>${btn('example', '直接试用示例', 'spark', 'link')}</div>`
  pop(
    month ? '整期线上原表对账' : '导入渠道原表',
    `<p>${month ? range.join(' 至 ') + ' · 只读比较，不改变归档结果' : day + ' · 仅接收本营业日的记录，按退款日冲减'}</p>
 ${
   D.sample && !month
     ? `<div class="alert">模拟日报与实际导入隔离。先清空本日模拟数据，或选择其他空白日期。</div>${btn('reset', '清空并开始导入', 'refresh', 'primary')}`
     : `<label class="drop">${ic('upload', 32)}<strong>点击选择或拖入多份 Excel</strong><small>.xlsx · 最多 15 份，单份 8 MB，合计 32 MB</small><input type="file" id="files" multiple accept=".xlsx"></label>
 <p>自动识别抖音、美团、携程、同程、i永联、天天鲜、张家港文商旅${month ? '' : '、现场出票及闸机'}。请使用获准的脱敏文件。</p>${month ? '' : sample}`
 }`,
  )
  if ($('.drop')) {
    $('.drop').ondragover = (e) => e.preventDefault()
    $('.drop').ondrop = (e) => {
      e.preventDefault()
      files = [...e.dataTransfer.files]
      preview().catch((e) => flash(e.message))
    }
  }
}
function pack(mode) {
  let f = new FormData()
  files.forEach((x) => f.append('files', x))
  for (let [k, v] of Object.entries({
    day,
    ver: D.ver,
    from: range[0],
    to: range[1],
    mode,
    opts: JSON.stringify(opts),
  }))
    f.append(k, v)
  return f
}
async function preview() {
  if (!files.length) return
  let submit = modal.querySelector('footer button:last-child')
  if (submit) submit.disabled = true
  flash('正在校验原表…')
  try {
    batch = await api('import', pack(comparing ? 'period' : 'preview'))
  } finally {
    if (submit) submit.disabled = false
    $('#toast').classList.remove('show')
  }
  const b = batch
  let info = b.files
    .map(
      (
        f,
      ) => `<div class="review"><div class="line"><strong>${esc(f.file)}</strong>${f.duplicate ? pill('整表重复 · 跳过', 'amber') : pill(f.kind)}</div>
 ${
   f.duplicate
     ? ''
     : `<div class="wrap">${f.choices.length ? `<label>金额列　<select data-fp="${f.fp}">${f.choices.map((x) => `<option ${x == f.field ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select></label>` : '闸机人数'}
 <b>${f.count} 行 ${f.kind == '闸机' ? '' : yuan(f.total)}</b></div><small>重复 ${f.repeat} 行 · 其他日期 ${f.other} 行 · 排除 ${f.excluded} 行 · 跳过合计等 ${f.ignored} 行</small>`
 }</div>`,
    )
    .join('')
  let bad = b.errors.map((x) => `<div class="alert">${esc(x)}</div>`).join('')
  let body = `<p>${comparing ? range.join(' 至 ') : day}　${b.dates.length ? '原表覆盖 ' + b.dates[0] + ' 至 ' + b.dates.at(-1) : ''}</p>${bad}${info}`
  let foot = btn('again', '重新选择', 'back')
  if (comparing) {
    if (!bad)
      body += `<p>已归档 ${b.count} 天。下表只比较线上净额，请核实日表覆盖天数和原表字段是否一致。无原表记录的渠道留空。</p>${table(
        ['渠道', '整期原表', '归档日表', '差额'],
        b.result.map((x) => [x.name, yuan(x.actual), yuan(x.daily), yuan(x.diff)]),
      )}`
  } else if (!bad) {
    let review = b.rows.filter((x) => !x.group || x.note)
    if (review.length)
      body += `<h3>逐行确认 ${review.length} 项</h3>${review.map((x) => `<label class="review"><b>${esc(x.file)} 第 ${x.line} 行 · ${esc(x.name)} · ${yuan(x.amount)}</b><small>${esc(x.note || '未识别的新票名')}</small><select data-review="${x.fp}-${x.line}"><option value="">选择票类或排除</option>${[...S.ticketTypes, '其他', 'skip'].map((z) => `<option value="${esc(z)}" ${opts.review[x.fp + '-' + x.line] == z ? 'selected' : ''}>${z == 'skip' ? '排除本行' : esc(z)}</option>`).join('')}</select></label>`).join('')}<input id="why" placeholder="如有排除，请说明原因" value="${esc(opts.reason)}">`
    if (b.rows.length) {
      body += `<details><summary>原表预览 · 前 50 行</summary>${table(
        ['渠道', '行', '票名', '数量', '金额', '备选列'],
        b.rows.slice(0, 50).map((r) => [
          r.channel,
          r.line,
          esc(r.name),
          r.qty,
          r.channel == '闸机' ? '—' : yuan(r.amount),
          Object.entries(r.amounts)
            .map((a) => a.join(' '))
            .join(' · '),
        ]),
      )}</details>`
    } else if (!b.files.some((f) => f.duplicate || f.repeat))
      body += '<p class="alert">没有当日明细，请切换营业日后重试。</p>'
    if (b.rows.length || b.files.some((f) => f.duplicate || f.repeat)) {
      body += `<label class="check"><input id="agree" type="checkbox">我已核对金额列、票类及重复记录，确认只计入所选营业日</label>`
      foot += btn('commit', '确认导入', 'ok', 'primary')
    }
  }
  pop(comparing ? '按渠道对账' : '导入复核', body, foot, true)
}
async function perform(act, extra = {}) {
  D = await api('action', { act, day, ver: D.ver, ticket: D.ticket, ops: D.ops, admin: D.admin, ...extra })
  dirty = false
  modal.close()
  if (['send', 'back', 'reset'].includes(act)) tab = 'home'
  page = 0
  render()
  if (act != 'save') window.scrollTo(0, 0)
  flash(
    {
      send: '已完成 · ' + S.stages[D.stage],
      back: '已退回',
      remove: '已撤销',
      reset: '已清空模拟数据',
    }[act] || '草稿已保存，金额已重算',
  )
}
function cleanExit() {
  return !dirty || confirm('有未保存的修改，确定放弃吗？')
}
function monthRange(cycle = false) {
  let [y, m, d] = day.split('-').map(Number)
  let dt = (m, d) => new Date(Date.UTC(y, m - 1, d)).toISOString().slice(0, 10)
  let lm = m + (d > 25 ? 1 : 0)
  return cycle ? [dt(lm - 1, 26), dt(lm, 25)] : [dt(m, 1), dt(m + 1, 0)]
}
async function openDay(v) {
  if (!cleanExit()) {
    render()
    return
  }
  day = v
  tab = 'home'
  range = monthRange()
  page = 0
  channel = ''
  lookup = ''
  await refresh()
  window.scrollTo(0, 0)
}
function mapping() {
  let rows = S.fields.map((x, i) => [
    x,
    esc(D.table[i] ?? '待填 / 停业'),
    [1, 3, 4, 5].includes(i) ? '综管补充' : i == 17 ? '备注汇总' : '系统带入',
  ])
  pop(
    '综管日表 · 18 列',
    `<p>当前保存版本 V${D.ver}　·　飞书未同步　·　${D.stage === 3 ? '已归档' : '草稿预览'}</p>${table(['目标字段', '预览值', '来源'], rows)}`,
    '',
    true,
  )
}
async function handle(a, v) {
  switch (a) {
    case 'close':
      modal.close()
      break
    case 'tab':
      if (!cleanExit()) return
      tab = v
      page = 0
      channel = ''
      lookup = ''
      await refresh()
      window.scrollTo(0, 0)
      break
    case 'open':
      await openDay(v)
      break
    case 'refresh':
      if (cleanExit()) {
        await refresh()
        flash('已刷新')
      }
      break
    case 'roles':
      pop(
        '当前岗位',
        `<p>${S.demo ? '本机演示 · 切换角色体验交接流程' : '使用其他岗位请退出后重新登录'}</p><div class="actions">${
          S.demo
            ? Object.entries(S.roles)
                .map(([k, x]) => btn('switch', roleLabel(k), k === S.role ? 'ok' : 'user', k === S.role ? 'primary' : '', k))
                .join('')
            : btn('logout', '退出登录', 'exit')
        }</div>${btn('help', '使用指南', 'help', 'link')}`,
      )
      break
    case 'switch':
      if (cleanExit()) {
        S = await api('login', { role: v })
        modal.close()
        tab = 'home'
        await refresh()
        window.scrollTo(0, 0)
      }
      break
    case 'logout':
      if (cleanExit()) {
        S = await api('logout', {})
        modal.close()
        dirty = false
        login()
      }
      break
    case 'help':
      pop(
        '使用指南',
        `<h3>1　客服主管（票务管理员）</h3><p>选择营业日，导入 Excel 和闸机表。点击业务填报，录入线下、团队、接待及二销，核对后提交。模拟日可清空后导入虚构例表。</p><h3>2　综管主任复核</h3><p>同一营业日补天气与人数，核对 18 列并提交业务领导。若有错误请写明原因退回。</p><h3>3　终审与阅读</h3><p>业务领导填写审核意见，归档后可按日和区间查看。侧栏报表中心支持原表对账。</p><p>当前系统未连接售票平台与飞书。数据按北京时间自然日处理，退款按退款日冲减。</p>`,
      )
      break
    case 'import':
      if (dirty) await perform('save')
      uploadStart()
      break
    case 'again':
      uploadStart(comparing)
      break
    case 'reconcile':
      uploadStart(true)
      break
    case 'reset':
      if (confirm('将清空当日全部模拟数据及填写内容，开始空白演练。确定继续吗？')) {
        await perform('reset')
        uploadStart()
      }
      break
    case 'example':
      files = await Promise.all(
        ['美团', '抖音', '现场出票', '闸机'].map(
          async (k) =>
            new File(
              [await (await fetch(BASE + '/api/samples?day=' + day + '&one=' + encodeURIComponent(k))).blob()],
              k + '示例.xlsx',
            ),
        ),
      )
      await preview()
      break
    case 'commit':
      opts.agree = $('#agree').checked
      opts.reason = $('#why')?.value || ''
      if (!opts.agree) throw Error('请先核对并勾选确认')
      D = await api('import', pack('commit'))
      modal.close()
      files = []
      tab = 'list'
      page = 0
      lookup = ''
      channel = ''
      render()
      window.scrollTo(0, 0)
      flash(D.logs[0].action)
      break
    case 'add':
      D.ticket[v].push({
        name: '',
        amount: '',
        ...{ shops: { paused: false }, teams: { people: '' }, visits: { people: '', mode: 'pending' } }[v],
      })
      dirty = true
      render()
      document
        .querySelectorAll('[data-path^="ticket.' + v + '."][data-path$=".name"]')
        .item(D.ticket[v].length - 1)
        ?.focus()
      break
    case 'del': {
      let [k, i] = v.split(':')
      if (confirm('移除本日该条记录？')) {
        D.ticket[k].splice(+i, 1)
        dirty = true
        render()
      }
      break
    }
    case 'remove':
      if (confirm('撤销本次原表产生的明细，并重新核对？')) await perform('remove', { fp: v })
      break
    case 'save':
      await perform('save')
      break
    case 'send':
      if (dirty) await perform('save')
      if (D.calc.issues.length) throw Error('请先处理　' + D.calc.issues.slice(0, 3).join('，'))
      pop(
        next(),
        `<p>营业日　${day}</p><h3>经营销售额　${yuan(D.calc.total)}</h3><p>${D.stage == 2 ? '审批后锁定日报，计入月度分类报表。' : '提交后将交由下一岗位处理，本岗位暂停编辑。'}</p>`,
        btn('close', '取消') + btn('confirm', '确认' + next(), 'ok', 'primary'),
      )
      break
    case 'confirm':
      await perform('send')
      break
    case 'back':
      pop(
        '退回原因',
        '<textarea id="reason" rows="4" placeholder="请注明需要修正的项目"></textarea>',
        btn('return', '确认退回', 'back', 'primary'),
      )
      break
    case 'return':
      await perform('back', { reason: $('#reason').value })
      break
    case 'mapping':
      if (dirty) await perform('save')
      mapping()
      break
    case 'brief':
    case 'ai':
      if (a == 'ai' && !confirm('仅发送七项汇总金额到已配置的模型服务，生成内容需人工审核。继续吗？')) return
      if (dirty) await perform('save')
      D.ops.summary = a == 'ai' ? (await api('assist', { day, ver: D.ver })).summary : D.brief
      dirty = true
      render()
      flash('已起草，请核对并保存')
      break
    case 'find':
      lookup = $('#lookup').value.trim()
      channel = $('#channel').value
      page = 0
      render()
      break
    case 'next':
      page++
      render()
      break
    case 'prev':
      page--
      render()
      break
    case 'month':
    case 'cycle':
    case 'range': {
      let old = range
      range = a == 'range' ? [$('#start').value, $('#end').value] : monthRange(a == 'cycle')
      try {
        await getPeriod()
        render()
      } catch (e) {
        range = old
        throw e
      }
      break
    }
    case 'export':
    case 'exportPeriod': {
      if (dirty) await perform('save')
      let single = a == 'export',
        [from, to] = single ? [day, day] : range
      location.href = BASE + '/api/export?from=' + from + '&to=' + to + (single ? '&draft=1' : '&period=1')
      break
    }
  }
}
document.addEventListener('click', async (e) => {
  const b = e.target.closest('[data-a]')
  if (!b || b.disabled) return
  b.disabled = true
  try {
    await handle(b.dataset.a, b.dataset.v)
  } catch (e) {
    flash(e.message)
  } finally {
    b.disabled = false
  }
})
document.addEventListener('input', (e) => {
  const el = e.target,
    path = el.dataset.path
  if (!path) return
  const ks = path.split('.'),
    k = ks.pop(),
    r = ks.reduce((x, p) => x[p], D)
  r[k] = el.type == 'checkbox' ? el.checked : el.value
  dirty = true
  if ($('#dirty')) $('#dirty').textContent = '有未保存修改，以下为上次保存结果'
  if (path==='ops.gate' && $('#gate-live')){
   let diff=Number(r[k])-D.calc.gate
   $('#gate-live').textContent=(!r[k]?'请填写入园人次':diff===0?'与闸机一致':'与闸机相差 '+Math.abs(diff)+' 人次，不能提交')
   $('#gate-live').className=(!r[k]||diff!==0)?'alert':'success'
  }
  if (k == 'paused') {
    if (r.paused) r.amount = ''
    render()
  }
})
document.addEventListener('change', async (e) => {
  let x = e.target
  try {
    if (x.id == 'reference' && x.files.length) {
      let form = new FormData()
      form.append('file', x.files[0])
      form.append('day', day)
      let r = await api('reference', form)
      D.admin.source = r.source
      D.admin.reference = (r.amount / 100).toFixed(2)
      dirty = true
      render()
      $('#diff').textContent = '参考金额与日报差额　' + yuan(r.diff) + ' 元，请核实后填写审核意见'
    }
    if (x.id == 'day' && x.value) await openDay(x.value)
    if (x.id == 'files') {
      files = [...x.files]
      await preview()
    }
    if (x.dataset.fp) {
      opts.field[x.dataset.fp] = x.value
      await preview()
    }
    if (x.dataset.review) opts.review[x.dataset.review] = x.value
    if (x.id == 'channel') await handle('find')
  } catch (e) {
    flash(e.message)
  }
})
window.onbeforeunload = (e) => {
  if (dirty) {
    e.preventDefault()
    e.returnValue = ''
  }
}
async function init() {
  S = await api('session')
  day = S.today
  range = monthRange()
  if (!S.role && S.demo) S = await api('login', { role: 'ticket' })
  if (!S.role) return login()
  await refresh()
}
init().catch((e) => flash(e.message))
