# personal-site

The source of [my portfolio](https://galenspikes.github.io/).

It's a static site. A small Python program copies public records about my work (GitHub, ORCID, DataCite, OpenAlex, Bandcamp
and Apple Music) into a local SQLite database, then renders the pages from it. No API keys are needed, and the pages use no
cookies, trackers or outside scripts.

## Use

Needs [uv](https://docs.astral.sh/uv/).

```bash
make all      # fetch, build into docs/, and check for personal information
make serve    # preview at http://localhost:8766
make test
make help     # everything else
./publish "what changed"   # check, ask, commit and push
```

`content/site.toml` holds the text and the list of what the site shows. A project, publication or release that isn't listed
there never appears.

## Privacy

The database and any raw exports stay in `data/`, which git ignores. `make check` looks through every file that would be
published for email addresses, phone numbers, street addresses, keys and a private list of terms. `./publish`
won't go ahead if it finds anything.
