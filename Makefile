# soarshelf maintenance targets. Widget pictures come from docubot picture specs (docubot/widget-<slug>/).
.DEFAULT_GOAL := help
.PHONY: help widget-pictures
help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

widget-pictures: ## Take a widget's feature pictures from a box and sync them: make widget-pictures W=<slug> ENV=<env file> [ONLY=<step ids>]
	@scripts/widget-pictures.sh
