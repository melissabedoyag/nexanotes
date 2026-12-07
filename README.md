# NexaNotes

API de prise de notes en Python (Flask) utilisée comme fil rouge du module DevSecOps
(Mastère Cybersécurité A2, NEXA Digital School, 2026-2027).

> **Attention : application VOLONTAIREMENT vulnérable.** Elle contient des failles plantées
> pour les travaux pratiques (injection SQL, secret en clair, dépendances obsolètes,
> Dockerfile et IaC mal configurés). Ne la déployez jamais sur un environnement exposé.

## Lancer en local

```bash
python -m venv .venv
source .venv/bin/activate        # Windows (Git Bash) : source .venv/Scripts/activate
pip install -r requirements-dev.txt
pytest -q                        # 6 tests passent
python wsgi.py                   # http://localhost:5000/health
```

## API

| Méthode | Route | Rôle |
|---|---|---|
| GET | /health | Santé du service |
| GET | /notes | Liste des notes |
| POST | /notes | Crée une note `{"title": "...", "body": "..."}` |
| GET | /notes/<id> | Lit une note |
| GET | /notes/search?q=... | Recherche par titre |
| POST | /notes/import | Importe des notes au format YAML |

## Arborescence

- `app/` : code de l'API · `tests/` : tests pytest
- `Dockerfile` : image de l'application
- `infra/` : Terraform (AWS) · `k8s/` : manifests Kubernetes
- `rules/` : règles Semgrep maison
- `RAPPORT.md` : votre rapport, à compléter chaque jour
