# RAPPORT DevSecOps · NexaNotes

Nom(s) :BEDOYA GARCIA Melissa 
Dépôt GitHub :

## Jour 1 · Pipeline CI, SAST et secrets
TP1 jour 1 12/07/2026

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

Findings Semgrep (règle, fichier:ligne, décision, justification) :
Findings Gitleaks (règle, fichier, décision, justification) :


Le job `secrets` lance Gitleaks (`ghcr.io/gitleaks/gitleaks:v8.28.0`) sur tout l'historique Git du dépôt.

**Question : pourquoi `fetch-depth: 0` ?**
Par défaut, `actions/checkout` ne récupère que le dernier commit. `fetch-depth: 0` récupère tout l'historique. Un secret supprimé du code reste visible dans les anciens commits : sans l'historique complet, Gitleaks ne le verrait pas.

**Question : pourquoi `--redact` ?**
Cette option masque la valeur des secrets dans le log. Sans elle, le secret détecté s'afficherait en clair dans les logs de GitHub Actions, lisibles par toute personne ayant accès au dépôt (tout le monde si le dépôt est public) : le scan divulguerait lui-même le secret.

### Remarque
La pull request a été fusionnée alors que `sast` et `secrets` étaient en échec, car seul `build-test` était alors un status check obligatoire. Cela montre l'intérêt de l'étape 6 : sans status checks obligatoires, un contrôle de sécurité qui échoue n'empêche pas la fusion.

Etape 3

Etape 4
correction 1 :  la recherche utilise maintenant une requête paramétrée, et l'application fonctionne toujours.
52-54
  """ rows = db.execute(
        "SELECT * FROM notes WHERE title LIKE ? ORDER BY id",
        (f"%{q}%",),
    ).fetchall()"""

correction 2: l'import utilise maintenant yaml.safe_load et renvoie une erreur 400 si le YAML est invalide.
62
""" try:
        data = yaml.safe_load(request.get_data(as_text=True))
    except yaml.YAMLError:
        abort(400, description="YAML invalide")"""

Correction 3: 

## Jour 2 · Dépendances, image et IaC
- Nombre de CVE HIGH/CRITICAL avant / après (trivy fs, trivy image) :
- Exceptions déclarées (.trivyignore) et justification :
- Contrôles Checkov en échec avant / après, suppressions justifiées :

## Jour 3 · DAST, SBOM et pipeline complet
- Alertes ZAP avant / après :
- SBOM : nombre de composants, dont transitifs ; composant le plus surprenant :
- Branche piège : quel job a arrêté chaque faille ?
- Mini-audit : non-conformités trouvées et corrections proposées :
