# soarshelf maintenance targets. Widget pictures come from docubot picture specs (docubot/widget-<slug>/).
.DEFAULT_GOAL := help
.PHONY: help widget-pictures ci grade hooks pipeline-venv
help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

widget-pictures: ## Take a widget's feature pictures from a box and sync them: make widget-pictures W=<slug> ENV=<env file> [ONLY=<step ids>] [PROOF=1] [CAUSE="..."] (kit make chapter: refuses whole reruns over open failures)
	@scripts/widget-pictures.sh

.PHONY: widget-explore
widget-explore: ## Build a picture step one call at a time on the box: make widget-explore W=<slug> ENV=<env file> SCRIPT=<file.mts> | CLEAN=1
	@scripts/widget-pictures.sh

# CI gates, locally. `make ci` runs what .github/workflows/ci.yml runs, in the same order with the same
# flags. pnpm is pinned by the packageManager field (corepack honours it). Slow: includes site and worker.
pipeline/.venv/bin/soarshelf:
	cd pipeline && uv venv -q .venv && uv pip install -q -p .venv/bin/python -e '.[test]' pip-audit

pipeline-venv: pipeline/.venv/bin/soarshelf ## Create pipeline/.venv (soarshelf + test deps + pip-audit) as CI installs it

ci: pipeline-venv ## Everything ci.yml runs (pipeline tests, content build and gates, site, worker)
	cd pipeline && .venv/bin/pytest -q && .venv/bin/pip-audit --skip-editable
	pipeline/.venv/bin/soarshelf yaml --check
	SOARSHELF_HUB_LIVE=1 pipeline/.venv/bin/soarshelf build --content content --out site/static
	$(MAKE) grade
	pipeline/.venv/bin/soarshelf loadcheck --content content --base origin/main
	pipeline/.venv/bin/soarshelf hub-icons --check --index site/static/data/index.json
	cd site && pnpm install --frozen-lockfile && pnpm audit --prod --audit-level high && pnpm run check && pnpm test && pnpm run build
	cd worker && pnpm install --frozen-lockfile && pnpm audit --prod --audit-level high && pnpm run check && pnpm test

drift: pipeline-venv ## Shelf items whose source repo has a different version (one GitHub query; ALL=1 shows matches too)
	pipeline/.venv/bin/soarshelf drift --content content $(if $(ALL),--all)

grade: pipeline-venv ## The connector grade gate ci.yml runs, against origin/main (a new branch's PR is checked this way)
	pipeline/.venv/bin/soarshelf grade --content content --gate --min-quality 70 --min-use-case 70 --base origin/main

hooks: pipeline-venv ## Install the pre-push hook (YAML views + connector grade gate, fast and offline)
	@src=.githooks/pre-push; \
	g_raw="$$(git config --global core.hooksPath || true)"; \
	case "$$g_raw" in "~"*) g="$$HOME$${g_raw#\~}";; *) g="$$g_raw";; esac; \
	d="$$(git rev-parse --path-format=absolute --git-common-dir)/hooks"; \
	if [ -n "$$g" ] && { [ "$$d" = "$$g" ] || { [ -d "$$g" ] && [ -d "$$d" ] && [ "$$(cd "$$g" && pwd -P)" = "$$(cd "$$d" && pwd -P)" ]; }; }; then \
		echo "hooks: refusing: $$d is the global core.hooksPath ($$g); this target never writes there" >&2; exit 1; fi; \
	mkdir -p "$$d" && \
	if [ -e "$$d/pre-push" ] && ! cmp -s "$$src" "$$d/pre-push"; then mv "$$d/pre-push" "$$d/pre-push.previous" && echo "hooks: existing pre-push kept as $$d/pre-push.previous"; fi; \
	cp "$$src" "$$d/pre-push" && chmod +x "$$d/pre-push" && echo "pre-push hook installed: $$d/pre-push"
