'use strict'

const $ = id => document.getElementById(id)
const token = location.hash.slice(1) || sessionStorage.getItem('li-token') || ''
if (token) sessionStorage.setItem('li-token', token)
history.replaceState(null, '', location.pathname)

const paths = {
  zoom: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0ZM15 15l6 6M7 10h6M10 7v6',
  prev: 'm14 6-6 6 6 6',
  next: 'm10 6 6 6-6 6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0ZM15 15l6 6',
  folder: 'M3 5h7l2 3h9v11H3z',
  stack: 'M3 7l9-4 9 4-9 4zM3 12l9 4 9-4M3 17l9 4 9-4',
  alert: 'M12 3 2 20h20zM12 9v4m0 3v.4',
  refresh: 'M20 10a8 8 0 1 0-1.5 7M20 4v6h-6',
  plus: 'M12 5v14M5 12h14',
  sliders: 'M4 7h4m4 0h8M4 17h9m4 0h3M8 4h4v6H8zM13 14h4v6h-4z',
  keyboard: 'M2 5h20v14H2zM6 9h.5M10 9h.5M14 9h.5M18 9h.5M6 12h.5M10 12h.5M14 12h.5M18 12h.5M8 15h8',
  menu: 'M4 6h16M4 12h16M4 18h16',
  back: 'M20 12H4m7-7-7 7 7 7',
  save: 'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  copy: 'M8 8h12v13H8zM4 16V3h12',
  edit: 'M15 5l4 4M4 20l5-1L21 7l-4-4L5 15z',
  code: 'M7 7l-5 5 5 5m10-10 5 5-5 5M14 4l-4 16',
  pdf: 'M4 3h11l5 5v13H4zM14 3v6h6M8 13h8m-8 4h5',
  text: 'M5 3h14v18H5zM8 8h8m-8 4h8m-8 4h5',
  image: 'M3 4h18v16H3zM3 16l6-6 5 5 3-3 4 4M15 8h.5',
  close: 'M6 6l12 12M18 6 6 18',
  check: 'm4 12 5 5L20 6'
}

function icon(name) {
  const ns = 'http://www.w3.org/2000/svg'
  const svg = document.createElementNS(ns, 'svg')
  const path = document.createElementNS(ns, 'path')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('aria-hidden', 'true')
  path.setAttribute('d', paths[name] || paths.text)
  svg.append(path)
  return svg
}
document.querySelectorAll('[data-icon]').forEach(el => el.append(icon(el.dataset.icon)))

function tag(name, text = '', cls = '') {
  const el = document.createElement(name)
  if (cls) el.className = cls
  el.textContent = text
  return el
}
function button(label, onClick, cls = 'plain') {
  const el = tag('button', label, cls)
  el.type = 'button'
  el.addEventListener('click', onClick)
  return el
}
function showStatus(container, title, message) {
  const box = tag('div', '', 'status')
  box.append(tag('h3', title), tag('p', message))
  container.replaceChildren(box)
  return box
}
function human(n) {
  let i = 0
  while (n >= 1024 && i < 4) { n /= 1024; i++ }
  return n.toLocaleString('en', {maximumFractionDigits: 1}) + ' ' + ['B','KiB','MiB','GiB','TiB'][i]
}
const base = path => path.split('/').at(-1)
const plural = (n, word) => n.toLocaleString('en') + ' ' + word + (n === 1 ? '' : 's')
let info, selection, pageUrl, toastTimer
let view = 'search', sequence = 0, sourceTicket = 0
let recent = [], hits = [], active = -1, ranked = [], grouped = true
const compact = matchMedia('(max-width:680px)')

async function api(path, data, binary = false) {
  const options = {headers: {Authorization:'Bearer ' + token}}
  if (data !== undefined) {
    options.method = 'POST'
    options.headers['Content-Type'] = 'application/json'
    options.body = JSON.stringify(data)
  }
  const response = await fetch('/api/' + path, options)
  if (!response.ok) {
    const reason = await response.json().catch(() => ({}))
    throw new Error(reason.error || 'The local server did not complete this request')
  }
  return binary ? response.blob() : response.json()
}

function report(text = '') {
  $('message').textContent = text
  $('message').hidden = !text
}
function toast(text) {
  clearTimeout(toastTimer)
  $('toast').textContent = text
  $('toast').hidden = false
  toastTimer = setTimeout(() => { $('toast').hidden = true }, 2800)
}

