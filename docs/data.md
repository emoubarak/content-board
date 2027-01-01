# Content folder

```
<root>/
  comptes/comptes.tsv          one line per account
  comptes/releves.tsv          one line per reading
  docs/*.md                    guides (order and themes: docs/sommaire.json)
  <project>/projet.json        {"nom", "couleur", "contenus": [{"motif": "ep*/video.json"}], "registres": [{"fichier": "publications.tsv"}],
                               "description": "what it is", "voice": "how it speaks", "sources": ["README.md"]}
  <project>/publications.tsv   one line per publication or reading of a post
  <project>/contenus.tsv       status, title or note set by hand
  <project>/importes.tsv       published content without a folder
  <project>/series.json        what makes its pieces, trust, rules, orders (series.md)
  <project>/series-log.jsonl   approvals, orders, changes of trust, deliveries
  plugs/*.json                 your makers and scouts (series.md)
  posts/                       written posts: accounts, weeks, settings (posts.md)
  <project>/formats.tsv, da.tsv, essais-da.tsv, idees-retenues.tsv, rattrapage.tsv + catchup.json
```

`python3 demo/make_demo.py <folder>` writes a small example of each main file.

## Key names

Column headers and `projet.json` keys are read in French or in English. A file keeps the language it is written in;
files the tool creates are English (`BOARD_STORAGE_KEYS=french` for the old names). `content-board migrate` lists what
would change, `--apply` rewrites header lines and keys only and keeps the originals in `.content-board-backup/`.
Stored values and file names stay as they are.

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
