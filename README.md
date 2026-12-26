# API Tasks

API REST de gestion de tâches, écrite en Python avec FastAPI, du code jusqu'au déploiement sur Kubernetes (GKE).

Projet d'apprentissage : il montre le parcours complet d'une application, mais ce n'est pas un service prêt pour la production (voir [Limites](#limites)).

## Ce que fait l'API

- Créer, lire, modifier et supprimer des tâches
- Comptes utilisateurs, connexion par jeton JWT (30 minutes), mots de passe hachés avec Argon2
- Droits : chacun modifie ses propres tâches, un admin peut tout modifier et lui seul peut supprimer
- 22 tests pytest, lancés pendant la construction de l'image Docker : si un test échoue, l'image n'est pas produite

| Méthode | Route | Accès |
|---|---|---|
| GET | `/health` | public |
| POST | `/users` | public (inscription) |
| POST | `/token` | public (connexion) |
| GET | `/users/me` | connecté |
| GET | `/tasks`, `/tasks/{id}` | public |
| POST | `/tasks` | connecté |
| PUT, PATCH | `/tasks/{id}` | propriétaire ou admin |
| DELETE | `/tasks/{id}` | admin |

## Lancer le projet

Il faut Docker avec Docker Compose.

```bash
git clone https://github.com/hnanhe/api-tasks.git
cd api-tasks
cp .env.example .env
```

Remplacer les trois valeurs dans `.env`, puis :

```bash
docker compose up -d --build
```

La documentation interactive est sur <http://localhost:8000/docs>. Pour essayer : créer un compte avec `POST /users`, puis se connecter avec le bouton **Authorize**. Le compte `admin` est créé au premier démarrage, avec le mot de passe `ADMIN_PASSWORD`.

Arrêter avec `docker compose down` (les données sont conservées dans un volume).

## Lancer les tests sans Docker

Avec Python 3.12 :

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest==9.2.0
.venv/bin/pytest
```

Les tests utilisent une base SQLite en mémoire : ils ne touchent jamais aux vraies données.

## Déployer sur Kubernetes

1. Construire l'image et la pousser dans son propre registre.
2. Dans `k8s/api.yaml`, remplacer la ligne `image:` par l'adresse de cette image. Celle du dépôt pointe vers un environnement temporaire.
3. Créer l'espace de noms et le Secret à partir du `.env`, puis déployer :

```bash
kubectl create namespace api-tasks
kubectl -n api-tasks create secret generic api-tasks-secrets --from-env-file=.env
kubectl -n api-tasks apply -f k8s/
```

L'API tourne en deux replicas derrière un Service `LoadBalancer`. PostgreSQL est un StatefulSet avec un disque persistant : si son pod est supprimé, Kubernetes le recrée avec les mêmes données.

## Ce que j'ai appris en simulant une panne

Après un redémarrage de PostgreSQL, l'API renvoyait des erreurs 500 : elle réutilisait des connexions coupées. L'option `pool_pre_ping=True` vérifie chaque connexion avant de s'en servir.

## Limites

- Pas de HTTPS : ne pas exposer l'API sur Internet telle quelle
- Pas de limite sur les tentatives de connexion
- Pas de migrations de base de données ni de sauvegardes
- Pas encore de CI/CD

## Licence

[MIT](LICENSE) : ce code peut être utilisé, modifié et partagé librement, en conservant la mention de copyright.
