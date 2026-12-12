"""Compiled member-facing archive UI. No point or game mutations."""
from pathlib import Path
import hashlib

MARKER = "JJ_CLUB_TOURNAMENTS_UI_V1"

NAV = '<button class="nav" data-view="clubTournaments">♜ <span>学内トーナメント</span></button>'
VIEW = '''
      <section id="clubTournamentsView" class="view">
        <div class="section-head"><div><div class="eyebrow">CLUB TOURNAMENTS</div><h3>学内トーナメント実績</h3><p>開催済み大会と付与済みプライズの記録です。公式ポイントランキングとは別集計です。</p></div></div>
        <div class="card jj-club-controls">
          <div class="jj-club-tabs" role="group" aria-label="表示内容">
            <button class="soft active" id="jjClubEventsTab" type="button" aria-pressed="true">大会一覧</button>
            <button class="soft" id="jjClubRankingTab" type="button" aria-pressed="false">獲得プライズランキング</button>
          </div>
          <label>集計期間<select id="jjClubSeason"><option value="all">全期間</option></select></label>
          <button class="soft" id="jjClubRefresh" type="button">更新</button>
        </div>
        <p id="jjClubStatus" class="hint" role="status" aria-live="polite"></p>
        <div id="jjClubEvents">
          <div id="jjClubList" class="jj-club-list"></div>
          <div class="jj-club-pages" id="jjClubPages" hidden><button id="jjClubPrev" class="soft" type="button" disabled>前へ</button><span id="jjClubPage"></span><button id="jjClubNext" class="soft" type="button" disabled>次へ</button></div>
        </div>
        <section id="jjClubDetail" class="card panel jj-club-detail" hidden>
          <button id="jjClubBack" class="soft" type="button">← 大会一覧</button>
          <div id="jjClubDetailBody"></div>
        </section>
        <div id="jjClubRanking" class="card panel" hidden></div>
      </section>
'''

