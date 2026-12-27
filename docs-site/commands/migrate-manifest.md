# nthlayer migrate-manifest

Convert an `opensrm/v1` or `srm/v1` manifest to `opensrm.nthlayer.io/v2`.

## Synopsis

```bash
nthlayer migrate-manifest <manifest> [options]
```

## Description

NthLayer loads `opensrm.nthlayer.io/v2` manifests. `migrate-manifest` converts
the two older formats to it:

- **`opensrm/v1`**, the published OpenSRM v1 schema. NthLayer does not load it
  at all; converting it is the only way to use one.
- **`srm/v1`**, NthLayer's own earlier dialect, which is deprecated.

The converted manifest is parsed with the v2 parser before anything is
written. If it does not parse, nothing is written and the command exits 1.
A file that is already `opensrm.nthlayer.io/v2` is reported and left alone
(exit 0); any other `apiVersion` is refused.

`migrate-manifest` is not `nthlayer migrate`, which converts the flat legacy
`service.yaml` format (see [nthlayer migrate](migrate.md)).

## Options

| Option | Description |
|--------|-------------|
| `--output`, `-o <path>` | Where to write the v2 manifest. Default: beside the input, as `<name>.v2.yaml`. |
| `--dry-run` | Print the v2 YAML on stdout instead of writing a file. Warnings and other messages go to stderr. |
| `--force` | Overwrite an existing output file. |
| `--allow-lossy` | Write the v2 manifest even though some `opensrm/v1` fields have no v2 equivalent (each one is listed in a warning). |
| `--service-type <type>` | The `spec.service.type` to use when an `opensrm/v1` manifest has no `spec.type`. |

`--allow-lossy` and `--service-type` apply only to `opensrm/v1` input. With
`srm/v1` input they are ignored, with a warning.

## Fields that do not carry over (`opensrm/v1`)

The `opensrm/v1` converter never drops a field silently. Every field it cannot
carry over exactly is listed as a warning, in one of two kinds:

- **Dropped** (`Not migrated: <path> — <reason>`): the field has no v2
  equivalent and is not in the output. While any field is dropped, nothing is
  written and the command exits 1, unless you pass `--allow-lossy`.
- **Assumed** (`Converted with an assumption: <path> — <reason> (check it)`):
  the field was converted, but with a value `opensrm/v1` does not declare.
  For example, a calibration SLO is converted with a fixed number of
  measurement bins. These never block the write; check each one.

For example, converting the OpenSRM `api-full` example with `--service-type api` lists, among others:

```text
⚠ Not migrated: spec.slos.throughput — v1 declares a rate (e.g. 1000 rps); an OpenSLO objective needs a ratio target (AUTHORING §7.3)
⚠ Not migrated: spec.dependencies[0].critical — v2 expresses this as a fallback, which only the author can choose (AUTHORING §7.5)
⚠ Not migrated: spec.notifications — no v2 equivalent (AUTHORING §7.6)
```

## Service type

v2 requires `spec.service.type`; `opensrm/v1`'s `spec.type` is optional. When
the v1 manifest has no `spec.type`, the conversion is refused until you supply
one with `--service-type`. `--service-type` only fills an absent `spec.type`:
if the manifest declares a different type, the conversion is refused rather
than overriding it. Either way the type must be a valid v2 service type.

## OpenSLO file references

An `opensrm/v1` manifest can point at OpenSLO files
(`spec.slos.openslo[].path`). In v2 these become `$ref` entries in
`spec.slo`, and a v2 `$ref` must be a relative path:

- **An absolute path** is rewritten relative to the output manifest's
  directory, so it names the same file wherever the output is written.
  Symlinks are resolved first, as the loader resolves them.
- **A relative path** is kept as written. It is checked against the input's
  directory. If you write the output to a different directory (or preview that
  with `--dry-run`), a warning says the reference will resolve differently from
  there.
- **A reference that climbs out of the output's directory** (`../...`) is
  written, with a warning, because a default load refuses it. Move the file
  under the output's directory, write the output beside the file, or load the
  output with a wider `--ref-root` that holds both (see
  [the `$ref` load root](../reference/cli.md#the-ref-load-root)).

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Migrated (or previewed with `--dry-run`), or the file was already v2 |
| 1 | Error: file not found, invalid YAML, an unsupported `apiVersion`, dropped fields without `--allow-lossy`, a missing or invalid service type, output that fails the v2 parse, an unreadable referenced file, or an existing output without `--force` |

## Examples

```bash
# Preview the conversion
nthlayer migrate-manifest checkout.yaml --dry-run

# Write checkout.v2.yaml beside the input
nthlayer migrate-manifest checkout.yaml

# An opensrm/v1 manifest with no spec.type, accepting dropped fields
nthlayer migrate-manifest checkout.yaml --service-type api --allow-lossy -o manifests/checkout.yaml
```
