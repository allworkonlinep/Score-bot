#!/usr/bin/env python3
import requests
import time
import logging
import threading

BOT_TOKEN = "8614543122:AAEEnajGPkJn6VQC6-ie5Xq7uC7l971UfLY"
TELEGRAM  = f"https://api.telegram.org/bot{BOT_TOKEN}"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

last_update_id = 0
user_watching = {}
match_snapshots = {}
match_watchers = {}
lock = threading.Lock()

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

def tg(method, **kwargs):
    try:
        r = requests.post(f"{TELEGRAM}/{method}", json=kwargs, timeout=10)
        return r.json()
    except Exception as e:
        log.error(f"TG error: {e}")
        return {}

def send(chat_id, text, buttons=None):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": buttons}
    return tg("sendMessage", **payload)

def edit_msg(chat_id, message_id, text, buttons=None):
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML"}
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": buttons}
    return tg("editMessageText", **payload)

def answer_callback(callback_id, text=""):
    tg("answerCallbackQuery", callback_query_id=callback_id, text=text)

def get_updates():
    global last_update_id
    try:
        r = requests.get(f"{TELEGRAM}/getUpdates", params={"offset": last_update_id + 1, "timeout": 4}, timeout=10)
        data = r.json()
        if data.get("ok"):
            return data.get("result", [])
    except Exception as e:
        log.error(f"getUpdates error: {e}")
    return []

def fetch_live_matches():
    try:
        url = "https://www.cricbuzz.com/api/cricket-match/live-matches"
        r = requests.get(url, headers=HEADERS, timeout=8)
        if r.status_code == 200:
            data = r.json()
            matches = []
            for m in data.get("matchProtos", []):
                mid = str(m.get("matchId", ""))
                if not mid:
                    continue
                t1 = m.get("team1", {}).get("teamSName", "Team1")
                t2 = m.get("team2", {}).get("teamSName", "Team2")
                s1 = m.get("team1Score", {}).get("inngs1", {})
                score1 = f"{s1.get('runs',0)}/{s1.get('wickets',0)} ({s1.get('overs',0)}ov)" if s1 else ""
                matches.append({"id": mid, "name": f"{t1} vs {t2}", "score1": score1, "status": m.get("status","Live")})
            return matches
    except Exception as e:
        log.error(f"Match fetch error: {e}")
    return []

def fetch_scorecard(match_id):
    try:
        url = f"https://www.cricbuzz.com/api/cricket-match/{match_id}/commentary"
        r = requests.get(url, headers=HEADERS, timeout=8)
        if r.status_code != 200:
            return None
        data = r.json()
        hdr = data.get("matchHeader", {})
        ms = data.get("miniscore", {})
        bat = ms.get("batTeam", {})
        st = ms.get("batsmanStriker", {})
        ns = ms.get("batsmanNonStriker", {})
        bw = ms.get("bowlerStriker", {})
        commentary = data.get("commentaryList", [])
        lb = {}
        if commentary:
            cb = commentary[0]
            lb = {"event": cb.get("event",""), "text": cb.get("commText",""), "runs": cb.get("batsmanRuns",0), "over_ball": f"{cb.get('overNumber','')}.{cb.get('ballNbr','')}"}
        return {
            "match_name": hdr.get("matchDescription","IPL Match"),
            "status": hdr.get("status",""),
            "batting_team": bat.get("teamSName",""),
            "score": bat.get("score",0),
            "wickets": bat.get("wickets",0),
            "overs": ms.get("overs",0),
            "target": ms.get("target",0),
            "run_rate": ms.get("currentRunRate",0),
            "striker": {"name": st.get("batName","?"), "runs": st.get("batRuns",0), "balls": st.get("batBalls",0), "fours": st.get("batFours",0), "sixes": st.get("batSixes",0)},
            "non_striker": {"name": ns.get("batName","?"), "runs": ns.get("batRuns",0), "balls": ns.get("batBalls",0)},
            "bowler": {"name": bw.get("bowlName","?"), "wickets": bw.get("bowlWkts",0), "runs": bw.get("bowlRuns",0), "overs": bw.get("bowlOvs",0)},
            "last_ball": lb
        }
    except Exception as e:
        log.error(f"Scorecard error: {e}")
        return None

