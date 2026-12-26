.PHONY: preview help refresh linkedin build check test serve all

help:            ## list the commands
	@grep -E '^[a-z]+:.*##' Makefile | sed -E 's/:.*## /\t/' | expand -t 12

refresh:         ## fetch public data (no keys needed) into data/site.db
	uv run python -m portfolio refresh

linkedin:        ## import a LinkedIn export: make linkedin ZIP=~/Downloads/file.zip
	uv run python -m portfolio linkedin "$(ZIP)"

build:           ## render the site into docs/
	uv run python -m portfolio build

check:           ## look for personal information in anything that would be public
	uv run python -m portfolio check

preview:         ## redraw the 1200x630 picture that link previews show (needs Firefox)
	uv run python -m portfolio preview

test:            ## run the tests
	uv run pytest -q

serve:           ## preview at http://localhost:8766
	uv run python -m http.server 8766 --bind 127.0.0.1 --directory docs

all: refresh build check  ## refresh, build and check
