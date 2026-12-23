import logging, os, threading, time, json, hashlib
from collections import defaultdict
from flask import Flask, render_template_string, request, jsonify, abort, redirect
import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes, ConversationHandler
)

# ---------- AYARLAR ----------
API_KEY = "397910a88575872130609ef387ca24cb789d7c4d99ef6a840b7d7cbe7f95467c"
BASE_URL = "https://arastir-3592.store/api"
BOT_TOKEN = "9065024240:AAHJX2JFAC27GWYSlllJyk8c3q7JVUmvIys"
ADMIN_ID = 9018995687
PORT = int(os.environ.get("PORT", 10000))

logging.basicConfig(level=logging.INFO)
flask_app = Flask(__name__)

# ---------- VERİ TABANI ----------
DB_FILE = "wrox_db.json"
def load_db():
    if os.path.exists(DB_FILE):
        try: return json.load(open(DB_FILE))
        except: pass
    return {"sites": {}, "keys": {}, "stats": {"total": 0}, "maint": False}

db = load_db()
def save_db(): json.dump(db, open(DB_FILE, "w"), ensure_ascii=False, indent=2)
def hash_pw(pw): return hashlib.sha256((pw + "wrox_salt").encode()).hexdigest()

def get_base_url():
    env = os.environ.get("RENDER_EXTERNAL_URL") or os.environ.get("WEB_URL")
    if env: return env.rstrip("/")
    try: return request.host_url.rstrip("/")
    except: return "https://sorgubot-4jul.onrender.com"

# ---------- 4 DAKİKADA BİR KEEP-ALIVE (RENDER UYUMASIN) ----------
def keep_alive_loop():
    time.sleep(15)
    while True:
        try:
            url = get_base_url()
            r = requests.get(url, timeout=15)
            logging.info(f"[KEEP-ALIVE] {url} -> {r.status_code}")
        except Exception as e:
            logging.warning(f"[KEEP-ALIVE] {e}")
        time.sleep(240)  # 4 dakika

# ---------- GÜÇLÜ API ÇAĞRISI (TEKRAR DENEMELİ) ----------
def call_api(endpoint, params=None):
    headers = {"Authorization": f"Bearer {API_KEY}"}
    for attempt in range(2):  # 2 kez dene
        try:
            r = requests.get(f"{BASE_URL}{endpoint}", headers=headers, params=params or {}, timeout=30)
            if r.status_code == 401: return {"hata": "API anahtarı geçersiz"}
            if r.status_code == 403: return {"hata": "IP whitelist reddi (403) - Render IP'sini panele ekle"}
            if r.status_code == 404: return {"hata": "Kayıt yok"}
            if r.status_code == 429: return {"hata": "Limit aşıldı"}
            r.raise_for_status()
            return r.json()
        except requests.Timeout:
            if attempt == 1: return {"hata": "API zaman aşımı (30sn)"}
            time.sleep(1)
        except Exception as e:
            if attempt == 1: return {"hata": f"İstek hatası: {e}"}
            time.sleep(1)

# ---------- IP KORUMASI ----------
ip_req = defaultdict(list)
blocked_ips = set()
def check_ip(ip):
    if db.get("maint"): abort(503, "Bakım modu")
    if ip in blocked_ips: abort(403, "IP engelli")
    now = time.time()
    ip_req[ip] = [t for t in ip_req[ip] if now - t < 60]
    if len(ip_req[ip]) > 60:
        blocked_ips.add(ip); abort(429, "Limit")
    ip_req[ip].append(now)