def fmt_match_list(matches):
    if not matches:
        return ("😴 <b>Abhi koi live match nahi!</b>\nThodi der baad /start dabao.", None)
    text = "🏏 <b>LIVE MATCHES</b>\n━━━━━━━━━━━━\nMatch par click karo! 👇\n"
    buttons = []
    for m in matches[:10]:
        label = f"🔴 {m['name']}"
        if m.get("score1"):
            label += f"  {m['score1']}"
        buttons.append([{"text": label, "callback_data": f"watch:{m['id']}"}])
    buttons.append([{"text": "🔄 Refresh", "callback_data": "refresh_list"}])
    return text, buttons

def fmt_scorecard(sc, match_id):
    s = sc["striker"]
    ns = sc["non_striker"]
    b = sc["bowler"]
    lb = sc.get("last_ball", {})
    event = lb.get("event","").lower()
    runs = lb.get("runs",0)
    if "wicket" in event or "out" in event:
        ball_line = f"💥 <b>WICKET!</b> {lb.get('text','')}"
    elif runs == 6:
        ball_line = f"6️⃣ <b>SIX!</b> {lb.get('text','')}"
    elif runs == 4:
        ball_line = f"4️⃣ <b>FOUR!</b> {lb.get('text','')}"
    else:
        ball_line = f"● {lb.get('text','')}"
    target_line = ""
    if sc.get("target",0) > 0:
        target_line = f"🎯 Target: {sc['target']} | Need: {sc['target']-sc['score']}\n"
    msg = (f"🏏 <b>{sc['match_name']}</b>\n━━━━━━━━━━━━━━\n"
           f"📊 <b>{sc['batting_team']}: {sc['score']}/{sc['wickets']}</b> ({sc['overs']} ov) CRR:{sc['run_rate']}\n"
           f"{target_line}\n<b>Batting</b>\n"
           f"🏏 {s['name']}*: {s['runs']} ({s['balls']}) [4s:{s['fours']} 6s:{s['sixes']}]\n"
           f"🏃 {ns['name']}: {ns['runs']} ({ns['balls']})\n\n<b>Bowling</b>\n"
           f"🎳 {b['name']}: {b['wickets']}/{b['runs']} ({b['overs']} ov)\n\n"
           f"<b>Last Ball</b>\n{ball_line}\n\n📌 {sc['status']}")
    btns = [[{"text": "⏹ Band Karo", "callback_data": f"stop:{match_id}"}], [{"text": "📋 Match List", "callback_data": "refresh_list"}]]
    return msg, btns

def fmt_ball_alert(sc, prev):
    if not sc or not prev:
        return None
    lb = sc.get("last_ball",{})
    ob = lb.get("over_ball","")
    if ob == prev.get("last_ball",{}).get("over_ball") and sc["score"] == prev.get("score") and sc["wickets"] == prev.get("wickets"):
        return None
    event = lb.get("event","").lower()
    runs = lb.get("runs",0)
    s = sc["striker"]
    b = sc["bowler"]
    if "wicket" in event or "out" in event:
        header = "💥 WICKET! WICKET! WICKET!"
    elif runs == 6:
        header = "🎆 CHAKKA! SIX! 🎆"
    elif runs == 4:
        header = "🏏 CHAUKKA! FOUR! 🏏"
    elif "wide" in event:
        header = "↔️ Wide Ball"
    elif "no ball" in event:
        header = "🚫 No Ball!"
    elif runs > 0:
        header = f"🏃 {runs} Run"
    else:
        header = "● Dot Ball"
    return (f"{header}\n━━━━━━━━━━━━━━\n"
            f"📊 <b>{sc['batting_team']}: {sc['score']}/{sc['wickets']}</b> ({sc['overs']} ov)\n"
            f"🏏 {s['name']}*: {s['runs']} ({s['balls']}) [4s:{s['fours']} 6s:{s['sixes']}]\n"
            f"🎳 {b['name']}: {b['wickets']}/{b['runs']} ({b['overs']})\n"
            f"💬 <i>{lb.get('text','')}</i>")

def show_match_list(chat_id, message_id=None):
    matches = fetch_live_matches()
    text, buttons = fmt_match_list(matches)
    if message_id:
        edit_msg(chat_id, message_id, text, buttons)
    else:
        send(chat_id, text, buttons)

