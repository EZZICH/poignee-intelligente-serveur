from flask import Flask, request, redirect, session
import cv2
import numpy as np
from datetime import datetime
import os
import json

app = Flask(__name__)
app.secret_key = "cle_secrete_poignee_intelligente_2026"
CODE_PIN = "1234"

# Dossiers absolus sur PythonAnywhere
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
INTRUS_DIR = os.path.join(STATIC_DIR, "intrus")
os.makedirs(INTRUS_DIR, exist_ok=True)

REF_FACE_PATH = os.path.join(STATIC_DIR, "visage_autorise.jpg")
LOGS_FILE = os.path.join(BASE_DIR, "historique.json")

etat_porte = {
    "statut": "FERMÉE",
    "ouverture_demandee": False
}

face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

def charger_logs():
    if os.path.exists(LOGS_FILE):
        with open(LOGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def sauvegarder_log(statut_texte, methode, photo_url=None):
    logs = charger_logs()
    maintenant = datetime.now().strftime("%d/%m/%Y à %H:%M:%S")
    logs.insert(0, {
        "date_heure": maintenant,
        "statut": statut_texte,
        "methode": methode,
        "photo": photo_url
    })
    logs = logs[:20]
    with open(LOGS_FILE, "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)

def comparer_visages(img_bytes):
    if not os.path.exists(REF_FACE_PATH):
        return False, "Aucun visage enregistré"

    nparr = np.frombuffer(img_bytes, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        return False, "Image illisible"

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(gray, 1.2, 5)
    if len(faces) == 0:
        return False, "Aucun visage détecté"

    (x, y, w, h) = faces[0]
    visage_test = cv2.resize(gray[y:y+h, x:x+w], (100, 100))
    visage_test = cv2.equalizeHist(visage_test)

    ref_img = cv2.imread(REF_FACE_PATH, cv2.IMREAD_GRAYSCALE)
    ref_faces = face_cascade.detectMultiScale(ref_img, 1.2, 5)
    if len(ref_faces) > 0:
        (rx, ry, rw, rh) = ref_faces[0]
        ref_crop = cv2.resize(ref_img[ry:ry+rh, rx:rx+rw], (100, 100))
    else:
        ref_crop = cv2.resize(ref_img, (100, 100))
    ref_crop = cv2.equalizeHist(ref_crop)

    score = cv2.matchTemplate(visage_test, ref_crop, cv2.TM_CCOEFF_NORMED)[0][0]
    return (score > 0.45), f"Score : {score:.2f}"

# --- 0. PAGE DE CONNEXION PAR CODE PIN ---
@app.route("/login", methods=["GET", "POST"])
def login():
    erreur = ""
    if request.method == "POST":
        pin_saisi = request.form.get("pin", "")
        if pin_saisi == CODE_PIN:
            session["connecte"] = True
            return redirect("/")
        else:
            erreur = "<p style='color:#f87171; font-weight:bold;'>❌ Code PIN incorrect</p>"

    return f"""
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Accès Sécurisé - MaPoignée</title>
        <style>
            body {{ font-family: Arial, sans-serif; background: #0f172a; color: white; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; padding: 16px; }}
            .login-box {{ background: #1e293b; padding: 28px; border-radius: 16px; width: 100%; max-width: 340px; text-align: center; box-shadow: 0 8px 20px rgba(0,0,0,0.4); }}
            input[type=password] {{ width: 100%; padding: 14px; font-size: 22px; text-align: center; letter-spacing: 8px; border-radius: 10px; border: 2px solid #334155; background: #0f172a; color: white; margin: 14px 0; box-sizing: border-box; }}
            button {{ width: 100%; padding: 14px; border: none; border-radius: 10px; font-size: 16px; font-weight: bold; background: #2563eb; color: white; cursor: pointer; }}
        </style>
    </head>
    <body>
        <div class="login-box">
            <h2>🔐 MaPoignée Connectée</h2>
            <p style="color:#94a3b8; font-size:14px;">Entrez votre code PIN pour accéder au panneau de contrôle</p>
            {erreur}
            <form method="post">
                <input type="password" name="pin" inputmode="numeric" maxlength="6" placeholder="••••" required autofocus>
                <button type="submit">Déverrouiller</button>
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

    visage_existe = os.path.exists(REF_FACE_PATH)
    couleur = "#16a34a" if etat_porte["statut"] == "OUVERTE" else "#dc2626"

    if visage_existe:
        bloc_visage = f"""
        <p>Visage autorisé : <strong style="color:#4ade80;">Enregistré ✅</strong></p>
        <img src="/static/visage_autorise.jpg?t={int(datetime.now().timestamp())}" style="width:110px; height:110px; object-fit:cover; border-radius:50%; border:3px solid #10b981; display:block; margin:10px auto;">
        <form action="/supprimer-visage" method="post">
            <button class="btn-del" type="submit">🗑️ Supprimer le visage enregistré</button>
        </form>
        """
    else:
        bloc_visage = """
        <p>Visage autorisé : <strong style="color:#fbbf24;">Non configuré ⚠️</strong></p>
        <form action="/enregistrer-visage" method="post" enctype="multipart/form-data">
            <input type="file" name="photo" accept="image/*" capture="user" required>
            <button class="btn-save" type="submit">📸 Enregistrer ce visage</button>
        </form>
        """

    logs = charger_logs()
    if not logs:
        logs_html = "<p style='color:#94a3b8;'>Aucune activité enregistrée.</p>"
    else:
        items = []
        for l in logs:
            badge_col = "#dc2626" if "BLOQUÉE" in l["statut"] or "REFUSÉ" in l["statut"] else "#16a34a"
            img_tag = f"<br><img src='{l['photo']}' style='width:100%; max-width:260px; border-radius:8px; margin-top:8px; border:2px solid #dc2626;'>" if l.get("photo") else ""
            items.append(f"""
            <div style="background:#0f172a; padding:12px; border-radius:10px; margin-bottom:10px; border-left:4px solid {badge_col};">
                <div style="font-size:12px; color:#94a3b8;">🕒 {l['date_heure']}</div>
                <div style="font-weight:bold; margin:4px 0;">{l['statut']}</div>
                <div style="font-size:13px; color:#cbd5e1;">Méthode : <strong>{l['methode']}</strong></div>
                {img_tag}
            </div>
            """)
        logs_html = "".join(items)

    return f"""
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>MaPoignée Intelligente</title>
        <style>
            body {{ font-family: Arial, sans-serif; background: #0f172a; color: white; margin: 0; padding: 16px; }}
            .card {{ background: #1e293b; border-radius: 14px; padding: 18px; margin-bottom: 16px; box-shadow: 0 4px 10px rgba(0,0,0,0.3); }}
            h1 {{ font-size: 20px; margin: 0; }}
            h3 {{ margin-top: 0; font-size: 17px; }}
            .top-bar {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }}
            .logout-btn {{ background: #334155; color: #e2e8f0; text-decoration: none; padding: 6px 12px; border-radius: 8px; font-size: 13px; }}
            .badge {{ display: inline-block; padding: 6px 14px; border-radius: 20px; background: {couleur}; font-weight: bold; font-size: 14px; }}
            button {{ width: 100%; padding: 13px; border: none; border-radius: 10px; font-size: 15px; font-weight: bold; cursor: pointer; margin-top: 10px; }}
            .btn-open {{ background: #2563eb; color: white; }}
            .btn-save {{ background: #10b981; color: white; }}
            .btn-del {{ background: #ef4444; color: white; }}
            input[type=file] {{ width: 100%; margin-top: 8px; background: #0f172a; padding: 10px; border-radius: 8px; box-sizing: border-box; }}
        </style>
    </head>
    <body>
        <div class="card">
            <div class="top-bar">
                <h1>🚪 MaPoignée Connectée</h1>
                <a href="/logout" class="logout-btn">🔒 Verrouiller</a>
            </div>
            <p style="text-align:center;">Statut actuel : <span class="badge">{etat_porte["statut"]}</span></p>
            <form action="/ouvrir-distance" method="post">
                <button class="btn-open" type="submit">🔓 Ouvrir la porte à distance</button>
            </form>
        </div>

        <div class="card">
            <h3>👤 Gestion du visage autorisé</h3>
            {bloc_visage}
        </div>

        <div class="card">
            <h3>📋 Journal des tentatives & Alertes</h3>
            {logs_html}
        </div>
    </body>
    </html>
    """

@app.route("/enregistrer-visage", methods=["POST"])
def enregistrer_visage():
    if not session.get("connecte"):
        return redirect("/login")
    if "photo" in request.files:
        photo = request.files["photo"]
        photo.save(REF_FACE_PATH)
        sauvegarder_log("Visage autorisé mis à jour", "Application Mobile")
    return redirect("/")

@app.route("/supprimer-visage", methods=["POST"])
def supprimer_visage():
    if not session.get("connecte"):
        return redirect("/login")
    if os.path.exists(REF_FACE_PATH):
        os.remove(REF_FACE_PATH)
        sauvegarder_log("Visage autorisé supprimé", "Application Mobile")
    return redirect("/")

@app.route("/ouvrir-distance", methods=["POST"])
def ouvrir_distance():
    if not session.get("connecte"):
        return redirect("/login")
    etat_porte["statut"] = "OUVERTE"
    etat_porte["ouverture_demandee"] = True
    sauvegarder_log("Accès AUTORISÉ (Ouverture manuelle)", "Application Mobile")
    return redirect("/")

# --- 2. ROUTES LIBRES POUR L'ESP32-CAM ---
@app.route("/verifier-visage", methods=["POST"])
def verifier_visage():
    if "file" not in request.files:
        return "REFUSE", 400
    img_bytes = request.files["file"].read()
    reconnu, detail = comparer_visages(img_bytes)
    if reconnu:
        etat_porte["statut"] = "OUVERTE"
        sauvegarder_log(f"Accès AUTORISÉ ({detail})", "Reconnaissance Faciale")
        return "OK", 200
    else:
        etat_porte["statut"] = "FERMÉE"
        nom_fichier = f"intrus_{int(datetime.now().timestamp())}.jpg"
        chemin_photo = os.path.join(INTRUS_DIR, nom_fichier)
        with open(chemin_photo, "wb") as f:
            f.write(img_bytes)
        sauvegarder_log(f"Tentative BLOQUÉE ({detail})", "Reconnaissance Faciale", f"/static/intrus/{nom_fichier}")
        return "REFUSE", 200

@app.route("/alerte-intrusion", methods=["POST"])
def alerte_intrusion():
    methode = request.form.get("methode", "Badge RFID / Empreinte")
    photo_url = None
    if "file" in request.files:
        img_bytes = request.files["file"].read()
        nom_fichier = f"intrus_{int(datetime.now().timestamp())}.jpg"
        chemin_photo = os.path.join(INTRUS_DIR, nom_fichier)
        with open(chemin_photo, "wb") as f:
            f.write(img_bytes)
        photo_url = f"/static/intrus/{nom_fichier}"

    etat_porte["statut"] = "FERMÉE"
    sauvegarder_log("Tentative BLOQUÉE", methode, photo_url)
    return "ALERTE_ENREGISTREE", 200

@app.route("/commande-porte", methods=["GET"])
def commande_porte():
    if etat_porte["ouverture_demandee"]:
        etat_porte["ouverture_demandee"] = False
        return "OUVRIR", 200
    return "RIEN", 200
