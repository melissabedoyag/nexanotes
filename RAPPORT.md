# RAPPORT DevSecOps · NexaNotes

---

# Jour 1 · Pipeline CI, SAST et secrets

## TP 1 · Premier pipeline CI

### Workflow CI

![Fichier ci.yml du workflow](screenshots_rapport/ciyml.png)

- Déclenchement : push vers `main` et toute pull request.
- `GITHUB_TOKEN` limité à `contents: read` (moindre privilège).
- Job `build-test` : checkout, Python 3.12 avec cache pip, dépendances, `pytest -q`, image Docker taguée avec le SHA du commit.

### Exécution verte et échec volontaire

![Premier test vert dans la pull request](screenshots_rapport/test1.png)

Assertion de `test_not_found` modifiée (404 → 200). Ligne du log :

```
FAILED tests/test_notes.py::test_not_found - assert 404 == 200
```

Le job s'arrête au premier échec : aucune image n'est construite. Modification annulée avec `git revert`.

![Échec du test dans le log](screenshots_rapport/test2.png)

![Pipeline de nouveau vert](screenshots_rapport/test3.png)

### Protection de `main`

Pull request obligatoire, push forcé bloqué, suppression restreinte. Toutes les modifications de `main` passent par des pull requests.

![Règle de protection de la branche main](screenshots_rapport/ruleset.png)

---

## TP 2 · SAST, secrets et quality gate bloquant

### Étape 1 · Job sast (Semgrep)

Règles `p/python` et `rules/`, `--severity ERROR --error` (bloquant), SARIF publié avec `if: always()`, `security-events: write` sur ce seul job.

| Règle maison | Détecte | Risque |
|---|---|---|
| `unsafe-yaml-load` | `yaml.load` sans `SafeLoader` | Exécution de code à distance |
| `sqli-string-concat` | Requête SQL construite par concaténation ou f-string | Injection SQL |

### Étape 2 · Job secrets (Gitleaks)

![Jobs sast et secrets](screenshots_rapport/jobs.png)

- **`fetch-depth: 0`** : récupère tout l'historique ; un secret supprimé reste dans les anciens commits.
- **`--redact`** : masque les secrets dans les logs, sinon le scan les divulguerait.

### Étape 3 · Lecture des échecs

![Lecture des échecs](screenshots_rapport/erreurs.png)

| Outil | Règle | Fichier et ligne | Gravité | Décision |
|---|---|---|---|---|
| Semgrep | `sqli-string-concat` | `app/routes.py`, l. 52-54 | ERROR | Corriger |
| Semgrep | `unsafe-yaml-load` | `app/routes.py`, l. 61 | ERROR | Corriger |
| Semgrep | Règles `p/python` (2) | Mêmes failles | ERROR | Corriger |
| Gitleaks | `generic-api-key` | `app/config.py`, l. 8 | Secret | Exception après révocation |

### Étape 4 · Correction du code

![Correction](screenshots_rapport/correction.png)

| Faille | Avant | Après |
|---|---|---|
| Injection SQL | `"… LIKE '%" + q + "%' …"` | `"… LIKE ? …", (f"%{q}%",)` (requête paramétrée) |
| YAML dangereux | `yaml.load(…, Loader=yaml.Loader)` | `yaml.safe_load(…)` + erreur 400 si YAML invalide |

Tests ajoutés : `test_search_injection` (charges `x' OR '1'='1` et `' OR 1=1 --`) et `test_import_yaml_invalide`. Résultat : `8 passed`.