# ---------- HTML/CSS ----------
BASE_CSS = """<style>
*{margin:0;padding:0;box-sizing:border-box;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}
body{background:#000;color:#fff;min-height:100vh}
.ham{position:fixed;top:16px;left:16px;z-index:99;width:44px;height:44px;background:#111;border:1px solid #222;border-radius:11px;display:flex;flex-direction:column;justify-content:center;align-items:center;gap:5px;cursor:pointer}
.ham span{width:20px;height:2px;background:#fff;border-radius:2px;transition:.25s}
.ham.open span:nth-child(1){transform:translateY(7px) rotate(45deg)}
.ham.open span:nth-child(2){opacity:0}
.ham.open span:nth-child(3){transform:translateY(-7px) rotate(-45deg)}
.side{position:fixed;top:0;left:0;width:260px;height:100vh;background:#0a0a0a;border-right:1px solid #1a1a1a;padding:70px 14px 20px;transform:translateX(-100%);transition:.3s;z-index:98;overflow-y:auto}
.side.open{transform:translateX(0)}
.brand{font-size:20px;font-weight:800;letter-spacing:4px;padding-left:6px}
.brand small{display:block;font-size:9px;color:#555;letter-spacing:2px;margin-top:3px}
.nav{margin-top:26px}
.nav-item{display:flex;align-items:center;gap:12px;padding:12px;border-radius:9px;color:#888;font-size:14px;margin-bottom:4px;cursor:pointer;transition:.2s}
.nav-item:hover,.nav-item.active{background:#161616;color:#fff}
.nav-item .ico{font-size:16px;width:20px;text-align:center}
.ov{position:fixed;inset:0;background:rgba(0,0,0,.7);opacity:0;pointer-events:none;transition:.3s;z-index:97}
.ov.show{opacity:1;pointer-events:auto}
.wrap{max-width:520px;margin:0 auto;padding:88px 18px 40px}
.hero{text-align:center;margin-bottom:26px}
.hero h1{font-size:34px;font-weight:800;letter-spacing:6px}
.hero p{font-size:10px;color:#444;letter-spacing:3px;margin-top:6px}
.card{background:#0a0a0a;border:1px solid #1a1a1a;border-radius:16px;padding:20px}
.sel{display:flex;align-items:center;gap:12px;padding:14px 16px;border-radius:12px;background:#111;border:1px solid #222;margin-bottom:16px}
.sel .ic{font-size:22px}
.sel small{display:block;font-size:9px;color:#555;letter-spacing:1.5px}
.sel strong{font-size:15px}
.box{display:flex;gap:8px}
input{flex:1;padding:14px;border-radius:11px;border:1px solid #222;background:#000;color:#fff;font-size:15px;outline:none}
input:focus{border-color:#444}
.btn{padding:14px 20px;border-radius:11px;border:none;background:#fff;color:#000;font-weight:700;font-size:14px;cursor:pointer}
.btn:active{transform:scale(.96)}
.res{margin-top:16px;padding:16px;border-radius:11px;background:#000;border:1px solid #1a1a1a;font-family:'SF Mono',monospace;font-size:12px;white-space:pre-wrap;word-break:break-word;max-height:360px;overflow-y:auto;display:none;color:#bbb;line-height:1.6}
.res.show{display:block}
footer{text-align:center;padding:30px;color:#222;font-size:11px}
footer b{color:#555}
</style>"""

LOGIN_HTML = """<!DOCTYPE html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WROX - Giriş</title>""" + BASE_CSS + """<style>
body{display:flex;align-items:center;justify-content:center;padding:20px}
.box2{background:#0a0a0a;border:1px solid #1a1a1a;border-radius:16px;padding:32px;width:100%;max-width:400px;text-align:center}
.box2 h1{font-size:26px;font-weight:800;letter-spacing:5px;margin-bottom:4px}
.box2 p{color:#555;font-size:11px;letter-spacing:2px;margin-bottom:24px}
.box2 input{width:100%;margin-bottom:12px}
.box2 button{width:100%}
.msg{color:#f55;font-size:13px;margin-bottom:12px}
</style></head><body>
<div class="box2"><h1>{{ user }}</h1><p>WROX ÖZEL PANEL</p>
{% if error %}<div class="msg">❌ {{ error }}</div>{% endif %}
<form method="POST"><input type="password" name="pw" placeholder="Şifreni gir" required autofocus><button type="submit" class="btn">Giriş Yap</button></form>
</div></body></html>"""

