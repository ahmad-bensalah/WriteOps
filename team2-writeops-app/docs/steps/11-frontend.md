# Étape 11 — Le site web (Next.js) (handbook §16)

Découpée en 5 parties : **11.1 base + connexion** · 11.2 tableau de bord · 11.3 nouvel article + direct
· 11.4 éditeur · 11.5 relecture + historique.

---

## 11.1 — Le design, la connexion, le profil

> **En simple**
> Le site est une application Next.js séparée (`web/`, port **3001**). Il ne parle qu'à notre API.
> Toutes les couleurs et polices sont dans **un seul fichier**. La connexion utilise les cookies
> que l'API crée déjà (étape 3) : le JavaScript du navigateur ne voit jamais le token.

**L'histoire :** Sara ouvre `/dashboard` → pas connectée → elle arrive sur `/login?next=/dashboard`
→ elle se connecte → retour sur `/dashboard` → elle ouvre son profil → « Se déconnecter » → `/login`.

**À retenir (présentation) :**
1. **Un proxy** : le navigateur appelle `localhost:3001/api/...`, Next.js transmet à FastAPI
   (`localhost:8000`). Même adresse ⇒ les cookies marchent, pas de problème CORS, et le direct (SSE)
   pourra utiliser le cookie.
2. **Tokens dans des cookies httpOnly** : un script malveillant ne peut pas les lire. Le token d'accès
   dure 15 min ; quand il expire, `api.ts` appelle `/auth/refresh` **une fois** et rejoue la requête.
3. **Un design system** : 3 polices, une palette de gris chauds + un bleu « encre », zéro dégradé.

### Le design

| Choix | Valeur | Pourquoi |
|---|---|---|
| Police interface | **IBM Plex Sans** | sérieuse, très lisible en petit, ne fait pas « template » |
| Police des articles | **Source Serif 4** | un texte de journal se lit mieux en serif |
| Police des identifiants | **IBM Plex Mono** | ids, chiffres alignés |
| Fond | gris chaud `#f7f6f3` (papier), cartes blanches | calme, on lit longtemps |
| Texte | `#1c1b19` / `#4a4740` / `#7a766c` | 3 niveaux : principal, secondaire, indice |
| Action (boutons, liens) | bleu encre `#1f4e79` | une seule couleur d'action = on sait où cliquer |
| Danger | rouge `#b42318` | seulement pour supprimer / se déconnecter (+ le point du logo) |
| Formes | bordures fines, coins 6 px, pas d'ombre, pas de dégradé | look « outil pro », pas « site généré » |

Les polices sont chargées par `next/font` : servies par notre serveur, pas d'appel à Google depuis
le navigateur, pas de « saut » de texte au chargement.

### Fichiers

| Fichier | Quoi | Pourquoi |
|---|---|---|
| `web/app/globals.css` | **toutes** les couleurs, polices, rayon (Tailwind v4 `@theme`) | changer le look = changer un seul fichier |
| `web/app/layout.tsx` | charge les 3 polices, titre du site | commun à toutes les pages |
| `web/next.config.ts` | `rewrites` : `/api/*` → FastAPI | même adresse pour le site et l'API |
| `web/lib/api.ts` | `api()` : appels, erreurs RFC 9457, refresh automatique ; `login`, `getMe`, `logout` | le **seul** endroit qui appelle l'API |
| `web/lib/auth.tsx` | `AuthProvider` + `useAuth()` : l'utilisateur connecté pour toutes les pages | sinon → `/login?next=...` |
| `web/lib/roles.ts` | ce que chaque rôle peut faire, initiales | affiché dans le profil |
| `web/components/ui.tsx` | Button, Field, Badge, Avatar, Logo, Alert | même look partout |
| `web/components/app-shell.tsx` | barre latérale (menu + utilisateur + déconnexion), titre de page | le cadre des pages connectées |
| `web/app/login/page.tsx` | page de connexion (+ comptes de démo en dev) | |
| `web/app/(app)/layout.tsx` | toutes les pages du dossier `(app)` exigent une connexion | `(app)` n'apparaît pas dans l'URL |
| `web/app/(app)/profile/page.tsx` | nom, email, rôle, droits, déconnexion | |
| `web/app/(app)/dashboard/page.tsx` | cadre vide (la liste arrive en 11.2) | |
| `web/app/page.tsx` | **page d'accueil publique** (`/`) : présentation du produit | ce qu'on voit avant de se connecter |
| `web/components/product-preview.tsx` | aperçu de l'éditeur dessiné en HTML (pas une image) | net à toute taille, mêmes couleurs que l'app |

