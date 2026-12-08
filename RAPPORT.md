# RAPPORT DevSecOps · NexaNotes

---

# Jour 1 · Pipeline CI, SAST et secrets

## TP 1 · Premier pipeline CI (07/12/2026)

### Étape 2 · Workflow CI

![Fichier ci.yml du workflow](screenshots_rapport/ciyml.png)

Le workflow se déclenche sur un push vers `main` et sur toute pull request. Le `GITHUB_TOKEN` est limité à `contents: read` (moindre privilège). Le job `build-test` récupère le code, installe Python 3.12 avec le cache pip, installe `requirements-dev.txt`, lance `pytest -q` et construit l'image Docker taguée avec le SHA du commit.

### Étape 3 · Pull request et première exécution verte

Première exécution verte : voir la capture ci-dessous et l'onglet Actions du dépôt.

![Premier test vert dans la pull request](screenshots_rapport/test1.png)

### Étape 4 · Constat d'un échec

L'assertion de `test_not_found` a été modifiée (`404` remplacé par `200`). Ligne du log qui indique le test en échec :

```
FAILED tests/test_notes.py::test_not_found - assert 404 == 200
```

L'étape `Build Docker` n'a pas été exécutée : le job s'arrête au premier échec, donc aucune image n'est produite à partir d'un code non testé.

![Échec du test dans le log](screenshots_rapport/test2.png)

La modification a été annulée avec `git revert`, et le pipeline est redevenu vert.

![Pipeline de nouveau vert](screenshots_rapport/test3.png)

### Étape 5 · Protection de `main`

Règle appliquée sur `main` : pull request obligatoire avant fusion, push forcé bloqué, suppression de la branche restreinte.

![Règle de protection de la branche main](screenshots_rapport/ruleset.png)

Refus du push direct : la règle « Require a pull request before merging » est active (voir capture). Toutes les modifications de `main` sont passées par des pull requests.

---

## TP 2 · SAST, secrets et quality gate bloquant (08/12/2026)

### Étape 1 · Job sast (Semgrep)

Le job `sast` s'exécute dans le conteneur `semgrep/semgrep` et lance Semgrep avec les règles publiques `p/python` et les règles maison du dossier `rules/`. Avec `--severity ERROR --error`, seules les règles de gravité ERROR sont retenues, et le job échoue si l'une d'elles est déclenchée (quality gate bloquant). Le rapport SARIF est publié dans l'onglet Security avec `if: always()`, pour être publié même quand le scan échoue. Le droit `security-events: write` est donné à ce job seulement (moindre privilège).

**Question : que cherchent les deux règles maison ?**

| Règle | Gravité | Ce qu'elle détecte | Risque |
|---|---|---|---|
| `unsafe-yaml-load` (`rules/yaml-load.yml`) | ERROR | Appel à `yaml.load` sans chargeur sûr (`SafeLoader` ou `CSafeLoader`) | Un YAML piégé peut créer des objets Python et exécuter du code sur le serveur (exécution de code à distance) |
| `sqli-string-concat` (`rules/sqli.yml`) | ERROR | Requête SQL passée à `execute()` et construite par concaténation (`+`) ou par f-string | Injection SQL : une entrée utilisateur peut modifier la requête |

### Étape 2 · Job secrets (Gitleaks)

![Jobs sast et secrets](screenshots_rapport/jobs.png)

Le job `secrets` lance Gitleaks (`ghcr.io/gitleaks/gitleaks:v8.28.0`) sur tout l'historique Git du dépôt.

**Question : pourquoi `fetch-depth: 0` ?**
Par défaut, `actions/checkout` ne récupère que le dernier commit. `fetch-depth: 0` récupère tout l'historique. Un secret supprimé du code reste visible dans les anciens commits : sans l'historique complet, Gitleaks ne le verrait pas.

**Question : pourquoi `--redact` ?**
Cette option masque la valeur des secrets dans le log. Sans elle, le secret détecté s'afficherait en clair dans les logs de GitHub Actions, lisibles par toute personne ayant accès au dépôt (tout le monde si le dépôt est public) : le scan divulguerait lui-même le secret.

### Étape 3 · Lecture des échecs

Après ajout des jobs, `build-test` réussit, et `sast` et `secrets` échouent : les deux quality gates détectent les failles volontaires de NexaNotes.

![Lecture des échecs](screenshots_rapport/erreurs.png)

- `sast` : 4 findings bloquants (gravité ERROR), 57 règles exécutées sur 5 fichiers.
- `secrets` : 10 commits analysés, 1 fuite trouvée.

