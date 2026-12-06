"""Carte de France des stations à partir de la collecte quotidienne (MongoDB → Folium → HTML).

Même principe que la carte Vélib de la formation : on lit les documents dans MongoDB et on les
place sur une carte Folium. Une seule carte, qui se lit à trois niveaux :

1. la France : une bulle par région (nombre de stations, prix médian du jour) ;
2. une région : une bulle par département ;
3. un département : les stations, colorées par rapport aux autres stations du département,
   avec leur fiche au clic (prix, date de mise à jour, ruptures, Street View).

On passe d'un niveau à l'autre en cliquant sur une bulle ou avec la liste des départements.
On peut aussi chercher une commune ou un code postal : ses stations s'affichent, avec celles
situées à moins de 10 km.

    python scripts/carte_collecte.py                        # carte du dernier jour collecté
    python scripts/carte_collecte.py --departement 41       # s'ouvre déjà sur le Loir-et-Cher
    python scripts/carte_collecte.py --jour 2026-12-04      # rejouer un jour passé
    python scripts/carte_collecte.py --ouvrir               # ouvre la carte dans le navigateur

Pour que le fichier reste léger avec les 6 carburants, chaque station n'y est écrite qu'une fois,
sous forme compacte. Les bulles et les fiches sont construites dans la page, par JavaScript.

Règles d'affichage (les mêmes que dans le reste du projet) :
- un prix hors de 0,5 à 4 €/L est ignoré ;
- un prix qui n'a pas été mis à jour depuis plus de 30 jours est « périmé » : la station est
  affichée en blanc cerclé de gris et ce prix n'entre ni dans les médianes ni dans le classement ;
- la couleur range chaque station (ou chaque bulle) par rapport aux autres de la même vue,
  en 5 groupes de même taille : du bleu (les 20 % les moins chers) à l'orange (les 20 % les plus chers).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import webbrowser
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import CARBURANTS, FUSEAU, RACINE_PROJET

log = logging.getLogger("carburants.carte")

PARIS = ZoneInfo(FUSEAU)
BORNES = (0.5, 4.0)
JOURS_PERIME = 30

NOMS = {"gazole": "Gazole", "sp95": "SP95", "e85": "E85", "gplc": "GPLc", "e10": "E10",
        "sp98": "SP98"}

# Bleu (bon marché) → gris (prix médian) → orange (cher). Pas de vert / rouge : lisible par les
# daltoniens. Le texte de la légende porte le sens, la couleur ne fait que le répéter.
COULEURS_QUINTILES = ["#1f5fa8", "#7fa9d6", "#b8b8b8", "#f0a868", "#c4561c"]
COULEUR_PERIME = "#9e9e9e"


# ----------------------------------------------------------------------------- lecture MongoDB
def _en_utc(d: datetime | None) -> datetime | None:
    """pymongo rend des dates sans fuseau, qui sont en UTC."""
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def code_departement(valeur: str) -> str:
    """« 1 » → « 01 », « 2a » → « 2A », « 974 » reste « 974 »."""
    v = str(valeur).strip().upper()
    return v.zfill(2) if v.isdigit() and len(v) < 2 else v


def lire_jour(db, jour: date | None) -> date:
    """Le jour demandé, ou le dernier jour collecté."""
    if jour:
        return jour
    dernier = db.releves_quotidiens.find_one({}, {"date_releve": 1}, sort=[("date_releve", -1)])
    if not dernier:
        raise SystemExit("Aucun relevé dans MongoDB : lancer d'abord la collecte.")
    return _en_utc(dernier["date_releve"]).date()


def lire_donnees(db, jour: date) -> tuple[list[dict], list[dict]]:
    """Toutes les stations localisées, et les relevés de ce jour."""
    stations = list(db.stations.find({"latitude": {"$ne": None}, "longitude": {"$ne": None}}))
    debut = datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc)
    releves = list(db.releves_quotidiens.find({"date_releve": debut}))
    return stations, releves


def lire_journal(db, jour: date) -> dict | None:
    """La trace de la collecte de ce jour (heure de lancement, volumes)."""
    return db.journal_collectes.find_one({"jour": jour.isoformat(), "prix": {"$exists": True}},
                                         sort=[("lance_le", -1)])


# ----------------------------------------------------------------------------- préparation
def preparer(stations: list[dict], releves: list[dict], jour: date) -> list[dict]:
    """Une ligne par station présente dans la collecte du jour, avec ses prix nettoyés.
    La jointure station ↔ relevé est faite en Python, comme dans l'exemple Vélib."""
    par_id = {s["_id"]: s for s in stations}
    lignes = []
    for r in releves:
        s = par_id.get(r["station_id"])
        if s is None:
            continue
        prix = {}
        for c, p in (r.get("prix") or {}).items():
            valeur = p.get("valeur")
            if valeur is None or not BORNES[0] <= valeur <= BORNES[1]:
                continue
            maj = _en_utc(p.get("maj"))
            age = (jour - maj.astimezone(PARIS).date()).days if maj else None
            prix[c] = {"valeur": valeur, "maj": maj, "age_jours": age,
                       "perime": age is None or age > JOURS_PERIME}
        ruptures = {c: {"type": x.get("type"), "debut": _en_utc(x.get("debut"))}
                    for c, x in (r.get("ruptures") or {}).items()}
        lignes.append({**s, "prix": prix, "ruptures": ruptures})
    return lignes


