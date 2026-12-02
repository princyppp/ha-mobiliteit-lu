# Mobiliteit.lu pour Home Assistant

Affiche les **prochains départs de bus, tram et train** du Luxembourg dans Home Assistant, grâce à l'API ouverte de [mobiliteit.lu](https://data.public.lu/en/datasets/api-mobiliteit-lu/).

*Shows the next bus, tram and train departures in Luxembourg using the open mobiliteit.lu API. Configuration is done entirely in the UI. Early development, not yet tested against the live API.*

## Fonctionnalités

- Configuration 100 % via l'interface (aucun YAML).
- **Un arrêt = une entrée** : ajoutez-en autant que nécessaire.
- Pour chaque arrêt : types de transport, lignes, directions, nombre de départs et intervalle de rafraîchissement, modifiables à tout moment (*Configurer*).
- Heure prévue, heure temps réel, retard, quai, annulations et déviations.

## Prérequis

Une clé d'accès (`accessId`) à demander via la page du dataset sur data.public.lu.

## Installation (HACS, dépôt personnalisé)

1. HACS → ⋮ → *Dépôts personnalisés* → `https://github.com/princyppp/ha-mobiliteit-lu`, catégorie *Intégration*.
2. Télécharger, puis redémarrer Home Assistant.
3. *Paramètres → Appareils et services → Ajouter une intégration → Mobiliteit.lu*.

## Utilisation

Chaque arrêt crée un capteur **Prochain départ** (horodatage). Ses attributs contiennent `departures`, la liste des départs (`line`, `direction`, `planned`, `expected`, `departure_time`, `delay_minutes`, `platform`, `cancelled`, …).

Exemple provisoire de carte Markdown (à adapter au nom de votre capteur) :

```yaml
type: markdown
title: Départs
content: >-
  {% set deps = state_attr('sensor.VOTRE_ARRET_prochain_depart', 'departures') or [] %}
  | Ligne | Direction | Départ | Dans | État |
  |:--|:--|:--|--:|:--|
  {% for d in deps -%}
  | **{{ d.line }}** | {{ d.direction }} | {{ as_timestamp(d.departure_time) | timestamp_custom('%H:%M') }} | {{ ((as_timestamp(d.departure_time) - now().timestamp()) / 60) | round(0) | int }} min | {% if d.cancelled %}❌ supprimé{% elif d.delay_minutes %}⚠️ +{{ d.delay_minutes }} min{% else %}✅{% endif %} |
  {% endfor %}
```

## Développement

`scripts/test_api.py` permet de tester l'API sans Home Assistant (voir l'en-tête du fichier).

## Licence

MIT. Données : mobiliteit.lu / data.public.lu, selon leurs conditions d'utilisation.
