# 💸 Expense Tracker — Application intelligente de gestion des dépenses

Application **locale**, **en français**, de suivi des dépenses personnelles :
enregistrement des transactions, budgets par catégorie, tableaux de bord,
analyses graphiques et sauvegarde des données.

* **Interface** : [Streamlit](https://streamlit.io) — système de design professionnel
  (vert émeraude / blanc / gris clair, chiffres tabulaires, carte héros en dégradé,
  contrôles segmentés, mise en page responsive)
* **Base de données** : SQLite (fichier local, aucune donnée envoyée sur Internet)
* **Analyse** : Pandas
* **Graphiques** : Matplotlib (statiques) + Plotly (interactifs)
* **Devise par défaut** : franc CFA (XOF), changement possible dans les paramètres

---

## 1. Interface utilisateur et design

L'interface suit un **système de design** cohérent, inspiré des meilleures
applications de finance personnelle (Monarch, Copilot Money, Revolut, Linear) :

| Élément | Principe appliqué |
| --- | --- |
| **Surfaces** | Blanc pur sur fond gris très clair (`#f6f7f9`), bordure d'1 px, ombres douces |
| **Couleur** | Une seule teinte d'accent (émeraude `#059669`), utilisée avec parcimonie ; chaque état a sa sémantique (ambre, orange, rouge) |
| **Typographie** | Segoe UI Variable, libellés en petites capitales, **chiffres tabulaires** pour aligner les colonnes de montants |
| **Hiérarchie** | Chaque page : barre supérieure (contexte + filtre segmenté) → carte héros (chiffre phare) → cartes de statistiques → panneaux de contenu |
| **Grille** | Rythme vertical de 8 points, grilles CSS responsives (aucune colonne figée) |
| **Graphiques** | Quadrillage léger, pas de « chartjunk », libellés directs, Plotly pour l'interactivité |

Côté ergonomie : contrôles segmentés plutôt que menus déroulants pour les
filtres principaux, boutons d'action regroupés, confirmations explicites,
états vides illustrés, et adaptation automatique aux écrans de téléphone
(média queries en fin de `assets/style.css`).

---

## 2. Prérequis

| Élément | Version minimale | Remarque |
| --- | --- | --- |
| Windows | 10 / 11 | Testé sous Windows 64 bits |
| Python | **3.10 ou plus** (3.14 recommandé) | Téléchargement : <https://www.python.org/downloads/windows/> |
| Git (optionnel) | — | Uniquement pour cloner le projet |
| Espace disque | ~500 Mo | Dépendances Python incluses |

> **Important lors de l'installation de Python** : cochez la case
> **« Add Python to PATH »** (ou « Add python.exe to PATH ») dans la première
> fenêtre de l'installeur. Sans cela, la commande `python` ne sera pas
> reconnue dans l'invite de commandes.

---

## 3. Installation prête à l'emploi (recommandé)

Le projet est livré avec un fichier `.streamlit/config.toml` qui :

* **supprime l'écran de bienvenue** (« Welcome to Streamlit / Email: ») au
  premier lancement ;
* **désactive la télémétrie** (`browser.gatherUsageStats = false`) : aucune
  statistique d'usage n'est envoyée, l'application reste 100 % locale ;
* **applique le thème émeraude** aux composants natifs de Streamlit
  (fond, couleur d'accent, typographie) ;
* **allège la barre d'outils** (`toolbarMode = "viewer"`) : plus de bouton
  « Deploy », pour un rendu digne d'une application installée.

> Si vous préférez néanmoins recevoir les nouveautés de Streamlit, supprimez
> les lignes `showEmailPrompt` et `gatherUsageStats` de ce fichier, ou bien
> écrivez le vôtre dans `%USERPROFILE%\.streamlit\config.toml`.

---

## 4. Installer Python (si ce n'est pas déjà fait)

1. Téléchargez l'installeur Windows depuis <https://www.python.org/downloads/windows/>.
2. Lancez-le et **cochez « Add Python to PATH »**.
3. Cliquez sur *Install Now*.
4. Vérifiez l'installation dans une nouvelle invite de commandes :

```bat
python --version
:: Python 3.14.0
```

---

## 5. Créer l'environnement virtuel

Ouvrez **PowerShell** ou **Invite de commandes**, placez-vous dans le dossier
du projet, puis :

```bat
cd /d D:\FINANCE\expense_tracker
python -m venv .venv
.venv\Scripts\activate
```

L'invite de commandes doit maintenant afficher `(.venv)` au début de la ligne.

> En cas d'erreur *« L'exécution de scripts est désactivée sur ce système »*
> (PowerShell), exécutez une fois :
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```

---

## 6. Installer les dépendances

```bat
pip install -r requirements.txt
```

Pour exécuter les tests automatisés (recommandé) :

```bat
pip install -r requirements-dev.txt
```

---

## 7. Lancer l'application

```bat
streamlit run app.py
```

Streamlit démarre un serveur local puis ouvre automatiquement votre
navigateur sur <http://localhost:8501>.

* Pour arrêter l'application : `Ctrl + C` dans le terminal.
* Si le navigateur ne s'ouvre pas, copiez manuellement l'adresse affichée
  (`Local URL: http://localhost:8501`).
* Si le port 8501 est occupé : `streamlit run app.py --server.port 8502`.
* Alternative si la commande `streamlit` n'est pas reconnue :
  `python -m streamlit run app.py`.

---

## 8. Utiliser les différents modules

Le menu de gauche donne accès aux six modules.

### 📊 Tableau de bord
Vue d'ensemble recalculée automatiquement à chaque changement de filtre :

* total des dépenses de la période ;
* nombre de transactions ;
* moyenne des dépenses par jour ;
* catégorie la plus coûteuse ;
* budget alloué, restant et pourcentage consommé (avec alerte à 75 %, 90 % et 100 %).

**Filtres de période** : *Ce mois-ci*, *Le mois précédent*, *Cette année*,
*Les 30 derniers jours*, *Toute la période*, *Personnalisée* (dates au choix).
Le bouton « Détail des calculs » explique chaque formule appliquée.

### ➕ Gestion des dépenses
* Formulaire d'ajout : montant, date, catégorie, description, mode de paiement,
  note facultative.
* Recherche et filtres (catégorie, mode de paiement, dates, montant minimal).
* Actions par transaction : **Modifier**, **Supprimer** (avec confirmation
  explicite), **Détails**.
* Validations : montant obligatoire et positif, date au format valide et non
  future, champs obligatoires non vides, longueurs maximales respectées.

**Catégories** : Alimentation, Transport, Logement, Santé, Éducation, Shopping,
Loisirs et divertissement, Factures et abonnements, Communication, Autres
(+ vos catégories personnalisées).

**Modes de paiement** : Espèces, Mobile Money, Carte bancaire,
Virement bancaire, Autre.

### 📈 Analyses et statistiques
Cinq visualisations générées **uniquement** à partir de vos données réelles :

| Graphique | Type |
| --- | --- |
| A. Répartition par catégorie | Anneau (camembert) interactif au survol |
| B. Évolution par mois | Histogramme Matplotlib |
| C. Comparaison de deux mois | Barres groupées Plotly |
| D. Évolution au fil des jours | Courbe Plotly avec curseur de plage |
| E. Classement des catégories | Barres horizontales + tableau récapitulatif |

Un bandeau d'indicateurs (total, transactions, panier moyen, dépense record)
et une comparaison chiffrée entre les deux mois sélectionnés complètent la page.

### 🎯 Budgets
* Sélection du mois et de l'année.
* Budget mensuel **global** + budget **par catégorie**.
* Barre de progression colorée et montants budget / dépensé / restant.
* Alertes visuelles à **75 %**, **90 %** et **100 %** (ou dépassement).
  Un dépassement est toujours affiché comme tel : le restant ne devient
  jamais une valeur positive trompeuse.

### 🧾 Historique
* Tableau/liste de toutes les transactions avec recherche, filtres, tri
  (date ou montant, croissant/décroissant) et pagination (10 / 25 / 50 / 100).
* Modification et suppression directement depuis la liste.
* **Export CSV** des transactions filtrées (téléchargement + copie dans `exports/`).

### ⚙️ Paramètres
* **Devise** : XOF, XAF, EUR, USD, GBP, CHF, CAD, MAD, DZD, TND, NGN, GHS, JPY, CNY.
* **Catégories personnalisées** : ajout et suppression (une catégorie encore
  utilisée par des dépenses ne peut pas être supprimée).
* **Budget mensuel par défaut** appliqué aux mois sans budget spécifique.
* **Informations** : version, Python, système, taille de la base, nombre de
  dépenses et de budgets, première/dernière dépense.
* **Sauvegarde / restauration** (voir section 7).

---

## 9. Sauvegarde et restauration des données

Toutes les données sont stockées dans :

```
expense_tracker\database\expenses.db
```

### Créer une sauvegarde
Deux possibilités :

1. **Dans l'application** → *Paramètres* → bouton
   **« 💾 Créer une sauvegarde maintenant »**. Le fichier est écrit dans
   `expense_tracker\backups\expenses_backup_AAAAMMJJ_HHMMSS.db`.
2. **Manuellement** : fermez l'application, puis copiez
   `database\expenses.db` dans un autre dossier (ou une clé USB).

### Restaurer une sauvegarde
1. *Paramètres* → section « Sauvegarde et restauration ».
2. Choisissez une sauvegarde dans la liste **ou** importez un fichier `.db`
   avec le sélecteur « Restaurer depuis un fichier ».
3. Le fichier est **validé** (vérification des tables `expenses`, `budgets`,
   `settings`). Une confirmation explicite est demandée.
4. Avant l'opération, une copie de sécurité de la base actuelle est
   automatiquement créée dans `backups\avant_restauration_*.db`.

> ⚠️ La restauration **remplace toutes les données actuelles**.

---

## 10. Lancer les tests

```bat
pip install -r requirements-dev.txt
python -m pytest tests/ -v
```

101 tests couvrent : validations, ajout/modification/suppression, calcul des
totaux et moyennes, budgets (seuils 75/90/100 %, jamais de restant négatif),
statistiques et graphiques, réglages, export CSV, sauvegarde/restauration,
intégrité de la base, rendu HTML (aucun HTML échappé en texte littéral),
ainsi qu'un **test de fumée** qui exécute réellement l'application Streamlit
module par module.

Les tests utilisent une base temporaire : vos données réelles ne sont jamais
concernées.

---

## 11. Structure du projet

```
expense_tracker/
├── app.py            Point d'entrée : configuration, navigation latérale, routage
├── database.py       Schéma SQLite + toutes les requêtes (100 % paramétrées)
├── utils.py          Monnaie décimale, dates FR, validations, helpers d'affichage
├── expenses.py       Logique métier des dépenses + formulaire + filtres
├── dashboard.py      MODULE 1 — Tableau de bord
├── analytics.py      MODULE 3 — Analyses (Matplotlib + Plotly)
├── budgets.py        MODULE 4 — Budgets et alertes
├── history.py        MODULE 5 — Historique, tri, pagination, export CSV
├── settings.py       MODULE 6 — Paramètres, sauvegarde, restauration
├── assets/
│   └── style.css     Design système (émeraude / blanc / gris clair, responsive)
├── .streamlit/
│   └── config.toml   Thème Streamlit, télémétrie désactivée, pas d'écran email
├── database/
│   └── expenses.db   Base SQLite (créée automatiquement au premier lancement)
├── exports/          Exports CSV
├── backups/          Sauvegardes de la base
├── tests/            Tests automatisés (pytest) + test de fumée Streamlit
├── tools/            Utilitaires de maintenance (encodage, rendu HTML)
├── requirements.txt       Dépendances d'exécution
├── requirements-dev.txt   Dépendances de test
└── README.md
```

---

## 12. Base de données

| Table | Colonnes | Rôle |
| --- | --- | --- |
| `expenses` | `id`, `amount`, `date`, `category`, `description`, `payment_method`, `note`, `created_at`, `updated_at` | Transactions |
| `budgets` | `id`, `category`, `amount`, `month`, `year`, `created_at`, `updated_at` | Budgets (catégorie `__GLOBAL__` = budget global) |
| `settings` | `id`, `currency`, `default_budget`, `custom_categories`, `created_at`, `updated_at` | Réglages |

* Les dates sont stockées au format ISO `AAAA-MM-JJ` (tri et filtres fiables).
* Toutes les requêtes utilisent des **paramètres liés** (`?`) : aucune
  injection SQL possible.
* Les montants sont manipulés avec le type `Decimal` de Python : pas d'erreur
  d'arrondi du type `0,1 + 0,2 ≠ 0,3`.

### Variables d'environnement (usage avancé)

| Variable | Effet |
| --- | --- |
| `EXPENSE_TRACKER_DB` | Chemin du fichier de base de données |
| `EXPENSE_TRACKER_DATA_ROOT` | Racine des dossiers `backups/` et `exports/` |

Ces deux variables sont utilisées par les tests pour travailler sur une base
temporaire sans jamais toucher vos données réelles.

```bat
:: Exemple : lancer l'application sur une base séparée
set EXPENSE_TRACKER_DB=D:\mes_donnees\suivi.db
streamlit run app.py
```

---

## 13. Dépannage

| Problème | Solution |
| --- | --- |
| `python` n'est pas reconnu | Réinstallez Python en cochant « Add Python to PATH », ou utilisez le chemin complet `C:\Python314\python.exe` |
| `streamlit` n'est pas reconnu | `python -m streamlit run app.py` |
| L'exécution de scripts est désactivée | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| Port 8501 déjà utilisé | `streamlit run app.py --server.port 8502` |
| L'application est lente au premier lancement | Normal : la base et le cache matplotlib s'initialisent une fois |
| Rien ne s'affiche dans le navigateur | Ouvrez manuellement <http://localhost:8501> |
| Données perdues | Restaurez la dernière sauvegarde du dossier `backups/` |
| Graphiques absents | Vérifiez qu'au moins une dépense existe (les états vides sont explicites) |

---

## 14. Sécurité et confidentialité

* Aucune connexion réseau sortante : l'application fonctionne **entièrement
  en local**.
* Aucune donnée personnelle n'est transmise à un tiers.
* La base peut être copiée/supprimée comme un simple fichier.

---

## 15. Déploiement web (Vercel + Neon)

En plus de la version locale Streamlit (SQLite), le dépôt contient une
**version web** dans le dossier `deploy/` : un frontend statique (même design
émeraude, interface en français, graphiques Chart.js) et une API serverless
Python déployés sur **Vercel**, adossés à une base **PostgreSQL managée sur
[Neon](https://neon.tech)**.

| Élément | Détail |
| --- | --- |
| **Frontend** | `deploy/index.html`, `styles.css`, `app.js` (servi par Vercel) |
| **API** | `deploy/index.py` + `deploy/api/_shared.py` (WSGI, routes `/api/*`) |
| **Base** | PostgreSQL Neon, connectée via la variable `DATABASE_URL` |
| **Déploiement** | projet Vercel `expense-tracker`, *Root Directory = `deploy`*, lié à ce dépôt GitHub (déploiement automatique sur push vers `main`) |

### Mise en place (une fois)

1. Créer la base Neon :

   ```powershell
   # nécessite la variable d'environnement NEON_API_KEY
   python tools/neon_provision.py
   ```

   …ou manuellement sur <https://console.neon.tech> → *New Project* →
   récupérer la *Pooled connection string*.

2. Définir la variable d'environnement `DATABASE_URL` sur le projet Vercel
   (la chaîne Neon ; modèle dans `deploy/.env.example`).

3. Pousser sur GitHub : le déploiement se déclenche automatiquement.

### Endpoints

`/api/health`, `/api/meta`, `/api/expenses` (CRUD), `/api/summary`,
`/api/analytics`, `/api/budgets`, `/api/settings` — voir `deploy/README.md`.

> Le mot de passe de la base n'est **jamais** commité : il transite
> uniquement par la variable d'environnement `DATABASE_URL`.

---

**Expense Tracker v1.1.0** — Développé avec Python, Streamlit, SQLite,
Pandas, Matplotlib et Plotly. Version web avec Vercel + Neon (PostgreSQL).