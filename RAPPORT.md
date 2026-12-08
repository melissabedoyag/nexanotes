# RAPPORT DevSecOps · NexaNotes

Nom(s) :BEDOYA GARCIA Melissa 
Dépôt GitHub :

TP1 jour 1 12/07/2026 
 Pipeline CI, SAST et secrets

![Fichier ci.yml du workflow](screenshots_rapport/ciyml.png)

Lien de la première exécution verte :
![Premier Test vert dans la pull request](screenshots_rapport/test1.png)

![Echec Test dans le log](screenshots_rapport/test2.png)

![Troisieme Test pipeline de nouveau vert](screenshots_rapport/test3.png)

Capture de la protection de branche :
![Règle de protection de la branche main](screenshots_rapport/ruleset.png)

TP2 jour 1 12/08/2026

ajout des jobs sast (Semgrep) et secrets (Gitleaks).
Les deux jobs doivent échouer : NexaNotes contient volontairement des failles

Étape 2:

![jobs sast et secrets](screenshots_rapport/jobs.png)


Le job `secrets` lance Gitleaks (`ghcr.io/gitleaks/gitleaks:v8.28.0`) sur tout l'historique Git du dépôt.

**Question : pourquoi `fetch-depth: 0` ?**
Par défaut, `actions/checkout` ne récupère que le dernier commit. `fetch-depth: 0` récupère tout l'historique. Un secret supprimé du code reste visible dans les anciens commits : sans l'historique complet, Gitleaks ne le verrait pas.

**Question : pourquoi `--redact` ?**
Cette option masque la valeur des secrets dans le log. Sans elle, le secret détecté s'afficherait en clair dans les logs de GitHub Actions, lisibles par toute personne ayant accès au dépôt (tout le monde si le dépôt est public) : le scan divulguerait lui-même le secret.

### Remarque
La pull request a été fusionnée alors que `sast` et `secrets` étaient en échec, car seul `build-test` était alors un status check obligatoire. Cela montre l'intérêt de l'étape 6 : sans status checks obligatoires, un contrôle de sécurité qui échoue n'empêche pas la fusion.

Etape 3 lire

![Étape 3 : lecture des échecs](screenshots_rapport/erreurs.png)

Etape 4 Correction du code

![Étape 4 : correction](screenshots_rapport/correction.png)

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

Lors d'un premier essai, le fichier `app/routes.py` n'avait pas été enregistré : les 6 tests d'origine passaient, mais les 2 nouveaux tests ont échoué. Ce sont les tests de sécurité qui ont révélé que la faille était toujours présente. Cela montre l'intérêt d'un test de non-régression : les tests fonctionnels seuls ne détectent pas une faille de sécurité.

Etape 5: Traitement du secret `PAPERVAULT_API_KEY`

![Étape 5 : traitement de la clé PAPERVAULT_API_KEY](screenshots_rapport/cle.png)

Gitleaks a détecté la clé `PAPERVAULT_API_KEY`, écrite en dur dans `app/config.py` (ligne 8) et présente dans l'historique Git. La clé est traitée comme réelle : une clé poussée sur un dépôt doit être considérée comme compromise, car elle a pu être copiée.

#### 1. Révocation (étape simulée)

La clé `PAPERVAULT_API_KEY` (valeur masquée) est **révoquée chez le fournisseur PaperVault** le 8 décembre 2026. Elle est désormais inutilisable.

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

La clé n'est plus dans le code : elle est fournie par l'environnement d'exécution (serveur, conteneur, secret du pipeline). Les tests passent toujours : `8 passed`.

#### 3. Déclaration du finding dans `.gitleaksignore`

La clé reste dans l'historique Git, donc Gitleaks échoue toujours. Réécrire l'historique n'apporterait rien, puisque la clé a déjà été publiée et qu'elle est révoquée. Le finding est donc déclaré comme connu et traité dans `.gitleaksignore`, avec son empreinte et un commentaire de justification.

GITLEAKS IGNORE ETAPE

![Étape 5 : GITLEAKIGNORE](screenshots_rapport/vert_gitleaks.png)

Etape 6
Lors de la vérification de l'étape 6, la règle "Require status checks to pass" n'était pas activée : aucun check n'était obligatoire. Elle a été activée avec build-test, sast et secrets

![Étape 6: ](screenshots_rapport/tp2_checks.png.png)

################################################################

12/08/2026
## Jour 2 · Dépendances, image et IaC
- Nombre de CVE HIGH/CRITICAL avant / après (trivy fs, trivy image) :
- Exceptions déclarées (.trivyignore) et justification :
- Contrôles Checkov en échec avant / après, suppressions justifiées :

## Jour 3 · DAST, SBOM et pipeline complet
- Alertes ZAP avant / après :
- SBOM : nombre de composants, dont transitifs ; composant le plus surprenant :
- Branche piège : quel job a arrêté chaque faille ?
- Mini-audit : non-conformités trouvées et corrections proposées :
