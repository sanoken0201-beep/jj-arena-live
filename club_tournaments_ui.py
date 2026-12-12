"""Compiled member-facing archive UI. No point or game mutations."""
from pathlib import Path
import hashlib

MARKER = "JJ_CLUB_TOURNAMENTS_UI_V2"

RANKING_TABS = '''
        <div class="card jj-ranking-scope" role="group" aria-label="ランキングの種類">
          <button type="button" class="soft active" id="jjOfficialRankingTab" aria-pressed="true" aria-controls="jjOfficialRankingPanel">公式ポイント</button>
          <button type="button" class="soft" id="jjClubTournamentTab" aria-pressed="false" aria-controls="clubTournamentsView">学内トーナメント</button>
        </div>
'''
VIEW = '''
      <section id="clubTournamentsView" hidden aria-label="学内トーナメント">
        <p class="hint jj-club-scope-note">付与済みプライズの記録です。公式ポイントランキングとは別集計です。</p>
        <div class="card jj-club-controls">
          <div class="jj-club-tabs" role="group" aria-label="表示内容">
            <button class="soft active" id="jjClubRankingTab" type="button" aria-pressed="true">獲得プライズランキング</button>
            <button class="soft" id="jjClubEventsTab" type="button" aria-pressed="false">大会一覧</button>
          </div>
          <label>集計期間<select id="jjClubSeason"><option value="all">全期間</option></select></label>
          <button class="soft" id="jjClubRefresh" type="button">更新</button>
        </div>
        <p id="jjClubStatus" class="hint" role="status" aria-live="polite"></p>
        <div id="jjClubEvents" hidden>
          <div id="jjClubList" class="jj-club-list"></div>
          <div class="jj-club-pages" id="jjClubPages" hidden><button id="jjClubPrev" class="soft" type="button" disabled>前へ</button><span id="jjClubPage"></span><button id="jjClubNext" class="soft" type="button" disabled>次へ</button></div>
        </div>
        <section id="jjClubDetail" class="card panel jj-club-detail" hidden>
          <button id="jjClubBack" class="soft" type="button">← 大会一覧</button>
          <div id="jjClubDetailBody"></div>
        </section>
        <div id="jjClubRanking" class="card panel"></div>
      </section>
'''

JS = r'''
  // JJ_CLUB_TOURNAMENTS_UI_V2: authenticated, on-demand archive reads only.
  const jjClubState={seq:0,seasonsReady:false,tab:'ranking',offset:0,limit:20,hasNext:false,season:'all',detailId:null,bound:false};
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
  function jjOfficialRankingActive(){
    return currentView==='ranking'&&!$('#jjOfficialRankingPanel')?.hidden;
  }
  function jjClubContext(){
    const seq=++jjClubState.seq,user=me,nav=jjReadNavigation;
    return ()=>seq===jjClubState.seq&&!!user&&me===user&&nav===jjReadNavigation&&currentView==='ranking'&&!$('#clubTournamentsView').hidden;
  }
  function jjRankingScope(club){
    $('#jjOfficialRankingPanel').hidden=club;
    $('#clubTournamentsView').hidden=!club;
    for(const [id,active] of [['jjOfficialRankingTab',!club],['jjClubTournamentTab',club]]){
      const el=$('#'+id);el.classList.toggle('active',active);el.setAttribute('aria-pressed',String(active));
    }
  }
  function jjRankingEnter(){
    jjClubBind();++jjClubState.seq;jjClubState.offset=0;jjClubState.detailId=null;
    jjClubState.season='all';jjClubState.seasonsReady=false;
    jjClubClear();jjClubStatus('');jjRankingScope(false);jjClubShow('ranking');
  }
  function jjRankingSelect(club){
    if(!me||currentView!=='ranking'||club===!$('#clubTournamentsView').hidden)return;
    jjInvalidateReads();++jjClubState.seq;jjRankingScope(club);
    if(club){
      jjClubState.offset=0;jjClubState.detailId=null;
      jjClubShow('ranking');jjClubLoad();
    }else{
      jjClubClear();jjClubStatus('');
      renderRanking(true).catch(e=>toast(e.message));
    }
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
    $('#jjOfficialRankingTab').addEventListener('click',()=>jjRankingSelect(false));
    $('#jjClubTournamentTab').addEventListener('click',()=>jjRankingSelect(true));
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
'''