| Outil | Règle | Fichier et ligne | Gravité | Décision | Justification |
|---|---|---|---|---|---|
| Semgrep | `sqli-string-concat` (règle maison) | `app/routes.py`, lignes 52-54 (recherche) | ERROR | Corriger | Injection SQL réelle : la saisie de l'utilisateur est concaténée dans la requête |
| Semgrep | `unsafe-yaml-load` (règle maison) | `app/routes.py`, ligne 61 (import) | ERROR | Corriger | Désérialisation dangereuse : exécution de code possible |
| Semgrep | Règles `p/python` (2 findings) | Mêmes failles, détectées par les règles publiques | ERROR | Corriger | Mêmes vulnérabilités que ci-dessus, corrigées par les mêmes changements |
| Gitleaks | `generic-api-key` | `app/config.py`, ligne 8 (commit `4fbf047`) | Secret, bloquant | Exception justifiée, après révocation | Clé révoquée et retirée du code. Elle reste dans l'historique : finding déclaré dans `.gitleaksignore` |

Remarque : les 4 findings Semgrep sont passés à 0 après les corrections de l'étape 4 (job `sast` vert).

### Étape 4 · Correction du code

![Correction](screenshots_rapport/correction.png)

#### 1. Recherche (`/notes/search`) : injection SQL

Avant : la saisie de l'utilisateur était concaténée dans la requête SQL.

```python
rows = db.execute(
    "SELECT * FROM notes WHERE title LIKE '%" + q + "%' ORDER BY id"
).fetchall()
```

Après : requête paramétrée. La valeur est envoyée séparément de la requête, et la base la traite toujours comme une donnée, jamais comme du SQL.

```python
rows = db.execute(
    "SELECT * FROM notes WHERE title LIKE ? ORDER BY id",
    (f"%{q}%",),
).fetchall()
```

#### 2. Import YAML (`/notes/import`) : désérialisation dangereuse

Avant : `yaml.load(..., Loader=yaml.Loader)` permet à un YAML piégé de créer des objets Python et d'exécuter du code sur le serveur.

Après : `yaml.safe_load`, qui ne lit que des données simples (textes, nombres, listes, dictionnaires). Un YAML invalide ou contenant une balise interdite renvoie une erreur 400 au lieu de faire planter le serveur (erreur 500).

```python
try:
    data = yaml.safe_load(request.get_data(as_text=True))
except yaml.YAMLError:
    abort(400, description="YAML invalide")
```

#### 3. Tests ajoutés

- `test_search_injection` : envoie deux charges d'injection à `/notes/search` et vérifie que la réponse est une liste vide.
  - `x' OR '1'='1` : la charge demandée par le sujet.
  - `' OR 1=1 --` : charge ajoutée après vérification. Avec le code vulnérable, la charge du sujet ne renvoyait déjà aucune note, car la fin de la requête devenait `'1'='1%'`, une comparaison fausse. Le test n'aurait donc rien prouvé. La charge `' OR 1=1 --` rend la condition toujours vraie et commente la fin de la requête : avec l'ancien code, elle renvoyait toutes les notes.
- `test_import_yaml_invalide` : envoie un YAML mal formé et vérifie la réponse 400.

Résultat : `8 passed`.

#### Constat

Lors d'un premier essai, le fichier `app/routes.py` n'avait pas été enregistré : les 6 tests d'origine passaient, mais les 2 nouveaux tests ont échoué. Ce sont les tests de sécurité qui ont révélé que la faille était toujours présente. Les tests fonctionnels seuls ne détectent pas une faille de sécurité.

### Étape 5 · Traitement du secret `PAPERVAULT_API_KEY`

![Traitement de la clé PAPERVAULT_API_KEY](screenshots_rapport/cle.png)

Gitleaks a détecté la clé `PAPERVAULT_API_KEY`, écrite en dur dans `app/config.py` (ligne 8) et présente dans l'historique Git. La clé est traitée comme réelle : une clé poussée sur un dépôt doit être considérée comme compromise, car elle a pu être copiée.

#### 1. Révocation (étape simulée)

La clé `PAPERVAULT_API_KEY` (valeur masquée) est **révoquée chez le fournisseur PaperVault** le 08/12/2026. Elle est désormais inutilisable.

Actions associées dans un contexte réel :
- générer une nouvelle clé et la stocker uniquement dans un gestionnaire de secrets (ou dans les secrets GitHub Actions), jamais dans le code ;
- vérifier dans les journaux du fournisseur que l'ancienne clé n'a pas été utilisée par un tiers entre sa publication et sa révocation.

La révocation passe en premier : retirer la clé du code ne suffit pas, puisqu'elle reste lisible dans l'historique Git.

#### 2. Lecture de la clé depuis une variable d'environnement

Avant :

```python
PAPERVAULT_API_KEY = "pvk_…"   # valeur en clair dans le code
```

Après :

```python
import os

