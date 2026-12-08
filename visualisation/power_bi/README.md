# Tableau de bord Power BI

**Source** : l'entrepôt MySQL `carburants_dw` (connecteur MySQL, mode Importer), actualisé après
`python mysql_entrepot/charger_mysql.py`. **Mesures** : `mesures.dax`.

## Préparer le modèle

1. **Renommer les tables** sans le préfixe `carburants_dw ` (volet Données, double-clic sur le nom) : les mesures utilisent les noms courts.
2. **Vérifier les 14 relations** (Accueil > Gérer les relations), plusieurs à un, filtre dans un seul sens.
3. **Marquer `dim_date` comme table de dates** (colonne `jour`).
4. **Masquer les clés techniques** dans les faits (`date_id`, `carburant_id`, `code_pays`…) : clic droit > Masquer dans la vue rapport. On filtre toujours par les dimensions.
5. **Colonnes calculées** : `dim_date[Jours avant dernier]` et `dim_departement[Lieu]` (catégorie de données : *État ou province*).
6. **Table `_Mesures`** (Accueil > Entrer des données) pour ranger toutes les mesures.
7. **Format** : les mesures en €/L avec 3 décimales, les écarts en centimes avec 1 décimale, les parts en pourcentage.

Toutes les mesures de prix sont des moyennes : **chaque page filtre un seul carburant** (segment sur `dim_carburant[libelle]`, sélection unique).

## Les pages

| Page | Public | Filtres | Éléments visuels |
| --- | --- | --- | --- |
| **1. La France aujourd'hui** | Tous | Carburant ; `Jours avant dernier` = 0 pour la carte | Cartes : prix national du jour, variation sur 7 jours, stations suivies, surcoût autoroute. Courbe du prix médian national (12 derniers mois). Carte remplie des départements colorée par l'écart au national. Barres : régions. |
| **2. La France face à l'Europe** | Décideur, particulier | Carburant ; semaine (`dim_date[jour]`, défaut : dernière semaine) | Barres empilées par pays : Prix HT, Accises, TVA (France mise en avant). Tableau voisins : TTC, HT, part des taxes, rangs, écarts avec la France. Courbes France : Prix TTC, Prix HT, Brent par `lundi_semaine` depuis 2019. |
| **3. Les baisses de taxes de 2026** | Décideur public | Carburant ; année 2026 | Matrice pays × mois : baisse des accises (mise en forme conditionnelle). Courbes : écart HT avec les témoins pour l'Espagne, l'Allemagne, l'Italie. Texte : part répercutée (résultats du notebook 04). |
| **4. Le transporteur** | Transporteur | Gazole ; dernière semaine | Barres groupées par pays : prix particulier et prix transporteur. Tableau : remboursement, rang particulier, rang transporteur, coût annuel, écart avec la France. |
| **5. Qualité des données** | Jury | — | Courbes : Bulletin UE France et médiane de nos stations (lundis). Barres : écart Bulletin − stations. Tableau `journal_chargement`. Carte : nombre de stations suivies. |

## Couleurs (les mêmes que le notebook 04)

| Rôle | Couleur |
| --- | --- |
| Produit hors taxes, France | `#257de0` (bleu) |
| Accises, voisins | `#f47230` (orange) |
| TVA, Brent | `#00b894` (vert d'eau) |
| Autres pays, particulier | `#c2c2c2` (gris) |
| Écart négatif / positif (cartes) | dégradé divergent bleu → gris → orange, centré sur 0 |
