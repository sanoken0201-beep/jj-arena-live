"""Real browser CRUD for the club archive, in a disposable SQLite test app."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from smoke_test_fullstack_browser_user_journey import (
    ROOT, chrome_binary, free_port, wait_server,
)

LOGIN = r'''<!doctype html><meta charset="utf-8"><script>
(async()=>{
  const response=await fetch('/api/auth/pin-login',{method:'POST',credentials:'same-origin',
    headers:{'Content-Type':'application/json'},body:JSON.stringify({name:'ブラウザカンリ',pin:'654321'})});
  if(!response.ok)throw new Error('fixture login failed');
  location.replace('/__test_admin_archive');
})();
</script>'''

DRIVER = r'''
<script>
(async()=>{
  const $=id=>document.getElementById(id);
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  async function waitFor(fn,label){
    for(let i=0;i<240;i++){try{if(fn())return;}catch{}await sleep(25)}
    throw new Error('timeout: '+label);
  }
  const checks={};
  const form=$('clubTournamentForm'), field=name=>form.elements.namedItem(name);
  const archive='/api/club-tournaments';
  const api=async path=>{
    const r=await fetch(path,{credentials:'same-origin',cache:'no-store'});
    if(!r.ok)throw new Error('HTTP '+r.status+' '+path);
    return r.json();
  };
  const rows=()=>$('clubTournamentRows').querySelectorAll('.club-tournament-result');
  const entry=()=>[...$('clubTournamentList').querySelectorAll('.club-tournament-item')]
    .find(el=>el.querySelector('h4')?.textContent==='Archive Browser Test');
  const set=(el,value)=>{el.value=String(value);el.dispatchEvent(new Event('input',{bubbles:true}));};
  const submit=()=>form.requestSubmit();
  try{
    window.confirm=()=>true;
    await waitFor(()=>$('adminName').textContent==='ブラウザカンリ','admin authentication');
    const nav=document.querySelector((innerWidth<=760?'.mobile-nav':'.side-nav')+' [data-view="clubTournaments"]');
    nav.click();
    await waitFor(()=>$('clubTournamentsView').classList.contains('active')&&!$('clubTournamentAdd').disabled&&$('clubTournamentList').textContent.includes('JJ Fixture Tournament'),'admin archive ready');
    const before=await api('/api/rankings?season=fall');
    set(field('name'),'Archive Browser Test');set(field('event_date'),'2026-12-12');
    set(field('reentry_fee'),'500.25');set(field('player_count'),8);set(field('entry_count'),7);
    submit();
    await waitFor(()=>$('clubTournamentFormStatus').textContent.includes('総エントリー数'),'entry validation');
    checks.validation=true;
    set(field('entry_count'),11);
    $('clubTournamentAdd').click();
    const row=rows()[0], select=row.querySelector('[data-field="player"]');
    select.value=[...select.options].find(o=>o.value).value;
    set(row.querySelector('[data-field="prize"]'),'1250.75');
    checks.summary=$('clubTournamentReentries').textContent==='3'&&$('clubTournamentTotal').textContent==='1,250.75 pt';
    checks.contained=document.documentElement.scrollWidth<=innerWidth+2;
    submit();
    await waitFor(()=>entry()&&!$('clubTournamentSave').disabled,'create saved');
    const created=(await api(archive)).find(x=>x.name==='Archive Browser Test');
    checks.create=created?.total_prize===1250.75&&created?.entry_count===11;
    entry().querySelector('button').click();
    await waitFor(()=>$('clubTournamentFormTitle').textContent==='大会結果を編集'&&!$('clubTournamentSave').disabled,'edit form');
    checks.editHydrated=field('reentry_fee').value==='500.25'&&rows()[0].querySelector('[data-field="prize"]').value==='1250.75';
    set(rows()[0].querySelector('[data-field="prize"]'),'999.5');
    submit();
    await waitFor(()=>entry()?.textContent.includes('999.5')&&!$('clubTournamentSave').disabled,'edit saved');
    checks.update=(await api(archive+'/'+created.id)).total_prize===999.5;
    entry().querySelectorAll('button')[1].click();
    await waitFor(()=>!entry()&&$('clubTournamentListStatus').textContent.includes('削除しました'),'delete saved');
    checks.delete=!(await api(archive)).some(x=>x.id===created.id);
    checks.officialRankingUnchanged=JSON.stringify(await api('/api/rankings?season=fall'))===JSON.stringify(before);
  }catch(error){checks.error=String(error?.stack||error);}
  const result=document.createElement('pre');result.id='clubAdminBrowserResult';
  result.dataset.clubAdminBrowserOk=Object.values(checks).every(v=>v===true)&&Object.keys(checks).length===8?'1':'0';
  result.textContent=JSON.stringify(checks);document.body.append(result);
})();
</script>
'''

def run_viewport(width, height):
    with tempfile.TemporaryDirectory(prefix="jj-club-admin-browser-") as folder:
        env = os.environ.copy()
        env.pop("DATABASE_URL", None)
        env.pop("RENDER", None)
        env["JJ_DB_PATH"] = str(Path(folder) / "test.sqlite3")
        env["JJ_ENABLE_DEMO_MEMBER"] = "0"
        port = free_port()
        process = subprocess.Popen(
            [sys.executable, str(ROOT / "smoke_test_fullstack_browser_user_journey.py"),
             "--serve", "--port", str(port)], cwd=ROOT, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        try:
            wait_server(port, process)
            # A redirect after fixture login needs a real browser navigation.
            proc = subprocess.run(
                [chrome_binary(), "--headless", "--no-sandbox", "--disable-gpu",
                 "--run-all-compositor-stages-before-draw", "--virtual-time-budget=30000",
                 f"--window-size={width},{height}", "--dump-dom",
                 f"http://127.0.0.1:{port}/__test_admin_login"],
                check=True, capture_output=True, text=True, timeout=70,
            )
            assert 'data-club-admin-browser-ok="1"' in proc.stdout, proc.stdout[-8000:]
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

if __name__ == "__main__":
    for width, height in ((1440,900),(390,844)):
        run_viewport(width,height)
    print("JJ_CLUB_ADMIN_BROWSER_OK desktop=1 mobile=1")
