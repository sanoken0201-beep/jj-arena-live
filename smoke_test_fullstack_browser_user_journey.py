from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path


ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "materialized_v1244" / "static"

DRIVER = r'''
<script>
(async () => {
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  async function waitFor(fn, label, loops=240){
    for(let i=0;i<loops;i++){
      try{ if(fn()) return; }catch{}
      await sleep(25);
    }
    throw new Error(`timeout: ${label}`);
  }
  async function go(view){
    const mobile = window.matchMedia('(max-width:760px)').matches;
    if(mobile && ['home','ranking','tables'].includes(view)){
      await waitFor(() => document.querySelector(`[data-mobile-view="${view}"]`), `mobile ${view} button`);
      document.querySelector(`[data-mobile-view="${view}"]`).click();
    }else if(mobile){
      document.querySelector('[data-mobile-more]').click();
      await waitFor(() => !document.getElementById('mobileMore').classList.contains('hidden'), 'mobile more');
      await waitFor(() => document.querySelector(`[data-more-view="${view}"]`), `more ${view}`);
      document.querySelector(`[data-more-view="${view}"]`).click();
    }else{
      document.querySelector(`.sidebar .nav[data-view="${view}"]`).click();
    }
    await waitFor(() => document.getElementById(`${view}View`)?.classList.contains('active-view'), `${view} view`);
  }
  const checks = {};
  try{
    await waitFor(() => !document.getElementById('authView').classList.contains('hidden'), 'login screen');
    checks.firstVisitLogin = document.getElementById('appView').classList.contains('hidden');

    // New members explicitly register using the account-creation form.
    document.getElementById('openRegistration').click();
    await waitFor(() => !document.getElementById('registrationPanel').classList.contains('hidden'), 'registration form');
    document.getElementById('registerName').value = 'ブラウザユーザー';
    document.getElementById('registerPin').value = '123456';
    document.getElementById('registerPinConfirm').value = '123456';
    document.getElementById('registerForm').requestSubmit();
    await waitFor(() => !document.getElementById('appView').classList.contains('hidden') && document.getElementById('userName').textContent === 'ブラウザユーザー', 'registered account');
    checks.registration = true;

    // Signing back in must use the login-only flow, not implicit account creation.
    document.getElementById('headerLogoutBtn').click();
    await waitFor(() => !document.getElementById('authView').classList.contains('hidden'), 'login after registration');
    document.getElementById('loginName').value = 'ブラウザユーザー';
    document.getElementById('loginPin').value = '123456';
    document.getElementById('pinForm').requestSubmit();
    await waitFor(() => !document.getElementById('appView').classList.contains('hidden') && document.getElementById('userName').textContent === 'ブラウザユーザー', 'real login');
    checks.realLogin = true;
    checks.memberAdminHidden = [...document.querySelectorAll('.admin-only')].every(el => el.classList.contains('hidden'));
    await waitFor(() => {
      const homeTables=document.getElementById('homeTables').textContent;
      return homeTables.includes('JJ Table A')&&homeTables.includes('JJ Table B');
    }, 'home tables A/B');
    await waitFor(() => document.getElementById('jjHomeHubGrid')?.textContent.includes('今日のクイズ') === true, 'home overview');
    const homeTableText=document.getElementById('homeTables').textContent;
    checks.home = true;
    checks.twoTableHeader=document.getElementById('wallet').textContent.includes('2 TABLES');
    checks.twoTableKpi=document.getElementById('homeWallet').textContent==='2';
    checks.dynamicBuyinCopy=homeTableText.includes('buy-in')&&!homeTableText.includes('150bb start');

    await go('lab');
    await waitFor(() => document.querySelectorAll('#quizChoices [data-daily-answer]').length >= 4, 'daily quiz choices');
    const firstChoice = document.querySelector('#quizChoices [data-daily-answer]');
    firstChoice.click();
    await waitFor(() => document.getElementById('quizStage').textContent.includes('この問題') && /\+(5|10)pt/.test(document.getElementById('quizScore').textContent), 'quiz reward');
    const quizAwardMatch = document.getElementById('quizScore').textContent.match(/\+(5|10)pt/);
    const quizAward = quizAwardMatch ? quizAwardMatch[1] : '';
    checks.quizAward = quizAward === '5' || quizAward === '10';

    await go('ranking');
    await waitFor(() => document.getElementById('rankBody').textContent.includes('ブラウザユーザー'), 'ranking row');
    checks.rankingAfterQuiz = document.getElementById('rankBody').textContent.includes(quizAward);

    checks.clubIntegratedNavigation = !document.querySelector('.nav[data-view="clubTournaments"]') &&
      document.getElementById('rankingView').contains(document.getElementById('clubTournamentsView'));
    checks.officialDefault = !document.getElementById('jjOfficialRankingPanel').hidden && document.getElementById('clubTournamentsView').hidden;
    document.getElementById('jjClubTournamentTab').click();
    await waitFor(() => document.getElementById('jjClubRanking').textContent.includes('2,500'), 'club default prize ranking');
    checks.clubDefault = document.getElementById('jjOfficialRankingPanel').hidden &&
      document.getElementById('jjClubEvents').hidden && !document.getElementById('jjClubRanking').hidden;
    checks.clubRankingColumnsVisible = [...document.querySelectorAll('#jjClubRanking tbody td')].every(td=>getComputedStyle(td).display!=='none'&&td.getBoundingClientRect().width>0);
    document.getElementById('jjClubEventsTab').click();
    await waitFor(() => document.getElementById('jjClubList').textContent.includes('JJ Fixture Tournament'), 'club tournament archive');
    document.querySelector('#jjClubList button').click();
    await waitFor(() => document.getElementById('jjClubDetailBody').textContent.includes('2,500'), 'club tournament detail');
    checks.clubTournamentDetail = document.getElementById('jjClubDetailBody').textContent.includes('500 pt');
    document.getElementById('jjClubBack').click();
    await waitFor(() => document.getElementById('jjClubList').textContent.includes('JJ Fixture Tournament'), 'club tournament back');
    document.getElementById('jjClubRankingTab').click();
    await waitFor(() => document.getElementById('jjClubRanking').textContent.includes('2,500'), 'club prize ranking');
    checks.clubPrizeRanking = !document.getElementById('jjClubRanking').hidden;
    const seasonSelect = document.getElementById('jjClubSeason');
    seasonSelect.value='summer';seasonSelect.dispatchEvent(new Event('change',{bubbles:true}));
    await waitFor(() => document.getElementById('jjClubRanking').textContent.includes('入賞記録はありません'), 'club season filter');
    checks.clubSeasonFilter = true;
    checks.clubTournamentContained = document.documentElement.scrollWidth <= innerWidth + 2;
    document.getElementById('jjOfficialRankingTab').click();
    await waitFor(() => !document.getElementById('jjOfficialRankingPanel').hidden && document.getElementById('rankBody').textContent.includes('ブラウザユーザー'), 'official ranking restored');
    checks.officialSummaryContained = document.getElementById('jjOfficialRankingPanel').contains(document.getElementById('jjV1243RankingSummary'));
    document.getElementById('jjClubTournamentTab').click();
    await waitFor(() => document.getElementById('jjClubRanking').textContent.includes('入賞記録はありません'), 'club season retained within ranking');
    await go('home');await go('ranking');
    checks.rankingReentryOfficial = !document.getElementById('jjOfficialRankingPanel').hidden && document.getElementById('clubTournamentsView').hidden;

    checks.retiredDiscussionAbsent = !document.querySelector('.sidebar .nav[data-view="discussion"]');

    await go('tables');
    await waitFor(() => document.querySelector('[data-open-table="jj-table-a"]')&&document.querySelector('[data-open-table="jj-table-b"]'), 'table A/B open');
    const tableHost=document.getElementById('tableCards'),lobbyCards=[...tableHost.querySelectorAll('.jj-sub-public-table')];
    const hostRect=tableHost.getBoundingClientRect(),lobbyRects=lobbyCards.map(card=>card.getBoundingClientRect());
    const mobileLobby=window.matchMedia('(max-width:760px)').matches;
    const contained=lobbyRects.every(rect=>rect.width>0&&rect.left>=hostRect.left-1&&rect.right<=hostRect.right+1);
    const arranged=mobileLobby
      ? lobbyRects.length===2&&lobbyRects[1].top>=lobbyRects[0].bottom-1
      : lobbyRects.length===2&&Math.abs(lobbyRects[0].top-lobbyRects[1].top)<=4;
    checks.twoTableLayout=lobbyCards.length===2&&contained&&arranged;
    document.querySelector('[data-open-table="jj-table-a"]').click();
    await waitFor(() => !document.getElementById('pokerRoom').classList.contains('hidden') && document.querySelector('#seatLayer [data-seat="0"]'), 'poker room');
    const metaRect=document.getElementById('roomMeta').getBoundingClientRect();
    checks.roomMetaContained=window.matchMedia('(max-width:760px)').matches||metaRect.right<=innerWidth+1;
    document.querySelector('#seatLayer [data-seat="0"]').click();
    await waitFor(() => document.getElementById('jjRingSeatForm'), 'buy-in modal');
    // The mobile sheet intentionally animates upward from +18px; inspect its
    // settled geometry rather than treating the first animation frame as overflow.
    await sleep(220);
    const buyinInput = document.querySelector('#jjRingSeatForm [name="buyin_bb"]');
    const modal=document.getElementById('modal'),modalRect=modal.getBoundingClientRect();
    const viewport={innerWidth,innerHeight,clientWidth:document.documentElement.clientWidth,clientHeight:document.documentElement.clientHeight,visualWidth:window.visualViewport?.width||null,visualHeight:window.visualViewport?.height||null};
    const modalStyle=getComputedStyle(modal);
    const modalContained=modalRect.left>=-1&&modalRect.right<=innerWidth+1&&modalRect.bottom<=innerHeight+1;
    checks.buyinModalContained=modalContained;
    if(!modalContained)checks.modalGeometry=JSON.stringify({
      rect:{left:modalRect.left,right:modalRect.right,top:modalRect.top,bottom:modalRect.bottom,width:modalRect.width,height:modalRect.height},
      viewport,
      style:{position:modalStyle.position,top:modalStyle.top,right:modalStyle.right,bottom:modalStyle.bottom,left:modalStyle.left,margin:modalStyle.margin,transform:modalStyle.transform}
    });
    checks.buyinInputTouch=!window.matchMedia('(max-width:760px)').matches||buyinInput?.getBoundingClientRect().height>=44;
    if(!buyinInput || Number(buyinInput.value) < Number(buyinInput.min) || Number(buyinInput.value) > Number(buyinInput.max)){
      throw new Error('invalid buy-in selector');
    }
    document.getElementById('jjRingSeatForm').requestSubmit();
    await waitFor(() => document.getElementById('seatLayer').textContent.includes('YOU'), 'seat confirmed');
    checks.pokerSeat = document.getElementById('roomTitle').textContent.includes('JJ Table A');
    const pot=document.getElementById('potDisplay');
    checks.structuredPot=!!pot?.querySelector('b')&&!!pot?.querySelector('.jj-ring-rake')&&pot.getBoundingClientRect().right<=innerWidth+1;
    document.getElementById('backLobby').click();
    await waitFor(() => !document.getElementById('lobbyPanel').classList.contains('hidden'), 'back lobby');
    document.querySelector('[data-open-table="jj-table-b"]').click();
    await waitFor(() => !document.getElementById('pokerRoom').classList.contains('hidden') && document.getElementById('roomTitle').textContent.includes('JJ Table B'), 'table B spectate');
    checks.tableBVisible=true;
    document.getElementById('backLobby').click();
    await waitFor(() => !document.getElementById('lobbyPanel').classList.contains('hidden'), 'back lobby from B');

    checks.noHorizontalOverflow = document.documentElement.scrollWidth <= innerWidth + 2;

    if(window.matchMedia('(max-width:760px)').matches){
      document.querySelector('[data-mobile-more]').click();
      await waitFor(() => document.querySelector('[data-mobile-logout]'), 'mobile logout');
      document.querySelector('[data-mobile-logout]').click();
    }else{
      document.getElementById('headerLogoutBtn').click();
    }
    await waitFor(() => !document.getElementById('authView').classList.contains('hidden') && document.getElementById('appView').classList.contains('hidden'), 'logout');
    checks.logout = true;

    // Authentication rejection/rate-limit behavior has its own security suite.
    // Keep this journey focused on visible member flows and the logout boundary.
    checks.loggedOutState = document.getElementById('appView').classList.contains('hidden');
  }catch(error){
    checks.driverError = String(error && error.stack || error);
  }
  const ok = Object.values(checks).every(v => v === true);
  const pre = document.createElement('pre');
  pre.id = 'fullstackJourneyResult';
  pre.dataset.fullstackJourneyOk = ok ? '1' : '0';
  pre.textContent = JSON.stringify(checks);
  document.body.appendChild(pre);
})();
</script>
'''