SITE_HTML = """<!DOCTYPE html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no"><title>WROX - {{ user }}</title>""" + BASE_CSS + """</head><body>
<button class="ham" id="ham"><span></span><span></span><span></span></button>
<aside class="side" id="side">
  <div class="brand">WROX<small>{{ user }} PANELİ</small></div>
  <div class="nav">
    <div class="nav-item" data-t="tc" data-i="🔍" data-n="TC Sorgu"><span class="ico">🔍</span> TC Sorgu</div>
    <div class="nav-item" data-t="adsoyad" data-i="👤" data-n="Ad Soyad"><span class="ico">👤</span> Ad Soyad</div>
    <div class="nav-item" data-t="aile" data-i="👨‍👩‍👧" data-n="Aile"><span class="ico">👨‍👩‍👧</span> Aile</div>
    <div class="nav-item" data-t="sulale" data-i="🧬" data-n="Sülale"><span class="ico">🧬</span> Sülale</div>
    <div class="nav-item" data-t="cocuk" data-i="👶" data-n="Çocuklar"><span class="ico">👶</span> Çocuklar</div>
    <div class="nav-item" data-t="adres" data-i="🏠" data-n="Adres"><span class="ico">🏠</span> Adres</div>
    <div class="nav-item" data-t="gsmtc" data-i="📱" data-n="GSM → TC"><span class="ico">📱</span> GSM → TC</div>
    <div class="nav-item" data-t="tcgsm" data-i="📞" data-n="TC → GSM"><span class="ico">📞</span> TC → GSM</div>
    <div class="nav-item" data-t="isyeri" data-i="🏢" data-n="İşyeri"><span class="ico">🏢</span> İşyeri</div>
    <div class="nav-item" data-t="tapu" data-i="📜" data-n="Tapu"><span class="ico">📜</span> Tapu</div>
    <div class="nav-item" onclick="location.href='/u/{{ user }}/admin'"><span class="ico">🛠</span> Admin Panel</div>
  </div>
</aside>
<div class="ov" id="ov"></div>
<div class="wrap">
  <div class="hero"><h1>{{ user }}</h1><p>WROX ÖZEL PANEL</p></div>
  <div class="card">
    <div class="sel"><div class="ic" id="sIco">🔍</div><div><small>SEÇİLEN SORGU</small><strong id="sName">TC Sorgu</strong></div></div>
    <div class="box" id="tekBox"><input id="val" placeholder="TC (11 hane)"><button class="btn" id="go">Sorgula</button></div>
    <div class="box" id="adBox" style="display:none;flex-direction:column">
      <input id="adVal" placeholder="Ad">
      <input id="soyadVal" placeholder="Soyad">
      <button class="btn" id="goAd">Sorgula</button>
    </div>
    <div class="res" id="res"></div>
  </div>
</div>
<footer><b>WROX</b> © 2025 - {{ user }}</footer>
<script>
const ham=document.getElementById('ham'),side=document.getElementById('side'),ov=document.getElementById('ov');
function tog(){ham.classList.toggle('open');side.classList.toggle('open');ov.classList.toggle('show')}
ham.onclick=tog;ov.onclick=tog;
const ph={tc:'TC (11 hane)',aile:'TC (11 hane)',sulale:'TC (11 hane)',cocuk:'TC (11 hane)',adres:'TC (11 hane)',gsmtc:'GSM (5XXXXXXXXX)',tcgsm:'TC (11 hane)',isyeri:'TC (11 hane)',tapu:'TC (11 hane)'};
let tip='tc';
function sel(el){
  document.querySelectorAll('.nav-item').forEach(x=>x.classList.remove('active'));
  el.classList.add('active');tip=el.dataset.t;
  document.getElementById('sIco').textContent=el.dataset.i;
  document.getElementById('sName').textContent=el.dataset.n;
  document.getElementById('res').classList.remove('show');
  if(tip==='adsoyad'){
    document.getElementById('tekBox').style.display='none';
    document.getElementById('adBox').style.display='flex';
    document.getElementById('adVal').value='';
    document.getElementById('soyadVal').value='';
  } else {
    document.getElementById('tekBox').style.display='flex';
    document.getElementById('adBox').style.display='none';
    document.getElementById('val').placeholder=ph[tip]||'Değer gir';
    document.getElementById('val').value='';
  }
  tog();
}
document.querySelectorAll('.nav-item[data-t]').forEach(x=>x.onclick=()=>sel(x));
sel(document.querySelector('.nav-item[data-t="tc"]'));

async function sorgula(tip, deger){
  const r=document.getElementById('res');
  r.classList.add('show'); r.textContent='⏳ Sorgulanıyor...';
  try{
    const x=await fetch('/api/sorgu',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({tip,deger,site:"{{ user }}"})
    });
    const d=await x.json();
    r.textContent=d.hata?'❌ '+d.hata:JSON.stringify(d,null,2);
  }catch(e){r.textContent='❌ Bağlantı hatası: '+e.message}
}

document.getElementById('go').onclick=()=>{
  const v=document.getElementById('val').value.trim();
  if(!v)return alert('Değer gir');
  sorgula(tip,v);
};
document.getElementById('goAd').onclick=()=>{
  const ad=document.getElementById('adVal').value.trim();
  const soyad=document.getElementById('soyadVal').value.trim();
  if(!ad||!soyad)return alert('Ad ve soyadı gir');
  sorgula('adsoyad', ad+' '+soyad);
};
document.getElementById('val').onkeypress=e=>{if(e.key==='Enter')document.getElementById('go').click()};
document.getElementById('soyadVal').onkeypress=e=>{if(e.key==='Enter')document.getElementById('goAd').click()};
</script></body></html>"""

