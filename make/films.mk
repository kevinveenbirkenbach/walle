override FOLDER := $(value FOLDER)
export FOLDER
.PHONY: films-on films-off films-status

films-on:
	bash scripts/host/films/films.sh on "$$FOLDER"

films-off:
	bash scripts/host/films/films.sh off

films-status:
	bash scripts/host/films/films.sh status
