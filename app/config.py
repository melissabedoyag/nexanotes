import os

DATABASE = os.environ.get("NEXANOTES_DB", "nexanotes.db")
SECRET_KEY = os.environ.get("NEXANOTES_SECRET_KEY", "dev-only-change-me")

# Clé d'accès au service d'export des notes (partenaire "PaperVault")
# TODO : à déplacer dans une variable d'environnement avant la mise en production
PAPERVAULT_API_KEY = "pvk_9f3Kq7LmX2wR8tZ4bN6yH1cV5dJ0sA3e"