# ---------- ROUTES ----------
@flask_app.route("/")
def home():
    return "<body style='background:#000;color:#fff;font-family:sans-serif;padding:40px'><h1>WROX</h1><p>Çalışıyor.</p></body>"

@flask_app.route("/u/<username>", methods=["GET", "POST"])
def user_site(username):
    check_ip(request.remote_addr)
    if username not in db["sites"]: return "Böyle bir site yok.", 404
    site = db["sites"][username]
    if site.get("maint"): return "Bakımda", 503
    pw_hash = site["pw"]
    authed = request.cookies.get("wrox_auth") == pw_hash
    if request.method == "POST":
        if hash_pw(request.form.get("pw", "")) == pw_hash:
            resp = flask_app.make_response(render_template_string(SITE_HTML, user=username))
            resp.set_cookie("wrox_auth", pw_hash, max_age=60*60*24*7, httponly=True)
            return resp
        return render_template_string(LOGIN_HTML, user=username, error="Şifre yanlış")
    if not authed: return render_template_string(LOGIN_HTML, user=username, error=None)
    return render_template_string(SITE_HTML, user=username)

@flask_app.route("/u/<username>/admin")
def site_admin(username):
    if username not in db["sites"]: return "Yok", 404
    site = db["sites"][username]
    if request.cookies.get("wrox_auth") != site["pw"]: return redirect(f"/u/{username}")
    keys = db["keys"].get(username, {})
    key_rows = ""
    for k, v in keys.items():
        durum = "AKTİF" if v else "KAPALI"
        btn = "Kapat" if v else "Aç"
        key_rows += f'<div class="sel"><div class="ic">🔑</div><div><strong>{k}</strong><br><small>{durum}</small></div><form method="POST" action="/u/{username}/admin/key/{k}/toggle" style="margin-left:auto"><button class="btn" type="submit">{btn}</button></form></div>'
    maint_btn = "Bakımı Kapat" if site.get("maint") else "Bakıma Al"
    return f"""<!DOCTYPE html><html><head><meta charset="UTF-8"><title>Admin - {username}</title>{BASE_CSS}</head><body>
    <div class="wrap"><div class="hero"><h1>{username}</h1><p>ADMIN PANEL</p></div>
    <div class="card">
      <h2 style="margin-bottom:16px">🔑 API Key Yönetimi</h2>
      <form method="POST" action="/u/{username}/admin/key" style="margin-bottom:16px">
        <div class="box"><input name="key" placeholder="Key ismi" required><button class="btn" type="submit">Key Aç</button></div>
      </form>
      {key_rows or '<p style="color:#555">Henüz key yok</p>'}
      <form method="POST" action="/u/{username}/admin/maint" style="margin-top:16px">
        <button class="btn" type="submit">{maint_btn}</button>
      </form>
      <div style="margin-top:16px"><a href="/u/{username}" style="color:#888;text-decoration:none">⬅️ Siteye Dön</a></div>
    </div></div></body></html>"""