La charge du sujet seule ne prouvait rien : avec l'ancien code, elle ne renvoyait déjà aucune note. `' OR 1=1 --` renvoyait toutes les notes.

### Étape 5 · Traitement du secret `PAPERVAULT_API_KEY`

![Traitement de la clé](screenshots_rapport/cle.png)

1. **Révocation** chez le fournisseur (simulée), en premier.
2. **Variable d'environnement** : `os.environ.get("PAPERVAULT_API_KEY", "")` ; `.env` ajouté au `.gitignore`.
3. **`.gitleaksignore`** : la clé reste dans l'historique ; le finding est déclaré par son empreinte, avec justification et ticket (SEC-001).

![Pipeline vert après déclaration du finding](screenshots_rapport/vert_gitleaks.png)

### Étape 6 · Contrôles obligatoires

Constat : « Require status checks to pass » n'était pas activé, d'où la fusion d'une pull request en échec. Activé avec `build-test`, `sast` et `secrets`.

![Status checks obligatoires sur main](screenshots_rapport/tp2_checks.png)

---

# Jour 2 · Dépendances, image et infrastructure as code

## TP 3 · Dépendances, image et politique

### Étapes 1 et 2 · Jobs sca et image-scan (Trivy)

Options : `severity: CRITICAL,HIGH`, `ignore-unfixed: true`, `exit-code: "1"`.

**Pourquoi épingler par SHA ?** Un tag peut être déplacé vers un code malveillant ; un SHA est immuable (protection de la chaîne d'approvisionnement).

![Jobs sca et image-scan en échec](screenshots_rapport/tp3_avant.png)

### Étape 3 · Résultats avant correction

| Bibliothèque | CVE | Gravité | Installée | Corrigée |
|---|---|---|---|---|
| flask | CVE-2023-30861 | HIGH | 2.2.2 | 2.3.2 |
| gunicorn | CVE-2024-1135 | HIGH | 20.0.4 | 22.0.0 |
| gunicorn | CVE-2024-6827 | HIGH | 20.0.4 | 22.0.0 |
| pyyaml | CVE-2020-14343 | CRITICAL | 5.3.1 | 5.4 |
| werkzeug | CVE-2023-25577 | HIGH | 2.2.2 | 2.2.3 |
| werkzeug | CVE-2024-34069 | HIGH | 2.2.2 | 3.0.3 |

![Résultats sca](screenshots_rapport/tp3_sca.png)

![Résultats image-scan](screenshots_rapport/tp3_image_scan.png)

### Étape 4 · `SECURITY-POLICY.md`

Bloquant : Critical et High corrigeables, Semgrep ERROR, tout secret. Délais : 7 / 30 / 90 / 180 jours. Exceptions avec justification, responsable, ticket et expiration. Cohérente avec les options des jobs.

### Étape 5 · Dépendances

| Bibliothèque | Avant | Après |
|---|---|---|
| flask | 2.2.2 | 3.1.3 |
| werkzeug | 2.2.2 | 3.1.9 |
| pyyaml | 5.3.1 | 6.0.4 |
| requests | 2.25.0 | 2.34.2 |
| gunicorn | 20.0.4 | 27.0.1 |

Werkzeug 3 impose Flask 3. Tests : `8 passed`.

![sca vert après correction](screenshots_rapport/tp3_sca_vert.png)

### Étape 6 · Dockerfile durci

- Image `python:3.12-slim`, build multi-étapes (`/opt/venv`).
- Correctifs Debian (`apt-get upgrade`).
- Utilisateur non root (UID 10001), base dans `/data`.
- `.dockerignore` : `.git`, `.venv`, `tests/`, `*.db`, `.env`…

### Étape 7 · Exception datée

`.trivyignore` : exception pour CVE-2024-34069 rédigée en commentaire (CVE corrigée), avec justification, mesures compensatoires, ticket et `exp:2027-01-31`.

### Bilan

| Scan | Avant | Après |
|---|---|---|
| `sca` | 6 (5 HIGH, 1 CRITICAL) | 0 |
| `image-scan` : Debian | 161 (159 HIGH, 2 CRITICAL) | 0 |
| `image-scan` : Python | 12 (11 HIGH, 1 CRITICAL) | 0 |
| `image-scan` : DS-0002 (root) | 1 HIGH | 0 |

![Status checks obligatoires](screenshots_rapport/tp3_checks.png)

---

## TP 4 · Scans IaC bloquants (Checkov)

![Job iac en échec](screenshots_rapport/tp4_avant.png)

### Terraform corrigé

| Correction | Contrôle |
|---|---|
| SSH limité à `admin_cidr` | CKV_AWS_24 |
| Description sur chaque règle | CKV_AWS_23 |
| Sortie limitée à HTTPS (443) | CKV_AWS_382 |
| ACL `public-read` supprimée | CKV_AWS_20 |
| Accès public bloqué | CKV2_AWS_6 |
| Chiffrement KMS (rotation activée) | CKV_AWS_145 |
| Versioning | CKV_AWS_21 |
| Cycle de vie | CKV2_AWS_61 |
| Journalisation des accès | CKV_AWS_18 |

### Deployment Kubernetes durci (profil restricted)

| Réglage | Contrôle |
|---|---|
| `privileged: false`, `allowPrivilegeEscalation: false` | CKV_K8S_16, 20 |
| `runAsNonRoot`, UID 10001 | CKV_K8S_23, 40 |
| `readOnlyRootFilesystem` | CKV_K8S_22 |
| `capabilities.drop: [ALL]` | CKV_K8S_28, 37 |
| Seccomp `RuntimeDefault` | CKV_K8S_31 |
| `requests` et `limits` | CKV_K8S_10 à 13 |
| Sondes readiness et liveness | CKV_K8S_8, 9 |
| Image `1.0.0` (pas `latest`) | CKV_K8S_14 |
| Pas de jeton de compte de service | CKV_K8S_38 |
| NetworkPolicy (entrée 5000, sortie DNS et HTTPS) | CKV2_K8S_6 |

### Contrôles écartés (`.checkov.yaml`)

| Contrôle | Justification | Ticket |
|---|---|---|
| CKV_AWS_144 | Exports régénérables : réplication inutile | SEC-010 |
| CKV2_AWS_62 | Accès déjà journalisés | SEC-011 |
| CKV2_AWS_5 | Machine d'administration gérée ailleurs | SEC-012 |
| CKV_K8S_43 | Empreinte injectée au déploiement | SEC-013 |

### Bilan

| Dossier | Avant | Après |
|---|---|---|
| `infra/` | 12 échecs | 0 (3 écartés) |
| `k8s/` | 19 échecs | 0 (1 écarté) |

`iac`, `sca` et `image-scan` ajoutés aux checks obligatoires.

![Status checks obligatoires](screenshots_rapport/tp4_checks.png)

![Pipeline vert](screenshots_rapport/tp4_vert.png)

---

# Jour 3 · DAST et SBOM

## TP 5 · Scan DAST (ZAP)

![Job dast en observation](screenshots_rapport/tp5_observation.png)

### Alertes (mode observation)

| Règle | Alerte | Risque | Correction |
|---|---|---|---|
| 10038 | CSP absente | Medium | `Content-Security-Policy` |
| 10063 | Permissions-Policy absente | Low | `Permissions-Policy` |
| 10049 | Contenu mis en cache | Informational | `Cache-Control: no-store` |

**Limite :** NexaNotes est une API sans page d'accueil. ZAP n'a analysé que des pages 404 : les routes `/notes` n'ont pas été testées. Le scan d'API (`openapi.yaml`) comblerait ce manque.

### Mode bloquant et correction

`rules.tsv` : 10038, 10020 et 10021 en FAIL.

![Job dast en échec](screenshots_rapport/tp5_bloquant.png)

En-têtes ajoutés à toutes les réponses (`@app.after_request`) :

| En-tête | Valeur |
|---|---|
| Content-Security-Policy | `default-src 'none'; frame-ancestors 'none'` |
| X-Frame-Options | `DENY` |
| X-Content-Type-Options | `nosniff` |
| Permissions-Policy | `camera=(), microphone=(), geolocation=()` |
| Referrer-Policy | `no-referrer` |
| Cache-Control | `no-store` |

Test `test_security_headers` sur `/health` et sur une page 404. Résultat : `9 passed`.

| | Observation | Bloquant | Après correction |
|---|---|---|---|
| FAIL | 0 | 1 | **0** |
| WARN | 3 | 2 | 2 |

![Job dast vert](screenshots_rapport/tp5_vert.png)

---

## TP 6 · SBOM (Syft et Grype)

### Exploration

- **2 818 composants** au total.
- **15 paquets Python** : 5 déclarés, 9 transitifs, `pip` en double.

| Déclarés | Transitifs |
|---|---|
| flask, werkzeug, pyyaml, requests, gunicorn | blinker, click, itsdangerous, jinja2, markupsafe (via Flask) ; certifi, charset-normalizer, idna, urllib3 (via requests) |

**Surprise : `pip`, deux fois.** Inutile à l'exécution, mais livré en production. Correction proposée : le retirer de l'image.

### Grype et Trivy

| | Trivy | Grype |
|---|---|---|
| High/Critical avec correctif | 0 | 0 |
| High/Critical sans correctif | Ignorées | 57 lignes (16 CVE), bloquantes |

Les deux outils concordent : la différence vient du réglage. Grype aligné sur la politique avec `--only-fixed`.

![Pipeline vert avec sbom](screenshots_rapport/tp6_vert.png)

### Épinglage des actions

15 utilisations, 5 actions, toutes épinglées par SHA. Vérifié avec :

```
git ls-remote https://github.com/actions/checkout.git refs/tags/v7.0.1
```

Limite : les images Docker du pipeline (`zaproxy:stable`, `semgrep/semgrep`…) mériteraient aussi un épinglage par empreinte.