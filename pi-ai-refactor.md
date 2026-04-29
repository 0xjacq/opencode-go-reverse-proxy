# Plan d'amélioration — Analyse comparative pi-ai vs opencode-go-reverse-proxy

## Contexte

On compare deux projets qui résolvent des problèmes liés mais distincts :

- **[pi-ai](https://github.com/badlogic/pi-mono/tree/main/packages/ai)** — Librairie TypeScript qui fournit une API unifiée pour parler à 20+ providers LLM (Anthropic, OpenAI, Google, DeepSeek, etc.). C'est la brique "modèle" du projet pi-mono (30K+ stars), utilisée par leur coding agent.
- **[opencode-go-reverse-proxy](https://github.com/0xjacq/opencode-go-reverse-proxy)** — Notre proxy Python qui intercepte les requêtes d'agents IA (Claude Code, Pi Agent, Cline) et les route vers des modèles alternatifs via Opencode Go, en réécrivant les system prompts.

**pi-ai est une librairie pour construire des agents. Notre proxy est un middleware qui intercepte des agents existants.** Les deux manipulent l'API Anthropic, mais à des niveaux différents.

---

## Analyse comparative

### Architecture globale

| Dimension | pi-ai | Notre proxy | 
|---|---|---|
| **Langage** | TypeScript (~5000 lignes) | Python (~1500 lignes) |
| **Rôle** | Librairie client LLM unifiée | Proxy middleware multi-agent |
| **Providers** | 20+ (Anthropic, OpenAI, Google, Groq, xAI, DeepSeek, etc.) | 1 backend (Opencode Go), 6+ modèles upstream |
| **Agents supportés** | Aucun — c'est une librairie | 4 détectés (Claude Code, Pi Agent, Cline, Aider) |
| **Maturité** | Très élevée (0.70.x, 31K stars, centaines de commits) | Jeune (2 commits, v0.1.0) |
| **Dépendance externe** | SDKs natifs (@anthropic-ai/sdk, openai, @google/genai) | LiteLLM (forké) comme surcouche |

### Ce que pi-ai fait mieux que nous

#### 1. Thinking/Reasoning — LACUNE CRITIQUE
pi-ai a un support thinking complet et unifié :
- **Mapping multi-provider** : Anthropic (`thinking: {type: "enabled"/"adaptive"}`), OpenAI (`reasoning_effort`), Google (`thinkingConfig`), DeepSeek (`thinking: {type: "enabled"}` + `reasoning_effort`)
- **Extraction multi-champ** : parse `reasoning_content`, `reasoning`, `reasoning_text` dans les chunks de streaming (ligne ~240 de `openai-completions.ts`)
- **Adaptive thinking** : supporte Opus 4.6/Sonnet 4.6 (`thinking: {type: "adaptive"}`) avec mapping xhigh → max
- **DeepSeek-specific** : `thinkingFormat: "deepseek"` dans le compat, mapping d'effort custom (`minimal→high`, `xhigh→max`)

**Notre proxy** : Zéro support. Le reasoning de DeepSeek V4 est perdu. C'est la lacune la plus grave.

#### 2. Prompt Caching — LACUNE ÉLEVÉE
pi-ai implémente le caching pour tous les providers :
- **Anthropic** : `cache_control: {type: "ephemeral"}` sur system prompt, dernier tool, dernier message user. Support `ttl: "1h"` via `PI_CACHE_RETENTION=long`
- **OpenAI natif** : `prompt_cache_key` + `prompt_cache_retention: "24h"`
- **OpenRouter (Anthropic models)** : `cache_control` injecté sur les derniers blocs texte
- **Résolution de rétention** : fonction `resolveCacheRetention()` qui lit `PI_CACHE_RETENTION` env var

**Notre proxy** : Aucun caching. Le system prompt de Claude Code fait facilement 3000-5000 tokens, renvoyés à chaque requête.

#### 3. Streaming structuré — LACUNE MOYENNE
pi-ai expose un `AssistantMessageEventStream` avec 12 types d'événements :
- `start`, `text_start/delta/end`, `thinking_start/delta/end`, `toolcall_start/delta/end`, `done`, `error`
- Partial JSON parsing pour les tool calls streamés (`partial-json` library)
- Tracking d'usage (input/output/cache tokens) dès `message_start`

**Notre proxy** : On loggue juste succès/échec dans le TrafficLogger. Aucune visibilité sur le streaming.

#### 4. Gestion d'erreurs — LACUNE MOYENNE
pi-ai utilise le pattern "error-in-stream" :
- Les erreurs sont émises comme événements `error` dans le stream (pas throwées)
- Le stream se termine proprement avec contenu partiel préservé
- `stopReason: "error"` ou `"aborted"` avec `errorMessage`
- Support `AbortController.signal` propagé partout

**Notre proxy** : `try/except` global dans `async_pre_call_hook` qui loggue et retourne `None`. Si la réécriture échoue, la requête passe sans modification. Pas de gestion d'abort.

#### 5. Compat auto-detection — BONUS
pi-ai a `detectCompat()` dans `openai-completions.ts` qui détecte automatiquement les capacités de chaque provider :
- 15+ settings : `supportsStore`, `supportsDeveloperRole`, `supportsReasoningEffort`, `thinkingFormat`, `maxTokensField`, etc.
- Override possible par `model.compat`
- URL-based detection : détecte Cerebras, xAI, DeepSeek, zAI, OpenCode, etc.

**Notre proxy** : Tout est hardcodé — on suppose qu'Opencode Go supporte tout ce qu'on envoie.

#### 6. Gestion des messages cross-provider — HORS SCOPE
pi-ai a `transformMessages()` qui gère :
- Conversion thinking → text entre providers différents
- Normalisation des tool call IDs (400+ chars → max 64)
- Synthèse de tool results vides pour les tool calls orphelins
- Skip des messages assistant erronés/abortés

**Pas applicable à notre proxy** : on fait juste du prompt rewriting, pas de replay de conversations multi-providers.

### Ce que notre proxy fait mieux que pi-ai

| Fonctionnalité | Notre proxy | pi-ai |
|---|---|---|
| **Détection d'agent** | Header-based + content-based fallback pour 4 agents | Aucune — c'est une librairie client |
| **Réécriture de system prompt** | 5 phases : strip patterns, named sections, line markers, inline refs, cleanup | Aucune — passe les prompts tels quels |
| **Injection d'identité modèle** | Templates par famille (deepseek, kimi, glm, qwen, mimo, minimax) | Aucune |
| **Routage de modèles** | Tier-based (big/fast) + overrides | Model discovery + sélection explicite |
| **Traffic logging** | JSONL avec rotation, succès/échec | Aucun logging intégré |
| **Configuration déclarative** | YAML + env vars pour tous les réglages | Programmatique (code TS) |
| **Multi-agent** | 4 agents supportés avec règles par agent | Librairie mono-usage |
| **CLI** | `start`, `test`, `discover-models`, `show-diff` | Pas de CLI (juste `npx @mariozechner/pi-ai login`) |
| **Simplicité** | 1 processus, 1 YAML, 1 script | Nécessite une app hôte |

### Points où les deux sont similaires

- **Traduction Anthropic↔OpenAI** : pi-ai le fait nativement (SDK Anthropic + SDK OpenAI), nous via LiteLLM (`use_chat_completions_url_for_anthropic_messages: true`)
- **Support DeepSeek** : Les deux parlent à DeepSeek. pi-ai via son provider OpenAI-compatible, nous via Opencode Go
- **Drop de params inconnus** : pi-ai le fait via `detectCompat()`, nous via `drop_params: true` dans LiteLLM
- **OAuth support** : pi-ai a un système OAuth complet. Nous on utilise une clé API statique (plus simple)

---

## Plan d'amélioration

### Phase 1 : Support du thinking/reasoning DeepSeek 🔴 Critique

**Problème** : DeepSeek V4 produit du reasoning qu'on perd complètement. Les agents ne voient jamais la pensée du modèle.

**Ce qu'on copie de pi-ai** (`openai-completions.ts`, lignes ~160-250) :

1. **Injection pre-call** : Dans `async_pre_call_hook`, injecter `reasoning_effort` ou `thinking: {type: "enabled"}` selon ce que supporte Opencode Go. S'inspirer du mapping d'effort de pi-ai pour DeepSeek.

2. **Extraction post-call** : Créer un `async_post_call_hook` (ou enrichir `async_log_success_event`) qui :
   - Parse les chunks de streaming pour détecter `reasoning_content`, `reasoning`, `reasoning_text` 
   - Mappe ces champs vers des `thinking` blocks au format Anthropic
   - S'inspire du code de pi-ai qui checke 3 champs différents (ligne ~240)

3. **Configuration** : Ajouter `reasoning_effort` comme option dans la config routing.

**Fichiers modifiés** : `src/proxy_hooks.py`, `src/config.py`, `config/config.yaml`

### Phase 2 : Prompt caching 🔴 Élevée

**Problème** : Le system prompt de Claude Code est énorme et renvoyé à chaque requête.

**Ce qu'on copie de pi-ai** (`anthropic.ts:getCacheControl()`, `openai-completions.ts:maybeAddOpenRouterAnthropicCacheControl()`) :

1. **Cache Retention** : Ajouter `PROXY_CACHE_RETENTION` (inspiré de `PI_CACHE_RETENTION`) : `short` (défaut, 5min) ou `long` (1h).

2. **Anthropic format (requêtes entrantes)** : Injecter `cache_control: {type: "ephemeral"}` sur :
   - Le premier bloc du system prompt
   - Le dernier outil (tool definition)
   - Le dernier message utilisateur

3. **OpenAI format (requêtes sortantes vers Opencode)** : Vérifier si Opencode Go supporte `prompt_cache_key` ou des headers Anthropic-style. Si oui, les injecter.

**Fichiers modifiés** : `src/proxy_hooks.py`, `src/config.py`, `config/config.yaml`, `scripts/start.sh`

### Phase 3 : Gestion d'erreurs et streaming observability 🟡 Moyenne

**Problème** : Les erreurs sont avalées, le streaming est opaque.

**Ce qu'on copie de pi-ai** (pattern error-in-stream, AssistantMessageEventStream) :

1. **Error handling plus fin** : Distinguer erreurs de parsing, erreurs upstream, timeouts. Logger le contexte complet (call_id, modèle, agent détecté).

2. **Streaming metadata** : Dans `async_log_success_event`, capturer :
   - Nombre de content blocks par type (text/thinking/toolCall)
   - Stop reason
   - Token counts détaillés (input/output/cache)
   - Présence de reasoning

3. **Enrichir TrafficLogger** : Ajouter ces métadonnées au JSONL.

**Fichiers modifiés** : `src/proxy_hooks.py`, `src/traffic_logger.py`

### Phase 4 : Compat detection pour Opencode Go 🟢 Basse

**Problème** : On suppose qu'Opencode Go supporte tout. Si un modèle ne supporte pas un paramètre, on aura des erreurs obscures.

**Ce qu'on copie de pi-ai** (`detectCompat()` dans `openai-completions.ts`) :

1. Créer un `OpencodeCompat` qui décrit les capacités de l'API Opencode Go (support store, developer role, reasoning_effort, etc.).

2. Version simplifiée : juste un dict en dur pour le moment, mais architecturé pour être étendu (URL-based detection plus tard).

**Fichiers modifiés** : Nouveau fichier `src/compat.py`, `src/proxy_hooks.py`

### Phase 5 : Tests et validation 🟢 Basse

**Problème** : Peu de tests pour les scénarios avancés.

**Ce qu'on copie de pi-ai** (`faux.ts` — faux provider pour tests) :

1. Ajouter des tests pour le mapping thinking/reasoning.
2. Ajouter des tests pour le prompt caching.
3. Ajouter un test d'intégration qui vérifie que le reasoning est bien transmis.

**Fichiers modifiés** : `tests/test_proxy_hooks.py`, `tests/conftest.py`

---

## Ce qu'on ne fait PAS

- **Rewrite en TypeScript** — on garde Python/LiteLLM
- **SDK natifs au lieu de LiteLLM** — LiteLLM fait bien la traduction Anthropic↔OpenAI, pas besoin de la réimplémenter
- **Multi-provider abstraction** — on n'a qu'un seul backend (Opencode Go)
- **Cross-provider handoff** — un seul modèle upstream à la fois
- **Tool call validation** — les agents valident déjà leurs tools
- **OAuth** — on utilise une clé API
- **Faux provider complet** — overkill
- **Support de nouveaux agents** — déjà bien couvert par notre système de règles YAML

---

## Fichiers modifiés

| Fichier | Phase | Changements |
|---|---|---|
| `src/proxy_hooks.py` | 1, 2, 3 | Injection thinking pre-call, extraction reasoning post-call, prompt caching, error handling enrichi, streaming metadata |
| `src/config.py` | 1, 2 | Ajout `reasoning_effort` dans RoutingConfig, ajout `cache_retention` dans LoggingConfig |
| `config/config.yaml` | 1, 2 | Nouvelles options de config |
| `src/traffic_logger.py` | 3 | Métadonnées de streaming dans les logs |
| `src/compat.py` | 4 | Nouveau fichier : détection de capacités Opencode Go |
| `scripts/start.sh` | 2 | Variable `PROXY_CACHE_RETENTION` |
| `tests/conftest.py` | 5 | Nouveaux mocks pour thinking/caching |
| `tests/test_proxy_hooks.py` | 5 | Tests thinking, caching, erreurs |

## Vérification

1. **Phase 1** : Envoyer une requête via le proxy avec `reasoning_effort: "high"`. Vérifier dans `raw_proxy_traffic.jsonl` que la réponse contient du `reasoning_content`. Vérifier côté agent que le thinking apparaît.
2. **Phase 2** : Envoyer deux requêtes successives avec le même system prompt. Vérifier dans les logs Opencode que la deuxième requête a un cache hit.
3. **Phase 3** : Provoquer une erreur (mauvais model name). Vérifier que le JSONL contient les métadonnées d'erreur complètes.
4. **Phase 4** : `python -m pytest tests/ -v` — tous les tests passent.
5. **Phase 5** : `ocgo-proxy test` — la suite complète passe.