@flask_app.route("/u/<username>/admin/key", methods=["POST"])
def add_key(username):
    if username not in db["sites"]: return "Yok", 404
    key = request.form.get("key", "").strip()
    if key:
        db["keys"].setdefault(username, {})[key] = True
        save_db()
    return redirect(f"/u/{username}/admin")

@flask_app.route("/u/<username>/admin/key/<key>/toggle", methods=["POST"])
def toggle_key(username, key):
    if username not in db["sites"]: return "Yok", 404
    if key in db["keys"].get(username, {}):
        db["keys"][username][key] = not db["keys"][username][key]
        save_db()
    return redirect(f"/u/{username}/admin")

@flask_app.route("/u/<username>/admin/maint", methods=["POST"])
def maint_toggle(username):
    if username not in db["sites"]: return "Yok", 404
    db["sites"][username]["maint"] = not db["sites"][username].get("maint", False)
    save_db()
    return redirect(f"/u/{username}/admin")

@flask_app.route("/api/sorgu", methods=["POST"])
def api_sorgu():
    check_ip(request.remote_addr)
    data = request.json or {}
    tip = data.get("tip"); deger = data.get("deger", "").strip(); site = data.get("site", "")
    if site and site not in db["sites"]: return jsonify({"hata": "Geçersiz site"}), 403
    if not tip or not deger: return jsonify({"hata": "Eksik"}), 400
    db["stats"]["total"] = db["stats"].get("total", 0) + 1
    save_db()
    eps = {"tc": f"/tc/{deger}", "aile": f"/aile/{deger}", "sulale": f"/sulale/{deger}",
           "cocuk": f"/cocuk/{deger}", "adres": f"/adres/{deger}", "tcgsm": f"/tcgsm/{deger}",
           "isyeri": f"/isyeri/{deger}", "tapu": f"/tapu/{deger}", "gsmtc": f"/gsmtc/{deger}"}
    if tip in eps: res = call_api(eps[tip])
    elif tip == "adsoyad":
        p = deger.split()
        if len(p) < 2: return jsonify({"hata": "Ad Soyad ayrı"}), 400
        res = call_api("/adsoyad", {"ad": p[0], "soyad": " ".join(p[1:])})
    else: return jsonify({"hata": "Bilinmeyen"}), 400
    return jsonify(res)

# ---------- BOT ----------
def fmt(data):
    if isinstance(data, dict) and "hata" in data: return f"❌ {data['hata']}"
    if not data: return "❌ Kayıt yok"
    lines = []
    def walk(o, p=""):
        if isinstance(o, dict):
            for k, v in o.items(): walk(v, f"{p}{k}.")
        elif isinstance(o, list):
            for i, x in enumerate(o): walk(x, f"{p}{i}.")
        else: lines.append(f"<b>{p}</b> {o}")
    walk(data)
    return "\n".join(lines[:50])