def _date_paris(d: datetime | None, avec_heure: bool = True) -> str:
    if d is None:
        return ""
    return d.astimezone(PARIS).strftime("%d/%m/%y %H:%M" if avec_heure else "%d/%m/%y")


def compacter(lignes: list[dict]) -> tuple[list, dict]:
    """Stations → listes courtes (le fichier HTML reste léger), et dictionnaire des départements.

    Une station : [lat, lon, adresse, ville, cp, code_departement, options, prix, ruptures]
      options  : 1 = autoroute, 2 = automate 24 h/24 (additionnés)
      prix     : {carburant: [valeur, "date de mise à jour", âge en jours, périmé 0/1]}
      ruptures : {carburant: ["temporaire" | "definitive", "date de début"]}
    Un département : {code: [nom, région]}
    """
    stations, departements = [], {}
    for l in lignes:
        dep = l.get("code_departement")
        if not dep:
            continue
        dep = code_departement(dep)
        departements.setdefault(dep, [l.get("departement") or dep, l.get("region") or "Autre"])
        options = (1 if l.get("type_route") == "A" else 0) + (2 if l.get("automate_24_24") else 0)
        prix = {c: [round(p["valeur"], 3), _date_paris(p["maj"]), p["age_jours"], int(p["perime"])]
                for c, p in l["prix"].items()}
        ruptures = {c: [x["type"], _date_paris(x["debut"], False)]
                    for c, x in l["ruptures"].items() if c not in l["prix"]}
        stations.append([round(l["latitude"], 5), round(l["longitude"], 5), l.get("adresse") or "",
                         l.get("ville") or "", l.get("cp") or "", dep, options, prix, ruptures])
    return stations, departements


