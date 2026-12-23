from PIL import Image, ImageOps
from flask import Flask, request, redirect, session
import cv2
import numpy as np
from datetime import datetime
import os
import json
import time

app = Flask(__name__)
app.secret_key = "cle_secrete_poignee_voiture_2026"
CODE_PIN = "1234"

# Dossiers absolus sur PythonAnywhere
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
INTRUS_DIR = os.path.join(STATIC_DIR, "intrus")
VISAGES_DIR = os.path.join(STATIC_DIR, "visages_autorises")
os.makedirs(INTRUS_DIR, exist_ok=True)
os.makedirs(VISAGES_DIR, exist_ok=True)

LOGS_FILE = os.path.join(BASE_DIR, "historique.json")
STATE_FILE = os.path.join(BASE_DIR, "etat_systeme.json")

face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

# --- GESTION DE L'ÉTAT GLOBAL ---
def charger_etat():
    defaut = {
        "angle": 0,
        "ouverture_demandee": False,
        "demande_visage": False,
        "bloquer_rfid": False,
        "bloquer_empreinte": False,
        "ping_30": 0,
        "ping_38": 0,
        "ping_cam": 0,
        "refresh_sec": 2,
        "seuil_visage": 0.80,
        "empreinte_cred_id": "",
        "empreinte_appareil": ""
    }
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            defaut.update(data)
    return defaut

