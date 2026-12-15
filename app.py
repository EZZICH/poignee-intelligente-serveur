from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import HTMLResponse, PlainTextResponse
import cv2
import numpy as np
from datetime import datetime
import os

app = FastAPI()

# Dossier temporaire pour le visage de référence
REF_FACE_PATH = "visage_autorise.jpg"

# Mémoire en direct de la porte
etat_porte = {
    "statut": "FERMÉE",
    "ouverture_demandee": False,
    "logs": []
}

face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

def ajouter_log(message):
    heure = datetime.now().strftime("%H:%M:%S")
    etat_porte["logs"].insert(0, f"[{heure}] {message}")
    etat_porte["logs"] = etat_porte["logs"][:15]  # Garde les 15 derniers événements

def comparer_visages(img_bytes):
    if not os.path.exists(REF_FACE_PATH):
        return False, "Aucun visage enregistré dans l'application"

    # Lecture image envoyée par ESP32
    nparr = np.frombuffer(img_bytes, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        return False, "Image illisible"

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(gray, 1.2, 5)
    if len(faces) == 0:
        return False, "Aucun visage détecté devant la caméra"

    # Découpe du visage détecté
    (x, y, w, h) = faces[0]
    visage_test = cv2.resize(gray[y:y+h, x:x+w], (100, 100))
    visage_test = cv2.equalizeHist(visage_test)

    # Chargement du visage autorisé
    ref_img = cv2.imread(REF_FACE_PATH, cv2.IMREAD_GRAYSCALE)
    ref_faces = face_cascade.detectMultiScale(ref_img, 1.2, 5)
    if len(ref_faces) > 0:
        (rx, ry, rw, rh) = ref_faces[0]
        ref_crop = cv2.resize(ref_img[ry:ry+rh, rx:rx+rw], (100, 100))
    else:
        ref_crop = cv2.resize(ref_img, (100, 100))
    ref_crop = cv2.equalizeHist(ref_crop)

    # Comparaison par corrélation d'histogramme + structure
    score = cv2.matchTemplate(visage_test, ref_crop, cv2.TM_CCOEFF_NORMED)[0][0]
    return (score > 0.45), f"Score ressemblance : {score:.2f}"

# --- 1. INTERFACE APPLICATION TÉLÉPHONE ---
@app.get("/", response_class=HTMLResponse)
def interface_mobile():
    visage_ok = "Enregistré ✅" if os.path.exists(REF_FACE_PATH) else "Non configuré ⚠️"
    logs_html = "".join([f"<li>{l}</li>" for l in etat_porte["logs"]]) or "<li>Aucune activité</li>"
    couleur = "#16a34a" if etat_porte["statut"] == "OUVERTE" else "#dc2626"

    return f"""
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>MaPoignée Intelligente</title>
        <style>
            body {{ font-family: Arial, sans-serif; background: #0f172a; color: white; margin: 0; padding: 20px; }}
            .card {{ background: #1e293b; border-radius: 14px; padding: 18px; margin-bottom: 16px; }}
            h1 {{ font-size: 22px; margin-top: 0; }}
            .badge {{ display: inline-block; padding: 8px 14px; border-radius: 20px; background: {couleur}; font-weight: bold; }}
            button {{ width: 100%; padding: 14px; border: none; border-radius: 10px; font-size: 16px; font-weight: bold; cursor: pointer; margin-top: 10px; }}
            .btn-open {{ background: #2563eb; color: white; }}
            .btn-save {{ background: #10b981; color: white; }}
            input[type=file] {{ width: 100%; margin-top: 10px; }}
            ul {{ padding-left: 18px; font-size: 14px; color: #cbd5e1; }}
        </style>
    </head>
    <body>
        <div class="card">
            <h1>🚪 MaPoignée Connectée</h1>
            <p>Statut actuel : <span class="badge">{etat_porte["statut"]}</span></p>
            <p>Visage autorisé : <strong>{visage_ok}</strong></p>
            <form action="/ouvrir-distance" method="post">
                <button class="btn-open" type="submit">🔓 Ouvrir la porte à distance</button>
            </form>
        </div>

        <div class="card">
            <h3>📸 Ajouter un visage autorisé</h3>
            <form action="/enregistrer-visage" method="post" enctype="multipart/form-data">
                <input type="file" name="photo" accept="image/*" capture="user" required>
                <button class="btn-save" type="submit">Enregistrer ce visage</button>
            </form>
        </div>

        <div class="card">
            <h3>📋 Journal des tentatives</h3>
            <ul>{logs_html}</ul>
        </div>
    </body>
    </html>
    """

@app.post("/enregistrer-visage")
async def enregistrer_visage(photo: UploadFile = File(...)):
    contenu = await photo.read()
    with open(REF_FACE_PATH, "wb") as f:
        f.write(contenu)
    ajouter_log("Nouveau visage autorisé enregistré depuis le téléphone")
    return HTMLResponse('<meta http-equiv="refresh" content="0; url=/" />')

@app.post("/ouvrir-distance")
def ouvrir_distance():
    etat_porte["statut"] = "OUVERTE"
    etat_porte["ouverture_demandee"] = True
    ajouter_log("Ouverture déclenchée à distance via l'application")
    return HTMLResponse('<meta http-equiv="refresh" content="0; url=/" />')

# --- 2. ROUTES POUR L'ESP32-CAM ---
@app.post("/verifier-visage", response_class=PlainTextResponse)
async def verifier_visage(file: UploadFile = File(...)):
    img_bytes = await file.read()
    reconnu, detail = comparer_visages(img_bytes)
    if reconnu:
        etat_porte["statut"] = "OUVERTE"
        ajouter_log(f"Accès AUTORISÉ par visage ({detail})")
        return "OK"
    else:
        etat_porte["statut"] = "FERMÉE"
        ajouter_log(f"Accès REFUSÉ ({detail})")
        return "REFUSE"

@app.get("/commande-porte", response_class=PlainTextResponse)
def commande_porte():
    if etat_porte["ouverture_demandee"]:
        etat_porte["ouverture_demandee"] = False
        return "OUVRIR"
    return "RIEN"
