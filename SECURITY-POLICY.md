# Politique de gestion des vulnérabilités · NexaNotes

Date : 08/12/2026 

## Seuils appliqués par le pipeline

| Criticité | Dans le pipeline (bloquant / informatif) | Délai de correction | Exception possible (qui valide ?) |
|---|---|---|---|
| Critical | **Bloquant** : `sca` et `image-scan` (Trivy, si un correctif existe), `sast` (Semgrep, gravité ERROR). Tout secret détecté par `secrets` (Gitleaks) est bloquant, quelle que soit sa criticité. | 7 jours. Secret exposé : révocation sous 24 h. | Oui, exceptionnelle. Validée par le responsable sécurité. Durée maximale : 30 jours. |
| High | **Bloquant** : `sca` et `image-scan` (Trivy, si un correctif existe), `sast` (Semgrep, gravité ERROR). | 30 jours | Oui. Validée par le responsable sécurité. Durée maximale : 90 jours. |
| Medium | **Informatif** : non bloquant. Les jobs Trivy filtrent sur `CRITICAL,HIGH` ; ces vulnérabilités sont revues lors d'un scan complet mensuel. | 90 jours | Oui. Validée par le tech lead. |
| Low | **Informatif** : non bloquant, revu lors du scan complet mensuel. | 180 jours, ou à la prochaine montée de version | Oui. Validée par le tech lead. |
| CISA KEV / EPSS élevé | **Traité comme Critical**, quelle que soit sa criticité affichée. Vérification manuelle à la revue des résultats (non automatisée dans le pipeline actuel). | 72 heures | Non, sauf mesure compensatoire validée par le responsable sécurité. Durée maximale : 7 jours. |

Vulnérabilités sans correctif disponible (`ignore-unfixed: true`) : non bloquantes, mais suivies dans un ticket et réévaluées à chaque scan. Une mesure compensatoire est mise en place si la criticité est Critical ou High.

## Exceptions

**Où sont-elles déclarées ?** Dans le dépôt, à côté du contrôle concerné, et jamais en désactivant le contrôle :
- vulnérabilités (Trivy) : `.trivyignore` ;
- secrets (Gitleaks) : `.gitleaksignore`, avec l'empreinte (fingerprint) du finding ;
- code (Semgrep) : commentaire `# nosemgrep: <identifiant-de-règle>` sur la ligne concernée ;
- infrastructure (Checkov) : `.checkov.yaml`.

**Quelles informations sont obligatoires ?** Chaque exception est accompagnée d'un commentaire qui précise :
- l'identifiant (CVE, règle, empreinte) ;
- la justification (pourquoi la correction est impossible ou non pertinente, et la mesure compensatoire) ;
- le responsable ;
- le ticket de suivi ;
- la date d'expiration (`exp:AAAA-MM-JJ` dans `.trivyignore`).

L'exception est ajoutée par une pull request relue et approuvée par la personne qui valide (voir le tableau).

**Que se passe-t-il à leur expiration ?** L'exception cesse de s'appliquer : le job concerné échoue de nouveau et bloque la fusion. L'équipe doit alors corriger la vulnérabilité ou renouveler l'exception, avec une nouvelle justification et une nouvelle validation. Une exception sans date d'expiration est refusée.

## Interdits

- Écrire un secret (clé, mot de passe, jeton) en clair dans le code, la configuration ou l'historique Git.
- Désactiver ou contourner un contrôle de sécurité : supprimer un job, ajouter `continue-on-error: true`, retirer `exit-code` ou `--error`, élargir un filtre de gravité pour faire passer un finding.
- Pousser directement sur `main`, forcer un push (`push --force`) ou fusionner sans que les status checks obligatoires soient verts.
- Déclarer une exception sans justification, sans responsable, sans ticket ou sans date d'expiration.
- Utiliser une action GitHub non épinglée par SHA, ou une image de base non versionnée (`latest`).
- Exécuter un conteneur en tant que `root`.

## Responsabilités

| Rôle | Responsabilités |
|---|---|
| Développeur | Corrige les vulnérabilités dans les délais, ouvre le ticket de suivi, propose les exceptions par pull request. |
| Tech lead | Relit et approuve les pull requests, valide les exceptions Medium et Low. |
| Responsable sécurité | Valide les exceptions Critical, High et KEV, revoit les exceptions arrivées à expiration, met à jour cette politique au moins une fois par an. |
| Équipe DevOps | Maintient le pipeline et les outils (Trivy, Semgrep, Gitleaks, Checkov), met à jour les actions épinglées et l'image de base. |
