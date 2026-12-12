/* Independent archive UI. This module never calls the point mutation API. */
(() => {
  'use strict';
  const root = document.getElementById('clubTournamentsView');
  if (!root) return;
  const $ = id => document.getElementById(id);
  const form = $('clubTournamentForm'), rows = $('clubTournamentRows');
  const list = $('clubTournamentList'), save = $('clubTournamentSave');
  const add = $('clubTournamentAdd'), cancel = $('clubTournamentCancel');
  const refresh = $('clubTournamentRefresh'), previous = $('clubTournamentPrev');
  const next = $('clubTournamentNext');
  const endpoint = '/api/admin/console/club-tournaments';
  const pageSize = 30;
  const fmt = n => new Intl.NumberFormat('ja-JP',{maximumFractionDigits:2}).format(n);
  let accounts = [], ready = false, busy = false, loading = false, dirty = false;
  let editing = null, offset = 0, hasNext = false;
  const field = name => form.elements.namedItem(name);
  function status(message) { $('clubTournamentFormStatus').textContent = message; }
  function listStatus(message) { $('clubTournamentListStatus').textContent = message; }
  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  function button(text, cls, action) {
    const el = node('button',text,cls);
    el.type = 'button';
    el.addEventListener('click',action);
    return el;
  }
  async function api(path, method='GET', body) {
    const res = await fetch(path,{credentials:'include',cache:'no-store',method,
      ...(body === undefined ? {} : {headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
    if (res.status === 401) { location.href='/'; throw new Error('ログインが必要です'); }
    const data = await res.json().catch(()=>null);
    if (!res.ok) {
      const detail = data?.detail;
      const message = typeof detail === 'string' ? detail :
        Array.isArray(detail) ? detail.map(x=>x.msg).join(' / ') : 'HTTP '+res.status;
      throw Object.assign(new Error(message),{status:res.status});
    }
    if (data === null) throw new Error('応答を確認できません。登録済み大会を更新してください。');
    return data;
  }
  function controls() {
    form.querySelectorAll('input,select,button').forEach(el=>el.disabled=busy || !ready);
    cancel.disabled=busy || !ready;
    refresh.disabled=busy || loading;
    previous.disabled=busy || loading || offset===0;
    next.disabled=busy || loading || !hasNext;
    list.querySelectorAll('button').forEach(el=>el.disabled=busy || loading);
  }
  function todayJst() {
    const parts=new Intl.DateTimeFormat('ja-JP',{timeZone:'Asia/Tokyo',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
    return ['year','month','day'].map(key=>parts.find(p=>p.type===key).value).join('-');
  }
  function amountMinor(value) {
    const match=/^(\d+)(?:\.(\d{1,2}))?$/.exec(value.trim());
    if (!match) return null;
    const n=Number(match[1])*100+Number((match[2]||'').padEnd(2,'0'));
    return Number.isSafeInteger(n) && n<=999999999999 ? n : null;
  }
  function summary() {
    const players=Number(field('player_count').value), entries=Number(field('entry_count').value);
    $('clubTournamentReentries').textContent=players>0 && entries>=players ? fmt(entries-players) : '—';
    const amounts=[...rows.querySelectorAll('[data-field="prize"]')].map(el=>amountMinor(el.value));
    const sum=amounts.reduce((acc,x)=>acc+(x||0),0);
    $('clubTournamentTotal').textContent=amounts.some(x=>x===null)||!Number.isSafeInteger(sum) ? '—' : fmt(sum/100)+' pt';
  }
  function accountName(account) {
    const ranking=account.ranking_name;
    return (ranking && ranking!==account.name ? ranking+' ('+account.name+')' : account.name)
      +(account.disabled?'［停止中］':'');
  }
  function labelled(text, control) {
    const label=node('label',text);
    label.append(control);
    return label;
  }
  function addRow(result) {
    const row=node('div',undefined,'club-tournament-result');
    const position=node('input'); position.type='number'; position.min='1'; position.max='10000';
    position.step='1'; position.required=true; position.inputMode='numeric'; position.dataset.field='position';
    const used=new Set([...rows.querySelectorAll('[data-field="position"]')].map(el=>Number(el.value)));
    let suggested=1; while(used.has(suggested)) suggested++;
    position.value=String(result?.finish_position??suggested);
    const player=node('select'); player.required=true; player.dataset.field='player';
    const placeholder=new Option('選択してください',''); placeholder.disabled=true; player.add(placeholder);
    accounts.forEach(account=>player.add(new Option(accountName(account),String(account.id))));
    if(result && !accounts.some(account=>String(account.id)===String(result.user_id))){
      player.add(new Option(result.player_name+'（既存記録）',String(result.user_id)));
    }
    player.value=result ? String(result.user_id) : '';
    const prize=node('input'); prize.type='number'; prize.min='0.01'; prize.max='9999999999.99';
    prize.step='0.01'; prize.required=true; prize.inputMode='decimal'; prize.dataset.field='prize';
    prize.value=result ? String(result.prize) : '';
    const remove=button('削除','soft',()=>{row.remove();dirty=true;summary();});
    remove.setAttribute('aria-label','この入賞者の入力欄を削除');
    row.append(labelled('順位',position),labelled('プレイヤー',player),labelled('プライズ（pt）',prize),remove);
    rows.append(row); controls(); summary();
    return player;
  }
  function reset() {
    editing=null; form.reset(); rows.replaceChildren(); dirty=false;
    field('event_date').value=todayJst();
    $('clubTournamentFormTitle').textContent='大会結果を登録';
    save.textContent='大会結果を登録'; cancel.hidden=true; summary();
  }
  function discardAllowed() { return !dirty || confirm('未保存の入力内容を破棄しますか？'); }
  function render(items) {
    list.replaceChildren();
    if (!items.length) list.append(node('p','登録済み大会はありません。','empty-state'));
    for (const item of items) {
      const card=node('article',undefined,'club-tournament-item');
      card.append(node('h4',item.name),node('p',item.event_date+' · '+fmt(item.player_count)+'人 / '+fmt(item.entry_count)+' entries'),
        node('p','総プライズ '+fmt(item.total_prize)+' pt'));
      const actions=node('div',undefined,'club-tournament-actions');
      actions.append(button('編集','soft',()=>edit(item.id)),
        button('記録を削除','danger-btn',()=>removeTournament(item)));
      card.append(actions);list.append(card);
    }
  }
  async function loadPage(target=offset) {
    const items=await api(endpoint+'?limit='+(pageSize+1)+'&offset='+target);
    if (target>0 && !items.length) return loadPage(Math.max(0,target-pageSize));
    offset=target;hasNext=items.length>pageSize;render(items.slice(0,pageSize));
    $('clubTournamentPage').textContent='ページ '+(Math.floor(offset/pageSize)+1);
    listStatus('');
  }
  async function load(target=offset) {
    if (busy || loading) return;
    loading=true;controls();listStatus('読み込み中...');
    try {
      if(!ready) {
        accounts=await api('/api/admin/console/users?include_disabled=true');
        accounts.sort((a,b)=>accountName(a).localeCompare(accountName(b),'ja'));
        ready=true; reset();
      }
      await loadPage(target);
    } catch(error) { listStatus(error.message); }
    finally { loading=false;controls(); }
  }
  async function edit(id) {
    if (busy || loading || !discardAllowed()) return;
    busy=true;controls();status('読み込み中...');
    try {
      const item=await api(endpoint+'/'+encodeURIComponent(id));
      reset();editing={id:item.id,revision:item.revision};
      ['name','event_date','reentry_fee','player_count','entry_count'].forEach(key=>field(key).value=String(item[key]));
      item.results.forEach(addRow);
      $('clubTournamentFormTitle').textContent='大会結果を編集';
      save.textContent='変更を保存';cancel.hidden=false;dirty=false;summary();status('');
    } catch(error) { status(error.message); }
    finally { busy=false;controls(); if(editing) field('name').focus(); }
  }
  async function removeTournament(item) {
    if(busy || loading || (editing?.id===item.id && !discardAllowed())) return;
    if(!confirm('「'+item.name+'」の閲覧用記録を削除しますか？ ポイント残高は変更されません。')) return;
    busy=true;controls();listStatus('削除中...');
    let committed=false;
    try {
      await api(endpoint+'/'+encodeURIComponent(item.id)+'?revision='+item.revision,'DELETE');
      committed=true;
      if(editing?.id===item.id) {reset();status('大会記録を削除しました。');}
      await loadPage();listStatus('大会記録を削除しました。');
    } catch(error) { listStatus(committed?'削除済みです。一覧を更新してください。':error.message); }
    finally {busy=false;controls();}
  }
  function payload() {
    const p={name:field('name').value.trim(),event_date:field('event_date').value,
      reentry_fee:field('reentry_fee').value,player_count:Number(field('player_count').value),
      entry_count:Number(field('entry_count').value),results:[]};
    if(!p.name || !p.event_date || amountMinor(p.reentry_fee)===null) throw new Error('大会名・開催日・費用を確認してください。');
    if(!Number.isInteger(p.player_count)||p.player_count<1||!Number.isInteger(p.entry_count)||p.entry_count<p.player_count) throw new Error('総エントリー数は参加人数以上にしてください。');
    const users=new Set(), ranks=new Set();
    for(const row of rows.children) {
      const user_id=Number(row.querySelector('[data-field="player"]').value);
      const finish_position=Number(row.querySelector('[data-field="position"]').value);
      const prize=row.querySelector('[data-field="prize"]').value;
      if(!Number.isSafeInteger(user_id)||user_id<1||!Number.isInteger(finish_position)||finish_position<1||finish_position>p.player_count||!(amountMinor(prize)>0)) throw new Error('入賞者・順位・プライズを確認してください。');
      if(users.has(user_id)||ranks.has(finish_position)) throw new Error('プレイヤーまたは順位が重複しています。');
      users.add(user_id);ranks.add(finish_position);p.results.push({user_id,finish_position,prize});
    }
    if(editing) p.revision=editing.revision;
    return p;
  }
  form.addEventListener('input',()=>{dirty=true;summary();});
  form.addEventListener('change',()=>{dirty=true;summary();});
  add.addEventListener('click',()=>{if(busy||!ready)return;dirty=true;addRow().focus();});
  cancel.addEventListener('click',()=>{if(!busy&&discardAllowed()){reset();status('');}});
  refresh.addEventListener('click',()=>load());
  previous.addEventListener('click',()=>load(Math.max(0,offset-pageSize)));
  next.addEventListener('click',()=>load(offset+pageSize));
  form.addEventListener('submit',async event=>{
    event.preventDefault();if(busy||!ready)return;
    let body;try{body=payload();}catch(error){status(error.message);return;}
    if(!confirm('「'+body.name+'」の大会結果を'+(editing?'更新':'登録')+'します。ポイント付与は行われません。よろしいですか？'))return;
    busy=true;controls();status('保存中...');
    let committed=false;
    try{
      await api(editing?endpoint+'/'+encodeURIComponent(editing.id):endpoint,editing?'PATCH':'POST',body);
      committed=true;reset();status('大会結果を保存しました。');
      await loadPage(0);
    }catch(error){
      status(committed?'保存済みです。一覧を更新してください。':error.message+(error.status===409?' 一覧を更新して記録を確認してください。':''));
    }finally{busy=false;controls();}
  });
  controls();
  window.jjLoadClubTournaments=()=>load();
})();
