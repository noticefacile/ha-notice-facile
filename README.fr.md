# Notice Facile pour Home Assistant

*[English version](README.md)*

Où est passée la notice du lave-vaisselle ? Cette intégration parcourt les appareils que
Home Assistant connaît déjà (leur **fabricant** et leur **modèle**), trouve la notice
d'utilisation correspondante et la met à un clic de la page de l'appareil.

Les notices proviennent de [Notice Facile](https://www.notice-facile.com), une
bibliothèque gratuite de modes d'emploi en de nombreuses langues, via son API publique.

<p align="center">
  <img src="docs/images/device-page.svg" alt="Page d'un appareil avec le capteur Notice (maquette)" width="640">
</p>

## Fonctions

- Un **appareil « Notice ... »** connecté à chaque appareil dont la notice est connue :
  il apparaît dans *Appareils connectés* sur la page de l'appareil, et son bouton
  **Visiter** ouvre la notice. Tous sont aussi listés sur la page de l'intégration.
- Un capteur **Notice** par appareil dont la notice est connue, rattaché à l'appareil
  lui-même (section *Diagnostic* de la page de l'appareil). L'état est le titre de la
  notice, l'attribut `url` est le lien vers la page de la notice.
- Une **carte de tableau de bord** prête à coller, qui liste toutes les notices avec leur lien.
- Pages de notices dans **votre langue** (français, anglais, allemand, espagnol, italien,
  néerlandais, polonais, portugais). Si une notice n'existe que dans une autre langue, la
  page s'affiche quand même dans la vôtre.
- **Correspondance stricte** : une notice n'est rattachée que si la marque et le modèle
  correspondent. Mieux vaut pas de notice que celle d'un autre produit.
- Les nouveaux appareils sont traités dès leur ajout.
- Une action `notice_facile.lookup` pour trouver la notice de n'importe quel appareil, ou
  d'une marque et d'un modèle, depuis les scripts et automatisations.
- Sobre envers l'API : requêtes espacées, une seule recherche par modèle identique,
  résultats gardés 30 jours en cache.
- Interface en français, anglais, allemand, espagnol, italien, néerlandais et polonais.

## Installation

### HACS (recommandé)

1. Ouvrez HACS dans Home Assistant.
2. Cherchez **Notice Facile** et téléchargez-la.
   Tant que l'intégration n'est pas dans la liste par défaut de HACS, ajoutez d'abord le
   dépôt personnalisé : menu de HACS (trois points) > *Dépôts personnalisés* >
   `https://github.com/noticefacile/ha-notice-facile`, type *Intégration*.
3. Redémarrez Home Assistant.

### À la main

Copiez `custom_components/notice_facile` dans le dossier `custom_components` de votre
configuration Home Assistant, puis redémarrez.

## Configuration

1. **Paramètres > Appareils et services > Ajouter une intégration**, choisissez
   **Notice Facile**.
2. Choisissez la langue des notices (par défaut, celle de Home Assistant).

C'est tout. Les recherches commencent une fois Home Assistant démarré. Avec 100 appareils,
le premier passage prend quelques minutes (au plus une requête toutes les 2 secondes) ;
ensuite, tout vient du cache. La langue se change avec **Configurer** sur la carte de
l'intégration ; les appareils « Notice » peuvent y être désactivés (les capteurs restent).

## Utilisation

### Ouvrir une notice en un clic

Chaque appareil dont la notice est connue reçoit un appareil connecté à son nom, par
exemple *Notice Lave-vaisselle* :

1. Ouvrez la page de l'appareil.
2. Dans **Appareils connectés**, cliquez sur *Notice Lave-vaisselle*.
3. Cliquez sur **Visiter** : la notice s'ouvre dans un nouvel onglet.

La page de *Notice Facile* dans *Paramètres > Appareils et services* liste tous ces
appareils, chacun avec son bouton **Visiter**. Ils n'ont pas d'entités et vos appareils ne
sont pas modifiés.

### Le capteur Notice

Chaque appareil dont la notice est connue reçoit aussi un capteur « Notice » (catégorie
*Diagnostic*), dont l'état est le titre de la notice, avec les attributs `url`, `brand`, `model`, `category`,
`document_languages`, `match` (`exact` ou `close`), `manual_id` et `language`. Dans sa
fenêtre, le lien sous *Attributs* est cliquable.

### Carte listant toutes les notices

Ajoutez une carte **Markdown** (modifier le tableau de bord, *Ajouter une carte*,
*Markdown*, puis *Afficher l'éditeur de code*) et collez :

```yaml
type: markdown
title: Notices
content: |
  {%- set ns = namespace(rows=[]) %}
  {%- for e in integration_entities('notice_facile') if state_attr(e, 'url') %}
  {%- set name = device_attr(e, 'name_by_user') or device_attr(e, 'name') or states(e) %}
  {%- set ns.rows = ns.rows + [{'name': name, 'url': state_attr(e, 'url'), 'title': states(e)}] %}
  {%- endfor %}
  {%- for r in ns.rows | sort(attribute='name') %}
  - [{{ r.name }}]({{ r.url }}) {{ r.title }}
  {%- endfor %}
```

Action `notice_facile.lookup` (avec variable de réponse) :

```yaml
action: notice_facile.lookup
data:
  brand: Bosch
  model: SMV4HCX48E
response_variable: notice
```

### Home Keeper (facultatif)

Avec [Home Keeper](https://github.com/prestomation/ha-home-keeper), Notice Facile peut
ajouter la notice à vos appareils dans Home Keeper : option **Ajouter le lien de la
notice dans Home Keeper**, via **Configurer** sur la carte de l'intégration. Elle est
désactivée par défaut et n'apparaît que si Home Keeper est chargé.

- Chaque appareil de Home Keeper dont l'appareil Home Assistant a une notice reçoit un
  seul lien, *Mode d'emploi (Notice Facile)*, mis à jour si la page de la notice change.
- Vos propres documents ne sont jamais modifiés ni supprimés. Un lien que vous supprimez
  n'est pas remis ; un lien renommé garde votre nom.
- Désactiver l'option, ou supprimer Notice Facile, retire nos liens et eux seuls (ils sont
  reconnus à leur identifiant de document `notice_facile_manual`).
- Seules les actions publiques de Home Keeper sont utilisées ; rien n'est à installer de
  son côté.

## Confidentialité

- Seuls la **marque et le modèle** de vos appareils sont envoyés à l'API de Notice Facile,
  avec la langue choisie.
- Noms des appareils, pièces, états, adresses, numéros de série ou toute autre donnée ne
  quittent jamais Home Assistant.
- Ni compte, ni clé d'API, ni pistage. Le cache est local (`.storage/notice_facile.cache`).

## Limites

- Les appareils sans fabricant ou sans modèle (beaucoup d'appareils virtuels, modèles
  ou faits maison) sont ignorés, de même que les services et logiciels (Home Assistant,
  ESPHome, Tasmota...).
- Certaines intégrations déclarent un nom commercial vague ou un code interne au lieu de
  la référence (`Hue color lamp`, `roborock.vacuum.a15`) : ces appareils ne sont pas
  toujours trouvés.
- Sur un échantillon de 54 appareils courants, une notice a été trouvée pour 78 % d'entre
  eux en anglais, 81 % en allemand et 85 % en français.

## Licence

Notices et pages de notices : [notice-facile.com](https://www.notice-facile.com). Les
notices restent la propriété de leurs fabricants. Code sous [licence MIT](LICENSE).
