# About this build

This documentation was built on **2026-12-22 01:19 UTC** from commit 0d8956b on branch main, for **culpa 0.0.5** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.5) is behind the latest release on PyPI (0.0.6): `pip install culpa` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 0d8956b2b9a44f487642e844c4ae2492fd3aefb3 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/culpa          |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/culpa                                                                  |
| Run          | 50943214798                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 0d8956b2b9a44f487642e844c4ae2492fd3aefb3 (in the history of the built commit) |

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

Latest release: 0.0.6, newer than the documented version (0.0.5).

## Reproduce

```bash
git clone https://github.com/i2mint/culpa && cd culpa
git checkout 0d8956b2b9a44f487642e844c4ae2492fd3aefb3
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