JS = r'''
  // JJ_CLUB_TOURNAMENTS_UI_V1: authenticated, on-demand archive reads only.
  titles.clubTournaments=['CLUB TOURNAMENTS','学内トーナメント'];
  const jjClubState={seq:0,seasonsReady:false,tab:'events',offset:0,limit:20,hasNext:false,season:'all',detailId:null,bound:false};
  const jjClubFmt=value=>Number(value).toLocaleString('ja-JP',{maximumFractionDigits:2});
  function jjClubNode(tag,text,cls){
    const el=document.createElement(tag);
    if(text!==undefined)el.textContent=String(text);
    if(cls)el.className=cls;
    return el;
  }
  function jjClubButton(text,action){
    const el=jjClubNode('button',text,'soft');el.type='button';el.addEventListener('click',action);return el;
  }
  function jjClubStatus(text){$('#jjClubStatus').textContent=text;}
  function jjClubContext(){
    const seq=++jjClubState.seq,uid=me?.id,nav=jjReadNavigation;
    return ()=>seq===jjClubState.seq&&uid!=null&&me?.id===uid&&nav===jjReadNavigation&&currentView==='clubTournaments';
  }
  function jjClubShow(tab){
    jjClubState.tab=tab;
    $('#jjClubEvents').hidden=tab!=='events';
    $('#jjClubDetail').hidden=tab!=='detail';
    $('#jjClubRanking').hidden=tab!=='ranking';
    for(const [id,active] of [['jjClubEventsTab',tab!=='ranking'],['jjClubRankingTab',tab==='ranking']]){
      const el=$('#'+id);el.classList.toggle('active',active);el.setAttribute('aria-pressed',String(active));
    }
  }
  function jjClubEmpty(container,text){container.replaceChildren(jjClubNode('p',text,'empty'));}
  function jjClubMetric(label,value){
    const el=jjClubNode('div',undefined,'jj-club-metric');
    el.append(jjClubNode('span',label),jjClubNode('strong',value));return el;
  }
  function jjClubMetrics(item,detail=false){
    const el=jjClubNode('div',undefined,'jj-club-metrics');
    el.append(jjClubMetric('参加人数',jjClubFmt(item.player_count)+'人'),
      jjClubMetric('Entries',jjClubFmt(item.entry_count)),
      jjClubMetric('総プライズ',jjClubFmt(item.total_prize)+' pt'));
    if(detail)el.append(jjClubMetric('リエントリー費用',jjClubFmt(item.reentry_fee)+' pt'),
      jjClubMetric('リエントリー数',jjClubFmt(item.reentry_count)));
    return el;
  }
  function jjClubRenderEvents(items){
    const box=$('#jjClubList');box.replaceChildren();
    if(!items.length)jjClubEmpty(box,'登録された大会はありません。');
    for(const item of items){
      const card=jjClubNode('article',undefined,'card jj-club-event');
      const head=jjClubNode('div',undefined,'jj-club-event-head');
      const title=jjClubNode('div');title.append(jjClubNode('span',item.event_date,'hint'),jjClubNode('h3',item.name));
      const open=jjClubButton('結果を見る',()=>jjClubOpen(item.id));
      open.setAttribute('aria-label',item.name+'の結果を見る');
      head.append(title,open);card.append(head,jjClubMetrics(item));box.append(card);
    }
    $('#jjClubPages').hidden=!items.length&&!jjClubState.offset;
    $('#jjClubPrev').disabled=jjClubState.offset===0;
    $('#jjClubNext').disabled=!jjClubState.hasNext;
    $('#jjClubPage').textContent='ページ '+(Math.floor(jjClubState.offset/jjClubState.limit)+1);
  }
  function jjClubTable(headers,items,values){
    const table=jjClubNode('table',undefined,'jj-club-table');
    const head=jjClubNode('thead'),tr=jjClubNode('tr');
    headers.forEach(h=>{const th=jjClubNode('th',h);th.scope='col';tr.append(th)});
    head.append(tr);table.append(head);
    const body=jjClubNode('tbody');
    items.forEach((item,i)=>{
      const row=jjClubNode('tr');
      values(item,i).forEach((value,index)=>{
        const cell=jjClubNode('td',value);cell.dataset.label=headers[index];row.append(cell);
      });body.append(row);
    });table.append(body);return table;
  }
  function jjClubRenderDetail(item){
    const box=$('#jjClubDetailBody');box.replaceChildren();
    box.append(jjClubNode('p',item.event_date,'hint'),jjClubNode('h3',item.name),
      jjClubMetrics(item,true),jjClubNode('h3','入賞結果'));
    if(!item.results.length)box.append(jjClubNode('p','入賞記録はありません。','empty'));
    else box.append(jjClubTable(['順位','プレイヤー','プライズ'],item.results,r=>[r.finish_position+'位',r.player_name,jjClubFmt(r.prize)+' pt']));
  }
  function jjClubRenderRanking(items){
    const box=$('#jjClubRanking');box.replaceChildren();
    box.append(jjClubNode('h3','累計獲得プライズ'));
    if(!items.length){box.append(jjClubNode('p','入賞記録はありません。','empty'));return;}
    box.append(jjClubTable(['順位','プレイヤー','獲得プライズ','優勝','入賞'],items,(r,i)=>['#'+(i+1),r.player_name,jjClubFmt(r.total_prizes)+' pt',r.wins,r.itm]));
  }
  function jjClubClear(){
    $('#jjClubList').replaceChildren();$('#jjClubDetailBody').replaceChildren();
    $('#jjClubRanking').replaceChildren();$('#jjClubPages').hidden=true;
  }
  function jjClubQuery(){return new URLSearchParams({season:jjClubState.season});}
  async function jjClubLoad({seasons=false}={}){
    const valid=jjClubContext(),tab=jjClubState.tab;
    jjClubStatus('読み込み中...');
    jjClubClear();
    try{
      if(seasons||!jjClubState.seasonsReady){
        const data=await api('/seasons',{cache:'no-store'});
        if(!valid())return;
        const select=$('#jjClubSeason');
        select.replaceChildren(new Option('全期間','all'));
        for(const row of data)select.add(new Option(row.name,row.season_id));
        if(![...select.options].some(o=>o.value===jjClubState.season))jjClubState.season='all';
        select.value=jjClubState.season;
        jjClubState.seasonsReady=true;
      }
      const query=jjClubQuery();
      if(tab==='ranking'){
        const data=await api('/club-tournaments/rankings?'+query,{cache:'no-store'});
        if(valid())jjClubRenderRanking(data);
      }else if(tab==='detail'){
        const data=await api('/club-tournaments/'+encodeURIComponent(jjClubState.detailId),{cache:'no-store'});
        if(valid())jjClubRenderDetail(data);
      }else{
        query.set('limit',String(jjClubState.limit+1));query.set('offset',String(jjClubState.offset));
        const data=await api('/club-tournaments?'+query,{cache:'no-store'});
        if(!valid())return;
        if(!data.length&&jjClubState.offset>0){jjClubState.offset=0;return jjClubLoad();}
        jjClubState.hasNext=data.length>jjClubState.limit;jjClubRenderEvents(data.slice(0,jjClubState.limit));
      }
      if(valid())jjClubStatus('');
    }catch(error){if(valid())jjClubStatus('読み込めませんでした。更新してください。 '+error.message);}
  }
  function jjClubOpen(id){jjClubState.detailId=id;jjClubShow('detail');jjClubLoad();$('#jjClubBack').focus();}
  function jjClubBind(){
    if(jjClubState.bound)return;jjClubState.bound=true;
    $('#jjClubEventsTab').addEventListener('click',()=>{jjClubState.offset=0;jjClubShow('events');jjClubLoad();});
    $('#jjClubRankingTab').addEventListener('click',()=>{jjClubShow('ranking');jjClubLoad();});
    $('#jjClubBack').addEventListener('click',()=>{jjClubState.detailId=null;jjClubShow('events');jjClubLoad();$('#jjClubEventsTab').focus();});
    $('#jjClubSeason').addEventListener('change',event=>{
      jjClubState.season=event.target.value;jjClubState.offset=0;
      if(jjClubState.tab==='detail')jjClubShow('events');jjClubLoad();
    });
    $('#jjClubRefresh').addEventListener('click',()=>jjClubLoad({seasons:true}));
    $('#jjClubPrev').addEventListener('click',()=>{jjClubState.offset=Math.max(0,jjClubState.offset-jjClubState.limit);jjClubLoad();});
    $('#jjClubNext').addEventListener('click',()=>{if(jjClubState.hasNext){jjClubState.offset+=jjClubState.limit;jjClubLoad();}});
  }
  function jjClubEnter(){
    jjClubBind();jjClubState.offset=0;jjClubState.detailId=null;jjClubState.season='all';jjClubState.seasonsReady=false;
    jjClubShow('events');return jjClubLoad({seasons:true});
  }
'''

