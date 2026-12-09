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

Le job `secrets` passe au vert.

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

## TP 4 · Scans IaC bloquants (09/12/2026)

L'infrastructure de NexaNotes est décrite sous forme de code (Infrastructure as Code) : Terraform pour AWS (`infra/main.tf` : groupe de sécurité et bucket S3) et manifestes Kubernetes (`k8s/` : Deployment, Service). Checkov analyse ces fichiers et signale les mauvaises configurations de sécurité.

### Étape 1 · Checkov en local

```
checkov -d infra/ --compact
checkov -d k8s/ --framework kubernetes --compact
```

| Dossier | Contrôles réussis | Contrôles en échec (avant) |
|---|---|---|
| `infra/` (Terraform) | 9 | **12** |
| `k8s/` (Kubernetes) | 71 | **19** |

Checkov a été installé dans un environnement virtuel séparé, hors du dépôt, pour ne pas modifier les versions des dépendances de l'application.

### Étape 2 · Job iac

Le job `iac` installe Checkov dans une version fixe (`checkov==3.4.14`, pour des résultats reproductibles) et lance `checkov -d infra/ -d k8s/`. Checkov renvoie un code de sortie non nul dès qu'un contrôle échoue : le job échoue, comme demandé.

![Job iac en échec (avant)](screenshots_rapport/tp4_avant.png)

### Étape 3 · Correction de Terraform

**Groupe de sécurité**

