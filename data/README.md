# Données

Le fichier source (~19 Mo) **n'est pas versionné** dans ce dépôt (voir `.gitignore`).

## Télécharger
- Page : https://www.data.gouv.fr/datasets/prix-des-carburants-en-france-flux-instantane-v2-amelioree
- Fichier : export **CSV** (séparateur `;`)
- Licence : Licence Ouverte 2.0 (producteur : DGCCRF)

Le projet utilise le relevé du **30/10/2026** (9 820 stations, 47 colonnes). Renommer le fichier `prix-carburants_20261030.csv` et le placer dans ce dossier.

Le flux est mis à jour en continu : un fichier téléchargé plus tard donnera d'autres chiffres.

## Colonnes principales
`id`, `latitude`, `longitude` (×100 000), `Code postal`, `Adresse`, `Ville`, `services` (JSON), `prix` (JSON), `rupture` (JSON), `Prix <carburant>` et `Prix <carburant> mis à jour le` (Gazole, SP95, E85, GPLc, E10, SP98), colonnes de rupture par carburant, `Automate 24-24 (oui/non)`, `Département`, `code_departement`, `Région`, `code_region`.