def main_menu(is_admin=False):
    kb = [
        [InlineKeyboardButton("TC Sorgu 🔍", callback_data="tc"), InlineKeyboardButton("Ad Soyad 👤", callback_data="adsoyad")],
        [InlineKeyboardButton("Aile 👨‍👩‍👧", callback_data="aile"), InlineKeyboardButton("Sülale 🧬", callback_data="sulale")],
        [InlineKeyboardButton("Çocuklar 👶", callback_data="cocuk"), InlineKeyboardButton("Adres 🏠", callback_data="adres")],
        [InlineKeyboardButton("GSM → TC 📱", callback_data="gsmtc"), InlineKeyboardButton("TC → GSM 📞", callback_data="tcgsm")],
        [InlineKeyboardButton("İşyeri 🏢", callback_data="isyeri"), InlineKeyboardButton("Tapu 📜", callback_data="tapu")],
        [InlineKeyboardButton("Kendi Sitemi Aç 🌐", callback_data="createsite")],
    ]
    if is_admin: kb.append([InlineKeyboardButton("Admin Panel 🛠", callback_data="admin")])
    return InlineKeyboardMarkup(kb)

STATE_QUERY, STATE_AD, STATE_SOYAD, STATE_SITENAME, STATE_SITEPW = range(1, 6)

async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🤖 <b>WROX Sorgu Botu</b>\n\nMenüden seç:",
                                    reply_markup=main_menu(update.effective_user.id == ADMIN_ID), parse_mode="HTML")