CSS = r'''
/* JJ_CLUB_TOURNAMENTS_UI_V1 */
#clubTournamentsView [hidden]{display:none!important}
#clubTournamentsView .jj-club-controls{display:flex;align-items:end;gap:12px;flex-wrap:wrap;padding:14px;margin-bottom:12px}
#clubTournamentsView .jj-club-tabs{display:flex;gap:8px;flex-wrap:wrap;flex:1 1 280px}
#clubTournamentsView .jj-club-tabs button.active{background:#284b85;color:white;border-color:#284b85}
#clubTournamentsView .jj-club-controls label{display:grid;gap:5px;font-size:.8rem;flex:1 1 160px;min-width:0}
#clubTournamentsView button{min-height:44px}
#clubTournamentsView .jj-club-list{display:grid;gap:12px}
#clubTournamentsView .jj-club-event{padding:16px;min-width:0}
#clubTournamentsView .jj-club-event-head{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px}
#clubTournamentsView h3{overflow-wrap:anywhere;margin:6px 0 12px}
#clubTournamentsView .jj-club-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px;margin:12px 0}
#clubTournamentsView .jj-club-metric{background:#f5f1e8;border:1px solid #e0d6c4;border-radius:9px;padding:10px;min-width:0;color:#28384e}
#clubTournamentsView .jj-club-metric span{font-size:.72rem;display:block;color:#596476}
#clubTournamentsView .jj-club-metric strong{font-size:1rem;display:block;margin-top:4px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
#clubTournamentsView .jj-club-pages{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:12px 0}
#clubTournamentsView .jj-club-table{width:100%;border-collapse:collapse;table-layout:fixed}
#clubTournamentsView .jj-club-table th,#clubTournamentsView .jj-club-table td{padding:12px 8px;border-bottom:1px solid #e0d6c4;text-align:right;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
#clubTournamentsView .jj-club-table th:nth-child(2),#clubTournamentsView .jj-club-table td:nth-child(2){text-align:left;width:34%}
#clubTournamentsView .jj-club-table th{color:#46556b;font-size:.78rem}
#clubTournamentsView .jj-club-detail{padding:16px}
@media(max-width:760px){
  #clubTournamentsView .jj-club-controls{align-items:stretch}
  #clubTournamentsView .jj-club-tabs button{flex:1}
  #clubTournamentsView .jj-club-controls select{font-size:16px;width:100%}
  #clubTournamentsView .jj-club-metrics{grid-template-columns:repeat(2,minmax(0,1fr))}
  #clubTournamentsView .jj-club-table th,#clubTournamentsView .jj-club-table td{padding:10px 4px;font-size:.75rem}
  #clubTournamentsView .jj-club-table th:nth-child(2),#clubTournamentsView .jj-club-table td:nth-child(2){width:29%}
}
'''


def _once(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError("club tournament UI anchor drift: " + old)
    return source.replace(old, new, 1)


def transform_index(source):
    if 'id="clubTournamentsView"' in source:
        return source
    anchor = '<button class="nav" data-view="tables">'
    source = _once(source, anchor, NAV + "\n        " + anchor)
    anchor = '<section id="tablesView" class="view">'
    return _once(source, anchor, VIEW + "\n      " + anchor)


def transform_app_js(source):
    if MARKER in source:
        return source
    source = _once(source, "async function refreshView(v){",
                   "async function refreshView(v){if(v==='clubTournaments')return jjClubEnter();")
    return _once(source, "\n  init();", "\n" + JS + "\n  init();")


def transform_styles(source):
    return source if MARKER in source else source + CSS


def apply_to_build(output_root, manifest):
    root = Path(output_root)
    for relative, transform in (
        ("index.html", transform_index), ("static/app.js", transform_app_js),
        ("static/styles.css", transform_styles),
    ):
        path = root / relative
        content = transform(path.read_text(encoding="utf-8"))
        path.write_text(content, encoding="utf-8", newline="\n")
        manifest["outputs"][relative] = hashlib.sha256(content.encode("utf-8")).hexdigest()
    manifest.setdefault("post_transforms", {})["club_tournaments"] = MARKER
    return manifest
