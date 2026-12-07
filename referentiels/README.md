# Référentiels (tables de référence versionnées)

## `pays_europe.csv` : les 27 pays de l'Union européenne

| Colonne | Contenu | Source |
| --- | --- | --- |
| `code`, `nom` | Code du pays dans le Bulletin pétrolier de la Commission, nom en français | Weekly Oil Bulletin |
| `voisin_france` | Pays frontalier de la France dans l'UE (Belgique, Luxembourg, Allemagne, Italie, Espagne) | — |
| `taxe_carbone_eur_t_2026`, `taxe_carbone_depuis` | Taux de la taxe carbone au 1er avril 2026 (€ par tonne de CO2) et année de création ; vide = pas de taxe carbone au sens de la Banque mondiale | World Bank, Carbon Pricing Dashboard, repris par la Tax Foundation, « Carbon Taxes in Europe, 2026 » (taxfoundation.org/data/all/eu/carbon-taxes-europe) |
| `raffineries_2025`, `capacite_raffinage_mt_2025` | Nombre de raffineries principales en activité fin 2025 et capacité de distillation primaire (millions de tonnes par an) | FuelsEurope, Statistical Report 2026, figures 34 et 35 (source Concawe) |

Points d'attention :
- L'Allemagne n'a pas de taxe carbone au sens de la Banque mondiale en 2026 : son prix du CO2 sur les carburants passe par un système national d'échange de quotas. Sa colonne est donc vide, ce qui ne veut pas dire que le CO2 n'y est pas taxé.
- Chypre, l'Estonie, la Lettonie, le Luxembourg, Malte et la Slovénie n'ont aucune raffinerie principale : ils importent tous leurs carburants.
- Taxe carbone et raffineries sont des chiffres annuels : à mettre à jour une fois par an, avec leur source.
