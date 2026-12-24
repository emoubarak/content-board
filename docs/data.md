# Content folder

```
<root>/
  comptes/comptes.tsv          one line per account
  comptes/releves.tsv          one line per reading
  docs/*.md                    guides (order and themes: docs/sommaire.json)
  <project>/projet.json        {"nom", "couleur", "contenus": [{"motif": "ep*/video.json"}], "registres": [{"fichier": "publications.tsv"}]}
  <project>/publications.tsv   one line per publication or reading of a post
  <project>/contenus.tsv       status, title or note set by hand
  <project>/importes.tsv       published content without a folder
  <project>/formats.tsv, da.tsv, essais-da.tsv, idees-retenues.tsv, rattrapage.tsv + catchup.json
```

`python3 demo/make_demo.py <folder>` writes a small example of each main file.

## Glossary of stored names

| French | English |
|---|---|
| projet, contenu, compte, plateforme | project, content item, account, platform |
| identifiant, nom | handle, name |
| abonnes, vues, commentaires, partages, favoris | followers, views, comments, shares, saves |
| releve | reading |
| etat: publiée, programmée, privée, supprimée | published, scheduled, private, deleted |
| statut: en chauffe, actif, en pause, restreint, banni, suspendu, arrêté | warming up, active, paused, restricted, banned, suspended, stopped |
| masque: oui / non | hidden: yes / no |
| date_pub, url, source, note | publication date, link, source, note |

Commands of `ledger.py`: `compte` (record a reading), `publication`, `nouveau-compte` (new account), `modifier` (edit),
`contenu`, `importer`, `importer-comptes` (bulk import), `alerte`, `projet-masque` (hide a project), `verifier` (check).