# ----------------------------------------------------------------------------- page
CSS = """
<style>
.panneau{position:fixed;top:12px;left:12px;z-index:1000;background:#fff;padding:12px 14px;
  border-radius:8px;box-shadow:0 1px 6px rgba(0,0,0,.25);font-family:Arial,sans-serif;width:330px;
  color:#2b2b2b;font-size:12px}
.panneau h3{margin:0 0 2px;font-size:16px;color:#1e3a5f}
.panneau .sous{color:#666;margin:0 0 10px}
.panneau .ligne{display:flex;align-items:center;gap:8px;margin-bottom:6px}
.panneau .ligne label{width:82px;font-weight:600}
.panneau select,.panneau input{flex:1;padding:4px;font-size:12px;min-width:0}
.panneau button{padding:4px 8px;font-size:12px;cursor:pointer}
.panneau .fil{margin:8px 0 6px;padding-top:8px;border-top:1px solid #e5e5e5}
.panneau .fil a{color:#2563eb;cursor:pointer;text-decoration:underline}
.panneau .resume{color:#444;line-height:1.5}
.legende{position:fixed;bottom:56px;left:12px;z-index:1000;background:#fff;padding:8px 12px;
  border-radius:8px;box-shadow:0 1px 6px rgba(0,0,0,.25);font-family:Arial,sans-serif;
  font-size:12px;color:#333}
.legende i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;
  vertical-align:middle;box-shadow:0 0 0 1px #888}
.legende .titre{font-weight:600;margin-bottom:4px}
.bulle{border-radius:50%;display:flex;flex-direction:column;align-items:center;justify-content:center;
  color:#fff;font-family:Arial,sans-serif;font-weight:bold;font-size:12px;line-height:1.15;
  border:2px solid #fff;box-shadow:0 0 0 1px rgba(0,0,0,.35),0 1px 4px rgba(0,0,0,.3);cursor:pointer;
  text-align:center}
.bulle small{font-weight:normal;font-size:10px}
.pompe{box-sizing:border-box;border-radius:6px;border:1.5px solid #fff;display:flex;align-items:center;
  justify-content:center;box-shadow:0 1px 3px rgba(0,0,0,.45);cursor:pointer}
.pompe svg{width:72%;height:72%}
.pompe.avant{border:2.5px solid #1e3a5f;box-shadow:0 0 0 2px #fff,0 1px 4px rgba(0,0,0,.5)}
.pompe.perimee{border:1.5px solid #9e9e9e}
.bulle.clair{color:#1e1e1e}
.pop{font-family:Arial,sans-serif;font-size:12px;color:#2b2b2b;width:270px}
.pop h4{margin:0 0 2px;font-size:14px;color:#1e3a5f}
.pop .lieu{color:#555;margin-bottom:8px}
.pop table{width:100%;border-collapse:collapse;margin-bottom:6px}
.pop th{text-align:left;background:#eef2f7;padding:3px 4px;font-weight:600}
.pop td{padding:3px 4px;border-bottom:1px solid #e5e5e5}
.pop tr.choisi td{background:#fff7e0}
.pop tr.rupture td{color:#888;font-style:italic}
.pop .perime{color:#a15c00;font-size:11px}
.pop .collecte{color:#777;font-size:11px;margin-bottom:6px}
.pop a.sv{display:block;background:#2563eb;color:#fff;text-align:center;text-decoration:none;
  padding:6px;border-radius:5px;font-weight:bold}
</style>
"""

HTML = """
<div class="panneau">
  <h3>Collecte automatique du __JOUR__</h3>
  <p class="sous">__SOUS_TITRE__</p>
  <div class="ligne"><label for="choix-carburant">Carburant</label><select id="choix-carburant"></select></div>
  <div class="ligne"><label for="choix-dep">Département</label><select id="choix-dep"></select></div>
  <form class="ligne" id="form-commune" autocomplete="off">
    <label for="choix-commune">Commune / CP</label>
    <input id="choix-commune" list="liste-communes" placeholder="ex. Blois ou 41230">
    <button type="submit">OK</button>
  </form>
  <datalist id="liste-communes"></datalist>
  <div class="fil" id="fil"></div>
  <div class="resume" id="resume"></div>
</div>
<div class="legende" id="legende"></div>
"""