def injected_index(production) -> str:
    # Exercise the exact canonical browser entrypoint production serves. Using
    # materialized_v1244/static/index.html here used to resurrect retired nav
    # and bypass post-build browser consolidation.
    text = production._patched_index()
    assert "</body>" in text
    return text.replace("</body>", DRIVER + "</body>")


def build_test_app():
    # Avoid a smoke test normalizing checked-in admin assets in place.
    import admin_copy_patch

    admin_copy_patch.apply = lambda _path: None
    # This harness always uses a temporary SQLite database; never seed a live DB.
    if os.getenv("DATABASE_URL") or not os.getenv("JJ_DB_PATH"):
        raise RuntimeError("browser fixture requires an isolated SQLite database")
    os.environ["JJ_ADMIN_NAME"] = "ブラウザカンリ"
    os.environ["JJ_ADMIN_PIN"] = "654321"
    import app as production

    with production.db.connect() as con:
        uid = con.execute("SELECT id FROM users WHERE role='admin'").fetchone()["id"]
        now = production.db.utcnow()
        con.execute("""INSERT INTO club_tournaments
            (id,name,event_date,reentry_fee_minor,player_count,entry_count,created_by,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?)""", ("fixture-tournament","JJ Fixture Tournament","2026-12-12",50000,10,13,uid,now,now))
        con.execute("""INSERT INTO club_tournament_results
            (tournament_id,user_id,finish_position,prize_minor) VALUES (?,?,?,?)""",
            ("fixture-tournament",uid,1,250000))

    # Keep learning content deterministic and offline. The endpoint itself and
    # all production auth/routing still run normally.
    try:
        content = production.learning_content
        content._cache = content._fallback_payload()
        content._expires_at = float("inf")
        content._refreshing = False
    except Exception:
        pass

    from fastapi import FastAPI
    from fastapi.responses import HTMLResponse

    @asynccontextmanager
    async def lifespan(_wrapper):
        async with production.app.router.lifespan_context(production.app):
            yield

    wrapper = FastAPI(lifespan=lifespan)

    @wrapper.get("/", include_in_schema=False)
    def root():
        return HTMLResponse(injected_index(production))

    # Test-only administrator pages. Never registered in production.
    from smoke_test_club_admin_browser import LOGIN, DRIVER as ADMIN_DRIVER

    @wrapper.get("/__test_admin_login", include_in_schema=False)
    def fixture_admin_login():
        return HTMLResponse(LOGIN)

    @wrapper.get("/__test_admin_archive", include_in_schema=False)
    def fixture_admin_archive():
        html = (ROOT / "admin_static/index.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace("</body>", ADMIN_DRIVER + "</body>"))

    wrapper.mount("/", production.app)
    return wrapper


def serve(port: int) -> None:
    import uvicorn

    app = build_test_app()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_server(port: int, process: subprocess.Popen) -> None:
    url = f"http://127.0.0.1:{port}/api/health"
    last_error = None
    for _ in range(120):
        if process.poll() is not None:
            raise AssertionError(f"journey server exited early: {process.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=0.5) as response:
                if response.status == 200:
                    return
        except Exception as exc:
            last_error = exc
        time.sleep(0.05)
    raise AssertionError(f"journey server did not become healthy: {last_error}")


def chrome_binary() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        path = shutil.which(name)
        if path:
            return path
    raise AssertionError("Chrome/Chromium is required for full-stack user journey")


def run_viewport(width: int, height: int) -> None:
    chrome = chrome_binary()
    with tempfile.TemporaryDirectory(prefix="jj-fullstack-journey-") as td:
        work = Path(td)
        port = free_port()
        env = os.environ.copy()
        env.pop("DATABASE_URL", None)
        env.pop("RENDER", None)
        env["JJ_DB_PATH"] = str(work / "journey.sqlite3")
        env["JJ_ENABLE_DEMO_MEMBER"] = "0"
        env["JJ_ADMIN_NAME"] = "E2E_ADMIN"
        env.pop("JJ_ADMIN_PIN", None)
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--serve", "--port", str(port)],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            wait_server(port, process)
            url = f"http://127.0.0.1:{port}/"
            last = ""
            for _ in range(2):
                proc = subprocess.run(
                    [
                        chrome,
                        "--headless",
                        "--no-sandbox",
                        "--disable-gpu",
                        "--run-all-compositor-stages-before-draw",
                        "--virtual-time-budget=30000",
                        f"--window-size={width},{height}",
                        "--dump-dom",
                        url,
                    ],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=70,
                )
                last = proc.stdout
                if 'data-fullstack-journey-ok="1"' in last:
                    break
            assert 'data-fullstack-journey-ok="1"' in last, last[-6000:]
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.returncode not in (0, -15):
                output = process.stdout.read() if process.stdout else ""
                raise AssertionError(f"journey server failed: {process.returncode}\n{output[-3000:]}")


def main() -> None:
    run_viewport(1440, 900)
    run_viewport(390, 844)
    print("JJ_FULLSTACK_BROWSER_USER_JOURNEY_OK desktop=1 mobile=1")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    if args.serve:
        if not args.port:
            raise SystemExit("--port is required with --serve")
        serve(args.port)
    else:
        main()