async def button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    d = q.data; u = q.from_user
    if d == "menu":
        await q.edit_message_text("🤖 <b>WROX Sorgu Botu</b>", reply_markup=main_menu(u.id == ADMIN_ID), parse_mode="HTML")
        return ConversationHandler.END
    if d == "createsite":
        await q.edit_message_text("🌐 Site adı gir:", parse_mode="HTML")
        return STATE_SITENAME
    if d == "admin" and u.id == ADMIN_ID:
        kb = [[InlineKeyboardButton("İstatistik 📊", callback_data="adm_stats")],
              [InlineKeyboardButton("Kullanıcılar 👥", callback_data="adm_users")],
              [InlineKeyboardButton("Siteler 🌐", callback_data="adm_sites")],
              [InlineKeyboardButton("IP Al 📍", callback_data="adm_ip")],
              [InlineKeyboardButton("Menüye Dön ⬅️", callback_data="menu")]]
        await q.edit_message_text("🛠 <b>Admin Panel</b>", reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")
        return ConversationHandler.END
    if d.startswith("adm_"):
        if d == "adm_stats":
            s = db["stats"].get("total", 0)
            await q.edit_message_text(f"📊 Toplam sorgu: {s}\n👥 Site: {len(db['sites'])}\n🚫 Engel IP: {len(blocked_ips)}",
                                      reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Geri ⬅️", callback_data="admin")]]))
        elif d == "adm_users":
            txt = "\n".join([f"👤 {k}" for k in db["sites"].keys()]) or "Yok"
            await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Geri ⬅️", callback_data="admin")]]))
        elif d == "adm_sites":
            txt = "\n".join([f"🌐 {k}" for k in db["sites"].keys()]) or "Yok"
            await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Geri ⬅️", callback_data="admin")]]))
        elif d == "adm_ip":
            try:
                ip = requests.get("https://api.ipify.org", timeout=10).text
                await q.edit_message_text(f"📍 Render IP: <code>{ip}</code>", parse_mode="HTML",
                                          reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Geri ⬅️", callback_data="admin")]]))
            except Exception as e:
                await q.edit_message_text(f"❌ IP alınamadı: {e}")
        return ConversationHandler.END
    if d == "adsoyad":
        ctx.user_data["tip"] = "adsoyad"
        await q.edit_message_text("👤 <b>Adı gir:</b>", parse_mode="HTML",
                                  reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Menüye Dön ⬅️", callback_data="menu")]]))
        return STATE_AD
    ctx.user_data["tip"] = d
    await q.edit_message_text(f"📝 Değer gir ({d}):", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Menüye Dön ⬅️", callback_data="menu")]]))
    return STATE_QUERY

async def site_name_h(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    name = update.message.text.strip().lower()
    if not name.isalnum() or len(name) < 3 or name in db["sites"]:
        await update.message.reply_text("❌ Geçersiz veya alınmış. Tekrar:"); return STATE_SITENAME
    ctx.user_data["sitename"] = name
    await update.message.reply_text("🔒 Şifre belirle:")
    return STATE_SITEPW

async def site_pw_h(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    pw = update.message.text.strip()
    if len(pw) < 4:
        await update.message.reply_text("❌ En az 4 karakter:"); return STATE_SITEPW
    name = ctx.user_data["sitename"]
    db["sites"][name] = {"pw": hash_pw(pw), "owner": update.effective_user.id, "created": time.time(), "maint": False}
    save_db()
    link = f"{get_base_url()}/u/{name}"
    await update.message.reply_text(
        f"✅ Site hazır!\n🌐 {link}\n🔒 Şifre: <code>{pw}</code>\n\nAdmin panel: {link}/admin",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Siteyi Aç 🌐", url=link)],
                                           [InlineKeyboardButton("Menüye Dön ⬅️", callback_data="menu")]])
    )
    return ConversationHandler.END

async def ad_h(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["ad"] = update.message.text.strip()
    await update.message.reply_text("👤 Soyadı gir:")
    return STATE_SOYAD

async def soyad_h(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ad = ctx.user_data["ad"]; soyad = update.message.text.strip()
    await update.message.reply_text("⏳ Sorgulanıyor...")
    res = call_api("/adsoyad", {"ad": ad, "soyad": soyad})
    await update.message.reply_text(fmt(res)[:4000], parse_mode="HTML", reply_markup=main_menu(update.effective_user.id == ADMIN_ID))
    return ConversationHandler.END

async def input_query(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tip = ctx.user_data.get("tip", "tc"); t = update.message.text.strip()
    await update.message.reply_text("⏳ Sorgulanıyor...")
    eps = {"tc": f"/tc/{t}", "aile": f"/aile/{t}", "sulale": f"/sulale/{t}", "cocuk": f"/cocuk/{t}",
           "adres": f"/adres/{t}", "tcgsm": f"/tcgsm/{t}", "isyeri": f"/isyeri/{t}", "tapu": f"/tapu/{t}", "gsmtc": f"/gsmtc/{t}"}
    if tip in eps: res = call_api(eps[tip])
    else: res = {"hata": "Bilinmeyen"}
    await update.message.reply_text(fmt(res)[:4000], parse_mode="HTML", reply_markup=main_menu(update.effective_user.id == ADMIN_ID))
    return ConversationHandler.END

def run_bot():
    app = Application.builder().token(BOT_TOKEN).build()
    conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(button, pattern="^(tc|adsoyad|aile|sulale|cocuk|adres|gsmtc|tcgsm|isyeri|tapu|menu|createsite|admin|adm_.*)$")],
        states={
            STATE_QUERY: [MessageHandler(filters.TEXT & ~filters.COMMAND, input_query)],
            STATE_AD: [MessageHandler(filters.TEXT & ~filters.COMMAND, ad_h)],
            STATE_SOYAD: [MessageHandler(filters.TEXT & ~filters.COMMAND, soyad_h)],
            STATE_SITENAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, site_name_h)],
            STATE_SITEPW: [MessageHandler(filters.TEXT & ~filters.COMMAND, site_pw_h)],
        },
        fallbacks=[CommandHandler("start", start)], allow_reentry=True,
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(conv)
    app.run_polling(close_loop=False)

def run_web():
    flask_app.run(host="0.0.0.0", port=PORT)

if __name__ == "__main__":
    threading.Thread(target=keep_alive_loop, daemon=True).start()
    threading.Thread(target=run_web, daemon=True).start()
    run_bot()
    while True:
        time.sleep(60)