def sauvegarder_etat(data):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# --- GESTION DES LOGS ---
def charger_logs():
    if os.path.exists(LOGS_FILE):
        with open(LOGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def sauvegarder_log(statut_texte, methode, est_alerte=False, photo_url=None):
    logs = charger_logs()
    maintenant = datetime.now().strftime("%d/%m/%Y à %H:%M:%S")
    logs.insert(0, {
        "date_heure": maintenant,
        "statut": statut_texte,
        "methode": methode,
        "est_alerte": est_alerte,
        "photo": photo_url
    })
    logs = logs[:50]
    with open(LOGS_FILE, "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)

# --- RECONNAISSANCE MULTI-VISAGES (MULTI-ANGLE 3 PHOTOS) ---
def lister_visages_autorises():
    visages = []
    for fichier in sorted(os.listdir(VISAGES_DIR)):
        if fichier.lower().endswith((".jpg", ".jpeg", ".png")):
            base_nom = os.path.splitext(fichier)[0]
            if len(base_nom) > 2 and base_nom[-2:] in ("_1", "_2", "_3"):
                nom = base_nom[:-2].replace("_", " ")
            else:
                nom = base_nom.replace("_", " ")
            visages.append({"fichier": fichier, "nom": nom})
    return visages

def extraire_signature_visage(gray_face):
    face = cv2.resize(gray_face, (120, 120))
    h, w = face.shape
    face = face[int(h*0.12):int(h*0.92), int(w*0.15):int(w*0.85)]
    face = cv2.resize(face, (128, 128))

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    face = clahe.apply(face)

    centre = face[1:-1, 1:-1]
    lbp = np.zeros_like(centre, dtype=np.uint8)
    voisins = [
        (face[:-2, :-2], 1), (face[:-2, 1:-1], 2), (face[:-2, 2:], 4),
        (face[1:-1, 2:], 8), (face[2:, 2:], 16), (face[2:, 1:-1], 32),
        (face[2:, :-2], 64), (face[1:-1, :-2], 128)
    ]
    for v, bit in voisins:
        lbp |= ((v >= centre).astype(np.uint8) * bit)

    histos = []
    gh, gw = lbp.shape[0] // 6, lbp.shape[1] // 6
    for i in range(6):
        for j in range(6):
            bloc = lbp[i*gh:(i+1)*gh, j*gw:(j+1)*gw]
            h_bloc, _ = np.histogram(bloc, bins=32, range=(0, 256))
            h_bloc = h_bloc.astype(np.float32)
            h_bloc /= (np.linalg.norm(h_bloc) + 1e-6)
            histos.append(h_bloc)
    return np.concatenate(histos)

def comparer_visages(img_bytes):
    visages = lister_visages_autorises()
    if not visages:
        return False, "Aucun conducteur enregistré"

    nparr = np.frombuffer(img_bytes, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        return False, "Image illisible"

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(gray, 1.1, 3, minSize=(40, 40))
    if len(faces) == 0:
        return False, "Aucun visage détecté"

    (x, y, w, h) = max(faces, key=lambda f: f[2] * f[3])
    sig_test = extraire_signature_visage(gray[y:y+h, x:x+w])

    meilleur_score = 0.0
    meilleur_nom = ""

    for v in visages:
        chemin = os.path.join(VISAGES_DIR, v["fichier"])
        try:
            pil_img = ImageOps.exif_transpose(Image.open(chemin)).convert("L")
            ref_img = np.array(pil_img)
        except Exception:
            ref_img = cv2.imread(chemin, cv2.IMREAD_GRAYSCALE)
        if ref_img is None:
            continue

        ref_faces = face_cascade.detectMultiScale(ref_img, 1.1, 3, minSize=(40, 40))
        if len(ref_faces) > 0:
            (rx, ry, rw, rh) = max(ref_faces, key=lambda f: f[2] * f[3])
            ref_crop = ref_img[ry:ry+rh, rx:rx+rw]
        else:
            ref_crop = ref_img

        for variante in [ref_crop, cv2.flip(ref_crop, 1)]:
            sig_ref = extraire_signature_visage(variante)
            score = float(np.dot(sig_test, sig_ref) / (np.linalg.norm(sig_test) * np.linalg.norm(sig_ref) + 1e-6))
            if score > meilleur_score:
                meilleur_score = score
                meilleur_nom = v["nom"]

    seuil = float(charger_etat().get("seuil_visage", 0.80))
    if meilleur_score >= seuil:
        return True, f"{meilleur_nom} (Score : {meilleur_score:.2f})"
    return False, f"Inconnu (Max : {meilleur_score:.2f})"

# --- 0. PAGE DE CONNEXION PAR CODE PIN ---
@app.route("/login", methods=["GET", "POST"])
def login():
    erreur = ""
    if request.method == "POST":
        if request.form.get("pin", "") == CODE_PIN:
            session["connecte"] = True
            return redirect("/")
        erreur = "<p style='color:#f87171; font-weight:bold;'>❌ Code PIN incorrect</p>"

    return f"""
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Accès Véhicule - MaPoignée Auto</title>
        <style>
            body {{ font-family: Arial, sans-serif; background: #0f172a; color: white; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; padding: 16px; }}
            .login-box {{ background: #1e293b; padding: 28px; border-radius: 16px; width: 100%; max-width: 340px; text-align: center; box-shadow: 0 8px 20px rgba(0,0,0,0.4); }}
            input[type=password] {{ width: 100%; padding: 14px; font-size: 22px; text-align: center; letter-spacing: 8px; border-radius: 10px; border: 2px solid #334155; background: #0f172a; color: white; margin: 14px 0; box-sizing: border-box; }}
            button {{ width: 100%; padding: 14px; border: none; border-radius: 10px; font-size: 16px; font-weight: bold; background: #2563eb; color: white; cursor: pointer; }}
        </style>
    </head>
    <body>
        <div class="login-box">
            <h2>🚗🔐 MaPoignée Auto</h2>
            <p style="color:#94a3b8; font-size:14px;">Entrez votre code PIN pour accéder au contrôle du véhicule</p>
            {erreur}
            <form method="post">
                <input type="password" name="pin" inputmode="numeric" maxlength="6" placeholder="••••" required autofocus>
                <button type="submit">🔓 Déverrouiller l'application</button>
            </form>
        </div>
    </body>
    </html>
    """

@app.route("/logout", methods=["GET"])
def logout():
    session.pop("connecte", None)
    return redirect("/login")

# --- 1. INTERFACE APPLICATION MOBILE ---
@app.route("/", methods=["GET"])
def interface_mobile():
    if not session.get("connecte"):
        return redirect("/login")

    etat = charger_etat()
    angle = etat.get("angle", 0)
    refresh_sec = etat.get("refresh_sec", 2)
    seuil_visage = etat.get("seuil_visage", 0.80)
    cred_id = etat.get("empreinte_cred_id", "")
    appareil_nom = etat.get("empreinte_appareil", "Appareil principal")
    meta_refresh = f'<meta http-equiv="refresh" content="{refresh_sec}">' if refresh_sec > 0 else ""

    # 3 voyants indépendants : 30 broches, 38 broches, CAM
    now = time.time()
    def make_badge(label, ts):
        en_ligne = (now - ts) < 15
        if en_ligne:
            return f'<span style="background:#065f46; color:#34d399; padding:4px 8px; border-radius:10px; font-size:11px; font-weight:bold;">🟢 {label}</span>'
        return f'<span style="background:#7f1d1d; color:#fca5a5; padding:4px 8px; border-radius:10px; font-size:11px; font-weight:bold;">🔴 {label}</span>'

    badges_esp = (
        make_badge("30 broches", etat.get("ping_30", 0)) + " " +
        make_badge("38 broches", etat.get("ping_38", 0)) + " " +
        make_badge("CAM", etat.get("ping_cam", 0))
    )

    if angle >= 45:
        statut_now = f"🔓 PORTIÈRE DÉVERROUILLÉE (Angle : {angle}°)"
        couleur = "#16a34a"
    else:
        statut_now = f"🔒 PORTIÈRE VERROUILLÉE (Angle : {angle}°)"
        couleur = "#dc2626"

    info_commande = ""
    if etat.get("ouverture_demandee"):
        info_commande = "<p style='color:#fbbf24; font-size:12px; text-align:center;'>⏳ Ordre d'ouverture envoyé au véhicule, en attente du servomoteur...</p>"
    elif etat.get("demande_visage"):
        info_commande = "<p style='color:#38bdf8; font-size:12px; text-align:center;'>📸 Demande de reconnaissance faciale envoyée à la caméra...</p>"

    rfid_bloque = etat.get("bloquer_rfid", False)
    emp_bloque = etat.get("bloquer_empreinte", False)
    btn_rfid_txt = "🔓 Réactiver Clés / Badges RFID" if rfid_bloque else "🚫 Bloquer Clés / Badges RFID"
    btn_rfid_col = "#dc2626" if rfid_bloque else "#334155"
    btn_emp_txt = "🔓 Réactiver Empreintes" if emp_bloque else "🚫 Bloquer Empreintes"
    btn_emp_col = "#dc2626" if emp_bloque else "#334155"

    statut_emp_col = "#4ade80" if cred_id else "#fbbf24"
    statut_emp_txt = f"🔒 Verrouillée sur : {appareil_nom}" if cred_id else "Aucun appareil associé"

    visages = lister_visages_autorises()
    if visages:
        v_cards = []
        ts = int(datetime.now().timestamp())
        for v in visages:
            v_cards.append(f"""
            <div style="display:flex; align-items:center; justify-content:space-between; background:#0f172a; padding:10px; border-radius:10px; margin-bottom:8px;">
                <div style="display:flex; align-items:center; gap:10px;">
                    <img src="/static/visages_autorises/{v['fichier']}?t={ts}" style="width:46px; height:46px; object-fit:cover; border-radius:50%; border:2px solid #10b981;">
                    <strong>🧑 {v['nom']}</strong>
                </div>
                <form action="/supprimer-visage" method="post" style="margin:0;">
                    <input type="hidden" name="fichier" value="{v['fichier']}">
                    <button type="submit" style="width:auto; margin:0; padding:6px 10px; background:#ef4444; font-size:12px;">🗑️</button>
                </form>
            </div>
            """)
        liste_visages_html = "".join(v_cards)
    else:
        liste_visages_html = "<p style='color:#fbbf24; font-size:13px;'>Aucun conducteur enregistré ⚠️</p>"

    logs = charger_logs()

    alertes = [l for l in logs if l.get("est_alerte")]
    if not alertes:
        alertes_html = "<p style='color:#94a3b8; font-size:14px;'>✅ Aucune tentative d'effraction détectée.</p>"
    else:
        a_items = []
        for a in alertes:
            img_tag = f"<br><img src='{a['photo']}' style='width:100%; max-width:260px; border-radius:8px; margin-top:8px; border:2px solid #dc2626;'>" if a.get("photo") else ""
            a_items.append(f"""
            <div style="background:#0f172a; padding:12px; border-radius:10px; margin-bottom:10px; border-left:4px solid #dc2626;">
                <div style="font-size:12px; color:#94a3b8;">🕒 {a['date_heure']}</div>
                <div style="font-weight:bold; color:#f87171; margin:4px 0;">🚨 {a['statut']}</div>
                <div style="font-size:13px; color:#cbd5e1;">Source : <strong>{a['methode']}</strong></div>
                {img_tag}
            </div>
            """)
        alertes_html = "".join(a_items)

    if not logs:
        historique_html = "<p style='color:#94a3b8; font-size:14px;'>Aucun événement enregistré.</p>"
    else:
        h_items = []
        for l in logs:
            col_b = "#dc2626" if l.get("est_alerte") else ("#3b82f6" if "Visage" in l["statut"] or "Sécurité" in l["statut"] else "#16a34a")
            h_items.append(f"""
            <div style="background:#0f172a; padding:10px 12px; border-radius:8px; margin-bottom:8px; border-left:4px solid {col_b};">
                <div style="font-size:11px; color:#94a3b8;">🕒 {l['date_heure']}</div>
                <div style="font-size:14px; font-weight:bold;">{l['statut']}</div>
                <div style="font-size:12px; color:#cbd5e1;">Détail : {l['methode']}</div>
            </div>
            """)
        historique_html = "".join(h_items)

    return f"""
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        {meta_refresh}
        <title>MaPoignée Auto — Contrôle Véhicule</title>
        <style>
            body {{ font-family: Arial, sans-serif; background: #0f172a; color: white; margin: 0; padding: 16px; }}
            .card {{ background: #1e293b; border-radius: 14px; padding: 18px; margin-bottom: 16px; box-shadow: 0 4px 10px rgba(0,0,0,0.3); }}
            h1 {{ font-size: 20px; margin: 10px 0 0 0; }}
            h3 {{ margin-top: 0; font-size: 17px; }}
            .top-bar {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; flex-wrap: wrap; }}
            .badges-esp {{ display: flex; gap: 4px; flex-wrap: wrap; }}
            .logout-btn {{ background: #334155; color: #e2e8f0; text-decoration: none; padding: 6px 10px; border-radius: 8px; font-size: 12px; }}
            .badge {{ display: inline-block; padding: 8px 14px; border-radius: 20px; background: {couleur}; font-weight: bold; font-size: 13px; }}
            button {{ width: 100%; padding: 13px; border: none; border-radius: 10px; font-size: 15px; font-weight: bold; cursor: pointer; margin-top: 10px; color: white; }}
            .btn-open {{ background: #2563eb; }}
            .btn-face {{ background: #0284c7; }}
            .btn-save {{ background: #10b981; }}
            .btn-clear {{ background: #475569; font-size: 13px; padding: 10px; }}
            input[type=file], input[type=text], input[type=number], select {{ width: 100%; margin-top: 8px; background: #0f172a; padding: 10px; border-radius: 8px; box-sizing: border-box; color: white; border: 1px solid #334155; }}
            .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
        </style>
    </head>
    <body>
        <div class="card">
            <div class="top-bar">
                <div class="badges-esp">{badges_esp}</div>
                <a href="/logout" class="logout-btn">🔒 Verrouiller</a>
            </div>
            <h1>🚗 Poignée Intelligente Auto</h1>
            <p style="text-align:center; margin-top:14px;"><span class="badge">{statut_now}</span></p>
            {info_commande}
            <form action="/ouvrir-distance" method="post">
                <button class="btn-open" type="submit">🔑 Déverrouiller la portière à distance</button>
            </form>
            <form action="/demander-visage" method="post">
                <button class="btn-face" type="submit">📸 Lancer Reconnaissance Faciale</button>
            </form>
        </div>

        <div class="card">
            <h3>👆 Empreinte digitale (Appareil unique)</h3>
            <p style="font-size:12px; color:#94a3b8; margin-top:0;">
                Statut : <strong style="color:{statut_emp_col};">{statut_emp_txt}</strong>
            </p>
            <div class="grid-2">
                <button type="button" class="btn-save" style="font-size:13px;" onclick="associerAppareil()">➕ Associer l&#39;appareil</button>
                <button type="button" class="btn-open" style="font-size:13px;" onclick="scannerEmpreinte()">👆 Scanner mon doigt</button>
            </div>
            <p id="msgEmpreinte" style="font-size:13px; text-align:center; margin-top:10px; font-weight:bold;"></p>
            <script>
            const SERVER_CRED_ID = "{cred_id}";
            function randomBytes(len) {{
                const arr = new Uint8Array(len);
                window.crypto.getRandomValues(arr);
                return arr;
            }}
            async function associerAppareil() {{
                const msg = document.getElementById("msgEmpreinte");
                if (SERVER_CRED_ID !== "") {{
                    msg.style.color = "#f87171";
                    msg.innerText = "🔒 Déjà verrouillé sur un autre appareil ! (Réinitialisation via Bash uniquement)";
                    return;
                }}
                if (!window.PublicKeyCredential) {{
                    msg.style.color = "#f87171";
                    msg.innerText = "❌ Navigateur incompatible avec la biométrie.";
                    return;
                }}
                try {{
                    msg.style.color = "#fbbf24";
                    msg.innerText = "⏳ Validez avec votre doigt sur cet appareil...";
                    const cred = await navigator.credentials.create({{
                        publicKey: {{
                            challenge: randomBytes(32),
                            rp: {{ name: "MaPoignee Auto", id: window.location.hostname }},
                            user: {{ id: randomBytes(16), name: "conducteur", displayName: "Conducteur" }},
                            pubKeyCredParams: [{{ alg: -7, type: "public-key" }}],
                            authenticatorSelection: {{ authenticatorAttachment: "platform", userVerification: "required" }},
                            timeout: 30000
                        }}
                    }});
                    const credB64 = btoa(String.fromCharCode(...new Uint8Array(cred.rawId)));
                    const form = new URLSearchParams();
                    form.append("cred_id", credB64);
                    form.append("appareil", /iPhone|iPad|Android/i.test(navigator.userAgent) ? "Téléphone" : "Ordinateur");
                    const resp = await fetch("/associer-empreinte", {{ method: "POST", body: form }});
                    const txt = await resp.text();
                    if (txt === "DEJA_VERROUILLE") {{
                        msg.style.color = "#f87171";
                        msg.innerText = "🔒 Refusé : déjà verrouillé sur un autre appareil !";
                    }} else {{
                        msg.style.color = "#4ade80";
                        msg.innerText = "✅ Appareil associé et verrouillé !";
                    }}
                    setTimeout(() => window.location.reload(), 1200);
                }} catch (e) {{
                    msg.style.color = "#f87171";
                    msg.innerText = "❌ Association annulée ou échouée.";
                }}
            }}
            async function scannerEmpreinte() {{
                const msg = document.getElementById("msgEmpreinte");
                if (SERVER_CRED_ID === "") {{
                    msg.style.color = "#fbbf24";
                    msg.innerText = "⚠️ Aucun appareil associé. Cliquez sur Associer l&#39;appareil.";
                    return;
                }}
                const credBytes = Uint8Array.from(atob(SERVER_CRED_ID), c => c.charCodeAt(0));
                try {{
                    msg.style.color = "#fbbf24";
                    msg.innerText = "⏳ Posez votre doigt autorisé...";
                    await navigator.credentials.get({{
                        publicKey: {{
                            challenge: randomBytes(32),
                            allowCredentials: [{{ id: credBytes, type: "public-key" }}],
                            userVerification: "required",
                            timeout: 30000
                        }}
                    }});
                    const r = await fetch("/empreinte-valide", {{ method: "POST" }});
                    const txt = await r.text();
                    if (txt === "BLOQUE") {{
                        msg.style.color = "#f87171";
                        msg.innerText = "🚫 Empreinte valide mais MODE BLOCAGE ACTIF !";
                    }} else {{
                        msg.style.color = "#4ade80";
                        msg.innerText = "✅ Empreinte VALIDE : Accès autorisé !";
                    }}
                    setTimeout(() => window.location.reload(), 1200);
                }} catch (e) {{
                    msg.style.color = "#f87171";
                    msg.innerText = "❌ Empreinte REFUSÉE ou mauvais appareil !";
                    await fetch("/empreinte-refusee", {{ method: "POST" }});
                    setTimeout(() => window.location.reload(), 1200);
                }}
            }}
            </script>
        </div>

        <div class="card">
            <h3>🛡️ Sécurité Véhicule & Rafraîchissement</h3>
            <div class="grid-2">
                <form action="/toggle-rfid" method="post" style="margin:0;">
                    <button type="submit" style="background:{btn_rfid_col}; font-size:13px;">{btn_rfid_txt}</button>
                </form>
                <form action="/toggle-empreinte" method="post" style="margin:0;">
                    <button type="submit" style="background:{btn_emp_col}; font-size:13px;">{btn_emp_txt}</button>
                </form>
            </div>
            <form action="/set-seuil" method="post" style="margin-top:12px;">
                <label style="font-size:12px; color:#94a3b8;">🎯 Seuil de tolérance faciale (ex: 0.80) :</label>
                <div style="display:flex; gap:8px;">
                    <input type="number" name="seuil" step="0.01" min="0.50" max="0.99" value="{seuil_visage}" required>
                    <button type="submit" style="width:auto; margin-top:8px; padding:10px 14px; background:#10b981; font-size:13px;">OK</button>
                </div>
            </form>
            <form action="/set-refresh" method="post" style="margin-top:12px;">
                <label style="font-size:12px; color:#94a3b8;">⏱️ Actualisation en direct de l'état :</label>
                <div style="display:flex; gap:8px;">
                    <select name="sec">
                        <option value="2" {"selected" if refresh_sec==2 else ""}>Toutes les 2 secondes (Temps réel)</option>
                        <option value="5" {"selected" if refresh_sec==5 else ""}>Toutes les 5 secondes</option>
                        <option value="10" {"selected" if refresh_sec==10 else ""}>Toutes les 10 secondes</option>
                        <option value="0" {"selected" if refresh_sec==0 else ""}>Désactivée (Manuel)</option>
                    </select>
                    <button type="submit" style="width:auto; margin-top:8px; padding:10px 14px; background:#2563eb; font-size:13px;">OK</button>
                </div>
            </form>
        </div>

        <div class="card">
            <h3>👥 Conducteurs autorisés (Multi-visages)</h3>
            {liste_visages_html}
            <hr style="border-color:#334155; margin:14px 0;">
            <form action="/enregistrer-visage" method="post" enctype="multipart/form-data">
                <input type="text" name="nom" placeholder="Nom du conducteur (ex: Mohamed)" required>
                <input type="file" name="photo" accept="image/*" capture="user" required>
                <button class="btn-save" type="submit">📸 Enregistrer ce conducteur</button>
            </form>
        </div>

        <div class="card" style="border: 1px solid #7f1d1d;">
            <h3 style="color:#f87171;">🚨 Alertes Intrusion (Tentatives bloquées)</h3>
            {alertes_html}
        </div>

        <div class="card">
            <h3>📋 Journal Historique (Sans images)</h3>
            {historique_html}
            <form action="/effacer-historique" method="post">
                <button class="btn-clear" type="submit">🧹 Effacer tout l'historique et les alertes</button>
            </form>
        </div>
    </body>
    </html>
    """

# --- ACTIONS INTERFACE MOBILE ---
@app.route("/enregistrer-visage", methods=["POST"])
def enregistrer_visage():
    if not session.get("connecte"):
        return redirect("/login")
    nom = request.form.get("nom", "Conducteur").strip()
    nom_propre = "".join(c for c in nom if c.isalnum() or c in (" ", "-", "_")).strip().replace(" ", "_") or "Conducteur"
    if "photo" in request.files and request.files["photo"].filename != "":
        index_photo = 1
        while os.path.exists(os.path.join(VISAGES_DIR, f"{nom_propre}_{index_photo}.jpg")) and index_photo <= 3:
            index_photo += 1
        if index_photo > 3:
            index_photo = 1
        chemin = os.path.join(VISAGES_DIR, f"{nom_propre}_{index_photo}.jpg")
        request.files["photo"].save(chemin)
        sauvegarder_log(f"✅ Photo {index_photo}/3 ajoutée : {nom}", "Paramètres (Multi-angle)", est_alerte=False)
    return redirect("/")

@app.route("/supprimer-visage", methods=["POST"])
def supprimer_visage():
    if not session.get("connecte"):
        return redirect("/login")
    fichier = os.path.basename(request.form.get("fichier", ""))
    chemin = os.path.join(VISAGES_DIR, fichier)
    if fichier and os.path.exists(chemin):
        os.remove(chemin)
        sauvegarder_log(f"🗑️ Conducteur supprimé : {os.path.splitext(fichier)[0]}", "Paramètres (Application Mobile)", est_alerte=False)
    return redirect("/")

@app.route("/ouvrir-distance", methods=["POST"])
def ouvrir_distance():
    if not session.get("connecte"):
        return redirect("/login")
    etat = charger_etat()
    etat["ouverture_demandee"] = True
    sauvegarder_etat(etat)
    sauvegarder_log("🔑 Ordre déverrouillage portière envoyé", "Application Mobile (En attente servo)", est_alerte=False)
    return redirect("/")

@app.route("/demander-visage", methods=["POST"])
def demander_visage():
    if not session.get("connecte"):
        return redirect("/login")
    etat = charger_etat()
    etat["demande_visage"] = True
    sauvegarder_etat(etat)
    sauvegarder_log("📸 Demande reconnaissance faciale envoyée", "Application Mobile", est_alerte=False)
    return redirect("/")

@app.route("/associer-empreinte", methods=["POST"])
def associer_empreinte():
    if not session.get("connecte"):
        return "NON_CONNECTE", 403
    etat = charger_etat()
    if etat.get("empreinte_cred_id"):
        return "DEJA_VERROUILLE", 200
    cred_id = request.form.get("cred_id", "").strip()
    appareil = request.form.get("appareil", "Appareil").strip()
    if not cred_id:
        return "ERREUR", 400
    etat["empreinte_cred_id"] = cred_id
    etat["empreinte_appareil"] = appareil
    sauvegarder_etat(etat)
    sauvegarder_log(f"🔒 Empreinte verrouillée sur : {appareil}", "Sécurité (Appareil Unique)", est_alerte=False)
    return "OK", 200

@app.route("/empreinte-valide", methods=["POST"])
def empreinte_valide():
    if not session.get("connecte"):
        return "NON_CONNECTE", 403
    etat = charger_etat()
    if etat.get("bloquer_empreinte", False):
        sauvegarder_log("Tentative BLOQUÉE (Empreinte valide mais mode blocage actif)", "Empreinte digitale", est_alerte=True)
        return "BLOQUE", 200
    etat["ouverture_demandee"] = True
    sauvegarder_etat(etat)
    sauvegarder_log("✅ Accès AUTORISÉ", "Empreinte digitale", est_alerte=False)
    return "OK", 200

@app.route("/empreinte-refusee", methods=["POST"])
def empreinte_refusee():
    if not session.get("connecte"):
        return "NON_CONNECTE", 403
    sauvegarder_log("Tentative BLOQUÉE (Doigt non reconnu ou mauvais appareil)", "Empreinte digitale", est_alerte=True)
    return "REFUSE", 200

@app.route("/toggle-rfid", methods=["POST"])
def toggle_rfid():
    if not session.get("connecte"):
        return redirect("/login")
    etat = charger_etat()
    etat["bloquer_rfid"] = not etat.get("bloquer_rfid", False)
    sauvegarder_etat(etat)
    msg = "🚫 Sécurité : Badges RFID BLOQUÉS" if etat["bloquer_rfid"] else "✅ Sécurité : Badges RFID RÉACTIVÉS"
    sauvegarder_log(msg, "Application Mobile", est_alerte=False)
    return redirect("/")

@app.route("/toggle-empreinte", methods=["POST"])
def toggle_empreinte():
    if not session.get("connecte"):
        return redirect("/login")
    etat = charger_etat()
    etat["bloquer_empreinte"] = not etat.get("bloquer_empreinte", False)
    sauvegarder_etat(etat)
    msg = "🚫 Sécurité : Empreintes BLOQUÉES" if etat["bloquer_empreinte"] else "✅ Sécurité : Empreintes RÉACTIVÉES"
    sauvegarder_log(msg, "Application Mobile", est_alerte=False)
    return redirect("/")

@app.route("/set-seuil", methods=["POST"])
def set_seuil():
    if not session.get("connecte"):
        return redirect("/login")
    try:
        val = float(request.form.get("seuil", 0.80))
        val = max(0.50, min(0.99, round(val, 2)))
    except ValueError:
        val = 0.80
    etat = charger_etat()
    etat["seuil_visage"] = val
    sauvegarder_etat(etat)
    sauvegarder_log(f"🎯 Seuil facial réglé à {val:.2f}", "Paramètres (Application Mobile)", est_alerte=False)
    return redirect("/")

@app.route("/set-refresh", methods=["POST"])
def set_refresh():
    if not session.get("connecte"):
        return redirect("/login")
    try:
        sec = int(request.form.get("sec", 2))
    except ValueError:
        sec = 2
    etat = charger_etat()
    etat["refresh_sec"] = sec
    sauvegarder_etat(etat)
    return redirect("/")

@app.route("/effacer-historique", methods=["POST"])
def effacer_historique():
    if not session.get("connecte"):
        return redirect("/login")
    if os.path.exists(LOGS_FILE):
        os.remove(LOGS_FILE)
    for f in os.listdir(INTRUS_DIR):
        os.remove(os.path.join(INTRUS_DIR, f))
    return redirect("/")

# --- 2. ROUTES LIBRES POUR LES 3 ESP32 ---
@app.route("/ping/<node>", methods=["GET", "POST"])
def ping_node(node):
    etat = charger_etat()
    now = time.time()
    if node == "30":
        etat["ping_30"] = now
    elif node == "38":
        etat["ping_38"] = now
    elif node == "cam":
        etat["ping_cam"] = now
    sauvegarder_etat(etat)
    return "OK", 200

@app.route("/commande-porte", methods=["GET"])
def commande_porte():
    etat = charger_etat()
    src = request.args.get("src", "30")
    if src == "cam":
        etat["ping_cam"] = time.time()
    elif src == "38":
        etat["ping_38"] = time.time()
    else:
        etat["ping_30"] = time.time()

    if etat.get("ouverture_demandee"):
        etat["ouverture_demandee"] = False
        sauvegarder_etat(etat)
        return "OUVRIR", 200
    if etat.get("demande_visage"):
        etat["demande_visage"] = False
        sauvegarder_etat(etat)
        return "VISAGE", 200

    sauvegarder_etat(etat)
    return "RIEN", 200

@app.route("/etat-securite", methods=["GET"])
def etat_securite():
    etat = charger_etat()
    etat["ping_30"] = time.time()
    sauvegarder_etat(etat)
    rfid_val = 1 if etat.get("bloquer_rfid") else 0
    emp_val = 1 if etat.get("bloquer_empreinte") else 0
    return f"RFID_BLOQUE={rfid_val};EMP_BLOQUE={emp_val}", 200

@app.route("/etat-servo", methods=["POST"])
def etat_servo():
    try:
        angle = int(request.form.get("angle", 0))
    except ValueError:
        angle = 0
    etat = charger_etat()
    etat["angle"] = angle
    etat["ping_30"] = time.time()
    etat["ping_38"] = time.time()
    sauvegarder_etat(etat)
    return f"ANGLE_{angle}_ENREGISTRE", 200

@app.route("/acces-valide", methods=["POST"])
def acces_valide():
    etat = charger_etat()
    etat["ping_30"] = time.time()
    sauvegarder_etat(etat)
    methode = request.form.get("methode", "Badge RFID / Empreinte")
    sauvegarder_log("✅ Accès AUTORISÉ", methode, est_alerte=False)
    return "OK", 200

@app.route("/verifier-visage", methods=["POST"])
def verifier_visage():
    etat = charger_etat()
    etat["ping_cam"] = time.time()
    sauvegarder_etat(etat)

    if "file" not in request.files:
        return "REFUSE", 400
    img_bytes = request.files["file"].read()
    reconnu, detail = comparer_visages(img_bytes)
    if reconnu:
        sauvegarder_log(f"✅ Accès AUTORISÉ — {detail}", "Reconnaissance Faciale", est_alerte=False)
        return "OK", 200
    else:
        nom_fichier = f"intrus_{int(datetime.now().timestamp())}.jpg"
        chemin_photo = os.path.join(INTRUS_DIR, nom_fichier)
        with open(chemin_photo, "wb") as f:
            f.write(img_bytes)
        sauvegarder_log(f"Tentative BLOQUÉE ({detail})", "Reconnaissance Faciale", est_alerte=True, photo_url=f"/static/intrus/{nom_fichier}")
        return "REFUSE", 200

@app.route("/alerte-intrusion", methods=["POST"])
def alerte_intrusion():
    etat = charger_etat()
    methode = request.form.get("methode", "Badge RFID / Empreinte")
    photo_url = None
    if "file" in request.files:
        etat["ping_cam"] = time.time()
        img_bytes = request.files["file"].read()
        nom_fichier = f"intrus_{int(datetime.now().timestamp())}.jpg"
        chemin_photo = os.path.join(INTRUS_DIR, nom_fichier)
        with open(chemin_photo, "wb") as f:
            f.write(img_bytes)
        photo_url = f"/static/intrus/{nom_fichier}"
    else:
        etat["ping_30"] = time.time()
    sauvegarder_etat(etat)
    sauvegarder_log("Tentative BLOQUÉE", methode, est_alerte=True, photo_url=photo_url)
    return "ALERTE_ENREGISTREE", 200
