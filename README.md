# soarshelf

Community-shared playbooks, solution packs and connectors for SOAR platforms.
Browse by use case or connector, see each playbook as a graph, check what it
needs, and download a cleaned, inactive copy to import.

> Independent community project. Not affiliated with, endorsed by, or
> sponsored by Fortinet. Product names are trademarks of their owners and are
> used only to describe compatibility.

Live at **https://soarshelf.pages.dev**.

![A playbook as a graph, with a manual input step open in the inspector](docs/screenshots/viewer.png)

| Home | Browse | An item |
|---|---|---|
| ![Home page with search and popular connectors](docs/screenshots/home.png) | ![Browse page with filters by type and use case](docs/screenshots/browse.png) | ![An item page with download, verification and connectors](docs/screenshots/item.png) |

## Layout

| Path | What |
|---|---|
| `content/` | Collections, and `contributors.yaml`, which sets trust tiers. Published items are in storage once `CATALOG_SOURCE=storage` ([docs/storage.md](docs/storage.md)); before that they are here: `<type>/<slug>/meta.yaml` + one cleaned payload. |
| `pipeline/` | Python: checks, sanitizer, dependency analysis, site data build. |
| `site/` | SvelteKit static site. Reads only what the pipeline writes to `site/static/data` and `site/static/downloads`. |
| `docs/` | `plan.md` (roadmap, architecture, costs), `data-contract.md` (pipeline → site JSON). |

## Develop

```bash
cd pipeline && uv venv && uv pip install -e '.[test]' && .venv/bin/pytest
cd .. && pipeline/.venv/bin/soarshelf build            # writes site/static/{data,downloads}
pipeline/.venv/bin/soarshelf yaml                      # refresh the readable playbook YAML views in content/
cd site && npm install && npm run dev
```

## Check a file before sharing it

```bash
soarshelf check my-playbook.json                       # report + publish decision
soarshelf check my-playbook.json --meta meta.yaml --clean-out playbook.json
soarshelf check my-pack.zip --meta meta.yaml --content content --author <your-login>   # the site's own intake, before you submit
soarshelf submit my-pack.zip --meta meta.yaml                                          # the same meta.yaml works here
```

`--clean-out` writes exactly what the site would publish. Commit that file,
never the raw export. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Refresh the Content Hub snapshot

```bash
soarshelf hub-index                                    # from the public catalog
soarshelf hub-index --packs-dir /path/to/unpacked/packs   # also rebuild official-content fingerprints
soarshelf pack-playbooks --zip pack.zip --pack fortiManagerZTPFlow   # record a pack's playbook uuids for solution_packs:
```

The snapshot also records where each hub connector's icon lives. Refresh the
icons the site serves with:

```bash
soarshelf build --out /tmp/site-static                 # learn which connectors the content uses
soarshelf hub-icons --index /tmp/site-static/data/index.json
```