function gapCount(count) {
  $('gapCount').textContent = count
  $('gapCount').toggleAttribute('data-zero', !count)
}

function displayStatus(current) {
  info = current
  $('scope').textContent = info.demo ? 'North pier · Sample collection' : base(info.collection || info.name)
  $('version').textContent = 'Revision ' + info.revision
  $('version').title = 'Results use one committed revision'
  gapCount(info.gaps.length)
  $('sourceCount').textContent = info.sources.toLocaleString('en')
  $('hint').textContent = plural(info.chunks, 'passage') + ' in ' + plural(info.sources, 'source')
  $('add').hidden = !info.writable
  if (info.vision && !$('mode').querySelector('[value="visual"]')) {
    $('mode').add(new Option('Visual','visual'))
  }
  const used = info.cache.payload_bytes + info.scan_cache.payload_bytes
  const budget = info.cache.budget_bytes + info.scan_cache.budget_bytes
  document.querySelector('.meter i').style.width = 100 * used / Math.max(1, budget) + '%'
  $('cache').textContent = human(used) + ' of ' + human(budget)
}

async function readStatus() {
  const ticket = sequence
  const current = await api('status')
  if (ticket !== sequence) return false
  displayStatus(current)
  return true
}
function remember(q) {
  recent = [q, ...recent.filter(v => v !== q)].slice(0, 6)
  $('recent').hidden = false
  $('recent').querySelector('div').replaceChildren(...recent.map(text => {
    const el = button(text, () => { $('query').value = text; switchView('search') }, 'recent')
    el.title = text
    return el
  }))
}

function clearSource() {
  sourceTicket++
  selection = null
  if (pageUrl) URL.revokeObjectURL(pageUrl)
  pageUrl = null
  $('viewer').className = ''
  $('viewer').replaceChildren()
  $('sourceName').textContent = 'Source preview'
  for (const id of ['location', 'actions', 'foot']) $(id).hidden = true
}
function snippet(hit) {
  const p = tag('p', '', 'snippet')
  const chars = [...hit.text]
  const start = hit.start || 0
  let from = Math.max(0, start - 40)
  const boundary = chars.slice(from,start).join('').search(/[.?!]\s+|\n/)
  if (boundary >= 0) {
    from += boundary + 1
    while (from < start && /\s/.test(chars[from])) from++
  } else if (from) {
    while (from < start && !/\s/.test(chars[from-1])) from++
  }
  const end = hit.end || start
  const text = (a, b) => chars.slice(a,b).join('').replace(/\s+/g,' ')
  if (from && boundary < 0) p.append('… ')
  p.append(text(from,start))
  if (end > start) p.append(tag('mark',text(start,end)))
  const rest = chars.slice(end, end+150).join('')
  const stop = rest.search(/[.?!](?:\s|$)/)
  p.append(stop > 14 ? rest.slice(0,stop+1) : rest.replace(/\s+/g,' '))
  return p
}
function locationText(hit) {
  if (hit.page) return (hit.kind === 'notebook' ? 'Cell ' : 'Page ') + hit.page
  return 'Line ' + hit.line
}

function addRow(hit) {
  const n = hits.push(hit) - 1
  const row = button('', () => show(n,true), 'row')
  const title = tag('span', '', 'rowTitle')
  const name = tag('strong', base(hit.key) || hit.key)
  name.title = hit.key
  const meta = hit.issue ? 'Gap' : hit.text !== undefined ? locationText(hit) : human(hit.bytes)
  title.append(icon(hit.kind), name, tag('small', meta))
  row.append(title)
  if (hit.issue) row.append(tag('p',hit.issue,'snippet error'))
  else if (hit.text !== undefined) row.append(snippet(hit))
  else row.append(tag('p',hit.root ? hit.key.slice(hit.root.length+1) : 'Local note','snippet path'))
  if (hit.related?.length > 1) {
    const more = tag('span', plural(hit.related.length, 'passage') + ' in these results', 'related')
    more.prepend(icon('stack'))
    row.append(more)
  }
  row.dataset.row = n
  $('items').append(row)
}

function renderRanking() {
  hits = []
  active = -1
  $('items').replaceChildren()
  const byKey = new Map()
  for (const hit of ranked) {
    if (!byKey.has(hit.key)) byKey.set(hit.key, [])
    byKey.get(hit.key).push(hit)
  }
  $('group').hidden = ranked.length === byKey.size
  $('group').setAttribute('aria-pressed', String(grouped))
  $('total').textContent = grouped && byKey.size < ranked.length
    ? plural(byKey.size, 'source')
    : (ranked.length === 30 ? 'Top ' : '') + plural(ranked.length,'result')
  if (grouped) {
    for (const related of byKey.values()) addRow({...related[0],related})
  } else ranked.forEach(addRow)
}