CSS = r'''
/* JJ_CLUB_TOURNAMENTS_UI_V2 */
#rankingView #jjOfficialRankingPanel:not([hidden]){display:contents}
#rankingView #jjOfficialRankingPanel[hidden],#rankingView #clubTournamentsView[hidden],#clubTournamentsView [hidden]{display:none!important}
#rankingView .jj-ranking-scope{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;padding:8px;margin:0 0 14px}
#rankingView .jj-ranking-scope button{min-height:44px;min-width:0;white-space:normal}
#rankingView .jj-ranking-scope button.active{background:#284b85;color:#fff;border-color:#284b85}
#clubTournamentsView .jj-club-scope-note{margin:0 0 12px}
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
  /* The existing mobile official-ranking table collapses columns 4+, so
     explicitly retain all tournament columns inside its nested panel. */
  #rankingView #clubTournamentsView .jj-club-table{display:table!important;table-layout:fixed!important;width:100%!important}
  #rankingView #clubTournamentsView .jj-club-table thead{display:table-header-group!important}
  #rankingView #clubTournamentsView .jj-club-table tbody{display:table-row-group!important}
  #rankingView #clubTournamentsView .jj-club-table tr{display:table-row!important;margin:0!important;padding:0!important;border:0!important;box-shadow:none!important;background:transparent!important}
  #rankingView #clubTournamentsView .jj-club-table th,#rankingView #clubTournamentsView .jj-club-table td{display:table-cell!important;padding:10px 4px!important;font-size:.75rem!important;border-bottom:1px solid #e0d6c4!important}
  #rankingView #clubTournamentsView .jj-club-table td:nth-child(n+4){display:table-cell!important}
  #clubTournamentsView .jj-club-table th:nth-child(2),#clubTournamentsView .jj-club-table td:nth-child(2){width:29%}
}
'''


def _once(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError("club tournament UI anchor drift: " + old)
    return source.replace(old, new, 1)


def transform_index(source):
    if 'id="jjOfficialRankingPanel"' in source:
        return source
    start = '<section id="rankingView" class="view">'
    following = '<section id="tablesView" class="view">'
    if source.count(start) != 1 or source.count(following) != 1:
        raise RuntimeError("ranking section anchors changed")
    a = source.index(start) + len(start)
    b = source.index(following, a)
    close = source.rfind("</section>", a, b)
    if close < a or source[close + len("</section>"):b].strip():
        raise RuntimeError("ranking section boundary changed")
    return (source[:a] + RANKING_TABS + '\n        <div id="jjOfficialRankingPanel">'
            + source[a:close] + "</div>\n" + VIEW + source[close:])


def transform_app_js(source):
    if MARKER in source:
        return source
    # This stage follows ranking_read_optimization. Keep the existing fetch
    # deduplication, invalidate in-flight results at scope changes, and contain
    # both lazily inserted official ranking sections within the official panel.
    source = _once(source, "function switchView(v){jjInvalidateReads();",
                   "function switchView(v){jjInvalidateReads();if(v==='ranking')jjRankingEnter();")
    source = _once(source, "if(!me||currentView!=='ranking')return;\n    if(force)",
                   "if(!me||!jjOfficialRankingActive())return;\n    if(force)")
    source = _once(source, "user===me&&currentView==='ranking';",
                   "user===me&&jjOfficialRankingActive();")
    source = _once(source, "if(!jjRankSnapshot||currentView!=='ranking'||jjRankSnapshot.mode!==rankMode)return;",
                   "if(!jjRankSnapshot||!jjOfficialRankingActive()||jjRankSnapshot.mode!==rankMode)return;")
    source = _once(source, "document.getElementById('rankingView')?.prepend(status)",
                   "document.getElementById('jjOfficialRankingPanel')?.prepend(status)")
    source = _once(source, "const view=$('#rankingView');if(!view)return null;",
                   "const view=$('#jjOfficialRankingPanel');if(!view)return null;")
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