PAPERVAULT_API_KEY = os.environ.get("PAPERVAULT_API_KEY", "")
```

La clé n'est plus dans le code : elle est fournie par l'environnement d'exécution (serveur, conteneur, secret du pipeline). `.env` a été ajouté au `.gitignore`, pour qu'un fichier local contenant la clé ne soit jamais versionné. Les tests passent toujours : `8 passed`.

#### 3. Déclaration du finding dans `.gitleaksignore`

La clé reste dans l'historique Git, donc Gitleaks échoue toujours. Réécrire l'historique n'apporterait rien, puisque la clé a déjà été publiée et qu'elle est révoquée. Le finding est déclaré comme connu et traité dans `.gitleaksignore` :

```
# PAPERVAULT_API_KEY : clé révoquée chez le fournisseur le 2026-12-08 (étape simulée).
# Retirée du code (lecture depuis une variable d'environnement), mais toujours présente dans l'historique Git.
# Réécrire l'historique n'apporterait rien : la clé est publiée et révoquée.
# Responsable : équipe sécurité NexaNotes · Ticket : SEC-001
4fbf0474a66cf90b7267ba604c682e1ca8bd8787:app/config.py:generic-api-key:8
```

L'empreinte combine le commit où la clé a été ajoutée, le fichier, la règle Gitleaks et la ligne. Elle ne masque que ce finding précis : un nouveau secret serait toujours détecté. Le job `secrets` passe au vert.

![Pipeline vert après déclaration du finding](screenshots_rapport/vert_gitleaks.png)

### Étape 6 · Contrôles obligatoires

Lors de la vérification, la règle « Require status checks to pass » de `main` n'était pas activée : aucun check n'était obligatoire. C'est ce qui a permis de fusionner la pull request #3 alors que le pipeline était en échec (fichier `ci.yml` invalide, `sast` et `secrets` non exécutés).

La règle a été activée avec trois status checks obligatoires : `build-test`, `sast` et `secrets`. Une pull request ne peut désormais être fusionnée dans `main` que si ces trois jobs sont verts. La pull request #4 a été fusionnée avec 4 checks réussis.

![Status checks obligatoires sur main](screenshots_rapport/tp2_checks.png)

---

# Jour 2 · Dépendances, image et infrastructure as code

## TP 3 · Dépendances, image et politique (08/12/2026)

### Étape 1 · Job sca (Trivy, système de fichiers)

Le job `sca` analyse les dépendances déclarées dans `requirements.txt` avec l'action Trivy, épinglée par SHA (`aquasecurity/trivy-action@57a97c7… # v0.35.0`). Options : `scanners: vuln`, `severity: CRITICAL,HIGH`, `ignore-unfixed: true` (les CVE sans correctif ne bloquent pas) et `exit-code: "1"` (quality gate bloquant).

**Question : pourquoi épingler l'action par SHA plutôt que par tag ?**
Un tag (`v0.35.0`) est une étiquette déplaçable : la personne qui contrôle le dépôt de l'action, ou un attaquant qui a volé ses accès, peut la faire pointer vers un autre code, éventuellement malveillant. Le pipeline l'exécuterait sans que rien ne change dans `ci.yml`. Un SHA désigne un commit précis et immuable : on exécute toujours exactement le code vérifié. C'est une protection contre les attaques de la chaîne d'approvisionnement (supply chain). Le commentaire `# v0.35.0` garde la version lisible.

### Étape 2 · Job image-scan (Trivy, image Docker)

Le job `image-scan` (`needs: build-test`) reconstruit l'image, chaque job tournant sur une machine séparée, puis la scanne avec la même action (`scan-type: image`, `scanners: vuln,misconfig,secret`). Il analyse tout ce qui est réellement installé dans l'image : système Debian, Python, bibliothèques, configuration et secrets.

![Jobs sca et image-scan en échec (avant)](screenshots_rapport/tp3_avant.png)

### Étape 3 · Résultats avant correction

**sca** : 6 CVE (5 HIGH, 1 CRITICAL).

| Bibliothèque | CVE | Gravité | Version installée | Version corrigée |
|---|---|---|---|---|
| flask | CVE-2023-30861 | HIGH | 2.2.2 | 2.3.2 / 2.2.5 |
| gunicorn | CVE-2024-1135 | HIGH | 20.0.4 | 22.0.0 |
| gunicorn | CVE-2024-6827 | HIGH | 20.0.4 | 22.0.0 |
| pyyaml | CVE-2020-14343 | CRITICAL | 5.3.1 | 5.4 |
| werkzeug | CVE-2023-25577 | HIGH | 2.2.2 | 2.2.3 |
| werkzeug | CVE-2024-34069 | HIGH | 2.2.2 | 3.0.3 |

![Résultats sca](screenshots_rapport/tp3_sca.png)