function syntax(cell,text,code) {
  if (!code) { cell.append(text); return }
  const pattern = /(#.*|\/\/.*|"""[^"]*"""|"[^"]*"|'[^']*'|\b(?:async|class|def|function|return|fn|import|from|let|var|const|if|else|for|in|while|try|except|yield|public|private|int|float|bool|str)\b)/g
  let pos = 0
  for (const m of text.matchAll(pattern)) {
    cell.append(text.slice(pos, m.index))
    const cls = /^[#\/]/.test(m[0]) ? 'comment' : /^["']/.test(m[0]) ? 'string' : 'keyword'
    cell.append(tag('span',m[0],cls))
    pos = m.index + m[0].length
  }
  cell.append(text.slice(pos))
}

function showLines(data,hit) {
  const container = $('viewer')
  container.className = 'text'
  const lines = (data.context ?? data.text).split('\n')
  const line = hit.line || data.line
  const column = hit.column || data.column
  const list = tag('div','','lines')
  const first = Math.max(1,line-100)
  const last = Math.min(lines.length,line+200)
  for (let n = first; n <= last; n++) {
    const row = tag('div','', 'line' + (n === line ? ' focus' : ''))
    const cell = tag('span')
    if (n === line && hit.end > hit.start) {
      const chars = [...lines[n-1]]
      const pos = column - 1
      const len = hit.end - hit.start
      syntax(cell,chars.slice(0,pos).join(''),data.kind==='code')
      cell.append(tag('mark',chars.slice(pos,pos+len).join('')))
      syntax(cell,chars.slice(pos+len).join(''),data.kind==='code')
    } else syntax(cell,lines[n-1] || ' ',data.kind==='code')
    row.append(tag('span',n),cell)
    list.append(row)
  }
  if (first > 1 || last < lines.length) {
    $('location').firstChild.textContent += ' · Lines ' + first + '–' + last
  }
  container.replaceChildren(list)
  const focus = list.querySelector('.focus')
  if (focus) focus.scrollIntoView({block:'center'})
}

async function show(n, open = false, match = 0) {
  const related = hits[n]?.related || []
  const hit = related[match] || hits[n]
  if (!hit) return
  active = n
  const previous = $('items').querySelector('[aria-current]')
  if (previous) previous.removeAttribute('aria-current')
  const current = $('items').querySelector('[data-row="'+n+'"]')
  current.setAttribute('aria-current','true')
  if (open) $('app').classList.add('preview')
  clearSource()
  const ticket = sourceTicket
  if (!hit.chunk) {
    showStatus($('viewer'),'No indexed passage',hit.issue || 'This source has no searchable text')
    return
  }
  const params = '?revision='+hit.revision+'&chunk='+hit.chunk
  $('sourceName').textContent = base(hit.key)
  showStatus($('viewer'),'Checking source…','Verifying the content hash')
  try {
    const data = await api('source'+params)
    if (ticket !== sourceTicket) return
    selection = {data,hit,params}
    $('sourceName').title = data.key
    const spot = data.page ? locationText(data) : 'Line '+(hit.line || data.line)+' · Column '+(hit.column || data.column)
    const context = hit.root ? data.key.slice(hit.root.length+1).split('/').slice(0,-1).join('/') : ''
    const media = data.kind === 'pdf' || data.kind === 'image'
    const kind = data.chunk<0 ? 'Visual match' : data.file ? ({code:'Source code', text:'Text document', notebook:'Notebook'}[data.kind] || (data.box ? 'Scanned text' : 'Document')) : 'Local note'
    const sourceLabel = tag('span',context || kind)
    sourceLabel.title = data.key
    $('location').replaceChildren(sourceLabel)
    if (related.length > 1) {
      const move = tag('div','','switcher')
      for (const [direction,action] of [['prev',-1],['next',1]]) {
        const b = button('',()=>show(n,true,(match+action+related.length)%related.length),'icon')
        b.setAttribute('aria-label', action < 0 ? 'Previous passage in this file' : 'Next passage in this file')
        b.append(icon(direction))
        move.append(b)
        if (action<0) move.append(tag('span',(match+1)+' of '+related.length))
      }
      $('location').append(move)
    }
    $('location').append(tag('span',spot))
    $('zoom').hidden = !media
    $('zoom').setAttribute('aria-pressed','false')
    $('actions').hidden = $('location').hidden = $('foot').hidden = false
    $('edit').hidden = !info.writable || data.file || data.context_complete === false
    $('save').hidden = !data.file
    const verification = tag('span', data.file ? 'Verified against file' : 'Indexed note')
    verification.prepend(icon('check'))
    $('foot').replaceChildren(verification,tag('code','r'+data.source_revision+' · '+data.digest.slice(0,10)))
    if (data.kind === 'image' || data.kind === 'pdf') {
      const blob = await api('page'+params,undefined,true)
      if (ticket !== sourceTicket) return
      const frame = tag('div','','page')
      const img = tag('img')
      img.alt = base(hit.key)+' · '+spot+' · '+data.text
      pageUrl = URL.createObjectURL(blob)
      img.src = pageUrl
      frame.append(img)
      $('zoom').onclick = () => {
        const zoomed = frame.classList.toggle('enlarged')
        $('zoom').setAttribute('aria-pressed',String(zoomed))
        frame.querySelector('.region')?.scrollIntoView({block:'center',inline:'center'})
      }
      if (data.box) {
        const region = tag('div','','region')
        ;['left','top','width','height'].forEach((v,i) => { region.style[v] = 100 * data.box[i] + '%' })
        frame.append(region)
      }
      $('viewer').replaceChildren(frame)
      await img.decode()
      if (ticket !== sourceTicket) return
      const region = frame.querySelector('.region')
      if (region) region.scrollIntoView({block:'center'})
    } else if (data.context_complete === false) {
      const warning = showStatus($('viewer'),'Only a passage is available',
        'The saved passages do not reproduce the original content. Restore the source before editing.')
      warning.append(tag('pre', data.text))
    } else showLines(data,hit)
  } catch(error) {
    if (ticket !== sourceTicket) return
    $('actions').hidden = true
    const box = showStatus($('viewer'),'Source unavailable',error.message)
    box.append(button('Refresh results',refresh))
  }
}

async function search() {
  const entered = $('query').value
  const trimmed = entered.trim()
  const mode = $('mode').value
  const query = mode === 'literal' ? entered : trimmed
  const ticket = ++sequence
  hits = []
  active = -1
  report()
  clearSource()
  $('items').replaceChildren()
  $('group').hidden = true
  $('time').textContent = ''
  if (!trimmed) {
    $('total').textContent = 'Results'
    showStatus($('items'),'Search your collection','Enter a phrase, identifier or concept above')
    showStatus($('viewer'),'Source preview','Select a match to see the original line or page')
    return
  }
  $('total').textContent = 'Searching…'
  try {
    const result = await api('search',{query,mode,k:30})
    if (ticket !== sequence) return
    remember(query)
    $('version').textContent = 'Revision ' + result.revision
    gapCount(result.gaps)
    if (result.gaps) report(plural(result.gaps,'source gap') + ' may affect these results. Review Ingestion gaps.')
    $('time').textContent = result.elapsed_ms.toFixed(1)+' ms'
    ranked = result.hits.map(hit => ({...hit,revision:result.revision}))
    renderRanking()
    if (hits.length) await show(0)
    else showStatus($('items'),'No matches','Check the spelling or try a different search mode')
    if (ticket === sequence) {
      const latest = await api('status')
      if (ticket !== sequence) return
      if (latest.revision === result.revision) displayStatus(latest)
      else report('The index changed. Refresh for the latest revision.')
    }
  } catch(error) {
    if (ticket !== sequence) return
    $('total').textContent = 'Search incomplete'
    report(error.message)
  }
}

async function list(offset = 0) {
  const ticket = ++sequence
  $('group').hidden = true
  if (!offset) {
    hits = []
    active = -1
    clearSource()
    $('items').replaceChildren()
    $('time').textContent = ''
    $('total').textContent = 'Loading…'
  }
  try {
    if (!offset && !await readStatus()) return
    if (view === 'gaps') {
      $('total').textContent = plural(info.gaps.length,'gap')
      for (const gap of info.gaps) addRow({...gap,kind:'alert'})
      if (!hits.length) {
        showStatus($('items'),'No reported gaps','All recognized inputs were processed on the last scan')
        showStatus($('viewer'),'Coverage','Unsupported extensions and excluded paths are outside the collection')
      } else showStatus($('viewer'),'Incomplete input','Repair the listed files and run sync again')
      return
    }
    const data = await api('sources?offset='+offset+'&revision='+info.revision)
    if (ticket !== sequence) return
    $('total').textContent = plural(info.sources,'source')
    $('items').querySelector('.more')?.remove()
    for (const hit of data.items) addRow({...hit,revision:data.revision})
    if (data.next != null) $('items').append(button('Load more',() => list(data.next),'more plain'))
    if (!hits.length) showStatus($('items'),'No sources','Run liveindex sync on a directory, then refresh this view')
    else if (!offset) await show(0)
  } catch(error) { if(ticket===sequence) report(error.message) }
}

function toggleNav(open) {
  $('sidebar').classList.toggle('open',open)
  $('menu').setAttribute('aria-expanded',String(open))
}
async function switchView(next) {
  view = next
  report()
  toggleNav(false)
  $('app').classList.remove('preview')
  document.querySelectorAll('[data-view]').forEach(el => {
    if (el.dataset.view===view) el.setAttribute('aria-current','page')
    else el.removeAttribute('aria-current')
  })
  $('heading').textContent = {search:'Search',sources:'Sources',gaps:'Ingestion gaps'}[view]
  $('form').hidden = view !== 'search'
  if (view==='search') await search()
  else await list()
}
async function refresh() {
  try {
    if (await readStatus()) await switchView(view)
  } catch(error) { report(error.message) }
}
function modal(title) {
  toggleNav(false)
  $('modalTitle').textContent = title
  $('modalBody').replaceChildren()
  $('modal').showModal()
  return $('modalBody')
}
function records(body,rows) {
  const list = tag('dl')
  for (const [name,value] of rows) {
    const el = tag('div')
    el.append(tag('dt',name),tag('dd',value))
    list.append(el)
  }
  body.append(list)
}
async function maintain(button,action) {
  button.disabled = true
  button.textContent = 'Working…'
  try {
    const value = action === 'sync' ? await api('sync',{}) : await api('maintenance',{action})
    $('modal').close()
    toast(value.busy ? 'A reader is still holding the log open' : 'Index updated')
    await refresh()
  } catch(error) {
    button.disabled = false
    button.textContent = 'Retry'
    toast(error.message)
  }
}
async function details() {
  let info
  try { info = await api('status') } catch(error) { report(error.message); return }
  const body = modal('Index details')
  records(body,[
    ['Revision',info.revision],['Rebuilds',info.generation],['Passages',info.chunks.toLocaleString('en')],
    ['Encoder',info.encoder],['Packed vectors',info.bits+' bit · '+human(info.code_bytes)],
    ['Database and log',human(Object.values(info.storage).reduce((a,b)=>a+b,0))],
    ['Full vectors',human(info.cache.payload_bytes)+' / '+human(info.cache.budget_bytes)],
    ['Packed scan cache',human(info.scan_cache.payload_bytes)+' / '+human(info.scan_cache.budget_bytes)],
    ['Cache policy',info.cache.policy],['Full-vector hits',info.cache.hits],['Evictions',info.cache.evictions],
    ['Packed scan hits',info.scan_cache.hits],['Read grace',info.read_grace_ms+' ms']
  ])
  if (info.demo) body.append(tag('p','The sample fieldbook includes precomputed OCR. Notes in this demo are temporary.'))
  if (!info.writable) body.append(tag('p','Read-only session. Start the server with --write to enable changes.'))
  else {
    const actions = tag('div','','bottom')
    for (const action of info.collection ? ['sync','compact','rebuild'] : ['compact','rebuild']) {
      const b = button(action==='sync' ? 'Sync files' : action[0].toUpperCase()+action.slice(1),() => maintain(b,action))
      actions.append(b)
    }
    body.append(actions)
  }
}

function note(selected = null) {
  const editing = !!selected
  const revision = editing ? selected.data.revision : info.revision
  const box = modal(editing ? 'Edit note' : 'New note')
  const form = tag('form')
  const nameLabel = tag('label','Name')
  const name = tag('input')
  name.required = true
  name.maxLength = 128
  name.value = selected?.data.key || ''
  name.readOnly = editing
  nameLabel.append(name)
  const label = tag('label','Text')
  const text = tag('textarea')
  text.required = true
  text.maxLength = 100000
  text.value = selected?.data.context || ''
  const original = text.value
  label.append(text)
  const error = tag('p','','error')
  const submit = tag('button','Save note','primary')
  submit.type = 'submit'
  const actions = tag('div','','bottom')
  async function save(remove) {
    const key = editing ? selected.data.key : name.value.trim()
    if (!key || (!remove && !text.value.trim())) { error.textContent = 'Enter a name and text'; return }
    submit.disabled = true
    const data = {expected_revision:revision}
    if (remove) data.delete = [key]
    else {
      const content = editing && text.value === original ? selected.data.context : text.value
      data.upserts = [{key,text:content}]
      if (!editing) data.create_only = true
    }
    try {
      await api('changes',data)
      $('modal').close()
      await readStatus()
      await switchView('sources')
      const i = hits.findIndex(item => item.key === key)
      if (i>=0) await show(i,true)
      toast(remove ? 'Note deleted' : 'Note saved')
    } catch(e) { error.textContent=e.message; submit.disabled=false }
  }
  if (editing) {
    const del = button('Delete note',()=>{
      if (del.dataset.sure) save(true)
      else { del.dataset.sure='1'; del.textContent='Confirm deletion' }
    },'plain error')
    actions.append(del)
  }
  actions.append(submit)
  form.append(nameLabel,label,error,actions)
  form.onsubmit = event => { event.preventDefault(); save(false) }
  box.append(form)
  if (editing) text.focus()
  else name.focus()
}

$('group').onclick = () => {
  grouped = !grouped
  renderRanking()
  show(0)
}
$('menu').onclick = () => toggleNav(!$('sidebar').classList.contains('open'))
$('back').onclick = () => {
  $('app').classList.remove('preview')
  $('items').querySelector('[aria-current]')?.focus()
}
$('form').onsubmit = e => { e.preventDefault(); search() }
$('mode').onchange = () => { if ($('query').value) search() }
$('query').onsearch = () => { if (!$('query').value) search() }
document.querySelectorAll('[data-view]').forEach(el => { el.onclick = () => switchView(el.dataset.view) })
$('refresh').onclick = refresh
$('detail').onclick = details
$('shortcuts').onclick = () => records(modal('Keyboard shortcuts'), [
  ['Focus search','/'],['Next or previous result','↓  ↑'],['Open selected result','Enter'],['Close or go back','Esc']
])
$('close').onclick = () => $('modal').close()
$('add').onclick = () => note()
$('edit').onclick = () => note(selection)
$('copy').onclick = async () => {
  const {data,hit} = selection
  const place = data.page ? '#page='+data.page : ':'+(hit.line||data.line)+':'+(hit.column||data.column)
  const value = data.key+place
  try { await navigator.clipboard.writeText(value); toast('Location copied') }
  catch { const field = tag('input'); field.readOnly=true; field.value=value; modal('Copy location').append(field); field.select() }
}
$('save').onclick = async () => {
  try {
    const {params,data} = selection
    const url = URL.createObjectURL(await api('original'+params,undefined,true))
    const a = tag('a')
    a.href = url
    a.download = base(data.key)
    a.click()
    setTimeout(()=>URL.revokeObjectURL(url),30000)
  } catch(error) { report(error.message) }
}
document.addEventListener('keydown', e => {
  if ($('modal').open || e.altKey || e.metaKey || e.ctrlKey) return
  if (e.key === 'Escape') {
    toggleNav(false)
    if (compact.matches && $('app').classList.contains('preview')) $('back').click()
    else if (e.target === $('query')) $('query').blur()
    return
  }
  if (['INPUT','TEXTAREA','SELECT'].includes(e.target.tagName)) return
  if (e.key==='/') {
    e.preventDefault()
    if (view !== 'search' || $('app').classList.contains('preview')) switchView('search')
    $('query').focus()
    $('query').select()
  }
  if (hits.length && ['ArrowUp','ArrowDown'].includes(e.key)) {
    e.preventDefault()
    const n = Math.min(hits.length-1,Math.max(0,active+(e.key==='ArrowUp'?-1:1)))
    show(n)
    $('items').querySelector('[data-row="'+n+'"]').focus()
  }
})

async function init() {
  try {
    await readStatus()
    if (info.demo) $('query').value = 'Clock drift'
    await switchView(info.demo || !info.sources ? 'search' : 'sources')
  } catch(error) { report(error.message); $('version').textContent='Disconnected' }
}
init()
