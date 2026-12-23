# Published items live in storage

Publishing or updating an item is not a commit. Items and the built site are files in the R2 bucket
`soarshelf-catalog`; the D1 database holds the list of published states and which one is live. This repository
holds the code, the checks, the collections (`content/collections/`) and who is trusted (`content/contributors.yaml`).

## The switch

The repository variable `CATALOG_SOURCE` decides where items come from:

| Value | What is published | What visitors get |
|---|---|---|
| unset | `content/`, through pull requests | the files of the Pages deployment |
| `storage` | the live state in storage, through uploads | the live state in storage |

Before the switch, `CATALOG_MIRROR=true` makes every push to `main` copy what it published into storage, so both can
be compared: `soarshelf catalog compare --site site/build`, or a Pages preview (`wrangler pages deploy build
--branch storage`), which always reads from storage. After changing `CATALOG_SOURCE`, run the `ci` workflow on `main`
once: it deploys the site with the new value.

## What is stored

- Every file is stored once, under its SHA-256. R2 checks the hash on upload.
- An item is one archive of its folder. Its bytes depend only on the files in it. Every version ever published is kept.
- The built site is a list of files. The newest 20 are kept; a nightly job deletes files only older ones used.
- A published state (a snapshot) names one archive per item, one site, the commit of the site code, who did it and why.

## Publishing

`publish.yml` handles an upload: check it, load the connector, then publish it or hold it for `/review`.
Each publish starts from the live state, applies one change, builds the site with the deployed code, uploads the files
that are new and moves the live pointer. If something else was published meanwhile the pointer does not move and the
publish starts again, so nothing is lost. A failure half way leaves the site as it was.

A solution pack that follows an item (`bundles: ... version: latest`) moves in the same publish. When its maintainer
has to look first, the pack stays as it is and an issue is opened.

## Changing a published item without an upload

For maintainers, with `gh` signed in:

```bash
soarshelf catalog versions connectors/aws-extended                 # what was published, newest first
soarshelf catalog restore connectors/aws-extended 1.4.2            # switch back to an earlier version
soarshelf catalog remove widgets/old-widget --note "replaced by x" # off the shelf; its versions stay stored
```

To fix a text or a picture:

```bash
soarshelf catalog pull --content /tmp/shelf
$EDITOR /tmp/shelf/widgets/soc-report/meta.yaml
soarshelf catalog edit widgets/soc-report /tmp/shelf/widgets/soc-report --note "Clearer summary"
```

Each starts the `catalog` workflow, which needs write access to this repository.

## Site code

A push to `main` deploys the site code and rebuilds the pages from the published items. The code files of the previous
deployment are deployed with it, so a page that was open or loaded a moment earlier keeps working. When storage cannot
be read, visitors get the files of the last deployment.

## Limits

`CATALOG_MAX_BYTES` (8 GiB) is a hard cap below R2's free 10 GB: room is reserved in D1 before a file is written, and
an upload over the cap is refused. See `docs/cost.md` for the other limits.

## Backups

`catalog-backup.yml` copies every version of every item and the live state into the `catalog-backup` release each
night, unless nothing was published. The newest three backups are kept. A backup unpacks to:

```
backup/versions.json          item, version, SHA-256 and date of everything ever published
backup/live.json              the live state
backup/sources/<sha>.tar.gz   the item folders
```

To rebuild storage from one: unpack the archives named in `live.json` into `content/<item>/`
(`soarshelf catalog unpack`), build the site, and run `soarshelf catalog mirror`.
