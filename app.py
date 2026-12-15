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
                <div style="font-size:12px; color:#94a3b8;">🕒 {a['date_heure']}</div>
                <div style="font-weight:bold; color:#f87171; margin:4px 0;">{a['statut']}</div>
                <div style="font-size:13px; color:#cbd5e1;">Source : <strong>{a['methode']}</strong></div>
                {img_tag}
            </div>
            """)
        alertes_html = "".join(a_items)

    # 2) CARTE JOURNAL HISTORIQUE (Tout l'historique sans images)
    if not logs:
        historique_html = "<p style='color:#94a3b8; font-size:14px;'>Aucun événement enregistré.</p>"
    else:
        h_items = []
        for l in logs:
            col_b = "#dc2626" if l.get("est_alerte") else ("#3b82f6" if "Visage autorisé" in l["statut"] else "#16a34a")
            h_items.append(f"""
            <div style="background:#0f172a; padding:10px 12px; border-radius:8px; margin-bottom:8px; border-left:4px solid {col_b};">
                <div style="font-size:11px; color:#94a3b8;">🕒 {l['date_heure']}</div>
                <div style="font-size:14px; font-weight:bold;">{l['statut']}</div>
                <div style="font-size:12px; color:#cbd5e1;">Détail : {l['methode']}</div>
            </div>
            """)
        historique_html = "".join(h_items)
