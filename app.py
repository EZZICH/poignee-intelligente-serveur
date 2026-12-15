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
SERVO_FILE = os.path.join(BASE_DIR, "etat_servo.json")

face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

# --- GESTION DE L'ÉTAT RÉEL DU SERVOMOTEUR (RENVOYÉ PAR L'ESP32) ---
def charger_etat_servo():
    if os.path.exists(SERVO_FILE):
        with open(SERVO_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"angle": 0, "ouverture_demandee": False}

def sauvegarder_etat_servo(data):
    with open(SERVO_FILE, "w", encoding="utf-8") as f:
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
    logs = logs[:40]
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
        if request.form.get("pin", "") == CODE_PIN:
            session["connecte"] = True
            return redirect("/")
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
            <p style="color:#94a3b8; font-size:14px;">Entrez votre code PIN (défaut : 1234)</p>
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

    servo = charger_etat_servo()
    angle = servo.get("angle", 0)
    # Le statut dépend uniquement de l'angle réel envoyé par l'ESP32
    if angle >= 45:
        statut_now = f"OUVERTE (Angle : {angle}°)"
        couleur = "#16a34a"
    else:
        statut_now = f"FERMÉE (Angle : {angle}°)"
        couleur = "#dc2626"

    info_commande = "<p style='color:#fbbf24; font-size:12px; text-align:center;'>⏳ Ordre d'ouverture envoyé, en attente de confirmation du servomoteur...</p>" if servo.get("ouverture_demandee") else ""

    visage_existe = os.path.exists(REF_FACE_PATH)
    if visage_existe:
        bloc_visage = f"""
        <p>Visage autorisé : <strong style="color:#4ade80;">Enregistré ✅</strong></p>
        <img src="/static/visage_autorise.jpg?t={int(datetime.now().timestamp())}" style="width:110px; height:110px; object-fit:cover; border-radius:50%; border:3px solid #10b981; display:block; margin:10px auto;">
        <form action="/supprimer-visage" method="post">
            <button class="btn-del" type="submit">🗑️ Supprimer le visage enregistré</button>
        </form>
        """
    else:
        # Retour au champ <input> natif direct comme dans ton tout premier code
        bloc_visage = """
        <p>Visage autorisé : <strong style="color:#fbbf24;">Non configuré ⚠️</strong></p>
        <form action="/enregistrer-visage" method="post" enctype="multipart/form-data">
            <input type="file" name="photo" accept="image/*" capture="user" required>
            <button class="btn-save" type="submit">📸 Enregistrer ce visage</button>
        </form>
        """

    logs = charger_logs()

    # 1) CARTE ALERTES INTRUSION (Tentatives bloquées uniquement + Photo)
    alertes = [l for l in logs if l.get("est_alerte")]
    if not alertes:
        alertes_html = "<p style='color:#94a3b8; font-size:14px;'>Aucune tentative bloquée.</p>"
    else:
        a_items = []
        for a in alertes:
            img_tag = f"<br><img src='{a['photo']}' style='width:100%; max-width:260px; border-radius:8px; margin-top:8px; border:2px solid #dc2626;'>" if a.get("photo") else ""
            a_items.append(f"""
            <div style="background:#0f172a; padding:12px; border-radius:10px; margin-bottom:10px; border-left:4px solid #dc2626;">
                <div style="font-size:12px; color:#94a3b8;">🕒 {
