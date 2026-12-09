# Mon portefeuille (aide à la décision, charia stricte)

Application personnelle. Elle propose, Sophie décide : aucun ordre n'est passé automatiquement,
aucune connexion à BoursoBank, aucun montant envoyé à l'IA.

## Étapes
- **V1** : portefeuille, filtre charia, purification, duel avec l'ETF islamique, journal.
- **V2** (ici) : projections (horizon réglable, versements mensuels, frais, flat tax, choc euro/dollar),
  signaux expliqués par l'historique de chaque titre, actualité par titre (lecture par Claude si
  ANTHROPIC_API_KEY est dans les secrets), titres « à sortir ».
- V3 : actualité de 7 h (heure de Dubaï) par e-mail.

## Lancer en local
```
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # puis mettre un mot de passe
streamlit run streamlit_app.py
pytest            # tous les calculs sont testés
```
Sans DATABASE_URL, les données vont dans un fichier local `portefeuille.db`.

## En ligne (gratuit)
1. Dépôt GitHub **privé**.
2. Supabase (région Europe) : créer un projet, copier l'URL de connexion « pooler ».
3. Streamlit Community Cloud : déployer `streamlit_app.py`, coller les secrets
   (APP_PASSWORD, DATABASE_URL), et restreindre l'accès à l'adresse e-mail de Sophie.
