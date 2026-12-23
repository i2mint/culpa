# About this build

This documentation was built on **2026-12-23 03:06 UTC** from commit ec9d2d5 on branch main, for **culpa 0.0.15** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | ec9d2d56202e811f9d7a940a15994ead783315d2 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/culpa          |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/culpa                                                                  |
| Run          | 51234124075                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | ec9d2d56202e811f9d7a940a15994ead783315d2 (in the history of the built commit) |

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

Latest release: 0.0.15, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/i2mint/culpa && cd culpa
git checkout ec9d2d56202e811f9d7a940a15994ead783315d2
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