**image-scan** :
- système Debian 13.8 : 161 CVE (159 HIGH, 2 CRITICAL), dont une grande partie dans `linux-libc-dev`, un paquet de compilation inutile à l'exécution ;
- bibliothèques Python de l'image : 12 CVE (11 HIGH, 1 CRITICAL). L'image contient plus de paquets que `requirements.txt` : outils fournis par l'image de base et dépendances transitives ;
- configuration : 1 HIGH, DS-0002 (aucune instruction `USER`, le conteneur tourne en root). Le `Dockerfile` lui-même était présent dans l'image (`app/Dockerfile`), signe que `COPY . .` copiait tout le projet ;
- secrets : 0.

![Résultats image-scan](screenshots_rapport/tp3_image_scan.png)

### Étape 4 · Politique de sécurité

`SECURITY-POLICY.md` définit ce qui bloque (Critical et High corrigeables, Semgrep ERROR, tout secret), les délais de correction par gravité, le format et la validation des exceptions (`.trivyignore`, `.gitleaksignore`, `nosemgrep`, `.checkov.yaml`, avec justification, responsable, ticket et date d'expiration) et les interdits. Elle est cohérente avec les options des jobs : Medium et Low sont informatifs, car filtrés par `severity: CRITICAL,HIGH` ; les CVE sans correctif ne bloquent pas (`ignore-unfixed: true`) ; la vérification CISA KEV / EPSS est manuelle, car aucun job ne l'automatise.

### Étape 5 · Correction des dépendances

| Bibliothèque | Avant | Après |
|---|---|---|
| flask | 2.2.2 | 3.1.3 |
| werkzeug | 2.2.2 | 3.1.9 |
| pyyaml | 5.3.1 | 6.0.4 |
| requests | 2.25.0 | 2.34.2 |
| gunicorn | 20.0.4 | 27.0.1 |

Werkzeug 3 impose Flask 3 : la correction de CVE-2024-34069 impliquait une migration majeure. `requests` n'était signalé par aucune CVE HIGH ou CRITICAL, mais il a été mis à jour, car il imposait d'anciennes versions de ses propres dépendances (dépendances transitives) et ses CVE Medium relèvent du délai de 90 jours de la politique. Tests : `8 passed`. Job `sca` : vert.

![sca vert après correction](screenshots_rapport/tp3_sca_vert.png)

### Étape 6 · Durcissement du Dockerfile

- image de base `python:3.12-slim` ;
- build multi-étapes : dépendances installées dans un environnement virtuel (`/opt/venv`) lors d'une étape de build, seul cet environnement étant copié dans l'image finale ;
- application des correctifs de sécurité Debian dans l'image finale (`apt-get update && apt-get upgrade`, puis suppression des listes de paquets) ;
- utilisateur non root `appuser` (UID 10001, sans shell de connexion) ; la base SQLite est écrite dans `/data`, seul dossier modifiable par cet utilisateur ;
- `.dockerignore` excluant `.git`, `.venv`, `tests/`, `*.db`, `.env`, ainsi que les fichiers inutiles en production (`.github/`, `infra/`, `k8s/`, `rules/`, `*.md`, `Dockerfile`…). L'exclusion de `.git` est essentielle : l'historique contient encore la clé `PAPERVAULT_API_KEY`.

Compromis : `apt-get upgrade` rend l'image moins reproductible (deux constructions à des dates différentes peuvent différer). L'alternative est d'épingler l'image de base par son empreinte (`python:3.12-slim@sha256:…`) et de la mettre à jour régulièrement.

### Étape 7 · Exception datée

`.trivyignore` contient, en commentaire, l'exception qui aurait été posée pour CVE-2024-34069 si la migration vers Flask 3 avait été impossible : justification, mesures compensatoires (débogueur Werkzeug jamais activé hors poste de développement), responsable, validation par le responsable sécurité, ticket et date d'expiration (`CVE-2024-34069 exp:2027-01-31`, dans la limite de 90 jours fixée par la politique pour une exception High). La CVE étant corrigée, la ligne reste commentée.

### Bilan avant / après

| Scan | Avant | Après |
|---|---|---|
| `sca` (dépendances déclarées) | 6 (5 HIGH, 1 CRITICAL) | 0 |
| `image-scan` : système Debian | 161 (159 HIGH, 2 CRITICAL) | 0 |
| `image-scan` : bibliothèques Python | 12 (11 HIGH, 1 CRITICAL) | 0 |
| `image-scan` : configuration (DS-0002) | 1 HIGH | 0 |

Étapes intermédiaires de l'image : 174 problèmes avant ; 7 HIGH Debian après l'image slim, le build multi-étapes et l'utilisateur non root ; 0 après application des correctifs Debian.

Les jobs `sca` et `image-scan` ont été ajoutés aux status checks obligatoires de `main`.

![Status checks obligatoires](screenshots_rapport/tp3_checks.png)

---