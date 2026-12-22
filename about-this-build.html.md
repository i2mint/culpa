# About this build

This documentation was built on **2026-12-22 01:52 UTC** from commit 179ee7e on branch main, for **culpa 0.0.6** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.6) is behind the latest release on PyPI (0.0.7): `pip install culpa` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 179ee7ec6323ca5e4b25ba6a3c3313dca3006cbe |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/culpa          |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/culpa                                                                  |
| Run          | 50948314282                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 179ee7ec6323ca5e4b25ba6a3c3313dca3006cbe (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.26  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme sphinxawesome_theme) |
| accent        | #00658b                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.0.7, newer than the documented version (0.0.6).

## Reproduce

```bash
git clone https://github.com/i2mint/culpa && cd culpa
git checkout 179ee7ec6323ca5e4b25ba6a3c3313dca3006cbe
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
