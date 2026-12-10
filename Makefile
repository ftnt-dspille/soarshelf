# soarshelf maintenance targets. Widget pictures come from docubot picture specs (docubot/widget-<slug>/).
.DEFAULT_GOAL := help
.PHONY: help widget-pictures
help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

widget-pictures: ## Take a widget's feature pictures from a box and sync them: make widget-pictures W=<slug> ENV=<env file> [ONLY=<step ids>] [PROOF=1] [CAUSE="..."] (kit make chapter: refuses whole reruns over open failures)
	@scripts/widget-pictures.sh

.PHONY: widget-explore
widget-explore: ## Build a picture step one call at a time on the box: make widget-explore W=<slug> ENV=<env file> SCRIPT=<file.mts> | CLEAN=1
	@scripts/widget-pictures.sh
