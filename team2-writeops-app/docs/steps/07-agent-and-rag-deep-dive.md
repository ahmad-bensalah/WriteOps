# L'agent (LangGraph) et le RAG (Qdrant) — explication approfondie

> Handbook : §11 (LangGraph), §12 (workflow de l'agent), §13 (sorties structurées, outils, retries), §14 (RAG).
> Étapes concernées : **7** (agent), **8** (worker + validation humaine), **9** (RAG).
> Mots inconnus : voir le [Glossaire](glossary.md).

**Exemple fil rouge :** Sara, journaliste, envoie un communiqué :
*« La Tunisie et l'Italie signent un accord de 200 M€ pour un câble électrique de 500 MW. »*

> 🆕 **Nouveau : la [PARTIE 0](#partie-0--lagent-en-schémas-partie-par-partie) explique l'agent avec 15 schémas.**

**À retenir (pour la présentation) :**
1. Un **workflow agentique** (graphe) et non un agent libre : chemin contrôlé, coût borné, testable.
2. Un agent **durable** : checkpoint Postgres après chaque étape → reprise après crash et pause humaine de plusieurs jours.
3. Un **RAG avancé** : hybride (dense + BM25) → rerank → citations, **mesuré** (hit@6, MRR), et relié au fact-check.

---

# PARTIE 0 — L'agent en schémas (partie par partie)

> Lis les schémas dans l'ordre : du plus général (0.1) au plus détaillé (0.12).
> Chaque schéma a une légende « Ce qu'il faut comprendre ».
> Pour les voir dessinés : ouvre ce fichier dans VS Code avec l'aperçu Markdown (Ctrl+Shift+V),
> ou sur GitHub.

## 0.1 Vue d'ensemble : qui parle à qui

```mermaid
flowchart LR
    J[Journaliste Sara] -->|soumet le communiqué| API[API FastAPI]
    API -->|événement dans l'outbox| K[(Kafka / Redpanda)]
    K -->|press-release.received| W["Worker<br/>agent/worker.py"]
    W -->|lance| G["Graphe LangGraph<br/>agent/graph.py"]
    G --> N["7 nœuds<br/>agent/nodes/"]
    N -->|appels LLM| L["LiteLLM<br/>Groq → OpenRouter → NIM"]
    N -->|charge les prompts| P["prompts/*.yaml"]
    N -->|recherche| R[(Qdrant<br/>étape 9)]
    G -->|sauvegarde après chaque nœud| CK[(Postgres<br/>checkpoints)]
    W -->|brouillon, affirmations, exécution| DB[(Postgres<br/>tables de l'app)]
```

**Ce qu'il faut comprendre :** l'API ne fait **pas** tourner l'IA. Elle écrit un événement.
Le **worker** le lit et lance le **graphe**. Le graphe fait travailler les **nœuds**, qui utilisent
3 ressources : le LLM, les prompts et la recherche. Postgres sert deux fois : pour les
**sauvegardes du graphe** et pour les **tables de l'application**.

---

## 0.2 Le graphe complet (les 7 nœuds et les 2 carrefours)

```mermaid
stateDiagram-v2
    [*] --> extract
    extract --> research
    research --> write
    write --> fact_check
    fact_check --> editorial
    editorial --> write: problèmes ET moins de 2 écritures
    editorial --> human_review: OK, ou déjà 2 écritures
    human_review --> finalize: approve
    human_review --> write: regenerate (+ instructions)
    finalize --> [*]

    note right of human_review
        PAUSE (interrupt)
        le graphe dort dans Postgres
    end note
```

**Ce qu'il faut comprendre :** le chemin est **dessiné à l'avance** (`agent/graph.py`).
Le LLM travaille *dans* les nœuds, mais il ne choisit **jamais** le chemin.
Il y a 2 carrefours :
- après `editorial` : on corrige (retour à `write`) ou on passe à l'humain ;
- après `human_review` : on finalise, ou on réécrit si le journaliste le demande.

---

## 0.3 Le dossier (state) qui passe de nœud en nœud

```mermaid
flowchart LR
    S0["State de départ<br/>article_id, source_text,<br/>target_length_words"] --> E[extract]
    E -->|"renvoie {facts, entities}"| S1["State + facts"]
    S1 --> R[research]
    R -->|"renvoie {retrieved_chunks}"| S2["State + chunks"]
    S2 --> W[write]
    W -->|"renvoie {draft, revision_count}"| S3["State + draft"]
    S3 --> F[fact_check]
    F -->|"renvoie {claims}"| S4["State + claims"]
    S4 --> ED[editorial]
    ED -->|"renvoie {editorial_issues}"| S5["State complet"]
```

**Ce qu'il faut comprendre :** chaque nœud **lit tout le dossier**, mais ne renvoie **que ce qu'il
change**. LangGraph fusionne ce petit morceau dans le dossier.

### Les reducers : remplacer ou ajouter ?

```mermaid
flowchart TB
    subgraph REMPLACER["Case normale : la nouvelle valeur REMPLACE"]
        D1["draft = brouillon 1"] -->|"write renvoie brouillon 2"| D2["draft = brouillon 2"]
    end
    subgraph AJOUTER["Case avec operator.add : la nouvelle valeur S'AJOUTE"]
        W1["warnings = [avertissement A]"] -->|"un autre nœud renvoie [B]"| W2["warnings = [A, B]"]
    end
```

**Ce qu'il faut comprendre :** `draft` est **remplacé** (on veut le dernier brouillon).
`warnings`, `errors` et `llm_calls` sont **accumulés** (on veut tout garder).

---

## 0.4 State ou Context : ce qui est sauvegardé, et ce qui ne l'est pas

```mermaid
flowchart LR
    subgraph STATE["ArticleState : les DONNÉES"]
        direction TB
        s1[source_text]
        s2[facts]
        s3[draft]
        s4[claims]
        s5[llm_calls]
    end
    subgraph CONTEXT["AgentContext : les OUTILS"]
        direction TB
        c1[llm]
        c2[prompts]
        c3[retriever]
        c4["tracker (coût)"]
        c5[on_token / on_finalize]
    end
    STATE -->|sauvegardé après chaque nœud| PG[(Postgres)]
    CONTEXT -.->|"redonné à chaque lancement<br/>(jamais sauvegardé)"| W[Worker]
```

**Ce qu'il faut comprendre :** on ne peut pas sauvegarder un client LLM dans une base de données.
Donc les **données** vont dans le state (sauvegardé), et les **outils** vont dans le context
(le worker les redonne à chaque lancement).

---

## 0.5 Les prompts : chargés par nom + label

```mermaid
flowchart TB
    N["Un nœud demande :<br/>get('article-writer', label='production')"] --> C{Dans le cache<br/>depuis moins de 60 s ?}
    C -->|oui| OK[Prompt prêt]
    C -->|non| L["Lire prompts/labels.yaml<br/>production = version 1"]
    L --> F["Ouvrir prompts/article-writer/v1.yaml"]
    F --> SK["Remplacer {{skill:numbers-accuracy}}<br/>par prompts/skills/numbers-accuracy.yaml"]
    SK --> OK
    L -->|fichier cassé| BK{Ancien prompt<br/>dans le cache ?}
    BK -->|oui| OLD[Réutiliser le dernier prompt bon]
    BK -->|non| ERR[Erreur]
    OK --> CP["compile(facts=..., context=...)<br/>remplit les {{variables}}"]
    CP --> MSG[Messages prêts pour le LLM]
```

**Ce qu'il faut comprendre :** aucun prompt n'est écrit dans le code. Pour changer un prompt,
l'équipe 3 crée une `v2.yaml` et change le numéro dans `labels.yaml`, **sans toucher au code**.
Les **skills** sont des règles écrites une seule fois et partagées par plusieurs prompts.

---

## 0.6 Nœud 1 : extract (sortir les faits)

```mermaid
flowchart TB
    A["source_text<br/>(le communiqué)"] --> P["Prompt article-extract"]
    P --> LLM["Petit modèle (fast)<br/>demande du JSON"]
    LLM --> V{JSON valide ?<br/>Pydantic}
    V -->|oui| OK["facts + entities"]
    V -->|non| REP["1 réparation :<br/>on renvoie l'erreur au LLM"]
    REP --> V2{JSON valide ?}
    V2 -->|oui| OK
    V2 -->|non| DEG["facts = le communiqué entier<br/>+ avertissement visible"]
```

**Ce qu'il faut comprendre :** on vérifie toujours le JSON du LLM. S'il échoue 2 fois, on **ne
bloque pas** l'article : le rédacteur reçoit tout le communiqué, et un avertissement le signale.

---

## 0.7 Nœud 2 : research (la recherche avec outils)

```mermaid
sequenceDiagram
    participant N as nœud research
    participant L as LLM (fast)
    participant T as notre code (tools.py)
    participant Q as Qdrant
    N->>L: faits + liste des outils (search_news, get_guideline)
    L-->>N: "appelle search_news('ELMED Tunisia Italy')"
    N->>T: vérifier les arguments (Pydantic)
    T->>Q: recherche
    Q-->>T: morceaux de news
    T-->>N: résultats
    N->>L: voici les résultats
    L-->>N: "appelle search_news('EU funding cable')"
    Note over N,L: maximum 4 appels d'outils
    L-->>N: "done"
    N->>N: garder les 6 meilleures news + 2 règles de style
```

```mermaid
flowchart LR
    Q{Qdrant disponible ?} -->|oui| OK["retrieved_chunks<br/>(6 news + URL)"]
    Q -->|"non (panne ou pas configuré)"| DOWN["rag_unavailable = True<br/>+ avertissement<br/>l'article est QUAND MÊME écrit"]
```

**Ce qu'il faut comprendre :** le LLM **demande** une recherche ; **notre code** vérifie et
l'exécute. Le LLM ne touche jamais Qdrant. Si Qdrant est en panne, on continue sans bloquer.

---

## 0.8 Nœud 3 : write (le rédacteur)

```mermaid
flowchart LR
    I["facts + news + problèmes à corriger"] --> P[Prompt article-writer<br/>+ skills]
    P --> LLM["Gros modèle (writer)<br/>en streaming"]
    LLM -->|"mot 1, mot 2, mot 3..."| T["on_token<br/>(étape 10 : → navigateur)"]
    LLM --> D["draft complet"]
    D --> RC["revision_count + 1"]
```

**Ce qu'il faut comprendre :** le gros modèle écrit **mot par mot**. Chaque mot peut partir vers
l'écran de Sara (étape 10). Le compteur `revision_count` empêche les boucles infinies.

---

## 0.9 Nœud 4 : fact_check (le vérificateur et son filet de sécurité)

```mermaid
flowchart TB
    D["draft + communiqué + news"] --> LLM["Petit modèle :<br/>découpe en affirmations<br/>+ verdict + preuves"]
    LLM --> C["Pour chaque affirmation :<br/>clean_claims()"]
    C --> E1{"La preuve existe-t-elle<br/>vraiment ? (source ou chunk_id)"}
    E1 -->|non| DEL[Supprimer la preuve inventée]
    E1 -->|oui| KEEP[Garder la preuve]
    DEL --> V
    KEEP --> V{"Verdict 'supported'<br/>sans aucune preuve ?"}
    V -->|oui| UNS[→ unsupported]
    V -->|non| R{"unsupported<br/>ET RAG en panne ?"}
    UNS --> R
    R -->|oui| UNV["→ unverified<br/>(on n'a pas pu vérifier)"]
    R -->|non| FIN[Verdict final]
    UNV --> FIN
```

| Verdict | Couleur dans l'UI | Signification |
|---|---|---|
| `supported` | 🟢 | une vraie preuve existe |
| `unsupported` | 🟠 | aucune preuve : risque d'hallucination |
| `contradicted` | 🔴 | une source dit le contraire |
| `unverified` | 🟠 | Qdrant était en panne, impossible de vérifier |

**Ce qu'il faut comprendre :** on **ne fait pas confiance aveuglément** au LLM. Notre code
supprime les preuves inventées et ne ment jamais sur le niveau de vérification.

---

## 0.10 Nœud 5 : editorial (le correcteur) et la boucle de correction

```mermaid
flowchart TB
    D[draft] --> CODE["Notre code :<br/>compter les mots<br/>(écart > 25 % ?)"]
    D --> LLM["Petit modèle :<br/>titre, ton neutre,<br/>citations"]
    CODE --> I[editorial_issues]
    LLM --> I
    I --> R{"Problèmes ET<br/>revision_count < 2 ?"}
    R -->|oui| W["retour à write<br/>(avec les problèmes)"]
    R -->|non| H[human_review]
```

```mermaid
flowchart LR
    W1["write n°1<br/>revision_count = 1"] --> E1["editorial :<br/>4 problèmes"]
    E1 -->|"1 < 2 → corriger"| W2["write n°2<br/>revision_count = 2"]
    W2 --> E2["editorial :<br/>encore 1 problème"]
    E2 -->|"2 < 2 ? NON → stop"| H[human_review<br/>l'humain décide]
```

**Ce qu'il faut comprendre :** ce qui est simple (la longueur) est vérifié **par le code**, gratuitement.
Le style est vérifié par le LLM. La boucle s'arrête **après 2 écritures maximum**, sinon le LLM
trouverait toujours un petit défaut.

---

## 0.11 Nœuds 6 et 7 : human_review (la pause) et finalize

```mermaid
sequenceDiagram
    participant W as Worker
    participant G as Graphe
    participant PG as Postgres (checkpoints)
    participant API as API
    participant H as Karim (éditeur)
    W->>G: lancer (thread_id = article_id)
    G->>G: extract → research → write → fact_check → editorial
    G->>G: human_review appelle interrupt()
    G->>PG: sauvegarder le dossier complet
    G-->>W: "en pause"
    W->>API: DRAFT_READY (le worker se libère)
    Note over H: minutes, heures ou jours plus tard...
    H->>API: POST /review approve
    API->>W: événement article.reviewed (via Kafka)
    W->>G: Command(resume={"action": "approve"})
    G->>PG: recharger le dossier
    G->>G: human_review relit la décision → finalize
    G-->>W: terminé (exécution "completed")
```

**Ce qu'il faut comprendre :** pendant la pause, **aucun programme n'attend**. Le dossier dort dans
Postgres. N'importe quel worker peut le réveiller avec la décision.
⚠️ Au réveil, `human_review` repart **depuis sa première ligne**, donc rien d'irréversible avant `interrupt()`.

---

## 0.12 La reprise après un crash (T2-AC2)

```mermaid
sequenceDiagram
    participant K as Kafka
    participant W1 as Worker 1
    participant PG as Postgres (checkpoints)
    participant W2 as Worker 2
    K->>W1: message press-release.received
    W1->>PG: sauvegarde après extract ✅
    W1->>PG: sauvegarde après research ✅
    W1->>PG: sauvegarde après write ✅
    Note over W1: 💥 kill -9 pendant fact_check<br/>(pas de commit Kafka)
    K->>W2: le MÊME message revient
    W2->>PG: "où en est cet article ?"
    PG-->>W2: "prochain nœud : fact_check"
    W2->>W2: fact_check → editorial → pause
    Note over W2: extract, research, write<br/>ne sont PAS refaits
    W2->>K: commit (message traité)
```

**Ce qu'il faut comprendre :** deux règles travaillent ensemble.
1. **Sauvegarde après chaque nœud** : on sait toujours où en est l'article.
2. **Commit Kafka seulement à la fin** : si le worker meurt, le message revient.

Résultat : **on ne perd rien, et on ne refait rien.** Prouvé avec un vrai `kill -9` (étape 8).

---

## 0.13 Récapitulatif : un nœud = une entrée, un travail, une sortie

| Nœud | Fichier | Lit | Fait | Modèle | Écrit | Si ça échoue |
|---|---|---|---|---|---|---|
| extract | `nodes/extract.py` | `source_text` | sort les faits | fast | `facts`, `entities` | communiqué entier + avertissement |
| research | `nodes/research.py` | `facts` | cherche (4 outils max) | fast + Qdrant | `retrieved_chunks` | `rag_unavailable`, on continue |
| write | `nodes/write.py` | faits, news, problèmes | écrit en streaming | **writer** | `draft`, `revision_count` | erreur → worker → `FAILED` |
| fact_check | `nodes/fact_check.py` | `draft`, sources | vérifie chaque affirmation | fast | `claims` | `claims = []` + avertissement |
| editorial | `nodes/editorial.py` | `draft` | longueur (code) + style (LLM) | fast | `editorial_issues` | longueur seulement + avertissement |
| human_review | `nodes/review.py` | tout | **pause** | — | `human_decision` | action inconnue refusée |
| finalize | `nodes/review.py` | tout | appelle le worker | — | `finalized` | Kafka redonne le message |

---

# PARTIE 1 — L'AGENT (LangGraph)

## 1.1 C'est quoi un « agent » ici ?

| Type | Comment il marche | Avantage | Problème |
|---|---|---|---|
| **Agent autonome** (boucle libre) | Le LLM décide seul quoi faire, en boucle, jusqu'à ce qu'il pense avoir fini | flexible | imprévisible, peut tourner en rond, coût inconnu, dur à tester |
| **Workflow agentique** (graphe) ✅ | **Nous** dessinons les étapes possibles ; le LLM travaille *dans* chaque étape | prévisible, testable, coût contrôlé | moins libre |

Nous utilisons un **graphe**. Un journal ne peut pas publier un article sorti d'une boucle imprévisible.

> 🎤 « J'ai choisi un workflow agentique avec LangGraph plutôt qu'un agent autonome : en production il faut
> contrôler le chemin, le coût, et pouvoir reprendre après une panne. L'autonomie est limitée là où elle est
> utile : la recherche avec des outils et la boucle de correction. »

## 1.2 Les 5 concepts de LangGraph

**1. Le State (l'état)** : un dictionnaire partagé qui passe d'étape en étape, comme un dossier qu'on fait
passer de bureau en bureau.

```python
class ArticleState(TypedDict):
    article_id: str
    source_text: str          # le communiqué de Sara
    facts: list[str]          # rempli par extract
    retrieved_chunks: list    # rempli par research
    draft: str                # rempli par write
    claims: list[Claim]       # rempli par fact_check
    editorial_issues: list    # rempli par editorial
    revision_count: int       # compteur de boucles
    errors: Annotated[list[str], operator.add]   # reducer "ajouter"
```

**2. Les nodes (nœuds)** : des fonctions Python. Chacune **lit** l'état et **renvoie seulement ce qu'elle change**
(une mise à jour partielle).

```python
async def extract(state):
    facts = await llm.structured(...)   # appel LLM
    return {"facts": facts}             # on ne renvoie QUE ce qui change
```

**3. Les reducers** : la règle pour fusionner chaque mise à jour dans l'état.
- Par défaut : la nouvelle valeur **remplace** l'ancienne (`draft` : le nouveau brouillon écrase l'ancien).
- `operator.add` : la valeur est **ajoutée** (`errors` : on garde les erreurs de toutes les étapes).

**4. Les edges (arêtes)** : elles disent quel nœud passe ensuite.
- Edge fixe : `extract → research`, toujours.
- **Edge conditionnelle** : une fonction choisit la suite.

```python
def route_after_editorial(state):
    if state["editorial_issues"] and state["revision_count"] < 2:
        return "write"          # on corrige
    return "human_review"       # c'est bon, ou on a déjà corrigé 2 fois
```

**5. Le checkpointer** : après **chaque étape**, LangGraph sauvegarde tout l'état dans **Postgres**, avec la clé
`thread_id = article_id`. C'est ce qui rend l'agent **durable** (voir 1.5). C'est le point le plus important.

**Super-steps** (vocabulaire du handbook) : LangGraph exécute le graphe par « tours ». Dans un tour, tous les
nœuds prêts s'exécutent (en parallèle si possible), leurs mises à jour sont fusionnées, puis les edges
choisissent le tour suivant. Le checkpoint est écrit **à la fin de chaque tour**.

## 1.3 Le graphe complet, nœud par nœud

```
START → extract → research → write → fact_check → editorial ─┬─→ human_review ─┬─→ finalize → END
                                ↑                             │                 │
                                └──── issues et < 2 boucles ──┘                 │
                                └──────────── le journaliste demande « regénérer » ┘
```

| Nœud | Entrée | Ce qu'il fait | Modèle | Sortie (exemple Sara) |
|---|---|---|---|---|
| **extract** | `source_text` | Sort les faits, chiffres, noms, dates, citations | **fast** (petit, JSON) | `facts: ["accord 200 M€", "câble 500 MW"]`, `entities: [Tunisie, Italie]` |
| **research** | `facts`, `entities` | Cherche des news liées dans Qdrant (partie 2) | fast (réécriture de requête) + embeddings | 6 extraits avec leur URL |
| **write** | faits + extraits + `editorial_issues` | Écrit l'article, mot par mot (streaming) | **writer** (gros modèle) | `draft` (~600 mots) |
| **fact_check** | `draft` + source + extraits | Découpe l'article en affirmations et vérifie chacune | fast (JSON) | `claims: [{"500 MW", supported, [chunk_3]}, …]` |
| **editorial** | `draft` | Vérifie style, longueur, ton, structure | fast | `editorial_issues: ["titre trop long"]` |
| **human_review** | tout | **Pause.** Attend Sara ou l'éditeur | — | `human_decision: "approve"` |
| **finalize** | tout | Enregistre en base, émet les événements (outbox) | — | `article.published` |

**Pourquoi deux modèles (writer / fast) ?** Écrire demande de la qualité : gros modèle. Extraire ou vérifier,
c'est du travail simple en JSON : un petit modèle est plus rapide et consomme moins le quota gratuit.
C'est le **model routing**.

**Pourquoi maximum 2 boucles d'editorial ?** Sans limite, write → editorial → write… peut tourner à l'infini,
parce que le LLM trouve toujours un petit défaut. La limite borne le coût et le temps ; l'humain tranche ensuite.

## 1.4 Le fact-check en détail (le cœur de la confiance)

1. Le LLM découpe le brouillon en **affirmations atomiques** (une affirmation = un seul fait vérifiable).
2. Pour chacune, il cherche une preuve dans le **communiqué** et dans les **extraits du RAG**.
3. Il donne un verdict :
   - `supported` : une preuve existe, et on garde son `evidence_id` (ex. `chunk_3`)
   - `unsupported` : aucune preuve trouvée, donc **risque d'hallucination**
   - `contradicted` : une source dit le contraire. **Alerte rouge.**
4. La réponse doit respecter un **schéma Pydantic** (`FactCheckResult`). JSON invalide → **une** réparation
   (on renvoie l'erreur au LLM). Encore invalide → l'étape est `degraded` et un avertissement s'affiche.
   **On ne saute jamais l'étape en silence.**

Dans l'interface, Sara voit chaque phrase en vert / orange / rouge, avec le lien vers la source.

## 1.5 Durabilité et human-in-the-loop

**Le problème :** Sara peut approuver l'article 3 jours plus tard. On ne peut pas garder un programme qui attend
3 jours en mémoire. Et le worker peut planter au milieu.

**La solution LangGraph :**

```python
async def human_review(state):
    decision = interrupt({"draft": state["draft"], "claims": state["claims"]})
    return {"human_decision": decision["action"]}
```

1. `interrupt()` **arrête** le graphe. L'état complet est sauvegardé dans Postgres et le worker est **libéré**.
2. Le statut de l'article passe à `DRAFT_READY`.
3. 3 jours plus tard, Sara clique « Approuver ». L'API envoie un message de reprise.
4. **N'importe quel** worker charge le checkpoint (`thread_id = article_id`) et reprend :
   `graph.ainvoke(Command(resume={"action": "approve"}), config={"configurable": {"thread_id": article_id}})`
5. Le graphe repart **exactement** au point de pause et exécute `finalize`.

```mermaid
sequenceDiagram
    participant W as agent-worker
    participant G as LangGraph
    participant CK as Postgres (checkpoints)
    participant API as writeops-api
    participant J as Journaliste
    W->>G: ainvoke(state, thread_id=article_id)
    G->>G: extract → research → write → fact_check → editorial
    G->>CK: checkpoint après chaque étape
    G->>G: human_review appelle interrupt()
    G->>CK: état en pause sauvegardé
    G-->>W: renvoie __interrupt__
    W->>API: statut DRAFT_READY (article.generated)
    Note over J: minutes ou jours plus tard
    J->>API: POST /articles/{id}/approve
    API->>W: commande de reprise
    W->>G: ainvoke(Command(resume={"action":"approve"}), thread_id)
    G->>CK: charge le checkpoint
    G->>G: finalize
```

**Reprise après crash (T2-AC2)** : si le worker est tué pendant `fact_check`, au redémarrage LangGraph voit que
`extract`, `research` et `write` sont déjà dans le checkpoint. Il **ne les refait pas** : pas de double coût LLM,
pas de deuxième article différent.

**Lien avec Kafka** : le worker valide (*commit*) le message Kafka **seulement après** la pause ou la fin. S'il
plante avant, Kafka renvoie le message, et le checkpoint évite de refaire le travail.
**At-least-once + idempotence = effectivement une seule fois.**

## 1.6 Tool calling (dans `research`)

Le LLM ne touche **jamais** Qdrant directement :
1. On donne au LLM la description d'un outil : `search_news(query, since)`.
2. Le LLM répond : « je veux appeler `search_news("câble électrique Tunisie Italie")` ».
3. **Notre code** valide les arguments (Pydantic), exécute la recherche et renvoie le résultat.
4. Le LLM peut redemander, **4 fois maximum** (pas de boucle, coût contrôlé).

Pourquoi : sécurité (le LLM ne fait que ce qu'on autorise) et validation des entrées.

## 1.7 Les prompts ne sont jamais écrits dans le code

`prompt_client.get("article-writer", label="production")` charge un fichier YAML (plus tard : le registre de
l'équipe 3). On enregistre la **version** du prompt utilisée (`prompt_versions`), ce qui permet à l'équipe 3 de
comparer : « la v3 du prompt produit moins d'erreurs que la v2 ». C'est du **LLMOps**.

## 1.8 Que se passe-t-il quand quelque chose casse ?

| Panne | Réaction |
|---|---|
| 429 (quota gratuit dépassé) | retry avec backoff (max 4), puis provider suivant (Groq → OpenRouter → NIM) |
| Timeout > 60 s | 1 retry, puis modèle suivant |
| JSON invalide | 1 réparation, sinon `degraded` visible |
| Qdrant en panne | on écrit sans RAG, `rag_unavailable`, fact-check « unverified » |
| Registre de prompts en panne | dernier prompt `production` en cache (jamais un prompt codé en dur) |
| Worker tué | reprise depuis le checkpoint, sans refaire les étapes finies |

---

# PARTIE 2 — LE RAG (Qdrant), version avancée

## 2.1 Pourquoi le RAG ?

Un LLM **ne connaît pas l'actualité du jour** et **invente** quand il ne sait pas (hallucination).
Le RAG (*Retrieval-Augmented Generation*) va **chercher** des documents récents et les **met dans le prompt** :
le LLM écrit à partir de preuves. Ces preuves servent aussi au fact-check : sans RAG, le fact-check n'a rien
pour vérifier.

## 2.2 Deux pipelines séparés

```
INDEXATION (en continu, service rag-indexer)
Kafka news.article.ingested (équipe 1)
 → nettoyage + filtre langue (en/fr/ar)
 → découpage en chunks (~400 tokens, chevauchement 60)
 → vecteur dense + vecteur sparse (BM25)
 → Qdrant (id = uuid5(doc_id + n° chunk))

RECHERCHE (à chaque article, nœud research)
faits + entités
 → réécriture en 2-3 requêtes (LLM)
 → recherche hybride top 30 + filtres (langue, 30 derniers jours)
 → reranking (cross-encoder) → top 6
 → contexte avec citations → write + fact_check
```

## 2.3 Le chunking (découpage)

Un article de 3 000 mots est trop long, et son vecteur mélangerait tous les sujets. On le **découpe**.

| Stratégie | Avantage | Problème |
|---|---|---|
| Taille fixe | simple | coupe les phrases en deux |
| **Par paragraphe avec une taille max** ✅ | garde le sens | tailles variables |
| Sémantique | meilleure cohérence | lent et coûteux |

- **~400 tokens** : assez de contexte, mais reste précis.
- **Chevauchement de 60 tokens** : la fin du chunk 1 est répétée au début du chunk 2. Sinon une info coupée à la
  frontière (« …accord signé. Le montant est de 200 M€ ») serait perdue des deux côtés.
- Choix du découpage par paragraphe : les articles de presse ont déjà des paragraphes propres ; le découpage
  sémantique coûterait plus pour peu de gain.

## 2.4 Les embeddings (vecteurs denses)

Un **embedding** transforme un texte en liste de nombres (ex. 384 ou 1024). Textes de **sens proche** →
vecteurs **proches**.
- « câble électrique sous-marin » ≈ « interconnexion énergétique » : proches, sans aucun mot commun.
- Proximité mesurée par la **similarité cosinus** (l'angle entre les vecteurs).
- Nous utilisons **fastembed multilingue, en local** : gratuit, ne consomme pas le quota des LLM, marche en
  français, anglais et arabe.

**Point faible :** les vecteurs denses comprennent le *sens* mais ratent les **mots exacts** : noms propres
(« STEG », « ELMED »), chiffres (« 500 MW »), sigles.

## 2.5 BM25 (vecteurs sparse) et recherche hybride

**BM25** = recherche classique par mots-clés. Il score les documents qui contiennent les **mots exacts**, et
donne plus de poids aux mots **rares** (« ELMED » pèse beaucoup plus que « le »).

| | Dense (sens) | BM25 (mots) |
|---|---|---|
| « interconnexion » ↔ « câble électrique » | ✅ trouve | ❌ rate |
| « ELMED », « 500 MW » | ❌ souvent raté | ✅ trouve |

**Hybride = les deux.** On fusionne les deux classements avec **RRF** (*Reciprocal Rank Fusion*) :

```
score(doc) = 1/(60 + rang_dense) + 1/(60 + rang_bm25)
```

Un document bien classé **dans les deux** listes passe devant. Simple, sans réglage, et natif dans Qdrant.

## 2.6 Comment Qdrant cherche vite : HNSW + filtres

- Comparer la requête à 1 million de vecteurs un par un serait trop lent.
- **HNSW** construit un graphe à plusieurs étages (autoroutes → routes → rues). La recherche commence en haut
  (peu de nœuds, grands sauts) et descend en affinant. **Approximatif mais très rapide.**
- Les **filtres** (langue = fr, date ≥ aujourd'hui − 30 jours) sont appliqués **pendant** le parcours, pas
  après. Filtrer après pourrait laisser 2 résultats au lieu de 30.

## 2.7 La réécriture de requête (query rewriting)

Le communiqué n'est pas une bonne requête. Le LLM (fast) génère 2 ou 3 requêtes ciblées :
- « accord ELMED Tunisie Italie câble »
- « interconnexion électrique Méditerranée 2026 »
- « financement Union européenne câble Tunisie »

Plusieurs requêtes différentes = plus de chances de trouver les bons documents (**rappel**).

## 2.8 Le reranking (cross-encoder)

| | **Bi-encoder** (embeddings) | **Cross-encoder** (reranker) |
|---|---|---|
| Comment | encode requête et document **séparément**, compare les vecteurs | lit requête **et** document **ensemble** |
| Vitesse | très rapide (documents encodés à l'avance) | lent (un calcul par paire) |
| Précision | moyenne | **élevée** |
| Usage | trouver 30 candidats parmi des millions | réordonner les 30, garder les **6 meilleurs** |

Schéma classique **« retrieve then rerank »** : un outil rapide pour le volume, un outil précis pour le top.

## 2.9 Citations et lien avec le fact-check

Chaque chunk garde `doc_id`, `url`, `title`, `published_at`. Le prompt de `write` reçoit :

```
[chunk_3] (reuters.com, 2026-11-28) « Le projet ELMED de 600 MW… »
```

Le fact-check peut alors dire : affirmation « 500 MW » → **contradicted** par `chunk_3` (600 MW).
Toute la valeur du RAG est là : il **détecte les erreurs**, il ne fait pas qu'aider à écrire.

## 2.10 Idempotence

Point id = `uuid5(doc_id + numéro_chunk)`. Si Kafka renvoie le même article deux fois → **même id** → Qdrant
**écrase** au lieu de dupliquer. C'est un consommateur **idempotent**.

## 2.11 Mode dégradé (T2-AC5)

Qdrant en panne → on **ne bloque pas** : l'article est écrit sans RAG, on note `rag_unavailable`, et le
fact-check marque les affirmations **« unverified »**. Sara voit l'avertissement.
**On ne ment jamais sur le niveau de vérification.**

## 2.12 L'évaluation

~20 questions avec le **bon document attendu** (`data/retrieval_eval.jsonl`), puis :
- **Hit rate@6** : dans combien de cas le bon document est dans le top 6.
- **MRR** (*Mean Reciprocal Rank*) : moyenne de `1/rang` du bon document. 1er = 1 ; 2e = 0,5 ; 3e = 0,33 ; absent = 0.

Comparaison en **3 versions** (remplie avec les vrais chiffres à l'étape 9) :

| Version | Hit@6 | MRR |
|---|---|---|
| Dense seul (naïf) | ? | ? |
| + Hybride BM25 | ? | ? |
| + Rerank | ? | ? |

Ce tableau **prouve** que chaque amélioration sert à quelque chose. L'équipe 3 complète avec Ragas (précision et
rappel du contexte, fidélité) via notre endpoint `GET /api/v1/retrieval/search`.

---

# PARTIE 3 — Questions d'entretien à maîtriser

| Question | Réponse courte |
|---|---|
| Pourquoi LangGraph et pas une simple boucle ? | Chemin contrôlé, checkpoints (reprise après crash), pause humaine, tests nœud par nœud. |
| Comment éviter les boucles infinies ? | `revision_count < 2` et 4 appels d'outil maximum. |
| Que se passe-t-il si le worker plante ? | Checkpoint Postgres + commit Kafka après la pause → reprise sans refaire le travail. |
| Pourquoi la recherche hybride ? | Dense = le sens, BM25 = noms et chiffres exacts, RRF fusionne les deux. |
| Bi-encoder ou cross-encoder ? | Rapide pour trouver les candidats, précis pour les reclasser. |
| Comment savoir si le RAG est bon ? | Hit@6 et MRR sur un jeu annoté, comparaison naïf → hybride → rerank. |
| Comment limiter les hallucinations ? | RAG + fact-check avec preuves + validation humaine + mode « unverified ». |
| JSON invalide du LLM ? | Validation Pydantic, une réparation, sinon `degraded` visible. |

---

# PARTIE 4 — Étape 7 : ce qui a été construit

## Fichiers

| Fichier | Quoi | Pourquoi |
|---|---|---|
| `agent/state.py` | `ArticleState` (le dossier sauvegardé) + `AgentContext` (les outils : LLM, prompts, retriever, compteur de coût, callbacks) | l'état ne contient que des données simples, donc il peut aller dans Postgres ; les outils sont donnés à chaque run |
| `agent/prompts_client.py` | charge un prompt par **nom + label** depuis `prompts/`, remplit les `{{variables}}`, insère les `{{skill:...}}`, cache de 60 s | aucun prompt dans le code ; si la source tombe, on garde le dernier prompt chargé |
| `agent/tools.py` | les outils `search_news` / `get_guideline` + validation Pydantic des arguments + interface `Retriever` | le LLM demande, **notre code** exécute ; le vrai Qdrant arrive à l'étape 9 |
| `agent/nodes/extract.py` | faits + entités (JSON validé) | si le JSON échoue : on écrit à partir du communiqué entier + avertissement |
| `agent/nodes/research.py` | boucle d'outils (max 4 appels), garde 6 news + 2 règles de style | Qdrant en panne → `rag_unavailable`, l'article est quand même écrit |
| `agent/nodes/write.py` | écrit l'article en streaming (`on_token` → Redis à l'étape 10) | compte les écritures (`revision_count`) |
| `agent/nodes/fact_check.py` | affirmations + verdicts + preuves | supprime les preuves inventées ; « supported » sans preuve → « unsupported » ; RAG en panne → « unverified » |
| `agent/nodes/editorial.py` | longueur vérifiée **par le code** (±25 %) + style vérifié par le LLM | ce qui ne coûte rien est fait sans LLM |
| `agent/nodes/review.py` | `human_review` (`interrupt()`) et `finalize` (callback du worker, étape 8) | la pause ne bloque aucun processus |
| `agent/graph.py` | le graphe, les 2 routes, le checkpointer Postgres, `thread(article_id)` | exactement le schéma du handbook §12.1 |
| `prompts/*/v1.yaml`, `prompts/labels.yaml`, `prompts/skills/` | 5 prompts au format de l'équipe 3 + 3 « skills » réutilisables | protection contre l'injection de prompt dans chaque prompt |
| `scripts/run_agent.py`, `data/sample_press_release.json` | démo avec les vrais modèles gratuits | la vérification de l'étape |
| `tests/unit/test_agent_graph.py`, `tests/unit/test_prompts.py` | 22 tests avec faux LLM + faux Qdrant | gratuit, sans réseau |
| `tests/integration/test_agent_checkpoint.py` | crash → un autre worker reprend → un 3e approuve, avec le **vrai Postgres** | preuve de la durabilité (base de T2-AC2) |

**Règle de la boucle :** `revision_count` compte les passages dans `write`. Comme dans le code du handbook
(`revision_count < 2`), l'article est écrit **au maximum 2 fois** (1 brouillon + 1 correction) avant l'humain.
Après « regénérer », le compteur repart de 0.

## Comment vérifier

```bash
make dev-up
make test                           # 81 tests
make agent-demo                     # vrais modèles gratuits, s'arrête à human_review
make agent-demo ARGS="--approve"    # puis approuve → finalize
```

Résultat réel (2026-12-06, Groq) : 15 affirmations, 11 `supported` (preuve : `source`) et 4 `unverified`.
Ce sont des phrases de contexte que le modèle a ajoutées et qui ne viennent pas du communiqué ; sans RAG, on ne
peut pas les vérifier, et **on le dit**. L'éditorial a trouvé 4 problèmes (titre trop long, citation sans
guillemets, 2 mots non neutres). 8 appels LLM, coût 0 $, graphe en pause avant `human_review`.
