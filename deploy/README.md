# Expense Tracker — version web (Vercel + Neon)

Ce dossier est la **racine du projet Vercel**. Il déploie le frontend statique
(`index.html`, `styles.css`, `app.js`) et une API serverless Python
(`api/*.py`) qui dialogue avec une base PostgreSQL managée sur
[Neon](https://neon.tech).

L'application Streamlit (dossier racine du dépôt) reste la version **locale**
avec SQLite. La version web partage le même design (émeraude) et les mêmes
règles métier, mais avec une base de données en ligne.

## Architecture

```
deploy/
├── index.html            Frontend (interface en français)
├── styles.css            Design system (émeraude / blanc / gris clair)
├── app.js                Logique + appels API + graphiques (Chart.js)
├── vercel.json           En-têtes CORS
├── requirements.txt      psycopg (pilote PostgreSQL)
├── .python-version       Python 3.12
├── .env.example          Modèle de chaîne de connexion
└── api/
    ├── _shared.py        Routeur WSGI + couche PostgreSQL (cœur)
    ├── health.py         GET  /api/health
    ├── meta.py           GET  /api/meta
    ├── expenses.py       GET/POST/PUT/DELETE /api/expenses
    ├── summary.py        GET  /api/summary
    ├── analytics.py      GET  /api/analytics
    ├── budgets.py        GET/POST/DELETE /api/budgets
    └── settings.py       GET/PUT /api/settings
```

Chaque fichier `api/<nom>.py` expose `app = make_app("<nom>")` : Vercel mappe
`/api/<nom>` vers ce fichier.

## Déploiement

1. **Créer la base Neon** (une fois) :

   ```bash
   # via l'outil fourni (nécessite NEON_API_KEY)
   python tools/neon_provision.py
   ```

   ou manuellement sur <https://console.neon.tech> → *New Project* →
   récupérez la *Pooled connection string*.

2. **Définir la variable d'environnement `DATABASE_URL`** sur le projet
   Vercel (la chaîne pooled Neon, exemple dans `.env.example`).

3. **Pousser sur GitHub** : le projet Vercel est lié au dépôt
   (`Root Directory = deploy`), le déploiement se déclenche automatiquement.

## API

| Méthode | Route | Description |
| --- | --- | --- |
| GET | `/api/health` | État du service et de la base |
| GET | `/api/meta` | Devises, catégories, modes de paiement |
| GET | `/api/expenses` | Liste (filtres `start`, `end`, `category`, `payment_method`, `q`, `sort`, `dir`) |
| POST | `/api/expenses` | Créer (`{amount,date,category,description,payment_method,note}`) |
| PUT | `/api/expenses` | Modifier (mêmes champs + `id`) |
| DELETE | `/api/expenses?id=…` | Supprimer |
| GET | `/api/summary?start=&end=` | KPIs du tableau de bord |
| GET | `/api/analytics?month=&year=` | Données des graphiques |
| GET | `/api/budgets?month=&year=` | Budgets + statuts (75/90/100 %) |
| POST | `/api/budgets` | Définir (`{category,amount,month,year}`) |
| DELETE | `/api/budgets?category=&month=&year=` | Supprimer |
| GET/PUT | `/api/settings` | Devise, budget par défaut, catégories |

## Test local de l'API

```powershell
$env:DATABASE_URL = "postgresql://…"   # votre chaîne Neon
python -m wsgiref.simple_server        # ne sert qu'un squelette ; utiliser
                                       # plutôt un appel direct aux handlers
```

Les fonctions sont testables sans serveur :

```python
import sys; sys.path.insert(0, "deploy/api")
from _shared import make_app
app = make_app("health")
def call(environ):
    out = {}
    def start_response(s, h): out["s"] = s
    body = b"".join(app(environ, start_response))
    return out["s"], body
print(call({"REQUEST_METHOD": "GET", "QUERY_STRING": "", "PATH_INFO": "/"}))
```

> Le mot de passe de la base ne doit **jamais** être commité : utilisez la
> variable d'environnement `DATABASE_URL` (et `.env.local` en local, ignoré).
