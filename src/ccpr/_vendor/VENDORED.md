# Vendored dependencies

ccpr's runtime has no third-party dependencies except this vendored
copy of PyYAML, so the engine works without a `pip install` step.

## yaml (PyYAML, pure-Python parts)

- Source: https://pypi.org/project/PyYAML/6.0.2/
- Version: 6.0.2
- sdist: `pyyaml-6.0.2.tar.gz`, sha256 `d584d9ec91ad65861cc08d42e834324ef890a082e591037abe114850ff7bbc3e`
- Files copied verbatim from the sdist's `lib/yaml/*.py`, license from the sdist's `LICENSE`.
- `cyaml.py` was intentionally **not** copied: it only wraps the compiled
  `libyaml` C extension (`_yaml`), which is not vendored. `yaml/__init__.py`
  already guards the `cyaml` import in a `try/except ImportError`, so the
  package works correctly as pure Python without it (`__with_libyaml__`
  stays `False`).
- ccpr only uses `yaml.safe_load` / `yaml.safe_dump` from this package.

Do not hand-edit files in `yaml/`. To update: download the new sdist,
diff, and replace wholesale.