def start_watching(chat_id, match_id, callback_id, message_id):
    answer_callback(callback_id, "⏳ Score load ho raha hai...")
    with lock:
        old = user_watching.get(chat_id)
        if old and old != match_id:
            match_watchers.get(old, set()).discard(chat_id)
        user_watching[chat_id] = match_id
        match_watchers.setdefault(match_id, set()).add(chat_id)
    sc = fetch_scorecard(match_id)
    if sc:
        msg, btns = fmt_scorecard(sc, match_id)
        edit_msg(chat_id, message_id, msg, btns)
        with lock:
            match_snapshots[match_id] = sc
    else:
        edit_msg(chat_id, message_id, "⚠️ Score load nahi hua.", [[{"text": "📋 Match List", "callback_data": "refresh_list"}]])

def stop_watching(chat_id, match_id, callback_id, message_id):
    answer_callback(callback_id, "⏹ Band ho gayi")
    with lock:
        user_watching.pop(chat_id, None)
        match_watchers.get(match_id, set()).discard(chat_id)
    edit_msg(chat_id, message_id, "⏹ <b>Updates band ho gayi.</b>\n/start dabao fir se.", [[{"text": "📋 Match List", "callback_data": "refresh_list"}]])

def handle_updates(updates):
    global last_update_id
    for upd in updates:
        last_update_id = upd["update_id"]
        msg = upd.get("message", {})
        if msg:
            chat_id = msg["chat"]["id"]
            text = msg.get("text","")
            name = msg.get("from",{}).get("first_name","Dost")
            if text in ("/start","/live","/matches"):
                send(chat_id, f"Namaste <b>{name}</b>! 🏏\nMatches dhundh raha hoon...")
                show_match_list(chat_id)
            elif text == "/stop":
                mid = user_watching.get(chat_id)
                if mid:
                    with lock:
                        user_watching.pop(chat_id, None)
                        match_watchers.get(mid, set()).discard(chat_id)
                    send(chat_id, "⏹ Updates band ho gayi.")
                else:
                    send(chat_id, "Koi match nahi dekh rahe the.")
            elif text == "/help":
                send(chat_id, "🏏 <b>IPL Bot</b>\n/start - Match list\n/stop - Band karo\n/help - Help")
        cb = upd.get("callback_query",{})
        if cb:
            cid = cb["id"]
            chat_id = cb["message"]["chat"]["id"]
            msg_id = cb["message"]["message_id"]
            data = cb.get("data","")
            if data == "refresh_list":
                answer_callback(cid, "🔄 Refresh...")
                show_match_list(chat_id, msg_id)
            elif data.startswith("watch:"):
                start_watching(chat_id, data.split(":",1)[1], cid, msg_id)
            elif data.startswith("stop:"):
                stop_watching(chat_id, data.split(":",1)[1], cid, msg_id)

def live_score_pusher():
    while True:
        time.sleep(8)
        try:
            with lock:
                active = {mid: set(w) for mid, w in match_watchers.items() if w}
            for match_id, watchers in active.items():
                sc = fetch_scorecard(match_id)
                if not sc:
                    continue
                with lock:
                    prev = match_snapshots.get(match_id, {})
                alert = fmt_ball_alert(sc, prev)
                if alert:
                    for chat_id in watchers:
                        send(chat_id, alert, buttons=[[{"text": "⏹ Band Karo", "callback_data": f"stop:{match_id}"}]])
                    with lock:
                        match_snapshots[match_id] = sc
        except Exception as e:
            log.error(f"Pusher error: {e}")

def main():
    log.info("🏏 Bot start ho raha hai...")
    r = requests.get(f"{TELEGRAM}/getMe", timeout=10).json()
    if not r.get("ok"):
        log.error("Token galat hai!")
        return
    log.info(f"Bot: @{r['result']['username']}")
    t = threading.Thread(target=live_score_pusher, daemon=True)
    t.start()
    log.info("Bot ready!")
    while True:
        try:
            updates = get_updates()
            if updates:
                handle_updates(updates)
            time.sleep(1)
        except KeyboardInterrupt:
            break
        except Exception as e:
            log.error(f"Error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()