# Le code de la page. Il attend que Folium ait créé la carte (événement « load »).
JS = r"""
window.addEventListener("load", function () {
  const map = __CARTE__;
  const D = __DONNEES__;
  const COULEURS = D.couleurs, PERIME = D.couleur_perime;
  const LAT = 0, LON = 1, ADR = 2, VILLE = 3, CP = 4, DEP = 5, OPT = 6, PRIX = 7, RUPT = 8;

  let carburant = D.carburants[0][0];
  let vue = {niveau: "france"};                       // france | region | departement
  const calque = L.layerGroup().addTo(map);
  L.control.zoom({position: "bottomright"}).addTo(map);

  // ------------------------------------------------------------------ petits outils
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g,
      c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const euro = v => v == null ? "–" : v.toFixed(3).replace(".", ",") + " €";
  const entier = n => n.toLocaleString("fr-FR");
  const nomCarburant = c => D.carburants.find(x => x[0] === c)[1];
  const regionDe = dep => (D.departements[dep] || ["", "Autre"])[1];
  function mediane(v) {
    if (!v.length) return null;
    const s = [...v].sort((a, b) => a - b), m = Math.floor(s.length / 2);
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  }
  function seuils(v) {                                 // 4 seuils → 5 groupes de même taille
    const s = [...v].sort((a, b) => a - b);
    return s.length ? [1, 2, 3, 4].map(k => s[Math.min(s.length - 1, Math.floor(s.length * k / 5))]) : [];
  }
  const classe = (v, sl) => sl.filter(x => v > x).length;
  // « Saint-Aignan » et « saint aignan » doivent se retrouver : sans accents, ni tirets, ni majuscules
  const normaliser = t => String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "")
      .toLowerCase().replace(/[-']/g, " ").replace(/\s+/g, " ").trim();
  function distanceKm(a, b) {                          // formule de haversine
    const r = Math.PI / 180, dLat = (b[LAT] - a[LAT]) * r, dLon = (b[LON] - a[LON]) * r;
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[LAT] * r) * Math.cos(b[LAT] * r) * Math.sin(dLon / 2) ** 2;
    return 12742 * Math.asin(Math.sqrt(h));
  }
  const RAYON_KM = 10;
  const prixFrais = s => { const p = s[PRIX][carburant]; return p && !p[3] ? p[0] : null; };
  function cadrer(liste) {
    if (liste.length) map.fitBounds(L.latLngBounds(liste.map(s => [s[LAT], s[LON]])).pad(0.08));
  }

  // ------------------------------------------------------------------ bulles (régions, départements)
  function bulles(groupes, auClic) {
    // groupes : [{cle, nom, stations}] → une bulle par groupe, au centre de ses stations
    const infos = groupes.map(g => {
      const prix = g.stations.map(prixFrais).filter(v => v != null);
      return {...g, n: prix.length, med: mediane(prix),
              lat: g.stations.reduce((a, s) => a + s[LAT], 0) / g.stations.length,
              lon: g.stations.reduce((a, s) => a + s[LON], 0) / g.stations.length};
    }).filter(g => g.n > 0);
    const sl = seuils(infos.map(g => g.med));
    const nmax = Math.max(...infos.map(g => g.n), 1);
    infos.forEach(g => {
      const k = classe(g.med, sl), d = Math.round(40 + 34 * Math.sqrt(g.n / nmax));
      const icone = L.divIcon({className: "", iconSize: [d, d], iconAnchor: [d / 2, d / 2],
        html: `<div class="bulle${k === 2 ? " clair" : ""}" style="width:${d}px;height:${d}px;` +
              `background:${COULEURS[k]}">${entier(g.n)}<small>${euro(g.med)}</small></div>`});
      L.marker([g.lat, g.lon], {icon: icone, title: g.nom})
        .bindTooltip(`${esc(g.nom)} : ${entier(g.n)} stations à jour, médiane ${euro(g.med)}`)
        .on("click", () => auClic(g.cle)).addTo(calque);
    });
    return infos;
  }

  // ------------------------------------------------------------------ fiche d'une station
  function fiche(s) {
    const badges = [];
    if (s[OPT] & 1) badges.push("Autoroute");
    if (s[OPT] & 2) badges.push("Automate 24 h/24");
    let lignes = "";
    D.carburants.forEach(([c, nom]) => {
      const p = s[PRIX][c], r = s[RUPT][c], choisi = c === carburant ? " class=\"choisi\"" : "";
      if (p) {
        const note = p[3] ? ` <span class="perime">périmé (${p[2] == null ? "?" : p[2]} j)</span>` : "";
        lignes += `<tr${choisi}><td>${nom}</td><td><b>${euro(p[0])}</b></td><td>${esc(p[1])}${note}</td></tr>`;
      } else if (r) {
        const type = r[0] === "definitive" ? "définitive" : esc(r[0]);
        lignes += `<tr class="rupture"><td>${nom}</td><td colspan="2">rupture ${type}` +
                  `${r[1] ? " depuis le " + esc(r[1]) : ""}</td></tr>`;
      }
    });
    const sv = `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${s[LAT]},${s[LON]}`;
    return `<div class="pop"><h4>${esc(s[ADR] || "Adresse inconnue")}</h4>` +
      `<div class="lieu">${esc(s[CP])} ${esc(s[VILLE])}${badges.length ? " · " + badges.join(" · ") : ""}</div>` +
      `<table><tr><th>Carburant</th><th>Prix</th><th>Mis à jour</th></tr>${lignes}</table>` +
      `<div class="collecte">Collecte du ${esc(D.jour)}</div>` +
      `<a class="sv" href="${esc(sv)}" target="_blank" rel="noopener noreferrer">Ouvrir Street View</a></div>`;
  }

  // ------------------------------------------------------------------ les trois niveaux
  function afficherFrance(cadre) {
    vue = {niveau: "france"};
    document.getElementById("choix-commune").value = "";
    calque.clearLayers();
    const regions = {};
    D.stations.forEach(s => (regions[regionDe(s[DEP])] = regions[regionDe(s[DEP])] || []).push(s));
    const infos = bulles(Object.entries(regions).map(([r, st]) => ({cle: r, nom: r, stations: st})),
                         afficherRegion);
    if (cadre) cadrer(D.stations);
    fil([]);
    resume("France entière", D.stations, `${infos.length} régions. Cliquez sur une bulle pour voir ses départements.`);
    legende("Prix médian de la région, comparé aux autres régions");
    document.getElementById("choix-dep").value = "";
  }

  function afficherRegion(region) {
    vue = {niveau: "region", region};
    document.getElementById("choix-commune").value = "";
    calque.clearLayers();
    const deps = {};
    D.stations.filter(s => regionDe(s[DEP]) === region)
      .forEach(s => (deps[s[DEP]] = deps[s[DEP]] || []).push(s));
    const groupes = Object.entries(deps).map(([d, st]) => ({cle: d, nom: `${D.departements[d][0]} (${d})`, stations: st}));
    bulles(groupes, afficherDepartement);
    cadrer(groupes.flatMap(g => g.stations));
    fil([[region, null]]);
    resume(region, groupes.flatMap(g => g.stations), `${groupes.length} départements. Cliquez sur une bulle pour voir ses stations.`);
    legende("Prix médian du département, comparé aux autres départements de la région");
    document.getElementById("choix-dep").value = "";
  }

  function afficherDepartement(dep) {
    vue = {niveau: "departement", dep};
    document.getElementById("choix-commune").value = "";
    calque.clearLayers();
    const st = D.stations.filter(s => s[DEP] === dep);
    const sl = seuils(st.map(prixFrais).filter(v => v != null));
    st.forEach(s => pointStation(s, sl, false));
    cadrer(st);
    const region = regionDe(dep);
    fil([[region, () => afficherRegion(region)], [`${D.departements[dep][0]} (${dep})`, null]]);
    resume(`${D.departements[dep][0]} (${dep})`, st, "Cliquez sur une station pour voir sa fiche.");
    legende("Prix de la station, comparé aux autres stations du département", true);
    document.getElementById("choix-dep").value = dep;
  }

  // Icône de pompe à essence (dessin SVG), dans une pastille à la couleur du barème
  const POMPE = (trait) => `<svg viewBox="0 0 24 24" aria-hidden="true">` +
    `<rect x="4.5" y="3.5" width="9" height="16" rx="1.6" fill="${trait}"/>` +
    `<rect x="6.5" y="5.5" width="5" height="4" rx="0.6" fill="currentColor"/>` +
    `<rect x="3.5" y="19" width="11" height="2" rx="0.8" fill="${trait}"/>` +
    `<path d="M13.5 9h2a1.5 1.5 0 0 1 1.5 1.5v5a1.4 1.4 0 0 0 2.8 0V8.5l-2.3-2.3" fill="none" ` +
    `stroke="${trait}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

  function pointStation(s, sl, mis_en_avant) {
    const p = s[PRIX][carburant];
    if (!p) return;                                    // la station ne vend pas ce carburant
    const frais = !p[3];
    const fond = frais ? COULEURS[classe(p[0], sl)] : "#ffffff";
    const trait = frais ? (fond === COULEURS[2] ? "#2b2b2b" : "#ffffff") : PERIME;
    const d = mis_en_avant ? 30 : 24;
    const icone = L.divIcon({className: "", iconSize: [d, d], iconAnchor: [d / 2, d / 2], popupAnchor: [0, -d / 2],
      html: `<div class="pompe${mis_en_avant ? " avant" : ""}${frais ? "" : " perimee"}" ` +
            `style="width:${d}px;height:${d}px;background:${fond};color:${fond}">${POMPE(trait)}</div>`});
    L.marker([s[LAT], s[LON]], {icon: icone, zIndexOffset: mis_en_avant ? 1000 : 0, riseOnHover: true})
      .bindTooltip(`${nomCarburant(carburant)} ${euro(p[0])} · ${esc(s[VILLE])}`, {offset: [0, -d / 2], direction: "top"})
      .bindPopup(() => fiche(s), {maxWidth: 300})
      .addTo(calque);
  }

  function chercherCommune(requete) {
    const q = requete.trim();
    const choix = q.match(/^(\d{5}) · (.+)$/);         // une suggestion de la liste : « 41230 · Mur-de-Sologne »
    if (choix) return D.stations.filter(s => s[CP] === choix[1] && normaliser(s[VILLE]) === normaliser(choix[2]));
    if (/^\d{2,5}$/.test(q)) return D.stations.filter(s => String(s[CP]).startsWith(q));
    const n = normaliser(q);
    if (!n) return [];
    const exactes = D.stations.filter(s => normaliser(s[VILLE]) === n);
    return exactes.length ? exactes : D.stations.filter(s => normaliser(s[VILLE]).includes(n));
  }

  function afficherCommune(requete) {
    const trouvees = chercherCommune(requete);
    if (!trouvees.length) {
      document.getElementById("resume").innerHTML =
        `<b>Aucune station trouvée pour « ${esc(requete)} ».</b><br><i style="color:#777">Essayez un nom de commune ou un code postal.</i>`;
      return;
    }
    vue = {niveau: "commune", requete};
    calque.clearLayers();
    const ids = new Set(trouvees);
    const autour = D.stations.filter(s => !ids.has(s) && trouvees.some(t => distanceKm(s, t) <= RAYON_KM));
    const affichees = trouvees.concat(autour);
    const sl = seuils(affichees.map(prixFrais).filter(v => v != null));
    autour.forEach(s => pointStation(s, sl, false));
    trouvees.forEach(s => pointStation(s, sl, true));  // dessinées en dernier : au-dessus
    cadrer(affichees);
    const villes = [...new Set(trouvees.map(s => s[VILLE]))];
    const nom = villes.length === 1 ? villes[0] : `${villes.length} communes (« ${requete} »)`;
    const dep = trouvees[0][DEP], region = regionDe(dep);
    fil([[region, () => afficherRegion(region)], [`${D.departements[dep][0]} (${dep})`, () => afficherDepartement(dep)], [nom, null]]);
    resume(`${nom} et ${RAYON_KM} km autour`, affichees,
           `${trouvees.length} station(s) dans la commune (plus grandes, bordées de bleu foncé), ${autour.length} à moins de ${RAYON_KM} km.`);
    legende(`Prix de la station, comparé aux autres stations affichées`, true);
    document.getElementById("choix-dep").value = "";
  }

  function rafraichir() {
    if (vue.niveau === "region") afficherRegion(vue.region);
    else if (vue.niveau === "departement") afficherDepartement(vue.dep);
    else if (vue.niveau === "commune") afficherCommune(vue.requete);
    else afficherFrance(false);
  }

  // ------------------------------------------------------------------ panneau
  function fil(etapes) {
    const el = document.getElementById("fil");
    el.innerHTML = "";
    const lien = (texte, action) => {
      if (!action) { const b = document.createElement("b"); b.textContent = texte; return b; }
      const a = document.createElement("a"); a.textContent = texte; a.onclick = action; return a;
    };
    el.appendChild(lien("France", etapes.length ? () => afficherFrance(true) : null));
    etapes.forEach(([texte, action]) => { el.appendChild(document.createTextNode(" › ")); el.appendChild(lien(texte, action)); });
  }

  function resume(zone, st, aide) {
    const prix = st.map(prixFrais).filter(v => v != null);
    const perimes = st.filter(s => s[PRIX][carburant] && s[PRIX][carburant][3]).length;
    const med = mediane(prix), q = seuils(prix);
    let html = `<b>${esc(zone)}</b> · ${nomCarburant(carburant)}<br>`;
    if (prix.length) {
      html += `${entier(prix.length)} stations à jour · médiane <b>${euro(med)}</b><br>` +
              `de ${euro(Math.min(...prix))} à ${euro(Math.max(...prix))}`;
      if (prix.length >= 5) {
        const plein = ((q[3] - q[0]) * 50).toFixed(2).replace(".", ",");
        html += `<br>Plein de 50 L : ${plein} € d'écart entre stations bon marché et chères`;
      }
    } else {
      html += "Aucun prix à jour pour ce carburant.";
    }
    if (perimes) html += `<br><span style="color:#a15c00">${entier(perimes)} prix périmés écartés</span>`;
    document.getElementById("resume").innerHTML = html + `<br><i style="color:#777">${aide}</i>`;
  }

  function legende(titre, avecPerime) {
    const libelles = ["20 % les moins chers", "", "autour de la médiane", "", "20 % les plus chers"];
    let html = `<div class="titre">${titre}</div>`;
    COULEURS.forEach((c, i) => { html += `<div><i style="background:${c}"></i>${libelles[i]}</div>`; });
    if (avecPerime) html += `<div><i style="background:#fff;box-shadow:0 0 0 1px ${PERIME}"></i>prix périmé (plus de 30 jours)</div>`;
    document.getElementById("legende").innerHTML = html;
  }

  // listes déroulantes
  const choixC = document.getElementById("choix-carburant");
  D.carburants.forEach(([c, nom]) => choixC.add(new Option(nom, c)));
  choixC.onchange = () => { carburant = choixC.value; rafraichir(); };

  const choixD = document.getElementById("choix-dep");
  choixD.add(new Option("France entière", ""));
  const parRegion = {};
  Object.entries(D.departements).forEach(([code, [nom, region]]) => (parRegion[region] = parRegion[region] || []).push([code, nom]));
  Object.keys(parRegion).sort((a, b) => a.localeCompare(b, "fr")).forEach(region => {
    const g = document.createElement("optgroup");
    g.label = region;
    parRegion[region].sort((a, b) => a[0].localeCompare(b[0])).forEach(([code, nom]) => g.appendChild(new Option(`${code} · ${nom}`, code)));
    choixD.appendChild(g);
  });
  choixD.onchange = () => choixD.value ? afficherDepartement(choixD.value) : afficherFrance(true);

  const communes = new Map();
  D.stations.forEach(s => { if (s[CP] && s[VILLE]) communes.set(`${s[CP]} · ${s[VILLE]}`, true); });
  // Suggestions : rien tant qu'on n'a pas tapé 2 caractères, puis les 12 communes qui correspondent.
  const liste = document.getElementById("liste-communes");
  const toutes = [...communes.keys()].sort().map(t => [t, normaliser(t)]);
  const champ = document.getElementById("choix-commune");
  champ.addEventListener("input", () => {
    const q = normaliser(champ.value);
    liste.innerHTML = "";
    if (q.length < 2 || communes.has(champ.value)) return;
    toutes.filter(([, n]) => n.includes(q)).slice(0, 12).forEach(([t]) => {
      const o = document.createElement("option"); o.value = t; liste.appendChild(o);
    });
  });
  document.getElementById("form-commune").onsubmit = e => {
    e.preventDefault();
    if (champ.value.trim()) afficherCommune(champ.value);
  };
  champ.addEventListener("change", () => { if (communes.has(champ.value)) afficherCommune(champ.value); });

  // départ
  if (D.departement_initial && D.departements[D.departement_initial]) afficherDepartement(D.departement_initial);
  else afficherFrance(true);
});
"""