**Détails à connaître :**
- Après connexion / déconnexion : **rechargement complet** de la page. Next.js 16 garde en mémoire les
  pages visitées (« Activity ») ; recharger garantit qu'aucune donnée de l'ancien utilisateur ne reste.
- `?next=` n'accepte que nos pages (commence par `/`, pas `//`) : pas de redirection vers un autre site.
- Même message pour « email inconnu » et « mauvais mot de passe » (l'API le fait déjà, étape 3).

### Vérification (2026-12-08, navigateur)

| Test | Résultat |
|---|---|
| `/dashboard` sans connexion | → `/login?next=/dashboard` ✅ |
| Mauvais mot de passe | « Wrong email or password. » ✅ |
| Connexion Sara | → `/dashboard`, « Welcome back, Sara. » ✅ |
| Profil (rechargement complet) | session gardée par le cookie ✅ |
| Déconnexion puis `/dashboard` | → `/login` ✅ |
| Karim sur mobile (375 px) | barre du haut, rôle Editor, retour sur `/profile` ✅ |
| `npx tsc --noEmit`, `npm run lint` | 0 erreur ✅ |

### Lancer

```bash
make dev-up && make api      # l'API sur :8000
make web-install             # une fois
make web                     # http://localhost:3001
```

### La page d'accueil (`/`)

Une page de **produit professionnel** : on montre le produit (des écrans dessinés en HTML), pas des
icônes et des phrases génériques. Pas de prix, pas d'essai gratuit : seulement ce que l'app fait vraiment.
Fichiers : `app/page.tsx`, `components/home-live.tsx` (l'écran animé), `components/home-visuals.tsx`.

| Section | Contenu |
|---|---|
| En-tête | logo, Product / How it works / FAQ, « Log in », « Get started » |
| Hero | « The newsroom desk that checks its own work. » + l'écran **animé** de l'app |
| How it works | 4 étapes : Submit → Research → Draft and check → Review |
| What goes in / What comes out | le communiqué brut (faits soulignés) → l'article approuvé avec ses sources |
| 01 Research | requêtes réécrites + résultats classés avec score (étape 7) |
| 02 Verify | chaque affirmation : Supported / Unverified / Contradicted (étape 8) |
| 03 Review | Generated / Edited / Published + diff + Approve (étape 9) |
| Editorial standards (fond encre) | « Five rules the desk never breaks » : 5 règles numérotées, chacune vraie dans le code |
| FAQ, appel final, pied de page | questions en `<details>` (sans JavaScript) |

#### Les 5 règles (section « Editorial standards »)

| # | Règle | Où c'est dans le code |
|---|---|---|
| 01 | Pas de publication sans éditeur | rôles + machine d'états (étapes 3 et 9) |
| 02 | Chaque affirmation est vérifiée | nœud `fact_check` (étape 8) |
| 03 | Chaque source est montrée | liens des passages RAG (étape 7) |
| 04 | Rien n'est écrasé | 3 versions + `created_by` (étape 9) |
| 05 | Le bureau ne s'arrête pas | repli entre fournisseurs IA + reprise par checkpoint (étapes 6 et 8) |

Elle remplace les 4 grands chiffres (style « modèle ») et la bande des technologies, retirées à la
demande : une page produit présente ce que l'outil garantit, pas sa pile technique.

#### L'écran animé (`LiveScreen`)

Il rejoue le vrai parcours d'un article, en boucle (~10 s) :

| Phase | Ce qu'on voit | Vraie partie du projet |
|---|---|---|
| Research | « Searching your archive… » | RAG (étape 7) |
| Writing | le texte apparaît mot par mot, avec un curseur | flux SSE (étape 10) |
| Fact-checking | chaque affirmation : Checking… → Supported / Unverified | fact_check (étape 8) |
| Ready for review | le bouton Approve s'allume | revue de l'éditeur (étape 9) |

- Une seule horloge (`tick`, toutes les 70 ms) calcule tout : mots visibles, affirmations vérifiées, phase.
- Le serveur affiche l'état **final** : la page est complète sans JavaScript.
- « Réduire les animations » (réglage du système) → l'écran reste fixe.
- Un brouillon invisible garde la hauteur fixe : la page ne saute pas pendant l'animation.

**Apparition au défilement** : classe `.reveal` dans `globals.css`, en CSS pur
(`animation-timeline: view()`). Si le navigateur ne la connaît pas, rien n'est caché.

C'est une page **statique** : Next.js la construit une fois et la sert instantanément.

### Connexion et inscription : le design

Les deux pages partagent `components/auth-panel.tsx` (`AuthLayout`) :

| Zone | Contenu |
|---|---|
| Gauche (grand écran) | fond encre + grille de points, titre, un article qui avance : Research ✓, Draft ✓, Fact-check (en cours), Editor review |
| Haut droite | lien vers l'autre page (« Create an account » / « Sign in ») |
| Centre droite | le formulaire (champs de 44 px, focus bleu) |
| Bas droite | « Secure sign-in » (cookies protégés) |

- `components/password-field.tsx` : mot de passe avec bouton œil (afficher / cacher).
- Inscription : barre de force du mot de passe (Too short / Fair / Good / Strong). Seuls les
  8 caractères sont obligatoires (l'API vérifie aussi).
- Connexion (développement seulement) : 4 cartes de comptes démo. Un clic remplit l'email ;
  le mot de passe est `DEMO_USER_PASSWORD` dans le `.env` de l'API (jamais dans le code web).

### L'inscription (`/signup`)

| Partie | Fichier | Rôle |
|---|---|---|
| API | `api/app/routers/auth.py` → `POST /api/v1/auth/register` | crée le compte, pose les cookies (connecté tout de suite) |
| Schéma | `api/app/schemas/auth.py` → `RegisterIn` | email valide, nom 2–200, mot de passe 8–128 |
| Base | `api/app/repositories/users.py` → `create()` | email en minuscules |
| Web | `web/app/signup/page.tsx` | formulaire nom / email / mot de passe |

Règles de sécurité :

- Un nouveau compte est **toujours journaliste**. Un champ `role` envoyé est ignoré.
  Éditeur ou admin : seulement par un admin.
- Email déjà utilisé → **409**. Mauvais email ou mot de passe court → **422**.
- `ALLOW_SIGNUP=false` ferme l'inscription → **403**.

Tests : `tests/integration/test_signup.py` (5 tests). Vérifié dans le navigateur le 2026-12-08 :
inscription → `/dashboard` → le profil affiche « Journalist ».

La page de connexion a un lien « Create an account », la page d'inscription un lien « Sign in ».


## 11.2 — Le tableau de bord (`/dashboard`)

La liste des articles (handbook §16.1 « Dashboard: my articles »).
Fichiers : `web/app/(app)/dashboard/page.tsx`, `web/lib/status.ts`, `listArticles()` dans `web/lib/api.ts`.

| Partie | Ce qu'on voit |
|---|---|
| En-tête | la date, « Good morning, Sara », bouton « New article » |
| 4 compteurs | cliquables : ils filtrent la liste |
| Onglets | All · In progress · Drafts · In review · Done · Failed (avec le nombre) |
| Recherche | par titre ou rubrique (dans le navigateur) |
| Tableau | titre, rubrique · langue · fin de l'id, badge de statut, créé, mis à jour |
| Bas du tableau | nombre d'articles, « Updating automatically » si un article est en cours |

**Qui voit quoi** (la règle est dans l'API, pas dans le navigateur) :

| Rôle | Liste | Premier compteur |
|---|---|---|
| Journaliste | ses articles | « Needs your action » (brouillons + changements demandés) |
| Éditeur / admin | tous les articles | « Waiting for review » |
| Prompt reviewer | aucun accès (pas d'appel à l'API) | message « Articles are not part of your role » |

**Les 8 statuts** (`lib/status.ts`) : Queued, Writing, Draft ready, Changes requested, In review,
Approved, Published, Failed. Chaque statut a une couleur et un groupe (= onglet).

**Mise à jour en direct** : si un article est `QUEUED` ou `GENERATING`, la liste est rechargée toutes
les 4 s (pas quand l'onglet est caché). Le texte mot par mot, lui, sera dans la vue de l'article (11.3).

**Simple** : un seul appel (`size=100`), filtres et recherche dans le navigateur. Pas de pagination
dans l'interface pour l'instant.

**Vérifié (2026-12-08, navigateur)** : Karim (éditeur, 5 articles), Ali (journaliste, 0 → écran
« Your desk is ready »), Sara (journaliste, 5, mobile), Lina (prompt reviewer, message). Onglets et
recherche testés.


## 11.3 — Nouvel article et vue en direct

Handbook §16.1 : « New article » puis « Generation view: live SSE draft + node progress ».

| Page | Fichier | Rôle |
|---|---|---|
| `/articles/new` | `web/app/(app)/articles/new/page.tsx` | titre, rubrique, langue (en/fr/ar), longueur (300/600/900 mots), texte du communiqué |
| `/articles/{id}` | `web/app/(app)/articles/[id]/page.tsx` | vue en direct, puis l'article fini |
| hook | `web/lib/useArticleStream.ts` | écoute le flux SSE (le nom vient du handbook) |

**Le parcours :**

1. « Generate draft » → `POST /api/v1/press-releases` → **202** tout de suite (avec une
   `Idempotency-Key` : un double clic ne crée pas deux articles).
2. On ouvre `/articles/{id}`. Tant que le statut est `QUEUED` ou `GENERATING` :
   - à gauche, les 5 étapes de l'agent : Facts, Research, Draft, Fact-check, Editorial check
     (événements `node`) ;
   - à droite, le texte qui arrive mot par mot (événements `token`), avec un curseur.
3. Événement `done` → la page relit l'article et affiche : le texte, le panneau **Fact-check**
   (compteurs Supported / No evidence / Contradicted + chaque affirmation et sa source) et l'onglet
   **Press release** (le texte d'origine).
4. `FAILED` → la raison + bouton « Try again » (`POST /retry`).

**Sécurité si le flux est perdu** : la page relit aussi l'article toutes les 5 s pendant la génération.
Si on arrive en retard, une étape est marquée faite dès qu'une étape suivante a commencé.

**Le bug trouvé et corrigé** : Next.js compresse (gzip) ses réponses. Le gzip **garde** les morceaux
du flux SSE jusqu'à ce que son tampon soit plein : mesuré, 0 événement en 16 s dans le navigateur
(curl sans gzip : tout arrivait). Correction : `compress: false` dans `next.config.ts`. En production,
le proxy devant l'app compresse les pages, mais pas `text/event-stream` (décision 14, pour l'équipe 4).

**Vérifié (2026-12-08)** : communiqué soumis depuis le navigateur → étapes cochées en direct → texte
mot par mot → article final avec fact-check. Les 3 articles de test de mesure ont été supprimés.

## 11.4 — L'éditeur (modifier, réécrire, voir les changements)

Handbook §16.1 : « Editor: draft, fact-check panel, related news, diff view ».
Tout est sur la même page `/articles/{id}`, une fois le brouillon prêt. **Rien à changer côté API** :
les endpoints existaient depuis l'étape 4 et l'étape 8.

| Fichier | Quoi | Pourquoi |
|---|---|---|
| `web/app/(app)/articles/[id]/page.tsx` | boutons **Read / Edit / Changes** + **Rewrite with AI** + onglet **Related news** | l'écran « Editor » du handbook |
| `web/lib/api.ts` | `saveDraft`, `regenerateArticle`, `getVersions`, `searchNews` | le seul endroit qui appelle l'API |
| `web/lib/diff.ts` | `wordDiff(avant, après)` : diff mot à mot (LCS), ~40 lignes | la vue « Changes » (pas de librairie : facile à expliquer) |
| `web/lib/useArticleStream.ts` | remet le texte à zéro quand un nouveau run commence | sinon, après « Rewrite », l'ancien texte restait avant le nouveau |

**Les 4 actions :**

| Action | Appel API | Règle |
|---|---|---|
| **Edit** → « Save changes » | `PATCH /articles/{id}/draft` + `If-Match: "<lock_version>"` | crée une **nouvelle** version `edited` ; l'IA garde la sienne |
| **Changes** | `GET /articles/{id}/versions` | dernier brouillon IA (`generated`) comparé au texte actuel : vert = ajouté, rouge barré = enlevé |
| **Rewrite with AI** | `POST /articles/{id}/regenerate` `{instructions}` → **202** | statut `QUEUED`, la page repasse en direct ; le graphe reprend à `write` |
| **Related news** (onglet) | `GET /retrieval/search?q=<titre>` | la même recherche RAG que l'agent (étape 9) ; Qdrant arrêté → « archive offline » |

**Qui peut faire quoi** (règles de l'API, la page les suit) :
- Edit et Rewrite : seulement le **propriétaire** de l'article (ou un admin), et seulement en
  `DRAFT_READY`, `IN_REVIEW` ou `CHANGES_REQUESTED`. Après approbation, le texte est figé.
- Un éditeur qui ouvre l'article d'un journaliste voit Read et Changes, sans Edit.

**If-Match, c'est quoi ?** Chaque article a un numéro `lock_version` qui augmente à chaque changement.
La page renvoie le numéro qu'elle a lu. Si quelqu'un a changé l'article entre-temps, l'API répond
**412** au lieu d'écraser son travail. La page dit alors : « copiez votre texte, rechargez ».

**Le diff (LCS)** : on coupe les deux textes en mots, on cherche la plus longue suite de mots
communs ; ce qui n'est que dans l'ancien est « enlevé », ce qui n'est que dans le nouveau est « ajouté ».
Exemple vérifié : « signed by **five** countries » → « signed by **four** countries » donne
`five` enlevé, `four` ajouté, le reste identique.

**Vérifié (2026-12-08)**, via le proxy du site (`:3001`), comme le navigateur :

| Test | Attendu | Résultat |
|---|---|---|
| PATCH sans If-Match | 428 | 428 |
| PATCH avec un vieux numéro | 412 | 412 |
| PATCH par l'éditeur (pas propriétaire) | 403 | 403 |
| PATCH par la journaliste, bon numéro | 200, version `edited` | 200, `generated → edited` |
| Même PATCH une 2e fois (numéro périmé) | 412 | 412 (pas d'écrasement silencieux) |
| Rewrite « Shorter: about 150 words » (vrai worker, modèles gratuits) | 202 → nouveau `generated` | 202 `QUEUED` → `GENERATING` (3 s) → prêt en 12 s ; versions `generated → edited → generated` |
| Related news « miners pension » | articles gov.uk | 1er : « Chancellor ends decades-long injustice for former miners… » |
| Related news « Sfax desalination… » | liste vide | vide : l'archive n'a que des news UK, le reranker écarte le hors-sujet |
| `tsc` + `eslint` | 0 erreur | 0 erreur |

### Correction RAM (2026-12-08) : l'API a été tuée par Linux

**Ce qui s'est passé** : `Out of memory: Killed process (python) 4,1 Go` à 12:27. L'API avait chargé les
modèles du RAG (pour « Related news »), puis le worker les a chargés aussi (étape Research). Chaque
processus a sa propre copie : 14 Go pleins.

**La cause** : ONNX Runtime (le moteur des modèles) garde une réserve de mémoire, l'*arena*, qui grandit
à chaque recherche et n'est jamais rendue.

**La correction** : `enable_cpu_mem_arena=False` dans `rag/embeddings.py` et `rag/rerank.py`
(option prévue par fastembed).

| Mesure (1 question + 30 textes à classer, 3 fois) | Avant | Après |
|---|---|---|
| Modèles chargés | 2 671 Mo | 2 671 Mo |
| Après la 3e recherche (reste en mémoire) | **5 651 Mo** | **2 684 Mo** |
| Pic pendant une recherche | 5 649 Mo | 4 084 Mo |
| Temps d'une recherche | ~12 s | ~13 s |
| Résultats (vecteurs, scores) | — | identiques (différence 0) |

Pour Kubernetes : un pod qui charge les modèles (worker, API) doit avoir une limite d'environ **4,5 Go**.

## 11.5 — Relecture, publication, feedback, historique

Handbook §16.1 : « Review: approve / request changes / rate » et « Article history + versions » ;
§16.2 : feedback structuré (note 1–5 + tags + texte final).

| Fichier | Quoi | Pourquoi |
|---|---|---|
| `web/app/(app)/articles/[id]/page.tsx` | carte **Review** + carte **Rate the AI draft** + lien **History** | l'écran « Review » du handbook |
| `web/app/(app)/articles/[id]/history/page.tsx` | page **historique** : toutes les versions + diff avec la précédente | l'écran « Article history + versions » |
| `web/components/diff-text.tsx` | affichage du diff, partagé (Changes + historique) | un seul code pour le même affichage |
| `web/lib/api.ts` | `reviewArticle`, `publishArticle`, `giveFeedback`, `CORRECTION_TAGS` | le seul endroit qui appelle l'API |
| `api/alembic/versions/e3c5a7b9d1f2_article_review_note.py` | colonne `articles.review_note` | **seul changement API** : le commentaire de l'éditeur n'était que dans l'événement Kafka, la journaliste ne pouvait pas le lire |

**Le parcours (vérifié le 2026-12-08 via le proxy `:3001`) :**

| # | Qui | Action | Résultat |
|---|---|---|---|
| 1 | Sara (journaliste) | Approve | **403** (T2-AC6) |
| 2 | Karim (éditeur) | Request changes + « Please add who financed the plant. » | `CHANGES_REQUESTED` |
| 3 | Sara | ouvre l'article | voit le commentaire dans la carte Review |
| 4 | Sara | Edit → Save | retour en `IN_REVIEW` |
| 5 | Karim | Publish trop tôt | **409** |
| 6 | Karim | Approve | `APPROVED` (**200**, T2-AC6) |
| 7 | Sara | Publish | **403** |
| 8 | Karim | Publish | `PUBLISHED` + version `published` |
| 9 | Sara | feedback note 0 | **422** |
| 10 | Sara | feedback 4/5 + `missing_info`, `style` | **201** |
| 11 | — | historique | `generated(231w) → edited(237w) → published(237w)` |

**Les règles** (c'est l'API qui décide, la page cache seulement les boutons) :
- Approve / Request changes : éditeur ou admin, seulement en `IN_REVIEW`. « Request changes » demande
  un commentaire (règle de la page : la journaliste doit savoir quoi corriger).
- Publish : éditeur ou admin, seulement en `APPROVED`.
- Feedback : dès qu'il y a un brouillon (journaliste propriétaire, éditeur, admin). Plusieurs envois possibles.
- Un éditeur ne peut pas relire un brouillon que la journaliste n'a pas encore ouvert (`DRAFT_READY`) :
  la carte l'explique.
- Les tags suggérés automatiquement (classifieur de l'équipe 4) arrivent à l'étape 12.

Tests : nouveau test `test_request_changes_keeps_the_editors_note` ; **148 tests verts**.

## Profil (refait)

| Bloc | Contenu |
|---|---|
| Newsroom pass | bandeau encre, initiales, nom, email, rôle, accès, ID avec bouton « Copy » |
| Your desk / The newsroom | articles, brouillons, en revue, publiés (+ lien vers la liste) |
| Permissions | tableau des 7 actions × 4 rôles, votre colonne en bleu (mêmes règles que l'API) |
| Session | cookies protégés, accès renouvelé toutes les 15 min, jusqu'à 7 jours, « Sign out » |