| Avant | Après | Contrôle |
|---|---|---|
| SSH ouvert à tout Internet (`0.0.0.0/0`) | SSH limité à la variable `admin_cidr` (plage du réseau d'administration) | CKV_AWS_24 |
| Règle de sortie sans description | Description sur chaque règle | CKV_AWS_23 |
| Sortie vers tout, tous ports et protocoles (`-1`) | Sortie limitée au port 443 (HTTPS) | CKV_AWS_382 |

**Bucket S3 des exports**

| Correction | Contrôle |
|---|---|
| Suppression de l'ACL `public-read` | CKV_AWS_20 |
| Blocage de l'accès public (`aws_s3_bucket_public_access_block`, 4 options activées) | CKV2_AWS_6 |
| Chiffrement par une clé KMS dédiée, avec rotation automatique et politique de clé définie | CKV_AWS_145 |
| Versioning activé (protection contre la suppression accidentelle et les rançongiciels) | CKV_AWS_21 |
| Cycle de vie : exports supprimés après 90 jours, anciennes versions après 30 jours, envois interrompus après 7 jours | CKV2_AWS_61 |
| Journalisation des accès vers un bucket de journaux dédié, passé en variable (`access_logs_bucket`) | CKV_AWS_18 |

Choix de conception : le bucket de journaux est passé en variable plutôt que créé dans ce fichier. En pratique, les journaux sont centralisés dans un bucket géré à part ; le créer ici aurait imposé de durcir aussi ce second bucket. Les descriptions des règles du groupe de sécurité sont écrites sans accents ni apostrophes, caractères refusés par AWS.

Résultat : 25 contrôles réussis, 3 en échec, tous hors du périmètre demandé et traités à l'étape 5.

### Étape 4 · Durcissement du Deployment Kubernetes

Objectif : le profil **restricted** des Pod Security Standards.

| Réglage | Rôle | Contrôles |
|---|---|---|
| `privileged: false` (au lieu de `true`) | Le conteneur n'a plus les droits de la machine hôte | CKV_K8S_16 |
| `allowPrivilegeEscalation: false` | Un processus ne peut pas obtenir plus de droits que son parent | CKV_K8S_20 |
| `runAsNonRoot: true`, `runAsUser: 10001` | Utilisateur non root, UID élevé, identique à l'utilisateur `appuser` du Dockerfile | CKV_K8S_23, CKV_K8S_40 |
| `readOnlyRootFilesystem: true` | Système de fichiers en lecture seule ; seuls `/data` et `/tmp` sont inscriptibles (volumes `emptyDir`) | CKV_K8S_22 |
| `capabilities.drop: [ALL]` | Toutes les capacités Linux retirées, dont NET_RAW | CKV_K8S_28, CKV_K8S_37 |
| `seccompProfile: RuntimeDefault` | Filtre des appels système | CKV_K8S_31 |
| Contexte de sécurité au niveau du pod et du conteneur | Défense en profondeur | CKV_K8S_29 |
| `automountServiceAccountToken: false` | Aucun jeton d'accès à l'API Kubernetes injecté dans le conteneur | CKV_K8S_38 |
| `requests` et `limits` (CPU, mémoire) | Ressources réservées et plafonnées, contre l'épuisement du nœud | CKV_K8S_10 à 13 |
| Sondes `readinessProbe` et `livenessProbe` sur `/health` | Trafic envoyé seulement à un conteneur prêt ; redémarrage s'il ne répond plus | CKV_K8S_8, CKV_K8S_9 |
| `image: nexanotes:1.0.0` (au lieu de `latest`) | Version fixe et identifiable | CKV_K8S_14 |

**NetworkPolicy** (`k8s/networkpolicy.yaml`, CKV2_K8S_6) : en entrée, seul le port 5000 est autorisé, depuis le contrôleur d'entrée (`ingress-nginx`) ; en sortie, seuls le DNS (port 53) et HTTPS (port 443) sont autorisés.

Limite connue : les volumes `emptyDir` sont effacés au redémarrage du pod, et chacun des 2 réplicas possède sa propre base SQLite. Une production réelle nécessiterait une base partagée (par exemple PostgreSQL).

Résultat : 89 contrôles réussis, 1 en échec (CKV_K8S_43), traité à l'étape 5.

### Étape 5 · Contrôles écartés (`.checkov.yaml`)

| Contrôle | Exigence | Justification | Ticket |
|---|---|---|---|
| CKV_AWS_144 | Réplication du bucket dans une autre région | Exports régénérables à la demande depuis la base de données : leur perte n'a pas d'impact durable | SEC-010 |
| CKV2_AWS_62 | Notifications d'événements S3 | Aucun traitement ne réagit aux dépôts d'exports ; les accès sont déjà tracés par la journalisation (CKV_AWS_18) | SEC-011 |
| CKV2_AWS_5 | Groupe de sécurité rattaché à une ressource | La machine d'administration est gérée dans un autre module Terraform, hors du périmètre de cet extrait | SEC-012 |
| CKV_K8S_43 | Image désignée par son empreinte (digest) | L'empreinte n'existe qu'après publication dans le registre ; elle est injectée par le pipeline de déploiement. Le tag `1.0.0` est fixe | SEC-013 |

Limites de ce mécanisme :
- `skip-check` écarte le contrôle pour **toutes** les ressources du dépôt. Une alternative plus ciblée est un commentaire `#checkov:skip=…` directement sur la ressource concernée ;
- `.checkov.yaml` ne permet pas de date d'expiration : le suivi repose sur le ticket et sur la revue des exceptions prévue par `SECURITY-POLICY.md`.

Constat lors de la vérification : en local sous Windows, la commande `checkov -d infra/ -d k8s/` n'affichait que des résultats Terraform. Le log du job `iac` (sous Linux) a été vérifié : il contient bien un résultat Kubernetes (89 réussis, 0 échec). Un contrôle vert n'est fiable que si l'on vérifie ce qu'il a réellement analysé.

### Étape 6 · Contrôle obligatoire

Le job `iac` a été ajouté aux status checks obligatoires de `main`. Lors de cette étape, il est apparu que `sca` et `image-scan` (TP 3) n'avaient pas été enregistrés comme obligatoires ; ils ont été ajoutés en même temps. Six checks sont désormais requis : `build-test`, `sast`, `secrets`, `sca`, `image-scan` et `iac`.

![Status checks obligatoires](screenshots_rapport/tp4_checks.png)

![Pipeline entièrement vert, checks obligatoires](screenshots_rapport/tp4_vert.png)

### avant / après

| Dossier | Avant | Après |
|---|---|---|
| `infra/` (Terraform) | 9 réussis, **12 échecs** | 25 réussis, **0 échec** (3 contrôles écartés et justifiés) |
| `k8s/` (Kubernetes) | 71 réussis, **19 échecs** | 89 réussis, **0 échec** (1 contrôle écarté et justifié) |

---

# Jour 3 · DAST et SBOM 

## TP 5 · Scan DAST de NexaNotes (09/12/2026)

Le DAST (Dynamic Application Security Testing) teste l'application en fonctionnement, en lui envoyant des requêtes comme le ferait un attaquant. Il complète le SAST, qui analyse le code sans l'exécuter. L'outil utilisé est ZAP (Zed Attack Proxy).

### Étapes 1 et 2 · Démarrer NexaNotes et scan ZAP en observation

Le job `dast` (`needs: image-scan`) construit l'image, démarre NexaNotes sur le runner et attend que `/health` réponde, puis lance le scan de base de ZAP (`zap-baseline.py`). L'option `-I` empêche l'échec sur les avertissements : on observe d'abord. Le rapport `zap-report.html` est publié en artefact, avec `if: always()`.

Deux ajouts par rapport à la commande du sujet :
- un dernier appel à `/health` après la boucle d'attente : si l'application ne démarre jamais, le job échoue clairement, au lieu de scanner une application absente et de passer au vert ;
- `chmod a+w` sur le dossier partagé : dans son conteneur, ZAP tourne avec un utilisateur différent de celui du runner, et ne pourrait pas écrire son rapport sans ce droit.

![Job dast en mode observation](screenshots_rapport/tp5_observation.png)

### Étape 3 · Lecture du rapport

Bilan : 0 échec, 3 avertissements, 65 contrôles réussis.

| Règle | Alerte | Risque | Confiance | Correction envisagée |
|---|---|---|---|---|
| 10038 | Content Security Policy (CSP) Header Not Set | Medium | High | En-tête `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` |
| 10063 | Permissions Policy Header Not Set | Low | Medium | En-tête `Permissions-Policy` désactivant caméra, micro et géolocalisation |
| 10049 | Storable and Cacheable Content | Informational | Medium | En-tête `Cache-Control: no-store` |

**Limite constatée : ZAP n'a presque rien exploré.** Toutes les alertes portent sur des pages 404 (`/`, `/robots.txt`, `/sitemap.xml`), et ZAP signale : *Job spider error accessing URL http://localhost:5000 status code returned : 404 expected 200*. Le spider de ZAP découvre les pages en suivant les liens à partir de `/`. Or NexaNotes est une API : la page d'accueil n'existe pas et il n'y a aucun lien à suivre. Les vraies routes (`/notes`, `/notes/search`, `/notes/import`) n'ont donc pas été testées. Le scan de base vérifie les en-têtes HTTP, mais ne teste pas réellement l'API : un job vert ne prouve pas que l'application est sûre. Le scan d'API proposé en bonus (`zap-api-scan.py` avec `openapi.yaml`) répond à cette limite, puisqu'il connaît toutes les routes grâce à la description de l'API.

### Étape 4 · Mode bloquant

Le fichier `rules.tsv` fourni a été placé à la racine du dépôt, et l'option `-c rules.tsv` ajoutée à la commande. Il classe les règles :

| Règle | Action | Problème |
|---|---|---|
| 10038 | FAIL | En-tête CSP absent |
| 10020 | FAIL | En-tête anti-clickjacking absent |
| 10021 | FAIL | En-tête X-Content-Type-Options absent |
| 10010 | WARN | Cookie sans HttpOnly |
| 10036 | WARN | Le serveur révèle sa version |
| 10096 | IGNORE | Divulgation d'horodatage |

L'option `-I` est conservée : elle ignore seulement les avertissements (WARN), les règles FAIL font toujours échouer le scan. Résultat : `FAIL-NEW: 1` (règle 10038), le job `dast` échoue comme attendu. Les règles 10020 et 10021 ne sont pas déclenchées, car elles ne s'appliquent pas aux pages d'erreur, seules pages analysées.

![Job dast en mode bloquant (échec)](screenshots_rapport/tp5_bloquant.png)

### Étape 5 · Correction : en-têtes de sécurité

Une fonction `@app.after_request` dans `create_app` (`app/__init__.py`) ajoute les en-têtes suivants à toutes les réponses, pages d'erreur comprises :

| En-tête | Valeur | Rôle |
|---|---|---|
| Content-Security-Policy | `default-src 'none'; frame-ancestors 'none'` | Interdit tout chargement de ressource et l'affichage dans un cadre (adapté à une API JSON) |
| X-Frame-Options | `DENY` | Protection contre le clickjacking (anciens navigateurs) |
| X-Content-Type-Options | `nosniff` | Empêche le navigateur de deviner le type d'un contenu |
| Permissions-Policy | `camera=(), microphone=(), geolocation=()` | Désactive les fonctions sensibles du navigateur |
| Referrer-Policy | `no-referrer` | N'envoie pas l'adresse d'origine aux autres sites |
| Cache-Control | `no-store` | Interdit la mise en cache des réponses |

Les en-têtes sont définis dans un dictionnaire `SECURITY_HEADERS`. Le test `test_security_headers` vérifie chacun d'eux sur une page normale (`/health`) et sur une page 404, puisque ce sont les pages analysées par ZAP. Résultat : `9 passed`.

Une CSP aussi stricte (`default-src 'none'`) convient parce que NexaNotes ne renvoie que du JSON. Un site avec des pages HTML, du CSS et des scripts nécessiterait une politique plus souple.

Résultat du DAST après correction : `FAIL-NEW: 0`, 2 avertissements non bloquants, 66 contrôles réussis. Le job `dast` repasse au vert.

![Job dast vert après correction](screenshots_rapport/tp5_vert.png)

### Bilan avant / après

| | Observation (étape 2) | Mode bloquant (étape 4) | Après correction (étape 5) |
|---|---|---|---|
| FAIL | 0 | 1 (10038) | **0** |
| WARN | 3 | 2 | 2 |
| PASS | 65 | 65 | 66 |

---

## TP 6 · SBOM de NexaNotes (09/12/2026)

Un SBOM (Software Bill of Materials) est l'inventaire complet des composants livrés : paquets du système, bibliothèques, avec leurs versions et leurs identifiants. Il permet de savoir immédiatement si une nouvelle vulnérabilité concerne le logiciel. Outils utilisés : Syft pour générer le SBOM, au format CycloneDX (JSON), et Grype pour l'analyser.

Sans Docker sur le poste de travail, les étapes 1 à 4 ont été réalisées directement dans le pipeline, dans un job `sbom` (`needs: image-scan`).

### Étape 1 · Génération du SBOM

```
docker build -t nexanotes:1.0.0 .
docker save nexanotes:1.0.0 -o image.tar
docker run --rm -v "$PWD:/work" anchore/syft:v1.38.0 \
  docker-archive:/work/image.tar -o cyclonedx-json=/work/sbom.cdx.json
```

### Étape 2 · Exploration

```
jq '.components | length' sbom.cdx.json
jq -r '.components[] | select(.type=="library") | .purl' sbom.cdx.json | grep pypi
```

**Nombre total de composants : 2 818.** Ce nombre dépasse largement celui des paquets : Syft inventorie aussi les paquets Debian du système et certains fichiers de l'image.

**Paquets Python : 15** (16 lignes, `pip` apparaissant deux fois).

| Paquet | Version | Origine |
|---|---|---|
| flask | 3.1.3 | Déclaré dans `requirements.txt` |
| werkzeug | 3.1.9 | Déclaré |
| pyyaml | 6.0.4 | Déclaré |
| requests | 2.34.2 | Déclaré |
| gunicorn | 27.0.1 | Déclaré |
| blinker | 1.9.0 | Transitif, via Flask |
| click | 8.5.1 | Transitif, via Flask |
| itsdangerous | 2.2.0 | Transitif, via Flask |
| jinja2 | 3.1.6 | Transitif, via Flask |
| markupsafe | 3.0.4 | Transitif de second niveau, via Jinja2 (lui-même dépendance de Flask) |
| certifi | 2026.11.20 | Transitif, via requests |
| charset-normalizer | 3.5.3 | Transitif, via requests |
| idna | 3.21 | Transitif, via requests |
| urllib3 | 2.8.0 | Transitif, via requests |
| pip (×2) | 25.0.1 | Outil d'installation, livré avec Python |

**Bilan : 5 paquets déclarés, 9 dépendances transitives**, soit près des deux tiers des bibliothèques livrées, que personne n'a choisies explicitement.

**Composant surprenant : `pip`, présent deux fois.** Une copie vient du Python système de l'image de base, l'autre de l'environnement virtuel `/opt/venv`. `pip` ne sert qu'à installer des paquets : il est inutile à l'exécution de NexaNotes, mais il est livré en production. Un attaquant qui prendrait le contrôle du conteneur pourrait s'en servir pour installer ses propres outils, et chaque vulnérabilité de pip concerne l'image (6 sont signalées par Grype). Correction proposée : retirer pip de l'image finale.

### Étape 3 · Analyse avec Grype et comparaison avec Trivy

```
docker run --rm -v "$PWD:/work" anchore/grype:v0.104.0 \
  sbom:/work/sbom.cdx.json --fail-on high
```

| Gravité | Lignes | Dont avec un correctif disponible |
|---|---|---|
| Critical | 0 | — |
| High | 57 (16 CVE distinctes) | 0 : toutes marquées `won't fix` par Debian |
| Medium | 68 | 15 |
| Low | 12 | 3 |
| Negligible | 55 | 2 |
| **Total** | **192** | **20** |

Une même CVE apparaît sur plusieurs lignes lorsqu'elle touche plusieurs paquets issus d'un même logiciel (par exemple, les 9 paquets de `util-linux`). Le job échoue à cause des 57 lignes High, alors qu'aucune n'a de correctif.

| | Trivy (`image-scan`) | Grype (`sbom`) |
|---|---|---|
| High ou Critical avec correctif | 0 | 0 |
| High ou Critical sans correctif | Ignorées (`ignore-unfixed: true`) | 57 lignes, comptées et bloquantes |
| Verdict | Vert | Rouge |

**Conclusion : les deux outils ne se contredisent pas.** Aucun ne trouve de vulnérabilité grave corrigeable. La différence vient de leur réglage : Trivy ignore les vulnérabilités sans correctif, Grype les compte. Le résultat dépend autant des options que de l'outil.

Grype apporte deux informations supplémentaires :
- l'interpréteur Python lui-même (`python 3.12.16`) présente 14 vulnérabilités, de gravité Medium au plus, corrigées seulement dans des versions plus récentes de Python : leur correction demanderait une migration de version ;
- `pip 25.0.1` présente 6 vulnérabilités (Medium et Low), corrigées dans des versions plus récentes, ce qui confirme l'intérêt de le retirer de l'image.

La probabilité d'exploitation (EPSS) des vulnérabilités High est inférieure à 1 % pour toutes, ce qui confirme un risque réel faible.

### Étape 4 · Intégration au pipeline

Le job `sbom` génère le SBOM, l'explore, l'analyse et publie `sbom.cdx.json` en artefact (`actions/upload-artifact`, avec `if: always()`).

Pour appliquer la même règle que `SECURITY-POLICY.md` (les vulnérabilités sans correctif ne sont pas bloquantes, mais suivies) et que le job Trivy, l'option `--only-fixed` a été ajoutée à Grype : seules les vulnérabilités High ou Critical corrigeables bloquent le pipeline. Les autres restent visibles dans le log et dans le SBOM publié. Le job `sbom` est vert.

![Pipeline vert avec le job sbom](screenshots_rapport/tp6_vert.png)

### Étape 5 · Épinglage des actions

Les 15 utilisations d'actions du workflow, soit 5 actions différentes (`actions/checkout`, `actions/setup-python`, `github/codeql-action/upload-sarif`, `aquasecurity/trivy-action`, `actions/upload-artifact`), sont épinglées par SHA complet, avec la version en commentaire. Vérification :

```
grep -n "uses:" .github/workflows/ci.yml | grep -v "@[0-9a-f]\{40\}"
```

Cette commande n'affiche rien : aucune action n'est référencée par un simple tag.

Le SHA a été contrôlé avec la commande proposée par le sujet :

```
git ls-remote https://github.com/actions/checkout.git refs/tags/v7.0.1
3d3c42e5aac5ba805825da76410c181273ba90b1        refs/tags/v7.0.1
```

Il correspond exactement à celui du workflow.

Limite : les images Docker utilisées dans le pipeline (`semgrep/semgrep`, `ghcr.io/zaproxy/zaproxy:stable`, `anchore/syft:v1.38.0`, `anchore/grype:v0.104.0`, `ghcr.io/gitleaks/gitleaks:v8.28.0`) ne sont pas des actions, mais présentent le même risque : un tag peut être déplacé. `semgrep/semgrep` et `zaproxy:stable` sont même des tags mouvants par définition. Les épingler par empreinte (`@sha256:…`) apporterait la même protection aux conteneurs.

---