def _entier(n: int) -> str:
    """9832 → « 9 832 » (espace fine insécable, comme en français)."""
    return f"{n:,}".replace(",", " ")


def construire_carte(lignes: list[dict], jour: date, journal: dict | None,
                     departement_initial: str | None):
    import folium

    stations, departements = compacter(lignes)
    n_prix = sum(len(s[7]) for s in stations)
    lance = _date_paris(_en_utc(journal.get("lance_le"))) if journal else ""
    donnees = {
        "jour": jour.strftime("%d/%m/%Y"),
        "carburants": [[c, NOMS[c]] for c in CARBURANTS],
        "couleurs": COULEURS_QUINTILES,
        "couleur_perime": COULEUR_PERIME,
        "departements": departements,
        "departement_initial": departement_initial,
        "stations": stations,
    }
    texte_donnees = json.dumps(donnees, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    m = folium.Map(location=[46.6, 2.4], zoom_start=6, tiles=None, zoom_control=False,
                   prefer_canvas=True, control_scale=True)
    # Fonds Esri : ils s'affichent aussi quand la carte est ouverte comme fichier local.
    # (Les serveurs d'OpenStreetMap refusent ces demandes : « Access blocked », erreur 403.)
    folium.TileLayer("Esri.WorldGrayCanvas", name="Plan clair (Esri)").add_to(m)
    folium.TileLayer("Esri.WorldStreetMap", name="Plan routier (Esri)", show=False).add_to(m)
    folium.TileLayer("Esri.WorldImagery", name="Satellite (Esri)", show=False).add_to(m)
    folium.LayerControl(position="topright").add_to(m)

    sous_titre = (f"{_entier(len(stations))} stations · {_entier(n_prix)} prix"
                  + (f" · collecte lancée le {lance}" if lance else "")
                  + " · source : flux instantané, data.economie.gouv.fr")
    racine = m.get_root()
    racine.header.add_child(folium.Element(CSS))
    racine.html.add_child(folium.Element(
        HTML.replace("__JOUR__", jour.strftime("%d/%m/%Y")).replace("__SOUS_TITRE__", sous_titre)))
    racine.script.add_child(folium.Element(
        JS.replace("__CARTE__", m.get_name()).replace("__DONNEES__", texte_donnees)))
    return m, len(stations), n_prix


# ----------------------------------------------------------------------------- programme
def parser_arguments(argv=None):
    p = argparse.ArgumentParser(description="Carte de France des stations, à partir de la collecte du jour")
    p.add_argument("--departement", nargs="*", default=[], metavar="CODE",
                   help="département sur lequel la carte s'ouvre (ex. 41) ; sinon, la France")
    p.add_argument("--france", action="store_true",
                   help="ouvre la carte sur la France entière, même si --departement est donné")
    p.add_argument("--jour", type=date.fromisoformat, help="AAAA-MM-JJ (défaut : dernier jour collecté)")
    p.add_argument("--sortie", type=Path, default=RACINE_PROJET / "cartes", help="dossier du fichier HTML")
    p.add_argument("--ouvrir", action="store_true", help="ouvre la carte dans le navigateur")
    return p.parse_args(argv)


def main(argv=None) -> int:
    from . import db as base

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                        datefmt="%H:%M:%S")
    args = parser_arguments(argv)
    # La carte couvre toujours la France ; --departement choisit seulement la vue de départ.
    dep_initial = code_departement(args.departement[0]) if args.departement and not args.france else None

    db = base.connexion()                      # connexion MongoDB Atlas : voir db.py et le fichier .env
    jour = lire_jour(db, args.jour)
    journal = lire_journal(db, jour)
    stations, releves = lire_donnees(db, jour)
    lignes = preparer(stations, releves, jour)
    if not lignes:
        log.error("Aucune station collectée le %s : carte non construite.", jour)
        return 1

    carte, n_stations, n_prix = construire_carte(lignes, jour, journal, dep_initial)
    args.sortie.mkdir(parents=True, exist_ok=True)
    fichier = args.sortie / "carte_france.html"
    carte.save(str(fichier))
    log.info("Carte du %s : %d stations, %d prix, %.1f Mo → %s", jour, n_stations, n_prix,
             fichier.stat().st_size / 1e6, fichier)

    if args.ouvrir:
        webbrowser.open(fichier.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
